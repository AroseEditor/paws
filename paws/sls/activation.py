from __future__ import annotations

import threading
import time

from .. import steam
from ..config.entries import add_entry, render_item
from ..config.scalars import get_scalar
from ..config.seed import ensure_config
from ..config.where import find_config
from ..steam.find import find_steam
from ..steam.library import installed_games, library_paths
from .find import find_sls
from .grabber import GrabResult, grab
from .tickets import Ticket, cache_dir, load_ticket_file, make_ticket_file, to_clipboard_text

DEFAULT_TIMEOUT = 25.0
STEAM_START = 90.0  # extra time when activation has to start steam itself and wait for it to log in


def ensure_subscribed(appid: str) -> str | None:
    """steam only makes a ticket for an app it thinks you own, so the app goes in AdditionalApps for the run.
    returns the row when this call added it, so activate() can decide whether to take it back out (it stays
    for a game you don't own: that row is also what keeps it in your library)"""
    from ..config.scalars import get_list

    if find_config() is None:
        ensure_config()
    entry = render_item("AdditionalApps", {"id": appid, "name": f"activated {appid}"})
    if appid in get_list("AdditionalApps"):
        return None
    return entry if add_entry("AdditionalApps", entry)[0] else None


def _unsubscribe(entry: str | None, result: dict, appid: str | None = None):
    """AdditionalApps is what keeps a game you don't own in your library, so for one of those the
    row stays - taking it out would make the game vanish again. for a game you already own the row
    only overrides its owner id, which breaks downloads, so that one comes back out. removing a row
    while steam runs can make it uninstall the game, so an installed one waits for steam to close"""
    if entry is None:
        return
    from ..config.entries import remove_rendered
    from ..config.io import batch
    from ..steam.library import owned_appids

    if appid and str(appid) not in owned_appids():
        result["note"] = (
            f"{appid} isn't in your library, so its AdditionalApps row stays - that row is what puts it there"
        )
        return
    if steam.is_running() and not (appid and not_installed(appid)):
        result["note"] = "close steam, then run `paws fix` to take the activation row out of AdditionalApps"
        return
    with batch():
        remove_rendered("AdditionalApps", entry)


WANTS = ("encrypted", "normal", "both")
GRACE = 3.0  # for both how long to wait for the second file once the first turns up


def ticket_names(appid: str, want: str = "both") -> list[str]:
    enc, normal = f"encryptedTicket_{appid}.yaml", f"ticket_{appid}.yaml"
    return {"encrypted": [enc], "normal": [normal]}.get(want, [enc, normal])


def _found_for(cache, appid, want="both"):
    if not cache or not cache.exists():
        return []
    out = []
    for name in ticket_names(appid, want):
        p = cache / name
        if p.exists():
            t = load_ticket_file(p)
            if t:
                out.append(t)
    return out


def _kind(t):
    return "encrypted" if t.encrypted else "normal"


def _poll(cache, appid, timeout, found=None, want="both"):
    """wait for the wanted ticket files to show up.
    in both the encrypted one is the real deal, SLSsteam only saves it
    while the game itself is running and a lone ownership ticket just means the rights check passed"""
    if want not in WANTS:
        want = "both"
    found = list(found or [])
    required = {"encrypted": {"encrypted"}, "normal": {"normal"}, "both": {"encrypted"}}[want]
    deadline = time.time() + timeout
    first = None
    while time.time() < deadline:
        for t in _found_for(cache, appid, want):
            if t.filename not in [x.filename for x in found]:
                found.append(t)
        have = {_kind(t) for t in found}
        if required <= have:
            break
        if have & required and first is None:
            first = time.time()
        if first is not None and time.time() - first >= GRACE:
            break
        time.sleep(1.0)
    return sorted(found, key=lambda t: not t.encrypted)


def _config_name(appid: str) -> str:
    """the name from the game's own rows (AppIds etc), skipping the bare-id ones and the activation row"""
    from ..config.entries import refs_for

    for _, line in refs_for(appid):
        name = line.partition("#")[2].strip()
        if name and name != str(appid) and not name.startswith("activated "):
            return name
    return str(appid)


