from __future__ import annotations

import json
import re

from ... import settings
from ...util import backup, fs, undo
from ..model import Problem
from ._shared import stamp, move_aside, safe_read


def check_settings() -> list[Problem]:
    f = settings.file_path()
    text = safe_read(f)
    if text is None:
        return []
    try:
        ok = isinstance(json.loads(text), dict)
    except ValueError:
        ok = False
    if ok:
        return []

    def fix() -> str:
        aside = move_aside(f)
        settings.save(dict(settings.DEFAULTS))
        return f"settings reset to defaults (the old file is {aside.name})"

    return [
        Problem(
            "paws.settings-broken",
            "paws' settings.json is broken",
            "paws falls back to defaults every time, so your choices don't stick",
            "move it aside and write fresh defaults",
            fix,
        )
    ]


def check_journal() -> list[Problem]:
    f = undo.JOURNAL
    text = safe_read(f)
    if text is None:
        return []
    bad = []
    for i, line in enumerate(text.splitlines()):
        if not line.strip():
            continue
        try:
            json.loads(line)
        except ValueError:
            bad.append(i)
    if not bad:
        return []

    def fix() -> str:
        backup.backup_file(f)
        keep = [l for i, l in enumerate(text.splitlines()) if i not in set(bad)]
        f.write_text("\n".join(keep) + ("\n" if keep else ""))
        return f"dropped {len(bad)} unreadable line(s)"

    return [
        Problem(
            "paws.journal-broken",
            f"{len(bad)} unreadable line(s) in the undo journal",
            "removing a game uses this journal to take out exactly what was added; bad lines are skipped",
            "drop those lines (the rest is kept)",
            fix,
        )
    ]


def check_tickets() -> list[Problem]:
    from ...sls import tickets

    d = tickets.cache_dir()
    if d is None or not fs.is_dir(d):
        return []
    bad = [
        f
        for f in d.glob("*.yaml")
        if re.search(r"(ticket|encryptedTicket)_\d+\.yaml$", f.name) and tickets.load_ticket_file(f) is None
    ]
    out = []
    if bad:

        def fix() -> str:
            quarantine = d / "broken"
            quarantine.mkdir(exist_ok=True)
            for f in bad:
                f.rename(quarantine / f"{f.name}.{stamp()}")
            return f"moved {len(bad)} to {quarantine}"

        out.append(
            Problem(
                "tickets.corrupt",
                f"{len(bad)} ticket file(s) can't be read",
                ", ".join(f.name for f in bad[:3]),
                "move them into a `broken` folder next to the cache (make new ones with Activation)",
                fix,
            )
        )

    # a bare encrypted app ticket (GBE / steam-ticket-generator style) in SLSsteam's cache: SLSsteam
    # parses that file as CMsgClientRequestEncryptedAppTicketResponse, so it reads app_id=2 and a
    # failed result and the game is handed no usable ticket (Denuvo shows an error, not 000)
    bare = []
    for f in d.glob("encryptedTicket_*.yaml"):
        t = tickets.load_ticket_file(f)
        if t is not None and t.encrypted and tickets.needs_wrap(t.payload):
            bare.append((f, t))
    if bare:

        def fix_wrap() -> str:
            from ...util import backup as backup_mod

            for f, t in bare:
                backup_mod.backup_file(f)
                wrapped = tickets.wrap_encrypted(t.appid, t.payload)
                f.write_text(tickets.Ticket(appid=t.appid, encrypted=True, steam_id=t.steam_id, payload=wrapped).to_yaml())
            return f"wrapped {len(bare)} encrypted ticket(s) the way SLSsteam reads them"

        out.append(
            Problem(
                "tickets.bare-encrypted",
                f"{len(bare)} encrypted ticket(s) are the bare ticket, not SLSsteam's response",
                "SLSsteam parses the cache as CMsgClientRequestEncryptedAppTicketResponse. a bare ticket "
                "reads as app_id=2 and a failed result, so the game gets no valid ticket and Denuvo shows "
                "an error instead of 000",
                "wrap them in the response SLSsteam expects (a backup is kept)",
                fix_wrap,
                "error",
            )
        )
    return out
