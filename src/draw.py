"""Draws into character cells and sends only the cells that changed. The background stays the terminal's own."""
from __future__ import annotations

import os
import sys
import unicodedata
from functools import lru_cache

BLANK = (" ", "")
TRUECOLOR = os.environ.get("COLORTERM", "") in ("truecolor", "24bit") or sys.platform == "win32"      # Always works from Windows 10 on


def ink(hexa: str) -> str:
    """A text color style. Styles are plain SGR numbers, so they can be joined, as in "1;" + ink(...)."""
    r, g, b = bytes.fromhex(hexa)
    if TRUECOLOR:
        return f"38;2;{r};{g};{b}"
    if max(r, g, b) - min(r, g, b) < 12:
        return f"38;5;{232 + max(0, min(23, (r - 8) // 10))}"
    level = lambda v: 0 if v < 48 else 1 if v < 115 else (v - 35) // 40
    return f"38;5;{16 + 36 * level(r) + 6 * level(g) + level(b)}"


ACCENT, GRAY, FAINT, WATER, LEAF = map(ink, ("E07A55", "8E979F", "59626B", "5F8199", "46574F"))
ICE, FROZEN, LAMP = map(ink, ("A9CBD6", "7B9AAA", "F2D48F"))      # Ice, the fish inside it, an orphan's lantern
SHELL, SAND, GRAIN, SPARK = map(ink, ("8FA58F", "5E5A50", "B09A76", "B3A2D6"))      # Turtle, sand, drifting sand, sparkle
PAST = tuple(map(ink, ("35454F", "415763", "4F6C7F")))       # The older the surface, the fainter
STOPS = ((0.0, "7E92A5"), (0.45, "B4BAB8"), (0.75, "E2B48A"), (1.0, "E07A55"))


@lru_cache(maxsize=64)
def _heat(step: int) -> str:
    at = step / 24
    for (a, low), (b, high) in zip(STOPS, STOPS[1:]):
        if at <= b:
            t = (at - a) / (b - a)
            return ink("".join(f"{round(p + (q - p) * t):02x}" for p, q in zip(bytes.fromhex(low), bytes.fromhex(high))))
    return ACCENT


def heat(cpu: float) -> str:
    """From blue-gray to coral as CPU use grows."""
    return _heat(round(min(1.0, (cpu / 100) ** 0.5) * 24))


@lru_cache(maxsize=256)
def pale(style: str) -> str:
    """The color of light parts such as the belly. Darker colors are lightened only a little. A selected fish is white, so there it goes slightly darker instead."""
    if not style:
        return ink("B4BBC4")
    code = [int(n) for n in style.split(";")]
    if code[1] == 2:
        rgb = code[2:5]
    elif code[2] >= 232:
        rgb = [8 + 10 * (code[2] - 232)] * 3
    else:
        rgb = [55 + 40 * v if v else 0 for v in ((code[2] - 16) // 36, (code[2] - 16) // 6 % 6, (code[2] - 16) % 6)]
    t = 0.42 * min(1.0, (rgb[0] * 0.3 + rgb[1] * 0.6 + rgb[2] * 0.1) / 140) ** 1.6
    return ink("".join(f"{round(a + (b - a) * t):02x}" for a, b in zip(rgb, (0xF1, 0xEA, 0xDB))))


@lru_cache(maxsize=8192)
def char_width(c: str) -> int:
    if 0x1CC00 <= ord(c) <= 0x1CEBF or 0x1FB00 <= ord(c) <= 0x1FBFF:      # Solid dots. Older Pythons wrongly take them for two cells wide
        return 1
    if unicodedata.combining(c) or unicodedata.category(c) in ("Cf", "Mn", "Me"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in "WF" else 1


@lru_cache(maxsize=4096)
def width(text: str) -> int:
    return sum(map(char_width, text))


def fit(text: str, room: int) -> str:
    """Shortens with … when wider than room cells."""
    if width(text) <= room:
        return text
    out, used = "", 0
    for c in text:
        if used + char_width(c) > room - 1:
            break
        out += c
        used += char_width(c)
    return out + "…" if room > 0 else ""


class Canvas:
    def __init__(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        self.cells: list[list[tuple[str, str]]] = [[BLANK] * cols for _ in range(rows)]

    def clear(self, y: int) -> None:
        """Empty a whole row. Much cheaper than writing spaces one by one."""
        if 0 <= y < self.rows:
            self.cells[y] = [BLANK] * self.cols

    def write(self, x: int, y: int, text: str, style: str = "") -> None:
        """The second cell of a wide character is an empty string. Half-covered characters are erased."""
        if not 0 <= y < self.rows:
            return
        row = self.cells[y]
        for c in text:
            w = char_width(c)
            if w == 0:
                continue
            if x >= 0 and x + w <= self.cols:
                if row[x][0] == "":
                    row[x - 1] = BLANK
                if x + w < self.cols and row[x + w][0] == "":
                    row[x + w] = BLANK
                row[x] = (c, style)
                if w == 2:
                    row[x + 1] = ("", style)
            x += w


def still(canvas: Canvas, first: int, last: int) -> str:
    """The rows from first up to last as plain text. It never moves the cursor, so it can be pasted anywhere."""
    lines = []
    for row in canvas.cells[first:last]:
        out, style = [], ""
        for c, want in row:
            if want != style and (c.strip() or "48;" in style):  # Blank cells need no color
                out.append(f"\x1b[0;{want}m" if want else "\x1b[0m")
                style = want
            out.append(c)
        lines.append("".join(out).rstrip() + ("\x1b[0m" if style else ""))
    return "\n".join(lines)


class Painter:
    """Sends only the cells that differ from the last screen."""

    def __init__(self) -> None:
        self.last: list[list] = []

    def frame(self, canvas: Canvas) -> str:
        out = []
        if len(self.last) != canvas.rows or (canvas.rows and len(self.last[0]) != canvas.cols):
            self.last = [[BLANK] * canvas.cols for _ in range(canvas.rows)]
            out.append("\x1b[0m\x1b[2J")
        style = ""
        for y, new in enumerate(canvas.cells):
            old = self.last[y]
            if new == old:
                continue
            at = -1                                   # The cell the cursor is on
            for x in [i for i, (a, b) in enumerate(zip(new, old)) if a != b]:
                c, want = new[x]
                if c == "":
                    continue
                if at != x:
                    out.append(f"\x1b[{y + 1};{x + 1}H")
                if want != style:
                    out.append(f"\x1b[0;{want}m" if want else "\x1b[0m")
                    style = want
                out.append(c)
                at = x + char_width(c)
            self.last[y] = new
        if not out:
            return ""
        return "\x1b[?2026h" + "".join(out) + "\x1b[0m\x1b[?2026l"
