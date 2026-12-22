from __future__ import annotations

import re
from pathlib import Path

from .vdf import config_vdf, read_vdf


def _block_end(content: str, start: int) -> int:
    depth = 0
    for i in range(start, len(content)):
        if content[i] == "{":
            depth += 1
        elif content[i] == "}":
            if depth == 0:
                return i + 1
            depth -= 1
    return len(content)


def cached_keys(path: Path | None = None) -> dict[int, str]:
    """depot id -> DecryptionKey that Steam currently has cached in config.vdf.

    Steam keeps every depot key it ever received here, so a key removed from the
    SLSsteam config still works from this cache (and an updated key is ignored)."""
    content = read_vdf(path or config_vdf())
    out: dict[int, str] = {}
    for m in re.finditer(r'"(\d+)"\s*\{', content):
        depot = int(m.group(1))
        block = content[m.end() : _block_end(content, m.end())]
        km = re.search(r'"DecryptionKey"\s*"([0-9a-fA-F]+)"', block)
        if km:
            out[depot] = km.group(1).lower()
    return out


def configured_keys() -> dict[int, str]:
    """depot id -> key from the SLSsteam config.yaml DecryptionKeys section"""
    import yaml

    from ..config.where import find_config

    path = find_config()
    if path is None:
        return {}
    try:
        data = yaml.safe_load(Path(path).read_text(errors="replace")) or {}
    except Exception:
        return {}
    keys = data.get("DecryptionKeys") or {}
    out: dict[int, str] = {}
    if isinstance(keys, dict):
        for depot, key in keys.items():
            try:
                out[int(depot)] = str(key).lower()
            except (TypeError, ValueError):
                continue
    return out


def compare(path: Path | None = None) -> list[dict]:
    """one row per depot seen on either side: cached in Steam, configured, both."""
    cached = cached_keys(path)
    configured = configured_keys()
    rows = []
    for depot in sorted(set(cached) | set(configured)):
        c = cached.get(depot)
        k = configured.get(depot)
        if c and k:
            state = "match" if c == k else "different"
        elif c:
            state = "cached-only"
        else:
            state = "config-only"
        rows.append({"depot": depot, "cached": c, "configured": k, "state": state})
    return rows
