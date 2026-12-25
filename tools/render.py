"""Turns character cells into a picture. Shared by shot.py and readme.py (needs pillow)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["COLORTERM"] = "truecolor"          # draw.py looks at it once. The picture needs true colors, whatever this terminal can show
from PIL import Image, ImageDraw, ImageFont

from src import dots
from src.draw import char_width

W, H = 10, 20                                  # The size of one cell
BACK, FORE = (40, 44, 52), (220, 223, 228)
QUARTERS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
# Tried in this order: macOS, Windows, Linux. Pillow looks for the names in the system's font folders. The number picks a face inside a .ttc
MONO = [("Menlo.ttc", 0), ("consola.ttf", 0), ("DejaVuSansMono.ttf", 0), ("LiberationMono-Regular.ttf", 0), ("NotoSansMono-Regular.ttf", 0)]
BOLD = [("Menlo.ttc", 1), ("consolab.ttf", 0), ("DejaVuSansMono-Bold.ttf", 0), ("LiberationMono-Bold.ttf", 0), ("NotoSansMono-Bold.ttf", 0)]
HANGUL = [("AppleSDGothicNeo.ttc", 0), ("malgun.ttf", 0), ("NotoSansCJK-Regular.ttc", 1), ("NanumGothic.ttf", 0)]
_fonts: dict[int, tuple] = {}


def font(names: list, size: int, what: str):
    for name, face in names:
        try:
            return ImageFont.truetype(name, size, index=face)
        except OSError:
            pass
    print(f"No {what} font found, so some text will look wrong. On Debian and Ubuntu: sudo apt install fonts-dejavu-core fonts-noto-cjk", file=sys.stderr)
    return ImageFont.load_default(size)


def fonts(scale: int) -> tuple:
    if scale not in _fonts:
        _fonts[scale] = font(MONO, 15 * scale, "monospaced"), font(BOLD, 15 * scale, "bold monospaced"), font(HANGUL, 18 * scale, "Korean")
    return _fonts[scale]


def picture(canvas, scale: int = 1, back: tuple = BACK, base: Image.Image | None = None) -> Image.Image:
    """As it looks in a terminal. Dots are drawn as blocks that fit the cell exactly. If base is given, draws on top of it."""
    mono, bold, hangul = fonts(scale)
    down = mono.getmetrics()[0] - hangul.getmetrics()[0] + scale + 1        # Fonts differ in how far down their letters start, so line up the bottoms
    w, h = W * scale, H * scale
    image = base or Image.new("RGB", (canvas.cols * w, canvas.rows * h), back)
    pen = ImageDraw.Draw(image)
    tall = 2 if dots.COARSE else dots.TALL
    glyphs = QUARTERS if tall == 2 else dots.GLYPHS
    for y, line in enumerate(canvas.cells):
        for x, (c, style) in enumerate(line):
            if not c.strip() and "48;" not in style:
                continue
            left, codes, inks = [int(v) for v in style.split(";") if v], [], {}
            while left:                                           # In order, since a part of a color can be 38 or 48 too
                if left[0] in (38, 48):
                    inks[left[0]], left = tuple(left[2:5]), left[5:]
                else:
                    codes.append(left.pop(0))
            X, Y = x * w, y * h
            if 48 in inks:                                        # A cell using two colors
                pen.rectangle((X, Y, X + w - 1, Y + h - 1), fill=inks[48])
            color = inks.get(38, FORE)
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
                pen.text((X + scale * wide, Y + down * wide), c, font=hangul if wide else bold if 1 in codes else mono, fill=color)
    return image
