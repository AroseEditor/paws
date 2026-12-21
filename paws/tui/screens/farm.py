from __future__ import annotations

import time

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, DataTable, Input, Label, ProgressBar, Static

from ... import farm
from ..widgets import hires
from ..widgets.footer import FooterHelp
from ..widgets.header import AppHeader

HEADER = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"


class FarmScreen(Screen):
    DEFAULT_CLASSES = "page"
    BINDINGS = [
        Binding("escape", "pop", "back"),
        Binding("backspace", "pop", "back", show=False),
        Binding("space", "toggle_pick", "pick"),
    ]

    def compose(self) -> ComposeResult:
        yield AppHeader("Card Farmer", id="hdr")
        with Horizontal(id="farm-split"):
            yield DataTable(id="farm-table", cursor_type="row", zebra_stripes=True)
            with Vertical(id="farm-detail", classes="panel"):
                yield Static("", id="farm-info", markup=True)
                if hires.available():
                    self._img = hires.picture(None, id="farm-img")
                    self._img.styles.width = 34
                    self._img.styles.height = "auto"
                    yield self._img
                else:
                    self._img = None
                    yield Static("", id="farm-img")
        with Horizontal(id="farm-actions"):
            yield Input(value="30", placeholder="minutes per game", id="in-farm-minutes")
            yield Button("Refresh drops", id="b-farm-refresh")
            yield Button("Start farming", id="b-farm-start", variant="primary")
            yield Button("Stop", id="b-farm-stop", variant="error")
        yield Static("", id="farm-out", classes="panel")
        yield FooterHelp("space picks a game · start farms the picked ones (or all) · esc back")

    def on_mount(self):
        table = self.query_one("#farm-table", DataTable)
        table.add_columns("pick", "appid", "drops", "game")
        self._rows: list[dict] = []
        self._picked: set[str] = set()
        self._pending_url = ""
        self._say("[#9db0e0]reading your badge page...[/]")
        self._load_drops()  # filled on open: an empty scroll with nothing in it is not a list

    def _say(self, text: str):
        self.query_one("#farm-out", Static).update(text)

    def _minutes(self) -> float:
        try:
            return max(0.1, float(self.query_one("#in-farm-minutes", Input).value or 30))
        except ValueError:
            return 30.0

    # ---- the list ------------------------------------------------------------------------------
    @work(thread=True, exclusive=True, group="farm-drops")
    def _load_drops(self):
        # the SLSsteam plugin first: it asks steam which library apps the account owns, so it's exact
        rows = farm.plugin_games()
        note = ""
        if rows:
            note = f"[#9db0e0]{len(rows)} game(s) from cardfarm.lua (in your library and owned by your account)[/]"
        else:
            try:
                rows = farm.drops()
            except (ValueError, OSError) as error:
                rows, note = [], f"[#ff7a8a]{error}[/]"
            if rows:
                note = ""
            elif not note:
                note = "[#9db0e0]badge page had nothing - showing your library, drops unknown[/]"
                try:
                    from ...steam.library import installed_games, owned_appids

                    owned = owned_appids()
                    rows = [
                        {"appid": appid, "name": name, "drops": "?"}
                        for appid, name in sorted(installed_games().items(), key=lambda r: r[1].lower())
                        if appid in owned
                    ]
                except OSError:
                    rows = []
        self.app.call_from_thread(self._show_drops, rows, note)

    def _show_drops(self, rows: list[dict], note: str = ""):
        table = self.query_one("#farm-table", DataTable)
        table.clear()
        self._rows = rows
        self._picked = {r["appid"] for r in rows if r["appid"] in self._picked}
        for row in rows:
            table.add_row("✓" if row["appid"] in self._picked else "", row["appid"], str(row["drops"]), row["name"])
        if rows:
            table.focus()
            table.move_cursor(row=0)
            self._show_row(0)
        self._say(note or (f"{len(rows)} game(s) - space picks, start farms them" if rows else "nothing to farm"))

    @on(Button.Pressed, "#b-farm-refresh")
    def _refresh(self):
        self._say("[#9db0e0]reading your badge page...[/]")
        self._load_drops()

    @on(DataTable.RowHighlighted, "#farm-table")
    def _row_moved(self, ev: DataTable.RowHighlighted):
        self._show_row(ev.cursor_row)

    def _show_row(self, row: int | None):
        if row is None or row >= len(self._rows):
            return
        found = self._rows[row]
        self.query_one("#farm-info", Static).update(
            f"[b]{found['name'] or found['appid']}[/b]\n"
            f"[#9db0e0]appid {found['appid']} · {found['drops']} drop(s) left[/]\n"
            f"[#9db0e0]{'picked' if found['appid'] in self._picked else 'space picks it'}[/]"
        )
        self._show_image(HEADER.format(appid=found["appid"]))

    def _show_image(self, url: str):
        from .. import imgpreview

        if self._img is None:
            self.query_one("#farm-img", Static).update(imgpreview.cached_build(url, 34) or "")
            return
        self._pending_url = url
        self.call_after_refresh(self._apply_image, url)

    def _apply_image(self, url: str):
        from .. import imgpreview

        if url != self._pending_url:
            return  # a newer selection went by while this was waiting
        path = imgpreview.cached_path(url)
        if path is not None:
            self._img.image = path

    def action_toggle_pick(self):
        table = self.query_one("#farm-table", DataTable)
        row = table.cursor_row
        if row is None or row >= len(self._rows):
            return
        appid = self._rows[row]["appid"]
        if appid in self._picked:
            self._picked.discard(appid)
        else:
            self._picked.add(appid)
        table.update_cell_at((row, 0), "✓" if appid in self._picked else "")
        self._show_row(row)

    # ---- farming -------------------------------------------------------------------------------
    @on(Button.Pressed, "#b-farm-start")
    def _start(self):
        if farm.load_state().get("running"):
            self._say("[#ffd75f]already farming - stop it first[/]")
            return
        picked = [r for r in self._rows if r["appid"] in self._picked]
        chosen = picked or self._rows
        if not chosen:
            self._say("[#ffd75f]refresh the list first[/]")
            return
        self._farm([{"appid": r["appid"], "name": r["name"]} for r in chosen], self._minutes())
        self.app.push_screen(FarmProgress(self._rows))

    @work(thread=True, exclusive=True, group="farm-run")
    def _farm(self, queue: list[dict], minutes: float):
        farm.run(queue, minutes=minutes, say=lambda text: self.app.call_from_thread(self._say, text))

    @on(Button.Pressed, "#b-farm-stop")
    def _stop(self):
        farm.stop()
        self._say("[#ffd75f]stop asked for: the idle helper closes at the next check[/]")

    def action_pop(self):
        self.app.pop_screen()


