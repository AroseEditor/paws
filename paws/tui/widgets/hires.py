from __future__ import annotations

import collections
import logging
import os
import sys

from ... import settings

Image = None
CELL = (10, 20)
_GRAPHICS = False
_TGP = False

_WIN_READ_BUF: collections.deque = collections.deque()


def _probe_wanted() -> bool:
    """windows: the terminal probe writes escape queries at the console to find cell size and
    graphics support, and a terminal that doesn't answer them just stalls the start. block pictures
    need none of it, so only probe when the ladder found a protocol textual_image can draw (kitty or
    sixel - it has no iTerm2 renderer, so iTerm2 terminals get blocks)"""
    if sys.__stdout__ is None or not sys.__stdout__.isatty():
        return False
    if sys.platform == "win32":
        from ...windows import console

        able = console.protocols()
        return "sixel" in able or "kitty" in able
    return True


def _windows_safe_read(fd, length, timeout=None):
    """textual_image's own windows reader waits on the raw console handle and then does an untimed
    os.read() - the handle wakes on ANY queued input record (a resize, a focus change), not just the
    reply it's waiting for, so that second read can block for real with nothing bounding it. reuse our
    own already-bounded console reader instead, which drains and puts back whatever isn't the reply"""
    from ...windows import console

    if not _WIN_READ_BUF:
        text = console._read_console_reply(timeout if timeout is not None else 0.7)
        if not text:
            raise TimeoutError("timeout waiting for the terminal's reply")
        _WIN_READ_BUF.extend(text)
    out = []
    while _WIN_READ_BUF and len(out) < length:
        out.append(_WIN_READ_BUF.popleft())
    return "".join(out)


def _patch_windows_probe():
    import textual_image._terminal as _probe

    if getattr(_probe, "_paws_patched", False):
        return
    _probe.read = _windows_safe_read
    _probe._paws_patched = True


if _probe_wanted():
    try:
        logging.getLogger("textual_image").setLevel(logging.CRITICAL)
        if sys.platform == "win32":
            _patch_windows_probe()
        import textual_image._terminal as _probe

        _probe._PROBE_TIMEOUT = 0.7
        from textual_image._terminal import get_cell_size
        from textual_image.renderable import Image as _Renderable
        from textual_image.renderable import SixelImage, TGPImage
        from textual_image.widget import Image as _Widget

        if _Renderable in (TGPImage, SixelImage):
            _GRAPHICS = True
            _TGP = _Renderable is TGPImage
            Image = _Widget
            size = get_cell_size()
            CELL = (max(1, int(size.width)), max(1, int(size.height)))
    except Exception:
        Image = None
        _GRAPHICS = False


def _fix_cleanup() -> None:
    """textual_image frees a picture with `a=d,I=<id>`. with no d= that means "delete everything visible", and I isn't
    even the id key, so swapping one small picture wiped the wallpaper off the screen until it was next placed"""
    try:
        from textual_image.renderable import tgp
    except Exception:
        return

    def cleanup(self):
        if self.terminal_image_id:
            tgp._send_tgp_message(a="d", d="I", i=self.terminal_image_id, q=2)
            self.terminal_image_id = None

    tgp.Image.cleanup = cleanup


_fix_cleanup()


def measure() -> tuple[float, float] | None:
    try:
        import fcntl
        import struct
        import termios

        rows, cols, xpix, ypix = struct.unpack(
            "HHHH", fcntl.ioctl(sys.__stdout__.fileno(), termios.TIOCGWINSZ, b"\0" * 8)
        )
        if rows and cols and xpix and ypix:
            return xpix / cols, ypix / rows
    except Exception:
        pass
    if sys.platform == "win32":
        from ...windows import console

        cell = console.cell_size()
        if cell:
            return float(cell[0]), float(cell[1])
    return None


def cell() -> tuple[float, float]:
    global CELL
    live = measure()
    if live is None:
        return float(CELL[0]), float(CELL[1])
    CELL = (max(1, round(live[0])), max(1, round(live[1])))
    _sync_probe(CELL)
    return live


def _sync_probe(size: tuple[int, int]) -> None:
    # textual_image probes the terminal's cell size once at startup and caches it forever
    # (textual_image._terminal.probe_terminal). if the real cell size changes later - a kitty
    # zoom, say - our own live measurement and its stale cache disagree on how many pixels a
    # cell holds, and images it sends get scaled against the wrong number. keep its cache
    # pointed at whatever we just measured.
    try:
        import textual_image._terminal as t

        caps = getattr(t.probe_terminal, "_result", None)
        if caps is not None and tuple(caps.cell_size) != size:
            t.probe_terminal._result = caps._replace(cell_size=t.CellSize(*size))
    except Exception:
        pass


def available() -> bool:
    return _GRAPHICS and Image is not None and not settings.is_minimal()


def underlay_ok() -> bool:
    if not (_GRAPHICS and _TGP):
        return False
    env = os.environ
    return bool(
        env.get("KITTY_WINDOW_ID") or env.get("GHOSTTY_RESOURCES_DIR") or env.get("TERM", "").startswith("xterm-kitty")
    )


def _stable_render(self):
    key = (self._get_styled_size(), id(self._image))
    kept = getattr(self, "_kept", None)
    if self._renderable is not None and kept is not None and kept[0] == key and kept[1] is self._renderable:
        return self._renderable
    out = type(self).render(self)
    self._kept = (key, self._renderable)
    return out


def picture(pil, **kwargs):
    import types

    widget = Image(pil, **kwargs)
    widget.backdrop_off = True
    if hasattr(widget, "_get_styled_size") and hasattr(widget, "_renderable"):
        widget.render = types.MethodType(_stable_render, widget)
    return widget
