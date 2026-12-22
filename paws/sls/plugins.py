from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from ..config.scalars import get_scalar, set_scalar
from ..identity import give
from ..manifest.lua import LuaManifest
from ..paths import default_config_dir
from ..util.backup import backup_file
from .errors import SlsError

NAME_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,63}")
META_LINE = re.compile(r"^--\s*([A-Za-z][\w ]*):\s*(.*?)\s*$")
MAX_ZIP_BYTES = 512 * 1024


def plugins_dir() -> Path:
    """where SLSsteam itself reads .lua plugins from and hot-reloads on any change"""
    return default_config_dir() / "plugins"


def disabled_dir() -> Path:
    """paws' own holding pen: a plugin sitting here is off, SLSsteam never sees it"""
    return default_config_dir() / "plugins-disabled"


def valid_name(name: str) -> bool:
    return bool(NAME_OK.fullmatch(name.strip()))


def master_on() -> bool:
    return (get_scalar("Plugins") or "no").strip().lower() in ("yes", "true", "on", "1")


def set_master(on: bool) -> None:
    set_scalar("Plugins", "yes" if on else "no")


def read_meta(path: Path) -> dict[str, str]:
    """the `-- key: value` comment lines at the top of the file, however many of them there are"""
    meta: dict[str, str] = {}
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return meta
    for line in lines:
        if not line.strip():
            continue
        found = META_LINE.match(line)
        if not found:
            break
        meta[found.group(1).strip().lower()] = found.group(2)
    return meta


@dataclass
class Plugin:
    name: str
    path: Path
    enabled: bool
    meta: dict[str, str] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.meta.get("name") or self.name

    @property
    def author(self) -> str:
        return self.meta.get("author", "")

    @property
    def version(self) -> str:
        return self.meta.get("version", "")

    @property
    def desc(self) -> str:
        return self.meta.get("desc", "")


def list_plugins() -> list[Plugin]:
    out = []
    for folder, enabled in ((plugins_dir(), True), (disabled_dir(), False)):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.lua")):
            out.append(Plugin(path.stem, path, enabled, read_meta(path)))
    return sorted(out, key=lambda p: p.name.lower())


def find(name: str) -> Plugin | None:
    return next((p for p in list_plugins() if p.name == name), None)


def _slug(name: str) -> str:
    """a lua-safe global table name for the template: letters, digits, underscore, never starting with a digit"""
    slug = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_") or "Plugin"
    return f"P_{slug}" if slug[0].isdigit() else slug


TEMPLATE = """-- name: {name}
-- author: {author}
-- version: {version}
-- desc: {desc}

-- a plugin is plain lua, hot reloaded by SLSsteam whenever this file changes (see docs/Lua in SLSsteam's repo
-- for the full api: log, curl, memhlp, LuaHook, LuaMutex, CConfig...). the guard below keeps it from running
-- its setup twice if SLSsteam reloads it.
{slug} = {slug} or {{ setup = false }}
if {slug}.setup then
    return
end
{slug}.setup = true

log.info("{name} loaded")

-- your code goes here
"""


def new_plugin(name: str, author: str = "", version: str = "1.0.0", desc: str = "", enabled: bool = False) -> Plugin:
    if not valid_name(name):
        raise SlsError("a plugin name can use letters, digits, spaces, - and _ (and can't start with one of those)")
    if find(name) is not None:
        raise SlsError(f"there's already a plugin called {name}")
    folder = plugins_dir() if enabled else disabled_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.lua"
    path.write_text(TEMPLATE.format(name=name, author=author, version=version, desc=desc, slug=_slug(name)))
    return Plugin(name, path, enabled, read_meta(path))


def enable(name: str) -> Plugin:
    plugin = find(name)
    if plugin is None:
        raise SlsError(f"no plugin called {name}")
    if plugin.enabled:
        return plugin
    plugins_dir().mkdir(parents=True, exist_ok=True)
    target = plugins_dir() / plugin.path.name
    plugin.path.rename(target)
    return Plugin(name, target, True, plugin.meta)


