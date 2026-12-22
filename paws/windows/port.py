"""SLSsteam itself is linux only. on windows its ports live here.

Three ports are known, each with its own home, so telling them apart never needs a guess:

  - Crack Steam: the fork paws was extended for. Its payload is `SLSPayload.dll` next to
    steam.exe (internal name SLSsteam), its config is `%AppData%\\SLSCrackSteam`, and it takes
    steam over through IFEO: steam.exe starts `SLSLoader.exe`, which starts `steam_real.exe`.
    The loader speaks `--install`, `--uninstall` and `--ifeo`, so paws drives it instead of
    copying files around behind its back.
  - HubCapTools: a steam DLL proxy that drops `dwrite.dll` next to steam.exe. It
    keeps its config under `<steamdir>/config/hubcaptools`, ticket cache one level down.
  - OpenValve: a manager, with the standard SLSsteam config at `%AppData%\\SLSsteam`. There is
    nothing to download or unpack for it, so paws only ever reads and writes that config. It
    may not be released yet - "not there" is a normal answer, not an error.

what paws can genuinely do for them, without guessing:
  - find each one and say which is active (and which others are present too)
  - read and write the active port's config / cache / plugins folder
  - install / update / remove through the port's own launcher where it has one, or through
    HubCapTools' verified installer
  - say what is still blocked instead of pretending"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

# the installer lives in the repo root rather than a github release, so the release picker in
# sls/release.py can't see it - the file is found by listing the repo through the contents api
HUB_CAP_REPO = "one-eyed-queen/HubCapTools"
HUB_CAP_CONTENTS_API = f"https://api.github.com/repos/{HUB_CAP_REPO}/contents"
HUB_CAP_RAW = f"https://raw.githubusercontent.com/{HUB_CAP_REPO}/main"
# HubcapTools_Setup_<date>_<shortsha>.exe -> the short sha is the version the site quotes
SETUP_NAME = re.compile(r"^HubcapTools_Setup_(\d{4}-\d{2}-\d{2})_([0-9a-f]{7,40})\.exe$", re.I)
DLL_NAME = "dwrite.dll"
CONFIG_DIRNAME = "hubcaptools"

# Crack Steam: the payload, the IFEO launcher and the real client it starts
CRACK_STEAM_DIRNAME = "SLSCrackSteam"
CRACK_STEAM_PAYLOAD = "SLSPayload.dll"
CRACK_STEAM_LOADER = "SLSLoader.exe"
STEAM_REAL = "steam_real.exe"

# priority order, most specific first. Crack Steam is checked first because its IFEO launcher is
# the only one that takes steam.exe over by name; the other two only drop files.
PORT_TITLES = {
    "cracksteam": "Crack Steam",
    "hubcaptools": "HubCapTools",
    "openvalve": "OpenValve",
}
PORTS = tuple(PORT_TITLES)

UNDER_CONSTRUCTION = (
    "windows support is under construction: paws manages the SLSsteam windows ports (Crack Steam, "
    "HubCapTools, OpenValve) as far as their own installers and config layouts are known. adding games "
    "to the config works already"
)
# what still works on windows without a port. everything else is blocked on how the ports serve
# tickets and install themselves
WORKS_WITHOUT_PORT = (
    "reading and editing config.yaml, adding games, decryption keys, manifests, tokens and dlc, "
    "importing dropped .lua/.key/.manifest files and bundles, the ticket cache, doctor, fix and settings"
)
BLOCKED_WITHOUT_PORT = "generating tickets"


def blocked(what: str | None = None):
    """the SlsError for 'paws doesn't know how to do this on windows yet', naming the gap and
    what does work, so a user can tell 'paws is broken' from 'paws knows it doesn't know'"""
    from ..sls.errors import SlsError

    return SlsError(
        f"{what + ': ' if what else ''}{UNDER_CONSTRUCTION}\n"
        f"blocked here: {BLOCKED_WITHOUT_PORT}\nworks now: {WORKS_WITHOUT_PORT}"
    )


def unsupported(what: str | None = None):
    raise blocked(what)


def label(port: str | None) -> str:
    """'Crack Steam' for 'cracksteam', the same name everywhere it's shown"""
    return PORT_TITLES.get(port or "", port or "windows port")


# --------------------------------------------------------------------------- locating


def _steam_root(st=None) -> Path | None:
    from ..steam.find import find_steam

    st = st or find_steam()
    return Path(st.root) if st is not None and st.root else None


