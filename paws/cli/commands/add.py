from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from ... import drop, games
from ...manifest import load_bundle
from ...textdrop import parse_text

NAME = "add"

# suffixes a dropped file can have and still be something paws knows what to do with
PATH_SUFFIXES = (
    ".lua",
    ".key",
    ".manifest",
    ".zip",
    ".rar",
    ".7z",
    ".tar",
    ".gz",
    ".zst",
    ".txt",
    ".csv",
    ".list",
    ".ini",
)


def _looks_like_path(value: str) -> bool:
    """a file dropped on the terminal arrives as its (quoted) path in argv. a drive letter, a
    slash or an existing file is a path; a store link or a bare app id is not"""
    if not value or value.strip().isdigit() or re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I):
        return False
    path = Path(value).expanduser()
    if path.exists():
        return True
    return bool(re.search(r"[\\/]|^[A-Za-z]:", value)) or path.suffix.lower() in PATH_SUFFIXES


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME,
        help="add games: appids, a list file (or - for stdin, e.g. pasted dlc page text), or a .lua/.manifest/.key/.zip",
        parents=[common],
    )
    p.add_argument(
        "appids",
        nargs="*",
        help="Steam AppIds (one or many), or files dropped on the terminal (.lua/.manifest/.key/.zip/...)",
    )
    p.add_argument("--name", default="", help="name for the comment beside a single game")
    p.add_argument(
        "--file",
        nargs="+",
        type=Path,
        metavar="FILE",
        help="drop one or more .lua/.manifest/.key/.zip files to import",
    )
    p.add_argument("--list", metavar="FILE", help="a text file (or - for stdin) with ids, links or a copied dlc page")
    p.add_argument(
        "--lookup", action="store_true", help="look names up on the store for ids that have none (needs internet)"
    )
    p.add_argument(
        "--missing", action="store_true", help="add every game the config has keys, manifests or an id for, right now"
    )
    p.add_argument("--dry-run", action="store_true", help="show what would be added, change nothing")


def read_list(source: str) -> str:
    return sys.stdin.read() if source == "-" else Path(source).read_text(errors="replace")


def _bulk(args, parsed):
    if parsed.kind == "depots":
        print("that's a depot list, not apps. nothing added", file=sys.stderr)
        return 1
    if not parsed.items:
        print("no app ids found", file=sys.stderr)
        return 2
    names = games.lookup_names([i.id for i in parsed.items if not i.name]) if args.lookup else {}
    plans = games.plans_from(parsed, names)
    if args.dry_run:
        for p in plans:
            print(f"would add {p.appid}  # {p.names.get(p.appid) or p.name}")
            for a in p.additional_apps[1:]:
                print(f"would add {a}  # {p.names.get(a, '')}")
        return 0
    result = games.apply_bulk(plans)
    if args.json:
        print(json.dumps(result))
    else:
        from ... import helpful

        if result["added"]:
            head = f"added {result['added']} new entr{'y' if result['added'] == 1 else 'ies'} for {result['games']} game(s)"
        elif result["errors"]:
            head = f"nothing was added ({result['games']} game(s) tried)"
        else:
            head = f"nothing new: all {result['games']} game(s) were already there"
        print(head + (f", {len(result['errors'])} problem(s)" if result["errors"] else ""))
        for error in result["errors"][:10]:
            print(f"  ! {helpful.with_hint(error)}")
    return 1 if result["errors"] else 0


def run(args) -> int:
    try:
        return _run(args)
    except OSError as error:
        print(f"paws add: {error}", file=sys.stderr)
        return 1


def _fill_from_store(plan) -> None:
    """a bare `paws add 620` used to write `# 620` and no package at all, because only the store
    search paths asked for those. best-effort: offline leaves the plan exactly as it was."""
    if plan.name and plan.packages:
        return
    from ...sources.base import SourceError

    try:
        from ...sources import from_store

        info = from_store(plan.appid)
    except (ImportError, OSError, SourceError):
        return
    plan.name = plan.name or (info.name or "")
    if not plan.packages:
        plan.packages = [str(p) for p in (info.packages or [])]
    plan.names.setdefault(str(plan.appid), plan.name)


