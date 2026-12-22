"""who paws is running as, and whose config it is touching.

windows elevation changes nothing, so it's only worth a row when elevated. on linux root is
worth a row either way: under sudo paws deliberately uses the invoking user's home, and a
plain root login uses root's.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from .result import CheckResult


def identity_checks(env: Mapping[str, str] | None = None) -> list:
    env = os.environ if env is None else env
    if os.name == "nt":
        from ..windows import console

        if not console.is_elevated():
            return []
        return [
            CheckResult(
                True,
                "Elevation",
                "running as administrator: nothing changes - same user, same %AppData% paths,"
                " and paws never needs admin",
                "info",
            )
        ]
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return []
    from ..identity import invoking_home

    user = env.get("SUDO_USER")
    home = invoking_home(env)
    if user and home:
        return [
            CheckResult(True, "Root", f"running as root (sudo from {user})", "info"),
            CheckResult(True, "Config owner", f"{user}'s home: {home} (not /root)", "ok"),
        ]
    return [CheckResult(True, "Root", "running as root: config stays in root's own home", "info")]