def crack_steam_dir() -> Path:
    """%AppData%\\SLSCrackSteam - the fork's config, cache and plugins live here"""
    from .folders import appdata

    return appdata() / CRACK_STEAM_DIRNAME


def crack_steam_config() -> Path:
    """the fork's config.yaml.

    Crack Steam is built on SLSsteam and its payload resolves `%APPDATA%\\SLSsteam\\config.yaml`
    (USERPROFILE, then the steam folder, are its fallbacks), so the standard config is the live
    one when the fork has no copy of its own. `%APPDATA%\\SLSCrackSteam` is checked first for
    builds that keep their settings there. A renamed yaml is accepted only when there is exactly
    one in the folder, so this never picks between two guesses.
    """
    from ..paths import default_config_dir

    own = crack_steam_dir()
    for name in ("config.yaml", "config.yml"):
        if (own / name).exists():
            return own / name
    standard = Path(default_config_dir()) / "config.yaml"
    if standard.exists():
        return standard
    try:
        found = sorted(p for p in own.glob("*.y*ml") if p.is_file())
    except OSError:
        found = []
    return found[0] if len(found) == 1 else own / "config.yaml"


def openvalve_config() -> Path:
    """OpenValve keeps the standard SLSsteam config, at the standard place: %AppData%/SLSsteam/
    config.yaml. it's a manager only - there is nothing to download and nothing to unpack, so
    paws never installs or updates it, it just has to read and write that file"""
    from ..paths import default_config_dir

    return Path(default_config_dir()) / "config.yaml"


def config_dir(st=None) -> Path | None:
    """<steamdir>/config/hubcaptools - where HubCapTools keeps its config and its ticket cache"""
    root = _steam_root(st)
    return root / "config" / CONFIG_DIRNAME if root else None


def cache_dir(st=None) -> Path | None:
    """<steamdir>/config/hubcaptools/cache - the ticket cache, one level down from the config"""
    directory = config_dir(st)
    return directory / "cache" if directory else None


def plugins_dir(st=None) -> Path | None:
    directory = config_dir(st)
    return directory / "plugins" if directory else None


def proxy_dll(st=None) -> Path | None:
    """the dll HubCapTools loads with. it sits next to steam.exe, which is the whole proxy trick"""
    root = _steam_root(st)
    return root / DLL_NAME if root else None


def payload_dll(st=None) -> Path | None:
    root = _steam_root(st)
    return root / CRACK_STEAM_PAYLOAD if root else None


def loader_exe(st=None) -> Path | None:
    root = _steam_root(st)
    return root / CRACK_STEAM_LOADER if root else None


def steam_real(st=None) -> Path | None:
    root = _steam_root(st)
    return root / STEAM_REAL if root else None


def ifeo_debugger():
    """(hive, command) of steam.exe's IFEO debugger, or None. This is how Crack Steam's launcher
    gets steam started under itself while the real client stays steam_real.exe"""
    from .registry import ifeo_debugger as read_ifeo

    try:
        return read_ifeo()
    except OSError:
        return None


def crack_steam_evidence(st=None) -> list[str]:
    """what proves Crack Steam is here, one line per thing found. empty means it isn't"""
    root = _steam_root(st)
    out: list[str] = []
    if root is not None:
        for path, what in (
            (root / CRACK_STEAM_PAYLOAD, "payload"),
            (root / CRACK_STEAM_LOADER, "launcher"),
            (root / STEAM_REAL, "real client"),
        ):
            if path.exists():
                out.append(f"{what} {path.name}")
    debugger = ifeo_debugger()
    if debugger is not None:
        out.append(f"IFEO debugger ({debugger[1]})")
    directory = crack_steam_dir()
    if directory.exists():
        out.append(f"config {directory}")
    return out


def found(st=None) -> list[str]:
    """every port present, in priority order. more than one can be: they don't exclude each other"""
    out: list[str] = []
    if crack_steam_evidence(st):
        out.append("cracksteam")
    dll, directory = proxy_dll(st), config_dir(st)
    if (dll is not None and dll.exists()) or (directory is not None and directory.exists()):
        out.append("hubcaptools")
    try:
        # Crack Steam reads the standard SLSsteam config too, so that file alone can't tell
        # OpenValve apart from it. when Crack Steam is here it's the more specific answer, and
        # OpenValve's own config is only counted when it's the one nothing else explains
        if openvalve_config().exists() and "cracksteam" not in out:
            out.append("openvalve")
    except OSError:
        pass
    return out


