"""Character art, placed dot by dot. Everyone faces right."""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from functools import lru_cache

from . import dots
from . import quad

FRAMES = 8
# 'o' is an open eye, '-' a closed one, and 'x' stays empty in both.
BODY = [
    ["###.",
     "####",
     "###."],
    ["...##...",
     ".#####..",
     "#######.",
     "####-x##",
     "########",
     ".#####.."],
    ["....###...",
     "..######..",
     ".########.",
     "##########",
     "######-x##",
     "##########",
     ".########.",
     "..#####..."],
    [".....###.....",
     "...#######...",
     ".##########..",
     ".###########.",
     "#########o###",
     "########-x-##",
     "#############",
     ".###########.",
     ".###########.",
     "...#######..."],
    ["......####......",
     "....########....",
     "..############..",
     ".#############..",
     ".##############.",
     "################",
     "###########oo###",
     "##########-xx###",
     "################",
     ".##############.",
     ".##############.",
     "..############..",
     "....########...."],
]
# Tails. Attached to the left of the body, swinging wider toward the tip. (row it attaches to, picture)
TAIL = [
    (1, ["#", ".", "#"]),
    (3, ["#..", "##.", ".##", "##.", "#.."]),
    (4, ["##.", "###", ".##", "###", "##."]),
    (5, ["##..", "###.", ".###", "..##", ".###", "###.", "##.."]),
    (7, ["##...", "####.", "#####", ".####", "..###", ".####", "#####", "####.", "##..."]),
]
JELLY = [
    ["...####...",
     ".########.",
     "##########",
     "#-x####x-#",
     "##########",
     "##########",
     ".########."],
    [".....####.....",
     "..##########..",
     ".############.",
     "##############",
     "##############",
     "###o######o###",
     "##-x-####-x-##",
     "##############",
     ".############."],
]
LEGS = [((2, 4, 5, 7), 4), ((2, 5, 8, 11), 5)]                    # (leg positions, length)
SNAIL = ["...####.......",
         "..#....#...#.#",
         ".#..##..#..#.#",
         ".#.#..#.#..###",
         ".#.#.##.#.####",
         ".#..#...#.###.",
         "..#######.###.",
         ".############.",
         "############.."]
SLUG = ["...........#.#",                                               # A snail that lost its home
        "...........#.#",
        "....####...###",
        "..########.###",
        ".############.",
        "############.."]
PUFF = [".....#...#...",                                                # A puffer holding its breath
        "..#..####...#",
        "...########..",
        "..#########..",
        "#.##########.",
        "########-x##.",
        "#############",
        "############.",
        "#.##########.",
        "..#########..",
        "...########..",
        "..#..####...#",
        ".....#...#..."]
CRAB = [".#.#.......#.#.",                                             # A server with an open port, waiting
        ".###.......###.",
        "..##.......##..",
        "...#..#.#..#...",
        "...#########...",
        "..###-x#x-###..",
        "..###########..",
        "...#########...",
        "..#.#.....#.#.."]
CRABLET = ["#.....#",
           "#.#.#.#",
           ".#####.",
           ".#####.",
           "#.#.#.#"]
TURTLE = [".....#####......",                                          # Something pushed to the background
          "...#########....",
          "..##.##.##.##...",
          ".###.##.##.##.##",
          ".############-x#",
          "############.###",
          "...##....##.....",
          "..##......##...."]
WHALE = ["..............#.#...",                                       # A computer inside the computer
         "...............#....",
         "#.#.................",
         "###......#########..",
         ".##...#############.",
         ".##############-x###",
         "..##################",
         "...#################",
         "....###############.",
         "......###.######...."]
