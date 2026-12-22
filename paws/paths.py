from __future__ import annotations

import os
from pathlib import Path

from .identity import adopt
from .windows import IS_WINDOWS

# under sudo, HOME and the XDG folders point at root: put them back before anything below reads them
adopt()


class _DynamicHome:
    def __truediv__(self, other):
        return Path.home() / other

    def __rtruediv__(self, other):
        return Path(other) / Path.home()

    def __str__(self):
        return str(Path.home())

    def __fspath__(self):
        return str(Path.home())

    def __repr__(self):
        return repr(Path.home())

    def __getattr__(self, name):
        return getattr(Path.home(), name)

    def __eq__(self, other):
        return Path.home() == other

    def __hash__(self):
        return hash(Path.home())


HOME = _DynamicHome()

DATA_DIR = Path(__file__).resolve().parent / "data"


FLATPAK_ID = "com.valvesoftware.Steam"


def paws_home() -> Path:
    """paws' own folder (settings, backups, undo journal, art). ~/.config/paws, or %AppData%/paws on windows"""
    if IS_WINDOWS:
        from .windows.folders import appdata

        return appdata() / "paws"
    return Path.home() / ".config/paws"


def default_config_dir() -> Path:
    if IS_WINDOWS:
        from .windows.folders import appdata

        return appdata() / "SLSsteam"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else HOME / ".config") / "SLSsteam"


def config_dirs() -> list[Path]:
    if IS_WINDOWS:
        # every windows port keeps its config somewhere of its own, in the same priority
        # order windows/port.py detects them: Crack Steam, HubCapTools, OpenValve
        from .windows.folders import appdata

        dirs = [appdata() / "SLSCrackSteam"]
        try:
            from .steam.find import windows_root

            root = windows_root()
            if root is not None:
                dirs.append(root / "config" / "hubcaptools")
        except Exception:
            pass
        dirs.append(default_config_dir())
        seen = set()
        return [d for d in dirs if not (d in seen or seen.add(d))]
    app = HOME / ".var/app" / FLATPAK_ID
    dirs = [
        default_config_dir(),
        HOME / ".config/SLSsteam",
        app / "config/SLSsteam",
        app / ".config/SLSsteam",
        Path("/var/lib/flatpak/app") / FLATPAK_ID / "data/.config/SLSsteam",
    ]
    seen = set()
    return [d for d in dirs if not (d in seen or seen.add(d))]
