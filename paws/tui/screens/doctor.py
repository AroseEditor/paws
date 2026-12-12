from __future__ import annotations

import time

from rich.markup import escape
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Static

from ... import repair
from ..widgets.modals import Confirm
from ..widgets.header import AppHeader
from ..widgets.jobbar import JobBar


SEV = {
    "error": ("FAIL", "#ff7a8a"),
    "warn": ("WARN", "#ffd75f"),
    "ok": ("OK", "#5ff0a0"),
    "info": ("··", "#7f8db5"),
}


class DoctorScreen(Screen):
    DEFAULT_CLASSES = "page"

    BINDINGS = [("escape", "pop", "back"), ("backspace", "pop", "back")]

    def compose(self) -> ComposeResult:
        yield AppHeader("Status / Doctor", id="hdr")
        with VerticalScroll(id="doctor-scroll"):
            yield Static("", id="doctor-body")
        yield JobBar(id="job")
        with Horizontal():
            yield Button("Re-run", id="btn-redoc")
            yield Button("Repair...", id="btn-repair")
            yield Button("Reset config", id="btn-reset", variant="error")
            yield Button("Clear tickets", id="btn-clear", variant="error")
            yield Button("Back", id="btn-back")

    def on_mount(self):
        self._draw()
        self.set_interval(0.25, self._draw)

    @on(Button.Pressed, "#btn-redoc")
    def _rerun(self):
        self.run_checks()

    @on(Button.Pressed, "#btn-repair")
    def _repair(self):
        from .repair import RepairScreen

        self.app.push_screen(RepairScreen())

    @on(Button.Pressed, "#btn-reset")
    def _reset(self):
        self.app.push_screen(
            Confirm(
                "Replace config.yaml with the latest one SLSsteam ships?\nyour games and settings in it go away, "
                "the old file is kept in the backups.",
                "Reset config",
                dangerous=True,
            ),
            lambda yes: self._do(repair.reset_config) if yes else None,
        )

    @on(Button.Pressed, "#btn-clear")
    def _clear(self):
        self.app.push_screen(
            Confirm("Delete every cached ticket?\ncopies are kept in the backups.", "Clear tickets", dangerous=True),
            lambda yes: self._do(repair.clear_tickets) if yes else None,
        )

    def _do(self, action):
        self.app.run_job("fixing", lambda progress: action(), self._did)

    def _did(self, message):
        self.app.tell(str(message), "", "error" if isinstance(message, Exception) else "information")
        if self.is_attached:
            self.run_checks()

    @on(Button.Pressed, "#btn-back")
    def _back(self):
        self.action_pop()

    def run_checks(self):
        self.app.run_doctor()
        self._drawn = -1

    _drawn = -1

    def _draw(self):
        """shows whatever the app already knows, so opening this page does no checking of its own"""
        report = self.app.doctor_report
        busy = self.app.doctor_busy
        count = len(report.checks) if report else 0
        if (count, busy) == self._drawn:
            return
        self._drawn = (count, busy)
        lines = []
        if report and report.checks:
            groups: dict[str, list] = {}
            for check in report.checks:
                groups.setdefault(check.severity if check.severity in SEV else "info", []).append(check)
            bits = []
            for sev, word in (("error", "problem(s)"), ("warn", "warning(s)"), ("ok", "ok")):
                if groups.get(sev):
                    bits.append(f"[b {SEV[sev][1]}]{len(groups[sev])} {word}[/]")
            if bits:
                lines += [" · ".join(bits), ""]
            for sev in ("error", "warn", "ok", "info"):
                rows = groups.get(sev, [])
                if not rows:
                    continue
                lines += [self._row(check) for check in rows]
                lines.append("")
        if busy:
            lines.append("[#d5deff]checking...[/]")
        elif self.app.doctor_at:
            lines.append(
                f"[#7f8db5]checked {time.strftime('%H:%M:%S', time.localtime(self.app.doctor_at))} · Re-run checks again[/]"
            )
        self.query_one("#doctor-body", Static).update("\n".join(lines).rstrip())

    @classmethod
    def _row(cls, check):
        from ...helpful import explain

        mark, colour = SEV.get(check.severity, SEV["info"])
        detail = escape(check.detail)
        detail = f"[#9aa5c4]{detail}[/]" if check.severity in ("ok", "info") else f"[#e6ecff]{detail}[/]"
        hint = explain(check.detail) if check.severity in ("warn", "error") else None
        row = f"[b {colour}]{mark:<4}[/] [b]{escape(check.label)}[/b]  {detail}"
        return row + (f"\n     [#7f8db5]→ {escape(hint)}[/]" if hint else "")

    def action_pop(self):
        self.app.pop_screen()
