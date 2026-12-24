# /// script
# dependencies = ["pillow"]
# ///
"""Takes a PNG of the aquarium screen: uv run tools/shot.py out.png 120x32 [--real] [--keys "tab x"] [--seconds 6]
With out.gif, it records the --after seconds following the keys as an animation."""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image

from src.app import App
from src import dots
from src import world
from src.procs import DemoSource, RealSource
from render import picture

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("size")
ap.add_argument("--braille", action="store_true")
ap.add_argument("--iterm", action="store_true", help="iTerm에서 보이는 대로")
ap.add_argument("--quarter", action="store_true", help="맥 기본 터미널에서 보이는 대로")
ap.add_argument("--real", action="store_true")
ap.add_argument("--keys", default="")
ap.add_argument("--during", default="", help="움직이는 그림을 찍는 동안 고르게 나눠 누를 키. .은 쉬기")
ap.add_argument("--plain", action="store_true", help="철마다 놓이는 것(트리 등) 없이. README 그림은 일 년 내내 보인다")
ap.add_argument("--news", action="store_true", help="움직이는 그림을 찍는 동안에도 2초마다 새 소식을 받는다")
ap.add_argument("--seconds", type=float, default=6)
ap.add_argument("--after", type=float, default=0.3)
args = ap.parse_args()
dots.use(dots.BRAILLE if args.braille else dots.SIXTH if args.iterm else dots.QUARTER if args.quarter else dots.SOLID)
cols, rows = map(int, args.size.split("x"))
if args.plain:
    world.season = lambda *_: None
source = RealSource() if args.real else DemoSource()
app = App(source, cols, rows, demo=not args.real, seed=3)
if args.real:                                                     # Network speed appears only after about 5 seconds of measuring
    source.watch_net()
    for _ in range(2):
        source.sample()
        time.sleep(6)
app.receive(source.sample())


def play(seconds):
    for i in range(int(seconds * 12)):
        app.tick(1 / 12)
        if i % 24 == 23 and not args.real:
            app.receive(source.sample())


play(args.seconds)
for key in args.keys.split():
    app.key({"space": " "}.get(key, key))
    app.asked_at -= 1                                         # Skips the guard against repeated presses in the confirm panel
if args.out.endswith(".gif"):
    frames = []
    during, count = args.during.split(), int(args.after * 12)
    for i in range(count):
        if during and i * len(during) // count != (i - 1) * len(during) // count:
            key = during[i * len(during) // count]
            if key != ".":
                app.key({"space": " "}.get(key, key))
                app.asked_at -= 1
        play(1 / 12)
        if args.news and i % 24 == 23:
            app.receive(source.sample())
        frames.append(picture(app.draw()).quantize(160, dither=Image.Dither.NONE))
    frames[0].save(args.out, save_all=True, append_images=frames[1:], duration=83, loop=0, optimize=True)
else:
    play(args.after)
    picture(app.draw()).save(args.out)
