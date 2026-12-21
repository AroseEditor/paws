from __future__ import annotations

import json
import os
from pathlib import Path

NAME = "arcade"


def add_parser(subparsers, common):
    subparsers.add_parser(
        NAME, help="the arcade's high scores as data (the games themselves are in the app)", parents=[common]
    )


def run(args) -> int:
    from ...paths import paws_home

    path = Path(os.environ.get("PAWS_CONFIG_DIR") or paws_home()) / "highscores.json"
    try:
        scores = json.loads(path.read_text())
    except (OSError, ValueError):
        scores = {}
    if not isinstance(scores, dict):
        scores = {}
    if args.json:
        print(json.dumps(scores))
        return 0
    if not scores:
        print("no high scores yet - the arcade is in the app: paws")
        return 0
    for name, best in sorted(scores.items(), key=lambda row: -int(row[1] or 0)):
        print(f"{name:<10} {best}")
    return 0
