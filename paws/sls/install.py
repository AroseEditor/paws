from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from ..paths import HOME, default_config_dir
from . import private
from .archive import extract_archive, file_sha256, stage_inner
from .desktop import write_launcher
from .errors import SlsError
from .find import INJECT_NAMES, LIB_NAMES, find_sls
from .model import SlsInstall
from .release import SlsSource, download, resolve_source


def merge_user_config(release, user_config_path):
    from .. import config

    if not user_config_path.exists():
        release_config = release / "res" / "config.yaml"
        if release_config.exists():
            shutil.copy2(release_config, user_config_path)
        else:
            user_config_path.write_text(config.default_config_text())
    config.fill_missing(user_config_path)


def close_steam() -> bool:
    """steam keeps the library it loaded and rewrites its own files, so it is closed before an install or
    update touches them. returns True when it had to close it, False when steam wasn't running"""
    from ..steam.process import is_running, kill_steam

    if not is_running():
        return False
    if not kill_steam():
        raise SlsError("steam is running and wouldn't close - close it yourself, then try again")
    return True


def install_port(progress=None, allow_unverified: bool = False) -> SlsInstall:
    """windows path. each port is driven the way it installs itself:

      - Crack Steam ships its own launcher (SLSLoader.exe --install / --uninstall / --ifeo),
        so paws asks that instead of moving steam.exe around behind its back.
      - HubCapTools has a vendor installer: fetch it, check it, hand it to windows.
      - OpenValve is a manager with no download and no source, so paws never tries to fetch it,
        it just reads and writes the config it already keeps in the normal place.
    """
    from ..paths import HOME
    from ..windows import port

    which = port.detect()
    if which == "openvalve":
        existing = port.find()
        raise SlsError(
            f"OpenValve is already managing {existing.config if existing else port.openvalve_config()} - "
            "it's a manager, so there's nothing to install.\n"
            "paws reads and writes that config directly: drop a .lua/.key/.manifest, or use Add game."
        )
    close_steam()  # the installer writes next to steam.exe, and steam ignores that while it runs
    if which == "cracksteam":
        code = port.run_loader("--install")
        if code != 0:
            raise SlsError(f"Crack Steam's launcher --install exited with {code} - nothing was changed by paws")
        if port.ifeo_debugger() is None:
            port.run_loader("--ifeo")  # the launcher knows the command it wants there, paws just asks it
        sls = port.find()
        if sls is None:
            raise SlsError("the launcher finished but paws can't see the result - is steam in the usual place?")
        return sls

    existing = port.find()
    if existing is not None and port.injected():
        raise SlsError(
            f"HubCapTools is already installed ({port.proxy_dll()}) - use Update if you want the newest build"
        )

    found = port.latest_asset()
    if not found:
        raise SlsError(f"couldn't read {port.HUB_CAP_REPO} - is github reachable?")
    name, version = found
    installer = port.download_installer(HOME / ".cache/paws", progress)
    if installer is None or not installer.exists():
        raise SlsError(f"couldn't download {name}")
    try:
        if not port.verify(installer, version):
            digest = port.sha256_of(installer)
            pinned = port.expected_sha256(version)
            if pinned:
                raise SlsError(
                    f"{name} doesn't match the checksum paws has for {version}\n"
                    f"  expected {pinned}\n  got      {digest}\nrefusing to run it"
                )
            if not allow_unverified:
                raise SlsError(
                    f"{name} is a build paws has no checksum for ({version}, sha256 {digest}).\n"
                    "it would be written next to steam.exe, so paws won't run it unchecked - "
                    "re-run with --allow-unverified if you trust it."
                )
        port.run_installer(installer)
    finally:
        installer.unlink(missing_ok=True)
    port.record_version(version)
    sls = port.find()
    if sls is None:
        raise SlsError("the installer finished but paws can't see the result - is steam in the usual place?")
    return sls


def update_port(progress=None, allow_unverified: bool = False) -> tuple[SlsInstall, bool]:
    """like install_port, but tells the caller whether there was anything to do"""
    from ..windows import port

    existing = port.find()
    if existing is not None and existing.port == "openvalve":
        # manager only: no version to compare and nothing to fetch. don't pretend otherwise
        return existing, False
    if existing is not None and existing.port == "cracksteam":
        # no github build of the fork to compare against: its own launcher refreshes itself,
        # and only it knows whether anything changed
        return install_port(progress, allow_unverified), True
    latest = port.latest_version()
    current = port.installed_version()
    if current and latest and current == latest and existing is not None:
        return existing, False
    return install_port(progress, allow_unverified), True


