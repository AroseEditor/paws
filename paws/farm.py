"""card farming, the SLSsteam way.

the idling is SLSsteam's: its `IdleStatus` config key is injected as the played game, which is
what makes steam hand out card drops. the cardfarm.lua plugin applies it (writes IdleStatus, asks
SLSsteam to reload), and paws only says which game and for how long, then reads back what the
plugin reports. the plugin also drops the idle when paws stops heartbeating the request, so
closing paws ends the farm even without a stop.

files in SLSsteam's cache, shared with the plugin:
    farm-now.txt     appid<TAB>minutes<TAB>heartbeat   paws writes, empty = stop
    farm-status.txt  appid / applied / updated         the plugin writes
    farm-games.txt   appid<TAB>name                    the plugin writes (owned AND in library)
"""

from __future__ import annotations

import html
import json
import os
import re
import threading
import time
from pathlib import Path

from .paths import paws_home

STATE = paws_home() / "farm.json"
STOP = paws_home() / "farm.stop"
BADGES = "https://steamcommunity.com/profiles/{}/badges/"
HEARTBEAT = 15.0  # seconds between request refreshes. the plugin drops it after two minutes without one
_STOP = threading.Event()

_ROW = re.compile(r'(?=<div[^>]+class="badge_row)')
_GAMECARDS = re.compile(r"gamecards/(\d+)/")
_DROPS = re.compile(r"(\d+)\s+card\s+drops?\s+remaining", re.I)
_NAME = re.compile(r'class="badge_title"[^>]*>\s*([^<]+)', re.I)


def current_steam_id() -> str | None:
    """the signed-in account: steam's loginusers.vdf marks the most recent one, else a cached ticket"""
    from .steam.find import find_steam

    st = find_steam()
    if st is not None and st.root:
        try:
            text = (Path(st.root) / "config/loginusers.vdf").read_text(errors="replace")
        except OSError:
            text = ""
        for found in re.finditer(r'"(\d{17})"\s*\{([^}]*)\}', text):
            if re.search(r'"MostRecent"\s+"1"', found.group(2)):
                return found.group(1)
    from .sls import tickets

    for ticket in tickets.list_tickets():
        if ticket.steam_id.isdigit() and ticket.steam_id != "0":
            return ticket.steam_id
    return None


def parse_badges(text: str) -> list[dict]:
    """[{appid, name, drops}] for the game badges with card drops left"""
    out = []
    for chunk in _ROW.split(text or ""):
        link, left = _GAMECARDS.search(chunk), _DROPS.search(chunk)
        if not link or not left:
            continue
        name = _NAME.search(chunk)
        out.append(
            {
                "appid": link.group(1),
                "name": html.unescape(name.group(1)).strip() if name else "",
                "drops": int(left.group(1)),
            }
        )
    return out


def drops(steam_id: str | None = None) -> list[dict]:
    """games with card drops remaining, from the public badge page"""
    from .util import http

    sid = steam_id or current_steam_id()
    if not sid:
        raise ValueError("can't tell your steam id: log into steam once, or pass --steamid")
    text = http.get_text(BADGES.format(sid), timeout=15)
    return parse_badges(text)


# ---- the plugin's files -----------------------------------------------------------------------
def cache_dir() -> Path | None:
    from .sls.tickets import cache_dir as sls_cache

    found = sls_cache()
    return Path(found) if found else None


def plugin_games() -> list[dict] | None:
    """the owned-and-in-library list cardfarm.lua wrote, or None when the plugin isn't installed.

    the plugin asks steam itself (CUser:isSubscribed) for every app in the library, so this is
    the exact set that can be farmed - better than the badge page, which only knows about card
    drops and needs a public profile
    """
    directory = cache_dir()
    if directory is None:
        return None
    try:
        lines = (directory / "farm-games.txt").read_text(errors="replace").splitlines()
    except OSError:
        return None
    rows = []
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        appid, _, name = line.partition("\t")
        if appid.strip().isdigit():
            rows.append({"appid": appid.strip(), "name": name.strip(), "drops": "?"})
    return rows


def request(appid: str | int | None = None, minutes: float = 30.0) -> Path:
    """ask cardfarm.lua to idle this game (None = stop). it writes IdleStatus and reloads SLSsteam"""
    directory = cache_dir()
    if directory is None:
        raise ValueError("no SLSsteam cache folder to talk to the plugin through - is SLSsteam set up?")
    target = directory / "farm-now.txt"
    if appid in (None, "", 0, "0"):
        target.write_text("")
    else:
        target.write_text(f"{appid}\t{minutes:g}\t{int(time.time())}\n")
    return target


def plugin_status() -> dict:
    """what the plugin last reported: {"appid", "applied", "updated"}"""
    out = {"appid": None, "applied": None, "updated": None}
    directory = cache_dir()
    if directory is None:
        return out
    try:
        text = (directory / "farm-status.txt").read_text(errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        key, _, value = line.partition("\t")
        if key in out and value.strip().isdigit():
            out[key] = int(value.strip())
    return out


# ---- state ------------------------------------------------------------------------------------
def load_state() -> dict:
    try:
        data = json.loads(STATE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> dict:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1))
    return state


def start(queue: list[dict], minutes: float = 30) -> dict:
    """remember what's going to be farmed. the caller runs it (run / the tui worker)"""
    _STOP.clear()
    STOP.unlink(missing_ok=True)
    state = {
        "running": True,
        "queue": [{"appid": str(game["appid"]), "name": game.get("name", "")} for game in queue],
        "index": 0,
        "minutes": float(minutes),
        "started": time.time(),
        "current": None,
    }
    return save_state(state)


def stop() -> dict:
    """ask a running farm to stop, and stop the idle right away when the plugin can be reached"""
    _STOP.set()
    STOP.parent.mkdir(parents=True, exist_ok=True)
    STOP.write_text(str(time.time()))
    try:
        request(None)
    except (OSError, ValueError):
        pass
    state = load_state()
    state["running"] = False
    return save_state(state)


def stopped() -> bool:
    return _STOP.is_set() or STOP.exists()


def run(queue: list[dict], minutes: float = 30, cycles: int = 1, say=print) -> dict:
    """ask the plugin to idle each game in turn. blocks until done or stopped."""
    state = start(queue, minutes)
    try:
        for cycle in range(max(1, cycles)):
            for index, game in enumerate(state["queue"]):
                if stopped():
                    break
                state.update(index=index, current=game, since=time.time())
                save_state(state)
                say(f"[{index + 1}/{len(state['queue'])}] idling {game['appid']} {game['name']} for {minutes:g} min")
                end = time.time() + minutes * 60
                while time.time() < end and not stopped():
                    request(game["appid"], minutes)  # the heartbeat: no paws, no idle
                    time.sleep(HEARTBEAT)
                request(None)
            if stopped() or cycles <= 1:
                break
            say(f"cycle {cycle + 1}/{cycles} done")
    finally:
        try:
            request(None)
        except (OSError, ValueError):
            pass
        state["running"] = False
        state["current"] = None
        save_state(state)
        STOP.unlink(missing_ok=True)
        _STOP.clear()
    return state
