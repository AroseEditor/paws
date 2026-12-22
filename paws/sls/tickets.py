from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from pathlib import Path

from ..identity import give
from ..paths import HOME, default_config_dir
from ..windows import IS_WINDOWS
from .find import find_sls


@dataclass
class Ticket:
    appid: str
    encrypted: bool
    steam_id: str
    payload: str
    path: Path | None = None

    @property
    def key(self) -> str:
        return "encryptedTicket" if self.encrypted else "ticket"

    @property
    def filename(self) -> str:
        return f"{'encryptedTicket' if self.encrypted else 'ticket'}_{self.appid}.yaml"

    @property
    def base(self) -> str:
        return self.filename

    @property
    def size(self) -> int:
        if self.path and self.path.exists():
            return self.path.stat().st_size
        return len(self.payload)

    def to_yaml(self) -> str:
        return f"steamId: {self.steam_id}\n{self.key}: {self.payload}\n"


def _fallback_cache() -> Path:
    return default_config_dir() / "cache" if IS_WINDOWS else HOME / ".config/SLSsteam/cache"


def cache_dir() -> Path | None:
    sls = find_sls()
    if sls and sls.cache:
        return Path(sls.cache)
    d = _fallback_cache()
    return d if d.exists() else None


def list_tickets() -> list[Ticket]:
    d = cache_dir()
    out = []
    if not d:
        return out
    for f in d.glob("*.yaml"):
        t = load_ticket_file(f)
        if t:
            out.append(t)
    return sorted(out, key=lambda t: (not t.encrypted, int(t.appid)))


def load_ticket_file(path: Path) -> Ticket | None:
    m = re.search(r"(ticket|encryptedTicket)_(\d+)\.yaml$", path.name)
    if not m:
        return None
    encrypted = m.group(1) == "encryptedTicket"
    appid = m.group(2)
    key = "encryptedTicket" if encrypted else "ticket"
    try:
        text = path.read_text()
        steam_id = _val(text, "steamId")
        payload = _val(text, key)
    except OSError:
        return None
    if not steam_id or not payload:
        return None
    return Ticket(appid=appid, encrypted=encrypted, steam_id=steam_id, payload=payload, path=path)