def detect(st=None) -> str | None:
    """which windows port is active: "cracksteam", "hubcaptools", "openvalve", or None.
    `found()` is the whole list when several are present."""
    ports = found(st)
    return ports[0] if ports else None


def config_for(port_name: str | None, st=None) -> Path | None:
    """where that port's config.yaml is (or would be)"""
    if port_name == "cracksteam":
        return crack_steam_config()
    if port_name == "hubcaptools":
        directory = config_dir(st)
        return directory / "config.yaml" if directory else None
    if port_name == "openvalve":
        return openvalve_config()
    return None


def find(config: Path | None = None):
    """the active port, located by where it actually keeps its config rather than by guessing
    dll names. an explicit config path wins over the detection, like it does on linux"""
    from ..sls.model import SlsInstall
    from ..util import fs

    which = detect()
    if which is None:
        if config is not None and fs.exists(config):
            sls = SlsInstall(kind="windows", config=Path(config))
            sls.cache = sls.config.parent / "cache"
            sls.plugins = sls.config.parent / "plugins"
            sls.lib_dir = sls.config.parent
            return sls
        return None
    cfg = Path(config) if config is not None else config_for(which)
    sls = SlsInstall(kind="windows", config=cfg if cfg and fs.exists(cfg) else None)
    if which == "hubcaptools":
        directory = config_dir()
        sls.lib_dir = directory
        sls.cache, sls.plugins = cache_dir(), plugins_dir()
        sls.sls_so = proxy_dll() if proxy_dll() and fs.exists(proxy_dll()) else None
    elif which == "cracksteam":
        # the config is the live thing (often the shared SLSsteam one): cache and plugins sit
        # next to it, not in the fork's own folder
        sls.lib_dir = sls.config.parent if sls.config else crack_steam_dir()
        sls.cache = sls.lib_dir / "cache"
        sls.plugins = sls.lib_dir / "plugins"
        # the file that actually makes this port run: the payload steam loads, else the launcher
        for candidate in (payload_dll(), loader_exe()):
            if candidate is not None and fs.exists(candidate):
                sls.sls_so = candidate
                break
    else:
        sls.lib_dir = openvalve_config().parent
        sls.cache = sls.lib_dir / "cache"
        sls.plugins = sls.lib_dir / "plugins"
        sls.sls_so = openvalve_config() if fs.exists(openvalve_config()) else None
    sls.port = which
    return sls


def _module_loaded(pid: int, needle: str) -> bool:
    """whether a process has a module whose file name contains needle. pure ctypes, no deps:
    SLSsteam's windows loader injects SLSPayload.dll into steam.exe instead of using a proxy dll,
    so the loaded module list is the only honest signal for that flavour"""
    import ctypes
    from ctypes import wintypes

    TH32CS_SNAPMODULE = 0x00000008
    TH32CS_SNAPMODULE32 = 0x00000010
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class MODULEENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("th32ModuleID", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("GlblcntUsage", wintypes.DWORD),
            ("ProccntUsage", wintypes.DWORD),
            ("modBaseAddr", ctypes.c_void_p),
            ("modBaseSize", wintypes.DWORD),
            ("hModule", ctypes.c_void_p),
            ("szModule", wintypes.WCHAR * 256),
            ("szExePath", wintypes.WCHAR * 260),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Module32FirstW.restype = wintypes.BOOL
    k32.Module32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MODULEENTRY32W)]
    k32.Module32NextW.restype = wintypes.BOOL
    k32.Module32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MODULEENTRY32W)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]

    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return False
    try:
        entry = MODULEENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Module32FirstW(snap, ctypes.byref(entry))
        while ok:
            if needle.lower() in entry.szModule.lower():
                return True
            ok = k32.Module32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return False


def injected(st=None) -> bool:
    """whether SLSsteam is actually in the running client. three windows flavours exist:
    a proxy dll sitting next to steam.exe (HubCapTools-style), the SLS loader having injected
    SLSPayload.dll into the steam process (Crack Steam), or the IFEO launcher being in place so
    the next steam start loads it. the loaded module list answers the running part without guessing"""
    dll = proxy_dll(st)
    if dll is not None and dll.exists():
        return True
    try:
        from ..steam.process import steam_pids

        if any(_module_loaded(int(pid), "SLSPayload") for pid in steam_pids()):
            return True
    except Exception:
        pass
    return "cracksteam" in found(st) and ifeo_debugger() is not None


