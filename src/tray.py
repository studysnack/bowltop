"""The small aquarium next to the clock on Linux and Windows. On a Mac it is bar/bar.swift.

Here is what doesn't depend on the system: the picture, what the menu says and what its rows do. tray_linux.py and tray_windows.py show them.
A tray icon is a small square, so it holds the water (memory) and one fish (the busiest program). A yellow light means a server was left behind."""
from __future__ import annotations

import math
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

from . import VERSION
from .draw import fit, width
from .lang import LANG, WINDOWS, tr
from .only import tidy
from .procs import Proc, clean, descendants, unslow
from .term import notify
from .why import reasons
from .world import ago, size

BODIES = (("###.", "####", "###."), ("...##...", ".#####..", "#######.", "####-x##", "########", ".#####.."))          # The same as the two smaller ones in bar.swift
TAILS = ((1, ("#", ".", "#")), (3, ("#..", "##.", ".##", "##.", "#..")))
EVERY, SOON = 8.0, 2.0        # How often to measure, and how often while the menu is open (seconds)


def mix(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def heat(cpu: float) -> tuple:
    """From blue-gray to coral as CPU use grows."""
    stops = ((0, (0x7E, 0x92, 0xA5)), (0.45, (0xB4, 0xBA, 0xB8)), (0.75, (0xE2, 0xB4, 0x8A)), (1, (0xE0, 0x7A, 0x55)))
    at = min(1.0, math.sqrt(max(0.0, cpu) / 100))
    return next(mix(low, high, (at - a) / (b - a)) for (a, low), (b, high) in zip(stops, stops[1:]) if at <= b)


def spots(fish: int, left: bool, wag: bool) -> list[tuple[int, int, str]]:
    """The dots of one fish: (x, y, what). # is the body, b the belly, x the eye."""
    body, (row, tail) = BODIES[fish], TAILS[fish]
    shift, start = len(tail[0]) - (fish > 0), max(0, row - len(tail) // 2) + (not wag) if fish else 0
    out = [(i, start + j, "#") for j, line in enumerate(tail) for i, c in enumerate(line) if c == "#"]
    out += [(i + shift, j, "x" if c == "x" else "b" if fish and j >= len(body) - 2 else "#") for j, line in enumerate(body) for i, c in enumerate(line) if c != "."]
    wide = len(body[0]) + shift
    return [(wide - 1 - x, y, c) for x, y, c in out] if left else out


class Tank:
    """The picture. n dots wide and high, where one dot may be several pixels."""

    def __init__(self) -> None:
        self.level, self.cpu, self.name, self.light = 0.5, 0.0, "", False
        self.x, self.left, self.beat, self.time = 0.4, False, 0.0, 0.0       # x is 0-1, so it holds for any size

    def stock(self, level: float, name: str, cpu: float, light: bool) -> None:
        self.level, self.name, self.cpu, self.light = level, name, cpu, light

    def step(self, dt: float) -> None:
        """Moves at most one dot a second, two when very busy."""
        self.time += dt
        self.beat += dt * (0.12 + min(0.75, self.cpu / 160))
        self.x += (-1 if self.left else 1) * dt * (0.03 + min(0.14, self.cpu / 1000))
        if not 0 <= self.x <= 1:
            self.x, self.left = max(0.0, min(1.0, self.x)), self.x > 1

    def top(self, n: int) -> int:
        """The row where the water starts."""
        return max(3, min(n - 6, n - 2 - round((n - 4) * min(1.0, self.level))))

    def look(self, n: int) -> tuple:
        """If this is the same, so is the picture."""
        fish = int(self.cpu >= 40 and self.top(n) <= n - 9)      # In shallow water the big one would stick out
        return n, fish, round(self.x * max(1, n - 4 - (10 if fish else 5))), self.left, int(self.beat * 2) % 2, round(self.level * n), int(self.time / 3) % 4, heat(self.cpu), self.light, bool(self.name)

    def picture(self, wide: int) -> bytes:
        """RGBA, from the top left. wide is in pixels."""
        dot = max(1, wide // 16)
        n = wide // dot
        _, fish, x, left, wag, level, wave, ink, light, someone = self.look(n)
        dots: dict[tuple, tuple] = {}
        glass, water, deep = (0x8C, 0x94, 0x9E, 255), (0x5B, 0x93, 0xB8, 255), (0x5B, 0x93, 0xB8, 96)       # Seen on light and dark panels alike
        top = self.top(n)
        for i in range(1, n - 1):
            y = top + ((i // 3 + wave) % 4 == 0)
            dots[i, y] = water
            for j in range(y + 1, n - 1):
                dots[i, j] = deep
        for j in range(1, n - 1):
            dots[0, j] = dots[n - 1, j] = glass
        for i in range(1, n - 1):
            dots[i, n - 1] = glass
        body = spots(fish, left, bool(wag))
        tall = 7 if fish else 3
        base = max(1, min(n - 1 - tall, top + 2 + (n - 1 - top - 2 - tall) // 2))
        ink = ink if someone else (0x6B, 0x78, 0x84)
        for i, j, c in body:
            dots[2 + x + i, base + j] = (0x1E, 0x25, 0x2D, 255) if c == "x" else (*(mix(ink, (0xF2, 0xF0, 0xEA), 0.35) if c == "b" else ink), 255)
        if light:
            for i, j in ((3, 0), (2, 0), (3, 1), (2, 1)):
                dots[n - 1 - i, j] = (0xF2, 0xC1, 0x4E, 255)
        rows = [b"".join(bytes(dots.get((i, j), (0, 0, 0, 0))) * dot for i in range(n)) for j in range(n)]
        pad = b"\0\0\0\0" * (wide - n * dot)
        out = b"".join((row + pad) * dot for row in rows)
        return out + b"\0\0\0\0" * wide * (wide - n * dot)


@dataclass
class Row:
    """One row of the menu. Without a key it is only to be read."""
    text: str = ""                                             # Empty for a dividing line
    key: tuple = ()
    kids: list = field(default_factory=list)
    mark: tuple = ()                                           # What tells it from another with the same text, if anything does


@dataclass
class Group:
    """One program and everything that belongs to it."""
    name: str
    uid: int
    procs: list[Proc]

    @property
    def cpu(self) -> float:
        return sum(p.cpu for p in self.procs)

    @property
    def mb(self) -> float:
        return sum(p.mb for p in self.procs)

    @property
    def tops(self) -> list[Proc]:
        """Those not started by another of them. The rest go along."""
        pids = {p.pid for p in self.procs}
        return [p for p in self.procs if p.ppid not in pids]


def named(server: Proc) -> str:
    """As in "node :3000". Kept short, because a menu grows as wide as its longest row."""
    return f"{server.title if len(server.title) <= 28 else server.title[:27] + '…'} :{server.ports[0]}"


def brief(place: str, room: int = 40) -> str:
    """The end of a long folder, which tells more than its start."""
    if width(place) <= room:
        return place
    parts = place.split("/")
    while len(parts) > 1 and width("/".join(parts)) > room - 2:
        parts.pop(0)
    return "…/" + fit("/".join(parts), room - 2)


def groups(procs: list[Proc]) -> list[Group]:
    """The busiest first."""
    found: dict[tuple, Group] = {}
    for p in procs:
        if not p.zombie:
            found.setdefault((p.app, p.uid), Group(p.app, p.uid, [])).procs.append(p)
    return sorted(found.values(), key=lambda g: (-round(g.cpu), -g.mb, g.name))


def forgotten(procs: list[Proc], uid: int) -> list[tuple[Proc, Proc]]:
    """Servers whose starter is gone, as (what to close, what holds the port). npm goes on without a port of its own, and the one under it has it. A database may be left on purpose, as in App.suspects."""
    out = []
    for p in procs:
        if p.orphan and p.uid == uid and not p.system and not p.zombie and not p.database:
            server = next((q for q in [p, *descendants(procs, p.pid)] if q.server), None)
            if server:
                out.append((p, server))
    return sorted(out, key=lambda pair: pair[1].ports[0])


class Tray:
    """Measures in the background and answers the menu. The system's part draws whenever it likes and never waits for this."""

    def __init__(self, source, launch) -> None:
        self.source, self.launch = source, launch               # launch opens the big aquarium
        self.tank, self.sample, self.open = Tank(), None, False
        self.left: list[tuple[Proc, Proc]] = []
        self.slowed: dict[tuple, Proc] = {}
        self.brood: dict[tuple, list] = {}                      # What was under each of those, and slowed along with it
        self.asked: set[tuple] = set()                          # Asked to close. If still here, the next time is by force
        self.under: dict[tuple, tuple] = {}                     # What was asked to close and held a port only through a child: that child, by force or not, and when
        self.hurry = 0.0                                        # Until when to look often, to show soon that something is gone
        self.places: dict[tuple, str] = {}
        self.over = threading.Event()
        self.jobs: queue.Queue = queue.Queue()
        self.worker = threading.Thread(target=self.work, daemon=True)

    def start(self) -> None:
        self.worker.start()

    def work(self) -> None:
        while not self.over.is_set():
            try:
                self.measure()
            except Exception:                                    # noqa: BLE001 - one bad reading must not end it
                pass
            try:
                job = self.jobs.get(timeout=SOON if self.open or time.monotonic() < self.hurry else EVERY)
                if job:
                    job()
                    time.sleep(0.4)                              # Measured again right after, so give it a moment to show
            except queue.Empty:
                pass
            except Exception:                                    # noqa: BLE001
                notify(tr("That didn't work"))

    def measure(self) -> None:
        sample = self.source.sample()
        sample.procs = [p for p in sample.procs if p.pid != self.source.me]
        here = {p.key: p for p in sample.procs if not p.zombie}
        self.asked &= here.keys()
        self.inherit(sample.procs, here)
        self.follow(here)
        left = forgotten(sample.procs, self.source.uid)
        self.places = {q.key: self.places.get(q.key) or tidy(self.source.folder(q)) for _, q in left}
        self.left, self.sample = left, sample                    # Swapped in whole, because the other thread reads them
        busy = groups(sample.procs)[:1]
        self.tank.stock(sample.mem_used / max(1, sample.mem_total), busy[0].name if busy and busy[0].cpu >= 0.5 else "", busy[0].cpu if busy else 0.0, bool(left))

    def inherit(self, procs: list[Proc], here: dict) -> None:
        """What was slowed along with something stays slow after that, or what joined them, has ended. From then on it is remembered on its own. As in App.inherit."""
        slowed = {k: p for k, p in self.slowed.items() if k in here}
        under = {q.key for p in slowed.values() for q in [p, *descendants(procs, p.pid)]}        # The one in between may end as well, and then the top no longer leads to it
        left = {p.pid: p for key in self.slowed for k in self.brood.get(key, ()) if k not in under and (p := here.get(k)) and p.slow}
        self.slowed = {**slowed, **{p.key: p for p in left.values() if p.ppid not in left}}
        self.brood = {k: [p.key for p in descendants(procs, p.pid) if p.uid == self.source.uid and not p.system] for k, p in self.slowed.items()}

    def follow(self, here: dict) -> None:
        """A shell or npm may end without telling the server under it, which was the one the user meant. So that is asked as well."""
        now = time.monotonic()
        for key, (server, force, when) in list(self.under.items()):
            if server.key not in here or now - when > 30:        # Much later it has nothing to do with our asking
                del self.under[key]
            elif key not in here and now - when > 1.5:           # It may be on its way out already
                del self.under[key]
                if here[server.key].database:                   # It has turned into one since
                    continue
                self.asked |= {k for k, problem in self.source.kill_all([server], force).items() if not problem}

    def tip(self) -> str:
        """What hovering says."""
        if self.sample is None:
            return "bowltop"
        if self.left:
            _, server = self.left[0]
            more = len(self.left) - 1
            return f"bowltop · {named(server)} " + (tr("and {count} more left behind", count=more) if more else tr("was left behind"))
        return f"bowltop · CPU {self.sample.cpu:.0f}%" + (f" · {self.tank.name}" if self.tank.name else "")

    def rows(self) -> list[Row]:
        sample = self.sample
        if sample is None:
            return [Row(tr("  Filling the tank…").strip()), Row(), *self.last()]
        gb = 1 << 30
        out = [Row(tr("CPU {cpu:.0f}%   RAM {used:.0f}/{total:.0f}GB", cpu=sample.cpu, used=sample.mem_used / gb, total=sample.mem_total / gb))]
        out += [Row("● " + r.what) for r in reasons(sample, {}) if r.level]
        if self.left:
            out += [Row(), Row(tr("Left behind"))]
            for root, server in self.left[:6]:
                place, now = self.places.get(server.key, ""), time.time()
                facts = [Row(brief(place))] * bool(place not in ("", "/")) + [Row(tr("Running for {time}", time=ago(now - root.start)))]
                facts += [Row(tr("Asked to quit, but it's still running"))] * ({root.key, server.key} <= self.asked)
                out.append(Row(named(server), kids=[*facts, Row(), *[Row(tr("Open in the browser"), ("browse", server.ports[0]))] * (not server.database)] + self.closing([root], server), mark=(root.key, server.ports[0])))
        out.append(Row())
        for g in groups(sample.procs)[:6]:
            tops = g.tops
            reason = next((why for p in tops if (why := self.source.protected(p, sample.procs))), None)
            out.append(Row(f"{clean(g.name)[:28]}   {g.cpu:.0f}%   {size(g.mb)}", kids=[Row(reason)] if reason else self.slowing(tops) + self.closing(tops), mark=(g.name, g.uid)))
        return [*out, Row(), *self.last()]

    @staticmethod
    def last() -> list[Row]:
        return [Row(tr("Open the big aquarium"), ("big",)), Row(tr("Remove from the tray"), ("bye",))]

    def slowing(self, procs: list[Proc]) -> list[Row]:
        if ours := [p.key for p in procs if p.key in self.slowed]:         # Another of the same name may be slow for a reason of its own
            return [Row(tr("Back to full speed"), ("fast", *ours))]
        if any(self.source.sticky(p) for p in procs):           # Linux wouldn't let us undo it, and a menu is no place to explain that
            return []
        return [Row(tr("Slow down"), ("slow", *(p.key for p in procs)))]

    def closing(self, procs: list[Proc], server: Proc | None = None) -> list[Row]:
        """Asks once more before killing, and the first answer is not to. server is what the row of something left behind is about."""
        keys = tuple(p.key for p in procs)
        force = all(k in self.asked for k in (*keys, server.key if server else keys[0]))              # One opened since then hasn't been asked yet
        how = "force" if force else "kill"
        return [Row(tr("Force kill") if force else tr("Kill"), kids=[Row(tr("Unsaved work may be lost")), Row(tr("Don't kill"), ("no",)), Row(tr("Kill it"), ("left", how, named(server), *keys) if server else (how, *keys))])]

    def do(self, key: tuple) -> None:
        """What a click on a row does. Leaving is up to the system's part."""
        what, *keys = key
        if what == "big":
            self.launch()
        elif what == "browse":
            from .term import browse
            browse(f"http://localhost:{keys[0]}", [])
        elif what in ("kill", "force", "slow", "fast"):
            self.jobs.put(lambda: self.act(what, keys))
        elif what == "left":
            self.jobs.put(lambda: self.act(keys[0], keys[2:], keys[1]))

    def act(self, what: str, keys: list, name: str = "") -> None:
        procs = [p for p in (self.sample.procs if self.sample else ()) if p.key in keys]
        if name:                                                 # A shell may have gone on to start something else since the menu was opened
            procs = [p for p in procs if any(root.key == p.key and named(server) == name for root, server in self.left)]
        if what in ("kill", "force"):
            self.hurry = time.monotonic() + 12
            told = self.source.kill_all(procs, what == "force") if procs else {}
            self.asked |= {k for k, problem in told.items() if not problem}
            self.asked |= {server.key for root, server in self.left if root.key in self.asked and root.key in told}
            self.under.update({root.key: (server, what == "force", time.monotonic()) for root, server in self.left if root.key != server.key and root.key in told and not told[root.key]})
        else:
            told = {p.key: self.source.slow(p, what == "slow") for p in procs}
            for p in procs:
                if what == "slow" and not told[p.key]:
                    self.slowed[p.key] = p
                    self.brood[p.key] = [q.key for q in descendants(self.sample.procs, p.pid) if q.uid == self.source.uid and not q.system]       # It may end before the next look
                elif what == "fast" and not told[p.key]:
                    self.slowed.pop(p.key, None)
        problem = next((why for why in told.values() if why), None) or (None if procs else tr("It's already gone"))
        if problem:
            notify(problem)

    def look(self) -> None:
        """Measures again now, as when the menu opens."""
        self.jobs.put(None)

    def close(self) -> None:
        """Once this is gone there is nowhere to undo it, so what was slowed here goes back to full speed."""
        self.over.set()
        if self.worker.is_alive():                               # It may be slowing something down right now
            self.jobs.put(None)
            self.worker.join(3)
        unslow(self.source, list(self.slowed.values()), self.brood, self.sample.procs if self.sample else [])
        self.source.close()


def again() -> list[str]:
    """The command that starts this very bowltop."""
    name = os.path.abspath(sys.argv[0])
    if getattr(sys, "frozen", False):
        return [sys.executable]
    if WINDOWS and not name.endswith((".py", ".pyw")):           # pip makes a small exe there, and leaves .exe out of the name
        return [name if name.lower().endswith(".exe") else name + ".exe"]
    return [sys.executable, name]


def front():
    """The part of this system."""
    if WINDOWS:
        from . import tray_windows as part
    else:
        from . import tray_linux as part
    return part


def tray(what: str) -> int:
    """on puts it in the tray and returns, off takes it away, stay is the one that stays."""
    part = front()
    if what == "stay":
        from .procs import RealSource
        shown = Tray(RealSource(), lambda: part.launch(again()))
        return part.run(shown)
    if what == "off":
        print(tr("Removed from the tray") if part.leave() else tr("It isn't in the tray"))
        return 0
    problem = part.missing()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    there = part.running()
    if there and there != VERSION:                               # Left from before an upgrade. It puts back what it slowed as it goes
        part.leave()
    elif there:
        print(tr("It's already in the tray. To remove it, click it and choose 'Remove from the tray', or run --bar off"))
        return 0
    part.spawn([*again(), "--bar", "stay"])
    for _ in range(50):                                          # Say it is there only once it is
        time.sleep(0.2)
        if part.running() == VERSION:                           # An older one may not have left
            print(tr("It's in the tray now, and stays when you close the terminal") + part.hint())
            return 0
    print(tr("It couldn't be put in the tray"), file=sys.stderr)
    return 1


def quiet(command: list[str], **more) -> subprocess.Popen:
    """Starts something that goes on by itself after this ends."""
    return subprocess.Popen(command, env={**os.environ, "BOWLTOP_LANG": LANG}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **more)
