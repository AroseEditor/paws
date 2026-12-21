from __future__ import annotations

import time

from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, DataTable, Input, Static, TabbedContent, TabPane

from ... import steam
from ...sls import activation
from ...sls import encode as encode_mod
from ...sls import share as share_mod
from ...sls import tickets
from ...util import clipboard
from ..widgets.footer import FooterHelp
from ..widgets.header import AppHeader
from ..widgets.modals import Confirm, ModalInfo, ModalInput, ModalPaste, ModalPick

HOW = (
    "[b #ffffff]what Make tickets does[/]\n\n"
    "[#9db0e0]1[/]  puts the AppId in AdditionalApps in your config.yaml (backs it up first)\n"
    "[#9db0e0]2[/]  runs the game once through SLSsteam. if the SLSsteam API is on it just asks the running steam,\n"
    "    if not it restarts steam once (never behind your back) and leaves it running with SLSsteam loaded\n"
    "[#9db0e0]3[/]  SLSsteam saves the tickets in its cache, paws shows what showed up\n\n"
    "[#9db0e0]both tickets[/] = the encrypted one and the normal ownership one. the encrypted one only shows up\n"
    "while the game is really running and asks for it, so if you only got the ownership one the game never got\n"
    "that far. run it once and the file appears. the Use tab lists them, copies them, and takes one back from a\n"
    "paste or a ticket file dropped on the window\n\n"
    "[#9db0e0]only games you own[/] can get an encrypted app ticket: steam makes it for your account's own games.\n"
    "an added (unowned) game can produce the ownership ticket, never the encrypted one - that's a steam rule,\n"
    "not a paws one. Quick activation (menu) sends and receives both kinds in one code."
)