def mark_denuvo(appid: str, tickets: list[Ticket]) -> bool:
    """an encrypted ticket is what denuvo checks, so the game goes in DenuvoGames under the account that made it.
    SLSsteam then only unlocks it on that account and never on another one sharing this config"""
    from ..config.entries import add_map_list_item
    from ..config.io import batch

    enc = next((t for t in tickets if t.encrypted), None)
    if enc is None or not enc.steam_id.isdigit():
        return False
    name = installed_games().get(str(appid)) or _config_name(appid)
    with batch():
        return add_map_list_item("DenuvoGames", {"steamid": enc.steam_id, "appid": appid, "name": name})[0]


def mark_activated(appid: str, tickets: list[Ticket]) -> list[str]:
    """what the activating user's own config needs for the game to work for them.

    DenuvoGames: the encrypted ticket only unlocks on the account it was made for.
    FakeOffline: with a ticket not from valve, the client's ownership check is what pops "no
    internet connection" on these apps, so they're listed to look offline for them.
    returns the sections it changed, for the screen to say so.
    """
    from ..config.entries import add_entry, render_item
    from ..config.io import batch

    changed = []
    if mark_denuvo(appid, tickets):
        changed.append("DenuvoGames")
    if any(t.encrypted for t in tickets):
        name = installed_games().get(str(appid)) or _config_name(appid)
        with batch():
            row = render_item("FakeOffline", {"id": appid, "name": name})
            if add_entry("FakeOffline", row)[0]:
                changed.append("FakeOffline")
    return changed


def not_installed(appid: str) -> bool:
    """steam answers a launch of an uninstalled game with its install window, never the game itself"""
    return bool(library_paths()) and str(appid) not in installed_games()


def _grab_without_the_game(appid, st, sls, timeout) -> GrabResult:
    """ask the running steam for a type 2 ticket without restarting anything.

    the helper writes the ticket straight into SLSsteam's cache, which the already-running steam
    hot-reloads, so this works against a steam that has never had SLSsteam injected - which is the
    whole point: no kill, no relaunch, no waiting. if that genuinely can't work (steam isn't
    running at all), fall back to starting one with SLSsteam in it, since a plain steam has
    nothing to ask.
    """
    if steam.is_running():
        got = grab(appid, max(5.0, timeout))
        if got.ok:
            return got
        first_error = got.error
    else:
        first_error = None
    # steam isn't running: it has to be started with SLSsteam for the ticket to reach the cache
    steam.launch(st, sls)
    result = grab(appid, max(5.0, timeout + STEAM_START))
    if result.ok:
        return result
    if first_error and not result.error:
        result.error = first_error
    return result


def missing_tickets(appid: str, tickets: list[Ticket], want: str) -> list[str]:
    """the ones asked for that never turned up. for both only the encrypted one counts"""
    if want not in WANTS:
        want = "both"
    needed = {"encrypted": {"encrypted"}, "normal": {"normal"}, "both": {"encrypted"}}[want]
    have = {_kind(t) for t in tickets}
    return [ticket_names(appid, k)[0] for k in sorted(needed - have)]


def activate(
    appid: str,
    timeout: float = DEFAULT_TIMEOUT,
    copy_to_clipboard: bool = True,
    auto_manage: bool = True,
    steam_bin=None,
    sls_install=None,
    want: str = "both",
) -> dict:
    added = []
    try:
        result = _activate(appid, added, timeout, copy_to_clipboard, auto_manage, steam_bin, sls_install, want)
    except BaseException:
        if added:
            _unsubscribe(added[0], {}, appid)
        raise
    if added and added[0] and result.get("missing") and not result.get("error") and not not_installed(appid):
        # the game still has to run once for the encrypted ticket, and that needs the row. `paws fix` tidies it later
        result["note"] = "the AdditionalApps row stays until that ticket lands, then run `paws fix` with steam closed"
    else:
        _unsubscribe(added[0] if added else None, result, appid)
    if not result.get("error"):
        changed = mark_activated(appid, result["tickets"])
        if changed:
            result["config_changes"] = changed
            result["denuvo"] = "DenuvoGames" in changed
    return result