def disable(name: str) -> Plugin:
    plugin = find(name)
    if plugin is None:
        raise SlsError(f"no plugin called {name}")
    if not plugin.enabled:
        return plugin
    disabled_dir().mkdir(parents=True, exist_ok=True)
    target = disabled_dir() / plugin.path.name
    plugin.path.rename(target)
    return Plugin(name, target, False, plugin.meta)


def remove(name: str) -> str:
    plugin = find(name)
    if plugin is None:
        raise SlsError(f"no plugin called {name}")
    kept = backup_file(plugin.path)
    plugin.path.unlink()
    return f"removed {name}" + (f" (a copy is in the backups: {kept})" if kept else "")


def _looks_like_a_manifest_lua(path: Path) -> bool:
    """the depot-key generators dropped on the game-add screen are also .lua, but they're data, not a plugin"""
    manifest = LuaManifest(path)
    manifest.parse()
    return bool(manifest.app_ids or manifest.app_tokens or manifest.manifest_ids or manifest.decryption_keys)


_GAME_CALLS = re.compile(r"\b(?:addappid|addtoken|addapptoken|setmanifestid|setdepotkey|adddlc|adddlcname)\s*\(")
_PLUGIN_CALLS = re.compile(
    r"\b(?:SLS\.|LuaHook|LuaMutex|memhlp|patternScan|CConfig|registerCallback|curl\.|log\.|ffi\.)"
)


def _is_downloader_text(text: str) -> bool:
    return DOWNLOAD_KEYS <= frozenset(_READS.findall(text)) and "GetManifestRequestCode" in text


def is_plugin_bytes(data: bytes) -> bool:
    """a SLSsteam lua plugin, not one of the depot-key scripts a game bundle carries"""
    text = data.decode(errors="replace")
    if _GAME_CALLS.search(text):
        return False
    return bool(_PLUGIN_CALLS.search(text)) or _is_downloader_text(text)


def is_plugin_lua(path: Path) -> bool:
    try:
        return is_plugin_bytes(Path(path).read_bytes())
    except OSError:
        return False


def _unique_path(folder: Path, stem: str) -> Path:
    candidate = folder / f"{stem}.lua"
    n = 1
    while candidate.exists():
        candidate = folder / f"{stem} ({n}).lua"
        n += 1
    return candidate


def import_plugin(source: Path, enabled: bool = False) -> Plugin:
    """a .lua file, or a .zip with exactly one .lua in it (paws' own export, or one someone shared)"""
    source = Path(source).expanduser()
    if not source.is_file():
        raise SlsError(f"no such file: {source}")
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as archive:
            luas = [n for n in archive.namelist() if n.lower().endswith(".lua") and not n.endswith("/")]
            if len(luas) != 1:
                raise SlsError(f"expected exactly one .lua inside the zip, found {len(luas)}")
            data = archive.read(luas[0])
            stem = Path(luas[0]).stem
    elif source.suffix.lower() == ".lua":
        data = source.read_bytes()
        stem = source.stem
    else:
        raise SlsError("that's not a .lua file or a .zip with one inside")
    if len(data) > MAX_ZIP_BYTES:
        raise SlsError("that's way bigger than a plugin should be")
    text = data.decode(errors="replace")
    if _is_downloader_text(text):
        installed = install_download(data=data, dropped=True)
        target = Path(installed["path"])
        return Plugin(target.stem, target, True, read_meta(target))
    folder = plugins_dir() if enabled else disabled_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = _unique_path(folder, stem)
    target.write_text(text)
    give(target)
    give(folder)
    if _looks_like_a_manifest_lua(target):
        target.unlink()
        raise SlsError(
            f"{source.name} looks like a depot-key .lua (from a game), not a plugin: add it as a game instead"
        )
    return Plugin(target.stem, target, enabled, read_meta(target))


def export_plugin(name: str, dest_dir: Path) -> Path:
    plugin = find(name)
    if plugin is None:
        raise SlsError(f"no plugin called {name}")
    dest_dir = Path(dest_dir).expanduser()
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / f"{plugin.name}.paws-plugin.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(plugin.path, plugin.path.name)
    return target


# ---- the download plugin ----------------------------------------------------------------------
# a plugin can read config keys the .so never does, and that's how the public build downloads. download.lua does what
# private builds do natively: it puts AdditionalDepots into package 0 so steam counts those depots as yours, hands
# steam the DecryptionKeys when it asks its config store for a depot key, and fetches the manifest request code valve
# refuses for a game you don't own. without it every game on a public build sits at 0 B, and steam deletes an
# unlicensed game's files at its next start

