# /// script
# dependencies = ["pillow"]
# ///
"""Gathers several pictures into one: uv run tools/sheet.py out.png COLUMNS a.png b.gif@0.5 ...   (@0.5 is about halfway through an animation)"""
import sys

from PIL import Image

out, across, *names = sys.argv[1:]
pages, across = [], int(across)
for name in names:
    path, _, at = name.partition("@")
    page = Image.open(path)
    page.seek(int((getattr(page, "n_frames", 1) - 1) * float(at or 0)))
    pages.append(page.convert("RGB"))
W, H = max(p.width for p in pages) + 10, max(p.height for p in pages) + 10
sheet = Image.new("RGB", (W * across, H * -(-len(pages) // across)), (90, 90, 90))
for i, page in enumerate(pages):
    sheet.paste(page, (i % across * W, i // across * H))
sheet.save(out)