def _missing(args) -> int:
    from ...games import background

    if args.dry_run:
        for appid, name in background.missing_games().items():
            print(f"would add {appid}  # {name}")
        return 0
    added = background.add_missing()
    print(json.dumps(added) if args.json else f"added {len(added)} missing game(s)" + (": " + ", ".join(added) if added else ""))
    return 0


def _paths(args, values: list[Path]) -> int:
    """dropped files, handled exactly like `paws drop` - except a dropped .txt/.csv/.list,
    which is a list of ids or a copied store page and goes through --list's parser"""
    lists = [p for p in values if p.suffix.lower() in drop.LIST_SUFFIXES]
    if lists:
        if len(lists) != len(values):
            print("paws add: a list file can't be mixed with game files in one call", file=sys.stderr)
            return 2
        return _bulk(args, parse_text("\n".join(read_list(str(p)) for p in lists)))
    if args.dry_run:
        for p in values:
            try:
                flat = load_bundle(p).flatten()
            except Exception as error:  # noqa: BLE001 - one unreadable file names itself, the rest still matter
                print(f"{p}: {error}", file=sys.stderr)
                return 1
            print(f"{p}: apps={flat['app_ids']} depots={sorted(flat['depots'])} manifests={flat['manifests']}")
        return 0
    result = drop.import_any(values)
    print(result.title)
    for line in result.lines:
        if line:
            print(f"  {line}")
    return 0 if result.ok else 1


def _stdin_paths(args) -> int | None:
    """nothing given and stdin is a pipe: a dropped path can arrive there too (echo "C:\\x\\a.key" | paws add).
    a line that isn't an existing file is read as text, the same ids a --list file would hold"""
    if sys.stdin.isatty():
        return None
    text = sys.stdin.read()
    if not text.strip():
        return None
    paths = [p for p in drop.paths_in(text) if p.exists()]
    if paths:
        return _paths(args, paths)
    parsed = parse_text(text)
    if parsed.items or parsed.kind == "depots":
        return _bulk(args, parsed)
    print("nothing in that text looked like a game id or a file", file=sys.stderr)
    return 2


def _run(args) -> int:
    if args.missing:
        return _missing(args)
    if args.file:
        return _paths(args, list(args.file))
    if args.list:
        return _bulk(args, parse_text(read_list(args.list)))
    if args.appids:
        paths = [Path(a) for a in args.appids if _looks_like_path(a)]
        if paths and len(paths) != len(args.appids):
            print("paws add: app ids and files can't be mixed in one call", file=sys.stderr)
            return 2
        if paths:
            return _paths(args, paths)
        if len(args.appids) > 1 or not args.appids[0].isdigit():
            return _bulk(args, parse_text("\n".join(args.appids)))
        plan = games.plan_add(args.appids[0], name=args.name)
        _fill_from_store(plan)
    else:
        from_stdin = _stdin_paths(args)
        if from_stdin is not None:
            return from_stdin
        print("need an appid (or --list / --file)", file=sys.stderr)
        return 2
    if args.dry_run:
        for c in plan.changes():
            print(f"would: {c.target} {c.action} {c.detail}")
        return 0
    result = games.apply_plan(plan)
    if args.json:
        print(json.dumps({"plan": [c.__dict__ for c in plan.changes()], "result": result}))
    else:
        from ... import helpful

        label = f"{plan.name} ({plan.appid})" if plan.name else str(plan.appid)
        added = helpful.added_count(result)
        if result["errors"]:
            print(f"{label}: {added} entr{'y' if added == 1 else 'ies'} added, {len(result['errors'])} problem(s)")
        elif added:
            print(f"added {label}: {added} new entr{'y' if added == 1 else 'ies'}")
        elif result["applied"]:
            print(f"{label}: {result['applied']} change(s) applied")
        else:
            print(f"nothing to do: {label} was already there")
        for error in result["errors"]:
            print(f"  ! {helpful.with_hint(error)}")
    return 1 if result.get("free") or result["errors"] else 0
