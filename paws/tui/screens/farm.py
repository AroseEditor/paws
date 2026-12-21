from __future__ import annotations

import time

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Button, DataTable, Input, Static

from ... import farm
from ..widgets.footer import FooterHelp
from ..widgets.header import AppHeader


class FarmScreen(Screen):
    DEFAULT_CLASSES = "page"
    BINDINGS = [Binding("escape", "pop", "back"), Binding("backspace", "pop", "back", show=False)]

    def compose(self) -> ComposeResult:
        yield AppHeader("Card Farmer", id="hdr")
        yield Static("", id="farm-status", classes="panel")
        yield DataTable(id="farm-table", cursor_type="row", zebra_stripes=True)
        with Horizontal(id="farm-actions"):
            yield Input(value="30", placeholder="minutes per game", id="in-farm-minutes")
            yield Button("Refresh drops", id="b-farm-refresh")
            yield Button("Farm all", id="b-farm-all", variant="primary")
            yield Button("Farm selected", id="b-farm-one")
            yield Button("Stop", id="b-farm-stop", variant="error")
        yield Static("", id="farm-out", classes="panel")
        yield FooterHelp("drops come from your public badge page · idling uses steam's own api · esc back")

    def on_mount(self):
        table = self.query_one("#farm-table", DataTable)
        table.add_columns("appid", "drops", "game")
        self._rows: list[dict] = []
        self._say("[#9db0e0]refresh to read your badge page, then farm all or one[/]")
        self._show_status()
        self.set_interval(2.0, self._show_status)

    def _say(self, text: str):
        self.query_one("#farm-out", Static).update(text)

    def _show_status(self):
        state = farm.load_state()
        box = self.query_one("#farm-status", Static)
        if not state.get("running"):
            box.update("[#9db0e0]not farming[/]")
            return
        current = state.get("current") or {}
        left = max(0.0, float(state.get("minutes", 0)) - (time.time() - float(state.get("since") or time.time())) / 60)
        box.update(
            f"[#5ff0a0]farming[/] [b]{current.get('appid', '?')}[/b] {current.get('name', '')} · "
            f"{left:.0f} min left · {int(state.get('index', 0)) + 1}/{len(state.get('queue') or [])}"
        )

    def _minutes(self) -> float:
        try:
            return max(0.1, float(self.query_one("#in-farm-minutes", Input).value or 30))
        except ValueError:
            return 30.0

    @work(thread=True, exclusive=True, group="farm-drops")
    def _load_drops(self):
        try:
            rows = farm.drops()
        except (ValueError, OSError) as error:
            self.app.call_from_thread(self._say, f"[#ff7a8a]{error}[/]")
            return
        self.app.call_from_thread(self._show_drops, rows)

    def _show_drops(self, rows: list[dict]):
        table = self.query_one("#farm-table", DataTable)
        table.clear()
        self._rows = rows
        for row in rows:
            table.add_row(row["appid"], str(row["drops"]), row["name"])
        self._say(f"{len(rows)} game(s) with drops left" if rows else "no card drops left (or the profile isn't public)")

    @work(thread=True, exclusive=True, group="farm-run")
    def _farm(self, queue: list[dict], minutes: float):
        farm.run(queue, minutes=minutes, say=lambda text: self.app.call_from_thread(self._say, text))
        self.app.call_from_thread(self._show_status)

    @on(Button.Pressed, "#b-farm-refresh")
    def _refresh(self):
        self._say("[#9db0e0]reading your badge page...[/]")
        self._load_drops()

    @on(Button.Pressed, "#b-farm-all")
    def _farm_all(self):
        if farm.load_state().get("running"):
            self._say("[#ffd75f]already farming - stop it first[/]")
            return
        if not self._rows:
            self._say("[#ffd75f]refresh first: there's no list yet[/]")
            return
        self._farm([{"appid": r["appid"], "name": r["name"]} for r in self._rows], self._minutes())

    @on(Button.Pressed, "#b-farm-one")
    def _farm_one(self):
        if farm.load_state().get("running"):
            self._say("[#ffd75f]already farming - stop it first[/]")
            return
        table = self.query_one("#farm-table", DataTable)
        row = table.cursor_row
        if row is None or row >= len(self._rows):
            self._say("[#ffd75f]pick a game in the list first[/]")
            return
        found = self._rows[row]
        self._farm([{"appid": found["appid"], "name": found["name"]}], self._minutes())

    @on(Button.Pressed, "#b-farm-stop")
    def _stop(self):
        farm.stop()
        self._say("[#ffd75f]stop asked for: the idle helper closes at the next check[/]")

    def action_pop(self):
        self.app.pop_screen()
