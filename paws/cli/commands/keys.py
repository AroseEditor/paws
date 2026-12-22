from __future__ import annotations

import json
import sys

NAME = "keys"

_STATE_HELP = {
    "match": "config and Steam cache agree",
    "different": "Steam has another key cached than the config",
    "cached-only": "Steam cached it, the config has no key (owned game or leftover)",
    "config-only": "in the config, Steam never asked for it",
}


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME, help="depot keys: what Steam cached vs what the config says", parents=[common]
    )
    sp = p.add_subparsers(dest="keys_command")

    sp.add_parser("list", parents=[common], help="compare Steam's cached depot keys with config.yaml (default)")
    sp.add_parser("sync", parents=[common], help="write the config's keys into Steam's cache (fixes different/missing)")
    forget = sp.add_parser("forget", parents=[common], help="delete depot keys from Steam's cache")
    forget.add_argument("depots", nargs="+", help="depot ids, or 'cached-only' / 'all'")
    return p


def _print_rows(rows, as_json: bool) -> None:
    if as_json:
        print(json.dumps(rows))
        return
    if not rows:
        print("no depot keys in the config and none cached by Steam")
        return
    for row in rows:
        print(f"{row['depot']:>10}  {row['state']:<12} {_STATE_HELP.get(row['state'], '')}")


def _match(row, selector: str) -> bool:
    if selector == "all":
        return True
    if selector == "cached-only":
        return row["state"] == "cached-only"
    try:
        return row["depot"] == int(selector)
    except ValueError:
        return False


def run(args) -> int:
    from ...steam import depotkeys, vdf
    from ...steam.process import is_running

    command = getattr(args, "keys_command", None) or "list"

    if command == "list":
        _print_rows(depotkeys.compare(), args.json)
        return 0

    if command == "sync":
        rows = depotkeys.compare()
        stale = [str(r["depot"]) for r in rows if r["state"] in ("different", "config-only")]
        if not stale:
            print("nothing to sync")
            return 0
        if is_running():
            print("paws: note Steam is running - it rewrites config.vdf when it exits, so restart Steam afterwards",
                  file=sys.stderr)
        # inject only adds missing keys, a differing one has to go first
        vdf.remove_depot_keys([str(r["depot"]) for r in rows if r["state"] == "different"], backup=False)
        result = vdf.inject_depot_keys({str(r["depot"]): r["configured"] for r in rows if r["state"] in ("different", "config-only")})
        if args.json:
            print(json.dumps(result))
        elif result.get("error"):
            print("paws: " + result["error"], file=sys.stderr)
            return 1
        else:
            print(f"synced {result.get('injected', 0)} depot key(s) into {result.get('path', 'config.vdf')}")
        return 0

    if command == "forget":
        rows = depotkeys.compare()
        wanted = sorted({r["depot"] for r in rows for sel in args.depots if _match(r, sel)})
        if not wanted:
            print("no matching cached depot keys")
            return 0
        result = vdf.remove_depot_keys([str(d) for d in wanted])
        if args.json:
            print(json.dumps(result))
        elif result.get("error"):
            print("paws: " + result["error"], file=sys.stderr)
            return 1
        else:
            print("removed depot key(s) from Steam's cache: " + ", ".join(str(d) for d in wanted))
        return 0

    return 0
