from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

NAME = "vdf"


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")

# name -> (relative path, what it holds, deleting it is safe for Steam)
_ENTRIES = (
    ("config", "config/config.vdf", "settings, libraries, cached depot keys", False),
    ("libraryfolders", "config/libraryfolders.vdf", "the libraries Steam knows", False),
    ("loginusers", "config/loginusers.vdf", "saved accounts", False),
    ("appinfo", "appcache/appinfo.vdf", "app metadata cache", True),
    ("appinfo-dir", "appcache/appinfo", "app metadata cache (current layout)", True),
    ("packageinfo", "appcache/packageinfo.vdf", "package cache", True),
)


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME, help="list Steam's vdf/cache files, back them up or reset the safe ones", parents=[common]
    )
    sp = p.add_subparsers(dest="vdf_command")
    sp.add_parser("list", parents=[common], help="what is there and what deleting it would cost (default)")
    sp.add_parser("backup", parents=[common], help="copy them all into paws' backup folder")
    reset = sp.add_parser("reset", parents=[common], help="back up and delete one cache (Steam closed)")
    reset.add_argument("names", nargs="+", help="cache names from `paws vdf list` that are marked resettable")
    return p


def _steam_root() -> Path | None:
    from ...steam.find import find_steam

    st = find_steam()
    return Path(st.root) if st and st.root else None


def _rows(root: Path):
    rows = []
    for name, rel, role, safe in _ENTRIES:
        path = root / rel
        if path.exists():
            size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else path.stat().st_size
            rows.append({"name": name, "path": str(path), "role": role, "resettable": safe, "size": size})
    return rows


def run(args) -> int:
    from ...steam.process import is_running
    from ...util import backup

    command = getattr(args, "vdf_command", None) or "list"
    root = _steam_root()
    if root is None:
        print("paws: no Steam install found", file=sys.stderr)
        return 1

    rows = _rows(root)

    if command == "list":
        if args.json:
            print(json.dumps(rows))
            return 0
        for row in rows:
            tag = "resettable" if row["resettable"] else "keep"
            print(f"{row['name']:14} {row['size']:>12} B  {tag:10} {row['role']}")
        return 0

    if command == "backup":
        saved = []
        for row in rows:
            path = Path(row["path"])
            if path.is_dir():
                dest = backup.BACKUP_ROOT / f"{row['name']}-{_stamp()}"
                shutil.copytree(path, dest, dirs_exist_ok=True)
                saved.append(str(dest))
            else:
                saved.append(str(backup.backup_file(path)))
        if args.json:
            print(json.dumps(saved))
        else:
            print(f"backed up {len(saved)} file(s)")
        return 0

    if command == "reset":
        if is_running():
            print("paws: close Steam first, it holds these files open and rewrites them on exit", file=sys.stderr)
            return 1
        by_name = {row["name"]: row for row in rows}
        done = []
        for name in args.names:
            row = by_name.get(name)
            if row is None:
                print(f"paws: {name} is not there", file=sys.stderr)
                continue
            if not row["resettable"]:
                print(f"paws: {name} holds {row['role']} - not deleting it (back it up instead)", file=sys.stderr)
                continue
            path = Path(row["path"])
            if path.is_dir():
                dest = backup.BACKUP_ROOT / f"{name}-{_stamp()}"
                shutil.copytree(path, dest, dirs_exist_ok=True)
                shutil.rmtree(path)
            else:
                backup.backup_file(path)
                path.unlink()
            done.append(name)
        if args.json:
            print(json.dumps(done))
        else:
            print("reset: " + (", ".join(done) if done else "nothing") + " - Steam rebuilds them on the next start")
        return 0

    return 0