OCTOPUS = [                                                             # An AI, doing many things at once. A narrow head on wide arms, so it isn't taken for a jellyfish. (head, two poses of the arms)
    ([".####.",
      ".####."], (["#.##.#"], [".#..#."])),
    (["...####...",
      "..######..",
      "..##o#o#..",
      "..######.."], ([".########.", "##.#..#.##", "#..#..#..#"], [".########.", "#.##..##.#", "..#....#.."])),
    (["....######....",
      "...########...",
      "..##########..",
      "..####o##o##..",
      "..####x-#x-#..",
      "..##########..",
      "...########..."], ([".####.##.####.", "##.##.##.##.##", "#..##....##..#", "..##......##.."],
                          [".####.##.####.", "##.##.##.##.##", "##..#....#..##", "....##..##...."])),
    ([".....#######.....",
      "...###########...",
      "..#############..",
      "..#############..",
      "..#####o###o###..",
      "..####-x-#-x-##..",
      "..#############..",
      "...###########...",
      "....#########...."], ([".#####.###.#####.", "###.##.###.##.###", "##..##.###.##..##", "#..##...#...##..#", "..##....##...##.."],
                             [".#####.###.#####.", "###.##.###.##.###", "##..##.###.##..##", "##...##.#.##...##", ".....##.##.##...."])),
    ([".......#######.......",
      ".....###########.....",
      "....#############....",
      "...###############...",
      "...###############...",
      "...######oo##oo###...",
      "...#####-xx--xx-##...",
      "...###############...",
      "...###############...",
      "....#############....",
      ".....###########....."], (["..######.###.######..", ".#######.###.#######.", "###..##..###..##..###", "##..###..###..###..##", "#...##...###...##...#", "...##....##.....##...", "..##......##.....##.."],
                                 ["..######.###.######..", ".#######.###.#######.", "###..##..###..##..###", "##...##..###..##...##", "##...###.###.###...##", "......##..##..##.....", ".....##..##....##...."])),
]
SEAHORSE = [                                                            # A database. (picture, the rows of the belly and where it starts)
    ([".##.",
      ".###",
      "##..",
      ".##."], {}),
    (["..###...",
      ".#####..",
      ".##o####",
      ".####...",
      "..####..",
      "#.#####.",
      ".######.",
      "#.#####.",
      "...###..",
      "...##..#",
      "...##..#",
      "....###."], {5: 5, 6: 5}),
    (["....###...",
      "..######..",
      "..##-x####",
      "..########",
      "..#####...",
      "...####...",
      "#..#####..",
      "##.######.",
      ".########.",
      "##.######.",
      "#..#####..",
      "...####...",
      "...###....",
      "....##...#",
      "....###.##",
      ".....####."], {6: 6, 7: 6, 8: 6, 9: 6, 10: 6}),
    (["....#####....",
      "...#######...",
      "..####o######",
      "..###-x######",
      "...#######...",
      "...######....",
      "....#####....",
      "....#####....",
      "#...######...",
      "##.########..",
      ".###########.",
      "##.#########.",
      ".###########.",
      "##.########..",
      "#...#######..",
      "....#####....",
      ".....####....",
      ".....####...#",
      "......####.##",
      ".......#####."], {y: 8 for y in range(8, 15)}),
    ([".....######.....",
      "....########....",
      "...##########...",
      "...####oo#######",
      "...###-xx#######",
      "...#############",
      "....########....",
      "....#######.....",
      ".....#####......",
      "#....#######....",
      "##..#########...",
      ".############...",
      "##.############.",
      ".##############.",
      "##.############.",
      ".#############..",
      "##..##########..",
      "#...#########...",
      ".....#######....",
      "......#####.....",
      "......#####...#.",
      ".......####...##",
      ".......#####.##.",
      "........######.."], {y: 10 for y in range(9, 18)}),
]
COATS = ("", "stripe", "stripes", "spots", "fin", "sail")             # A different pattern per app, from body size 1 up
ZED = ["####", "..#.", ".#..", "####"]
NOTES = ([".##", ".#.", ".#.", "##.", "##."], [".#####", ".#...#", "##..##", "##..##"])
DROP = [".#", "##", "##"]                                           # A drop of sweat
CUP = ["#####.", "######", "#####.", ".###.."]                       # Coffee that keeps sleep away
BONE = ["#...#.#.####.",
        "##..#.#.#####",
        ".########o.##",
        "##..#.#.#####",
        "#...#.#.####."]


def _look(rows: list[str], asleep: bool) -> list[list[bool]]:
    solid = "#o" if asleep else "#-"
    return [[c in solid for c in row] for row in rows]


