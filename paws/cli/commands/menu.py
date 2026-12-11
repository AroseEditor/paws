from __future__ import annotations

import os
import sys

NAME = "menu"


def add_parser(subparsers, common):
    subparsers.add_parser(NAME, help="open the full-screen TUI in this terminal (default when run in one)")


def _sync_plugin(splash=None) -> None:
    """keep the SLSsteam downloader (owl.lua) in step with the collection. best effort: the menu always opens"""
    try:
        from ...sls import plugins

        if splash is None:
            plugins.maybe_sync_download()
        else:
            with splash.working("PLUGIN", "checking the download plugin"):
                plugins.maybe_sync_download()
    except Exception:  # noqa: BLE001 - the menu opens whatever the plugin check does
        return


def run(args) -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(
            "paws: the menu needs a real terminal. run it in one, or use `paws --window`.",
            file=sys.stderr,
        )
        return 1
    if os.name == "nt":
        from ... import update
        from ...tui import main as tui_main

        update.run(sys.argv[1:])
        _sync_plugin()
        return tui_main()
    from ...update.glass import GlassSplash

    splash = GlassSplash()  # up before anything slow, down once the menu can draw: no blank terminal in between
    splash.header()
    try:
        from ... import update

        update.run(sys.argv[1:], splash)
        _sync_plugin(splash)
        with splash.working("", "loading"):
            from ...tui import main as tui_main
    except BaseException:
        splash.close()
        raise
    splash.status = "loading"
    splash.hand_over()
    return tui_main()
