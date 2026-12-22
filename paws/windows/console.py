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
import re
import shutil
import sys
from collections.abc import Callable, Mapping

UTF8_CODEPAGE = 65001
ENABLE_PROCESSED_OUTPUT = 0x0001
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004

PROBE_TIMEOUT = 0.2  # seconds to wait for a device-attributes reply: a terminal answers at once or never
DA1 = "\x1b[c"  # "what are you": the reply lists 4 among the attributes when it can draw sixel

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


def cell_size() -> tuple[int, int] | None:
    """the console font's cell in pixels (width, height), or None when this console can't say.

    only a real conhost knows its font: under a pseudo console (windows terminal talks through
    conpty) the font query comes back with a zero width, so there the ui keeps its own default.
    this is what keeps pictures from being squashed when the font's cell isn't exactly 1:2"""
    if not _windows():
        return None
    try:
        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

        class FONT_INFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.ULONG),
                ("nFont", wintypes.DWORD),
                ("dwFontSize", COORD),
                ("FontFamily", wintypes.UINT),
                ("FontWeight", wintypes.UINT),
                ("FaceName", wintypes.WCHAR * 32),
            ]

        info = FONT_INFO()
        info.cbSize = ctypes.sizeof(FONT_INFO)
        handle = _handle(sys.stdout)
        if not _kernel32().GetCurrentConsoleFontEx(ctypes.c_void_p(handle), False, ctypes.byref(info)):
            return None
        if info.dwFontSize.X > 0 and info.dwFontSize.Y > 0:
            return int(info.dwFontSize.X), int(info.dwFontSize.Y)
    except (OSError, ValueError, AttributeError):
        pass
    return None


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
    program = (env.get("TERM_PROGRAM") or "").lower()
    if program in ("wezterm", "ghostty", "kitty", "iterm.app") or any(
        hint in term for hint in ("kitty", "ghostty", "wezterm", "foot", "alacritty", "direct", "truecolor", "24bit")
    ):
        return "24-bit"
    if term and term not in ("dumb", "unknown"):
        return "256"  # a shell that exports TERM (git bash, msys) is at least 256
    if _windows() and (env.get("COMSPEC") or env.get("PROMPT") is not None or env.get("PSModulePath")):
        # a windows console with VT on (paws turns it on) takes 256-colour SGR; only the legacy console
        # attributes were limited to 16, and those aren't what we write through
        return "256"
    return "16"


# ---- pictures: what this terminal can actually draw -------------------------------------------------
#
# the ladder, best first: kitty graphics -> iTerm2 inline images -> sixel -> unicode half-blocks.
# kitty and iTerm2 are proven by the environment (a terminal that speaks them says so); sixel has no
# env var that tells the truth, so the terminal itself is asked (DA1) with a hard timeout, and a
# terminal that stays quiet falls through to blocks. PAWS_GRAPHICS / PAWS_SIXEL still override.

GRAPHICS_PROTOCOLS = ("kitty", "iterm2", "sixel", "block")

_CHOICES = {
    "0": "none", "off": "none", "none": "none", "false": "none", "no": "none",
    "1": "sixel", "on": "sixel", "true": "sixel", "yes": "sixel", "sixel": "sixel",
    "auto": "auto", "detect": "auto",
    "kitty": "kitty", "tgp": "kitty",
    "iterm2": "iterm2", "iterm": "iterm2", "osc1337": "iterm2",
    "block": "block", "blocks": "block", "half": "block", "unicode": "block",
}


def graphics_choice(env: Mapping[str, str] | None = None) -> str | None:
    """the explicit ask: a protocol, "auto", "none", or None when nothing was set. PAWS_GRAPHICS wins
    over PAWS_SIXEL; "1" keeps its old meaning (sixel), "auto" asks the terminal. pure"""
    env = os.environ if env is None else env
    raw = (env.get("PAWS_GRAPHICS") or "").strip().lower()
    if raw:
        return _CHOICES.get(raw, "auto")
    sixel = (env.get("PAWS_SIXEL") or "").strip().lower()
    if sixel in ("1", "true", "on", "yes"):
        return "sixel"
    if sixel in ("0", "false", "off", "no"):
        return "block"
    return None


