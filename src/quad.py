"""Character art for terminals that can only split a cell into quarters (such as the Mac's own Terminal). One dot is twice as tall as it is wide.
Shrinking the art in fish.py turned it to mush, so this is drawn separately. Everyone faces right. 'o' is an eye (closed when asleep), and '+' is a light belly or pattern."""
from __future__ import annotations

import math

FRAMES = 8
# Slanted lines look like 45 degrees only when they shrink two dots at a time
BODY = [
    ["..##.",
     "#####"],
    ["..#####.",
     "#####o##",
     "..++++.."],
    ["...#####..",
     ".######o#.",
     "##########",
     "...++++..."],
    ["...#######...",
     ".########o##.",
     "#############",
     "..+++++++++..",
     "....+++++...."],
    [".....######.....",
     "...##########...",
     ".#########oo###.",
     "################",
     ".##############.",
     "...++++++++++...",
     ".....++++++....."],
]
BANDS = (0,), (2, 4), (3, 5), (3, 6), (4, 8)                    # Where the stripes go for each body size, clear of the eye
SPOTS = (), ((4, 0),), ((4, 1), (6, 0)), ((6, 0), (4, 1), (7, 1)), ((7, 1), (5, 2), (8, 3), (3, 3))
# Three tail poses (up, middle, down) and the row they attach to
TAIL = [
    (0, (["#", "."], ["#", "."], [".", "#"])),
    (0, (["##.", ".##", "#.."], ["##.", ".##", "##."], ["#..", ".##", "##."])),
    (0, (["##.", "###", ".##", "#.."], ["##.", ".##", ".##", "##."], ["#..", ".##", "###", "##."])),
    (0, (["###.", ".###", "..##", ".##.", "#..."], ["##..", ".##.", "..##", ".##.", "##.."], ["#...", ".##.", "..##", ".###", "###."])),
    (1, (["###..", ".###.", "..###", ".##..", "#...."], ["##...", ".###.", "..###", ".###.", "##..."], ["#....", ".##..", "..###", ".###.", "###.."])),
]
JELLY = [
    ["...####...",
     ".########.",
     "###o##o###",
     "##########"],
    ["....######....",
     "..##########..",
     ".############.",
     "####o####o####",
     "##############"],
]
LEGS = [([".+.+..+.+.", ".+.+..+.+."], [".+.+..+.+.", "+.+....+.+"]),
        ([".+..+..+..+...", ".+..+..+..+...", "....+..+......"], [".+..+..+..+...", "..+..+..+..+..", "..+........+.."])]
SNAIL = ["..#####....+.+",
         ".##...##...+++",
         "##..#..##.++++",
         ".##...###.+++.",
         "+++++++++++++."]
SLUG = ["...........#.#",
        "....#####..###",
        ".############."]
PUFF = ["..#...#...#..",
        "...#######...",
        "#.########o#.",
        "#############",
        "#.++++++++++.",
        "...+++++++...",
        "..#...#...#.."]
CRAB = ["#.#.........#.#",
        "###..#...#..###",
        ".#############.",
        "..+++++++++++..",
        ".+.+.......+.+."]
CRABLET = ["#.#.#.#",
           ".#####.",
           ".#.#.#."]
TURTLE = ["....#######.....",
          "..##+##+##+.++++",
          ".############+o+",
          "...++.....++...."]
WHALE = ["...............#.#..",
         "##.##....########...",
         ".###...############.",
         "..###############o##",
         "....+++++++++++++++."]
OCTOPUS = [
    ([".####."], (["#.##.#"], [".#..#."])),
    (["...####...",
      "..##o#o#.."], ([".########.", "##.#..#.##"], [".########.", "#.##..##.#"])),
    (["....######....",
      "..##########..",
      "..####o##o##..",
      "...########..."], ([".####.##.####.", "##..##..##..##"], [".####.##.####.", ".##.##..##.##."])),
    ([".....#######.....",
      "...###########...",
      "..######o###o##..",
      "..#############..",
      "....#########...."], ([".#####.###.#####.", "###..##.#.##..###"], [".#####.###.#####.", "..###.##.##.###.."])),
    ([".......#######.......",
      "....#############....",
      "...######oo##oo###...",
      "...###############...",
      ".....###########....."], (["..######.###.######..", "####..##.###.##..####", "##...###.###.###...##", "#...##....##....##..#"],
                                 ["..######.###.######..", "####..##.###.##..####", ".###..##.###.##..###.", "...##..##...##..##..."])),
]
SEAHORSE = [
    [".###",
     "##.."],
    ["..###...",
     "..#o####",
     ".####...",
     "#.###++.",
     "...##..#",
     "....###."],
    ["...####...",
     "..##o#####",
     "..####....",
     "#.####+...",
     ".#####+++.",
     "#..###++..",
     "....##...#",
     ".....####."],
    ["....#####....",
     "...###o######",
     "...#######...",
     "....####.....",
     "##.#####++...",
     ".#######++++.",
     "##..####+++..",
     "....#####....",
     ".....###...##",
     "......#####.."],
    [".....######.....",
     "....########....",
     "....###oo#######",
     "....############",
     ".....#####......",
     "##..#######++...",
     ".##########++++.",
     "##..#######++++.",
     "....########++..",
     ".....######.....",
     "......####...##.",
     ".......######..."],
]
BONE = ["##..#.#.####.",
        ".#########o##",
        "##..#.#.####."]