DOWNLOAD = "download.lua"
# paws ships one 32-bit copy for offline installs; the version-aware variants live in the public plugin collection
# and are picked by plugin_manifest. DOWNLOAD_SHA256 stays as the hash of that bundled copy (also the name older
# callers/tests use), not as the hash of every plugin paws will install.
DOWNLOAD_SHA256 = "8e822aecfea085cfcada45b9ed0e8f2c09bc04b76c667cc1904342c9197be627"
BUNDLED = Path(__file__).resolve().parent.parent / "data" / "plugins" / DOWNLOAD
DOWNLOAD_KEYS = frozenset({"AdditionalDepots", "DecryptionKeys"})

_READS = re.compile(r'SLS\.config:get\w*\(\s*"(\w+)"')
_PATTERNS = re.compile(r'patternScan\(\s*"([0-9A-Fa-f? ]+)"')
_FACTS: dict = {}


def live_files() -> list[Path]:
    """the .lua files SLSsteam runs (plugins-disabled is paws' own folder, it never looks there)"""
    try:
        return sorted(p for p in plugins_dir().glob("*.lua") if p.is_file())
    except OSError:
        return []


def _facts(path: Path) -> tuple[frozenset[str], tuple[str, ...], bool, str]:
    """(config keys it reads, its byte patterns, whether it does downloads, sha256), remembered per file version"""
    import hashlib

    stamp = (str(path), path.stat().st_mtime_ns)
    if stamp not in _FACTS:
        raw = path.read_bytes()
        text = raw.decode(errors="replace")
        reads = frozenset(_READS.findall(text))
        downloads = DOWNLOAD_KEYS <= reads and "GetManifestRequestCode" in text
        _FACTS[stamp] = (reads, tuple(_PATTERNS.findall(text)), downloads, hashlib.sha256(raw).hexdigest())
    return _FACTS[stamp]


def keys_read() -> frozenset[str]:
    """config keys the live plugins read. none when SLSsteam doesn't run them (Plugins isn't on)"""
    if not master_on():
        return frozenset()
    out: set[str] = set()
    for path in live_files():
        try:
            out |= _facts(path)[0]
        except OSError:
            continue
    return frozenset(out)


def downloader_files() -> list[Path]:
    """every live plugin that does downloads. there should only ever be one: two hook the same functions twice"""
    out = []
    for path in live_files():
        try:
            if _facts(path)[2]:
                out.append(path)
        except OSError:
            continue
    return out


def downloader() -> Path | None:
    """the live plugin that does downloads, whatever it's called"""
    found = downloader_files()
    return found[0] if found else None


def download_ready() -> bool:
    return master_on() and downloader() is not None


def steam_client() -> Path | None:
    """the steamclient.so SLSsteam and its plugins hook: 32-bit, or 64-bit on steam's steamrt64 client"""
    try:
        from ..steam.find import find_steam

        steam = find_steam()
    except (ImportError, OSError):
        return None
    if not steam or not steam.root:
        return None
    from ..steam.tinker import active_client

    return active_client(Path(steam.root))


_CODE: dict = {}


def missing_patterns(path: Path) -> list[str] | None:
    """the plugin's byte patterns this steam client doesn't have. a steam update moves code around, and a plugin that
    can't find its spot can't hook it. None when there's no client or nothing to check"""
    from ..util import elf

    client = steam_client()
    try:
        patterns = _facts(path)[1]
        if client is None or not patterns:
            return None
        stamp = (str(client), client.stat().st_mtime_ns)
        if stamp not in _CODE:
            _CODE.clear()
            _CODE[stamp] = elf.code(client)
    except OSError:
        return None
    code = _CODE[stamp]
    return [p for p in patterns if not elf.matches(p, code)] if code else None


def bundled_download() -> bytes | None:
    """paws' own 32-bit copy, when it's there and still the checked file.

    a windows checkout with core.autocrlf hands the .lua over with CRLF, which changes its
    sha256 without changing a single line of lua. compare (and install) the LF form, the one
    the hash was pinned on"""
    import hashlib

    try:
        raw = BUNDLED.read_bytes()
    except OSError:
        return None
    data = raw.replace(b"\r\n", b"\n")
    return data if hashlib.sha256(data).hexdigest() == DOWNLOAD_SHA256 else None


