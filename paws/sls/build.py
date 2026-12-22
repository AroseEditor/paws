"""what the installed SLSsteam build actually is and reads.

SLSsteam comes in many shapes: the public release, private builds, HeadCrab, OpenValve,
HubCapTools, a pacman package, a modified upstream .so. a version tag can't tell them apart,
so when a question matters paws asks the binary itself instead of trusting a name.
"""

from __future__ import annotations

from pathlib import Path

_BYTES: dict = {}


def so_bytes(sls=None) -> bytes | None:
    """the installed SLSsteam library, remembered per file version. None when there's none"""
    if sls is None:
        from .find import find_sls

        sls = find_sls()
    so = Path(sls.sls_so) if sls is not None and sls.sls_so else None
    if so is None:
        return None
    try:
        stamp = (str(so), so.stat().st_mtime_ns)
    except OSError:
        return None
    if stamp not in _BYTES:
        _BYTES.clear()
        try:
            _BYTES[stamp] = so.read_bytes()
        except OSError:
            return None
    return _BYTES[stamp]


def reads(key: str, sls=None) -> bool | None:
    """True / False when the installed library can be asked, None when there's nothing to ask.

    a key name is a string in the binary when the code reads it, so a miss is a good "this build
    doesn't know it" and a hit is only a maybe (it could be a comment) - callers keep the key on a hit
    """
    data = so_bytes(sls)
    if data is None:
        return None
    return key.encode() in data


def is_port(sls=None) -> bool:
    """a windows SLSsteam port (HubCapTools / OpenValve) rather than the linux .so.

    the ports are built on the public client: there is no .so to ask, and no private-only
    section is read through them, so paws treats them as public-style instead of guessing
    "unknown build, maybe private" and writing rows they never read
    """
    if sls is None:
        from .find import find_sls

        sls = find_sls()
    return bool(sls is not None and sls.kind == "windows")


def runnable(sls=None) -> bool:
    """is something that can actually run installed? a leftover config folder alone doesn't count - the
    menu would open screens that have nothing to talk to. a library, a port's dll, or OpenValve's config does"""
    if sls is None:
        from .find import find_sls

        sls = find_sls()
    if sls is None:
        return False
    if sls.kind == "windows":
        from ..windows import port

        if sls.port == "openvalve":
            return bool(sls.config and Path(sls.config).is_file())
        try:
            if port.injected():
                return True
        except OSError:
            pass
        return bool(sls.port and (sls.config or sls.sls_so))
    return bool(sls.sls_so and Path(sls.sls_so).is_file())


def identity(sls=None) -> str:
    """a short, human label for the build that's installed: what it is and who manages it"""
    if sls is None:
        from .find import find_sls

        sls = find_sls()
    if sls is None:
        return "no SLSsteam"
    if sls.kind == "windows":
        from ..windows.port import label

        return f"SLSsteam config via {label(sls.port)} (windows)"
    name = "SLSsteam"
    if sls.managed_by:
        name += f" · {sls.managed_by}"
    elif sls.kind == "flatpak":
        name += " · flatpak"
    return name


def family_names(sls=None) -> list[str]:
    """the SLSsteam-family builds/tools around this install, for a status line"""
    from . import family

    names = [identity(sls)]
    try:
        for name in family.present():
            if name not in names:
                names.append(name)
    except Exception:
        pass
    if sls is not None and sls.port:
        from ..windows.port import label

        named = label(sls.port)
        if named.lower() not in " ".join(names).lower():
            names.append(named)
    return names
