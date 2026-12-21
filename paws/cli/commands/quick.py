from __future__ import annotations

import json
import sys

from ...sls import share, tickets
from ...util import clipboard

NAME = "quick"


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME, help="the Quick activation screen as one command: receive or send tickets", parents=[common]
    )
    sp = p.add_subparsers(dest="quick_command")
    receive = sp.add_parser("receive", parents=[common], help="save a paws. code's tickets and show what they hold")
    receive.add_argument("code", help="the code, or - to read it from stdin")
    receive.add_argument("--no-add", action="store_true", help="only save the tickets, don't add the game")
    send = sp.add_parser("send", parents=[common], help="one code with all of a game's tickets")
    send.add_argument("appid")
    send.add_argument("--no-copy", action="store_true", help="don't put the code on the clipboard")
    show = sp.add_parser("show", parents=[common], help="uid and tickets of a game, plus configs.user.ini")
    show.add_argument("appid")
    return p


def _ini(appid: str) -> str | None:
    try:
        return tickets.user_ini_text(appid)
    except ValueError:
        return None


def run(args) -> int:
    action = getattr(args, "quick_command", None)
    try:
        if action == "receive":
            code = sys.stdin.read() if args.code == "-" else args.code
            saved = share.take_code(code, add_game=not args.no_add)
            appid = saved[0].appid if saved else ""
            uid = next((t.steam_id for t in saved if t.steam_id), "?")
            kinds = ["encrypted" if t.encrypted else "ownership" for t in saved]
            ini = _ini(appid)
            if args.json:
                print(json.dumps({"appid": appid, "steamId": uid, "tickets": kinds, "configs.user.ini": ini}))
            else:
                print(f"appid {appid} · uid {uid} · {', '.join(kinds) or 'no tickets'}")
                if ini:
                    print("\nconfigs.user.ini:\n" + ini)
            return 0
        if action == "send":
            code = share.make_code(args.appid)
            copied = False if args.no_copy else clipboard.copy(code)
            if args.json:
                print(json.dumps({"appid": args.appid, "code": code, "copied": copied}))
            else:
                print(code)
                if copied:
                    print("(copied to the clipboard - anyone holding it can use these tickets)", file=sys.stderr)
            return 0
        if action == "show":
            mine = tickets.for_app(args.appid)
            if not mine:
                print(f"paws quick: no cached tickets for {args.appid}", file=sys.stderr)
                return 1
            uid = next((t.steam_id for t in mine if t.steam_id), "?")
            ini = _ini(args.appid)
            rows = [
                {"file": t.filename, "kind": "encrypted" if t.encrypted else "ownership", "steamId": t.steam_id,
                 "chars": len(t.payload), "payload": t.payload}
                for t in mine
            ]
            if args.json:
                print(json.dumps({"appid": args.appid, "steamId": uid, "tickets": rows, "configs.user.ini": ini}))
                return 0
            print(f"appid {args.appid} · uid {uid}")
            for row in rows:
                print(f"  {row['kind']:<10} {row['chars']:>6} chars  {row['file']}")
            if ini:
                print("\nconfigs.user.ini:\n" + ini)
            return 0
    except (ValueError, OSError) as error:
        print(f"paws quick: {error}", file=sys.stderr)
        return 1
    print("paws quick: use receive CODE, send APPID or show APPID", file=sys.stderr)
    return 2