def selected_download(refresh: bool = False) -> tuple[dict, str] | None:
    """the plugin entry for this steam build / SLS version, or None when the manifest can't be read"""
    from . import plugin_manifest as pm

    try:
        return pm.select(pm.load_manifest(refresh=refresh), pm.current_key())
    except (SlsError, OSError, ValueError):
        return None


def fetch_download(entry: dict | None = None) -> bytes:
    """the plugin for this client from the repo; the bundled 32-bit copy only when there's no selection to be made"""
    from . import plugin_manifest as pm

    if entry is None:
        selected = selected_download()
        if selected is not None:
            entry = selected[0]
        else:
            from .plugin_manifest import current_key

            if current_key()["steam_arch"] == 64:
                raise SlsError(
                    "the 64-bit Steam client needs the x64 download plugin, but there's no entry for this "
                    "Steam / SLSsteam version (or the public plugin collection couldn't be reached). connect, "
                    "try again, and check for a plugin update"
                )
            shipped = bundled_download()
            if shipped is None:
                raise SlsError("couldn't find a download plugin for this steam / SLSsteam version")
            return shipped
    return pm.fetch(entry)


def installed_matches(entry: dict) -> bool:
    """whether the one live downloader is the selected plugin"""
    import hashlib

    found = downloader_files()
    if len(found) != 1:
        return False
    try:
        return hashlib.sha256(found[0].read_bytes()).hexdigest() == entry["sha256"]
    except OSError:
        return False


def _plugin_name(entry: dict | None) -> str:
    """the file name the collection gives the downloader (owl.lua), so the folder matches the repo"""
    name = str((entry or {}).get("file") or DOWNLOAD)
    name = Path(name).name
    if not name.lower().endswith(".lua") or name in (".", ".."):
        return DOWNLOAD
    return name


def _steam_closed():
    from ..steam import is_running

    if is_running():
        raise SlsError(
            "close steam first: SLSsteam loads plugins when steam starts, and its author warns against swapping one "
            "under a running steam"
        )


def arch_report() -> dict:
    """both word sizes that matter: the steam client and the SLSsteam library injected into it"""
    from . import plugin_manifest as pm

    key = pm.current_key()
    steam, sls = key.get("steam_arch"), key.get("sls_arch")
    problem = None
    if steam and sls and steam != sls:
        problem = (
            f"steam is running its {steam}-bit client but SLSsteam is {sls}-bit, so neither plugin can hook it. "
            "install the matching SLSsteam build first (`paws steam arch 64` switches a 64-bit client on)"
        )
    return {
        "steam_arch": steam,
        "sls_arch": sls,
        "steam_build": key.get("steam_build", ""),
        "sls_version": key.get("sls_version", ""),
        "compatible": problem is None,
        "problem": problem,
    }


def _check_arch() -> None:
    report = arch_report()
    if not report["compatible"]:
        raise SlsError(report["problem"])


def collection_plugins(refresh: bool = False) -> list[dict]:
    """the optional plugins in the public collection, marked with whether they're already installed"""
    from . import plugin_manifest as pm

    arch = pm.current_key().get("steam_arch")
    out = []
    for entry in pm.collection(pm.load_manifest(refresh=refresh)):
        if arch and str(entry.get("steam_arch")) not in (str(arch), "*"):
            continue
        present = any(p.name == Path(entry["file"]).stem for p in list_plugins())
        out.append({**entry, "steam_arch": entry.get("steam_arch", arch), "installed": present})
    return out


def _write_plugin(folder: Path, name: str, data: bytes) -> Path:
    import os

    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    target = folder / name
    part = folder / (name + ".part")
    part.write_bytes(data)
    os.chmod(part, 0o600)
    part.replace(target)
    return target