def _val(text, k):
    m = re.search(rf"^\s*{k}:\s*(\S+)", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def validate_payload(payload: str) -> bool:
    p = payload.strip()
    return bool(re.fullmatch(r"[A-Za-z0-9+/=]+", p)) and len(p) % 4 == 0


# ---- the two wrappers around the same encrypted app ticket -------------------------------------
# SLSsteam's cache holds the serialized CMsgClientRequestEncryptedAppTicketResponse
# (app_id, eresult, encrypted_app_ticket): its recvEncryptedAppTicket does msg.SerializeAsString()
# and later msg.ParseFromString(file). GBE's configs.user.ini and steam-ticket-generator hold the
# bare EncryptedAppTicket. Same ticket, different wrapper - and SLSsteam parses the file as the
# response, so a bare ticket reads as app_id=2, eresult=<garbage>, and the game is handed a failed
# response (Denuvo then says error 08 instead of 000). both directions are converted here.


def _varint(data: bytes, at: int) -> tuple[int, int]:
    number = shift = 0
    while at < len(data) and shift < 64:
        byte = data[at]
        at += 1
        number |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return number, at
        shift += 7
    raise ValueError("bad varint")


def _fields(data: bytes) -> list[tuple[int, int, object]]:
    out, at = [], 0
    while at < len(data):
        tag, at = _varint(data, at)
        field, wire = tag >> 3, tag & 7
        if wire == 0:
            value, at = _varint(data, at)
        elif wire == 2:
            size, at = _varint(data, at)
            value, at = data[at : at + size], at + size
        elif wire == 5:
            value, at = data[at : at + 4], at + 4
        elif wire == 1:
            value, at = data[at : at + 8], at + 8
        else:
            raise ValueError(f"unknown protobuf wire type {wire}")
        out.append((field, wire, value))
    return out


def _encode_varint(number: int) -> bytes:
    out = bytearray()
    while number > 0x7F:
        out.append(number & 0x7F | 0x80)
        number >>= 7
    out.append(number)
    return bytes(out)


def _split_encrypted(payload: str) -> tuple[bytes, bool]:
    """(bare EncryptedAppTicket bytes, was wrapped in the SLSsteam response)"""
    raw = base64.b64decode(payload, validate=False)
    fields = _fields(raw)
    packed = {f: v for f, w, v in fields if w == 2}
    numbers = {f: v for f, w, v in fields if w == 0}
    if 3 in packed and 1 in numbers and 2 in numbers:
        return packed[3], True
    return raw, False


def is_wrapped(payload: str) -> bool:
    """is this already the response SLSsteam's cache parses (rather than a bare ticket from GBE)"""
    try:
        _raw, wrapped = _split_encrypted(payload)
    except (ValueError, binascii.Error):
        return False
    return wrapped


def needs_wrap(payload: str) -> bool:
    """a bare encrypted app ticket that SLSsteam would misread as a failed response"""
    try:
        raw, wrapped = _split_encrypted(payload)
    except (ValueError, binascii.Error):
        return False
    return not wrapped and _looks_like_ticket(raw)


def unwrap_encrypted(payload: str) -> str:
    """the bare EncryptedAppTicket, however it was stored (GBE and the generator use this shape)"""
    try:
        raw, _wrapped = _split_encrypted(payload)
    except (ValueError, binascii.Error):
        return payload
    return base64.b64encode(raw).decode()


def _looks_like_ticket(raw: bytes) -> bool:
    """an EncryptedAppTicket has a version (field 1, varint) and encrypted_ticket (field 5, bytes)"""
    try:
        fields = _fields(raw)
    except ValueError:
        return False
    packed = {f for f, w, _v in fields if w == 2}
    numbers = {f for f, w, _v in fields if w == 0}
    return 5 in packed and 1 in numbers


def wrap_encrypted(appid: str, payload: str) -> str:
    """the CMsgClientRequestEncryptedAppTicketResponse SLSsteam's cache parses.

    already wrapped, or not an encrypted app ticket at all (a ticket from another tool, a test
    blob), comes back untouched - an envelope is only made around something that is one
    """
    try:
        raw, wrapped = _split_encrypted(payload)
    except (ValueError, binascii.Error):
        return payload
    if wrapped or not str(appid).isdigit() or not _looks_like_ticket(raw):
        return payload
    body = (
        _encode_varint(1 << 3) + _encode_varint(int(appid))
        + _encode_varint(2 << 3) + _encode_varint(1)
        + _encode_varint(3 << 3 | 2) + _encode_varint(len(raw)) + raw
    )
    return base64.b64encode(body).decode()


_STEAM_ID_PATTERNS = (
    r"steamId\s*[:=]\s*\"?(\d{10,})",
    r"Steam\s*ID\s*[:=]\s*(\d{10,})",
    r"account_steamid\s*[:=]\s*(\d{10,})",
    r"steamid\s*[:=]\s*\"?(\d{10,})",
)
_TICKET_PATTERNS = (
    (r"encryptedTicket\s*[:=]\s*([A-Za-z0-9+/=]+)", True),
    (r"Encrypted App Ticket\s*[:=]\s*([A-Za-z0-9+/=]+)", True),
)


def parse_ticket_text(text: str) -> tuple[str, str, bool] | None:
    """(steam id, payload, encrypted) from the shapes people actually paste:

    - SLSsteam's cache yaml:       steamId: 765... / encryptedTicket: <base64>
    - steam-ticket-generator:     Steam ID: 765... / Encrypted App Ticket: <base64>
    - configs.user.ini (gbe):      [user::general] / account_steamid=765... / ticket=<base64>

    the generator and SLSsteam request the same encrypted app ticket, so one parser serves both.
    """
    text = text or ""
    steam_id = None
    for pattern in _STEAM_ID_PATTERNS:
        found = re.search(pattern, text, re.I)
        if found:
            steam_id = found.group(1)
            break
    ini = bool(re.search(r"\[user::general\]|account_steamid", text, re.I))
    payload, encrypted = None, False
    for pattern, enc in (*_TICKET_PATTERNS, (r"\bticket\s*[:=]\s*([A-Za-z0-9+/=]+)", ini)):
        found = re.search(pattern, text, re.I)
        if found:
            payload, encrypted = found.group(1), enc
            break
    if not steam_id or not payload:
        return None
    return steam_id, payload, encrypted


def _ensure_cache_dir():
    d = cache_dir() or _fallback_cache()
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_ticket(appid: str, yaml_text: str, backup: bool = True) -> Ticket:
    parsed = parse_ticket_text(yaml_text)
    if parsed is None:
        raise ValueError(
            "that isn't a ticket: paste an SLSsteam yaml (steamId + ticket/encryptedTicket), "
            "steam-ticket-generator output, or a configs.user.ini"
        )
    steam_id, payload, encrypted = parsed
    if not validate_payload(payload):
        raise ValueError("the ticket part isn't valid base64")
    if encrypted:
        payload = wrap_encrypted(appid, payload)  # SLSsteam parses the response, GBE stores the bare ticket

    d = _ensure_cache_dir()
    from ..util.backup import backup_file

    t = Ticket(appid=str(appid), encrypted=encrypted, steam_id=steam_id, payload=payload)
    dst = d / t.filename
    if backup and dst.exists():
        backup_file(dst)
    dst.write_text(t.to_yaml())
    give(dst)
    give(d)
    t.path = dst
    return t


def make_ticket_file(appid: str, steam_id: str, payload: str, encrypted: bool, backup: bool = True) -> Ticket:
    if not validate_payload(payload):
        raise ValueError("the ticket part isn't valid base64")
    if encrypted:
        payload = wrap_encrypted(appid, payload)  # SLSsteam parses the response, GBE stores the bare ticket
    d = _ensure_cache_dir()
    from ..util.backup import backup_file

    t = Ticket(appid=str(appid), encrypted=encrypted, steam_id=steam_id, payload=payload)
    dst = d / t.filename
    if backup and dst.exists():
        backup_file(dst)
    dst.write_text(t.to_yaml())
    give(dst)
    give(d)
    t.path = dst
    return t


def delete_ticket(t: Ticket) -> bool:
    if t.path and t.path.exists():
        t.path.unlink()
        return True
    return False


def to_clipboard_text(t: Ticket) -> str:
    return t.to_yaml()


def for_app(appid: str) -> list[Ticket]:
    """this game's cached tickets, encrypted first"""
    return sorted((t for t in list_tickets() if t.appid == str(appid)), key=lambda t: not t.encrypted)


def user_ini_text(appid: str) -> str:
    """configs.user.ini, the GBE / GSE way: steam id and the encrypted app ticket under `ticket`.

    GBE and the windows ports have no field for the ownership ticket - the encrypted one is what
    they read. the same text works on linux and windows: it's the same encrypted app ticket.
    """
    mine = for_app(appid)
    enc = next((t for t in mine if t.encrypted), None)
    if enc is None:
        raise ValueError(
            f"no encrypted app ticket cached for {appid} - GBE reads that one, make it first (activation)"
        )
    # GBE wants the bare EncryptedAppTicket, SLSsteam's cache keeps the response around it
    return f"[user::general]\naccount_steamid={enc.steam_id}\nticket={unwrap_encrypted(enc.payload)}\n"


def export_zip(appid: str, dest_dir: Path) -> Path:
    """both cache files in one zip, SLS style: drop it back on paws and they go into the cache again"""
    import zipfile

    mine = for_app(appid)
    if not mine:
        raise ValueError(f"no cached tickets for appid {appid}")
    dest_dir = Path(dest_dir).expanduser()
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / f"SLS-tickets-{appid}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for t in mine:
            archive.writestr(t.filename, t.to_yaml())
    return target
