from __future__ import annotations

import os

try:
    import winreg
except ImportError:  # linux
    winreg = None

STEAM_KEYS = (
    ("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"),
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Valve\Steam", "InstallPath"),
)


def read(hive: str, key: str, name: str) -> str | None:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(getattr(winreg, hive), key) as k:
            value, _ = winreg.QueryValueEx(k, name)
    except OSError:
        return None
    return str(value) if value not in (None, "") else None


def steam_path() -> str | None:
    """where steam lives. steam writes SteamPath itself (with / slashes) every time it starts"""
    for hive, key, name in STEAM_KEYS:
        value = read(hive, key, name)
        if value:
            return os.path.normpath(value)
    return None


def steam_exe() -> str | None:
    value = read("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamExe")
    return os.path.normpath(value) if value else None


def shell_folder(name: str) -> str | None:
    value = read("HKEY_CURRENT_USER", r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders", name)
    return os.path.expandvars(value) if value else None


def user_path() -> list[str]:
    value = read("HKEY_CURRENT_USER", "Environment", "Path") or ""
    return [p for p in value.split(";") if p]


def add_to_user_path(folder: str) -> bool:
    """put a folder on the user's own PATH (no admin). False when it was already there"""
    if winreg is None:
        raise OSError("not on windows")
    have = user_path()
    if any(os.path.normcase(os.path.normpath(p)) == os.path.normcase(os.path.normpath(folder)) for p in have):
        return False
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "Path", 0, winreg.REG_EXPAND_SZ, ";".join([*have, folder]))
    broadcast_env_change()
    return True


def machine_path() -> list[str]:
    """the PATH every user and every elevated shell inherits (HKLM, needs admin to change)"""
    if winreg is None:
        return []
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
        ) as k:
            value, _kind = winreg.QueryValueEx(k, "Path")
    except OSError:
        return []
    return [p for p in str(value).split(";") if p]


def add_to_machine_path(folder: str) -> bool:
    """put a folder on the machine PATH, so cmd / powershell / windows terminal find it for every
    account, elevated shells included (their environment comes from the machine, not yours).
    Needs admin; raises OSError when it can't write. False when it was already there"""
    if winreg is None:
        raise OSError("not on windows")
    key = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
    have = machine_path()
    if any(os.path.normcase(os.path.normpath(p)) == os.path.normcase(os.path.normpath(folder)) for p in have):
        return False
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        try:
            _old, kind = winreg.QueryValueEx(k, "Path")
        except OSError:
            kind = winreg.REG_EXPAND_SZ
        winreg.SetValueEx(k, "Path", 0, kind, ";".join([*have, folder]))
    broadcast_env_change()
    return True


# ---- image file execution options: how a launcher becomes steam.exe without touching it ----
# HKCU works for this user without admin, HKLM is every user (needs admin). Both are read,
# HKCU first, because a per-user launcher is what the ports set up by default.

IFEO = r"Software\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"


def ifeo_debugger(image: str = "steam.exe") -> tuple[str, str] | None:
    """(hive, command) of the debugger windows runs instead of the image, or None.
    This is how the SLS launcher takes over steam.exe while the real client stays steam_real.exe"""
    for hive in ("HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE"):
        command = read(hive, rf"{IFEO}\{image}", "Debugger")
        if command:
            return hive, command
    return None


def set_ifeo_debugger(command: str, image: str = "steam.exe", hive: str = "HKEY_CURRENT_USER") -> bool:
    """point an image at a launcher. HKCU needs no admin. True when something changed"""
    if winreg is None:
        raise OSError("not on windows")
    current = ifeo_debugger(image)
    if current is not None and current[0] == hive and current[1] == command:
        return False
    with winreg.CreateKeyEx(getattr(winreg, hive), rf"{IFEO}\{image}", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "Debugger", 0, winreg.REG_SZ, command)
    return True


def clear_ifeo_debugger(image: str = "steam.exe", hive: str | None = None) -> list[str]:
    """take the debugger back off an image. hive=None clears every hive paws can write.
    Returns the hives it actually cleared - one it can't write (HKLM without admin) is left
    for the caller to see with ifeo_debugger() rather than reported as removed"""
    if winreg is None:
        return []
    cleared = []
    for name in ([hive] if hive else ["HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE"]):
        key = rf"{IFEO}\{image}"
        try:
            with winreg.OpenKey(getattr(winreg, name), key, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, "Debugger")
            cleared.append(name)
        except FileNotFoundError:
            continue
        except OSError:
            continue
    return cleared


def broadcast_env_change():
    """tell explorer the env changed so new terminals see the new PATH without a logout"""
    try:
        import ctypes

        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result))
    except Exception:
        pass
