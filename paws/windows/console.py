"""the windows console itself: ansi, utf-8, size, and what this terminal can draw.

python writes unicode through the wide console api, so text survives either way. two things
don't: ansi escape codes only mean something once virtual terminal processing is on (off by
default in the windows 10 console, always on in windows terminal), and every child process
(7z, git, tasklist) writes in the console's code page, which python then decodes as utf-8.
so paws turns VT on and the code page to utf-8 for as long as it runs, and puts the code page
back on the way out. everything here is a no-op off windows.
"""

from __future__ import annotations

import atexit
import ctypes
import os
import shutil
import sys
from collections.abc import Mapping

UTF8_CODEPAGE = 65001
ENABLE_PROCESSED_OUTPUT = 0x0001
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004

_saved_codepages: tuple[int, int] | None = None


def _windows() -> bool:
    return sys.platform == "win32"


def _kernel32():
    return ctypes.windll.kernel32


def _handle(stream):
    import msvcrt

    return msvcrt.get_osfhandle(stream.fileno())


def _mode(stream) -> int | None:
    try:
        mode = ctypes.c_uint32()
        if not _kernel32().GetConsoleMode(ctypes.c_void_p(_handle(stream)), ctypes.byref(mode)):
            return None
        return int(mode.value)
    except (OSError, ValueError, AttributeError):
        return None


def vt_enabled(stream=None) -> bool:
    """whether this console already interprets ansi escapes (windows terminal always does)"""
    if not _windows():
        return True
    mode = _mode(stream or sys.stdout)
    return bool(mode is not None and mode & ENABLE_VIRTUAL_TERMINAL_PROCESSING)


def enable_vt(stream=None) -> bool:
    """turn ansi escapes on for this console. True when they're on afterwards, already or now"""
    if not _windows():
        return False
    stream = stream or sys.stdout
    mode = _mode(stream)
    if mode is None:
        return False
    wanted = mode | ENABLE_PROCESSED_OUTPUT | ENABLE_VIRTUAL_TERMINAL_PROCESSING
    if wanted == mode:
        return True
    try:
        return bool(_kernel32().SetConsoleMode(ctypes.c_void_p(_handle(stream)), ctypes.c_uint32(wanted)))
    except (OSError, ValueError, AttributeError):
        return False


def codepage() -> tuple[int, int] | None:
    """(output, input) code page of this console, or None when there isn't one attached"""
    if not _windows():
        return None
    try:
        out, inp = int(_kernel32().GetConsoleOutputCP()), int(_kernel32().GetConsoleCP())
    except (OSError, AttributeError):
        return None
    return (out, inp) if out or inp else None


def utf8_console() -> bool:
    """switch the console to utf-8 (65001) and restore it at exit. False when there is no console,
    it is already utf-8, or this was already done"""
    global _saved_codepages
    if not _windows() or _saved_codepages is not None:
        return False
    current = codepage()
    if current is None:
        return False
    out, inp = current
    if (out or UTF8_CODEPAGE) == UTF8_CODEPAGE and (inp or UTF8_CODEPAGE) == UTF8_CODEPAGE:
        return False
    _saved_codepages = (out, inp)
    k32 = _kernel32()
    if out:
        k32.SetConsoleOutputCP(UTF8_CODEPAGE)
    if inp:
        k32.SetConsoleCP(UTF8_CODEPAGE)
    atexit.register(restore_console)
    return True


def original_codepage() -> int | None:
    """the output code page before paws switched it, for the doctor's powershell 5.1 hint"""
    if _saved_codepages is not None:
        return _saved_codepages[0] or None
    pages = codepage()
    return pages[0] if pages else None


def restore_console() -> None:
    """put the code page back the way it was. the TUI leaves through os._exit, so it calls this itself"""
    global _saved_codepages
    if _saved_codepages is None:
        return
    out, inp = _saved_codepages
    _saved_codepages = None
    try:
        k32 = _kernel32()
        if out:
            k32.SetConsoleOutputCP(out)
        if inp:
            k32.SetConsoleCP(inp)
    except (OSError, AttributeError):
        pass


def prepare() -> dict:
    """what entrypoint runs once, after the utf-8 restart: ansi on, console in utf-8"""
    if not _windows():
        return {}
    stdout_vt = enable_vt(sys.stdout)
    stderr_vt = enable_vt(sys.stderr)
    return {"vt": stdout_vt or stderr_vt, "utf8": utf8_console()}


def size(fallback=(80, 24)):
    """the window size. the normal lookup first; when stdout is redirected but a console is still
    attached (paws | more), ask the console itself instead of answering 80x24"""
    try:
        found = shutil.get_terminal_size((0, 0))
        if found.columns and found.lines:
            return found
    except (OSError, ValueError):
        pass
    if _windows():
        try:
            class COORD(ctypes.Structure):
                _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

            class SMALL_RECT(ctypes.Structure):
                _fields_ = [
                    ("Left", ctypes.c_short),
                    ("Top", ctypes.c_short),
                    ("Right", ctypes.c_short),
                    ("Bottom", ctypes.c_short),
                ]

            class INFO(ctypes.Structure):
                _fields_ = [
                    ("dwSize", COORD),
                    ("dwCursorPosition", COORD),
                    ("wAttributes", ctypes.c_ushort),
                    ("srWindow", SMALL_RECT),
                    ("dwMaximumWindowSize", COORD),
                ]

            info = INFO()
            handle = _handle(sys.__stdout__)
            if _kernel32().GetConsoleScreenBufferInfo(ctypes.c_void_p(handle), ctypes.byref(info)):
                cols = info.srWindow.Right - info.srWindow.Left + 1
                rows = info.srWindow.Bottom - info.srWindow.Top + 1
                if cols > 0 and rows > 0:
                    return os.terminal_size((cols, rows))
        except (OSError, ValueError, AttributeError):
            pass
    return os.terminal_size(fallback)


def is_elevated() -> bool:
    """running as administrator. on windows it changes nothing for paws: same user, same %AppData%"""
    if not _windows():
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (OSError, AttributeError):
        return False


def colour_depth(env: Mapping[str, str] | None = None) -> str:
    """24-bit, 256 or 16: what this terminal can actually show. pure, so it's testable with a fake env"""
    env = os.environ if env is None else env
    if (env.get("COLORTERM") or "").lower() in ("truecolor", "24bit"):
        return "24-bit"
    if env.get("WT_SESSION") or (env.get("TERM_PROGRAM") or "").lower() == "vscode":
        return "24-bit"
    term = (env.get("TERM") or "").lower()
    if term and term not in ("dumb", "unknown"):
        return "256"  # a shell that exports TERM (git bash, msys) is at least 256
    return "16"


def graphics(env: Mapping[str, str] | None = None) -> str:
    """what the art and the riced look can draw here: "sixel", "block" or "none".

    kitty graphics don't exist on windows, and sixel (windows terminal 1.22+, off by default)
    can't be probed without writing escape sequences at the user's console - so it's opt-in:
    PAWS_GRAPHICS=1 (or PAWS_SIXEL=1) says this terminal handles it. block art always works.
    """
    env = os.environ if env is None else env
    setting = (env.get("PAWS_GRAPHICS") or "").lower()
    if setting in ("0", "off", "none", "false"):
        return "none"
    if setting in ("1", "on", "true", "sixel") or env.get("PAWS_SIXEL") == "1":
        return "sixel"
    return "block"
