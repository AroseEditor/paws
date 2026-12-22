from __future__ import annotations

import locale
import os
import shutil
import sys
from collections.abc import Mapping

from ..launch import current_terminal
from ..util import pkgmgr
from .result import CheckResult


def _session(env):
    if os.name == "nt":
        import platform

        return f"Windows {platform.release()} ({platform.version()})"
    kind = env.get("XDG_SESSION_TYPE") or (
        "wayland" if env.get("WAYLAND_DISPLAY") else "x11" if env.get("DISPLAY") else ""
    )
    desktop = env.get("XDG_CURRENT_DESKTOP") or env.get("DESKTOP_SESSION") or ""
    return " / ".join(x for x in (kind or "no graphical session", desktop) if x)


def _utf8() -> tuple[bool, str]:
    enc = (locale.getpreferredencoding(False) or "").lower().replace("-", "")
    utf8_mode = bool(getattr(sys.flags, "utf8_mode", False))
    if "utf8" in enc or utf8_mode:
        return True, "UTF-8" + (" (python utf-8 mode)" if utf8_mode and "utf8" not in enc else "")
    return False, enc or "unknown"


def _windows_rows(env: Mapping[str, str]) -> list:
    from ..windows import console, terminal

    out = [CheckResult(True, "Desktop", _session(env), "info")]
    out.append(CheckResult(True, "Shell", terminal.shell_label(env), "info"))

    term = terminal.current_terminal(env)
    out.append(
        CheckResult(True, "Terminal", f"{terminal.describe(term)} (TERM={env.get('TERM') or 'not set'})", "info")
    )

    exe = shutil.which("paws")
    out.append(
        CheckResult(
            bool(exe),
            "paws on PATH",
            exe
            or "not found: `paws alias --install` puts it where cmd, powershell and windows terminal see it",
            "ok" if exe else "warn",
        )
    )
    attached = bool(sys.stdin and sys.stdin.isatty() and sys.stdout.isatty())
    out.append(
        CheckResult(
            True,
            "Launch",
            "the TUI starts in this terminal, in place (no new window)"
            if attached
            else "no terminal attached: paws opens its own window",
            "info",
        )
    )

    vt = console.vt_enabled(sys.stdout) or console.vt_enabled(sys.stderr)
    out.append(
        CheckResult(
            True,
            "ANSI",
            "escape codes on, so colours and the art draw"
            if vt
            else "no console attached to this output (a pipe) - ansi is turned on whenever paws runs in one",
            "ok" if vt else "info",
        )
    )

    depth = console.colour_depth(env)
    out.append(
        CheckResult(
            depth == "24-bit",
            "Colours",
            {
                "24-bit": "24-bit colour",
                "256": "256 colours",
                "16": "16 colours: the classic console palette, gradients will band. windows terminal renders 24-bit",
            }[depth],
            "ok" if depth == "24-bit" else "warn",
        )
    )

    good, enc = _utf8()
    out.append(
        CheckResult(
            good,
            "Locale",
            enc
            if good
            else f"not UTF-8 ({enc}): art and icons may show as ?. paws restarts itself in utf-8 mode on windows",
            "ok" if good else "warn",
        )
    )

    pages = console.codepage()
    if pages is not None:
        current, _input = pages
        ok = current == console.UTF8_CODEPAGE
        detail = f"{current}"
        was = console.original_codepage()
        if was and was != current:
            detail += f" (was {was} before paws switched it)"
        if terminal.shell_name(env) == "powershell":
            detail += (
                " - powershell 5.1 decodes paws' output with [Console]::OutputEncoding; if accents look wrong,"
                " run `chcp 65001` or set it to utf-8"
            )
        out.append(CheckResult(ok, "Console code page", detail, "ok" if ok else "info"))

    size = console.size((0, 0))
    if size.columns:
        comfortable = size.columns >= 80 and size.lines >= 24
        out.append(
            CheckResult(
                comfortable,
                "Window size",
                f"{size.columns}x{size.lines}" + ("" if comfortable else ": 80x24 or bigger is comfortable"),
                "info" if comfortable else "warn",
            )
        )

    able = console.protocols(env)
    art = able[0]
    chosen = console.graphics_choice(env)
    out.append(
        CheckResult(
            True,
            "Pictures",
            {
                "kitty": "kitty graphics: sharp pictures and the glass background",
                "iterm2": "iTerm2 inline images (wezterm and friends speak it)"
                + (", sixel too" if "sixel" in able else "")
                + " - sharp pictures need kitty or sixel, block pictures otherwise",
                "sixel": "sixel pictures ("
                + ("you set PAWS_GRAPHICS/PAWS_SIXEL" if chosen else "the terminal answered the sixel probe")
                + ")",
                "block": "block pictures - half-block colour, always works. this terminal didn't answer the"
                " sixel probe: set PAWS_GRAPHICS=sixel if it draws sixel anyway",
                "none": "pictures off (PAWS_GRAPHICS=0)",
            }[art],
            "info",
        )
    )

    if shutil.which("clip"):
        out.append(CheckResult(True, "Clipboard", "clip.exe", "ok"))
    else:
        out.append(CheckResult(False, "Clipboard", "no clip.exe: copying falls back to the terminal", "warn"))
    return out


def term_checks(env: Mapping[str, str] | None = None) -> list:
    env = os.environ if env is None else env
    if os.name == "nt":
        return _windows_rows(env)

    out = [CheckResult(True, "Desktop", _session(env), "info")]

    term = current_terminal(env)
    out.append(
        CheckResult(
            True,
            "Terminal",
            f"{term or 'unknown'} (TERM={env.get('TERM', '?')})",
            "info",
        )
    )

    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        out.append(CheckResult(True, "Colours", "24-bit colour", "ok"))
    else:
        out.append(
            CheckResult(
                True,
                "Colours",
                "COLORTERM isn't set, so the background and gradients may look banded",
                "warn",
            )
        )

    good, enc = _utf8()
    if good:
        out.append(CheckResult(True, "Locale", "UTF-8", "ok"))
    else:
        out.append(
            CheckResult(
                False,
                "Locale",
                f"not UTF-8 ({enc or 'unknown'}): art and icons may show as ?. set LANG=en_US.UTF-8 (or C.UTF-8)",
                "warn",
            )
        )

    size = shutil.get_terminal_size((0, 0))
    if size.columns and (size.columns < 80 or size.lines < 24):
        out.append(
            CheckResult(
                False,
                "Window size",
                f"{size.columns}x{size.lines}: 80x24 or bigger is comfortable",
                "warn",
            )
        )

    graphics = "kitty" if term in ("kitty", "ghostty") else "block"
    out.append(
        CheckResult(
            True,
            "Pictures",
            {
                "kitty": "kitty graphics: sharp pictures and the glass background",
                "block": "block pictures (sharp ones need kitty or a sixel terminal)",
            }[graphics],
            "info",
        )
    )

    wayland = (env.get("XDG_SESSION_TYPE") == "wayland") or bool(env.get("WAYLAND_DISPLAY"))
    have = [t for t in (("wl-copy",) if wayland else ("xclip", "xsel")) if shutil.which(t)]
    if not have and not (wayland and shutil.which("xclip")):
        hints = pkgmgr.install_hints("wl-clipboard" if wayland else "xclip")
        how = hints[0] if hints else "install " + ("wl-clipboard" if wayland else "xclip")
        out.append(
            CheckResult(
                False,
                "Clipboard",
                f"no clipboard tool: copying tickets falls back to the terminal. {how}",
                "warn",
            )
        )
    return out
