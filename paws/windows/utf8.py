"""python on windows reads and writes files as cp1252 unless it runs in utf-8 mode. config.yaml, config.vdf, game
names and the art are all utf-8, so paws restarts itself once in utf-8 mode instead of trusting every open() call"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def needed() -> bool:
    return sys.platform == "win32" and not sys.flags.utf8_mode and not os.environ.get("PAWS_NO_UTF8_RESTART")


def child_env(base: dict | None = None) -> dict:
    """the environment the restart runs with: utf-8 on, no second restart, and the folder this
    paws was imported from on PYTHONPATH - so a checkout restarts into itself, not into an
    installed copy that happens to be in site-packages."""
    env = dict(os.environ if base is None else base)
    package_root = str(Path(__file__).resolve().parents[2])  # .../site-packages or the checkout
    old = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join([package_root, old]) if old else package_root
    env["PYTHONUTF8"] = "1"
    env["PAWS_NO_UTF8_RESTART"] = "1"
    return env


def rerun(argv: list[str]) -> int:
    """same python, same args, utf-8 mode on. the child shares this console so the TUI just works"""
    env = child_env()
    # -P keeps the current folder off sys.path, so a paws/ folder in it can't stand in for the real one.
    # PYTHONPATH (above) still wins over site-packages, which is what keeps the checkout running itself
    safe = ["-P"] if sys.version_info >= (3, 11) else []
    try:
        return subprocess.call([sys.executable, "-X", "utf8", *safe, "-m", "paws", *argv], env=env)
    except KeyboardInterrupt:
        return 130
