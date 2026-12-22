"""opening paws in its own window on windows: windows terminal when it's there, else a plain console window.
no shell strings in between (cmd's quoting rules would eat paths with spaces), paws keeps the window open
itself on an error via PAWS_HOLD.

also where paws works out which shell and terminal it was started from, so the doctor can say
"powershell 5.1 in the old console" instead of guessing.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping

from ..launch.argv import TITLE

NEW_CONSOLE = 0x00000010  # CREATE_NEW_CONSOLE
HOLD = "PAWS_HOLD"

ORDER = ("wt", "console")

TERMINALS = {
    "wt": "Windows Terminal",
    "vscode": "the VS Code terminal",
    "conemu": "ConEmu",
    "console": "the windows console (conhost)",
}

SHELLS = {
    "cmd": "cmd.exe",
    "powershell": "Windows PowerShell 5.1",
    "pwsh": "PowerShell 7+",
    "bash": "bash (git bash / msys)",
}


def current_terminal(env: Mapping[str, str]) -> str | None:
    if env.get("WT_SESSION"):
        return "wt"
    if (env.get("TERM_PROGRAM") or "").lower() == "vscode":
        return "vscode"
    if env.get("ConEmuANSI"):
        return "conemu"
    return "console" if env.get("COMSPEC") or env.get("PROMPT") is not None or env.get("PSModulePath") else None


def describe(name: str | None) -> str:
    return TERMINALS.get(name or "", name or "unknown")


def shell_name(env: Mapping[str, str]) -> str:
    """which shell started paws. powershell's version shows in PSModulePath: 7 puts a
    ...\\PowerShell\\7\\Modules in it, 5.1 only ever says WindowsPowerShell."""
    modules = (env.get("PSModulePath") or "").lower()
    if modules:
        if "\\powershell\\7\\" in modules or (
            "\\powershell\\modules" in modules and "windowspowershell" not in modules
        ):
            return "pwsh"
        return "powershell"
    if env.get("MSYSTEM") or ((env.get("SHELL") or "").lower().endswith("bash") and env.get("TERM")):
        return "bash"
    if env.get("PROMPT") is not None or env.get("COMSPEC"):
        return "cmd"
    return ""


def shell_label(env: Mapping[str, str]) -> str:
    name = shell_name(env)
    return SHELLS.get(name, name or "unknown")


def installed(name: str, env: Mapping[str, str] | None = None) -> bool:
    if name == "console":
        return True
    return bool(shutil.which(name, path=(env or {}).get("PATH")))


def candidates(env: Mapping[str, str], wanted: list[str | None]) -> list[str]:
    out = []
    for name in [*wanted, *ORDER]:
        if name and name not in out and installed(name, env):
            out.append(name)
    return out


def build_argv(terminal: str, argv: list[str]) -> list[str]:
    if terminal == "wt":
        return ["wt", "--title", TITLE, *argv]
    return list(argv)


def creation_flags(terminal: str) -> int:
    return NEW_CONSOLE if terminal == "console" else 0