def install_collection(name: str, refresh: bool = False) -> dict:
    """fetch one optional plugin from the public collection, hash-checked, into SLSsteam's live plugins folder"""
    from . import plugin_manifest as pm

    _check_arch()
    arch = pm.current_key()["steam_arch"]
    entry = pm.collection_entry(name, arch, pm.load_manifest(refresh=refresh))
    if entry is None:
        raise SlsError(f"{name} isn't in the public plugin collection for this {arch}-bit steam client")
    if master_on():
        _steam_closed()
    data = pm.fetch(entry)
    target = _write_plugin(plugins_dir(), entry["file"], data)
    return {
        "ok": True,
        "name": entry["name"],
        "path": str(target),
        "version": entry.get("version", ""),
        "steam_arch": entry.get("steam_arch"),
        "sha256": entry["sha256"],
        "source": "remote",
    }


def _missing_patterns_bytes(data: bytes) -> list[str] | None:
    """the same byte-pattern check as missing_patterns(), for a file that isn't installed yet"""
    from ..util import elf

    client = steam_client()
    patterns = tuple(_PATTERNS.findall(data.decode(errors="replace")))
    if client is None or not patterns:
        return None
    try:
        stamp = (str(client), client.stat().st_mtime_ns)
        if stamp not in _CODE:
            _CODE.clear()
            _CODE[stamp] = elf.code(client)
    except OSError:
        return None
    code = _CODE[stamp]
    return [pattern for pattern in patterns if not elf.matches(pattern, code)] if code else None


def install_download(data: bytes | None = None, entry: dict | None = None, dropped: bool = False) -> dict:
    """download.lua in, Plugins on, DisableUpdates off and the two sections it reads in the config.

    SLSsteam runs plugins at steam's start and on a .lua change, never on a config change (lua.cpp, config.cpp). so
    with Plugins off the file goes in first (that change runs nothing) and Plugins goes on after it: the plugin loads
    at the next start, nothing gets hooked into a running steam. with Plugins already on, writing it would do exactly
    that, so steam has to be closed then.

    DisableUpdates makes SLSsteam fail IClientAppManager::GetUpdateInfo for every AdditionalApps game. that's where
    steam's ui gets a download's size and progress, so with it on the game shows 0 B next to its bar"""
    import hashlib
    import os

    from .. import config
    from ..steam import is_running

    _check_arch()
    running = is_running()
    if running and master_on():
        _steam_closed()
    if entry is None and data is None:
        # the manifest knows which plugin fits this steam build and SLS version. try it first: the bundled copy is
        # 32-bit only and would silently fail on the steamrt64 client. it's the offline fallback, not the default.
        selected = selected_download()
        if selected is not None:
            entry, _ = selected
            expected = entry["sha256"]
        else:
            from .plugin_manifest import current_key

            if current_key()["steam_arch"] == 64:
                raise SlsError(
                    "the 64-bit Steam client needs the x64 download plugin, but there's no entry for this "
                    "Steam / SLSsteam version (or the public plugin collection couldn't be reached). connect, "
                    "try again, and check for a plugin update"
                )
            shipped = bundled_download()
            if shipped is None:
                raise SlsError("couldn't find a download plugin for this steam / SLSsteam version")
            data, expected = shipped, DOWNLOAD_SHA256
    elif dropped and data is not None and entry is None:
        from . import plugin_manifest as pm

        entry = pm.entry_for_bytes(data, pm.current_key().get("steam_arch"))
        expected = entry["sha256"] if entry is not None else None
    elif entry is not None:
        expected = entry["sha256"]
    else:
        expected = DOWNLOAD_SHA256
    data = data if data is not None else fetch_download(entry)
    if expected is not None and hashlib.sha256(data).hexdigest() != expected:
        raise SlsError("that isn't the download.lua paws checked, so it wasn't installed")
    if expected is None:
        missing = _missing_patterns_bytes(data)
        if missing:
            raise SlsError(
                "that download.lua doesn't fit this steam client: " + ", ".join(missing) + " aren't in steamclient.so"
            )
    folder = plugins_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)  # SLSsteam won't load from a plugins folder others can write to
    target_name = _plugin_name(entry)
    parked = disabled_dir() / target_name
    if parked.is_file():
        parked.unlink()
    # one downloader only. an old download.lua, or a hand-copied owl.lua, would hook the same functions a second
    # time, so anything else that does downloads is set aside (never deleted: plugins-disabled keeps it)
    duplicates = [p for p in downloader_files() if p.name != target_name]
    set_aside = []
    if duplicates:
        disabled_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(disabled_dir(), 0o700)
    for path in duplicates:
        moved = disabled_dir() / path.name
        path.replace(moved)
        set_aside.append(str(moved))
    target = folder / target_name
    part = folder / (target_name + ".part")
    part.write_bytes(data)
    os.chmod(part, 0o600)
    part.replace(target)
    was_on = master_on()
    updates_were_off = (config.get_scalar("DisableUpdates") or "").strip().lower() in ("yes", "true", "on", "1")
    with config.batch():
        if not was_on:
            set_master(True)
        if updates_were_off:
            config.set_scalar("DisableUpdates", "no")
        added = config.fill_missing(only=DOWNLOAD_KEYS)
    result = {
        "ok": True,
        "path": str(target),
        "plugins_turned_on": not was_on,
        "updates_turned_on": updates_were_off,
        "sections_added": added,
        "restart_steam": running,
        "set_aside": set_aside,
    }
    if entry is not None:
        result.update(
            plugin_version=entry.get("version", ""),
            steam_arch=entry.get("steam_arch"),
            steam_build=entry.get("steam_build"),
            sls_version=entry.get("sls_version"),
            source="remote",
        )
    else:
        result["source"] = "bundled"
    if dropped:
        result["source"] = "dropped"
        result["sha256"] = hashlib.sha256(data).hexdigest()
    return result