class FarmProgress(ModalScreen[None]):
    """the popup while a farm runs: the idle status the plugin applied, the card %, and stop"""

    BINDINGS = [Binding("escape", "close", "close")]

    def __init__(self, rows=None, **kwargs):
        super().__init__(**kwargs)
        self._drops = {str(r["appid"]): r["drops"] for r in (rows or []) if isinstance(r.get("drops"), int)}
        self._started: dict[str, int] = {}
        self._last_refresh = 0.0
        self._stopped = False

    def compose(self) -> ComposeResult:
        with Container(id="modal-info"):
            yield Label("[b]Farming cards[/b]", id="mn-title")
            yield Static("", id="fp-text", markup=True)
            yield ProgressBar(total=100, show_eta=False, id="fp-bar")
            with Horizontal(id="mn-buttons"):
                yield Button("Stop", id="fp-stop", variant="error")
                yield Button("Hide", id="fp-close", variant="primary")

    def on_mount(self):
        self._tick()
        self.set_interval(1.0, self._tick)

    def _tick(self):
        state = farm.load_state()
        text = self.query_one("#fp-text", Static)
        bar = self.query_one("#fp-bar", ProgressBar)
        status = farm.plugin_status()
        if not state.get("running"):
            text.update("[#9db0e0]not farming any more[/]")
            bar.progress = 100
            return
        current = state.get("current") or {}
        appid = str(current.get("appid") or "")
        minutes = float(state.get("minutes") or 0) or 1
        elapsed = (time.time() - float(state.get("since") or time.time())) / 60
        pct = min(100.0, elapsed / minutes * 100)
        applied = status.get("applied")
        idle = "[#9db0e0]idle off[/]" if not applied else f"SLSsteam idling [b]{applied}[/b]"
        if applied and appid and str(applied) != appid:
            idle += " [#ffd75f](plugin catching up)[/]"
        started = self._started.setdefault(appid, self._drops.get(appid)) if appid else None
        left = self._drops.get(appid) if started else None
        if started and left is not None:
            pct = max(0.0, min(100.0, (started - left) / started * 100))
            cards = f"cards: [#5ff0a0]{started - left}/{started} ({pct:.0f}%)[/]"
            if pct >= 100 and not self._stopped:
                self._stopped = True
                farm.stop()  # nothing left to drop for it
        else:
            cards = f"[#9db0e0]{pct:.0f}% of this game's minutes[/]"
        bar.progress = pct
        text.update(
            f"[b]{current.get('appid', '?')}[/b] {current.get('name', '')}\n"
            f"{idle}\n{cards}\n"
            f"[#9db0e0]{int(state.get('index', 0)) + 1}/{len(state.get('queue') or [])} in the list[/]"
        )
        if time.time() - self._last_refresh > 60:
            self._last_refresh = time.time()
            self._refresh_cards()

    @work(thread=True, exclusive=True, group="farm-cards")
    def _refresh_cards(self):
        try:
            rows = farm.drops()
        except (ValueError, OSError):
            return
        fresh = {str(r["appid"]): r["drops"] for r in rows}
        self.app.call_from_thread(self._got_cards, fresh)

    def _got_cards(self, fresh: dict):
        for appid in list(self._started):
            self._drops[appid] = fresh.get(appid, 0)  # not on the page any more = no drops left

    @on(Button.Pressed, "#fp-stop")
    def _stop(self):
        self._stopped = True
        farm.stop()
        self._tick()

    @on(Button.Pressed, "#fp-close")
    def action_close(self):
        self.dismiss(None)
