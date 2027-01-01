"""Looking back. While open, it notes the aquarium as numbers every 5 seconds and shows it again as it was. Nothing is saved to a file."""
from __future__ import annotations

import math
import random
import struct
from collections import deque
from dataclasses import dataclass, replace

from . import dots
from . import fish as art
from .draw import ACCENT, Canvas
from .only import Only, Tree
from .procs import Proc, Sample, choose
from .world import World, always, contour

GAP, KEEP, MOST = 5.0, 6 * 3600, 64         # Every how many seconds, for how long, and up to how many fish
ROW = struct.Struct("<I9fc")                # Face number, CPU, memory, network x2, disk x2, GPU, power, time used, state
BOAT = ("....#....", "....##...", "....###..", "....#....", "#########", ".#######.")


@dataclass
class Then(Sample):
    """The sample from a past time. Not everything is noted, so CPU and the number of fish are the ones counted then."""
    whole: float = 0.0
    count: int = 0
    at: float = 0.0

    @property
    def cpu(self) -> float:
        return self.whole


def busiest(procs: list[Proc]) -> list[tuple[float, str, list[Proc]]]:
    """Grouped by app, highest CPU first."""
    apps: dict[str, list[Proc]] = {}
    for p in procs:
        apps.setdefault(p.app if p.app in p.title or p.bundled else p.title, []).append(p)
    return sorted(((sum(p.cpu for p in ps), name, ps) for name, ps in apps.items()), key=lambda row: (-row[0], row[1]))