@lru_cache(maxsize=1024)
def coat_of(name: str) -> str:
    """The same name always gets the same pattern."""
    return COATS[zlib.crc32(name.encode("utf-8", "replace")) % len(COATS)]


def dressed(size: int, coat: str) -> tuple[list[str], int]:
    """The patterned body, and the row the tail attaches to."""
    body, root = list(BODY[size]), TAIL[size][0]
    wide = len(body[0])
    if size == 0 or not coat:
        return body, root
    if coat in ("stripe", "stripes"):
        gaps = (round(wide * 0.3),) if coat == "stripe" else (round(wide * 0.12), round(wide * 0.4))
        for y in range(1, len(body) - 1):
            body[y] = "".join("." if x in gaps and c == "#" else c for x, c in enumerate(body[y]))
    elif coat == "spots":
        for fx, fy in ((0.36, 0.2), (0.18, 0.5), (0.45, 0.6), (0.3, 0.8))[:1 + size]:
            x, y = round(fx * wide), round(fy * (len(body) - 1))
            body[y] = body[y][:x] + "." + body[y][x + 1:]
    else:
        at, long = round(wide * 0.26), 2 + size // 2                   # The back fin leans backward
        fins = ["." * at + "#" * (long - 1 + k * 2) for k in range(1 + (size > 1))]
        body = [(row + "." * wide)[:wide] for row in fins] + body
        root += len(fins)
        if coat == "sail":                                              # And a belly fin
            body += [("." * (at + 1) + "#" * long + "." * wide)[:wide], ("." * at + "#" * (long - 1) + "." * wide)[:wide]][:1 + (size > 1)]
    return body, root


