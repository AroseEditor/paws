from __future__ import annotations

import getpass
import json
import sys

from ...sls import encode, share, tickets
from ...util import clipboard

NAME = "tickets"


def add_parser(subparsers, common):
    p = subparsers.add_parser(NAME, help="list cached tickets", parents=[common])
    sp = p.add_subparsers(dest="tickets_command")

    pack = sp.add_parser("pack", parents=[common], help="pack both tickets of an app into one paws1e string")
    pack.add_argument("appid", help="pack whatever cache files exist for this app (encrypted + normal)")
    pack.add_argument("--no-copy", action="store_true", help="don't put the string on the clipboard, just print it")
    pack.add_argument(
        "--passphrase-file", metavar="FILE", help="read the passphrase from the first line of FILE ('-' = stdin)"
    )

    unpack = sp.add_parser("unpack", parents=[common], help="unpack a paws1e string back into the ticket cache")
    unpack.add_argument("data", help="the paws1e.<base85> encrypted string")
    unpack.add_argument(
        "--passphrase-file", metavar="FILE", help="read the passphrase from the first line of FILE ('-' = stdin)"
    )

    share = sp.add_parser("share", parents=[common], help="make a one-line code to send someone a game's tickets")
    share.add_argument("appid")
    share.add_argument("--only", choices=("encrypted", "normal"), help="send just this ticket instead of both")
    share.add_argument("--no-copy", action="store_true", help="don't put the code on the clipboard, just print it")

    take = sp.add_parser("take", parents=[common], help="save the tickets from a code someone sent you")
    take.add_argument("code", help="the paws. code, or - to read it from stdin")
    take.add_argument("--no-add", action="store_true", help="only save the tickets, don't add the game too")

    show = sp.add_parser("show", parents=[common], help="show both tickets of an app side by side")
    show.add_argument("appid")

    imp = sp.add_parser(
        "import",
        parents=[common],
        help="save a ticket from steam-ticket-generator, a configs.user.ini or an SLSsteam yaml",
    )
    imp.add_argument("file", help="file to read, or - for stdin")
    imp.add_argument("--appid", help="the game it's for (or read it from a name like encryptedTicket_480.yaml)")

    ini = sp.add_parser(
        "ini",
        parents=[common],
        help="print / copy a game's tickets as configs.user.ini (GBE), or as an SLS-style zip",
    )
    ini.add_argument("appid")
    ini.add_argument("--zip", action="store_true", help="write a zip with the cache files instead (drop it back to restore)")
    ini.add_argument("--to", default=".", help="folder for --zip (default: here)")
    ini.add_argument("--no-copy", action="store_true", help="don't put configs.user.ini on the clipboard")
    return p


def _ask_passphrase(confirm, pfile=None):
    if pfile is not None:
        if pfile == "-":
            pw = sys.stdin.readline().rstrip("\r\n")
        else:
            with open(pfile, encoding="utf-8") as fh:
                pw = fh.readline().rstrip("\r\n")
        if not pw:
            raise ValueError("passphrase file was empty")
        return pw
    try:
        pw = getpass.getpass("passphrase for this backup: ")
        again = getpass.getpass("repeat it: ") if confirm else pw
    except EOFError:
        raise ValueError("no terminal to ask for the passphrase, use the passphrase file option") from None
    if confirm:
        if pw != again:
            raise ValueError("passphrases don't match")
    if not pw:
        raise ValueError("passphrase can't be empty")
    return pw


def _appid_from_name(name: str) -> str | None:
    import re
    from pathlib import Path

    found = re.search(r"(?:encrypted)?ticket_(\d+)\.yaml$", Path(name).name)
    return found.group(1) if found else None


def run(args) -> int:
    subparsers = getattr(args, "tickets_command", None)
    if subparsers == "pack":
        try:
            pw = _ask_passphrase(confirm=True, pfile=getattr(args, "passphrase_file", None))
            s = encode.pack_tickets(args.appid, pw)
        except (ValueError, OSError) as e:
            print(f"paws: {e}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps({"appid": args.appid, "paws1e": s}))
            return 0
        if args.no_copy or not clipboard.copy(s):
            print(s)
        else:
            print(f"packed {args.appid} to the clipboard as a paws1e string ({len(s)} chars; keep the passphrase!)")
        return 0

    if subparsers == "unpack":
        try:
            pw = _ask_passphrase(confirm=False, pfile=getattr(args, "passphrase_file", None))
            saved = encode.restore(args.data, pw)
        except (ValueError, OSError) as e:
            print(f"paws: {e}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps([{"filename": t.filename, "appid": t.appid} for t in saved]))
        else:
            print(f"restored {len(saved)} ticket(s): " + ", ".join(t.filename for t in saved))
        return 0

    if subparsers == "import":
        from pathlib import Path

        try:
            text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(errors="replace")
            appid = args.appid or _appid_from_name(args.file)
            if not appid:
                raise ValueError("which appid is this for? pass --appid 480")
            t = tickets.save_ticket(appid, text)
        except (ValueError, OSError) as e:
            print(f"paws: {e}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps({"filename": t.filename, "appid": t.appid, "encrypted": t.encrypted, "steamId": t.steam_id}))
        else:
            print(f"saved {t.filename} (steamId {t.steam_id}, {'encrypted' if t.encrypted else 'normal'} ticket)")
        return 0

    if subparsers == "ini":
        from pathlib import Path

        try:
            if args.zip:
                path = tickets.export_zip(args.appid, Path(args.to))
            else:
                text = tickets.user_ini_text(args.appid)
        except (ValueError, OSError) as e:
            print(f"paws: {e}", file=sys.stderr)
            return 1
        if args.zip:
            print(f"wrote {path} - drop it on paws (or into the cache) to put both tickets back")
            return 0
        copied = False if args.no_copy else clipboard.copy(text)
        if args.json:
            print(json.dumps({"appid": args.appid, "configs.user.ini": text, "copied": copied}))
        elif copied:
            print(f"configs.user.ini for {args.appid} is on the clipboard ({len(text)} chars)")
        else:
            print(text, end="")
        return 0

    if subparsers == "share":
        try:
            code = share.make_code(args.appid, args.only)
        except (ValueError, OSError) as e:
            print(f"paws: {e}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps({"appid": args.appid, "code": code}))
        elif args.no_copy or not clipboard.copy(code):
            print(code)
        else:
            print(share.describe(args.appid, share.read_code(code)["tickets"]))
            print(f"copied the code ({len(code)} chars). anyone with it can use these tickets")
        return 0

    if subparsers == "take":
        try:
            saved = share.take_code(sys.stdin.read() if args.code == "-" else args.code, add_game=not args.no_add)
        except (ValueError, OSError) as e:
            print(f"paws: {e}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps([{"filename": t.filename, "appid": t.appid} for t in saved]))
        else:
            print(f"saved {len(saved)} ticket(s): " + ", ".join(t.filename for t in saved))
        return 0

    if subparsers == "show":
        try:
            text = encode.detail_text(args.appid)
        except ValueError as e:
            print(f"paws: {e}", file=sys.stderr)
            return 1
        print(text)
        return 0

    if not tickets.list_tickets() and not args.json:
        print("no tickets yet: `paws activate <appid>` makes them")
    for t in tickets.list_tickets():
        print(t.filename, t.steam_id, t.payload[:24])
    return 0
