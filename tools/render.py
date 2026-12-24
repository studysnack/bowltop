"""Turns character cells into a picture. Shared by shot.py and readme.py (needs pillow)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw, ImageFont

from src import dots
from src.draw import char_width

W, H = 10, 20                                  # The size of one cell
BACK, FORE = (40, 44, 52), (220, 223, 228)
QUARTERS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
_fonts: dict[int, tuple] = {}


def fonts(scale: int) -> tuple:
    if scale not in _fonts:
        menlo, gothic = "/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/AppleSDGothicNeo.ttc"
        _fonts[scale] = ImageFont.truetype(menlo, 15 * scale, index=0), ImageFont.truetype(menlo, 15 * scale, index=1), ImageFont.truetype(gothic, 18 * scale)
    return _fonts[scale]


def picture(canvas, scale: int = 1, back: tuple = BACK, base: Image.Image | None = None) -> Image.Image:
    """As it looks in a terminal. Dots are drawn as blocks that fit the cell exactly. If base is given, draws on top of it."""
    mono, bold, hangul = fonts(scale)
    w, h = W * scale, H * scale
    image = base or Image.new("RGB", (canvas.cols * w, canvas.rows * h), back)
    pen = ImageDraw.Draw(image)
    tall = 2 if dots.COARSE else dots.TALL
    glyphs = QUARTERS if tall == 2 else dots.GLYPHS
    for y, line in enumerate(canvas.cells):
        for x, (c, style) in enumerate(line):
            if not c.strip() and "48;" not in style:
                continue
            codes = [int(v) for v in style.split(";") if v]
            X, Y = x * w, y * h
            if 48 in codes:                                       # A cell using two colors
                pen.rectangle((X, Y, X + w - 1, Y + h - 1), fill=tuple(codes[codes.index(48) + 2:]))
                codes = codes[:codes.index(48)]
            at = codes.index(38) if 38 in codes else len(codes)
            color = tuple(codes[at + 2:at + 5]) or FORE
            codes = codes[:at]
            if 2 in codes:
                color = tuple((a + b) // 2 for a, b in zip(color, back))
            if c == " ":
                continue
            if c in "─│":
                pen.rectangle((X, Y + h // 2, X + w - 1, Y + h // 2 + scale - 1) if c == "─" else (X + w // 2, Y, X + w // 2 + scale - 1, Y + h - 1), fill=color)
            elif c in glyphs:
                bits = glyphs.index(c)
                for bit in range(2 * tall):
                    if not bits >> bit & 1:
                        continue
                    px, py = X + bit % 2 * w // 2, Y + round(bit // 2 * h / tall)
                    if dots.GLYPHS is dots.BRAILLE:
                        pen.ellipse((px + scale, py + scale, px + 3 * scale, py + 3 * scale), fill=color)
                    else:
                        pen.rectangle((px, py, px + w // 2 - 1, Y + round((bit // 2 + 1) * h / tall) - 1), fill=color)
            else:
                wide = char_width(c) == 2
                pen.text((X + scale * wide, Y - scale * wide), c, font=hangul if wide else bold if 1 in codes else mono, fill=color)
    return image
