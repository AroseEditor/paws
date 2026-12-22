from __future__ import annotations

import os
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from .paths import HOME
from .windows import IS_WINDOWS

PAWS_PY = Path(__file__).resolve().parent.parent / "main.py"
MARK = "# added by paws"
# windows: cmd and powershell are what people type into. windows terminal hosts either, and the
# git bash / msys shell runs the sh shim paws writes next to the cmd one
SHELLS = ("cmd", "powershell") if IS_WINDOWS else ("fish", "zsh", "bash")


def _runtime():
    venv = Path(__file__).resolve().parent.parent / (".venv/Scripts/python.exe" if IS_WINDOWS else ".venv/bin/python")
    return str(venv) if venv.exists() else sys.executable


def _script(python: Path) -> Path:
    if IS_WINDOWS:  # a venv keeps paws.exe beside python.exe, a normal python install keeps it in Scripts\
        return next((p for p in (python.parent / "paws.exe", python.parent / "Scripts" / "paws.exe") if p.exists()),
                    python.parent / "paws.exe")  # fmt: skip
    return python.parent / "paws"


def _launch_parts() -> list[str]:
    """the argv that starts this paws: the console script when there is one, else main.py, else -m"""
    python = Path(_runtime())
    script = _script(python)
    if script.exists():
        return [str(script)]
    if PAWS_PY.exists():
        return [str(python), str(PAWS_PY)]
    return [str(python), "-m", "paws"]


NAME_OK = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,31}")


def valid_name(name: str) -> bool:
    return bool(NAME_OK.fullmatch(name))


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _cmd_quote(value: str) -> str:
    return '"' + str(value).replace('"', '""') + '"'


def snippet(shell: str, name: str = "paws") -> str:
    parts = _launch_parts()
    if shell == "fish":
        return f"function {name}\n    {shlex.join(parts)} $argv\nend\n"
    if shell in ("zsh", "bash"):
        return f'{name}() {{ {shlex.join(parts)} "$@"; }}\n'
    if shell == "powershell":
        return f"function {name} {{ & {' '.join(_ps_quote(p) for p in parts)} @args }}\n"
    if shell == "cmd":
        return f"doskey {name}={' '.join(_cmd_quote(p) for p in parts)} $*\n"
    if shell == "use":
        return shlex.join(parts)
    return f"# not supported: {shell}; use: {shlex.join(parts)}"


def my_shell() -> str:
    if IS_WINDOWS:
        from .windows import terminal

        return "cmd" if terminal.shell_name(os.environ) == "cmd" else "powershell"
    name = Path(os.environ.get("SHELL", "")).name
    return name if name in SHELLS else "bash"


def install_function(shell: str, name: str = "paws") -> PathResult:
    if shell not in SHELLS:
        raise ValueError(f"don't know how to set up {shell}")
    if not valid_name(name):
        raise ValueError("the command name can use letters, digits, - and _ (and can't start with a digit)")
    if shell == "cmd":
        # cmd has no functions to persist. the shim on PATH is the only thing it honours
        return _install_windows_path()
    text = snippet(shell, name)
    if shell == "powershell":
        return _install_powershell_function(name, text)
    if shell == "fish":
        f = HOME / ".config/fish/functions" / f"{name}.fish"
        if f.exists() and f.read_text().endswith(text):
            return PathResult(shell, f, False, f"`{name}` is already there")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"{MARK}: starts paws. delete this file to undo.\n{text}")
        return PathResult(shell, f, True, f"wrote `{name}`")
    f = _rc_file(shell)
    have = f.read_text() if f.exists() else ""
    if text.strip() in have:
        return PathResult(shell, f, False, f"`{name}` is already there")
    with f.open("a") as fh:
        fh.write(f"\n{MARK}: starts paws\n{text}")
    return PathResult(shell, f, True, f"added `{name}`")


@dataclass
class PathResult:
    shell: str
    file: Path
    changed: bool
    note: str


def powershell_profiles() -> list[Path]:
    """windows powershell 5.1 always, powershell 7 too when it's been used (its folder exists)"""
    from .windows.registry import shell_folder

    documents = Path(shell_folder("Personal") or HOME / "Documents")
    out = [documents / "WindowsPowerShell" / "Microsoft.PowerShell_profile.ps1"]
    if (documents / "PowerShell").is_dir():
        out.append(documents / "PowerShell" / "Microsoft.PowerShell_profile.ps1")
    return out


