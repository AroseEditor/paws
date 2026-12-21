from __future__ import annotations

import argparse
import json

NAME = "commands"


def add_parser(subparsers, common):
    p = subparsers.add_parser(
        NAME, help="every paws command and option as data, for tools built on top", parents=[common]
    )
    p.add_argument("--tree", action="store_true", help="print the readable list instead of asking for --json")


def _options(parser) -> list[dict]:
    out = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction) or action.dest in ("help",):
            continue
        default = action.default
        out.append(
            {
                "flags": action.option_strings or [action.dest],
                "help": action.help or "",
                "takes_value": action.nargs != 0,
                "choices": list(action.choices) if action.choices else None,
                "default": default if isinstance(default, (str, int, float, bool)) or default is None else None,
            }
        )
    return out


def _walk(parser, path: str) -> list[dict]:
    rows = [{"command": path, "help": "", "options": _options(parser)}]
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        helps = {a.dest: a.help for a in action._choices_actions}
        for name, sub in action.choices.items():
            children = _walk(sub, f"{path} {name}")
            children[0]["help"] = helps.get(name) or ""
            rows += children
    return rows


def run(args) -> int:
    from ...cli.parser import build_parser

    rows = _walk(build_parser(), "paws")
    if args.json:
        print(json.dumps(rows))
        return 0
    for row in rows:
        print(row["command"] + (f"  - {row['help']}" if row.get("help") else ""))
        for opt in row["options"]:
            print(f"    {', '.join(opt['flags']):<24} {opt['help']}")
    return 0
