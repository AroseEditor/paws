from __future__ import annotations

from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Button, DataTable, Static

from ...sls import share, tickets
from ...util import clipboard
from ..widgets.footer import FooterHelp
from ..widgets.header import AppHeader
from ..widgets.jobbar import JobBar
from ..widgets.modals import ModalInfo, ModalPaste


class QuickActivateScreen(Screen):
    """one code in, one code out.

    receive: a paws. code goes into SLSsteam's cache (and the game into the config), then the uid and the
    tickets are shown with a copy of configs.user.ini.
    send: pick a game that is in both your account and your library - only an owned game can get an
    encrypted app ticket from steam, so only those are worth sending.
    """

    DEFAULT_CLASSES = "page"
    BINDINGS = [Binding("escape", "pop", "back"), Binding("backspace", "pop", "back", show=False)]

    def compose(self) -> ComposeResult:
        yield AppHeader("Quick activation", id="hdr")
        with Horizontal(id="quick-actions"):
            yield Button("Receive a code", id="b-qrecv", variant="primary")
            yield Button("Send a code", id="b-qsend")
            yield Button("Copy user.ini", id="b-qini", disabled=True)
            yield Button("Save SLS zip", id="b-qzip", disabled=True)
            yield Button("Copy code", id="b-qcode", disabled=True)
        yield Static(
            "[#9db0e0]receive: paste a paws. code - it goes straight into SLSsteam's cache and you can copy the config.\n"
            "send: pick a game that's in both your account and your library. only a game you own gets an encrypted "
            "app ticket, so an added (unowned) game has nothing to send.[/]",
            id="quick-help",
            classes="panel",
        )
        yield DataTable(id="quick-table", cursor_type="row", zebra_stripes=True)
        yield Static("", id="quick-out", classes="panel")
        yield JobBar(id="job")
        yield FooterHelp("receive a code, or send one from a game you own · esc back")

    def on_mount(self):
        table = self.query_one("#quick-table", DataTable)
        table.display = False
        self._appid: str | None = None
        self._rows: list[tuple[str, str]] = []

    def _say(self, text: str) -> None:
        self.query_one("#quick-out", Static).update(text)

    def _enable(self, on: bool) -> None:
        for name in ("#b-qini", "#b-qzip", "#b-qcode"):
            self.query_one(name, Button).disabled = not on

    # ---- receive -------------------------------------------------------------------------------
    @on(Button.Pressed, "#b-qrecv")
    def _receive_pressed(self):
        self.app.push_screen(
            ModalPaste("paste the code someone sent you (it starts with paws.)", "Receive tickets"), self._receive
        )

    def _receive(self, text: str | None):
        if not text:
            return
        code = share.find_code(text)
        if code is None:
            self._say("[#ff7a8a]no ticket code there - they start with paws.[/]")
            return
        try:
            body = share.read_code(code)
        except ValueError as error:
            self._say(f"[#ff7a8a]{error}[/]")
            return
        self._appid = body["appid"]
        self._code = code
        self._say(f"[#9db0e0]{body['appid']}: putting the tickets in the cache and the game in your config...[/]")
        self.app.run_job("receiving", lambda progress: share.take_code(code, add_game=True), self._received)

    def _received(self, result):
        if isinstance(result, Exception):
            self._say(f"[#ff7a8a]{result}[/]")
            return
        saved = result or []
        appid = self._appid or (saved[0].appid if saved else "")
        uid = next((t.steam_id for t in saved if t.steam_id), "?")
        rows = "\n".join(
            f"  {'encrypted app ticket' if t.encrypted else 'ownership ticket':<22} {t.payload[:16]}...  "
            f"({len(t.payload)} chars)"
            for t in saved
        )
        self._appid = appid
        self._enable(bool(appid and any(t.encrypted for t in saved)))
        self._say(
            f"[#5ff0a0]received[/]  appid [b]{appid}[/]  ·  uid [b]{uid}[/]\n{rows}\n"
            "[#9db0e0]they're in SLSsteam's cache now. Copy user.ini if you need the GBE config, or Save SLS zip "
            "to keep both files in one archive.[/]"
        )

    @on(Button.Pressed, "#b-qini")
    def _copy_ini(self):
        if not self._appid:
            return
        try:
            text = tickets.user_ini_text(self._appid)
        except ValueError as error:
            self._say(f"[#ff7a8a]{error}[/]")
            return
        ok = clipboard.copy(text)
        self._say(f"{'copied' if ok else 'copy failed'}: configs.user.ini for {self._appid} (GBE style)")

    @on(Button.Pressed, "#b-qzip")
    def _save_zip(self):
        if not self._appid:
            return
        dest = Path.home() / "Downloads"
        if not dest.is_dir():
            dest = Path.home()
        try:
            path = tickets.export_zip(self._appid, dest)
        except (ValueError, OSError) as error:
            self._say(f"[#ff7a8a]{error}[/]")
            return
        self._say(f"wrote {path} - drop it back on paws to put both tickets in the cache")

    @on(Button.Pressed, "#b-qcode")
    def _copy_code(self):
        if not self._appid:
            return
        try:
            code = share.make_code(self._appid)
        except (ValueError, OSError) as error:
            self._say(f"[#ff7a8a]{error}[/]")
            return
        ok = clipboard.copy(code)
        self._say(f"{'copied' if ok else 'copy failed'}: code for {self._appid} ({len(code)} chars)")

    # ---- send ----------------------------------------------------------------------------------
    @on(Button.Pressed, "#b-qsend")
    def _send_pressed(self):
        from ...steam.library import installed_games, owned_appids

        try:
            owned, installed = owned_appids(), installed_games()
        except (ImportError, OSError) as error:
            self._say(f"[#ff7a8a]couldn't read your steam library: {error}[/]")
            return
        # both have to know it: the account (so steam can make an encrypted ticket) and the library (a real install)
        self._rows = sorted(
            ((appid, name) for appid, name in installed.items() if appid in owned), key=lambda row: row[1].lower()
        )
        cached: dict[str, set[str]] = {}
        for t in tickets.list_tickets():
            cached.setdefault(t.appid, set()).add("enc" if t.encrypted else "own")
        table = self.query_one("#quick-table", DataTable)
        table.clear(columns=True)
        table.add_columns("appid", "game", "tickets")
        for appid, name in self._rows:
            kinds = cached.get(appid, set())
            have = "both" if {"enc", "own"} <= kinds else ("encrypted" if "enc" in kinds else ("ownership" if kinds else "-"))
            table.add_row(appid, name, have)
        table.display = bool(self._rows)
        if not self._rows:
            self._say(
                "[#ffd75f]no game is in both your account and your library right now - start steam once so paws "
                "can read them, then try again[/]"
            )
            return
        self._say(f"[#9db0e0]{len(self._rows)} game(s) in your account and library. pick one to send its tickets.[/]")

    @on(DataTable.RowSelected, "#quick-table")
    def _send_row(self, ev: DataTable.RowSelected):
        row = ev.cursor_row
        if row is None or row >= len(self._rows):
            return
        appid = self._rows[row][0]
        mine = tickets.for_app(appid)
        if not any(t.encrypted for t in mine):
            self._say(
                f"[#ffd75f]{appid}: no encrypted app ticket cached yet - make tickets first (Activation). only a "
                "running game you own gets one; an added game never does.[/]"
            )
            return
        try:
            code = share.make_code(appid)
            details = share.describe(appid, share.read_code(code)["tickets"])
        except (ValueError, OSError) as error:
            self._say(f"[#ff7a8a]{error}[/]")
            return
        ok = clipboard.copy(code)
        self.app.push_screen(ModalInfo(f"{details}\n\n{code}", title=f"Send {appid}", copy=code))
        self._say(
            f"{'copied' if ok else 'copy failed'}: code for {appid} ({len(code)} chars). "
            "anyone holding it can use these tickets"
        )

    def action_pop(self):
        self.app.pop_screen()
