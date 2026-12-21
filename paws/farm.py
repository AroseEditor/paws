"""card farming: idle the games that still have card drops, one at a time.

steam hands out card drops while a game is "running". farm_idle keeps a libsteam_api process
alive with the game's appid, which is what the client counts as playing - no game files, no
window. this module decides which game is next and remembers where it was.

which games still have drops comes from your public badge page, the same page idle tools read.
it needs your steam id (steam's loginusers.vdf knows it) and a public profile. drops are only a
hint: `farm run <appid>` works without the network at all.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .paths import paws_home

STATE = paws_home() / "farm.json"
STOP = paws_home() / "farm.stop"
BADGES = "https://steamcommunity.com/profiles/{}/badges/"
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


def plugin_games() -> list[dict] | None:
    """the owned-and-in-library list cardfarm.lua wrote, or None when the plugin isn't installed.

    the plugin asks steam itself (CUser:isSubscribed) for every app in the library, so this is
    the exact set that can be farmed - better than the badge page, which only knows about card
    drops and needs a public profile
    """
    from .sls.tickets import cache_dir

    directory = cache_dir()
    if directory is None:
        return None
    try:
        lines = (Path(directory) / "farm-games.txt").read_text(errors="replace").splitlines()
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
    """ask a running farm to stop (it checks between seconds) and remember why"""
    _STOP.set()
    STOP.parent.mkdir(parents=True, exist_ok=True)
    STOP.write_text(str(time.time()))
    state = load_state()
    state["running"] = False
    return save_state(state)


def stopped() -> bool:
    return _STOP.is_set() or STOP.exists()


def idle(appid: str, minutes: float) -> int:
    """run one game's idle helper for `minutes` (or until stop). the return code is the helper's"""
    env = {**os.environ, "SteamAppId": str(appid), "SteamGameId": str(appid)}
    env.pop("LD_AUDIT", None)
    argv = [sys.executable, "-m", "paws.farm_idle", str(appid), str(minutes)]
    try:
        proc = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    except OSError as error:
        print(f"couldn't start the idle helper: {error}", file=sys.stderr)
        return 1
    end = time.time() + max(0.0, minutes) * 60
    while proc.poll() is None and time.time() < end and not stopped():
        time.sleep(1)
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
    return proc.returncode or 0


def run(queue: list[dict], minutes: float = 30, cycles: int = 1, say=print) -> dict:
    """farm each game in turn. blocks until done or stopped. returns the last state"""
    state = start(queue, minutes)
    try:
        for cycle in range(max(1, cycles)):
            for index, game in enumerate(state["queue"]):
                if stopped():
                    break
                state.update(index=index, current=game, since=time.time())
                save_state(state)
                say(f"[{index + 1}/{len(state['queue'])}] idling {game['appid']} {game['name']} for {minutes:g} min")
                code = idle(game["appid"], minutes)
                if code not in (0, -15):
                    say(f"  {game['appid']} stopped early ({code}) - is steam running and logged in?")
            if stopped() or cycles <= 1:
                break
            say(f"cycle {cycle + 1}/{cycles} done")
    finally:
        state["running"] = False
        state["current"] = None
        save_state(state)
        STOP.unlink(missing_ok=True)
        _STOP.clear()
    return state
