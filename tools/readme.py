# /// script
# dependencies = ["pillow"]
# ///
"""Makes all README pictures again: uv run tools/readme.py [banner social fish demo guide why only rewind line]
macOS only (fonts and clang). Only fake processes appear."""
from __future__ import annotations

import json
import math
import os
import re
import shlex
import signal
import struct
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from PIL import Image, ImageChops, ImageDraw

from render import BACK, FORE, H, W, picture    # Before anything from src, because it asks for true colors
from src import dots
from src import fish as art
from src import world
from src.draw import Canvas
from src.guide import Guide
from src.procs import AWAKE, Proc
from src.world import Creature

OUT, SCALE, FPS = HERE / "pictures", 2, 12
BAR, EDGE = (50, 55, 64), (70, 76, 88)
world.season = lambda *_: None                   # The pictures are seen all year round


def rounded(image: Image.Image, radius: int, edge: tuple | None = None) -> Image.Image:
    mask = Image.new("L", image.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius, fill=255)
    if edge:
        ImageDraw.Draw(image).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius, outline=edge, width=SCALE)
    image.putalpha(mask)
    return image


def window(screen: Image.Image) -> Image.Image:
    """Puts a border around it, like a terminal window."""
    s = SCALE
    whole = Image.new("RGB", (screen.width + 12 * s, screen.height + 36 * s), BACK)
    pen = ImageDraw.Draw(whole)
    pen.rectangle((0, 0, whole.width, 26 * s), fill=BAR)
    for k in range(3):
        pen.ellipse(((14 + k * 18) * s, 8 * s, (24 + k * 18) * s, 18 * s), fill=(98, 105, 119))
    whole.paste(screen, (6 * s, 30 * s))
    return rounded(whole, 10 * s, EDGE)


