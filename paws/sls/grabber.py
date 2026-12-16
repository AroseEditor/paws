"""asks steam for the tickets without the game. a tiny process starts with SteamAppId=<appid>, loads steam's own
libsteam_api.so and requests an encrypted app ticket.

it then writes the result into SLSsteam's ticket cache itself, rather than waiting for SLSsteam to do it.
that's the whole trick behind not having to restart steam: SLSsteam's recvEncryptedAppTicket falls back to
reading `<config>/cache/encryptedTicket_<appid>.yaml` whenever the live request doesn't come back with one
(src/feats/ticket.cpp), and its file watcher hot-reloads that directory - so a ticket paws writes is picked
up by the steam that's already running. it also works with no SLSsteam installed at all, which is the
grabber-only path.

run as `python -m paws.sls.grabber <appid> <timeout> <lib> [cache dir]` from grab(), never imported into a
long-lived process: SteamAPI_Init ties the whole process to that one appid"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

INIT_OK = 0
SETTLE = 3.0  # keep the pipe open a moment after the ticket so the ownership ticket can land too


def api_lib(appid: str | None = None) -> Path | None:
    """libsteam_api.so to load: the one steam ships, the game's own, or one you supplied.

    steam used to keep a copy in steamrt64/ (and still does on some layouts: linux64/,
    ubuntu12_32/ and the soldier runtime on others), but a current client can ship none at all.
    nearly every game brings its own, so an installed game's folder is checked next. if neither
    has one, put a copy at ~/.config/paws/libsteam_api.so or point PAWS_STEAM_API_LIB at it.
    only a copy matching this python's word size can be loaded.
    """
    import os
    import struct

    from ..steam.find import find_steam

    override = os.environ.get("PAWS_STEAM_API_LIB")
    if override:
        given = Path(override).expanduser()
        if given.is_file():
            return given
    from ..paths import paws_home

    local = paws_home() / "libsteam_api.so"
    if local.is_file():
        return local
    st = find_steam()
    roots = [Path(st.root)] if st and st.root else []
    roots += [Path.home() / ".local/share/Steam", Path.home() / ".steam/steam"]
    want = struct.calcsize("P") * 8
    names = ("linux64", "steamrt64") if want == 64 else ("ubuntu12_32",)
    seen = set()
    for root in roots:
        try:
            real = root.resolve()
        except OSError:
            real = root
        if real in seen:
            continue
        seen.add(real)
        for name in names:
            lib = root / name / "libsteam_api.so"
            if lib.is_file():
                return lib
        if want == 64:  # the soldier runtime's own 64-bit copy, wherever the client put it
            runtime = sorted(root.glob("ubuntu12_32/steam-runtime/packages/soldier_*/amd64/usr/lib/*/libsteam_api.so"))
            if runtime:
                return runtime[-1]
    if appid:  # the game ships one (it needs it to talk to steam itself)
        try:
            from ..steam.library import game_dir

            base = game_dir(str(appid))
        except (ImportError, OSError):
            base = None
        if base is not None and base.is_dir():
            for pattern in ("libsteam_api.so", "*/libsteam_api.so", "*/*/libsteam_api.so", "*/*/*/libsteam_api.so"):
                for candidate in sorted(base.glob(pattern)):
                    if candidate.is_file():
                        return candidate
    return None


class GrabResult:
    """what the helper managed to do. `error` set means nothing was written; `wrote_cache` says
    whether the ticket is now sitting in SLSsteam's cache for the steam that's already running"""

    def __init__(self, error: str | None = None, appid: str = "", steam_id: str = "", payload: str = "", size: int = 0):
        self.error = error
        self.appid = appid
        self.steam_id = steam_id
        self.payload = payload
        self.size = size
        self.wrote_cache = False
        self.cache_path: Path | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def cache_dir_for() -> Path:
    """where SLSsteam keeps tickets: <config>/cache. falls back to the usual spot when SLSsteam
    isn't installed, so the grabber-only path still lands somewhere real"""
    from .tickets import _ensure_cache_dir

    return _ensure_cache_dir()


