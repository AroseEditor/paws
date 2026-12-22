from __future__ import annotations

import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor

from .. import config
from ..paths import paws_home
from .apply import apply_plan
from .plan import _in_library, plan_add

SCAN_COOLDOWN = 3600.0  # once it's scanned a big library over the network, don't pay that again every single start


def _scan_stamp_path():
    return paws_home() / "bg_add_last.json"


def _scan_cooled_down() -> bool:
    try:
        at = json.loads(_scan_stamp_path().read_text()).get("at", 0)
    except (OSError, ValueError, AttributeError):
        return False
    return time.time() - at < SCAN_COOLDOWN


def _mark_scanned() -> None:
    try:
        path = _scan_stamp_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"at": time.time()}))
    except OSError:
        pass


def _online(timeout: float = 2.0) -> bool:
    """one cheap tcp connect, not a real request: a dead connection fails this in milliseconds, so the
    whole missing-games scan can bail before it spends real time walking hundreds of depots through
    individually-timed-out lookups on a machine that has no route to steam at all right now"""
    for host in ("api.steampowered.com", "store.steampowered.com"):
        try:
            with socket.create_connection((host, 443), timeout=timeout):
                return True
        except OSError:
            continue
    return False

DEPOT_SECTIONS = ("ManifestIds", "DecryptionKeys", "AdditionalDepots")  # keyed by depot
APP_SECTIONS = ("AppIds", "AdditionalApps", "AdditionalPackageApps", "AppTokens", "DlcData")  # by hand or older paws


def _skip_path():
    return paws_home() / "bg_add_skip.json"


def _skipped() -> set[str]:
    try:
        return {str(x) for x in json.loads(_skip_path().read_text())}
    except (OSError, ValueError, TypeError):
        return set()


def remember_removed(appid: str) -> None:
    """a removed game can leave depot rows behind, and those must not bring it back on the next start"""
    try:
        path = _skip_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sorted(_skipped() | {str(appid)})))
    except OSError:
        pass


def _ids(data, sections) -> list[str]:
    found = []
    for section in sections:
        value = data.get(section)
        if isinstance(value, (dict, list)):
            found += [str(x) for x in value]
    return found


def missing_games(progress=None) -> dict[str, str]:
    """appid -> name for games the config knows about (depot keys, manifests, or an id put in by hand) that never
    went through add game, which writes both AdditionalApps and AppIds. owners() turns a dlc or depot into its game.
    a game you already have in steam isn't missing: an AdditionalApps row would only override its owner id"""
    from ..sources.depots import owners

    data = config.parsed()
    from .download import reads

    allowed = {str(a) for a in data.get("AppIds") or []}
    unlocked = {str(a) for a in data.get("AdditionalApps") or []}
    if reads("AdditionalPackageApps"):  # the build's own download row; a store package alone doesn't count there
        unlocked |= {str(a) for a in data.get("AdditionalPackageApps") or []}
    complete = allowed & unlocked
    if reads("AdditionalPackages") and not reads("AdditionalPackageApps"):  # older private: its store package
        have = {str(p) for p in data.get("AdditionalPackages") or []}
        complete |= {a for a in allowed - complete if set(_store_packages(a)) & have}
    skipped = _skipped()
    found = {}
    for appid, name in owners(_ids(data, DEPOT_SECTIONS) + _ids(data, APP_SECTIONS), progress=progress).values():
        if appid not in complete and appid not in skipped and not _in_library(appid):
            found[appid] = name
    return found


_PACKAGES = None