class ActivationScreen(Screen):
    DEFAULT_CLASSES = "page"
    _found: list = []

    BINDINGS = [
        Binding("escape", "pop", "back"),
        Binding("backspace", "pop", "back", show=False),
        Binding("alt+1", "tab('make')", "make", show=False),
        Binding("alt+2", "tab('use')", "use", show=False),
    ]

    def compose(self) -> ComposeResult:
        yield AppHeader("Activation", id="hdr")
        with TabbedContent(initial="make", id="act-tabs"):
            with TabPane("Make tickets", id="make"):
                with Vertical(id="act-make"):
                    yield Static(
                        "[#9db0e0]runs the game once through SLSsteam so it caches its tickets: the encrypted one and the normal ownership one[/]",
                        id="act-blurb",
                    )
                    with Horizontal(id="act-top"):
                        yield Input(placeholder="AppId or game name (only games you own)", id="in-aid")
                        yield Button("Search", id="b-act-search")
                        yield Button("Make tickets", id="b-act-go", variant="primary")
                    yield DataTable(id="act-results", cursor_type="row", zebra_stripes=True)
                    yield Static(HOW, id="act-how", classes="panel", markup=True)
            with TabPane("Use tickets", id="use"):
                with Vertical(id="act-use"):
                    with Horizontal(id="act-split"):
                        yield DataTable(id="tick-table", cursor_type="row", zebra_stripes=True)
                        yield Static("", id="tick-info", classes="panel", markup=True)
                    with Grid(id="act-actions-use"):
                        yield Button("Use selected", id="b-use", variant="primary")
                        yield Button("Paste", id="b-imp")
                        yield Button("Copy", id="b-copy")
                        yield Button("Delete", id="b-del")
                        yield Button("Share", id="b-share")
                        yield Button("Receive", id="b-recv")
                        yield Button("Send", id="b-send")
                        yield Button("Take", id="b-take")
                        yield Button("Backup", id="b-pack")
                        yield Button("Restore", id="b-unpack")
                        yield Button("Details", id="b-detail")
                        yield Button("Copy ID", id="b-cid")
                        yield Button("Copy enc", id="b-cenc")
                        yield Button("Copy own", id="b-cown")
                        yield Button("user.ini", id="b-ini")
                        yield Button("SLS zip", id="b-slszip")
        yield Static("", id="act-out", classes="panel")
        yield FooterHelp("alt+1 make · alt+2 use · paste or drop a ticket file to import it · esc back")

    def on_mount(self):
        self.query_one("#in-aid", Input).focus()
        self.query_one("#act-results", DataTable).add_columns("appid", "name")
        self._owned_results: list = []
        self._draw_tickets()

    def on_screen_resume(self):
        self._draw_tickets(keep_message=True)

    def on_resize(self, event):
        self.query_one("#tick-info").display = self.size.width >= 100

    @on(DataTable.RowHighlighted, "#tick-table")
    def _row_moved(self, ev):
        self._show_info()

    def _show_info(self):
        info = self.query_one("#tick-info", Static)
        found = self._found
        rk = self._table().cursor_row
        if not found or rk is None or rk >= len(found):
            info.update(
                "[#9db0e0]nothing picked[/]\n\n[#9db0e0]make tickets on the first tab, or paste / drop a ticket file here[/]"
            )
            return
        tk = found[rk]
        kind = "encrypted ticket" if tk.encrypted else "normal ownership ticket"
        info.update(
            f"[b #ffffff]{tk.appid}[/]   [#9db0e0]{kind}[/]\n\n"
            f"[#9db0e0]steamId[/]  {tk.steam_id}\n"
            f"[#9db0e0]size[/]     {tk.size} bytes\n"
            f"[#9db0e0]file[/]     {tk.filename}\n"
            f"[#9db0e0]saved in[/] {tk.path.parent if tk.path else '?'}\n\n"
            "[#9db0e0]Copy puts the file text on your clipboard, Paste adds one back[/]"
        )

    @on(TabbedContent.TabActivated)
    def _tab_changed(self, ev):
        pane = ev.pane.id
        if pane == "make":
            self.query_one("#in-aid", Input).focus()
        elif pane == "use":
            self._table().focus()

    def _table(self):
        return self.query_one("#tick-table", DataTable)

    def set_out(self, text: str):
        self.query_one("#act-out", Static).update(text)

    def action_tab(self, name: str):
        self.query_one("#act-tabs", TabbedContent).active = name

    def _draw_tickets(self, keep_message=False):
        t = self._table()
        t.clear(columns=True)
        t.add_columns("appid", "kind", "steamId", "size")
        found = self._found = tickets.list_tickets()
        for tk in found:
            t.add_row(tk.appid, "encrypted" if tk.encrypted else "normal", tk.steam_id, str(tk.size))
        if not keep_message:
            self.set_out(
                f"{len(found)} tickets in the cache" if found else "no tickets in the cache yet: make one first"
            )
        self._show_info()

    def _selected(self):
        t = self._table()
        rk = t.cursor_row
        found = self._found
        if rk is None or not t.row_count or rk >= len(found):
            self.set_out("pick a ticket in the list first")
            return None
        return found[rk]

    def _search_owned(self):
        q = self.query_one("#in-aid", Input).value.strip()
        if not q:
            self.set_out("type a game name or AppId first")
            return
        games = steam.installed_games()  # local only: appmanifest files, no store lookup needed
        if q.isdigit():
            hits = [(q, games[q])] if q in games else []
        else:
            ql = q.lower()
            hits = sorted((a, n) for a, n in games.items() if ql in n.lower())
        self._owned_results = hits
        t = self.query_one("#act-results", DataTable)
        t.clear()
        for appid, name in hits:
            t.add_row(appid, name)
        if hits:
            self.set_out(f"{len(hits)} owned game(s) matched. pick one to fill the AppId in.")
            t.focus()
        else:
            self.set_out("[#9db0e0]no match in your installed library[/] (only games you actually have show up)")

    @on(DataTable.RowSelected, "#act-results")
    def _picked_owned(self, ev: DataTable.RowSelected):
        rk = ev.cursor_row
        if rk is None or rk >= len(self._owned_results):
            return
        appid = self._owned_results[rk][0]
        self.query_one("#in-aid", Input).value = appid
        self.set_out(f"AppId {appid} filled in - press Make tickets when ready")

    @on(Button.Pressed)
    def _pressed(self, ev):
        sid = ev.button.id
        if sid == "b-act-go":
            appid = self.query_one("#in-aid", Input).value.strip()
            if not appid.isdigit():
                self.set_out("[#ff7a8a]type the game's AppId (numbers only)[/]")
                return
            self.set_out("working: making the ticket (this can take a minute)...")
            self._activate(appid, "both")
        elif sid == "b-imp":
            self._import_pressed()
        elif sid == "b-copy":
            self._copy_selected()
        elif sid == "b-share":
            self._share_selected()
        elif sid == "b-recv":
            self.app.push_screen(
                ModalPaste("paste the code someone sent you (it starts with paws.)", "Receive tickets"),
                self._receive_code,
            )
        elif sid == "b-send":
            self._share_selected()
        elif sid == "b-take":
            self._take_pressed()
        elif sid == "b-pack":
            self._pack_selected()
        elif sid == "b-unpack":
            self.app.push_screen(
                ModalInput("Paste the paws1e string (your own backup)", "Restore pair"), self._restore_tickets
            )
        elif sid == "b-detail":
            self._detail_selected()
        elif sid == "b-cid":
            self._copy_field("steamid")
        elif sid == "b-cenc":
            self._copy_field("encrypted")
        elif sid == "b-cown":
            self._copy_field("ownership")
        elif sid == "b-ini":
            self._copy_ini()
        elif sid == "b-slszip":
            self._export_zip()
        elif sid == "b-use":
            self._use_selected()
        elif sid == "b-del":
            self._delete_selected()
        elif sid == "b-act-search":
            self._search_owned()

    @on(Input.Submitted, "#in-aid")
    def _submit(self):
        self.query_one("#b-act-go", Button).press()

    @work(thread=True, exclusive=True, group="activate")
    def _activate(self, appid, want):
        started = time.monotonic()
        r = activation.activate(appid, want=want)
        self.app.call_from_thread(self._activated, appid, r, time.monotonic() - started)

    def _activated(self, appid, r, took):
        self._draw_tickets(keep_message=True)
        made_tickets = r["tickets"]
        if r["error"] or not made_tickets:
            why = str(r["error"] or "no tickets came back")
            self.set_out(f"[#ff7a8a]no tickets for {appid}: {why}[/]")
            self.app.tell(f"ticket for {appid} failed", why[:200], "error", took=took)
            self.app.push_screen(
                ModalInfo(
                    f"{why}\n\nmethod: {r['method'] or 'none'}\nnothing was written", f"tickets for {appid} failed"
                )
            )
            return
        lines = []
        for t in made_tickets:
            lines += [
                t.filename,
                f"  {'encrypted ticket' if t.encrypted else 'normal ownership ticket'}, {t.size} bytes",
                f"  steamId {t.steam_id}",
                f"  in {t.path}",
                "",
            ]
        lines += [
            f"made with the {r['method']} method in {took:.0f}s",
            "copied to the clipboard" if r["copied"] else "not copied (Copy on the Use tab does it)",
        ]
        if r.get("config_changes"):
            lines.append("config updated for this account: " + ", ".join(r["config_changes"]))
            if r.get("denuvo"):
                lines.append("  DenuvoGames: it only unlocks on the account that made the ticket")
            if "FakeOffline" in r["config_changes"]:
                lines.append("  FakeOffline: steam looks offline for it, so the ownership check can't pop up")
        if r.get("note"):
            lines += ["", f"[#9db0e0]{r['note']}[/]"]
        want = r.get("want", "both")
        enc_missing = f"encryptedTicket_{appid}.yaml" in (r.get("missing") or [])
        if want != "normal" and enc_missing:
            lines += [
                "",
                "[b #ffb454]the encrypted ticket didn't land[/]",
                (
                    "SLSsteam only saves it while the game itself is running and asking for one. "
                    "if this game uses an encrypted ticket, launch it once through paws / SLSsteam "
                    "(it's already in your config) and the file will show up in the Use tab."
                ),
            ]
            self.set_out(
                f"[#ffb454]{appid}: ownership ticket done, encrypted ticket missing[/] - run the game once and it appears"
            )
            self.app.tell(
                f"{appid} ready (encrypted missing)",
                "SLSsteam only writes the encrypted ticket while the game runs and asks for it",
                "error",
                took=took,
            )
        else:
            self.set_out(f"tickets for {appid} ready: {', '.join(t.base for t in made_tickets)}")
            self.app.tell(f"tickets for {appid} ready", "copied to the clipboard" if r["copied"] else "", took=took)
        self.app.push_screen(
            ModalInfo("\n".join(lines), f"tickets for {appid} ready", copy=tickets.to_clipboard_text(made_tickets[0]))
        )

    def _use_selected(self):
        tk = self._selected()
        if tk is None:
            return
        try:
            activation.ensure_subscribed(tk.appid)
        except Exception as e:
            self.set_out(f"[#ff7a8a]couldn't set {tk.appid} up: {e}[/]")
            return
        self.set_out(
            f"{tk.filename} is in the cache and {tk.appid} is in your config: SLSsteam loads the ticket when the game starts"
        )
        self.app.tell(f"{tk.appid} ready to use", tk.filename)

    def _share_selected(self):
        """everything there is for this game, in one code: never a "which ticket" question"""
        tk = self._selected()
        if tk is None:
            return
        self._show_share(tk.appid, None)

    def _show_share(self, appid, only):
        try:
            code = share_mod.make_code(appid, only)
        except (ValueError, OSError) as e:
            self.set_out(f"[#ff7a8a]{e}[/]")
            return
        body = share_mod.read_code(code)
        count = len(body["tickets"])
        kind = "both tickets" if count > 1 else ("encrypted" if body["tickets"][0]["encrypted"] else "normal") + " ticket"
        copied = clipboard.copy(code)
        details = share_mod.describe(appid, body["tickets"])
        self.app.push_screen(ModalInfo(f"{details}\n\n{code}", title=f"Share {appid}: {kind}", copy=code))
        self.set_out(
            f"{'copied' if copied else 'copy failed, use the popup'}: {kind}, {len(code)} chars. "
            "they paste it into paws. anyone holding it can use these tickets"
        )

    def _receive_code(self, text: str | None):
        """paste a paws. code: tickets into the cache, the game into the config, everything shown with a copy"""
        if not text:
            return
        try:
            saved = share_mod.take_code(text, add_game=True)
        except Exception as error:  # the screen stays usable whatever the code or the config does
            self.set_out(f"[#ff7a8a]{error}[/]")
            return
        self._draw_tickets(keep_message=True)
        appid = saved[0].appid if saved else ""
        uid = next((t.steam_id for t in saved if t.steam_id), "?")
        kinds = ", ".join("encrypted app ticket" if t.encrypted else "ownership ticket" for t in saved) or "none"
        try:
            ini = tickets.user_ini_text(appid)
        except ValueError:
            ini = None
        body = (
            f"appid   {appid}\nuid     {uid}\ntickets {kinds}\n\n"
            + (f"configs.user.ini:\n{ini}" if ini else "no encrypted ticket, so there's no configs.user.ini to give")
        )
        self.app.push_screen(ModalInfo(body, title=f"Received {appid}", copy=ini))
        self.set_out(f"[#5ff0a0]received[/] {appid}: uid {uid}, {kinds}")

    def _take_pressed(self):
        self.app.push_screen(ModalPaste("paste the code someone sent you (paws....)", "Take shared tickets"), self._take)

    def _take(self, text):
        if text:
            self.app.run_worker(lambda: self.app.take_ticket_code(text), thread=True, group="take-ticket")

    def _import_pressed(self):
        self.app.push_screen(
            ModalPaste(
                "paste the ticket file text here (steamId + ticket or encryptedTicket), then Import", "Paste a ticket"
            ),
            self._got_yaml,
        )

    @staticmethod
    def looks_like_ticket(text: str) -> bool:
        return "steamId:" in text and ("ticket:" in text or "encryptedTicket:" in text) and len(text) < 64 * 1024

    def take_pasted(self, text: str) -> bool:
        if not self.looks_like_ticket(text):
            return False
        self._got_yaml(text)
        return True

    def _got_yaml(self, text):
        if not text or not text.strip():
            return
        appid = self.query_one("#in-aid", Input).value.strip()
        if appid.isdigit():
            self._save_yaml(appid, text)
            return
        self._yaml_waiting = text
        self.app.push_screen(ModalInput("Which AppId is this ticket for? (e.g. 480)", "AppId"), self._got_appid)

    def _got_appid(self, appid):
        if appid and appid.strip().isdigit():
            self._save_yaml(appid.strip(), self._yaml_waiting)
        elif appid:
            self.set_out("[#ff7a8a]the AppId is just numbers[/]")

    def _save_yaml(self, appid, text):
        try:
            tk = tickets.save_ticket(appid, text.strip())
        except ValueError as e:
            self.set_out(f"[#ff7a8a]{e}[/]")
            self.app.tell("that isn't a ticket", str(e)[:160], "error")
            return
        self.set_out(f"imported {tk.filename}")
        self.app.tell(f"imported {tk.filename}")
        self._draw_tickets(keep_message=True)
        self.action_tab("use")

    def _copy_selected(self):
        tk = self._selected()
        if tk is not None:
            ok = clipboard.copy(tickets.to_clipboard_text(tk))
            self.set_out(f"{'copied' if ok else 'copy failed'}: {tk.filename}")

    def _copy_field(self, what: str):
        """one value at a time: steam id, encrypted app ticket, ownership ticket"""
        tk = self._selected()
        if tk is None:
            return
        if what == "steamid":
            value, label = tk.steam_id, "steam id"
        else:
            want_encrypted = what == "encrypted"
            found = next((t for t in tickets.for_app(tk.appid) if t.encrypted == want_encrypted), None)
            if found is None:
                kind = "encrypted app ticket" if want_encrypted else "ownership ticket"
                self.set_out(f"[#ffd75f]no {kind} cached for {tk.appid}[/]")
                return
            value, label = found.payload, ("encrypted app ticket" if want_encrypted else "ownership ticket")
        ok = clipboard.copy(value)
        self.set_out(f"{'copied' if ok else 'copy failed'}: {tk.appid} {label} ({len(value)} chars)")

    def _copy_ini(self):
        tk = self._selected()
        if tk is None:
            return
        try:
            text = tickets.user_ini_text(tk.appid)
        except ValueError as error:
            self.set_out(f"[#ff7a8a]{error}[/]")
            return
        ok = clipboard.copy(text)
        self.set_out(
            f"{'copied' if ok else 'copy failed'}: configs.user.ini for {tk.appid} "
            f"(GBE / GSE style, the encrypted ticket)"
        )

    def _export_zip(self):
        from pathlib import Path

        tk = self._selected()
        if tk is None:
            return
        dest = Path.home() / "Downloads"
        if not dest.is_dir():
            dest = Path.home()
        try:
            path = tickets.export_zip(tk.appid, dest)
        except (ValueError, OSError) as error:
            self.set_out(f"[#ff7a8a]{error}[/]")
            return
        self.set_out(f"wrote {path}: drop it back on paws to put both tickets in the cache")

    def _pack_selected(self):
        tk = self._selected()
        if tk is None:
            return
        self._pack_appid = tk.appid
        self.app.push_screen(
            ModalInput("passphrase to lock this backup with (you'll need it to restore)", "Backup pair", password=True),
            self._pack_with_passphrase,
        )

    def _pack_with_passphrase(self, pw):
        if not pw:
            return
        try:
            s = encode_mod.pack_tickets(self._pack_appid, pw)
        except ValueError as e:
            self.set_out(f"[#ff7a8a]{e}[/]")
            return
        ok = clipboard.copy(s)
        self.app.push_screen(ModalInfo(s, title=f"{self._pack_appid}: your backup string (passphrase-locked)"))
        self.set_out(
            f"{'copied' if ok else 'copy failed'} paws1e string for {self._pack_appid} ({len(s)} chars) - keep the passphrase"
        )

    def _restore_tickets(self, text):
        if not text:
            return
        self._restore_data = text.strip()
        self.app.push_screen(
            ModalInput("passphrase for this backup", "Restore pair", password=True), self._restore_with_passphrase
        )

    def _restore_with_passphrase(self, pw):
        if not pw:
            return
        try:
            saved = encode_mod.restore(self._restore_data, pw)
        except ValueError as e:
            self.set_out(f"[#ff7a8a]{e}[/]")
            return
        self.set_out("restored " + ", ".join(t.filename for t in saved))
        self._draw_tickets(keep_message=True)

    def _detail_selected(self):
        tk = self._selected()
        if tk is None:
            return
        try:
            text = encode_mod.detail_text(tk.appid)
        except ValueError as e:
            self.set_out(f"[#ff7a8a]{e}[/]")
            return
        self.app.push_screen(ModalInfo(text, title=f"{tk.appid}: both tickets (yours)"))

    def _delete_selected(self):
        tk = self._selected()
        if tk is None:
            return
        self.app.push_screen(
            Confirm(f"Delete {tk.filename} from the cache?\n(a backup copy is kept)", dangerous=True),
            lambda yes, tk=tk: self._do_delete(tk) if yes else None,
        )

    def _do_delete(self, tk):
        from ...util.backup import backup_file

        try:
            if tk.path is not None:
                backup_file(tk.path)
            tickets.delete_ticket(tk)
        except OSError as e:
            self.set_out(f"[#ff7a8a]couldn't delete: {e}[/]")
            return
        self._draw_tickets(keep_message=True)
        self.set_out(f"deleted {tk.filename}")

    def action_pop(self):
        self.app.pop_screen()
