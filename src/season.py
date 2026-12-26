"""Things that sit on the floor. A treasure chest, and at certain times of year something else in its place. Decided by the date alone."""
from __future__ import annotations

from functools import lru_cache

from . import dots
from .draw import ACCENT, LAMP, ink
from .fish import grid

PINE, WOOD, RED, ROSE, LEAFY = map(ink, ("5F8A6B", "8A7258", "D2694F", "E7A08C", "6E8F5E"))
CHEST, BAND, DARK = map(ink, ("9A6B48", "C9A86A", "4A3A30"))

# A character cell (2 by 4 dots) holds at most two colors. Small features (lights, eyes) get their own color only in fully filled cells
THINGS = {
    "tree": (["......**......", "......**......", ".....####.....", "....######....",
             "....##aa##....", "...###aa###...", "..##########..", "....######....",
             "...##bb####...", "..###bb#####..", ".############.", "...########...",
             "..######cc##..", ".#######cc###.", "##############", "##############",
             "......ww......", "......ww......", "......ww......", "......ww......"],
            {"#": PINE, "*": LAMP, "w": WOOD}),
    "pumpkin": (["......ll....", "......ll....", ".....ll.....", ".....ll.....",
             "..oooooooo..", ".oooooooooo.", "oooooooooooo", "ooaaooooaaoo",
             "ooaaooooaaoo", "oooooooooooo", "oooaaaaaaooo", ".oooooooooo."],
            {"o": ink("D08A4E"), "l": LEAFY, "a": LAMP}),
    "purse": (["..rr..rr..", "..rrrrrr..", "...rrrr...", "...rrrr...",
               "..rryyrr..", ".rrrrrrrr.", "rrrryyrrrr", "rrryyyyrrr",
               "rrryyyyrrr", "rrrryyrrrr", "rrrrrrrrrr", ".rrrrrrrr."],
              {"r": RED, "y": LAMP}),
    "chest": (["..oommoommoo..", "..oommoommoo..", "oooommoommoooo", "oooommoommoooo",
               "ddddddyydddddd", "ddddddyydddddd", "oooommyymmoooo", "oooommyymmoooo",
               "oooommoommoooo", "oooommoommoooo", "oooommoommoooo", "oooommoommoooo"],
              {"o": CHEST, "m": BAND, "y": LAMP, "d": DARK}),
    "open chest": (["..oommoommoo..", "..oommoommoo..", "dddddddddddddd", "dddddddddddddd",
               "..yyyyyyyyyy..", "..yyyyyyyyyy..", "yyyyyyyyyyyyyy", "yyyyyyyyyyyyyy",
               "oooommyymmoooo", "oooommyymmoooo", "oooommoommoooo", "oooommoommoooo",
               "oooommoommoooo", "oooommoommoooo", "oooommoommoooo", "oooommoommoooo"],
              {"o": CHEST, "m": BAND, "y": LAMP, "d": DARK}),
}
CHESTS = "chest", "open chest"                                               # Closed, and after a click
BULBS = {"a": (ACCENT, LAMP), "b": (LAMP, ROSE), "c": (ROSE, ACCENT)}      # Lights on the tree. They slowly take turns
SMALL = "abcydm"                                                           # What goes on top of the main color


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
RIBS = ink("DDB8AB"), ink("D3C6E0"), ink("EFE8DA")
# Ribs in two colors make it a shell. As a plain block with a pearl it looked like a drawer
SMALL_SHELL = ["..pp##pp..", "..pp##pp..", "##pp##pp##", "##pp##pp##", "..######..", "..######.."]
CLAM = ["....##pp##....", "....##pp##....", "..pp##pp##pp..", "..pp##pp##pp..", "##pp##pp##pp##",
        "##pp##pp##pp##", "##pp##pp##pp##", "##pp##pp##pp##", "..##########..", "..##########.."]


@dots.redraw
@lru_cache(maxsize=32)
def shell(kind: int, big: bool, x: int, y: int) -> list[tuple]:
    """A shell in the same form as box, big for a longer job."""
    kind = 0 if big else kind % len(SHELLS)
    rows = CLAM if big else SMALL_SHELL
    top = dots.TALL * (y + 1) - len(rows)
    spots = lambda want: grid([(2 * x + i, top + j) for j, row in enumerate(rows) for i, c in enumerate(row) if c in want])
    return [(spots("#p"), ink("C48A80") if big else SHELLS[kind], {(i, j): bits for i, j, bits in spots("p")}, RIBS[kind])]


def season(month: int, day: int) -> str:
    return "tree" if month == 12 and 15 <= day <= 25 else "purse" if (month, day) == (12, 31) or month == 1 and day <= 3 else "pumpkin" if month == 10 and day >= 25 else "chest"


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
        color = lambda c: BULBS[c][(lit + ord(c)) % 2] if name == "tree" and c in BULBS else inks[c]
        soft = {(i, j): bits for i, j, bits in grid(found.get(dot, ()))}
        out.append((grid(sum(found.values(), [])), color(base), soft, color(dot) if dot else ""))
    return out