@dots.redraw
@lru_cache(maxsize=4000)
def bitmap(kind: str, size: int, frame: int, asleep: bool) -> tuple[tuple[bool, ...], ...]:
    if dots.COARSE:
        return tuple(map(tuple, quad.twice(quad.bitmap(kind, size, frame, asleep))))
    swing = frame * 2 * math.pi / FRAMES
    kind, _, coat = kind.partition("/")
    if kind == "snail":                                         # Only the feelers twitch
        rows = list(SNAIL)
        if math.sin(swing) > 0.3:
            rows[1] = rows[1][:11] + "..."
        return tuple(map(tuple, _look(rows, False)))
    if kind == "slug":
        rows = list(SLUG)
        if math.sin(swing) > 0.3:
            rows[0] = "." * 14
        return tuple(map(tuple, _look(rows, False)))
    if kind == "puff":                                          # Only the fins flutter
        rows = _look(PUFF, asleep)
        if math.sin(swing) > 0:
            rows[4][0] = rows[8][0] = False
        return tuple(map(tuple, rows))
    if kind == "crab":                                          # Raises its claws in turn
        rows = list(CRAB if size else CRABLET)
        if size and math.sin(swing) > 0.35:
            rows[:4] = [left[:9] + right[9:] for left, right in zip(rows, ["." * 15, *rows[:3]])]
        if math.cos(swing) > 0:
            rows[-1] = rows[-1].replace("#.#.....#.#", ".#.#...#.#.").replace("#.#.#.#", ".#...#.")
        return tuple(map(tuple, _look(rows, asleep)))
    if kind == "turtle":                                        # Paddles with all four feet
        rows = list(TURTLE)
        if math.sin(swing) > 0:
            rows[-2:] = ["....##..##......", ".....##.##......"]
        return tuple(map(tuple, _look(rows, asleep)))
    if kind == "seahorse":                                      # Only the little fin on its back flutters
        rows = list(SEAHORSE[size][0])
        if math.sin(swing) > 0:
            rows = ["." + row[1:] if row.startswith("#") and size else row for row in rows]
        return tuple(map(tuple, _look(rows, asleep)))
    if kind == "octopus":                                       # Curls its arms in and out
        head, arms = OCTOPUS[size]
        return tuple(map(tuple, _look([*head, *arms[math.sin(swing) > 0]], asleep)))
    if kind == "whale":
        rows = list(WHALE)
        if frame % FRAMES >= FRAMES // 2:                       # Spouts water
            rows[0] = "." * 20
        if size:                                                # No spouting with cargo on its back
            rows[:2] = ["." * 20] * 2
        if math.sin(swing) > 0.4:
            rows[2], rows[3] = "." * 20, "#.#" + rows[3][3:]
        return tuple(map(tuple, _look(rows, asleep)))
    if kind == "bone":
        return tuple(map(tuple, _look(BONE, False)))
    if kind == "jelly":
        body = _look(JELLY[size], asleep)
        at, length = LEGS[size]
        wide = len(body[0])
        for i in range(length):
            row = [False] * wide
            for k, x in enumerate(at):
                if i < length - (k % 2):
                    row[max(0, min(wide - 1, round(x + math.sin(swing + i * 0.9 + k) * 0.35 * (i + 1) ** 0.7)))] = True
            body.append(row)
        return tuple(map(tuple, body))
    drawn, root = dressed(size, coat)
    body, tail = _look(drawn, asleep), TAIL[size][1]
    long, tall = len(tail[0]), max(len(body), root + len(tail) // 2 + 2)
    rows = [[False] * (long + len(body[0])) for _ in range(tall)]
    for y, row in enumerate(body):
        rows[y][long:] = row
    for x in range(long):
        push = round(math.sin(swing) * (1 - x / long) * (0.6 + size * 0.22)) if size else 0
        for k, line in enumerate(tail):
            y = root - len(tail) // 2 + k + push
            if line[x] == "#" and 0 <= y < tall:
                rows[y][x] = True
    return tuple(map(tuple, rows))


@lru_cache(maxsize=256)
def underside(kind: str, size: int) -> tuple[int, ...]:
    """Where to paint lighter: for each row, the position the light part starts at. The belly for fish, the flesh outside the shell for turtles and snails. quad.py marks it in the art itself."""
    kind, _, coat = kind.partition("/")
    never = 99
    if kind == "fish":
        if not size:
            return ()
        body, root = dressed(size, coat)
        top, tall = root - TAIL[size][0], len(BODY[size])
        return tuple(len(TAIL[size][1][0]) if top + tall * 0.62 <= y < top + tall else never for y in range(len(body)))
    if kind == "jelly":
        return (never,) * len(JELLY[size]) + (0,) * LEGS[size][1]
    if kind == "crab" and not size:
        return ()
    if kind == "seahorse":
        rows, belly_at = SEAHORSE[size]
        return tuple(belly_at.get(y, never) for y in range(len(rows)))
    return {"whale": (never,) * 7 + (5, 5, 5), "puff": (never,) * 8 + (3, 3, 3), "crab": (never,) * 6 + (3, 3),
            "turtle": (never,) * 3 + (13, 13, 13, 0, 0), "snail": (10,) * 7 + (0, 0)}.get(kind, ())


@dataclass(frozen=True)
class Sprite:
    w: int
    h: int
    cells: tuple            # (x, y, 8 dots)
    halo: tuple             # The picture plus one dot around it. This much is erased from what is behind
    soft: dict              # {(x, y): dots to paint lighter}


@dots.redraw
@lru_cache(maxsize=4000)                                        # About 5 KB each
def sprite(kind: str, size: int, frame: int, left: bool, asleep: bool, dead: bool, dx: int, dy: int,
           thin: bool = False) -> Sprite:
    """Shifts by dx of 0-1 and dy of 0-3 dots (0-2 in iTerm), so movement is finer than a character cell."""
    rows = bitmap(kind, size, frame, asleep)
    if dots.COARSE:
        soft = quad.twice(quad.light(kind, size, frame))
    else:
        under = underside(kind, size)
        soft = [[dot and x >= edge for x, dot in enumerate(r)] for r, edge in zip(rows, under)] + [[False] * len(r) for r in rows[len(under):]]

    def pose(rows):
        if left:
            rows = [r[::-1] for r in rows]
        if dead:
            rows = rows[::-1]
        if thin:                                                # The moment it turns around
            rows = [[a or b for a, b in zip(r[::2], [*r[1::2], False])] for r in rows]
        return rows
    return pack(pose(rows), dx, dy, pose(soft))


def pack(rows, dx: int, dy: int, soft=()) -> Sprite:
    on = {(x, y) for y, row in enumerate(rows, dy) for x, dot in enumerate(row, dx) if dot}
    around = {(x + i, y + j) for x, y in on for i in (-1, 0, 1) for j in ((-2, 0, 2) if dots.COARSE else (-1, 0, 1))}
    return Sprite((len(rows[0]) + dx + 1) // 2, (len(rows) + dy + dots.TALL - 1) // dots.TALL, grid(on), grid(around),
                  {(x, y): bits for x, y, bits in grid((x, y) for y, row in enumerate(soft, dy) for x, dot in enumerate(row, dx) if dot)})


def grid(spots) -> tuple:
    """Groups dot coordinates into character cells."""
    found: dict[tuple[int, int], int] = {}
    tall = dots.TALL
    for x, y in spots:
        at = (x >> 1, y // tall)
        found[at] = found.get(at, 0) | 1 << (y % tall * 2 + (x & 1))
    return tuple((x, y, bits) for (x, y), bits in found.items())


def belly(kind: str, size: int) -> int:
    """The height without the room the tail swings in. Used to put the name tag right below."""
    if dots.COARSE:
        return quad.tall(kind, size) * 2
    base, _, coat = kind.partition("/")
    return len(dressed(size, coat)[0]) if base == "fish" else dots_of(kind, size)[1]


@dots.redraw
@lru_cache(maxsize=128)
def lantern(kind: str, size: int) -> tuple[tuple, tuple]:
    """The lantern an orphan carries. (rod dots, bulb dots)"""
    rows = bitmap(kind, size, 0, False)
    x = len(rows[0]) - 4 - (size > 2 or kind == "crab")
    y = next(i for i, row in enumerate(rows) if row[x]) - 1
    rod = ((x, y), (x + 1, y - 1), (x + 1, y - 2), (x + 2, y - 3), (x + 3, y - 3), (x + 4, y - 3), (x + 5, y - 2))
    return rod, tuple((x + 5 + i, y - 1 + j) for i in (0, 1) for j in (0, 1))


@dots.redraw
@lru_cache(maxsize=512)
def frost(wide: int, tall: int, left: bool, dx: int, dy: int) -> tuple[tuple, tuple]:
    """The ice around something stopped. (inside, border and glints). Grouped into character cells, like sprite."""
    x0, y0, x1, y1 = -3, -3, wide + 2, tall + 2
    inside = tuple((x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
    edge = [(x, y) for x, y in inside if (x in (x0, x1)) != (y in (y0, y1))]
    edge += [(x1 - 2, y0 + 2), (x1 - 3, y0 + 2), (x1 - 2, y0 + 3)]
    return (grid((x + dx, y + dy) for x, y in inside),
            grid(((wide - 1 - x if left else x) + dx, y + dy) for x, y in edge))


@dots.redraw
@lru_cache(maxsize=256)
def moss(kind: str, size: int, long: bool) -> tuple[tuple[int, int], ...]:
    """Moss along the top edge of the back, wider if long. Dots in the middle of the body would look like eyes."""
    rows = bitmap(kind, size, 0, True)
    wide = len(rows[0])
    tops = {x: next(y for y in range(len(rows)) if rows[y][x]) for x in range(wide) if any(row[x] for row in rows)}
    peak = min(tops, key=lambda x: (tops[x], abs(x - wide * 0.45)))
    reach = 1 + size // 2 + (1 + size) * long
    return tuple((x, y) for x, y in tops.items() if peak - reach <= x <= peak + long)


def cells(kind: str, size: int) -> tuple[int, int]:
    w, h = dots_of(kind, size)
    return (w + 1) // 2, (h + dots.TALL - 1) // dots.TALL


@dots.redraw
@lru_cache(maxsize=256)
def dots_of(kind: str, size: int) -> tuple[int, int]:
    rows = bitmap(kind, size, 0, False)
    return len(rows[0]), len(rows)