def grab(appid: str, timeout: float, write_cache: bool = True) -> GrabResult:
    """run the helper. returns a GrabResult - never raises for the ordinary failures"""
    lib = api_lib(appid)
    if lib is None:
        return GrabResult(
            "couldn't find libsteam_api.so (steam has none here and the game isn't installed). put one at "
            "~/.config/paws/libsteam_api.so or set PAWS_STEAM_API_LIB"
        )
    env = dict(os.environ, SteamAppId=str(appid), SteamGameId=str(appid))
    env.pop("LD_AUDIT", None)
    argv = [sys.executable, "-m", "paws.sls.grabber", str(appid), str(timeout), str(lib)]
    if write_cache:
        argv.append(str(cache_dir_for()))
    try:
        done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout + 15)
    except subprocess.TimeoutExpired:
        return GrabResult("the ticket helper hung", appid=str(appid))
    if done.returncode != 0:
        if done.returncode < 0:  # killed by a signal, e.g. a segfault in the steam api
            crash = f"the ticket helper crashed (signal {-done.returncode})"
            lines = done.stdout.strip().splitlines() or [crash]
            return GrabResult(f"{lines[-1]} ({crash})" if lines[-1] != crash else crash, appid=str(appid))
        lines = done.stdout.strip().splitlines() or [f"the ticket helper failed ({done.returncode})"]
        return GrabResult(lines[-1], appid=str(appid))
    payload = _last_json(done.stdout)
    if payload is None:
        return GrabResult("the ticket helper said nothing useful", appid=str(appid))
    out = GrabResult(
        appid=str(payload.get("appid", appid)),
        steam_id=str(payload.get("steamId", "")),
        payload=str(payload.get("payload", "")),
        size=int(payload.get("size", 0)),
    )
    written = payload.get("cache")
    if written:
        out.wrote_cache = True
        out.cache_path = Path(str(written))
    return out


