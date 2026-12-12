from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..paths import paws_home
from ..util import http
from .schema import ordered_keys

GITHUB_TEMPLATE_URL = "https://raw.githubusercontent.com/AceSLS/SLSsteam/main/res/config.yaml"
_KEY_RE = re.compile(r"^([A-Za-z]\w*):", re.MULTILINE)
_TTL = 6 * 3600.0

_cache: dict[str, tuple[float, tuple[str, ...] | None]] = {}


def keys_in(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(_KEY_RE.findall(text)))


def fetch_github_text(timeout=8.0):
    try:
        return http.get_text(GITHUB_TEMPLATE_URL, timeout=timeout)
    except (OSError, ValueError):
        return None


_DISK_CACHE = paws_home() / "upstream-config-keys.json"


def _from_disk() -> tuple[str, ...] | None:
    try:
        data = json.loads(_DISK_CACHE.read_text())
        if time.time() - float(data.get("at", 0)) < _TTL and isinstance(data.get("keys"), list):
            return tuple(str(k) for k in data["keys"])
    except (OSError, ValueError, TypeError):
        pass
    return None


def _to_disk(keys: tuple[str, ...]) -> None:
    try:
        _DISK_CACHE.parent.mkdir(parents=True, exist_ok=True)
        _DISK_CACHE.write_text(json.dumps({"at": time.time(), "keys": list(keys)}))
    except OSError:
        pass


def fetch_github_keys(timeout: float = 6.0) -> tuple[str, ...] | None:
    """SLSsteam's template keys from github, remembered in the process and on disk for six hours: this is
    asked on menu builds and repair scans, and a fresh process must not wait on the network every time"""
    hit = _cache.get("github")
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    keys = _from_disk()
    if keys is None:
        text = fetch_github_text(timeout)
        keys = keys_in(text) if text is not None else None
        if keys is not None:
            _to_disk(keys)
    _cache["github"] = (time.time(), keys)
    return keys


def installed_template_keys(lib_dir: Path | None) -> tuple[str, ...] | None:
    if lib_dir is None:
        return None
    template = lib_dir / "res" / "config.yaml"
    if not template.is_file():
        return None
    try:
        return keys_in(template.read_text(errors="replace"))
    except OSError:
        return None


KNOWN_VALID = frozenset(
    {"AdditionalPackageApps", "AdditionalDepots", "AdditionalPackages", "DecryptionKeys", "CloudProxies", "InventoryItems"}
)


def diff(upstream_keys: tuple[str, ...]) -> tuple[list[str], list[str]]:
    bundled = ordered_keys()
    bundled_set, upstream_set = set(bundled), set(upstream_keys)
    added = [k for k in upstream_keys if k not in bundled_set]
    removed = [k for k in bundled if k not in upstream_set and k not in KNOWN_VALID]
    return added, removed


def obsolete_keys() -> list[str]:
    """keys paws knows but the SLSsteam actually installed doesn't read any more.

    upstream dropped them from its template and the installed .so has no mention of them. a key a
    live plugin reads, or one the build still mentions, stays: paws adapts to the build in front of
    it instead of to whatever version a tag claims
    """
    from ..games.download import PRIVATE_ONLY
    from ..sls import build

    sls = None
    try:
        from ..sls.find import find_sls

        sls = find_sls()
    except (ImportError, OSError):
        pass
    upstream_keys = installed_template_keys(sls.lib_dir if sls else None)
    if upstream_keys is None:
        upstream_keys = fetch_github_keys()
    if upstream_keys is None:
        return []
    known = set(upstream_keys) | set(PRIVATE_ONLY)
    try:
        from ..sls import plugins

        live = plugins.keys_read()
    except Exception:
        live = frozenset()
    out = []
    for key in ordered_keys():
        if key in known or key in live:
            continue
        if build.reads(key, sls) is False:
            out.append(key)
    return out


def prune_obsolete(config_path=None) -> list[str]:
    """take the keys SLSsteam stopped reading out of config.yaml. a backup is kept, and a section
    that still carries entries is left alone: losing data is worse than one stale key"""
    from .. import config
    from ..util import backup
    from .io import raw_lines, write
    from .lines import block_end_line, section_index

    gone = obsolete_keys()
    if not gone:
        return []
    found = config_path or config.find_config()
    if found is None:
        return []
    path = Path(found)
    lines = raw_lines(path)
    drop, removed = set(), []
    for name in gone:
        index = section_index(lines, name)
        if index is None:
            continue
        end = block_end_line(lines, index)
        children = [l for l in lines[index + 1 : end] if l.strip() and not l.lstrip().startswith("#")]
        if children:
            continue  # it has entries under it: keep the data, just warn
        start = index
        while start > 0 and lines[start - 1].lstrip().startswith("#"):
            start -= 1  # its own comment lines above it go too
        drop.update(range(start, end))
        removed.append(name)
    if not removed:
        return []
    backup.backup_file(path)
    # the rolling backups keep the newest 20 only: keep the taken-out lines apart too, for a later revert
    backup.legacy_snapshot(
        [lines[i] for i in sorted(drop)], path, f"keys the installed SLSsteam doesn't read: {', '.join(removed)}"
    )
    write(path, "\n".join(l for i, l in enumerate(lines) if i not in drop) + "\n")
    return removed
