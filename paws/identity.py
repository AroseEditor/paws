"""who paws is really running for.

sudo keeps the person who typed it in SUDO_USER, but hands the process root's HOME and often
root's XDG folders. paws' settings, SLSsteam's config, plugins, tickets and backups all hang off
those paths, so they're put back to the invoking user's as soon as this module loads (paths.py
calls adopt()). a plain root login has no SUDO_USER and keeps root's own paths. windows elevation
changes nothing: the same user keeps the same %AppData%.

files written while running as root are handed back to that user too, or the next normal run
would find its own config owned by root.
"""

from __future__ import annotations

import os
import posixpath
from collections.abc import Mapping

XDG_FOLDERS = {
    "XDG_CONFIG_HOME": ".config",
    "XDG_DATA_HOME": ".local/share",
    "XDG_CACHE_HOME": ".cache",
    "XDG_STATE_HOME": ".local/state",
}


def _lookup(name: str):
    try:
        import pwd
    except ImportError as error:  # windows has no user database - there's nothing to go back to
        raise KeyError(name) from error
    return pwd.getpwnam(name)


def invoking_home(env: Mapping[str, str], lookup=None) -> str | None:
    """the sudo user's home, or None when there's no user to go back to"""
    name = env.get("SUDO_USER")
    if not name or name == "root":
        return None
    try:
        home = str(getattr((lookup or _lookup)(name), "pw_dir", "") or "")
    except (KeyError, OSError):
        return None
    return home or None


def _under_root(value: str) -> bool:
    return value == "/root" or value.startswith("/root/")


def adopted(env: Mapping[str, str], euid: int | None, lookup=None) -> dict[str, str]:
    """the environment changes paws should make, as plain data so it can be tested anywhere.

    euid None means the platform has no idea of a uid (windows) and nothing changes.
    """
    if euid != 0:
        return {}
    home = invoking_home(env, lookup)
    if home is None:
        return {}
    changes: dict[str, str] = {}
    if env.get("HOME") != home:
        changes["HOME"] = home
    for var, rel in XDG_FOLDERS.items():
        current = env.get(var) or ""
        if not current or _under_root(current):
            wanted = posixpath.join(home, rel)
            if current != wanted:
                changes[var] = wanted
    return changes


def adopt(env=None) -> dict[str, str]:
    """apply adopted() to the environment. returns what changed (nothing off linux, or not as root)"""
    target = os.environ if env is None else env
    euid = os.geteuid() if hasattr(os, "geteuid") else None
    changes = adopted(target, euid)
    target.update(changes)  # os.environ and a plain dict both take this
    return changes


def invoking_ids(env: Mapping[str, str] | None = None) -> tuple[int, int] | None:
    """(uid, gid) of the person behind sudo, for handing files back"""
    env = os.environ if env is None else env
    try:
        return int(env["SUDO_UID"]), int(env["SUDO_GID"])
    except (KeyError, ValueError):
        return None


def give(path) -> bool:
    """chown one file or folder paws just wrote over to the sudo user. best effort"""
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return False
    pair = invoking_ids()
    if pair is None:
        return False
    try:
        os.chown(path, *pair)
        return True
    except OSError:
        return False


def git_safe_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """git refuses a repo owned by someone else, which is exactly what a user's checkout is to
    root. these make it trust the repos paws is already pointed at, and nothing when not root"""
    env = os.environ if env is None else env
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return {}
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": "*"}
