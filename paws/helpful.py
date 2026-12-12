"""one place that turns a raw error into what happened, why, and what to try next.

paws talks to a lot of moving parts (the store, steam, SLSsteam, the package manager, the
network) and their errors are written for developers. People should get a line they can act on,
so every screen that shows an error can ask here for the next step.
"""

from __future__ import annotations

import re

# first match wins, so the specific ones come before the general ones
HINTS: tuple[tuple[str, str], ...] = (
    (r"no space left|disk full|enospc", "free some disk space and try again"),
    (r"read-only file system|erofs", "that file is on a read-only system - point paws at your home folder instead"),
    (r"permission denied|access is denied|eacces", "check the file's owner with ls -l, or run paws as your user (not root)"),
    (r"steam is running|close steam", "close Steam completely, then try again"),
    (r"32-bit|64-bit|bitness|elfclass|word size|arch mismatch", "the Steam client and SLSsteam word sizes must match - `paws steam arch 64` switches the client"),
    (r"slssteam isn't installed|no slssteam", "install SLSsteam first: `paws sls install`"),
    (r"sha256|hash mismatch|checksum", "the file didn't match what was expected - download it again on a better connection"),
    (r"ssl|certificate", "update your system's ca-certificates, or check the URL you're using"),
    (r"connection|timed out|timeout|temporary failure|network|offline|urlopen|name or service", "check your internet connection and try again"),
    (r"404|not found", "it isn't there any more - it may have been renamed, removed, or the path may be wrong"),
    (r"403|forbidden|access denied", "the server refused - a token or key may be wrong or expired"),
    (r"401|unauthorized", "log in again, or check the token/key"),
    (r"no such file|doesn't exist|enoent", "something it expected is gone - reinstall it (`./scripts/install.sh` or `paws sls install`)"),
    (r"already exists", "something is already there - remove it first, or use the option that replaces it"),
    (r"no module named", "a python package is missing - reinstall paws (`./scripts/install.sh`)"),
    (r"is free|free game|free_to_play", "free games are already yours - there is nothing to add"),
    (r"bad zip|not a valid|corrupt", "the file looks damaged - download or export it again"),
    (r"manifest request code|access denied", "Steam couldn't get the manifest code (the game may not be yours) - the download plugin handles this: `paws plugins download`"),
    (r"\b(root|sudo)\b|password", "this step needs root: run it from a terminal where it can ask for your password"),
)


def explain(error: object) -> str | None:
    """the next step for an error, or None when paws has nothing useful to add"""
    text = str(error or "").lower()
    for pattern, hint in HINTS:
        if re.search(pattern, text):
            return hint
    return None


def with_hint(error: object) -> str:
    """the error's own words, plus a next step when one is known"""
    text = str(error).strip() or type(error).__name__
    hint = explain(error)
    return f"{text}\n   -> {hint}" if hint else text


def added_count(result: dict) -> int:
    """apply_plan reports `added` as a list, apply_bulk as a number - one count either way"""
    added = result.get("added")
    return added if isinstance(added, int) else len(added or [])