def film(frames: list[Image.Image], path: Path, fps: int = FPS) -> None:
    """An animated picture. Dots equal to the previous frame are left clear, which makes it several times smaller. The previous frame shows through."""
    path.parent.mkdir(parents=True, exist_ok=True)
    many: Counter = Counter()
    for frame in frames[::max(1, len(frames) // 12)]:
        many.update({color: n for n, color in frame.convert("RGB").getcolors(1 << 24)})
    empty = 127                                                   # Keep the most used colors as they are, and move faint colors at letter edges to the nearest one
    palette = [v for color, _ in many.most_common(empty) for v in color]
    palette += palette[:3] * (128 - len(palette) // 3)
    colors = Image.new("P", (1, 1))
    colors.putpalette(palette[:empty * 3])
    out, before = [], None
    for frame in frames:
        now = frame.convert("RGB").quantize(palette=colors, dither=Image.Dither.NONE)
        fresh = now.copy()
        if before is None:
            fresh.paste(empty, mask=frame.getchannel("A").point(lambda v: 255 * (v < 128)))
        else:
            plain = [Image.frombytes("L", p.size, p.tobytes()) for p in (now, before)]
            same = ImageChops.difference(*plain).point(lambda v: 255 * (v == 0))
            fresh.paste(empty, mask=same)
        fresh.putpalette(palette)
        out.append(fresh)
        before = now
    with open(path, "wb") as file:                                # pillow compares every frame again and loses the cleared dots, so write it by hand
        wide, high = frames[0].size
        file.write(b"GIF89a" + struct.pack("<HHBBB", wide, high, 0xF6, 0, 0) + bytes(palette) + b"!\xff\x0bNETSCAPE2.0\x03\x01\0\0\0")
        for i, page in enumerate(out):
            box = Image.frombytes("L", page.size, page.tobytes()).point(lambda v: 255 * (v != empty)).getbbox() if i else (0, 0, wide, high)
            x0, y0, x1, y1 = box or (0, 0, 1, 1)
            wait = round((i + 1) * 100 / fps) - round(i * 100 / fps)
            file.write(b"!\xf9\x04\x05" + struct.pack("<HB", wait, empty) + b"\0,")
            file.write(struct.pack("<HHHHB", x0, y0, x1 - x0, y1 - y0, 0) + b"\x07" + squeeze(page.crop((x0, y0, x1, y1)).tobytes(), 7))
        file.write(b";")
    print(path.relative_to(HERE), f"{path.stat().st_size / 1e6:.2f}MB")


def squeeze(data: bytes, bits: int) -> bytes:
    """LZW for GIF."""
    clear, stop = 1 << bits, (1 << bits) + 1
    table, size, fresh = {}, bits + 1, stop + 1
    out, held, count = bytearray(), clear, size
    code = data[0]
    for value in data[1:]:
        found = table.get(code << 8 | value)
        if found is not None:
            code = found
            continue
        held |= code << count
        count += size
        table[code << 8 | value] = fresh
        if fresh == 1 << size:
            size += 1
        fresh += 1
        if fresh > 4095:                                          # The dictionary is full. Clear it and start again
            held |= clear << count
            count += size
            table, size, fresh = {}, bits + 1, stop + 1
        while count >= 8:
            out.append(held & 255)
            held >>= 8
            count -= 8
        code = value
    held |= code << count
    count += size
    held |= stop << count
    count += size
    out += held.to_bytes((count + 7) // 8, "little")
    return b"".join(bytes((len(part),)) + part for part in (bytes(out[i:i + 255]) for i in range(0, len(out), 255))) + b"\0"


# The banner: everything returns to its place every LOOP seconds, so the end joins the start

LOOP = 12
LETTERS = {"b": "#.... #.... ####. #...# #...# #...# ####.", "o": "..... ..... .###. #...# #...# #...# .###.", "w": "..... ..... #...# #...# #.#.# #.#.# .#.#.",
           "l": "#. #. #. #. #. #. .#", "t": ".#. .#. ### .#. .#. .#. ..#", "p": "..... ..... ####. #...# #...# #...# ####. #.... #...."}


class Banner(Guide):
    """An aquarium moving by (kind, size, center column, row, range, where to start, state)."""

    def __init__(self, cols: int, rows: int, cast: list) -> None:
        super(Guide, self).__init__(cols, rows, 0, seed=4)
        self.season, self.surface, self.cast = None, 3, []
        for pid, (kind, size, x, y, far, start, state) in enumerate(cast, 1):
            state = {"cpu": 2.0, "path": "fish", **state}
            p = Proc(pid, 1, 0, 0, state["cpu"], state.get("stat", "S"), 0.0, state["path"], state.get("name", ""), state["path"], orphan=state.get("orphan", False), slow=state.get("slow", False), task=state.get("task", ""), holds=state.get("holds", ()))
            c = Creature(p, kind, x, y, 1, size=size, facing=1, seed=0.5)
            if c.floor:
                c.y = self.ground(c)
            self.creatures[p.key] = c
            self.cast.append((c, x, far, start))

    def step(self, dt: float) -> None:
        self.time += dt
        turn = self.time / LOOP
        for c, x, far, start in self.cast:
            angle = 2 * math.pi * (turn + start)
            c.x = x + far * math.sin(angle)
            c.facing = c.way = 1 if math.cos(angle) >= 0 else -1
            c.turning = 0.1 if far and abs(math.cos(angle)) < 0.05 else 0.0
            c.phase = turn * art.FRAMES * (12 if c.proc.cpu > 50 else 6)

    def water(self) -> list:
        turn, wide = 2 * math.pi * self.time / LOOP, self.w * 2
        busy = lambda x: 5.5 * math.exp(-((x / wide - 0.24) / 0.05) ** 2) + 3.5 * math.exp(-((x / wide - 0.8) / 0.07) ** 2)
        return world.contour(max(0, round(9 - busy(x) + 0.9 * math.sin(x / 5.5 + turn) + 0.6 * math.sin(x / 13 - turn))) for x in range(wide))

    def plants(self) -> list:
        spots, low, turn = [], self.h * dots.TALL - 1, 2 * math.pi * self.time / LOOP
        for x, height, at in self.weeds:
            for i in range(int(height * 0.8)):
                lean = x + math.sin(turn + at + i * 0.22) * (0.6 + i / 9)
                spots += [(int(lean) + k, low - i) for k in range(2 if i < height * 0.8 - 4 else 1)]
        return spots

    def sand(self) -> tuple:
        a, b, c = self.dune
        base = self.h * dots.TALL - 1
        return art.grid(world.contour(round(base - 4 - 1.1 * math.sin(x / 21 + a) - 0.8 * math.sin(x / 9.5 + b) - 0.5 * math.sin(x / 47 + c)) for x in range(self.w * 2)))


def wordmark(back: Image.Image, top: int, dot: int) -> Image.Image:
    """Stamps the name in blocks. top and dot are counted in the dots that fish are drawn with."""
    unit = 5 * SCALE
    wide = sum(len(LETTERS[c].split()[0]) + 1 for c in "bowltop") - 1
    pen, x0 = ImageDraw.Draw(back), (back.width // unit - wide * dot) // 2
    for c in "bowltop":
        for j, row in enumerate(LETTERS[c].split()):
            for i, on in enumerate(row):
                if on == "#":
                    X, Y = (x0 + i * dot) * unit, (top + j * dot) * unit
                    pen.rectangle((X, Y, X + dot * unit - 1, Y + dot * unit - 1), fill=FORE)
        x0 += (len(LETTERS[c].split()[0]) + 1) * dot
    return back


def social() -> None:
    """The picture shown when the link is shared. Uploaded by hand at Settings → Social preview on GitHub (1280x640)."""
    dots.use(dots.SOLID)
    cols, rows = 64, 16
    tank = Banner(cols, rows, [
        ("fish", 3, 8, 6.4, 0, 0, {"cpu": 100}), ("fish", 1, 57, 5.6, 0, 0.5, {"path": "nine"}), ("fish", 0, 59, 7.6, 0, 0.5, {"path": "nine"}), ("fish", 1, 9, 11.4, 0, 0, {"orphan": True, "path": "game"}),
        ("fish", 1, 55, 11.4, 0, 0.5, {"slow": True}), ("crab", 1, 22, 0, 0, 0, {"cpu": 5}), ("snail", 0, 44, 0, 0, 0, {})])
    canvas = Canvas(cols, rows)
    tank.draw(canvas, None, False)
    words = "running programs, swimming as fish"
    canvas.write((cols - len(words)) // 2, 10, words, world.GRAY)
    path = OUT / "social.png"
    picture(canvas, SCALE, base=wordmark(Image.new("RGB", (cols * W * SCALE, rows * H * SCALE), BACK), 18, 2)).save(path, optimize=True)
    print(path.relative_to(HERE), f"{path.stat().st_size / 1e3:.0f}KB")


def banner() -> None:
    dots.use(dots.SOLID)
    cols, rows, dot, s = 100, 16, 3, SCALE
    tank = Banner(cols, rows, [
        ("fish", 3, 12, 7, 5, 0.0, {"cpu": 100}), ("fish", 0, 11, 11, 5, 0.05, {"cpu": 45}), ("fish", 1, 88, 6.5, 6, 0.4, {"path": "nine"}), ("fish", 0, 87, 9, 6, 0.36, {"path": "nine"}),
        ("fish", 0, 91, 4.6, 5, 0.37, {"path": "nine"}), ("fish", 1, 50, 12.6, 8, 0.7, {"orphan": True, "path": "game"}), ("fish", 1, 90, 11.8, 4, 0.15, {"slow": True}),
        ("fish", 2, 28, 11.6, 3, 0.55, {"task": "claude"}), ("fish", 1, 77, 12.2, 2, 0.3, {"name": "postgres"}),
        ("crab", 1, 38, 0, 4, 0.2, {"cpu": 5}), ("snail", 0, 61, 0, 2, 0.6, {})])
    back = wordmark(Image.new("RGB", (cols * W * s, rows * H * s), BACK), 18, dot)
    frames = []
    for _ in range(LOOP * FPS):
        canvas = Canvas(cols, rows)
        tank.draw(canvas, None, False)
        frames.append(rounded(picture(canvas, s, base=back.copy()), 12 * s))
        tank.step(1 / FPS)
    film(frames, OUT / "banner.gif")


# One fish per state. Goes into the table in the README

FISH = {"fish": ("fish", 1, {}), "octopus": ("fish", 2, {"task": "claude"}), "seahorse": ("fish", 1, {"name": "postgres"}), "awake": ("fish", 1, {"holds": (AWAKE,)}), "shell": ("", 0, {}), "busy": ("fish", 1, {"cpu": 100.0}), "crab": ("crab", 1, {}), "whale": ("fish", 1, {"path": "docker"}), "snail": ("snail", 0, {}), "jelly": ("jelly", 0, {}),
        "orphan": ("fish", 1, {"orphan": True}), "stopped": ("fish", 1, {"stat": "T", "path": "f"}), "nonstop": ("fish", 1, {"cpu": 100.0, "toil": 1}),
        "slow": ("fish", 1, {"slow": True}), "waiting": ("fish", 1, {"stat": "U"}), "zombie": ("bone", 0, {})}


def fish() -> None:
    dots.use(dots.SOLID)
    cols, rows = 14, 6
    for name, (kind, size, state) in FISH.items():
        tank = Banner(cols, rows, [(kind, size, cols / 2 + 2 * ("orphan" in state) - 2 * ("holds" in state), rows / 2 - 0.5, 0, 0, state)] * bool(kind))
        tank.water = tank.plants = lambda: []
        tank.surface, tank.dune = 0, (0.6, 1.2, 0)
        tank.gifts, tank.beach = [[rows - 1, True]] * (not kind), lambda k: (cols - 7) // 2          # What a long job leaves
        c = next(iter(tank.creatures.values()), None)
        if c:
            c.held, c.holds = 9 if c.proc.waiting else 0, c.proc.holds
        if "toil" in state:
            tank.toiled[c.proc.key] = 1
        frames = []
        for i in range(2 * FPS if c else 1):
            tank.time = i / FPS
            if c:
                c.phase = 0 if c.proc.stopped or kind == "bone" else i / FPS * art.FRAMES * (2 if c.proc.cpu > 50 else 1)
            canvas = Canvas(cols, rows)
            tank.draw(canvas, None, False)
            frames.append(rounded(picture(canvas, SCALE), 8 * SCALE))
        film(frames, OUT / "fish" / f"{name}.gif")


# Screens. The same as shot.py, inside a window border

def screen(lang: str, name: str, size: str, seconds: float, after: float = 0.3, keys: str = "", during: str = "", news: bool = False) -> None:
    """The language is decided at startup, so each one runs separately."""
    code = "import sys; sys.path.insert(0, sys.argv[1]); import readme; readme.shoot(*sys.argv[2:])"
    subprocess.run([sys.executable, "-c", code, str(HERE / "tools"), lang, name, size, str(seconds), str(after), keys, during, "1" * news], check=True, env={**os.environ, "BOWLTOP_LANG": lang})


def shoot(lang: str, name: str, size: str, seconds: str, after: str, keys: str, during: str, news: str) -> None:
    from types import SimpleNamespace

    from src import app as program
    from src.app import App
    from src.procs import DemoSource
    clock = [1000.0]                                              # Goes with the frames. With the real one, messages about a kill would come after the end
    program.time = SimpleNamespace(**{**vars(time), "monotonic": lambda: clock[0]})
    dots.use(dots.QUARTER)
    cols, rows = map(int, size.split("x"))
    source = DemoSource()
    app = App(source, cols, rows, demo=True, seed=3)
    app.receive(source.sample())

    def tick() -> None:
        clock[0] += 1 / FPS
        app.tick(1 / FPS)

    def press(key: str) -> None:
        if key != ".":
            app.key({"space": " "}.get(key, key))
            app.asked_at -= 1                                     # Skips the guard against repeated presses in the confirm panel
    for i in range(int(float(seconds) * FPS)):
        tick()
        if i % 24 == 23:
            app.receive(source.sample())
    for key in keys.split():
        press(key)
    frames, pressed, count = [], during.split(), int(float(after) * FPS)
    for i in range(count):
        if pressed and i * len(pressed) // count != (i - 1) * len(pressed) // count:
            press(pressed[i * len(pressed) // count])
        tick()
        if news and i % 24 == 23:
            app.receive(source.sample())
        if name.endswith(".gif"):
            frames.append(window(picture(app.draw(), SCALE)))
    path = OUT / lang / name
    if frames:
        return film(frames, path)
    window(picture(app.draw(), SCALE)).save(path, optimize=True)
    print(path.relative_to(HERE), f"{path.stat().st_size / 1e3:.0f}KB")


SCREENS = {
    "demo": ("demo.gif", "100x30", 9, 14.5, "", ". . . . x . . . . . enter . . down . enter . . . . . . . . . .", True),
    "why": ("why.png", "100x30", 9, 0.3, "w", "", False),
    "only": ("only.gif", "100x28", 5, 17, "", ". o . b u i l d . enter . . . . . . . . . . . . . . .", True),
    "rewind": ("rewind.gif", "100x30", 5, 14, "r", ". . tab . . . left . left . . . tab . . . . . esc . .", False),
    "guide": ("guide.png", "120x33", 5, 0.3, "?", "", False),
}


# The status line aquarium. The real program is given made-up numbers, and all that runs is idling scripts started here

FAST = 5                                          # It draws once a second. The picture shows it this many times faster
JOBS = {5: ("pytest.py", 21), 24: ("build.py", 39)}      # When each command starts, its name, and when it ends (seconds)


def line(lang: str) -> None:
    dots.use(dots.SOLID)
    frames, jobs, start = [], {}, time.time()
    with tempfile.TemporaryDirectory() as folder:
        made = Path(folder) / "bowltop-line"
        subprocess.run(["clang", "-O2", str(HERE / "src" / "line" / "line.c"), "-o", str(made)], check=True)
        (Path(folder) / "shell-snapshots").mkdir()
        (Path(folder) / "shell-snapshots" / "x.sh").touch()
        try:
            for tick in range(45):
                if tick in JOBS:                                  # Started through a shell, like a command Claude runs
                    name, end = JOBS[tick]
                    (Path(folder) / name).write_text("while True: pass\n")
                    kid = None
                    while not kid or not 30 <= kid.pid * 37 % 73 <= 60:       # The place depends on the PID, so try until one doesn't start on top of the big fish
                        if kid:
                            stop(kid)
                        kid = subprocess.Popen(["/bin/zsh", "-c", f"source {folder}/shell-snapshots/x.sh; {shlex.join([sys.executable, str(Path(folder) / name)])}; true"], start_new_session=True)
                    jobs[end] = kid
                if tick in jobs:
                    stop(jobs.pop(tick))
                left = 96 - 78 * tick / 44
                said = {"context_window": {"remaining_percentage": round(left)}, "rate_limits": {"five_hour": {"used_percentage": 24 + tick // 4}}}
                done = subprocess.run([str(made), lang], input=json.dumps(said).encode(), capture_output=True, check=True,
                                      env={**os.environ, "COLUMNS": "84", "TERM_PROGRAM": "ghostty", "TERM_PROGRAM_VERSION": "1.2.0", "BOWLTOP_LINE_PID": str(os.getpid())})
                frames.append(rounded(picture(copied(done.stdout.decode()), SCALE), 10 * SCALE))
                awake = time.time() + 0.1                         # The big fish is this program. A little work keeps it awake
                while time.time() < awake:
                    pass
                time.sleep(max(0.0, start + (tick + 1) - time.time()))
        finally:
            for kid in jobs.values():
                stop(kid)
    film(frames, OUT / lang / "line.gif", FAST)


def stop(kid: subprocess.Popen) -> None:
    os.killpg(kid.pid, signal.SIGKILL)
    kid.wait()


def copied(look: str) -> Canvas:
    """The colored text the program printed, put into character cells."""
    canvas = Canvas(84, 4)
    for j, text in enumerate(look.splitlines()[:2]):
        x, style, ink = 2, "", {}
        for code, letters in re.findall(r"(?:\x1b\[([\d;]*)m)|([^\x1b]+)", text):
            if letters:
                canvas.write(x, 1 + j, letters, style)
                x += sum(world.width(c) for c in letters)
            else:
                ink = {} if code in ("", "0") else ink
                ink.update({part.split(";")[0]: part for part in re.findall(r"[34]8;2;\d+;\d+;\d+", code)})
                style = ";".join(ink[k] for k in ("38", "48") if k in ink)
    return canvas


if __name__ == "__main__":
    wanted = sys.argv[1:] or ["banner", "social", "fish", *SCREENS, "line"]
    for name in [n for n in wanted if n not in ("en", "ko")]:
        if name in ("banner", "social", "fish"):
            globals()[name]()
        for lang in ("en", "ko") if name in SCREENS or name == "line" else ():
            if name != "line":
                screen(lang, *SCREENS[name])
            elif lang in wanted:
                line(lang)
            elif not {"en", "ko"} & set(wanted):                 # Started separately, so the "ended" left by the previous one doesn't mix in
                subprocess.run([sys.executable, __file__, "line", lang], check=True)