def install_release(
    source: SlsSource,
    destination: Path | None = None,
    write_desktop: bool = True,
    merge_config: bool = True,
    progress=None,
    allow_unverified: bool = False,
) -> tuple[SlsInstall, list[Path]]:
    """returns (the install, the files that make it run), same shape on every platform"""
    from ..windows import IS_WINDOWS

    if IS_WINDOWS:
        found = install_port(progress, allow_unverified)
        return found, [found.sls_so] if found.sls_so else []
    destination_given = destination is not None
    destination = destination or HOME / ".local/share/SLSsteam"
    download_dir = HOME / ".cache/paws"
    if source.kind == "private":
        if not source.url:
            raise SlsError("a private build needs a repo link or a .zip/.7z file")
        archive, name, downloaded = private.fetch(source.url, download_dir, progress)
        build_tag = source.tag
    elif source.kind == "local":
        archive = Path(source.url or "").expanduser()
        if not archive.is_file():
            raise SlsError(f"local file not found: {archive}")
        name, downloaded = source.name, False
        build_tag = None
    else:
        url, name, build_tag = resolve_source(source)
        archive = download(url, download_dir, progress)
        downloaded = True
    if source.kind == "github" and source.variant == "arch" and destination_given is False and shutil.which("pacman"):
        try:
            return _install_package(archive, write_desktop, merge_config)
        finally:
            archive.unlink(missing_ok=True)
    staging = download_dir / f"paws-stage-{int(time.time())}"
    try:
        return _install_staged(source, name, build_tag, archive, staging, destination, write_desktop, merge_config)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if downloaded:
            archive.unlink(missing_ok=True)


def _install_package(archive: Path, write_desktop: bool, merge_config: bool) -> tuple[SlsInstall, list[Path]]:
    """the arch build is a pacman package, so pacman installs it. unpacking it into ~/.local left
    any older pacman copy on disk, still loaded by the SLSsteam launcher the package ships."""
    from ..util.privilege import run_privileged_quiet
    from .desktop import audit_targets
    from .uninstall import paws_owns, restore_launchers

    code, out, err = run_privileged_quiet(
        ["pacman", "-U", "--noconfirm", str(archive)], detail=f"installing {archive.name} with pacman"
    )
    if code != 0:
        lines = (err or out or "").strip().splitlines()
        raise SlsError(f"pacman -U {archive.name} failed: {lines[-1] if lines else f'exit {code}'}")
    local = HOME / ".local/share/SLSsteam"
    if local.is_dir() and paws_owns(local):
        shutil.rmtree(local, ignore_errors=True)  # it would shadow the package in find_sls
        restore_launchers()
    if merge_config:
        config_dir = default_config_dir()
        config_dir.mkdir(parents=True, exist_ok=True)
        merge_user_config(archive.parent, config_dir / "config.yaml")
    found = find_sls()
    if found is None or not found.lib_dir:
        raise SlsError("pacman finished but paws can't see the library it installed")
    wired = write_launcher(found.lib_dir) if write_desktop else audit_targets(found.lib_dir)
    return found, wired


def _find_libs(root: Path) -> tuple[list[Path], Path]:
    """the actual SLSsteam libraries, wherever this build put them.

    the two builds are laid out differently and guessing produced a silently broken install:

        SLSsteam-Any-*.7z            bin/SLSsteam.so, bin/library-inject.so, tools/, res/
        SLSsteam-Arch-*.pkg.tar.zst  usr/lib32/libSLSsteam.so, usr/lib32/libSLS-library-inject.so,
                                    usr/bin/*-grabber, usr/share/...

    taking "everything in bin/" grabbed the ticket and schema grabbers from the arch package and
    called them the library. so the library is found by name, in the places either layout puts it.
    returns (libs, the prefix they were found under).
    """
    names = {n.lower() for n in LIB_NAMES + INJECT_NAMES}  # shared with find.py, so both agree
    search = [
        root / "bin",
        root,
        root / "usr" / "lib32",
        root / "usr" / "lib64",
        root / "usr" / "lib",
        root / "lib32",
        root / "lib64",
        root / "lib",
    ]
    for prefix in search:
        if not prefix.is_dir():
            continue
        found = [f for f in sorted(prefix.iterdir()) if f.is_file() and f.suffix == ".so" and f.name.lower() in names]
        if found:
            return found, prefix
    # last resort: the portable build's flat "*.so at the root" layout
    flat = sorted(p for p in root.glob("*.so") if p.is_file())
    return flat, root


def client_bits() -> set[int]:
    """the word size of the steam client that starts here (32, or 64 when steam is set to its steamrt64 client), so
    the one SLSsteam can hook. linux64/steamclient.so is the one games use, not the client, so it doesn't count"""
    from ..steam import tinker
    from ..steam.find import find_steam

    try:
        steam = find_steam()
    except (ImportError, OSError):
        return set()
    if not steam or not steam.root or steam.kind == "windows":
        return set()
    return {tinker.active_bits(Path(steam.root))} if tinker.active_client(Path(steam.root)) else set()