def _install_powershell_function(name, text):
    changed = []
    for f in powershell_profiles():
        have = f.read_text() if f.exists() else ""
        if text.strip() in have:
            continue
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a") as fh:
            fh.write(f"\n{MARK}: starts paws\n{text}")
        changed.append(f)
    file = (changed or powershell_profiles())[0]
    if not changed:
        return PathResult("powershell", file, False, f"`{name}` is already there")
    # windows ships with profile scripts blocked, the PATH fix works without one
    return PathResult(
        "powershell", file, True, f"added `{name}` (needs `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`)"
    )


def windows_bin_dir() -> Path:
    """where paws puts the cmd / sh shims when there is no paws.exe to put on PATH"""
    from .windows.folders import local_appdata

    return local_appdata() / "paws" / "bin"


def cmd_shim(parts: list[str] | None = None) -> str:
    """a .cmd that starts paws with every argument passed through. cmd resolves it by PATHEXT,
    and so do powershell and windows terminal, which is why one shim covers all of them"""
    return "@echo off\r\n" + " ".join(_cmd_quote(p) for p in (parts or _launch_parts())) + " %*\r\n"


def sh_shim(parts: list[str] | None = None) -> str:
    """the same for git bash / msys, which runs the extensionless file"""
    return "#!/bin/sh\nexec " + shlex.join(parts or _launch_parts()) + ' "$@"\n'


def install_shims(name: str = "paws") -> list[Path]:
    directory = windows_bin_dir()
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for filename, text in ((f"{name}.cmd", cmd_shim()), (name, sh_shim())):
        path = directory / filename
        path.write_bytes(text.encode("utf-8"))
        written.append(path)
    return written


def _install_windows_path():
    """one PATH entry for every windows shell: cmd, powershell 5.1 / 7, windows terminal and
    their admin variants all resolve `paws` from PATH. Elevated, the machine PATH gets it too,
    so an admin shell started for another account still finds it"""
    from .windows import registry

    script = _script(Path(_runtime()))
    extra = []
    if script.exists():
        folder = script.parent
    else:
        written = install_shims()
        folder = windows_bin_dir()
        extra = [f"wrote {', '.join(p.name for p in written)} there"]
    changed = registry.add_to_user_path(str(folder))
    notes = ["added it to your PATH" if changed else "it's already on your PATH", *extra]
    if extra:
        changed = True  # the shims are new even when PATH already had the folder
    try:
        from .windows.console import is_elevated

        if is_elevated():
            try:
                machine = registry.add_to_machine_path(str(folder))
                notes.append(
                    "added it to the machine PATH too" if machine else "it's on the machine PATH too"
                )
            except OSError as error:
                notes.append(f"couldn't change the machine PATH ({error}) - your own PATH still covers this account")
    except Exception:
        pass
    return PathResult("powershell", folder, changed, "; ".join(notes))


def _rc_file(shell):
    return HOME / (".zshrc" if shell == "zsh" else ".bashrc")


def _install_fish():
    f = HOME / ".config/fish/conf.d/paws.fish"
    if f.exists():
        return PathResult("fish", f, False, "already set up")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        f"{MARK}: puts ~/.local/bin on fish's PATH so `paws` works. delete this file to undo.\nfish_add_path -g $HOME/.local/bin\n"
    )
    return PathResult("fish", f, True, "wrote it")


def _install_rc(shell):
    f = _rc_file(shell)
    text = f.read_text() if f.exists() else ""
    if ".local/bin" in text:
        return PathResult(shell, f, False, "~/.local/bin is already on PATH there")
    with f.open("a") as fh:
        fh.write(f'\n{MARK}: puts ~/.local/bin on PATH so `paws` works\nexport PATH="$HOME/.local/bin:$PATH"\n')
    return PathResult(shell, f, True, "added a PATH line")


def install_path(shell: str) -> PathResult:
    if shell not in SHELLS:
        raise ValueError(f"don't know how to set up {shell}")
    if IS_WINDOWS:
        return _install_windows_path()
    return _install_fish() if shell == "fish" else _install_rc(shell)


def shells_in_use() -> list[str]:
    if IS_WINDOWS:
        return ["powershell"]
    found = []
    if (HOME / ".config/fish").is_dir():
        found.append("fish")
    for sh in ("zsh", "bash"):
        if _rc_file(sh).exists():
            found.append(sh)
    return found
