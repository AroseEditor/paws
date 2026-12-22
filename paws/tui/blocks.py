"""half-block pictures: one cell holds two pixels, ▀ painted foreground (the upper half) over
background (the lower half).

the fallback every terminal can draw, and the only picture most windows terminals get when sixel
isn't there. truecolor when the terminal has it, otherwise the nearest colour from the xterm-256
palette (or the 16 classic ones), matched perceptually instead of truncating each channel.
"""

from __future__ import annotations

from ..windows import console

RGB = tuple[int, int, int]
UPPER = "▀"
LOWER = "▄"

_CUBE = (0, 95, 135, 175, 215, 255)

# xterm's 256: the 16 classic colours, a 6x6x6 cube, then 24 greys
PALETTE_256: tuple[RGB, ...] = (
    (0, 0, 0),
    (128, 0, 0),
    (0, 128, 0),
    (128, 128, 0),
    (0, 0, 128),
    (128, 0, 128),
    (0, 128, 128),
    (192, 192, 192),
    (128, 128, 128),
    (255, 0, 0),
    (0, 255, 0),
    (255, 255, 0),
    (0, 0, 255),
    (255, 0, 255),
    (0, 255, 255),
    (255, 255, 255),
    *((r, g, b) for r in _CUBE for g in _CUBE for b in _CUBE),
    *((8 + 10 * i,) * 3 for i in range(24)),
)
SYSTEM_16 = PALETTE_256[:16]


def _distance(a: RGB, b: RGB) -> int:
    """redmean: a cheap perceptual distance, far better than plain rgb distance for picking colours"""
    r, g, bl = a
    pr, pg, pb = b
    dr, dg, db = r - pr, g - pg, bl - pb
    rm = (r + pr) >> 1
    return (((512 + rm) * dr * dr) >> 8) + 4 * dg * dg + (((767 - rm) * db * db) >> 8)


def nearest(colour: RGB, palette: tuple[RGB, ...] = PALETTE_256, start: int = 16) -> int:
    """the index in palette closest to colour. it starts at 16 by default: the first 16 entries are
    whatever the operator's terminal theme made them, so an exact match there can render as the
    wrong colour. pass start=0 when the 16 classic colours are all there is"""
    best, best_d = start, None
    for i in range(start, len(palette)):
        d = _distance(colour, palette[i])
        if best_d is None or d < best_d:
            best, best_d = i, d
    return best


def _over(pixel, base: RGB) -> RGB | None:
    """an rgba pixel flattened onto base, or None when it's fully transparent (the terminal shows)"""
    r, g, b, a = pixel
    if a == 0:
        return None
    if a == 255:
        return (r, g, b)
    k = a / 255
    return (round(r * k + base[0] * (1 - k)), round(g * k + base[1] * (1 - k)), round(b * k + base[2] * (1 - k)))


def cells(image, width: int | None = None, base: RGB = (0, 0, 0)) -> list[list[tuple]]:
    """one (top, bottom) pair per cell, each half the average of the pixels it covers, or None for a
    half that is fully transparent. the image is scaled to width columns with square pixels kept
    square: a cell is twice as tall as it is wide, so a cell is two pixel rows (one per half)"""
    from PIL import Image

    image = image.convert("RGBA")
    if image.width < 1 or image.height < 1:
        return []
    width = max(1, int(width or image.width))
    rows = max(1, round(image.height / image.width * width * 0.5))
    if (width, rows * 2) != image.size:
        # down: BOX is the true area average, so each half really is its pixels' average.
        # up: LANCZOS keeps edges smooth instead of doubling.
        image = image.resize((width, rows * 2), Image.BOX if width < image.width else Image.LANCZOS)
    px = image.load()
    out = []
    for y in range(rows):
        row = []
        for x in range(width):
            top, bottom = _over(px[x, y * 2], base), _over(px[x, y * 2 + 1], base)
            row.append((top, bottom) if top or bottom else None)
        out.append(row)
    return out


def _styled(top: RGB | None, bottom: RGB | None, mode: str) -> str:
    def paint(rgb: RGB) -> str:
        if mode == "24-bit":
            return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
        if mode == "256":
            return f"color({nearest(rgb)})"
        return f"color({nearest(rgb, SYSTEM_16, 0)})"

    if top is not None and bottom is not None:
        return f"[{paint(top)} on {paint(bottom)}]{UPPER}[/]"
    if top is not None:  # the lower half stays the terminal's background
        return f"[{paint(top)}]{UPPER}[/]"
    return f"[{paint(bottom)}]{LOWER}[/]"  # type: ignore[arg-type]


def markup(rows: list[list[tuple]], mode: str = "24-bit") -> list[str]:
    """rich markup, one string per row. no trailing spaces and no blank rows at the bottom"""
    out = []
    for row in rows:
        last = max((i for i, cell in enumerate(row) if cell is not None), default=-1)
        out.append("".join(" " if cell is None else _styled(cell[0], cell[1], mode) for cell in row[: last + 1]))
    while out and not out[-1].strip():
        out.pop()
    return out


def colour_mode(env=None) -> str:
    """truecolor, 256 or 16, from the same environment read the rest of the ui uses"""
    return console.colour_depth(env)


def render(image, width: int | None = None, mode: str | None = None) -> list[str]:
    """the picture as markup rows: half-blocks, in the best colour the terminal can show"""
    return markup(cells(image, width), mode or colour_mode())
