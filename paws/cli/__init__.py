from __future__ import annotations

import os
import sys

__all__ = ["main", "entrypoint", "build_parser"]

_MENU_FLAGS = {"-w", "--window", "--no-update", "--hold", "menu"}


def __getattr__(name: str):
    if name == "COMMANDS":
        from .commands import COMMANDS

        return COMMANDS
    if name == "build_parser":
        from .parser import build_parser

        return build_parser
    raise AttributeError(name)


NEEDS_GAMES = ("add", "remove", "activate", "plugins")  # same as the menus that hide without steam + SLSsteam


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if all(a in _MENU_FLAGS for a in argv):
        if "--no-update" in argv:
            os.environ["PAWS_NO_UPDATE"] = "1"
        if "--hold" in argv:  # the windows start menu shortcut: keep the window open if paws fails
            os.environ["PAWS_HOLD"] = "1"
        have_tty = sys.stdin.isatty() and sys.stdout.isatty()
        # in a terminal the TUI always starts right there, in this window. only a run with no
        # terminal at all (a start menu shortcut, a double-click) gets a window of its own -
        # `paws menu` included, which used to error out instead of opening one
        if "-w" in argv or "--window" in argv or not have_tty:
            from .window import open_window

            return open_window()
        from .commands import menu

        return menu.run(None)
    from .commands import NAMES, load
    from .parser import build_parser
    from .window import open_window

    first = next((a for a in argv if not a.startswith("-")), None)
    asking_help = first is None and ("-h" in argv or "--help" in argv)
    only = first if first in NAMES else ("menu" if first is None and not asking_help else None)
    args = build_parser(only).parse_args(argv)
    if args.no_update:
        os.environ["PAWS_NO_UPDATE"] = "1"
    have_tty = sys.stdin.isatty() and sys.stdout.isatty()
    if args.window or (args.command in (None, "menu") and not have_tty):
        return open_window()
    if args.command in NEEDS_GAMES and not getattr(args, "help", False):
        from .. import settings

        missing = settings.missing_reason()
        if missing:
            print(f"paws: {missing}", file=sys.stderr)
            return 1
    _remember_good_config()
    return load(args.command or "menu").run(args)


def _remember_good_config():
    from .. import repair

    try:
        repair.refresh_known_good()
    except Exception:
        pass


def entrypoint():
    from ..windows import utf8

    if utf8.needed():
        sys.exit(_hold(utf8.rerun(sys.argv[1:])))
    from ..windows import console

    console.prepare()  # ansi on, console in utf-8 - the TUI leaves through os._exit and restores it itself
    try:
        sys.exit(_hold(main()))
    finally:
        console.restore_console()


def _hold(code):
    """windows: a window paws opened for itself would vanish on an error before you could read it"""
    wanted = os.environ.get("PAWS_HOLD") or "--hold" in sys.argv[1:]
    if code and wanted and not os.environ.get("PAWS_NO_UTF8_RESTART"):  # only the outer process waits, once
        try:
            input(f"\npaws exited with code {code}\npress Enter to close ")
        except (EOFError, KeyboardInterrupt):
            pass
    return code