def dressed(size: int, coat: str) -> tuple[list[str], int]:
    """The patterned body, and how many rows were added on top. Patterns use a lighter color, not holes, or the body looks broken."""
    body = list(BODY[size])
    wide = len(body[0])
    if not size or not coat:
        return body, 0
    if coat in ("stripe", "stripes"):
        bands = (wide * 2 // 5,) if coat == "stripe" else BANDS[size]
        for y, row in enumerate(body):
            body[y] = "".join("+" if c == "#" and any(at <= x < at + 1 + (size > 2) for at in bands) else c for x, c in enumerate(row))
        return body, 0
    if coat == "spots":
        for x, y in SPOTS[size]:
            body[y] = body[y][:x] + "+" + body[y][x + 1:]
        return body, 0
    at, long = body[0].index("#") + 1, (2, 3, 3, 4)[size - 1]        # It only looks like a fin if it rises from the back as a triangle
    if coat == "sail":
        body.append(("." * (body[-1].index("+") + 1) + "#" * (2 + size // 3) + "." * wide)[:wide])
    return [("." * at + "#" * long + "." * wide)[:wide], *body], 1


def drawing(kind: str, size: int, frame: int) -> list[str]:
    """The picture at that moment, as text. One row equals two rows of fish.py."""
    swing = math.sin(frame * 2 * math.pi / FRAMES)
    kind, _, coat = kind.partition("/")
    if kind == "snail":                                         # Only the feelers twitch
        return [SNAIL[0][:11] + "+.." if swing > 0.3 else SNAIL[0], *SNAIL[1:]]
    if kind == "slug":
        return ["...........#.." if swing > 0.3 else SLUG[0], *SLUG[1:]]
    if kind == "puff":
        return [*PUFF[:2], "." + PUFF[2][1:], PUFF[3], "." + PUFF[4][1:], *PUFF[5:]] if swing > 0 else PUFF
    if kind == "crab":
        rows = list(CRAB if size else CRABLET)
        if size and swing > 0.35:                               # Raises its claws in turn
            rows[0], rows[1], rows[2] = "#.#............", "###..#...#..#.#", ".##############"
        if math.cos(frame * 2 * math.pi / FRAMES) > 0:
            rows[-1] = "..+.+.....+.+.." if size else "#..#..#"
        return rows
    if kind == "turtle":
        return [*TURTLE[:3], "....++...++....." if swing > 0 else TURTLE[3]]
    if kind == "whale":
        rows = list(WHALE)
        if size:                                                # With cargo, the back is left clear and it doesn't spout
            rows[:2] = "." * 20, "##.##" + "." * 15
        elif frame % FRAMES >= FRAMES // 2:
            rows[0] = "." * 20
        if swing > 0.4:
            rows[1], rows[2] = "....." + rows[1][5:], "#####" + rows[2][5:]
        return rows
    if kind == "seahorse":
        return ["." + row[1:] if size and swing > 0 else row for row in SEAHORSE[size]]
    if kind == "octopus":
        return [*OCTOPUS[size][0], *OCTOPUS[size][1][swing > 0]]
    if kind == "bone":
        return BONE
    if kind == "jelly":
        return [*JELLY[size], *LEGS[size][swing > 0]]
    body, above = dressed(size, coat)
    at, poses = TAIL[size]
    tail = poses[1 + (swing > 0.5) - (swing < -0.5)]
    at += above
    wide, tall = len(tail[0]), max(len(body), at + len(tail))
    rows = ["." * wide + row for row in body] + ["." * (wide + len(body[0]))] * (tall - len(body))
    return [(tail[y - at] if at <= y < at + len(tail) else "." * wide) + row[wide:] for y, row in enumerate(rows)]


def bitmap(kind: str, size: int, frame: int, asleep: bool) -> list[list[bool]]:
    solid = "#+o" if asleep and kind != "bone" else "#+"
    return [[c in solid for c in row] for row in drawing(kind, size, frame)]


def light(kind: str, size: int, frame: int) -> list[list[bool]]:
    """Dots to paint lighter."""
    return [[c == "+" for c in row] for row in drawing(kind, size, frame)]


def tall(kind: str, size: int) -> int:
    """The number of rows without the room the tail swings in."""
    base, _, coat = kind.partition("/")
    return len(dressed(size, coat)[0]) if base == "fish" else len(drawing(kind, size, 0))


def twice(rows):
    return [row for row in rows for _ in (0, 1)]
