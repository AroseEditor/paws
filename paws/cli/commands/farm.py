from __future__ import annotations

import json
import sys

from ... import farm

NAME = "farm"


def add_parser(subparsers, common):
    p = subparsers.add_parser(NAME, help="farm steam trading cards by idling the games that still have drops", parents=[common])
    sp = p.add_subparsers(dest="farm_command")
    listing = sp.add_parser("list", parents=[common], help="games with card drops left (your public badge page)")
    listing.add_argument("--steamid", help="the account to ask about (default: the signed-in one)")
    running = sp.add_parser("run", parents=[common], help="idle each game for a while, one at a time")
    running.add_argument("appids", nargs="*", help="games to farm (default with --all: everything with drops left)")
    running.add_argument("--all", action="store_true", help="take the list from your badge page")
    running.add_argument("--minutes", type=float, default=30, help="minutes per game (default 30)")
    running.add_argument("--cycles", type=int, default=1, help="go round the list this many times")
    running.add_argument("--steamid", help="with --all: the account to ask about")
    sp.add_parser("status", parents=[common], help="what's being farmed right now")
    sp.add_parser("stop", parents=[common], help="stop a farm started in another terminal")
    return p


def _queue(args) -> list[dict]:
    if args.appids:
        from ...steam.library import installed_games

        names = installed_games()
        return [{"appid": str(a), "name": names.get(str(a), "")} for a in args.appids]
    if args.all:
        return farm.drops(args.steamid)
    raise ValueError("give appids to farm, or --all to use the games with drops left (`paws farm list`)")


def run(args) -> int:
    action = getattr(args, "farm_command", None) or "status"
    try:
        if action == "list":
            rows = farm.drops(args.steamid)
            if args.json:
                print(json.dumps(rows))
                return 0
            if not rows:
                print("no card drops left (or the profile isn't public)")
                return 0
            print(f"{'appid':<10} {'drops':<6} game")
            for row in rows:
                print(f"{row['appid']:<10} {row['drops']:<6} {row['name']}")
            return 0
        if action == "run":
            queue = _queue(args)
            if not queue:
                print("nothing to farm", file=sys.stderr)
                return 1
            farm.run(queue, minutes=args.minutes, cycles=args.cycles)
            return 0
        if action == "status":
            state = farm.load_state()
            if args.json:
                print(json.dumps(state))
                return 0
            if not state.get("running"):
                print("not farming")
                return 0
            current = state.get("current") or {}
            left = max(0.0, state.get("minutes", 0) - (__import__("time").time() - state.get("since", 0)) / 60)
            print(
                f"farming {current.get('appid', '?')} {current.get('name', '')} - about {left:.0f} min left, "
                f"{state.get('index', 0) + 1}/{len(state.get('queue') or [])} in the list"
            )
            return 0
        if action == "stop":
            farm.stop()
            print("stop asked for: the running farm closes the idle helper at its next check")
            return 0
    except (ValueError, OSError) as error:
        print(f"paws farm: {error}", file=sys.stderr)
        return 1
    print(f"paws farm: unknown action {action}", file=sys.stderr)
    return 2
