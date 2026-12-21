from __future__ import annotations

import json
import sys

from ...config import editing
from ...config.schema import SECTIONS

NAME = "config"


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME,
        help="SLSsteam's config.yaml, without opening the editor: list, get, set, rows",
        parents=[common],
    )
    sp = p.add_subparsers(dest="config_command")
    sp.add_parser("list", parents=[common], help="every key with its current value")
    sp.add_parser("sections", parents=[common], help="every key with its type and description")
    get = sp.add_parser("get", parents=[common], help="one key's value")
    get.add_argument("key")
    setp = sp.add_parser("set", parents=[common], help="set a scalar key")
    setp.add_argument("key")
    setp.add_argument("value", nargs="+")
    reset = sp.add_parser("reset", parents=[common], help="put a scalar key back at its default")
    reset.add_argument("key")
    rows = sp.add_parser("rows", parents=[common], help="the rows of a list/map section")
    rows.add_argument("key")
    add = sp.add_parser("add-row", parents=[common], help="add a row to a list/map section")
    add.add_argument("key")
    add.add_argument("row", nargs="+")
    rem = sp.add_parser("remove-row", parents=[common], help="remove a row from a list/map section")
    rem.add_argument("key")
    rem.add_argument("row", nargs="+")
    return p


def _known(key: str) -> None:
    if key not in SECTIONS["sections"]:
        raise ValueError(f"unknown config key {key!r} - `paws config list` shows them")


def _meta(key: str) -> dict:
    return {
        "key": key,
        "type": editing.SECTIONS["sections"][key]["type"],
        "desc": editing.SECTIONS["sections"][key].get("desc", ""),
        "group": editing.group_of(key),
        "mode": editing.mode(key),
    }


def run(args) -> int:
    action = getattr(args, "config_command", None) or "list"
    try:
        if action == "list":
            rows = [{**_meta(k), "value": editing.summary(k)} for k, _t, _d in editing.section_meta()]
            if args.json:
                print(json.dumps(rows))
            else:
                for row in rows:
                    print(f"{row['key']:<24} {row['value']}")
            return 0
        if action == "sections":
            rows = [_meta(k) for k, _t, _d in editing.section_meta()]
            if args.json:
                print(json.dumps(rows))
            else:
                for row in rows:
                    print(f"{row['key']:<24} {row['type']:<10} {row['desc']}")
            return 0
        if action == "get":
            _known(args.key)
            value = editing.current(args.key)
            if args.json:
                print(json.dumps({**_meta(args.key), "value": value, "summary": editing.summary(args.key)}))
            else:
                print(value)
            return 0
        if action == "set":
            _known(args.key)
            editing.set_value(args.key, " ".join(args.value))
            if args.json:
                print(json.dumps({**_meta(args.key), "value": editing.current(args.key)}))
            else:
                print(f"{args.key}: {editing.summary(args.key)}")
            return 0
        if action == "reset":
            _known(args.key)
            value = editing.reset(args.key)
            print(json.dumps({"key": args.key, "value": value}) if args.json else f"{args.key}: {value}")
            return 0
        if action == "rows":
            _known(args.key)
            rows = editing.block_rows(args.key)
            print(json.dumps(rows) if args.json else "\n".join(rows))
            return 0
        if action == "add-row":
            _known(args.key)
            line = editing.add_row(args.key, " ".join(args.row))
            print(json.dumps({"ok": True, "line": line}) if args.json else f"added: {line.strip()}")
            return 0
        if action == "remove-row":
            _known(args.key)
            gone = editing.remove_row(args.key, " ".join(args.row))
            print(json.dumps({"ok": gone}) if args.json else ("removed" if gone else "that row wasn't there"))
            return 0
    except (ValueError, KeyError, OSError) as error:
        print(f"paws config: {error}", file=sys.stderr)
        return 1
    print(f"paws config: unknown action {action}", file=sys.stderr)
    return 2
