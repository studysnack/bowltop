"""Things that sit on the floor only at certain times of year. Decided by the date alone."""
from __future__ import annotations

from functools import lru_cache

from . import dots
from .draw import ACCENT, LAMP, ink
from .fish import grid

PINE, WOOD, RED, ROSE, LEAFY = map(ink, ("5F8A6B", "8A7258", "D2694F", "E7A08C", "6E8F5E"))

# A character cell (2 by 4 dots) holds at most two colors. Small features (lights, eyes) get their own color only in fully filled cells
THINGS = {
    "나무": (["......**......", "......**......", ".....####.....", "....######....",
             "....##aa##....", "...###aa###...", "..##########..", "....######....",
             "...##bb####...", "..###bb#####..", ".############.", "...########...",
             "..######cc##..", ".#######cc###.", "##############", "##############",
             "......ww......", "......ww......", "......ww......", "......ww......"],
            {"#": PINE, "*": LAMP, "w": WOOD}),
    "호박": (["......ll....", "......ll....", ".....ll.....", ".....ll.....",
             "..oooooooo..", ".oooooooooo.", "oooooooooooo", "ooaaooooaaoo",
             "ooaaooooaaoo", "oooooooooooo", "oooaaaaaaooo", ".oooooooooo."],
            {"o": ink("D08A4E"), "l": LEAFY, "a": LAMP}),
    "복주머니": (["..rr..rr..", "..rrrrrr..", "...rrrr...", "...rrrr...",
               "..rryyrr..", ".rrrrrrrr.", "rrrryyrrrr", "rrryyyyrrr",
               "rrryyyyrrr", "rrrryyrrrr", "rrrrrrrrrr", ".rrrrrrrr."],
              {"r": RED, "y": LAMP}),
}
BULBS = {"a": (ACCENT, LAMP), "b": (LAMP, ROSE), "c": (ROSE, ACCENT)}      # Lights on the tree. They slowly take turns
SMALL = "abcy"                                                             # What goes on top of the main color


BOXES = (RED, LAMP), (ink("6F8FB8"), ink("DCE3EC")), (LAMP, RED), (ink("DCE3EC"), RED), (PINE, LAMP)       # Box, ribbon


@dots.redraw
@lru_cache(maxsize=32)
def box(kind: int, big: bool, x: int, y: int) -> list[tuple]:
    """A gift box in the same form as layers. (x, y) is a character cell, and y is the bottom row."""
    paper, ribbon = BOXES[kind % len(BOXES)]
    wide, tall = (4, 2) if big else (2, 1)
    out, knot = [], 2 * x + wide
    for i in range(wide):
        for j in range(tall):
            whole = [(2 * (x + i) + a, dots.TALL * (y - j) + b) for a in (0, 1) for b in range(dots.TALL)]
            tied = [(px, py) for px, py in whole if px in (knot - 1, knot)]
            out.append((grid(whole), paper, {(a, b): bits for a, b, bits in grid(tied)}, ribbon if tied else ""))
    low = dots.TALL * (y - tall + 1) - 1
    out.append((grid([(knot - 2, low - 1), (knot + 1, low - 1), (knot - 1, low), (knot, low)]), ribbon, {}, ""))
    return out


SHELLS = ROSE, ink("B9A7CF"), ink("D9CDB8")
SMALL_SHELL = ["..####..", ".######.", "########", "#......#", "########", ".######."]
CLAM = ["....######....", "..##########..", ".############.", ".##........##.",
        "......pp......", "##....pp....##", "##############", ".############."]


@dots.redraw
@lru_cache(maxsize=32)
def shell(kind: int, big: bool, x: int, y: int) -> list[tuple]:
    """A shell in the same form as box. The big one holds a pearl."""
    rows = CLAM if big else SMALL_SHELL
    top = dots.TALL * (y + 1) - len(rows)
    spots = lambda want: grid([(2 * x + i, top + j) for j, row in enumerate(rows) for i, c in enumerate(row) if c in want])
    return [(spots("#p"), ink("C48A80") if big else SHELLS[kind % len(SHELLS)], {(i, j): bits for i, j, bits in spots("p")}, ink("F4EFE6") if big else "")]


def season(month: int, day: int) -> str:
    return "나무" if month == 12 and 15 <= day <= 27 else "복주머니" if (month, day) == (12, 31) or month == 1 and day <= 3 else "호박" if month == 10 and day >= 25 else ""


def layers(name: str, x: int, low: int, beat: int) -> list[tuple]:
    return _layers(name, x // 2 * 2, low, beat // 9 % 2)


@dots.redraw
@lru_cache(maxsize=8)
def _layers(name: str, x: int, low: int, lit: int) -> list[tuple]:
    """A picture standing on the floor (low), as [(cells, color, small features among them, their color)]."""
    rows, inks = THINGS[name]
    y = (low - len(rows)) // dots.TALL * dots.TALL
    cells: dict[tuple[int, int], dict[str, list]] = {}
    for j, row in enumerate(rows):
        for i, c in enumerate(row):
            if c != ".":
                cells.setdefault(((x + i) // 2, (y + j) // dots.TALL), {}).setdefault(c, []).append((x + i, y + j))
    out = []
    for at, found in cells.items():
        base = next((c for c in found if c not in SMALL), next(iter(found)))
        dot = next((c for c in found if c != base), "")
        color = lambda c: BULBS[c][(lit + ord(c)) % 2] if name == "나무" and c in BULBS else inks[c]
        soft = {(i, j): bits for i, j, bits in grid(found.get(dot, ()))}
        out.append((grid(sum(found.values(), [])), color(base), soft, color(dot) if dot else ""))
    return out
