"""The guide. Shows what each state looks like, with the same pictures as the real aquarium."""
from __future__ import annotations

from . import fish as art
from .draw import ACCENT, FAINT, GRAY, Canvas, fit, width
from .lang import MAC, WINDOWS, tr
from .procs import AWAKE, PAUSED, SOUND, Proc, vigil
from .world import Creature, World

# (caption, a few more words for a roomy window, [(body size, cells to the side, rows down, process state)], where it can be seen: m macOS, l Linux, w Windows, W Windows with --awake)
# If the caption is [(text, cells to the side)], each fish gets its own. Two different animals always do, and the words below then tell about both.
HERE = "m" if MAC else "w" + "W" * vigil().parent.is_dir() if WINDOWS else "l"
PAGES = (
    (tr("Size = memory"), tr("bigger uses more"), [("fish", 0, -5, 0.4, {}), ("fish", 3, 3, 0, {})], "mlw"),
    (tr("Color = CPU"), tr("orange is busy"), [("fish", 0, -5, 0.4, {"cpu": 2}), ("fish", 0, 0, 0.4, {"cpu": 40}), ("fish", 0, 5, 0.4, {"cpu": 100, "toil": 1})], "mlw"),
    (tr("School = app"), tr("the number is how many"), [("fish", 2, 2.5, 0, {"path": "nine"}), ("mate", 0, -5, -0.7, {"path": "nine"}), ("mate", 0, -6.5, 0.6, {"path": "nine"})], "mlw"),
    ([(tr("Open port"), -3.5), ("AI", 4.5)], tr("crab and octopus"), [("crab", 1, -3.5, 0.3, {}), ("fish", 1, 4.5, 0.2, {"task": "claude"})], "mlw"),
    (tr("Docker boxes"), tr("a box is a container"), [("fish", 1, 0, 0.6, {"path": "docker"})], "mlw"),
    ([(tr("Slowed"), -3.5), ("DB", 4.5)], tr("turtle and seahorse"), [("fish", 1, -3.5, 0, {"slow": True}), ("fish", 1, 4.5, -0.3, {"name": "postgres"})], "mlw"),
    ([(tr("System"), -5), (tr("Shell"), 4.5)], tr("kill: shells only"), [("jelly", 0, -5, 0, {}), ("snail", 0, 4.5, 0.3, {})], "mlw"),
    (tr("Using network"), tr("blue dots when heavy"), [("fish", 1, -4, 0, {"net": (3e6, 0)})], "mlw"),
    ([(tr("Disk"), -4.5), ("GPU", 4)], tr("sand and sparkles"), [("fish", 1, -4.5, -0.8, {"disk": (0, 2e7), "path": "e"}), ("fish", 1, 4, 0, {"gpu": 80, "path": "d"})], "mlw"),
    ([(tr("Sound"), -4), (tr("● mic"), 4)], tr("♪ playing, ● listening"), [("fish", 1, -4, 0.4, {"holds": (SOUND,)}), ("fish", 1, 4, 0.4, {})], "mlw"),
    (tr("Prevents sleep"), tr("the computer stays on"), [("fish", 1, -2, 0, {"holds": (AWAKE,), "path": "fish"})], "mlW"),
    ([(tr("Orphan"), -5), (tr("Lost shell"), 4.5)], tr("their parent is gone"), [("fish", 1, -5, 0.4, {"orphan": True, "path": "fish"}), ("snail", 0, 4.5, 0.8, {"orphan": True})], "mlw"),
    (tr("Stopped"), tr("f lets it go on"), [("fish", 1, 0, 0, {"stat": "T", "path": "f"})], "mlw"),
    (tr("Waiting on disk"), tr("holding its breath"), [("fish", 1, 0, 0, {"stat": "U"})], "ml"),
    (tr("Zombie"), tr("ended, still listed"), [("bone", 0, 0, 0, {})], "ml"),
)
COLUMNS, TALL = 5, 5            # Five across, five rows each


def pages(here: str = HERE) -> list:
    """Leaves out what this system can never show."""
    return [page for page in PAGES if set(here) & set(page[3])]


class Guide(World):
    """An aquarium where fish stay in place and only wag their tails. No water, no sand."""
    DEEP = 9
    boxes = ("", ""), ("", PAUSED), ("", "")

    def __init__(self, cols: int, rows: int, demo: bool = False) -> None:
        super().__init__(cols, rows, 0, seed=1)
        self.season, self.pages = None, pages("m" if demo else HERE)        # The fake programs show everything
        self.lines = -(-len(self.pages) // COLUMNS)
        self.wordy = rows >= self.lines * (TALL + 1) and cols // COLUMNS >= 24
        pid = 0
        for i, (_, _, crowd, _) in enumerate(self.pages):
            x, y = self.middle(i)
            boss = None
            for kind, size, dx, dy, state in crowd:
                pid += 1
                p = Proc(pid, 1, 0, 0, state.get("cpu", 1.0), state.get("stat", "S"), 0.0, state.get("path", "game"), state.get("name", ""), state.get("path", "game"),
                         orphan=state.get("orphan", False), slow=state.get("slow", False), net=state.get("net", (0.0, 0.0)), holds=state.get("holds", ()),
                         disk=state.get("disk", (0.0, 0.0)), gpu=state.get("gpu", 0.0), task=state.get("task", ""))
                c = Creature(p, "fish" if kind == "mate" else kind, x + dx, y + dy, 1, size=size, facing=1, seed=pid * 0.618 % 1)
                c.boss, c.held = boss if kind == "mate" else None, 9 if p.waiting else 0
                c.holds = p.holds
                if "toil" in state:
                    self.toiled[p.key] = state["toil"]
                boss = boss or p.key
                self.creatures[p.key] = c
        for _ in range(7):                                  # So the notes and the steam are there as soon as it opens
            self.step(0.1)

    def middle(self, i: int) -> tuple[float, float]:
        tall = TALL + self.wordy
        gap = max(0, self.h - tall * self.lines) // (self.lines + 1)
        return (i % COLUMNS + 0.5) * self.w / COLUMNS, max(0, self.h - tall * self.lines - gap * (self.lines - 1)) // 2 + i // COLUMNS * (tall + gap) + 2

    def step(self, dt: float) -> None:
        self.time += dt
        self.notes = [[*n[:1], n[1] - dt * 0.25, n[2] + dt, n[3]] for n in self.notes if n[2] < 1.2]
        for c in self.creatures.values():
            if SOUND in c.holds and not self.notes:
                self.notes.append([c.x + 2.8, c.y - 2.1, 0.0, int(self.time) % len(art.NOTES)])       # In the empty space above and in front of the head
            c.phase += dt * (0 if c.proc.stopped or c.kind == "bone" else 2 if c.kind != "fish" else 3 + c.proc.cpu / 9)

    def water(self) -> list:
        return []

    plants = water

    def sand(self) -> tuple:
        return ()

    def show(self, canvas: Canvas, top: int) -> None:
        self.draw(canvas, None, False, top)
        for i, (words, more, _, _) in enumerate(self.pages):
            x, y = self.middle(i)
            for text, dx in [(words, 0)] if isinstance(words, str) else words:
                text = fit(text, self.w // COLUMNS - 1)
                left = round(x + dx - width(text) / 2)
                canvas.write(left, top + int(y) + 2, text, GRAY)
                if text.startswith("●"):
                    canvas.write(left, top + int(y) + 2, "●", ACCENT)
            if self.wordy:
                canvas.write(round(x - width(more) / 2), top + int(y) + 3, more, FAINT)
