from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Input, Static, Switch

from ... import cloud
from ..widgets.footer import FooterHelp
from ..widgets.header import AppHeader


class CloudScreen(Screen):
    """one switch per installed game: on means its cloud saves go to the target app's folder"""

    DEFAULT_CLASSES = "page"
    BINDINGS = [Binding("escape", "pop", "back"), Binding("backspace", "pop", "back", show=False)]

    def compose(self) -> ComposeResult:
        from ...steam.library import installed_games

        redirected = {e["id"]: e for e in cloud.entries()}
        try:
            games = sorted(installed_games().items(), key=lambda row: row[1].lower())
        except OSError:
            games = []
        yield AppHeader("Steam Cloud", id="hdr")
        with Horizontal(id="cloud-target-row", classes="panel"):
            yield Static("[#9db0e0]redirect to[/]", id="cloud-target-label")
            yield Input(value="480", placeholder="appid", id="in-cloud-target")
            yield Button("Clear all", id="b-cloud-clear", variant="error")
            yield Button("Refresh", id="b-cloud-refresh")
        with VerticalScroll(id="cloud-games"):
            if not games:
                yield Static("[#9db0e0]no installed games found - is steam set up?[/]", classes="cloud-row")
            for appid, name in games:
                hit = redirected.get(appid)
                with Horizontal(classes="cloud-row", id=f"row-{appid}"):
                    yield Switch(value=hit is not None, id=f"sw-{appid}")
                    yield Static(f"{name}  [#7f8db5]{appid}[/]", classes="cloud-name")
                    yield Static(f"[#5ff0a0]→ {hit['proxy']}[/]" if hit else "", id=f"lbl-{appid}", classes="cloud-target")
        others = [e for e in redirected.values() if e["id"] not in {a for a, _n in games}]
        yield Static(
            "[#9db0e0]also redirected: " + ", ".join(f"{e['id']}→{e['proxy']}" for e in others) + "[/]"
            if others
            else "[#9db0e0]a redirect sends a game's cloud saves to another app's folder. the switch does it per game.[/]",
            id="cloud-out",
            classes="panel",
        )
        yield FooterHelp("flip a switch to redirect that game · set the target appid first · esc back")

    def _target(self) -> str:
        return self.query_one("#in-cloud-target", Input).value.strip()

    def _say(self, text: str) -> None:
        self.query_one("#cloud-out", Static).update(text)

    @on(Switch.Changed)
    def _flipped(self, ev: Switch.Changed):
        appid = (ev.switch.id or "").removeprefix("sw-")
        if not appid:
            return
        target = self._target()
        try:
            if ev.value:
                if not target.isdigit():
                    ev.switch.value = False
                    self._say("[#ffd75f]set the target appid first (the app whose cloud folder it uses)[/]")
                    return
                cloud.set_proxy(appid, target)
            else:
                cloud.remove_proxy(appid)
        except (ValueError, OSError) as error:
            self._say(f"[#ff7a8a]{error}[/]")
            return
        label = self.query_one(f"#lbl-{appid}", Static)
        if ev.value:
            label.update(f"[#5ff0a0]→ {target}[/]")
            self._say(f"{appid}: cloud now goes to {target}")
        else:
            label.update("")
            self._say(f"{appid}: back to its own cloud folder")

    @on(Button.Pressed, "#b-cloud-clear")
    def _clear(self):
        gone = cloud.clear()
        for switch in self.query(Switch):
            switch.value = False
        for label in self.query(".cloud-target"):
            label.update("")
        self._say(f"removed {len(gone)} redirect(s)" if gone else "there were none")

    @on(Button.Pressed, "#b-cloud-refresh")
    def _refresh(self):
        self.recompose()

    def action_pop(self):
        self.app.pop_screen()