def _store_packages(appid: str) -> list[str]:
    """the game's store package (see sources.store.main_package), remembered in ~/.cache/paws so the live fixer
    asks the store once per game, not on every config change. [] for none, or when the store can't be reached"""
    import json
    from pathlib import Path

    global _PACKAGES
    path = Path.home() / ".cache" / "paws" / "packages.json"
    if _PACKAGES is None:
        try:
            _PACKAGES = json.loads(path.read_text())
        except (OSError, ValueError):
            _PACKAGES = {}
    if appid not in _PACKAGES:
        from ..sources import from_store
        from ..sources.base import SourceError

        try:
            _PACKAGES[appid] = [str(p) for p in from_store(appid).packages or []]
        except (OSError, ValueError, SourceError):
            return []  # offline: ask again next time
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(_PACKAGES))
        except OSError:
            pass
    return _PACKAGES[appid]


def _plan(appid: str, name: str):
    from ..sources import from_store
    from ..sources.base import SourceError

    packages = []
    try:
        info = from_store(appid)
        name = name or info.name or ""
        packages = [str(p) for p in info.packages or []]
    except (OSError, ValueError, SourceError):
        pass
    return plan_add(appid, name=name, packages=packages)


def add_missing(report=None) -> list[str]:
    """the background half of add game. network first, and only then the one short batch of config writes, since
    config.batch is shared by the whole process and this runs on a worker thread"""
    from ..sources.store import free_ids

    tell = report or (lambda *_: None)
    missing = missing_games(lambda done, total: tell("checking", done, total))
    if not missing:
        return []
    tell("adding", 0, len(missing))
    with ThreadPoolExecutor(max_workers=8) as pool:
        plans = list(pool.map(lambda item: _plan(*item), missing.items()))
    if not plans:
        return []
    free_ids([p.appid for p in plans])  # apply_plan reuses this answer instead of asking inside the batch
    added = []
    with config.batch():
        for number, plan in enumerate(plans, 1):
            tell("adding", number, len(plans), plan.name or plan.appid)
            # nudge=False: starting up must never kick off a download for every game it finds
            result = apply_plan(plan, nudge=False)
            if result.get("free"):  # refused for good, so it isn't looked up again every start
                remember_removed(plan.appid)
            elif result.get("added"):
                added.append(plan.name or plan.appid)
    return added


def name_rows() -> bool:
    """every row gets its game's full name. a failed lookup only leaves a row unnamed until the next try"""
    from ..config.tidy import tidy, unnamed_ids
    from ..sources.depots import names

    try:
        return tidy(names(unnamed_ids()))
    except Exception:
        return False


def run(report=None) -> list[str]:
    """what paws does at every start: add games that are missing, then put names and order on the config rows.
    the missing-games part is network bound and a big library can mean hundreds of lookups, so it only
    actually runs once per SCAN_COOLDOWN - every start still gets the cheap local fixups below"""
    from .. import settings
    if not settings.get_setting("auto_add_games") or settings.missing_reason():
        return []
    from ..steam.sync import restore
    from .download import unblock

    added = []
    if not _scan_cooled_down() and _online():
        added = add_missing(report)
        _mark_scanned()
    try:
        from .download import demote_private_apps, drop_private_sections

        moved = demote_private_apps()
        if moved:
            added.append(
                f"moved {len(moved)} game(s) to AdditionalApps: the installed build doesn't read AdditionalPackageApps"
            )
        gone = drop_private_sections()
        if gone:
            added.append(f"removed {', '.join(gone)}: the installed build doesn't read them (keys kept for steam)")
    except Exception:
        pass
    try:
        added += [f"{name} (download fixed)" for name in unblock()]
    except Exception:
        pass
    try:  # steam moved or reinstalled: its keys and manifests back from config.yaml and paws' copy
        put_back = restore()
        if put_back.get("error") == "steam is running":
            from ..steam.sync import missing

            keys, manifests = missing()
            if keys or manifests:
                added.append("steam is missing download keys: Status / Doctor > Repair fixes it (restarts steam)")
        elif put_back.get("keys") or put_back.get("manifests"):
            added.append(f"{put_back['keys']} key(s) and {put_back['manifests']} manifest(s) back in steam")
    except Exception:
        pass
    if report is not None:
        report("done", len(added), len(added))
    name_rows()
    return added
