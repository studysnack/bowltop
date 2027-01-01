"""Draws into character cells and sends only the cells that changed. The background stays the terminal's own."""
from __future__ import annotations

import os
import sys
import unicodedata
from functools import lru_cache

BLANK = (" ", "")
TRUECOLOR = os.environ.get("COLORTERM", "") in ("truecolor", "24bit") or sys.platform == "win32"      # Always works from Windows 10 on


def plain(code: list[int]) -> list[int]:
    """Red, green and blue of a color written as 2;r;g;b or as 5;n."""
    if code[0] == 2:
        return code[1:4]
    n = code[1]
    return [8 + 10 * (n - 232)] * 3 if n >= 232 else [55 + 40 * v if v else 0 for v in ((n - 16) // 36, (n - 16) // 6 % 6, (n - 16) % 6)]


def bright(rgb) -> float:
    """How bright it looks, from 0 to 1 (WCAG relative luminance)."""
    return sum(k * (v / 3294.6 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4) for k, v in zip((0.2126, 0.7152, 0.0722), rgb))


def seen(rgb) -> tuple:
    """A color as the eye tells them apart (Oklab), with the hue counted more than the brightness."""
    r, g, b = (v / 3294.6 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb)
    l, m, s = (x ** (1 / 3) for x in (0.4122 * r + 0.5363 * g + 0.0515 * b, 0.2119 * r + 0.6807 * g + 0.1074 * b, 0.0883 * r + 0.2817 * g + 0.6300 * b))
    return 0.2105 * l + 0.7936 * m - 0.0041 * s, 2 * (1.9780 * l - 2.4286 * m + 0.4506 * s), 2 * (0.0259 * l + 0.7828 * m - 0.8087 * s)


@lru_cache(maxsize=1)
def palette() -> list[tuple]:
    """The 240 colors that are the same in every terminal: number, how it is seen, how bright."""
    return [(n, seen(plain([5, n])), bright(plain([5, n]))) for n in range(16, 256)]


@lru_cache(maxsize=1024)
def nearest(rgb: tuple, most: float = 1.0) -> str:
    """The closest of the 240 that is no brighter than most."""
    want = seen(rgb)
    return f"38;5;{min((c for c in palette() if c[2] <= most), key=lambda c: sum((a - b) ** 2 for a, b in zip(c[1], want)))[0]}"


def ink(hexa: str) -> str:
    """A text color style. Styles are plain SGR numbers, so they can be joined, as in "1;" + ink(...)."""
    r, g, b = bytes.fromhex(hexa)
    if TRUECOLOR:
        return f"38;2;{r};{g};{b}"
    return nearest((r, g, b))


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


# With 256 colors, few can be read on white and the nearest is often the same brown or gray. So the text colors that mean something are paired by hand:
# GRAY, ACCENT, a little less busy, LAMP, ICE, WATER, GRAIN, SPARK, SHELL
DAY = {246: 242, 173: 130, 180: 130, 222: 94, 152: 30, 67: 24, 137: 95, 146: 97, 108: 65}
NIGHT = bright((40, 44, 52)) + 0.05         # The dark background the colors were chosen on


def daylight(rgb: list[int], art: bool) -> str:
    """A style with the same color for a light background. What was faint stays faint and what stood out stands out. Pictures keep their colors where they can be seen."""
    now, there = (bright(rgb) + 0.05) / NIGHT, 1.05 / (bright(rgb) + 0.05)
    if not art:
        want = 3.0 if now < 3 else max(4.6, min(now, 5.0))      # Even faint text has to be readable
    else:
        want = max(now, 1 / now) if now < 3 else max(there, 2.0)
    if art and rgb[0] > rgb[2] * 1.3 and now < 1.5:             # The gap under a chest's lid is a dark line on any background
        want = there
    low, high = -1.0, 1.0                                       # -1 is black, 1 is white
    for _ in range(12):
        t = (low + high) / 2
        it = [v * (1 + t) if t < 0 else v + (255 - v) * t for v in rgb]
        low, high = (low, t) if 1.05 / (bright(it) + 0.05) < want else (t, high)
    if TRUECOLOR or art:
        return ink("".join(f"{round(v):02x}" for v in it))
    return nearest(tuple(it), 1.05 / (want * 0.93) - 0.05)      # The nearest one that can still be read


@lru_cache(maxsize=4096)
def sunlit(style: str, art: bool) -> str:
    """A whole style for a light background."""
    left, out = [int(n) for n in style.split(";") if n], []
    while left:
        if left[0] in (38, 48):
            size = 5 if left[1] == 2 else 3
            color = f"38;5;{DAY[left[2]]}" if not art and left[1] == 5 and left[2] in DAY else daylight(plain(left[1:size]), art)
            out.append(color if left[0] == 38 else color.replace("38", "48", 1))
            left = left[size:]
        else:
            out.append(str(left.pop(0)))
    return ";".join(out)


def drawn(c: str) -> bool:
    """Whether a character is part of a picture or a line rather than text."""
    return "\u2500" <= c <= "\u259f" or "\u2800" <= c <= "\u28ff" or "\U0001cc00" <= c <= "\U0001cebf" or "\U0001fb00" <= c <= "\U0001fbff"


@lru_cache(maxsize=256)
def pale(style: str) -> str:
    """The color of light parts such as the belly. Darker colors are lightened only a little. A selected fish is white, so there it goes slightly darker instead."""
    if not style:
        return ink("B4BBC4")
    rgb = plain([int(n) for n in style.split(";")][1:])
    t = 0.42 * min(1.0, (rgb[0] * 0.3 + rgb[1] * 0.6 + rgb[2] * 0.1) / 140) ** 1.6
    return ink("".join(f"{round(a + (b - a) * t):02x}" for a, b in zip(rgb, (0xF1, 0xEA, 0xDB))))


@lru_cache(maxsize=8192)
def char_width(c: str) -> int:
    if 0x1CC00 <= ord(c) <= 0x1CEBF or 0x1FB00 <= ord(c) <= 0x1FBFF:      # Solid dots. Older Pythons wrongly take them for two cells wide
        return 1
    if "\u1160" <= c <= "\u11ff" or "\ud7b0" <= c <= "\ud7ff" or "\U0001f3fb" <= c <= "\U0001f3ff":      # Korean vowels and last consonants taken apart, and skin tones. They join the one before
        return 0
    if unicodedata.combining(c) or unicodedata.category(c) in ("Cc", "Cf", "Mn", "Me"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in "WF" else 1


# What to send instead where a console draws the character two cells wide, as the old Windows one does with a Korean, Japanese or Chinese font.
# The place it takes on screen stays the same, so nothing has to be laid out again
STAND_IN = {"·": "-", "…": ".", "°": "o", "•": "*", "●": "*", "○": "o", "♪": "#", "♫": "#", "→": ">", "←": "<", "↑": "^", "↓": "v", "│": "|", "─": "-", "╯": "/", "╰": "\\", "≈": "~", "×": "x", "²": "2", "❯": ">"}


@lru_cache(maxsize=1024)
def narrow(c: str, wide: frozenset, sea: bool = False) -> str:
    """The character to send, given which ones the console draws too wide. In names there may be others of the same sort (Greek, Cyrillic), and those can't be told apart from here."""
    if c in wide:                                     # In the water · is a speck, elsewhere it parts two things
        return "." if sea and c == "·" else "♫" if c == "♪" and "♫" not in wide else STAND_IN[c]
    return "?" if wide and c not in STAND_IN and len(c) == 1 and not "\u2580" <= c <= "\u259f" and unicodedata.east_asian_width(c) == "A" else c


@lru_cache(maxsize=8192)
def steady(c: str) -> bool:
    """Whether every terminal moves its cursor as far as we think after this character. For emoji, rare letters and new ones they disagree."""
    n = ord(c) if c else 0
    return (n < 0x7F or drawn(c) or c in STAND_IN or 0x3041 <= n <= 0x30FF and char_width(c) == 2 or 0x3131 <= n <= 0x318E       # Kana, single Korean letters,
            or 0x4E00 <= n <= 0x9FFF or 0xAC00 <= n <= 0xD7A3)                                     # Chinese characters, Korean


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


def fold(text: str, room: int) -> tuple[str, str]:
    """Two rows for what is wider than room, parted after a sentence if both parts fit, or else at a space."""
    if width(text) <= room:
        return text, ""
    cuts = [i for i, c in enumerate(text) if c == " " and text[:i].strip() and width(text[:i]) <= room]
    if not cuts:
        return text, ""
    whole = [i for i in cuts if text[i - 1] == "." and width(text[i + 1:]) <= room]
    at = (whole or cuts)[-1]
    return text[:at], text[at + 1:]


class Canvas:
    def __init__(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        self.cells: list[list[tuple[str, str]]] = [[BLANK] * cols for _ in range(rows)]
        self.sea = range(0)                           # The rows the aquarium fills
        self.caret: tuple | None = None               # Where one types, if anywhere

    def clear(self, y: int) -> None:
        """Empty a whole row. Much cheaper than writing spaces one by one."""
        if 0 <= y < self.rows:
            self.cells[y] = [BLANK] * self.cols

    def rest(self) -> tuple[int, int]:
        """Where to leave the hidden cursor. An input method shows the letter being put together there, and may push aside what is to the right, so it has to be an empty place."""
        if self.caret:
            return self.caret
        for y in reversed(range(self.rows)):
            end = next((x + 1 for x in reversed(range(self.cols)) if self.cells[y][x] != BLANK), 0)
            if y not in self.sea and self.cols - end > 3:
                return end + 1, y
        return max(0, self.cols - 3), max(0, self.rows - 1)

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


def still(canvas: Canvas, first: int, last: int, light: bool = False) -> str:
    """The rows from first up to last as plain text. It never moves the cursor, so it can be pasted anywhere."""
    lines = []
    for row in canvas.cells[first:last]:
        out, style = [], ""
        for c, want in row:
            want = sunlit(want, drawn(c)) if light and want else want
            if want != style and (c.strip() or "48;" in style):  # Blank cells need no color
                out.append(f"\x1b[0;{want}m" if want else "\x1b[0m")
                style = want
            out.append(c)
        lines.append("".join(out).rstrip() + ("\x1b[0m" if style else ""))
    return "\n".join(lines)


class Painter:
    """Sends only the cells that differ from the last screen."""

    def __init__(self, light: bool = False) -> None:
        self.last: list[list] = []
        self.light = light                            # The terminal's background is light
        self.wide: frozenset = frozenset()            # Characters this console draws too wide
        self.at: tuple | None = None                  # Where the cursor was left

    def tint(self, light: bool) -> None:
        """The terminal told us its background. If that changes the colors, everything is painted again."""
        if light != self.light:
            self.light, self.last = light, []

    def again(self) -> None:
        """Sends every cell next time, without clearing first: that would flash."""
        self.last = [[None] * len(row) for row in self.last]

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
            changed = [i for i, (a, b) in enumerate(zip(new, old)) if a != b]
            after = set()                             # If the terminal draws one wider than we think, what comes next has to go over it
            for x in changed:
                while x < canvas.cols and not steady(new[x][0]):
                    x += char_width(new[x][0])
                    after.add(x)
            for x in sorted(after.union(changed) - {canvas.cols}) if after else changed:
                c, want = new[x]
                if c == "":
                    continue
                if at != x:
                    out.append(f"\x1b[{y + 1};{x + 1}H")
                want = sunlit(want, drawn(c)) if self.light and want else want
                if want != style:
                    out.append(f"\x1b[0;{want}m" if want else "\x1b[0m")
                    style = want
                if not steady(c) and char_width(c) == 2:       # It may turn out narrower too, so empty both cells first
                    out.append(f"  \x1b[{y + 1};{x + 1}H")
                out.append(narrow(c, self.wide, y in canvas.sea) if self.wide else c)
                at = x + char_width(c) if steady(c) else -1      # Never trust where the cursor is after one of those
            self.last[y] = new
        rest = canvas.rest()
        if not out and rest == self.at:
            return ""
        self.at = rest
        return "\x1b[?2026h" + "".join(out) + f"\x1b[0m\x1b[{rest[1] + 1};{rest[0] + 1}H\x1b[?2026l"
