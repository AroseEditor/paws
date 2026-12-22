"""the windows side of paws. same tool, same menus: these are just the bits windows does differently
(folders, the registry, steam.exe, the console window, shortcuts, the symbols font). SLSsteam itself is
linux only; its windows ports (Crack Steam, HubCapTools, OpenValve) live in port.py. everything here is
safe to import on linux too"""

from __future__ import annotations

import sys

IS_WINDOWS = sys.platform == "win32"

__all__ = ["IS_WINDOWS"]