def status(st=None, check_latest: bool = False) -> dict:
    """what paws can actually see, for the ui and for doctor.

    check_latest is off by default on purpose: doctor runs this, and it should never block on
    github being reachable. callers that want the newest build ask for it explicitly.
    """
    directory, dll = config_dir(st), proxy_dll(st)
    which, ports = detect(st), found(st)
    active = config_for(which, st)
    return {
        "port": which,
        "ports": ports,
        "label": label(which),
        "config_dir": directory,  # HubCapTools' own folder, as before
        "active_config": active,
        "crack_steam_dir": crack_steam_dir(),
        "crack_steam_config": crack_steam_config(),
        "openvalve_config": openvalve_config(),
        "installed": "cracksteam" in ports or bool(dll is not None and dll.exists()),
        "dll": dll,
        "payload": payload_dll(st),
        "loader": loader_exe(st),
        "ifeo": ifeo_debugger(),
        "steam_root": _steam_root(st),
        "has_config": bool(active is not None and active.exists()),
        "version": installed_version(),
        "latest": latest_version() if check_latest else None,
    }


# --------------------------------------------------------------------------- versions


def latest_asset(timeout: float = 15.0) -> tuple[str, str] | None:
    """(filename, version) for the newest installer in the repo, or None when github can't be reached"""
    request = urllib.request.Request(HUB_CAP_CONTENTS_API, headers={"User-Agent": "paws"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            entries = json.loads(r.read().decode())
    except Exception:
        return None
    best = None
    for entry in entries if isinstance(entries, list) else []:
        m = SETUP_NAME.match(str(entry.get("name", "")))
        if not m:
            continue
        date, sha = m.group(1), m.group(2)
        if best is None or date > best[0]:
            best = (date, sha, str(entry.get("name")))
    return (best[2], best[1]) if best else None


def latest_version(timeout: float = 15.0) -> str | None:
    found = latest_asset(timeout)
    return found[1] if found else None


def installed_version() -> str | None:
    """the HubCapTools version paws last installed, recorded next to the dll so it survives steam
    moving things. Crack Steam and OpenValve keep no marker paws may claim: their own files are
    the truth, and this returns None rather than inventing a number for them"""
    marker = _marker()
    if marker is None or not marker.exists():
        return None
    try:
        return marker.read_text().strip() or None
    except OSError:
        return None


def _marker() -> Path | None:
    from ..paths import default_config_dir

    return Path(default_config_dir()) / "hubcaptools-version"


# --------------------------------------------------------------------------- install


def download_installer(dest_dir: Path, progress=None, timeout: float = 30.0) -> Path | None:
    """fetch the newest installer into dest_dir. returns the path, or None when the repo can't be read"""
    found_asset = latest_asset(timeout)
    if not found_asset:
        return None
    name, _version = found_asset
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / name
    request = urllib.request.Request(f"{HUB_CAP_RAW}/{name}", headers={"User-Agent": "paws"})
    try:
        with urllib.request.urlopen(request, timeout=120) as r, open(target, "wb") as f:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while True:
                chunk = r.read(1024 * 256)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def expected_sha256(version: str | None) -> str | None:
    """the sha256 paws knows for a given HubCapTools build. None means 'nothing pinned for this
    build', which callers must treat as unverified rather than as fine"""
    return KNOWN_SHA256.get((version or "").lower())


# hashes for builds paws has actually checked against the vendor's published value. a build that
# isn't in here is new to paws: it can still be installed, but only after the user is told the
# download can't be verified - it ends up as a dll next to steam.exe, so that has to be a
# deliberate decision and not a silent one
KNOWN_SHA256 = {
    "056be3c": "7f885040a37e503e5521a15c011a3ee9a1732b38818efa158e3c7ed74259a2b8",
}


def verify(path: Path, version: str | None = None) -> bool:
    """True only when the file matches a hash paws has pinned for that exact build"""
    digest = expected_sha256(version)
    if not digest:
        return False
    from ..sls.archive import file_sha256

    try:
        return file_sha256(path).lower() == digest.lower()
    except OSError:
        return False


def sha256_of(path: Path) -> str | None:
    from ..sls.archive import file_sha256

    try:
        return file_sha256(path)
    except OSError:
        return None


def run_installer(path: Path) -> None:
    """hand the installer to windows. steam has to be closed first - the dll goes next to a running
    steam.exe and the client caches what it loaded, so the write would be ignored"""
    from .process import steam_running

    if steam_running():
        raise blocked(
            "close steam completely first, then run this again - HubCapTools writes next to steam.exe "
            "and steam ignores it while running"
        )
    try:
        subprocess.run([str(path)], check=False)
    except OSError as error:
        raise blocked(f"couldn't start the HubCapTools installer: {error}") from error


def run_loader(flag: str, st=None) -> int:
    """hand a flag to Crack Steam's own launcher (--install / --uninstall / --ifeo), in this
    console so its output is visible. the launcher is the vendor's and knows its own files"""
    from .process import steam_running

    loader = loader_exe(st)
    if loader is None or not loader.exists():
        raise blocked(
            f"Crack Steam's launcher ({CRACK_STEAM_LOADER}) isn't in the steam folder - install Crack Steam first"
        )
    if steam_running() and flag != "--ifeo":
        raise blocked(
            "close steam completely first, then run this again - Crack Steam swaps files next to steam.exe"
        )
    try:
        done = subprocess.run([str(loader), flag], check=False)
    except OSError as error:
        raise blocked(f"couldn't start {loader.name} {flag}: {error}") from error
    return int(done.returncode)


def record_version(version: str) -> None:
    marker = _marker()
    if marker is None:
        return
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(version)
    except OSError:
        pass


def _set_aside(path: Path) -> str | None:
    """purge moves a port's config away instead of deleting it, same as the linux uninstall"""
    if not path.exists():
        return None
    backup = path.with_name(path.name + ".uninstalled")
    shutil.rmtree(backup, ignore_errors=True)
    try:
        path.rename(backup)
    except OSError:
        return None
    return str(backup)


def remove(st=None, purge: bool = False) -> list[str]:
    """take away only what paws can positively claim, through the port's own launcher first.

    HubCapTools owns its proxy dll and its config folder. Crack Steam owns its payload and
    launcher, but its launcher is the only thing that knows how to put steam.exe back, so it's
    asked (--uninstall) and the IFEO debugger is cleared afterwards. OpenValve and Crack Steam
    configs in %AppData% were not created by paws: they are reported, and only a purge sets
    them aside.
    """
    from .process import steam_running

    removed: list[str] = []
    kept: list[str] = []
    ports = found(st)
    handled: set[Path] = set()
    if "cracksteam" in ports:
        if steam_running():
            raise blocked("close steam completely first - Crack Steam's launcher swaps steam.exe while it's closed")
        loader = loader_exe(st)
        if loader is not None and loader.exists():
            code = run_loader("--uninstall", st)
            if code == 0:
                removed.append("Crack Steam launcher --uninstall")
            else:
                kept.append(f"Crack Steam launcher --uninstall exited with {code}")
        from .registry import clear_ifeo_debugger

        for line in clear_ifeo_debugger():
            removed.append(f"IFEO debugger ({line})")
        still = ifeo_debugger()
        if still is not None:
            kept.append(f"IFEO debugger ({still[0]}) is still set - clearing it needs admin")
        payload = payload_dll(st)
        if payload is not None and payload.exists():
            kept.append(f"{payload} (Crack Steam's payload - its launcher owns it)")
        real = steam_real(st)
        if real is not None and real.exists():
            kept.append(f"{real} (the real steam client - kept)")
        cfg = crack_steam_config()
        handled.add(cfg.parent)
        if purge:
            moved = _set_aside(cfg.parent)
            if moved:
                removed.append(moved)
        elif cfg.exists():
            kept.append(f"{cfg} (Crack Steam's config - paws did not create it, so it stays)")
    if "hubcaptools" in ports:
        dll = proxy_dll(st)
        if dll is not None and dll.exists():
            try:
                dll.unlink()
                removed.append(str(dll))
            except OSError:
                kept.append(f"{dll} (in use - close steam and try again)")
        directory = config_dir(st)
        if directory is not None and directory.exists():
            try:
                shutil.rmtree(directory)
                removed.append(str(directory))
            except OSError:
                kept.append(f"{directory} (in use - close steam and try again)")
    marker = _marker()
    if marker is not None and marker.exists():
        try:
            marker.unlink()
        except OSError:
            pass
    cfg = openvalve_config()
    try:
        if cfg.exists() and cfg.parent not in handled:
            if purge:
                moved = _set_aside(cfg.parent)
                if moved:
                    removed.append(moved)
            else:
                kept.append(f"{cfg} (OpenValve's own config - paws did not create it, so it stays)")
    except OSError:
        pass
    return [*removed, *kept]
