from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, DataTable, Input, Static

from ... import cloud
from ..widgets.footer import FooterHelp
from ..widgets.header import AppHeader


class CloudScreen(Screen):
    DEFAULT_CLASSES = "page"
    BINDINGS = [Binding("escape", "pop", "back"), Binding("backspace", "pop", "back", show=False)]

    def compose(self) -> ComposeResult:
        yield AppHeader("Steam Cloud", id="hdr")
        yield DataTable(id="cloud-table", cursor_type="row", zebra_stripes=True)
        with Vertical(id="cloud-form", classes="panel"):
            yield Static(
                "[#9db0e0]a redirect makes a game's cloud saves live in another app's folder. "
                "0 as the game means every app you don't own.[/]",
                id="cloud-help",
            )
            with Horizontal(id="cloud-inputs"):
                yield Input(placeholder="appid", id="in-cloud-app")
                yield Input(placeholder="use cloud of (appid)", id="in-cloud-proxy")
                yield Input(placeholder="name (optional)", id="in-cloud-name")
            with Horizontal(id="cloud-actions"):
                yield Button("Set", id="b-cloud-set", variant="primary")
                yield Button("Remove", id="b-cloud-del")
                yield Button("Clear all", id="b-cloud-clear", variant="error")
                yield Button("Paths", id="b-cloud-paths")
                yield Button("Refresh", id="b-cloud-refresh")
        yield Static("", id="cloud-out", classes="panel")
        yield FooterHelp("pick a row to edit it · set / remove / clear · esc back")

    def on_mount(self):
        table = self.query_one("#cloud-table", DataTable)
        table.add_columns("appid", "uses cloud of", "name")
        self._reload()

    def _reload(self):
        table = self.query_one("#cloud-table", DataTable)
        table.clear()
        rows = cloud.entries()
        for row in rows:
            table.add_row(row["id"], row["proxy"], row["name"], key=row["id"])
        self._rows = rows
        self._say(f"{len(rows)} redirect(s)" if rows else "no redirects yet")

    def _say(self, text: str):
        self.query_one("#cloud-out", Static).update(text)

    @on(DataTable.RowSelected, "#cloud-table")
    def _picked(self, ev: DataTable.RowSelected):
        row = ev.cursor_row
        if row is None or row >= len(self._rows):
            return
        found = self._rows[row]
        self.query_one("#in-cloud-app", Input).value = found["id"]
        self.query_one("#in-cloud-proxy", Input).value = found["proxy"]
        self.query_one("#in-cloud-name", Input).value = found["name"]

    @on(Button.Pressed, "#b-cloud-set")
    def _set(self):
        try:
            cloud.set_proxy(
                self.query_one("#in-cloud-app", Input).value,
                self.query_one("#in-cloud-proxy", Input).value,
                self.query_one("#in-cloud-name", Input).value.strip(),
            )
        except (ValueError, OSError) as error:
            self._say(f"[#ff7a8a]{error}[/]")
            return
        self._reload()

    @on(Button.Pressed, "#b-cloud-del")
    def _remove(self):
        appid = self.query_one("#in-cloud-app", Input).value.strip()
        if not appid:
            self._say("[#ffd75f]pick a row or type the appid first[/]")
            return
        self._say(f"removed {appid}" if cloud.remove_proxy(appid) else f"{appid} had no redirect")
        self._reload()

    @on(Button.Pressed, "#b-cloud-clear")
    def _clear(self):
        gone = cloud.clear()
        self._reload()
        self._say(f"removed {len(gone)} redirect(s)" if gone else "there were none")

    @on(Button.Pressed, "#b-cloud-paths")
    def _paths(self):
        appid = self.query_one("#in-cloud-app", Input).value.strip()
        if not appid.isdigit():
            self._say("[#ffd75f]type the appid whose folder you want to see[/]")
            return
        item = cloud.effective(appid)
        where = ", ".join(item["dirs"]) or "no cloud folder yet (steam makes it on first save)"
        self._say(f"{appid}: {where}" + (f"  (redirected to {item['proxy']})" if item["proxy"] else ""))

    @on(Button.Pressed, "#b-cloud-refresh")
    def _refresh(self):
        self._reload()

    def action_pop(self):
        self.app.pop_screen()