def bits_problem(library) -> str | None:
    """why steam can't load this SLSsteam library, when its word size isn't the steam client's"""
    from ..steam import tinker
    from ..steam.find import find_steam
    from ..util import elf

    have, want = elf.bits(library), client_bits()
    if not have or not want or have in want:
        return None
    other = "/".join(str(b) for b in sorted(want))
    try:
        steam = find_steam()
    except (ImportError, OSError):
        steam = None
    if have == 64 and steam and steam.root and tinker.ensure_64(Path(steam.root)):
        return None
    elif have == 64 and steam and steam.root and not tinker.can_64(Path(steam.root)):
        fix = "this steam has no 64-bit client yet (steamrt64/steam is missing): update steam first"
    elif have == 32:
        fix = "switch steam back to its 32-bit client in Steam Tinker (paws steam arch 32) and install it again"
    else:
        fix = f"ask whoever made it for the {other}-bit build"
    return (
        f"it's a {have}-bit build and your steam client is {other}-bit, so steam can't load it (ld.so says "
        f"'wrong ELF class' and starts steam without it). {fix}"
    )


def _install_staged(
    source,
    name,
    build_tag,
    archive,
    staging,
    destination,
    write_desktop,
    merge_config,
):
    extract_archive(archive, staging)
    inner = stage_inner(staging)
    libs, layout = _find_libs(inner)
    if not libs:
        raise SlsError(f"{archive.name} has no built library in it (a bin/ folder or .so files): source code won't do")

    # upstream's .7z currently ships a 0-byte bin/library-inject.so. copying it and then naming it
    # in LD_AUDIT earns "cannot be preloaded: ignored" on every single steam launch and injects
    # nothing, so empty files never make it onto disk. an empty *main* library means the download
    # was truncated, which has to be a hard error rather than a "successful" install.
    main_names = {n.lower() for n in LIB_NAMES}
    usable: list[Path] = []
    empty: list[Path] = []
    for lib in libs:
        try:
            (empty if lib.stat().st_size == 0 else usable).append(lib)
        except OSError:
            empty.append(lib)
    if not usable:
        raise SlsError(
            f"{archive.name} contains only empty libraries ({', '.join(p.name for p in empty)}) - download was truncated, try again"
        )
    if not any(p.name.lower() in main_names for p in usable):
        raise SlsError(f"{archive.name} has helpers but no SLSsteam library ({', '.join(p.name for p in usable)})")
    main_lib = next(p for p in usable if p.name.lower() in main_names)
    wrong = bits_problem(main_lib)
    if wrong:
        raise SlsError(f"{archive.name}: {wrong}. nothing was changed")

    destination.mkdir(parents=True, exist_ok=True)
    # drop libraries left over from a previous install before writing the new ones. installing the
    # arch build over the portable one renamed both files, and the stale copies stayed on disk
    # pointing at nothing - or, worse, a 0-byte library-inject.so from an older release kept its
    # name and sat in the launcher's LD_AUDIT forever.
    keep = {p.name for p in usable}
    for stale_name in LIB_NAMES + INJECT_NAMES:
        stale = destination / stale_name
        if stale.name not in keep and stale.is_file():
            stale.unlink(missing_ok=True)
    for lib in usable:
        shutil.copy2(lib, destination / lib.name)
    # the portable .7z keeps its helpers in tools/ and its template in res/. the arch package puts
    # the grabbers in usr/bin and ships no res/ at all, so both are looked for rather than assumed
    tools_source = next((p for p in (inner / "tools", inner / "usr" / "bin") if p.is_dir()), None)
    if tools_source is not None:
        tools_destination = destination / "tools"
        shutil.rmtree(tools_destination, ignore_errors=True)
        shutil.copytree(tools_source, tools_destination)
    res_source = next((p for p in (inner / "res", inner / "usr" / "share" / "slssteam") if p.is_dir()), None)
    if res_source is not None:
        res_destination = destination / "res"
        shutil.rmtree(res_destination, ignore_errors=True)
        shutil.copytree(res_source, res_destination)
    docs_source = inner / "docs" / "LICENSE"
    if docs_source.exists():
        shutil.copytree(docs_source, destination / "docs" / "LICENSE", dirs_exist_ok=True)
    if merge_config:
        config_dir = default_config_dir()
        config_dir.mkdir(parents=True, exist_ok=True)
        merge_user_config(inner, config_dir / "config.yaml")
    info = {
        "installed_at": datetime.now(timezone.utc).isoformat(),
        "source_kind": source.kind,
        "source_desc": source.describe(),
        "tag": name if source.kind in ("github", "forgejo", "private") else None,
        "build_tag": build_tag,
        "sha256": file_sha256(archive),
        "files": [f.name for f in destination.iterdir() if f.is_file()],
        "skipped_empty": [p.name for p in empty],
    }
    (destination / "paws.info.json").write_text(json.dumps(info, indent=2))

    wired = write_launcher(destination) if write_desktop else []
    return find_sls(), wired