def _activate(appid, added, timeout, copy_to_clipboard, auto_manage, steam_bin, sls_install, want) -> dict:
    if want not in WANTS:
        want = "both"
    from ..util.clipboard import copy as cb_copy

    sls = sls_install or find_sls()
    st = steam_bin or find_steam()
    cache = cache_dir()
    result = {"method": None, "tickets": [], "copied": False, "error": None, "want": want, "missing": []}

    if not_installed(appid):
        if not auto_manage and not steam.is_running():
            result["error"] = "steam isn't running, and paws was told not to start it"
            return result
        # ask the steam that's already up first. it answers over its own IPC, and the helper
        # drops the ticket into the cache, so nothing is restarted and nothing has to be installed
        result["method"] = "cache"
        got = _grab_without_the_game(appid, st, sls, timeout)
        if got.wrote_cache and cache is not None:
            # steam may write its own copy a moment later; give it a moment so the file we just
            # wrote is the one that ends up on disk
            found = _poll(cache, appid, timeout=GRACE + 2, want=want)
        elif got.ok and got.payload:
            # no cache dir to write into - keep the ticket in memory so the screen can still show it
            try:
                found = [make_ticket_file(appid, got.steam_id or "0", got.payload, True)]
            except Exception:
                found = []
        else:
            found = []
        if got.error and not found:
            result["error"] = got.error
        if got.wrote_cache:
            result["cache"] = str(got.cache_path)
            result["no_restart"] = True
        result["tickets"] = found
        result["missing"] = missing_tickets(appid, found, want)
        if found and copy_to_clipboard:
            result["copied"] = any(cb_copy(to_clipboard_text(t)) for t in found)
        return result

    # everything past here needs SLSsteam actually injected. the grabber above does not, which is
    # why it goes first, and why it is the one path that still works with SLSsteam uninstalled
    if not sls or not sls.config:
        result["error"] = "SLSsteam is not installed"
        return result
    if sls.kind == "windows":
        from ..windows import port
        from ..windows.port import WORKS_WITHOUT_PORT

        name = port.label(sls.port)
        result["error"] = (
            f"{name} is installed and paws can read its config and cache, but it has no way to "
            "hand paws a type 2 ticket yet - that needs knowing how the port serves them. nothing "
            "else is blocked: " + WORKS_WITHOUT_PORT
        )
        return result

    added.append(ensure_subscribed(appid))

    # no `install|appid|0` through the API: that queued a real download and is why steam jumped to install
    api_on = get_scalar("API") == "yes"
    if api_on and steam.is_running():
        result["method"] = "api"
        steam.run_game_id(appid, st, sls, wait=3.0)
        found = _poll(cache, appid, timeout=timeout, want=want)
        result["tickets"] = found
        result["missing"] = missing_tickets(appid, found, want)
        if found and copy_to_clipboard:
            result["copied"] = any(cb_copy(to_clipboard_text(t)) for t in found)
        return result

    if not auto_manage:
        result["error"] = "ticket not generated (SLS API unavailable)"
        return result

    if steam.is_running() and steam.sls_injected():
        result["method"] = "probe"
        probe_error = {}

        def _probe():
            try:
                steam.probe_running(appid, st, sls, timeout=timeout)
            except steam.SteamError as e:
                probe_error["error"] = str(e)

        runner = threading.Thread(target=_probe, daemon=True)
        runner.start()
        found = _poll(cache, appid, timeout=timeout, want=want)
        runner.join()
        if probe_error.get("error") and not found:
            result["error"] = probe_error["error"]
        result["tickets"] = found
        result["missing"] = missing_tickets(appid, found, want)
        if found and copy_to_clipboard:
            result["copied"] = any(cb_copy(to_clipboard_text(t)) for t in found)
        return result

    result["method"] = "oneshot"
    inject_error = {}

    def _inject():
        try:
            steam.one_shot_inject(st, sls, f"steam://rungameid/{appid}", timeout=timeout)
        except steam.SteamError as e:
            inject_error["error"] = str(e)

    run = threading.Thread(target=_inject, daemon=True)
    run.start()
    found = _poll(cache, appid, timeout=timeout, want=want)
    run.join()
    if "error" in inject_error:
        result["error"] = inject_error["error"]
        return result
    result["tickets"] = found
    result["missing"] = missing_tickets(appid, found, want)
    if found and copy_to_clipboard:
        result["copied"] = any(cb_copy(to_clipboard_text(t)) for t in found)
    return result
