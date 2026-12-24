"""The guide. Shows what each state looks like, with the same pictures as the real aquarium."""
from __future__ import annotations

from . import fish as art
from .draw import ACCENT, GRAY, Canvas, fit, width
from .lang import MAC, tr
from .procs import AWAKE, PAUSED, SOUND, Proc
from .world import Creature, World

# If the caption is [(text, cells to the side)], each fish gets its own.
# (caption, [(body size, cells to the side, rows down, process state)])
PAGES = (
    (tr("크기는 메모리", "Size = memory"), [("fish", 0, -5, 0.4, {}), ("fish", 3, 3, 0, {})]),
    (tr("색은 CPU", "Color = CPU"), [("fish", 0, -5, 0.4, {"cpu": 2}), ("fish", 0, 0, 0.4, {"cpu": 40}), ("fish", 0, 5, 0.4, {"cpu": 100, "toil": 1})]),
    (tr("떼는 같은 앱", "School = app"), [("fish", 2, 2.5, 0, {"path": "nine"}), ("mate", 0, -5, -0.7, {"path": "nine"}), ("mate", 0, -6.5, 0.6, {"path": "nine"})]),
    (tr("포트를 연 서버", "Server (port)"), [("crab", 1, 0, 0.3, {})]),
    (tr("Docker 컨테이너", "Docker boxes"), [("fish", 1, 0, 0.6, {"path": "docker"})]),
    (tr("느리게 도는 것", "Slowed down"), [("fish", 1, 0, 0, {"slow": True})]),
    (tr("시스템, 셸", "System, shell"), [("jelly", 0, -5, 0, {}), ("snail", 0, 4.5, 0.3, {})]),
    (tr("인터넷 쓰는 중", "Using network"), [("fish", 1, -4, 0, {"net": (3e6, 0)})]),
    (tr("디스크와 그래픽", "Disk and GPU"), [("fish", 1, -4.5, -0.8, {"disk": (0, 2e7), "path": "e"}), ("fish", 1, 4, 0, {"gpu": 80, "path": "d"})]),
    ([(tr("소리", "Sound"), -4), (tr("●마이크", "●mic"), 4)], [("fish", 1, -4, 0.4, {"holds": (SOUND,)}), ("fish", 1, 4, 0.4, {})]),
    ((tr("맥을 못 자게 함", "Keeps Mac awake") if MAC else tr("못 자게 붙잡음", "Keeps it awake")), [("fish", 1, -2, 0, {"holds": (AWAKE,), "path": "fish"})]),
    (tr("혼자 남은 고아", "Orphans"), [("fish", 1, -5, 0.4, {"orphan": True, "path": "fish"}), ("snail", 0, 5, 0.8, {"orphan": True})]),
    (tr("멈춘 것", "Stopped"), [("fish", 1, 0, 0, {"stat": "T", "path": "f"})]),
    (tr("디스크를 기다림", "Waiting on disk"), [("fish", 1, 0, 0, {"stat": "U"})]),
    (tr("안 치워진 좀비", "Zombie"), [("bone", 0, 0, 0, {})]),
)
COLUMNS, TALL = 5, 5            # Five across, five rows each


class Guide(World):
    """An aquarium where fish stay in place and only wag their tails. No water, no sand."""
    DEEP = 9
    boxes = ("", ""), ("", PAUSED), ("", "")

    def __init__(self, cols: int, rows: int) -> None:
        super().__init__(cols, rows, 0, seed=1)
        self.season = None
        pid = 0
        for i, (_, crowd) in enumerate(PAGES):
            x, y = self.middle(i)
            boss = None
            for kind, size, dx, dy, state in crowd:
                pid += 1
                p = Proc(pid, 1, 0, 0, state.get("cpu", 1.0), state.get("stat", "S"), 0.0, state.get("path", "game"), "", state.get("path", "game"),
                         orphan=state.get("orphan", False), slow=state.get("slow", False), net=state.get("net", (0.0, 0.0)), holds=state.get("holds", ()),
                         disk=state.get("disk", (0.0, 0.0)), gpu=state.get("gpu", 0.0))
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
        gap = max(0, self.h - TALL * 3) // 4
        return (i % COLUMNS + 0.5) * self.w / COLUMNS, max(0, self.h - TALL * 3 - gap * 2) // 2 + i // COLUMNS * (TALL + gap) + 2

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
        for i, (words, _) in enumerate(PAGES):
            x, y = self.middle(i)
            for text, dx in [(words, 0)] if isinstance(words, str) else words:
                text = fit(text, self.w // COLUMNS - 1)
                left = round(x + dx - width(text) / 2)
                canvas.write(left, top + int(y) + 2, text, GRAY)
                if text.startswith("●"):
                    canvas.write(left, top + int(y) + 2, "●", ACCENT)
