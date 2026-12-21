"""steam cloud redirects.

SLSsteam reads `CloudProxies` from its config as appid -> appid: cloud saves for an app are
stored under the other app's folder. key 0 means every app you don't own. this is the same idea
as steam's own `userdata/<account>/<appid>/remote` folder, only per app and without touching
steam's files.
"""

from __future__ import annotations

from pathlib import Path


def entries() -> list[dict]:
    """[{id, proxy, name}] straight from config.yaml, in file order"""
    from .config.io import raw_lines
    from .config.lines import _code_part, block_end_line, item_key, section_index
    from .config.tidy import split_comment
    from .config.where import find_config

    path = find_config()
    if path is None:
        return []
    lines = raw_lines(path)
    index = section_index(lines, "CloudProxies")
    if index is None:
        return []
    out = []
    for line in lines[index + 1 : block_end_line(lines, index)]:
        body = _code_part(line)
        if not body.strip() or line.lstrip().startswith("#"):
            continue
        key = item_key(line)
        if key is None:
            continue
        proxy = body.split(":", 1)[1].strip() if ":" in body else ""
        _text, name = split_comment(line)
        out.append({"id": str(key), "proxy": proxy, "name": name})
    return out


def set_proxy(appid: str, proxy: str, name: str = "") -> bool:
    """point appid's cloud saves at proxy's folder. returns whether it's set that way afterwards"""
    from .config.entries import add_entry, remove_entry, render_item

    appid, proxy = str(appid).strip(), str(proxy).strip()
    if not appid.isdigit() or not proxy.isdigit():
        raise ValueError("both are numbers: the appid, and the appid whose cloud folder it should use")
    if appid == proxy:
        raise ValueError("an app can't redirect to itself")
    remove_entry("CloudProxies", appid, backup=False)
    add_entry("CloudProxies", render_item("CloudProxies", {"id": appid, "proxy": proxy, "name": name or proxy}))
    return any(e["id"] == appid and e["proxy"] == proxy for e in entries())


def remove_proxy(appid: str) -> bool:
    from .config.entries import remove_entry

    return remove_entry("CloudProxies", str(appid))[0]


def clear() -> list[str]:
    """take every redirect out. returns the appids that had one"""
    gone = []
    for entry in entries():
        if remove_proxy(entry["id"]):
            gone.append(entry["id"])
    return gone


def cloud_dirs(appid: str) -> list[Path]:
    """where steam keeps this app's cloud files: userdata/<account>/<appid>/remote"""
    from .steam.find import find_steam

    st = find_steam()
    if st is None or not st.root:
        return []
    try:
        return sorted((Path(st.root) / "userdata").glob(f"*/{appid}/remote"))
    except OSError:
        return []


def effective(appid: str) -> dict:
    """what this app's cloud really maps to: its own folder and the one it's redirected to"""
    target = str(appid)
    for entry in entries():
        if entry["id"] in (str(appid), "0"):
            target = entry["proxy"]
            break
    return {"appid": str(appid), "proxy": None if target == str(appid) else target, "dirs": [str(d) for d in cloud_dirs(target)]}
