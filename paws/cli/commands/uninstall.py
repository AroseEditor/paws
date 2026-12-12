from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "uninstall"


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME,
        help="remove paws from this computer (your config and SLSsteam stay unless --purge)",
        parents=[common],
    )
    p.add_argument("--purge", action="store_true", help="also remove paws' own config, settings and backups")
    p.add_argument("--dry-run", action="store_true", help="show what would go, remove nothing")
    p.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")


def _inside(child: Path, parent: Path) -> bool:
    try:
        Path(child).resolve().relative_to(Path(parent).resolve())
        return True
    except (ValueError, OSError):
        return False


def _venv() -> Path | None:
    prefix = Path(sys.prefix)
    return prefix if prefix != Path(sys.base_prefix) else None


def _checkout_of(venv: Path | None) -> Path | None:
    """a venv inside a git checkout is a developer setup: its parent is a repo, not an install folder"""
    if venv is None:
        return None
    for candidate in (venv.parent, venv.parent.parent):
        if (candidate / "pyproject.toml").is_file() and (candidate / "paws").is_dir():
            return candidate
    return None


def _command() -> Path | None:
    from ...paths import HOME
    from ...windows import IS_WINDOWS

    names = ("paws.exe", "paws") if IS_WINDOWS else ("paws",)
    for name in names:
        p = HOME / ".local/bin" / name
        if p.exists() or p.is_symlink():
            return p
    found = shutil.which("paws")
    return Path(found) if found else None


def _plan(purge: bool) -> dict:
    from ... import appentry
    from ...paths import HOME, paws_home
    from ...util import pkgmgr

    venv = _venv()
    checkout = _checkout_of(venv)
    env = venv.parent if venv is not None and checkout is None else None
    command = _command()
    owned = False
    other = None
    if command is not None:
        try:
            owner = pkgmgr.owner_of(command.resolve())
        except (OSError, ValueError):
            owner = None
        if owner is not None:
            owned = True
            command = None  # the package manager owns it: it has to be the one to remove it
        elif env is None or not _inside(command, env):
            other = command  # a paws from somewhere else, not ours to delete
            command = None
    icons = [appentry.icon_file(n) for n in appentry.SIZES]
    icons = [i for i in icons if i.exists()]
    remove_now = []
    if not owned:  # a package's files are the package manager's to remove
        if command is not None:
            remove_now.append(("command", command))
        if appentry.desktop_file().exists() or icons:
            remove_now.append(("app entry + icons", appentry.desktop_file()))
        if appentry.shortcut_file().exists():
            remove_now.append(("desktop shortcut", appentry.shortcut_file()))
    remove_later = []
    if env is not None and env.exists():
        remove_later.append(("environment", env))
    if purge and paws_home().exists():
        remove_later.append(("config, settings and backups", paws_home()))
    kept = []
    if not purge and paws_home().exists():
        kept.append(f"{paws_home()} (settings, backups - use --purge)")
    kept.append(f"{HOME / '.config/SLSsteam'} (your games, keys and tickets)")
    if checkout is not None:
        kept.append(f"{checkout} (the checkout you run from)")
    if other is not None:
        if checkout is not None and _inside(other, checkout):
            kept.append(f"{other} (the command link into your checkout)")
        else:
            kept.append(f"{other} (belongs to another paws install)")
    return {
        "venv": venv,
        "checkout": checkout,
        "remove_now": remove_now,
        "remove_later": remove_later,
        "kept": kept,
        "managed": owned,
    }


def _show(plan: dict) -> None:
    print("paws uninstall")
    if plan["remove_now"] or plan["remove_later"]:
        print("  will remove")
        for what, path in plan["remove_now"] + plan["remove_later"]:
            print(f"    {what:<28} {path}")
    else:
        print("  nothing to remove: paws isn't installed here")
    if plan["kept"]:
        print("  kept")
        for line in plan["kept"]:
            print(f"    {line}")
    if plan["managed"]:
        print("  paws on your PATH belongs to a package manager: remove it with that (e.g. pacman -R paws)")


def _after_exit(paths: list[Path]) -> str | None:
    """a running paws can't delete the environment it runs from: a short-lived shell does it after it exits"""
    if not paths:
        return None
    if sys.platform == "win32":
        return "close paws, then delete: " + ", ".join(str(p) for p in paths)
    script = "sleep 1; rm -rf " + " ".join(shlex.quote(str(p)) for p in paths)
    try:
        subprocess.Popen(
            ["sh", "-c", script],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as error:
        return f"couldn't start the cleanup ({error}); after closing paws, delete: " + ", ".join(map(str, paths))
    return None


def _remove(plan: dict) -> tuple[list[str], list[tuple[str, str]]]:
    from ... import appentry

    removed: list[str] = []
    failed: list[tuple[str, str]] = []
    for what, path in plan["remove_now"]:
        try:
            if what.startswith("app entry"):
                result = appentry.uninstall()
                if result.ok:
                    removed.append(f"{what}: {result.note}")
                else:
                    failed.append((what, result.note))
                continue
            path.unlink()
            removed.append(f"{what}: {path}")
        except OSError as error:
            failed.append((f"{what}: {path}", str(error)))
    if plan["remove_later"]:
        paths = [path for _what, path in plan["remove_later"]]
        problem = _after_exit(paths)
        if problem is None:
            for what, path in plan["remove_later"]:
                removed.append(f"{what}: {path} (after paws exits)")
        else:
            failed.append(("cleanup after exit", problem))
    return removed, failed


def run(args) -> int:
    from ... import helpful

    plan = _plan(args.purge)
    if args.json:
        data = {
            "dry_run": args.dry_run,
            "remove": [{"what": w, "path": str(p)} for w, p in plan["remove_now"] + plan["remove_later"]],
            "kept": plan["kept"],
        }
        if not args.dry_run:
            removed, failed = _remove(plan) if (plan["remove_now"] or plan["remove_later"]) else ([], [])
            data.update(
                removed=removed,
                failed=[{"what": w, "why": e, "hint": helpful.explain(e)} for w, e in failed],
            )
        print(json.dumps(data))
        return 0 if not data.get("failed") else 1
    _show(plan)
    if not (plan["remove_now"] or plan["remove_later"]):
        return 0
    if args.dry_run:
        print("\n  dry run: nothing was removed")
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("paws: nothing removed - pass --yes to do it without a prompt", file=sys.stderr)
            return 1
        answer = input("\n  remove these? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("  nothing removed")
            return 0
    removed, failed = _remove(plan)
    print()
    for line in removed:
        print(f"  removed   {line}")
    for what, error in failed:
        print(f"  failed    {what}: {error}")
        hint = helpful.explain(error)
        if hint:
            print(f"            -> {hint}")
    if not failed:
        print("\n  done. anything under kept is still there; delete the folder you installed from whenever you like.")
    return 1 if failed else 0
