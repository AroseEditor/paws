from __future__ import annotations

import importlib

NAMES = (
    "menu",
    "doctor",
    "info",
    "add",
    "remove",
    "activate",
    "drop",
    "edit",
    "sls",
    "plugins",
    "cloud",
    "farm",
    "library",
    "quick",
    "config",
    "commands",
    "arcade",
    "steam",
    "alias",
    "desktop",
    "tickets",
    "keys",
    "vdf",
    "art",
    "settings",
    "update",
    "uninstall",
    "launch",
    "notify",
    "fix",
    "backups",
)


def load(name: str):
    return importlib.import_module(f"{__name__}.{name}")


def __getattr__(name: str):
    if name == "COMMANDS":
        mods = [importlib.import_module(f"{__name__}.{n}") for n in NAMES]
        commands = {m.NAME: m for m in mods}
        globals()["COMMANDS"] = commands
        return commands
    raise AttributeError(name)