def known_protocols(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """protocols the environment itself proves, best first, without writing anything at the terminal"""
    env = os.environ if env is None else env
    term = (env.get("TERM") or "").lower()
    program = (env.get("TERM_PROGRAM") or "").lower()
    found = []
    speaks_kitty = env.get("KITTY_WINDOW_ID") or env.get("GHOSTTY_RESOURCES_DIR") or "kitty" in term
    if speaks_kitty or program in ("kitty", "ghostty"):
        found.append("kitty")
    if env.get("WEZTERM_EXECUTABLE") or env.get("ITERM_SESSION_ID") or program in ("wezterm", "iterm.app"):
        found.append("iterm2")  # wezterm also draws sixel, but this is the simpler of the two it speaks
    return tuple(found)


def sixel_from_da1(reply: str | None) -> bool | None:
    """True/False from a device-attributes reply (ESC[?62;4;22c lists sixel as 4), None when the
    terminal never answered. pure, so the decision is testable without a terminal"""
    if not reply:
        return None
    for attrs in re.findall(r"\x1b\[\?([0-9;]*)c", reply):
        params = {int(p) for p in attrs.split(";") if p.isdigit()}
        return 4 in params
    return None


_SIXEL: bool | None = None
_ASKED = False


def probe_sixel(read: Callable[[float], str] | None = None, timeout: float = PROBE_TIMEOUT) -> bool | None:
    """ask the terminal once whether it draws sixel. None means it stayed quiet (or there is no
    console to ask), and pictures fall through to blocks. never waits past timeout: the windows
    reader sits on the console input queue with a deadline, so a silent terminal costs one short
    pause at startup and nothing after that (the answer is kept for the process)"""
    global _SIXEL, _ASKED
    if read is not None:  # tests: no terminal, no writes
        return sixel_from_da1(read(timeout))
    if _ASKED:
        return _SIXEL
    if not (_windows() and sys.stdin and sys.stdout and sys.stdin.isatty() and sys.stdout.isatty()):
        return None
    if not vt_enabled(sys.stdout):  # ansi is off: the query would print as garbage instead of being answered
        return None
    _ASKED = True
    _SIXEL = sixel_from_da1(_ask_terminal(DA1, timeout))
    return _SIXEL


def _ask_terminal(query: str, timeout: float) -> str:
    try:
        sys.stdout.write(query)
        sys.stdout.flush()
    except (OSError, ValueError):
        return ""
    try:
        return _read_console_reply(timeout)
    except (OSError, ValueError, AttributeError):
        return ""


def _read_console_reply(timeout: float) -> str:
    """whatever the terminal writes back before the deadline, read off the console input queue one
    record at a time. records that aren't the reply (a keystroke, a window resize) are put back, so
    the probe never eats what the operator typed"""
    import msvcrt
    import time

    from ctypes import wintypes

    class _Coord(ctypes.Structure):
        _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

    class _Char(ctypes.Union):
        _fields_ = [("UnicodeChar", wintypes.WCHAR), ("AsciiChar", ctypes.c_char)]

    class _Key(ctypes.Structure):
        _fields_ = [
            ("bKeyDown", wintypes.BOOL),
            ("wRepeatCount", wintypes.WORD),
            ("wVirtualKeyCode", wintypes.WORD),
            ("wVirtualScanCode", wintypes.WORD),
            ("uChar", _Char),
            ("dwControlKeyState", wintypes.DWORD),
        ]

    class _Mouse(ctypes.Structure):
        _fields_ = [
            ("dwMousePosition", _Coord),
            ("dwButtonState", wintypes.DWORD),
            ("dwControlKeyState", wintypes.DWORD),
            ("dwEventFlags", wintypes.DWORD),
        ]

    class _Size(ctypes.Structure):
        _fields_ = [("dwSize", _Coord)]

    class _Menu(ctypes.Structure):
        _fields_ = [("dwCommandId", wintypes.UINT)]

    class _Focus(ctypes.Structure):
        _fields_ = [("bSetFocus", wintypes.BOOL)]

    class _Event(ctypes.Union):
        _fields_ = [
            ("KeyEvent", _Key),
            ("MouseEvent", _Mouse),
            ("WindowBufferSizeEvent", _Size),
            ("MenuEvent", _Menu),
            ("FocusEvent", _Focus),
        ]

    class _Input(ctypes.Structure):
        _fields_ = [("EventType", wintypes.WORD), ("Event", _Event)]

    key_event = 0x0001
    k32 = _kernel32()
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    buffer = (_Input * 32)()
    typed: list[str] = []
    kept: list[_Input] = []
    deadline = time.monotonic() + max(0.0, timeout)
    while len(typed) < 64:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        if k32.WaitForSingleObject(handle, max(1, int(left * 1000))) != 0:  # WAIT_OBJECT_0
            break
        ready = wintypes.DWORD()
        if not k32.GetNumberOfConsoleInputEvents(handle, ctypes.byref(ready)) or not ready.value:
            break
        got = wintypes.DWORD()
        if not k32.ReadConsoleInputW(handle, buffer, min(ready.value, 32), ctypes.byref(got)):
            break
        for i in range(got.value):
            record = buffer[i]
            key = record.Event.KeyEvent
            if record.EventType == key_event and key.bKeyDown and key.uChar.UnicodeChar:
                typed.append(key.uChar.UnicodeChar)
            else:
                kept.append(record)
        if typed and re.search(r"\x1b\[[?>]?[0-9;]*c", "".join(typed)):
            break  # a whole device-attributes reply: no reason to sit out the rest of the deadline
    if kept:
        put = (_Input * len(kept))(*kept)
        k32.WriteConsoleInputW(handle, put, len(kept), ctypes.byref(wintypes.DWORD()))
    return "".join(typed)


def protocols(
    env: Mapping[str, str] | None = None,
    read: Callable[[float], str] | None = None,
    timeout: float = PROBE_TIMEOUT,
) -> tuple[str, ...]:
    """every picture protocol this terminal can take, best first, blocks last. an explicit
    PAWS_GRAPHICS setting is the whole answer; otherwise kitty/iTerm2 come from the environment and
    sixel from the timed DA1 probe. blocks are always there"""
    choice = graphics_choice(env)
    if choice == "none":
        return ("none",)
    if choice and choice != "auto":
        return ("block",) if choice == "block" else (choice, "block")
    out = list(known_protocols(env))
    if "kitty" not in out and "sixel" not in out and probe_sixel(read, timeout):
        out.append("sixel")  # kitty terminals already get the sharpest pictures: no need to spend the probe
    out.append("block")
    return tuple(out)


def graphics(
    env: Mapping[str, str] | None = None,
    read: Callable[[float], str] | None = None,
    timeout: float = PROBE_TIMEOUT,
) -> str:
    """the best picture protocol here: "kitty", "iterm2", "sixel", "block" or "none". the rest of the
    ladder is protocols(); a consumer that can't draw the best one asks for the next it can"""
    return protocols(env, read, timeout)[0]

