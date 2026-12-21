from __future__ import annotations

import json

NAME = "library"


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME, help="what's installed and what your account owns, as data", parents=[common]
    )
    p.add_argument("--installed", action="store_true", help="only the installed games")
    p.add_argument("--owned", action="store_true", help="only the owned appids")


def run(args) -> int:
    from ...steam.library import installed_games, library_paths, owned_appids

    installed = installed_games()
    owned = owned_appids()
    libraries = [str(p) for p in library_paths()]
    payload = {
        "installed": [{"appid": a, "name": n} for a, n in sorted(installed.items(), key=lambda r: r[1].lower())],
        "owned": sorted(owned, key=int),
        "libraries": libraries,
    }
    if args.json:
        print(json.dumps(payload))
        return 0
    if args.owned:
        print("\n".join(payload["owned"]))
        return 0
    if args.installed or not (args.installed or args.owned):
        print(f"{'appid':<10} game")
        for row in payload["installed"]:
            print(f"{row['appid']:<10} {row['name']}")
    if not args.installed:
        print(f"\n{len(owned)} owned appid(s) across {len(libraries)} library folder(s)")
        for folder in libraries:
            print(f"  {folder}")
    return 0
