from __future__ import annotations

import json
import sys

from ... import cloud

NAME = "cloud"


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME, help="steam cloud redirects: which app's cloud folder a game uses", parents=[common]
    )
    sp = p.add_subparsers(dest="cloud_command")
    sp.add_parser("list", parents=[common], help="the redirects in config.yaml")
    setp = sp.add_parser("set", parents=[common], help="point a game's cloud at another app's folder")
    setp.add_argument("appid")
    setp.add_argument("proxy", help="the appid whose cloud folder it uses")
    setp.add_argument("--name", default="", help="a label for the row")
    rem = sp.add_parser("remove", parents=[common], help="take one redirect out")
    rem.add_argument("appid")
    sp.add_parser("clear", parents=[common], help="take every redirect out")
    paths = sp.add_parser("paths", parents=[common], help="where steam keeps the cloud files")
    paths.add_argument("appid", nargs="?")
    return p


def _rows(args) -> int:
    rows = cloud.entries()
    if args.json:
        print(json.dumps({"entries": rows}))
        return 0
    if not rows:
        print("no cloud redirects: `paws cloud set <appid> <proxy appid>` adds one")
        return 0
    print(f"{'appid':<10} {'uses cloud of':<14} name")
    for e in rows:
        suffix = "" if e["id"] != "0" else "  (every app you don't own)"
        print(f"{e['id']:<10} {e['proxy']:<14} {e['name']}{suffix}")
    return 0


def run(args) -> int:
    action = getattr(args, "cloud_command", None) or "list"
    try:
        if action == "list":
            return _rows(args)
        if action == "set":
            cloud.set_proxy(args.appid, args.proxy, args.name)
            row = next((e for e in cloud.entries() if e["id"] == args.appid), None)
            if args.json:
                print(json.dumps({"ok": True, "entry": row}))
            else:
                print(f"cloud for {args.appid} now goes to {args.proxy}" + (f" ({row['name']})" if row and row["name"] else ""))
            return 0
        if action == "remove":
            gone = cloud.remove_proxy(args.appid)
            if args.json:
                print(json.dumps({"ok": gone, "appid": args.appid}))
            else:
                print(f"removed the redirect for {args.appid}" if gone else f"{args.appid} had no redirect")
            return 0
        if action == "clear":
            gone = cloud.clear()
            if args.json:
                print(json.dumps({"removed": gone}))
            else:
                print(f"removed {len(gone)} redirect(s)" if gone else "there were none")
            return 0
        if action == "paths":
            ids = [args.appid] if args.appid else [e["id"] for e in cloud.entries()] or []
            if not ids:
                print("give an appid: `paws cloud paths 480`")
                return 2
            data = [cloud.effective(i) for i in ids]
            if args.json:
                print(json.dumps(data))
                return 0
            for item in data:
                where = ", ".join(item["dirs"]) or "no cloud folder yet (steam makes it on first save)"
                print(f"{item['appid']}: {where}" + (f"  (redirected to {item['proxy']})" if item["proxy"] else ""))
            return 0
    except (ValueError, OSError) as error:
        print(f"paws cloud: {error}", file=sys.stderr)
        return 1
    print(f"paws cloud: unknown action {action}", file=sys.stderr)
    return 2