class Tape:
    def __init__(self, uid: int) -> None:
        self.uid = uid
        self.frames: deque = deque()                # (when, CPU, other values, how many, packed rows)
        self.faces: dict[int, Proc] = {}            # What rarely changes is written only once
        self.known: dict[tuple, int] = {}
        self.last: dict[int, float] = {}
        self.shown: set = set()
        self.next = 0
        self.due = 0.0                              # When to write next
        self.only: Only | None = None               # Show only this. The wave and the aquarium follow it
        self.part: tuple = None, [], None           # (when it was noted, their CPU in each frame, their family)

    def add(self, sample: Sample, now: float, near: set = frozenset()) -> None:
        if self.frames and self.frames[-1][0] <= now < self.due:
            return
        self.due = max(self.due, now - GAP / 2) + GAP if self.frames and now >= self.frames[-1][0] else now + GAP      # GAP on average, even when samples don't line up with it
        kept = {p.key: p for p in choose(sample.procs, MOST, self.uid, self.shown, set(), now)}
        for much, enough in ((lambda p: p.cpu, 5), (lambda p: sum(p.disk), 1e7), (lambda p: sum(p.net), 1e6), (lambda p: p.gpu, 5)):       # Doesn't miss small ones that were briefly busy, or why it was slow couldn't be told later
            for p in sorted(sample.procs, key=much, reverse=True)[:8]:
                if much(p) > enough:
                    kept.setdefault(p.key, p)
        for p in sorted((p for p in sample.procs if p.key in near), key=lambda p: -p.mb - 3 * p.cpu)[:40]:      # Ones in "show only this" are noted even if small
            kept.setdefault(p.key, p)
        self.shown, rows = set(kept), []
        for p in kept.values():
            mark = p.key, p.holds, p.ports, p.slow, p.orphan, p.task
            if mark not in self.known:
                self.known[mark], self.next = self.next, self.next + 1
                self.faces[self.known[mark]] = p
            face = self.known[mark]
            self.last[face] = now
            state = b"T" if p.stopped else b"Z" if p.zombie else b"U" if p.waiting else b"S"
            rows.append(ROW.pack(face, p.cpu, p.rss, *p.net, *p.disk, p.gpu, p.watts, p.used, state))
        self.frames.append((now, sample.cpu, (sample.mem_used, sample.mem_total, sample.disk, sample.tight, sample.heat, sample.saving), len(sample.procs), b"".join(rows)))
        while len(self.frames) > KEEP / GAP:
            self.frames.popleft()
        if len(self.faces) > 2000 and len(self.faces) > 2 * len(self.frames[-1][4]) // ROW.size + 1000:
            self.forget()

    def forget(self) -> None:
        """Throws away faces that no longer appear in any frame."""
        oldest = min(f[0] for f in self.frames)               # The clock may have been set back in between
        self.last = {i: at for i, at in self.last.items() if at >= oldest}
        self.faces = {i: p for i, p in self.faces.items() if i in self.last}
        self.known = {mark: i for mark, i in self.known.items() if i in self.last}

    def find(self, when: float) -> int:
        """The number of the frame closest to that time."""
        return min(enumerate(self.frames), key=lambda f: abs(f[1][0] - when), default=(0,))[0]        # Looks at all, because the clock may have been set back in between

    def show(self, i: int) -> Then:
        at, cpu, (used, total, disk, tight, heat, saving), count, rows = self.frames[i]
        procs = []
        for face, load, rss, down, up, read, wrote, gpu, watts, spent, state in ROW.iter_unpack(rows):
            procs.append(replace(self.faces[face], cpu=load, rss=int(rss), net=(down, up), disk=(read, wrote), gpu=gpu, watts=watts, used=spent, stat=state.decode()))
        return Then(procs, used, total, disk, tight, heat, saving, whole=cpu, count=count, at=at)

    def mine(self) -> tuple[list[float], Tree | None]:
        """CPU of each frame. For "show only this", of just those (one core is 100), and their family."""
        if self.only is None:
            return [f[1] for f in self.frames], None
        now = self.only, self.frames[-1][0] if self.frames else 0, len(self.frames)
        if self.part[0] != now:
            tree = self.only.recall(list(self.faces.values()))
            faces = {i for i, p in self.faces.items() if p.key in tree.inside}
            self.part = now, [sum(row[1] for row in ROW.iter_unpack(f[4]) if row[0] in faces) for f in self.frames], tree
        return self.part[1:]

    def levels(self, wide: int) -> list[float]:
        """The whole recording in wide cells. If one cell covers several frames, the busiest is kept."""
        n, loads = len(self.frames), self.mine()[0]
        if n < 2:
            return [loads[0] if loads else 0.0] * wide
        out = []
        for x in range(wide):
            a, b = x * (n - 1) / wide, (x + 1) * (n - 1) / wide
            inside = loads[math.ceil(a):math.floor(b) + 1]
            if inside:
                out.append(max(inside))
            else:
                i = int(a)
                out.append(loads[i] + (loads[i + 1] - loads[i]) * ((a + b) / 2 - i))
        return out

    def peaks(self) -> list[int]:
        """The tops of the big waves, newest first."""
        loads = self.mine()[0]
        if not loads:
            return []
        usual, found = sorted(loads)[len(loads) // 2], []
        for i in sorted(range(len(loads)), key=lambda i: -loads[i]):
            if loads[i] < max(15.0, usual * 1.4, max(loads) * 0.35) or len(found) >= 9:
                break
            if all(min(loads[min(i, j):max(i, j) + 1]) < loads[i] * 0.7 for j in found):      # It is another wave only if there is a dip in between
                found.append(i)
        return sorted(found, reverse=True)

    def lately(self, now: float) -> int | None:
        """The busy time that just passed. Only if it lasted over 20 seconds and has gone quiet."""
        loads = [f[1] for f in self.frames]
        calm = sum(loads[-4:]) / max(1, len(loads[-4:]))
        end = len(loads) - 1
        while end >= 0 and loads[end] < max(35.0, calm * 2) and now - self.frames[end][0] < 1200:
            end -= 1
        if end < 0 or not 20 <= now - self.frames[end][0] < 1200:
            return None
        start = end
        while start > 0 and loads[start - 1] >= max(30.0, calm * 2):
            start -= 1
        if self.frames[end][0] - self.frames[start][0] < 20:
            return None
        return max(range(start, end + 1), key=lambda i: loads[i])

    def rehearse(self, sample: Sample, now: float) -> None:
        """The made-up last 45 minutes for practice mode."""
        rng, count = random.Random(4), 540
        tide = [0.0] * 4
        for i in range(count):
            at, back = now - (count - i) * GAP, (count - i) * GAP / 60                   # back is how many minutes ago
            tide = [t * 0.93 + rng.gauss(0, 0.12) for t in tide]
            calm = 0.3 + 0.7 * max(0.0, 1 - back / 6) ** 2
            procs = [replace(p, cpu=max(0.0, p.cpu * (calm + 0.15 * tide[k % 4]))) for k, p in enumerate(sample.procs) if p.start < at]
            for name, middle, half, many, load in (("clang", 19, 4.2, 7, 96), ("mds_stores", 32, 2.6, 1, 310), ("ffmpeg", 40, 2.8, 1, 620)):
                if abs(back - middle) < half:
                    swell = math.cos((back - middle) / half * math.pi / 2) ** 2          # Rises and falls gently, so the surface is a round wave
                    path = f"/usr/bin/{name}" if name != "ffmpeg" else "/opt/homebrew/bin/ffmpeg"
                    procs += [Proc(9000 + middle * 10 + k, 1, self.uid, 260_000, load * swell * rng.uniform(0.97, 1.0), "R", now - (middle + half) * 60 - 5, path, name, name, watts=load * swell * 0.06) for k in range(many)]
            self.add(replace(sample, procs=procs), at)


class Past(World):
    """The aquarium of a past time. The surface is the whole recording, and the boat on it is the time being shown."""

    def __init__(self, cols: int, rows: int, uid: int, tape: Tape) -> None:
        self.tape, self.where = tape, 0
        self.loads: tuple = None, []
        super().__init__(cols, rows, uid, seed=1)

    def resize(self, cols: int, rows: int) -> None:
        super().resize(cols, rows)
        if rows >= 14:
            self.surface = 5 if rows >= 20 else 4   # Where the boat floats
        if self.sample:
            self.lanes(True)

    def weigh(self, apps, now) -> None:
        pass

    def sweat(self, procs, now) -> None:
        self.toiled = {p.key: now - p.start for p in procs if always(p, now) and now - p.start >= 300}

    def visit(self, i: int) -> None:
        """Goes to that time. What wasn't there vanishes without playing dead, and what was there appears in its place."""
        if abs(i - self.where) > max(3, len(self.tape.frames) // 60):            # A long jump places everything anew
            self.creatures = {}
        self.where, then, tree = i, self.tape.show(i), self.tape.mine()[1]
        if tree or self.only is not None:
            self.focus(tree.inside if tree else None, up=tree.up if tree else {})
        here = {p.key for p in then.procs}
        self.creatures = {k: c for k, c in self.creatures.items() if k in here and c.state == "swim"}
        old = set(self.creatures)
        self.update(then, now=then.at)
        self.creatures = {k: c for k, c in self.creatures.items() if c.state != "leave"}
        for c in sorted(self.creatures.values(), key=lambda c: c.boss is not None):      # Leaders first
            if c.key in old:
                continue
            boss = self.creatures.get(c.boss)
            c.state, c.since = "swim", 1.0
            c.x = boss.x + c.slot[0] if boss else self.w * (c.span[0] + (c.span[1] - c.span[0]) * (0.25 + 0.5 * c.seed))
            c.y = self.ground(c) if c.floor else c.home
        self.bubbles, self.splashes = [b for b in self.bubbles if b[1] > self.surface], []

    @property
    def helm(self) -> float:
        """The dot the boat is at."""
        return self.where / max(1, len(self.tape.frames) - 1) * (self.w * 2 - 1)

    def heights(self) -> list[int]:
        wide, tall = self.w * 2, self.surface * dots.TALL
        key = self.tape.only, len(self.tape.frames), self.tape.frames[-1][0], wide
        if self.loads[0] != key:
            self.loads = key, self.tape.levels(wide)
        loads = self.loads[1]
        high = (min(6.0, tall - 10.5) if tall >= 16 else tall - 3.5) / max(40.0, *loads)
        return [max(0, min(tall - 1, round(tall - 2 - load * high + 0.6 * math.sin(x / 7 + self.time)))) for x, load in enumerate(loads)]

    def water(self) -> list[tuple[int, int]]:
        return contour(self.heights())

    def draw(self, canvas: Canvas, selected, names=True, top: int = 0, lit: set = frozenset()) -> None:
        super().draw(canvas, selected, names, top, lit)
        wide, x = len(BOAT[0]), round(self.helm)
        left = max(0, min(self.w * 2 - wide, x - wide // 2))
        low = min(self.heights()[left + 2:left + wide - 2] or [8])
        for i, j, bits in art.grid((left + a, max(0, low - len(BOAT) + 1) + b) for b, row in enumerate(BOAT) for a, dot in enumerate(row) if dot == "#"):
            if 0 <= j < self.h:
                canvas.write(i, j + top, dots.GLYPHS[bits], ACCENT)