def _last_json(text: str) -> dict | None:
    for line in reversed(text.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None


ENCRYPTED_TICKET_RESPONSE = 154  # EncryptedAppTicketResponse_t: k_iSteamUserCallbacks (100) + 54
ERESULT_OK = 1
_ERESULTS = {
    1: "OK",
    2: "Fail",
    3: "NoConnection",
    5: "InvalidPassword",
    6: "LoggedInElsewhere",
    8: "InvalidParam",
    9: "FileNotFound",
    10: "Busy",
    11: "InvalidState",
    15: "AccessDenied",
    16: "Timeout",
    17: "Banned",
    20: "ServiceUnavailable",
    21: "NotLoggedOn",
    22: "Pending",
    25: "LimitExceeded",
    26: "Revoked",
    27: "Expired",
}


def _eresult(code: int) -> str:
    return _ERESULTS.get(code, f"EResult {code}")


class _CallbackMsg(ctypes.Structure):
    _fields_ = [
        ("m_hSteamUser", ctypes.c_int),
        ("m_iCallback", ctypes.c_int),
        ("m_pubParam", ctypes.c_void_p),
        ("m_cubParam", ctypes.c_int),
    ]


def _request_ticket(lib, user, pipe, timeout: float) -> tuple[str | None, str | None]:
    """(bare encrypted ticket base64, why not).

    the response callback is the clean signal (the ticket-grabber waits on it), but the Steam
    client can also answer GetEncryptedAppTicket straight from its own cache without ever
    dispatching one - so a ready ticket counts too, and a callback is only used to report an
    error or a refusal.
    """
    callback = _CallbackMsg()
    buf, size = ctypes.create_string_buffer(4096), ctypes.c_uint32(0)
    deadline = time.time() + timeout
    while time.time() < deadline:
        lib.SteamAPI_ManualDispatch_RunFrame(pipe)
        while lib.SteamAPI_ManualDispatch_GetNextCallback(pipe, ctypes.byref(callback)):
            code = None
            if callback.m_iCallback == ENCRYPTED_TICKET_RESPONSE and callback.m_pubParam:
                code = ctypes.cast(callback.m_pubParam, ctypes.POINTER(ctypes.c_int))[0]
            lib.SteamAPI_ManualDispatch_FreeLastCallback(pipe)
            if code is not None and code != ERESULT_OK:
                return None, f"steam refused the ticket: EResult {code} ({_eresult(code)})"
        if lib.SteamAPI_ISteamUser_GetEncryptedAppTicket(user, buf, len(buf), ctypes.byref(size)) and size.value:
            return base64.b64encode(buf.raw[: size.value]).decode("ascii"), None
        time.sleep(0.1)
    return None, "steam never sent the encrypted ticket (does this account own the game?)"


def _main(appid: str, timeout: float, lib_path: str, cache_dir: str | None = None) -> int:
    lib = ctypes.CDLL(lib_path)
    lib.SteamAPI_InitFlat.argtypes = [ctypes.c_char_p]
    lib.SteamAPI_InitFlat.restype = ctypes.c_int
    lib.SteamAPI_SteamUser_v023.restype = ctypes.c_void_p
    lib.SteamAPI_GetHSteamPipe.restype = ctypes.c_int
    lib.SteamAPI_ManualDispatch_Init.argtypes = []
    lib.SteamAPI_ManualDispatch_RunFrame.argtypes = [ctypes.c_int]
    lib.SteamAPI_ManualDispatch_GetNextCallback.argtypes = [ctypes.c_int, ctypes.POINTER(_CallbackMsg)]
    lib.SteamAPI_ManualDispatch_GetNextCallback.restype = ctypes.c_bool
    lib.SteamAPI_ManualDispatch_FreeLastCallback.argtypes = [ctypes.c_int]
    lib.SteamAPI_ISteamUser_RequestEncryptedAppTicket.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    lib.SteamAPI_ISteamUser_RequestEncryptedAppTicket.restype = ctypes.c_uint64
    lib.SteamAPI_ISteamUser_GetEncryptedAppTicket.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    lib.SteamAPI_ISteamUser_GetEncryptedAppTicket.restype = ctypes.c_bool
    try:
        # argtypes matters here: without it ctypes passes the interface pointer as a 32-bit int,
        # cutting a 64-bit address in half and segfaulting inside the call
        lib.SteamAPI_ISteamUser_GetSteamID.argtypes = [ctypes.c_void_p]
        lib.SteamAPI_ISteamUser_GetSteamID.restype = ctypes.c_uint64
    except AttributeError:
        pass

    error = ctypes.create_string_buffer(1024)
    if lib.SteamAPI_InitFlat(error) != INIT_OK:
        why = error.value.decode(errors="replace") or "is steam running and logged in?"
        print(f"steam wouldn't let {appid} connect: {why}")
        return 2
    lib.SteamAPI_ManualDispatch_Init()
    try:
        user = lib.SteamAPI_SteamUser_v023()
        if not user or not lib.SteamAPI_ISteamUser_RequestEncryptedAppTicket(user, None, 0):
            print("steam refused the ticket request")
            return 3
        pipe = lib.SteamAPI_GetHSteamPipe()
        bare, why = _request_ticket(lib, user, pipe, timeout)
        if bare is None:
            print(why)
            return 5
        steam_id = _steam_id(lib, user)
        from .tickets import wrap_encrypted

        # SLSsteam's cache parses the response envelope, not the bare ticket (see tickets.wrap_encrypted)
        stored = wrap_encrypted(appid, bare)
        result = {"appid": appid, "steamId": steam_id, "payload": stored, "size": len(base64.b64decode(bare))}
        written = _write_cache(appid, steam_id, stored, cache_dir)
        if written:
            result["cache"] = str(written)
        print(json.dumps(result))
        return 0
    finally:
        lib.SteamAPI_Shutdown()


def _steam_id(lib, user) -> str:
    """the 64-bit account id SLSsteam stores alongside the ticket. 0 means we couldn't read it,
    which SLSsteam tolerates (it only uses it to spoof GetSteamID for that one app)"""
    try:
        return str(int(lib.SteamAPI_ISteamUser_GetSteamID(user)))
    except (AttributeError, OSError, ValueError, TypeError):
        return "0"


def _write_cache(appid: str, steam_id: str, payload: str, cache_dir: str | None):
    """drop the ticket where SLSsteam looks for it. same shape as Ticket::saveTicketToCache:
    steamId + base64 payload under encryptedTicket, in <config>/cache/encryptedTicket_<appid>.yaml

    everything is checked before it is written. the appid goes into a filename and the payload is
    handed to SLSsteam to use, so a garbled value written here would either escape the cache
    directory or leave a broken ticket that SLSsteam then injects. nothing is better than a
    half-written ticket, so a bad value means nothing is written at all.
    """
    if not cache_dir:
        return None
    appid, steam_id, payload = str(appid).strip(), str(steam_id).strip(), str(payload).strip()
    if not appid.isdigit():
        return None
    if not steam_id.isdigit():
        return None
    from .tickets import validate_payload

    if not validate_payload(payload):
        return None
    try:
        d = Path(cache_dir)
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"encryptedTicket_{appid}.yaml"
        path.write_text(f"steamId: {steam_id}\nencryptedTicket: {payload}\n")
        return path
    except OSError:
        return None


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1], float(sys.argv[2]), sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None))
