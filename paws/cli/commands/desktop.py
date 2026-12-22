from __future__ import annotations

from ... import appentry

NAME = "desktop"


def add_parser(subparsers, common):
    p = subparsers.add_parser(NAME, help="install (or remove) the paws icon + app-menu entry")
    p.add_argument("--shortcut", action="store_true", help="also put a paws icon on your desktop")
    p.add_argument(
        "--no-start-menu",
        action="store_true",
        help="skip the app menu entry (on windows that's the start menu shortcut search finds)",
    )
    p.add_argument(
        "--no-font",
        action="store_true",
        help="skip the symbols (nerd) font the menu icons use",
    )
    p.add_argument(
        "--remove", action="store_true", help="take the icon, launcher entry and desktop shortcut away again"
    )


def run(args) -> int:
    results = []
    if args.remove:
        results = [appentry.uninstall(), appentry.remove_shortcut()]
        font_note = "the symbols font stays (other apps may use it)"
    else:
        results = [appentry.install(start_menu=not args.no_start_menu)]
        if args.shortcut:
            results.append(appentry.add_shortcut())
        font_note = ""
        if not args.no_font:
            from ... import fonts

            font = fonts.install()
            font_note = font.note
    for result in results:
        print(result.note)
        for f in result.files:
            print(f"  {f}")
    if font_note:
        print(font_note)
    return 0 if all(r.ok for r in results) else 1