def remove_download() -> dict:
    """every live downloader (owl.lua, an old download.lua) goes to plugins-disabled, the same as Enable/Disable
    does, so it can come back"""
    _steam_closed()
    found = downloader_files()
    if not found:
        return {"ok": True, "removed": None}
    disabled_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    moved = []
    for path in found:
        target = disabled_dir() / path.name
        path.replace(target)
        moved.append(str(target))
    return {"ok": True, "removed": moved[-1], "removed_all": moved}


# ---- keeping it in step with the collection ---------------------------------------------------
# the downloader lives in someone else's repo (paws-plugins) and gets new builds when steam updates. checking on
# every start would hit the network for nothing most of the time, so the check is throttled by the same
# update_interval_min the paws update uses. PAWS_NO_PLUGIN_SYNC turns it off.

SYNC_STATE = default_config_dir() / "download-plugin-sync.json"
SYNC_MIN_SECONDS = 60.0


def _sync_due() -> bool:
    import json
    import time

    from .. import settings

    try:
        minutes = float(settings.get_setting("update_interval_min") or 5)
    except (TypeError, ValueError):
        minutes = 5.0
    every = max(SYNC_MIN_SECONDS, minutes * 60)
    try:
        checked = float(json.loads(SYNC_STATE.read_text()).get("checked", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return True
    return time.time() - checked >= every


def _sync_done() -> None:
    import json
    import time

    try:
        SYNC_STATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        SYNC_STATE.write_text(json.dumps({"checked": time.time()}))
    except OSError:
        pass


def sync_download(refresh: bool = False) -> dict | None:
    """keep exactly one downloader in SLSsteam's folder: the build the public collection picks for this client.
    quiet on purpose: no SLSsteam, offline, steam running or an arch mismatch all just mean nothing changed"""
    try:
        from .find import find_sls

        sls = find_sls()
        if sls is None or sls.sls_so is None:
            return None
        selected = selected_download(refresh=refresh)
        if selected is None:
            return None
        entry, how = selected
        found = downloader_files()
        if len(found) == 1 and found[0].name == _plugin_name(entry) and installed_matches(entry):
            return {
                "state": "current",
                "path": str(found[0]),
                "plugin_version": entry.get("version", ""),
                "match": how,
            }
        result = install_download(entry=entry)
        return {**result, "state": "installed", "match": how}
    except (SlsError, OSError, ValueError, KeyError):
        return None


def maybe_sync_download(refresh: bool = False) -> dict | None:
    """sync_download, at most once per update interval. PAWS_NO_PLUGIN_SYNC (or a non-tty) turns it off"""
    import os

    if os.environ.get("PAWS_NO_PLUGIN_SYNC"):
        return None
    if not _sync_due():
        return None
    result = sync_download(refresh=refresh)
    _sync_done()
    return result
