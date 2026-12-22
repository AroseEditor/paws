"""installing the symbols (nerd) font on windows, per user, without admin.

a font is "installed" for a user when the file sits in %LocalAppData%\\Microsoft\\Windows\\Fonts
and HKCU's Fonts key names it - that's what makes terminals and editors offer it. the machine
wide folder (C:\\Windows\\Fonts) is read too, so a font someone else installed still counts.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from ..fonts import FAMILY
from .folders import local_appdata

FONTS_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\Fonts"


def user_dir() -> Path:
    return local_appdata() / "Microsoft" / "Windows" / "Fonts"


def system_dir() -> Path:
    import os

    return Path(os.environ.get("WINDIR") or r"C:\Windows") / "Fonts"


def _winreg():
    try:
        import winreg
    except ImportError:  # linux, where the tests still import this
        return None
    return winreg


def registered_names(hive: str = "HKEY_CURRENT_USER") -> list[str]:
    """the value names in a Fonts key, e.g. 'Symbols Nerd Font Mono (TrueType)'"""
    winreg = _winreg()
    if winreg is None:
        return []
    names: list[str] = []
    try:
        with winreg.OpenKey(getattr(winreg, hive), FONTS_KEY) as key:
            index = 0
            while True:
                try:
                    name, _value, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                names.append(name)
                index += 1
    except OSError:
        return []
    return names


def font_files() -> list[Path]:
    out: list[Path] = []
    for directory in (user_dir(), system_dir()):
        try:
            out += [p for p in directory.iterdir() if p.suffix.lower() in (".ttf", ".otf", ".ttc")]
        except OSError:
            continue
    return out


def installed() -> bool:
    """whether any nerd font is installed - the same question fc-list answers on linux"""
    if any("nerd font" in name.lower() for name in registered_names() + registered_names("HKEY_LOCAL_MACHINE")):
        return True
    return any("nerd" in p.name.lower() for p in font_files())


def register(path: Path) -> bool:
    """name the font in HKCU's Fonts key. per-user fonts store their full path there"""
    winreg = _winreg()
    if winreg is None:
        return False
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, FONTS_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, f"{FAMILY} (TrueType)", 0, winreg.REG_SZ, str(path))
    except OSError:
        return False
    return True


def install(font: Path) -> tuple[bool, str]:
    """copy the font into the per-user folder and register it. (ok, a line to show)"""
    target = user_dir() / font.name
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(font, target)
    except OSError as error:
        return False, f"couldn't copy the icon font to {target} ({error}) - paws uses plain symbols instead"
    if not register(target):
        return False, f"copied {target} but couldn't register it - add it by hand or paws uses plain symbols"
    return (
        True,
        f"installed {FAMILY} in {target.parent} - pick it in your terminal's font settings to see the icons",
    )
