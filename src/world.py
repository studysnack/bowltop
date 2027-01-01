"""The world inside the aquarium. The rules for how processes appear, move and vanish."""
from __future__ import annotations

import math
import random
import time
from collections import deque
from dataclasses import dataclass, field

from . import dots
from . import fish as art
from .draw import ACCENT, FAINT, FROZEN, GRAIN, GRAY, ICE, LAMP, LEAF, PAST, SAND, SHELL, SPARK, WATER, Canvas, fit, heat, ink, pale, width
from .season import CHESTS, box, layers, season, shell
from .lang import MAC, WINDOWS, tr
from .procs import PAUSED, BUSY_DISK, BUSY_GPU, BUSY_NET, EPHEMERAL, SHELLS, Proc, Sample, choose, gather, leader_of, AWAKE, MIC, NAP, SOUND

TIERS = {True: (110, 400, 1100), False: (60, 260)}       # MB. Where the body size of leaders and followers grows
MUG = ink("D9CDB8")
MOSS = ink("7E9A62")                   # Moss on the back of something left running for long
DAY = 86400
BOX = ink("B9895C")                    # The containers a whale carries
SWELL = 400                         # Memory must grow by at least this much (MB) to be mentioned
TOIL = 300                          # Busy without a break for this long (seconds), and it sweats
FOAM = ink("9FB3BF")          # Bubbles from the treasure chest. Not blue, which is the network
CALM = {"jelly": ink("7D7A93"), "snail": ink("8A8172"), "bone": FAINT, "crab": ink("B08D7C")}
FLOOR = ("snail", "crab")        # Those that live on the floor
ASLEEP = ink("4C5967")
HISTORY = 0.5        # The time one dot on the surface stands for (seconds)

BOB = ("..##..", ".####.", "######", "######", ".####.", "..##..")       # The float that marks something being waited for. The top two rows are above water

COUNT = bytes(bin(n).count("1") for n in range(256))


@dataclass
class Creature:
    proc: Proc
    kind: str                       # fish, jelly, snail, crab, bone
    x: float                        # The center
    y: float
    way: int
    state: str = "swim"             # swim, born, enter, leave, dead, hooked, caught
    since: float = 0.0              # Time spent in this state
    facing: int = 0                 # The way it is facing. When way changes, it turns for a moment and then follows
    turning: float = 0.0
    phase: float = 0.0
    pace: float = 0.0               # Its speed now
    resting: bool = field(default_factory=lambda: random.random() < 0.4)       # Floating still. Different for each from the start
    spell: float = 0.0              # Until the current moving or resting ends
    sign: tuple | None = None       # The (column, row) its name tag was at
    named: tuple | None = None      # Where it was drawn just now: (column, row, width)
    mute: bool = False              # Whether a neighbor's name left no room for its tag
    tier: int = 0                   # Body size decided by memory
    slot: tuple = (0.0, 0.0)        # Which side of the leader it swims on
    reach: tuple = (0.0, 0.0)       # How far the school reaches to the leader's left and right
    size: int = 0                   # The actual body size, fitted to the room
    span: tuple = (0.0, 1.0)        # The horizontal zone the leader roams
    boss: tuple | None = None
    column: int = -1                # The zone the leader holds. It doesn't change when others come and go
    settled: bool = False
    mates: int = 1                  # The number of processes of the same app
    app_mb: float = 0.0
    laden: bool = False                 # Carrying containers
    room: int = 18                      # How many cells the name may take. Longer when the zone is wide
    apart: bool = False                 # Show only this. Even in the same app, those doing different work swim apart and carry their own names
    ports: tuple = ()               # Ports the whole school is listening on
    net: tuple = (0.0, 0.0)         # Network receive and send rates of the whole school
    disk: tuple = (0.0, 0.0)        # Disk read and write rates of the whole school
    gpu: float = 0.0                # Graphics chip share of the whole school
    holds: tuple = ()               # What the whole school holds
    cpu: float = 0.0                # CPU of the busiest one in the school. A single runaway browser tab shows on the leader's tag
    toil: float = 0.0               # How long that one has been busy without a break (seconds). 0 until TOIL is reached
    gain: float = 0.0               # Memory the whole school gained sharply within a minute (MB). 0 if it isn't growing
    home: float = 10.0
    held: int = 0                   # How many times in a row it was seen waiting on I/O
    glad: float = 0.0               # Time it stays happy after eating
    seed: float = field(default_factory=random.random)

    @property
    def key(self):
        return self.proc.key

    @property
    def alive(self) -> bool:
        return self.state not in ("dead", "caught")

    @property
    def asleep(self) -> bool:
        return self.kind not in ("snail", "bone") and self.proc.cpu < 0.1 and self.state == "swim" and self.glad <= 0

    @property
    def floor(self) -> bool:
        return self.kind in FLOOR

    @property
    def look(self) -> tuple[str, int]:
        """The picture's name and size, state included."""
        if self.kind == "snail" and self.proc.orphan:
            return "slug", 0
        if self.kind == "crab":
            return "crab", int(self.boss is None)
        if self.kind != "fish":
            return self.kind, self.size
        if self.held > 1 and not self.proc.stopped:             # Let brief moments pass
            return "puff", 0
        if self.proc.slow and self.boss is None:
            return "turtle", 0
        if self.proc.virtual and self.boss is None:
            return "whale", int(self.laden)
        return swimmer(self.proc), self.size

    def corner(self) -> tuple[int, int, int, int]:
        """Where the picture sits, in dots: left, top, width, height."""
        wide, tall = art.dots_of(*self.look)
        if self.turning:
            wide = (wide + 1) // 2
        x, y = round(self.x * 2 - wide / 2), dots.even(round(self.y * dots.TALL - tall / 2))
        return (x // 2 * 2, y // dots.TALL * dots.TALL + dots.even(dots.TALL - 3), wide, tall) if self.laden else (x, y, wide, tall)      # One cell has one color, so line it up to keep cargo and back in different cells

    def turn(self, dt: float) -> None:
        if not self.way or self.way == self.facing:
            self.turning = 0.0
            return
        self.turning += dt
        if not self.facing or self.kind != "fish" or self.state != "swim" or self.turning > 0.22:
            self.facing, self.turning = self.way, 0.0

    def place(self) -> tuple[int, int, art.Sprite]:
        """The top left cell and the picture. Movements finer than a cell are shifted inside the picture."""
        px, py, _, _ = self.corner()
        blink = (self.phase / 60 + self.seed) % 1 < 0.02
        s = art.sprite(*self.look, int(self.phase) % art.FRAMES, (self.facing or self.way) < 0,
                       (self.asleep and AWAKE not in self.holds or blink) and not self.proc.stopped,
                       self.state == "dead", px % 2, py % dots.TALL, self.turning > 0)
        return px // 2, py // dots.TALL, s

    def color(self) -> str:
        if self.state == "dead":
            return FAINT
        if self.proc.stopped:
            return FROZEN
        if self.kind != "fish" and self.proc.cpu < 30:
            return CALM[self.kind]
        if self.look[0] == "turtle":
            return SHELL                                        # Calm even when busy
        return ASLEEP if self.asleep else heat(self.proc.cpu)

    def bounds(self) -> tuple[int, int, int, int]:
        """The cells the picture touches: left, top, right, bottom."""
        px, py, wide, tall = self.corner()
        return px // 2, py // dots.TALL, (px + wide - 1) // 2, (py + tall - 1) // dots.TALL

    def tag(self) -> list[tuple[str, str]]:
        """The name tag: [(text, color), ...]. Name, school size and port, network, CPU."""
        p, social = self.proc, self.kind in ("fish", "crab")
        count = f" {self.mates}" if self.boss is None and social and self.mates > 1 else ""
        if social and self.ports and self.ports[0] < EPHEMERAL and not p.bundled:         # Ports above this are ephemeral
            count += f" :{self.ports[0]}"
        return [(fit(p.title if self.boss is not None or not social or p.alone or self.apart else p.app, max(24, self.room) if p.agent else self.room), FAINT if self.asleep else GRAY), (count, FAINT),
                (f" +{size(self.gain)}" if self.gain and self.boss is None else "", LAMP),
                (tr(" ● mic") if MIC in self.holds and self.boss is None else "", ACCENT),
                (f" {traffic(self.net)}" if max(self.net) >= BUSY_NET else "", WATER), (f" {digging(self.disk)}" if max(self.disk) >= BUSY_DISK else "", GRAIN),
                (f" GPU {self.gpu:.0f}%" if self.gpu >= BUSY_GPU else "", SPARK), (f" {self.cpu:.0f}%" if self.cpu > 60 else "", heat(self.cpu)), (f" {lasting(self.toil)}" if self.toil else "", FAINT)]

    def label(self) -> str:
        return "".join(text for text, _ in self.tag())


def swimmer(p: Proc) -> str:
    """The picture of an ordinary one that swims."""
    return "octopus" if p.agent else "seahorse" if p.database else "fish/" + art.coat_of(p.app)


def ago(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return tr("{s}s", s=s)
    if s < 3600:
        return tr("{minutes}m", minutes=s // 60)
    if s < 86400:
        return tr("{hours}h {minutes}m", hours=s // 3600, minutes=s % 3600 // 60) if s % 3600 >= 60 else tr("{hours}h", hours=s // 3600)
    return tr("{days}d {hours}h", days=s // 86400, hours=s % 86400 // 3600) if s % 86400 >= 3600 else tr("{days}d", days=s // 86400)


def size(mb: float) -> str:
    return f"{mb / 1024:.1f}GB" if mb >= 1000 else f"{mb:.0f}MB"


def always(p: Proc, now: float) -> bool:
    """Whether it was busy all along before the aquarium opened. Guessed from the CPU time used since birth."""
    return p.cpu > 60 and p.used >= max(60, 0.6 * (now - p.start))


def lasting(seconds: float) -> str:
    s = int(seconds)
    return tr("for {minutes}m", minutes=s // 60) if s < 3600 else tr("for {hours}h", hours=s // 3600) if s < 86400 else tr("for {days}d", days=s // 86400)


SIGNS = ["↓", "↑"] if MAC or WINDOWS else ["↓ ", "↑ "]        # Receiving, sending. On Linux a Korean or Japanese font may draw them over the next cell too. Words where the console can't draw arrows in one cell


def traffic(net: tuple) -> str:
    """Whichever is larger, receiving or sending."""
    down, up = net
    return SIGNS[0] + speed(down) if down >= up else SIGNS[1] + speed(up)


def digging(disk: tuple) -> str:
    read, write = disk
    return tr("read ") + speed(read) if read > write else tr("write ") + speed(write)


def speed(rate: float) -> str:
    return f"{rate / 1e6:.0f}MB/s" if rate >= 1e7 else f"{rate / 1e6:.1f}MB/s" if rate >= 1e6 else f"{rate / 1e3:.0f}KB/s"


def contour(heights) -> list[tuple[int, int]]:
    """Dots that join the heights into one unbroken line."""
    spots, before = [], None
    for x, y in enumerate(heights):
        low, high = (y, y) if before is None else (y, before) if y < before else (before, y)
        spots += [(x, k) for k in range(low, high + 1)]
        before = y
    return spots


class World:
    DEEP = 30                       # How deep the sand falls from a fish using the disk (dots)

    def __init__(self, cols: int, rows: int, uid: int, seed: int | None = None) -> None:
        self.rng = random.Random(seed)
        self.uid = uid
        self.creatures: dict[tuple, Creature] = {}
        self.bubbles: list[list[float]] = []
        self.splashes: list[list[float]] = []        # [x, time passed]
        self.snores: list[list[float]] = []          # [x, y, time since it rose]
        self.notes: list[list[float]] = []           # Notes rising from something playing sound. [x, y, time since it rose, shape]
        self.food: list[list[float]] = []            # [x, y, seed, time since it sank]
        self.net: float | None = None                # Time since the net was cast
        self.netted: dict[tuple, float] = {}         # What is in the net, and where in the net
        self.bells: set = set()                      # Notify when these end
        self.history: deque = deque(maxlen=600)      # (aquarium time, CPU)
        self.sample: Sample | None = None
        self.trails: dict[tuple, deque] = {}         # Recent CPU of each process. Kept even when it isn't in the aquarium
        self.scales: dict[tuple, deque] = {}         # One minute of (time, memory) for each school
        self.gains: dict[tuple, float] = {}          # Schools growing sharply, and by how much
        self.nap = NAP                               # A longer gap than this was sleep
        self.toils: dict[tuple, tuple] = {}          # For each busy process (when it became busy, when it was last busy)
        self.toiled: dict[tuple, float] = {}         # Those among them busy past TOIL, and for how many seconds
        self.only: set | None = None                 # Show only this. The processes to keep in the aquarium
        self.up: dict[int, int] = {}                 # Who is whose parent among them
        self.crew: dict[int, int] = {}               # Which AI runs it. Even the same git is another school if someone else runs it
        self.tide: deque = deque(maxlen=600)         # (aquarium time, CPU) of just those. One core is 100
        self.crest = 100.0                           # The CPU at which the surface is full
        self.bobs: dict[str, float] = {}             # What is being waited for, and where its float is
        self.awaited = False                         # We promised to notify when it starts
        self.hail: dict[tuple, float] = {}           # What was waited for. It comes in where its float was
        self.seen_at = 0.0
        self.time = 0.0
        self.cpu = 0.0
        self.caught = 0
        self.day: tuple = ()
        self.turn_day()
        self.gifts: list[list] = []         # Gifts or shells on the floor [row, whether big]. One for each long job that finishes
        self.open = 0.0                     # How much longer the treasure chest stays open (seconds)
        self.many = 1.0                     # How many fish to put in. 1 suits the window size
        self.resize(cols, rows)

    def resize(self, cols: int, rows: int) -> None:
        old_w, old_h = getattr(self, "w", cols), getattr(self, "h", rows)
        self.w, self.h = cols, rows
        for c in self.creatures.values():
            c.x, c.y = c.x * cols / max(1, old_w), self.ground(c) if c.floor else c.y * rows / max(1, old_h)
        self.surface = 3 if rows >= 15 else 2 if rows >= 8 else 1
        self.cap = max(3, min(64, round(max(5, min(64, cols * rows // 105)) * self.many))) if rows >= 8 else max(2, cols // 20)
        plants = random.Random(cols)
        self.weeds = []
        for at in ((0.07, 0.9) if cols < 110 else (0.05, 0.63, 0.93)):
            for k in range(plants.randint(3, 5)):
                self.weeds.append((cols * 2 * at + k * 4 - 8, plants.uniform(0.35, 1) * min(19, rows), plants.random() * 6))
        self.pebbles = [(plants.randrange(cols * 2), plants.random()) for _ in range(cols // 5)]
        self.dune = [plants.uniform(0, 6.3) for _ in range(3)]
        self._sand: tuple = None, ()
        self._slow: tuple = (None, (), ())           # Waves and weeds reused for a short while
        self._still: tuple = (None, None, {})        # the layer of water, sand and plants, kept between frames
        if self.sample:
            self.lanes(False)

    def turn_day(self) -> None:
        """Dresses the floor for the date. Asked again while open, since it may stay open past midnight."""
        if (day := time.localtime()[1:3]) != self.day:
            self.day, self.season = day, season(*day)

    @property
    def bottom(self) -> int:
        """The floor. Right below the last row."""
        return self.h

    # ------------------------------------------------------------ Taking in a new sample

    def measure(self, c: Creature) -> None:
        """Decides body size by memory. Leaves a 12% margin so it doesn't flip back and forth at a boundary."""
        mb, tiers = c.proc.mb, TIERS[c.boss is None] if c.kind == "fish" else (200,) if c.kind == "jelly" else ()
        c.tier = min(c.tier, len(tiers))
        while c.tier < len(tiers) and mb > tiers[c.tier] * 1.12:
            c.tier += 1
        while c.tier > 0 and mb < tiers[c.tier - 1] * 0.88:
            c.tier -= 1
        c.size = c.tier + (c.kind == "fish" and c.boss is None)      # Even the smallest leader is two rows high

    def weigh(self, apps: dict[tuple, list[Proc]], now: float) -> None:
        """Finds schools whose memory grew sharply within a minute and is still growing. Growth while an app is just starting is excluded."""
        self.scales = {school: self.scales.get(school) or deque() for school in apps}
        self.gains = {}
        for school, family in apps.items():
            past, mb = self.scales[school], sum(p.mb for p in family)
            past.append((now, mb))
            while past[0][0] < now - 60:
                past.popleft()
            low, high = min(m for _, m in past), max(m for _, m in past)
            opening = family[0].bundled and now - min(p.start for p in family) < 120
            if mb - low >= max(SWELL, mb * 0.2) and mb >= high * 0.97 and not opening:
                self.gains[school] = mb - low

    def sweat(self, procs: list[Proc], now: float) -> None:
        """What is busy without a break, and since when. A short breather (20 seconds) doesn't count as a rest."""
        toils = {}
        for p in procs:
            since, last = self.toils.get(p.key, (None, 0.0))
            if now - last > self.nap:                                   # Time the Mac spent asleep isn't being busy
                since = None
            if p.cpu > 60:
                toils[p.key] = since or (p.start if always(p, now) else now), now
            elif since is not None and now - last < 20:
                toils[p.key] = since, last
        self.toils = toils
        self.toiled = {k: now - since for k, (since, _) in toils.items() if now - since >= TOIL}

    def update(self, sample: Sample, pinned: set = frozenset(), now: float | None = None) -> None:
        now = time.time() if now is None else now
        first_time = self.sample is None
        news = sample is not self.sample                    # When search brings something in, the same sample comes again
        self.sample, self.cpu = sample, sample.cpu
        alive = {p.key: p for p in sample.procs}
        if news:
            self.history.append((self.time, sample.cpu))
            self.trails = {k: self.trails.get(k) or deque(maxlen=40) for k in alive}
            for k, p in alive.items():
                self.trails[k].append(p.cpu)
        shown = {k for k, c in self.creatures.items() if c.alive and c.state != "leave"}
        procs = self.inside(sample.procs)
        agents = {p.pid for p in procs if p.agent} if self.only is not None else ()
        self.crew = {p.pid: next((pid for pid in reversed(self.kin(p)[:-1]) if pid in agents), 0) for p in procs} if agents else {}
        if self.only is None:
            chosen = {p.key: p for p in choose(procs, self.cap, self.uid, shown, set(pinned), now)}
        else:
            chosen = {p.key: p for p in gather(procs, self.cap, self.uid, shown, set(pinned), now, self.w // 16, self.crew)}
            if news:
                self.tide.append((self.time, sum(p.cpu for p in procs)))

        for key, c in list(self.creatures.items()):
            if not c.alive:
                continue
            if key not in alive:
                self._set(c, "caught" if c.state == "hooked" or key in self.netted else "dead")
                continue
            c.proc = alive[key]
            if news:
                c.held = c.held + 1 if c.proc.waiting else 0
            if c.state == "hooked" or key in self.netted:
                continue
            if (kind := self.kind_of(c.proc)) != ("fish" if c.kind == "crab" else c.kind):        # It turned into a zombie while alive, or a shell became another program with exec
                c.kind, c.boss, c.tier = kind, None, 0
            if key not in chosen and c.state != "leave":
                self._set(c, "leave")
                c.way = 1 if c.x > self.w / 2 else -1
            elif key in chosen and c.state == "leave":
                self._set(c, "swim")
        parents = {p.pid: p.ppid for p in sample.procs}
        for key, p in chosen.items():
            if key not in self.creatures:
                self.creatures[key] = c = self._new(p, first_time, p.start >= self.seen_at - 3)
                if key in self.hail:
                    self._set(c, "born")
                    c.x, c.y, c.settled = self.hail.pop(key), -1, True
                elif c.state == "born" or c.kind == "snail" and not first_time and p.start >= self.seen_at - 3:
                    self.birth(c, parents)
        self.seen_at = now

        apps: dict[tuple, list[Proc]] = {}
        for p in sample.procs:
            apps.setdefault(p.school, []).append(p)
        if news:
            self.weigh(apps, now)
            self.sweat(sample.procs, now)
        if self.only is not None:
            swollen = {leader_of(apps[school]).key: gain for school, gain in self.gains.items() if school in apps}
            apps = {}
            for p in procs:
                apps.setdefault(self.school(p), []).append(p)
        schools: dict[tuple, list[Creature]] = {}
        for c in self.creatures.values():
            if c.alive:
                family, c.apart = apps.get(self.school(c.proc), [c.proc]), self.only is not None
                c.mates, c.app_mb = len(family), sum(p.mb for p in family)
                c.ports = tuple(sorted({port for p in family for port in p.ports}))
                c.net = tuple(map(sum, zip(*(p.net for p in family))))
                c.disk, c.gpu = tuple(map(sum, zip(*(p.disk for p in family)))), sum(p.gpu for p in family)
                c.gain = self.gains.get(c.proc.school, 0.0) if self.only is None else swollen.get(c.key, 0.0)
                hot = max(family, key=lambda p: p.cpu)
                c.cpu, c.toil = hot.cpu, self.toiled.get(hot.key, 0.0)
                c.holds = tuple({hold for p in family for hold in p.holds})
                if c.kind in ("fish", "crab"):
                    schools.setdefault(self.school(c.proc), []).append(c)
        for members in schools.values():
            boss = leader_of([c.proc for c in members]).key
            for c in members:
                c.boss = None if c.key == boss else boss
        self.settle(schools)
        for c in self.creatures.values():
            if c.boss:
                c.ports, c.net, c.holds, c.disk, c.gpu = c.proc.ports, c.proc.net, c.proc.holds, c.proc.disk, c.proc.gpu
                c.cpu, c.toil = c.proc.cpu, self.toiled.get(c.key, 0.0)
        for c in self.creatures.values():
            if c.alive:
                self.measure(c)
        self.lanes(first_time)

    def arrive(self, c: Creature) -> None:
        """Someone just coming in uses the side closer to its zone. Crossing a wide window takes over ten seconds."""
        middle = sum(c.span) / 2
        if c.state == "enter" and c.since == 0 and not 0 <= c.x <= self.w:
            c.way = 1 if middle < 0.49 or middle < 0.51 and c.way > 0 else -1
            c.x = -8 if c.way > 0 else self.w + 8

    def inside(self, procs: list[Proc]) -> list[Proc]:
        """What was chosen for "show only this". Everything if nothing was."""
        return procs if self.only is None else [p for p in procs if p.key in self.only]

    def school(self, p: Proc) -> tuple:
        """With "show only this", those doing different work are separate schools even in the same app."""
        return p.school if self.only is None else (p.title, self.crew.get(p.pid, 0), *p.school)

    def kin(self, p: Proc) -> tuple:
        """The PIDs from the topmost ancestor down to itself. Sorting by this keeps families together."""
        path, pid = [p.pid], self.up.get(p.pid, 0)
        while pid in self.up and pid not in path:
            path.append(pid)
            pid = self.up[pid]
        return tuple(reversed(path))

    def focus(self, keys: set | None, words: list[str] = (), fresh: bool = False, up: dict[int, int] = {}) -> None:
        """What to keep in the aquarium, and the names not running yet that get a float. fresh means we started looking at something else."""
        self.only, self.up = keys, up
        self.bobs = {w: self.bobs.get(w) or self.w * (0.5, 0.74, 0.32)[i] for i, w in enumerate(words[:3])}
        if fresh:                                           # The surface goes on from the CPU they have used up to now
            past, trails = list(self.history)[-40:], [self.trails.get(k, ()) for k in keys or ()]
            self.tide = deque(((at, sum(t[-back] for t in trails if len(t) >= back)) for back, (at, _) in zip(range(len(past), 0, -1), past)), maxlen=600)
            self.crest = 0.0
            self._slow = None, (), ()                       # Redraw the surface even while time stands still
            for c in self.creatures.values():
                c.column = -1

    def settle(self, schools: dict) -> None:
        """Schools with a listening port become crabs and go down to the floor. When the floor is short, those already there come first."""
        crawl = [m for m in schools.values() if any(c.proc.server and not (c.proc.agent or c.proc.database) for c in m)]        # AIs and databases keep their own shape
        crawl.sort(key=lambda m: (all(c.kind != "crab" for c in m), min(c.proc.start for c in m)))
        snails = sum(c.kind == "snail" and c.alive for c in self.creatures.values())
        crawl = crawl[:max(1, self.w // 18 - snails)]
        for members in schools.values():
            for c in members:
                c.kind = "crab" if members in crawl else "fish"

    def lanes(self, first_time: bool) -> None:
        """Gives each leader a zone and a row to roam so names don't overlap. The older, the deeper."""
        bosses = [c for c in self.creatures.values()
                  if c.alive and c.boss is None and not c.floor and c.state != "leave"]
        bosses.sort(key=lambda c: (-c.proc.start, c.proc.pid))
        columns = max(1, round(self.w / 36) if self.h >= 8 else min(self.cap, len(bosses)))
        if self.only is not None:                           # With only a few, use the space widely
            wide = max(min(2, columns), round(self.w / 60))
            if max((c.mates for c in bosses), default=1) > 7 and len(bosses) * 5 <= wide * (self.h - 6):      # A big school needs a wide place to be seen whole
                columns = wide
            columns = max(1, min(columns, len(bosses)))
        flocks: dict[tuple, list[Creature]] = {}
        for c in self.creatures.values():
            if c.boss in self.creatures and c.alive:
                flocks.setdefault(c.boss, []).append(c)

        def reach(c: Creature) -> tuple[float, float]:
            """The rows it takes above and below its center. Name, school, ice and lantern included."""
            half = art.cells(*c.look)[1] / 2
            up = half + (1 if c.proc.stopped else 1.3 if c.proc.orphan else 0.2) + (c.laden and len(self.boxes) > 3)
            down = half + 1.4 + c.proc.stopped
            if c.key in flocks:
                for _, size, _, dy in formation(c):
                    each = art.cells(swimmer(c.proc), size)[1] / 2
                    up, down = max(up, each - dy), max(down, each + dy)
            return up, down

        lined: dict[tuple, list] = {}

        def formation(boss: Creature) -> list:
            at = boss.key, boss.size
            if at not in lined:
                lined[at] = self.formation(boss, flocks[boss.key], self.w / columns - 3, not boss.floor and room > 24)
            return lined[at]

        tall = lambda c: sum(reach(c))
        lo, room = self.surface, max(1, self.bottom - (4 if self.h >= 15 else 3 if self.h >= 10 and any(c.kind == "crab" and c.alive for c in self.creatures.values()) else 2) - self.surface)     # The floor is for snails, and the row above it for their names
        if self.only is not None:                           # Families in the same zone. Spread in order the first time, and next to the parent for later arrivals
            line, whole, used = sorted(bosses, key=lambda c: self.kin(c.proc)), sum(map(tall, bosses)), 0.0
            fresh = all(not 0 <= c.column < columns for c in bosses)
            homes = {c.proc.pid: c for c in bosses if 0 <= c.column < columns}
            for c in line:
                if fresh:
                    c.column = min(columns - 1, int((used + tall(c) / 2) / max(1, whole) * columns))
                    used += tall(c)
                elif not 0 <= c.column < columns:
                    near = next((homes[pid] for pid in reversed(self.kin(c.proc)[:-1]) if pid in homes), None)
                    if near and sum(tall(o) for o in bosses if o.column == near.column) + tall(c) <= room:
                        c.column = near.column
        load = [sum(tall(c) for c in bosses if c.column == k) for k in range(columns)]
        for c in bosses:
            known = 0 <= c.column < columns
            full = known and load[c.column] > room and load[c.column] - min(load) > 2 * tall(c)
            if full or not known:                 # The first time, or when the zone is full, go to a quiet one
                if full:
                    load[c.column] -= tall(c)
                c.column = load.index(min(load))
                load[c.column] += tall(c)
        for column in range(columns):
            mine = [c for c in bosses if c.column == column]
            while sum(map(tall, mine)) > room:                      # When short of room, shrink the lightest first
                big = [c for c in mine if c.size > (c.kind == "fish")]
                if not big:
                    break
                min(big, key=lambda c: (c.kind != "jelly", c.proc.agent, c.proc.mb)).size -= 1        # AIs last, since a tiny octopus loses its eyes
            spread, at = room / max(1, sum(map(tall, mine))), 0.0
            for i, c in enumerate(mine):
                c.room = max(18, min(30, self.w // columns - 14))
                up, down = reach(c)
                c.home = lo + (at + (up + down) / 2) * spread + (up - down) / 2
                at += tall(c)
                c.span = (column / columns, (column + 1) / columns)
                fresh = c.state == "born" and c.since == 0
                self.arrive(c)
                if first_time or fresh:                             # Spread them evenly at first
                    c.y = -1 if fresh else c.home
                    c.x = c.x if c.settled else self.w * (column + 0.2 + 0.6 * (c.seed if fresh else (i * 0.618 + 0.3 + column * 0.4) % 1)) / columns
        floor = sorted((c for c in self.creatures.values() if c.floor and c.alive and c.boss is None), key=lambda c: c.key if self.only is None else self.kin(c.proc))
        for i, c in enumerate(floor):                               # Each has its own place on the floor too
            c.span = self.patch(i, len(floor))
            self.arrive(c)
            if first_time or c.since == 0 and c.state == "swim" and not c.settled:
                c.x, c.settled = self.w * (c.span[0] + (c.span[1] - c.span[0]) * (0.2 + 0.6 * c.seed)), True
            if first_time:
                c.y = self.ground(c)
        for key, mates in flocks.items():
            boss = self.creatures[key]
            for c in mates:
                c.span = boss.span
                self.arrive(c)
            boss.reach = (0.0, 0.0)
            for c, size, dx, dy in formation(boss):
                c.size, c.slot, c.home = size, (dx, dy), boss.home + dy
                half = art.cells(*c.look)[0] / 2
                boss.reach = max(boss.reach[0], half - dx if dx < 0 else 0), max(boss.reach[1], half + dx if dx > 0 else 0)
            if first_time:                                          # Start with the school inside the zone as well
                lo, hi = boss.span[0] * self.w + boss.reach[0] + 1, boss.span[1] * self.w - boss.reach[1] - 1
                boss.x = (lo + hi) / 2 if lo > hi else max(lo, min(hi, boss.x))
                for c in mates:
                    c.x, c.y, c.way = boss.x + c.slot[0], self.ground(c) if c.floor else c.home, boss.way
        for c in self.creatures.values():
            if c.key not in flocks:
                c.reach = (0.0, 0.0)

    def presents(self) -> list[tuple[int, float, bool, int]]:
        """Gifts placed in turn on both sides of the tree (x, y, whether big, which one)."""
        tree, out = int(self.w * 0.2), []
        for k, (y, big) in enumerate(self.gifts):
            used = sum(5 if other else 3 for _, other in self.gifts[k % 2:k:2])
            out.append((tree - 3 - used - 2 * big if k % 2 else tree + 8 + used, y, big, k))
        return out

    def patch(self, i: int, many: int) -> tuple[float, float]:
        """The i-th place when the floor is split into many. Leaves room in front of the tree or pumpkin and the gifts beside it."""
        tree, room = int(self.w * 0.2) - 1, 9
        if not (self.season and self.h >= 14 and (self.w - room) / many >= 12):
            return i / many, (i + 1) / many
        if self.season == "tree" and self.gifts:                     # When narrow, walking past the gifts is fine
            left = min([tree, *(x - 1 for x, _, _, _ in self.presents())])
            wide = max([tree + room, *(x + 5 if big else x + 3 for x, _, big, _ in self.presents())]) - left
            if left > 0 and (self.w - wide) / many >= 14:
                tree, room = left, wide
        lo, hi = i * (self.w - room) / many, (i + 1) * (self.w - room) / many
        if lo < tree < hi:                                          # If it straddles, only the wider side
            lo, hi = (lo, tree) if tree - lo >= hi - tree else (tree, hi)
        shift = room if lo >= tree else 0
        return (lo + shift) / self.w, (hi + shift) / self.w

    @staticmethod
    def formation(boss: Creature, mates: list[Creature], room: float, deep: bool) -> list[tuple[Creature, int, float, float]]:
        """For each follower (body size, sideways from the leader, down). Tries standing wide, then closer if it overflows the zone, then more rows, then smaller."""
        rows = (0.1,) if boss.floor else (0.1, -1, 1) if art.cells(*boss.look)[1] > 2 else (-0.5, 0.55)
        ways = [(rows, 3), (rows, 1)] + [((0.1, -1, 1, -2, 2), 1)] * (deep and len(rows) == 3)
        half = max(art.cells(*boss.look)[0], width(boss.label())) / 2 + 1.5               # Clear of the name tag too
        if AWAKE in boss.holds:                                     # Room for the coffee
            half = max(half, art.cells(*boss.look)[0] / 2 + 6)
        coat, line = swimmer(boss.proc), []
        for most in range(max(0, boss.size - 1), -1, -1):
            sized = sorted(((min(c.size, most), c) for c in mates), key=lambda m: (-m[0], m[1].key))
            for rows, gap in ways:
                used, side, line = {-1: half, 1: half}, -1 if boss.seed < 0.5 else 1, []
                for i in range(0, len(sized), len(rows)):           # A few at a time, taking turns on both sides of the leader
                    wide, tall = art.cells("crab" if boss.floor else coat, sized[i][0] if not boss.floor else 0)
                    for (size, c), row in zip(sized[i:i + len(rows)], rows):
                        line.append((c, size, side * (used[side] + wide / 2 + c.seed * (gap - 1)),
                                     row * (tall + (0.5 if dots.COARSE else 0.2)) + (c.seed * 7 % 1 - 0.5) * 0.5 * (gap > 1)))
                    used[side] += wide + gap
                    side = -side
                if used[-1] + used[1] <= room:
                    return line
        return line

    def ground(self, c: Creature) -> float:
        """The height where its feet touch the floor."""
        return self.bottom - art.dots_of(*c.look)[1] / (2 * dots.TALL)

    def kind_of(self, p: Proc) -> str:
        return ("bone" if p.zombie else "snail" if p.name in SHELLS and p.uid == self.uid
                else "fish" if p.uid == self.uid and not p.system else "jelly")

    def _new(self, p: Proc, first_time: bool, newborn: bool) -> Creature:
        kind = self.kind_of(p)
        c = Creature(p, kind, self.rng.uniform(6, max(7, self.w - 6)), self.h / 2, self.rng.choice((-1, 1)),
                     seed=self.rng.random())
        c.phase = c.seed * 9
        if kind == "snail":
            c.y = self.ground(c)
        elif not first_time:
            if newborn:
                self._set(c, "born")
                c.y = -1
            else:
                self._set(c, "enter")
                c.x = -8 if c.way > 0 else self.w + 8
                c.y = self.rng.uniform(self.surface + 2, max(self.surface + 3, self.bottom - 3))
        return c

    def birth(self, c: Creature, parents: dict[int, int]) -> None:
        """If what started it is in the aquarium, it comes out beside it. Skips things in between, such as sh."""
        here = {o.proc.pid: o for o in self.creatures.values() if o is not c and o.alive and o.state != "leave"}
        pid, steps = c.proc.ppid, 0
        while pid > 1 and pid not in here and steps < 20:
            pid, steps = parents.get(pid, 0), steps + 1
        parent = here.get(pid)
        if parent:
            self._set(c, "enter")
            c.x, c.y, c.way = parent.x, parent.y - 0.5, parent.way or 1
            self.bubbles += [[c.x + self.rng.uniform(-3, 3), c.y - k * 0.4, self.rng.random()] for k in range(5)]

    def _set(self, c: Creature, state: str) -> None:
        c.state, c.since = state, 0.0

    # ------------------------------------------------------------ Movement

    def gift(self, big: bool, sunk: bool = False) -> None:
        """Puts one finished job on the floor. Five at most. A gift if there is a tree, otherwise a shell."""
        if len(self.gifts) < 5:
            self.gifts.append([float(self.h - 1 if sunk else self.surface + 1), big])

    def beach(self, k: int) -> int:
        """The column where the k-th shell lies."""
        return int(self.w * (0.44, 0.62, 0.34, 0.72, 0.53)[k])

    def souvenir(self, x: int, y: int) -> bool:
        """Whether a shell or a gift is there."""
        spots = [(at, big, 4) for at, _, big, _ in self.presents()] if self.season == "tree" else [(self.beach(k), big, 7) for k, (_, big) in enumerate(self.gifts)]
        return any(at <= x < at + (wide if big else wide - 2) and self.h - (3 if big else 2) <= y < self.h for at, big, wide in spots)

    def chest(self, x: int, y: int) -> bool:
        """Opens the treasure chest if that is where the click was. Bubbles rise from it for a while."""
        left = int(self.w * 2 * 0.2) // 2
        if self.season != CHESTS[0] or self.h < 14 or not (left <= x < left + 7 and self.h - (4 if self.open else 3) <= y < self.h):
            return False
        self.open = 4.0
        self.bubbles += [[left + self.rng.uniform(2, 5), self.h - 5 - k * 0.7, 1 + self.rng.random()] for k in range(3)]        # Above the lid, or they would rub it out
        return True

    @property
    def moving(self) -> bool:
        """Whether something is coming, going or being killed. That goes on even while the view is held still."""
        return self.net is not None or any(c.state != "swim" for c in self.creatures.values())

    def step(self, dt: float, held: bool = False) -> None:
        """Moves everything one step. While held, only what is coming, going or being killed, or a kill would never finish."""
        self.time += 0 if held else dt
        for key, c in list(self.creatures.items()):
            if held and c.state == "swim" and key not in self.netted:
                continue
            c.since += dt
            y = c.y
            gone, above = self._move(c, dt), c.y < self.surface
            c.turn(dt)
            if above != (y < self.surface) and c.state in ("born", "caught"):
                self.splashes.append([c.x, 0.0])
            if gone:
                del self.creatures[key]
        for s in self.splashes:
            s[1] += dt
        self.splashes = [s for s in self.splashes if s[1] < 0.7]
        if held:
            return self.net_step(dt)
        self.open = max(0.0, self.open - dt)
        if self.open > 0.8 and self.rng.random() < dt * 8 and all(b[2] < 1 or b[1] < self.h - 5.8 for b in self.bubbles):       # One after another. Side by side they look like a bar
            self.bubbles.append([int(self.w * 2 * 0.2) // 2 + self.rng.uniform(2, 5), self.h - 5, 1 + self.rng.random()])        # Over 1 is a bubble from the chest
        for b in self.bubbles:
            b[1] -= dt * (1.2 + b[2] if b[2] < 1 else 1.5 + b[2] % 1 * 0.8)
        self.bubbles = [b for b in self.bubbles if b[1] >= self.surface][-80:]
        for z in self.snores:
            z[0], z[1], z[2] = z[0] + dt * 0.7, z[1] - dt * 0.8, z[2] + dt
        self.snores = [z for z in self.snores if z[2] < 2.4 and z[1] > self.surface]
        for n in self.notes:
            n[1], n[2] = n[1] - dt * 0.7, n[2] + dt
        self.notes = [n for n in self.notes if n[2] < 3 and n[1] > self.surface]
        for g in self.gifts:                                # Sinks slowly
            g[0] = min(self.h - 1, g[0] + dt * 4)
        self.feed_step(dt)
        self.net_step(dt)
        if self.rng.random() < dt * self.w / 700:
            self.bubbles.append([self.rng.uniform(0, self.w), self.bottom - 1, self.rng.random()])

    def _move(self, c: Creature, dt: float) -> bool:
        """Moves one step. True if it should leave the aquarium."""
        cpu = c.proc.cpu
        speed = min(3.2, 0.7 + 0.22 * math.sqrt(cpu))            # Color and numbers tell what is busy. Fast movement hurts the eyes
        beat = 1.2 if c.resting else 1.6 + speed * 0.8
        c.phase += dt * beat
        c.glad = max(0.0, c.glad - dt)
        if c.key in self.netted:                                # Goes where the net pulls
            c.phase += dt * 8
            return False
        if c.state == "dead":
            if c.floor:
                return c.since > 2.5
            c.y += (self.surface + 1 - c.y) * min(1, dt * 0.7)
            return c.since > 6
        if c.state == "hooked":
            c.phase += dt * 14
            return False
        if c.state == "caught":
            c.y -= dt * 22
            if c.y < -4:
                self.caught += 1
                return True
            return False
        if c.state == "born":
            c.y += dt * (11 if c.y < self.surface else 4)
            if c.y > self.surface and self.rng.random() < dt * 9:
                self.bubbles.append([c.x + self.rng.uniform(-3, 3), c.y, self.rng.random()])
            if c.since > 1.2:
                self._set(c, "swim")
            return False
        if c.proc.stopped and c.state != "leave":           # Just bobs, ice and all
            c.phase = 0
            goal = self.bottom - 1.6 if c.floor else c.home + 0.3 * math.sin(self.time * 0.2 + c.seed * 9)
            c.y += max(-2 * dt, min(2 * dt, goal - c.y))
            lo = min(9, self.w / 2)
            hi = self.w - lo
            c.x += max(-12 * dt, min(12 * dt, max(lo, min(hi, c.x)) - c.x))
            if c.state == "enter" and lo <= c.x <= hi:
                self._set(c, "swim")
            return False
        if SOUND in c.holds and c.boss is None and c.state == "swim" and self.rng.random() < dt / 3.5:
            wide, tall = art.dots_of(*c.look)
            self.notes.append([c.x + c.way * wide / 6, c.y - tall / (2 * dots.TALL) - 1, 0.0, self.rng.randrange(len(art.NOTES))])
        elif c.asleep and not c.holds and c.boss is None and self.rng.random() < dt / 7:
            wide, tall = art.dots_of(*c.look)
            self.snores.append([c.x + c.way * wide / 5, c.y - tall / (2 * dots.TALL) - 0.8, 0.0])
        if self.nibble(c, dt):
            return False
        x0, y0, x1, y1 = c.bounds()
        half = (x1 - x0 + 1) / 2
        if c.state == "leave":
            if c.kind == "snail":
                return True
            c.x += c.way * dt * max(12 if self.only is None else 24, speed)      # Hurries when asked to make way
            return not -half - 1 < c.x < self.w + half + 1
        boss = self.creatures.get(c.boss)
        if c.floor:
            c.y += max(-9 * dt, min(9 * dt, self.ground(c) - c.y))        # If it was in the water, it sinks
            if boss and boss.alive:                         # A baby crab stays beside its mother
                gap = boss.x + c.slot[0] - c.x
                c.x += max(-5 * dt, min(5 * dt, gap))
                c.phase += dt * min(4.0, abs(gap)) * 2
                if c.state == "enter":
                    self._set(c, "swim")
                return False
            if self.rng.random() < dt * 0.15:
                c.way = self.rng.choice((-1, 0, 0, 0, 1))
            c.x += c.way * dt * (9 if c.state == "enter" else 0.5 + speed * 0.3)
            if not c.way:
                c.phase -= dt * beat
            lo, hi = c.span[0] * self.w + max(half, c.reach[0]), c.span[1] * self.w - max(half, c.reach[1])
            if hi - lo < 2:                                     # A place narrower than its school. Without this it never gets there and paces for good
                lo, hi = (lo + hi) / 2 - 1, (lo + hi) / 2 + 1
            if c.x < lo or c.x > hi:                            # Crawls back to its place
                c.way = 1 if c.x < (lo + hi) / 2 else -1
            elif c.state == "enter":
                self._set(c, "swim")
            return False
        if c.kind == "jelly":
            speed *= 0.4
        elif c.look[0] in ("turtle", "whale", "octopus", "seahorse"):
            speed = min(speed, 1.6)
        side = max(half, width(c.label()) / 2) + 2               # Keep the name and the school inside the zone too
        lo, hi = c.span[0] * self.w + max(side, c.reach[0]), c.span[1] * self.w - max(side, c.reach[1])
        if hi - lo < 6:                                     # In a narrow zone, linger in the middle. With a school, only as far as it won't be pushed
            sway = min(3, max(1, (hi - lo) / 2)) if any(c.reach) else 3
            lo, hi = (lo + hi) / 2 - sway, (lo + hi) / 2 + sway
        if boss and boss.alive:                             # Follows its place beside the leader. The place stays the same after turning
            edge = boss.span[0] * self.w + half, boss.span[1] * self.w - half        # Don't stray into the next zone
            gap = max(edge[0], min(edge[1], boss.x + c.slot[0] + math.sin(self.time * 0.3 + c.seed * 9) * 0.5)) - c.x
            most = 14.0 if c.state == "enter" else 5.0
            pull = max(-most, min(most, gap * (1.2 + c.seed)))
            c.x += pull * dt
            c.phase += dt * abs(pull) * 0.6
            if abs(gap) > 5:
                c.way = 1 if gap > 0 else -1
            elif c.way != boss.way and self.rng.random() < dt * 5:       # They turn one after another, like a wave
                c.way = boss.way
            goal = max(self.surface + 0.7, min(self.bottom - 0.7, boss.y + c.slot[1]))
            c.y += max(-2.5 * dt, min(2.5 * dt, goal - c.y))
            if c.state == "enter" and abs(gap) < 4:
                self._set(c, "swim")
            return False
        if c.state == "enter":
            speed += 8
            c.pace, c.resting = speed, False
        else:
            c.spell -= dt                                       # Goes for a moment and rests for long. If everyone always moved, it would be dizzying
            lost = not lo - 1 <= c.x <= hi + 1                  # Outside its zone it hurries back without resting
            if lost or c.spell <= 0 or c.mute and c.resting:       # One without a name tag moves aside to get one
                c.resting = not (lost or c.resting or c.mute or self.touching(c))
                c.spell = self.rng.uniform(7, 16) if c.resting else self.rng.uniform(4, 8)
            goal = 5.0 if lost else 0.0 if c.resting and cpu < 60 else min(speed, 1 + (hi - lo) / 1.5)          # So it doesn't jitter in a narrow place
            c.pace += (goal - c.pace) * min(1.0, dt * 1.6)
            speed = c.pace
        if c.x <= lo:
            c.way = 1
        elif c.x >= hi:
            c.way = -1
        elif c.state == "enter":
            self._set(c, "swim")
        elif self.rng.random() < dt * (0.08 if c.proc.orphan else 0.02):      # Orphans look around
            c.way = -c.way
        c.x += c.way * (min(dt * speed, abs((lo + hi) / 2 - c.x)) if c.state == "enter" else dt * speed)        # A long step would carry it past a narrow place, back and forth for good
        if c.state == "swim":
            c.x = max(min(half, self.w / 2), min(max(self.w - half, self.w / 2), c.x))
        tall = y1 - y0 + 1
        target = c.home + 0.25 * math.sin(self.time * 0.2 + c.seed * 9)
        target = max(self.surface + tall / 2, min(self.bottom - tall / 2 - 1, target))
        pace = 5 * dt if c.since < 4 else 2 * dt               # A newcomer hurries to its depth
        c.y += max(-pace, min(pace, target - c.y))
        if cpu > 40 and self.rng.random() < dt * min(0.4, cpu / 400):
            self.bubbles.append([c.x + c.way * (half + 1), c.y - 1, self.rng.random()])
        return False

    def touching(self, c: Creature) -> bool:
        """Whether it overlaps another school. Resting while overlapped looks like one lump."""
        x0, y0, x1, y1 = c.bounds()
        for o in self.creatures.values():
            if o is not c and o.boss != c.key and o.alive and not o.floor:
                a0, b0, a1, b1 = o.bounds()
                if a0 <= x1 and x0 <= a1 and b0 <= y1 and y0 <= b1:
                    return True
        return False

    # ------------------------------------------------------------ Food and net

    def feed(self, x: float | None = None) -> None:
        """A pinch of food."""
        x = self.rng.uniform(self.w * 0.2, self.w * 0.8) if x is None else x
        for _ in range(9):
            self.food.append([x + self.rng.uniform(-6, 6), self.surface - self.rng.random(), self.rng.random(), 0.0])
        del self.food[:-60]

    def feed_step(self, dt: float) -> None:
        for f in self.food:
            if f[1] < self.bottom - 0.4:
                f[1] += dt * (0.9 + f[2] * 0.8)
                f[0] += math.sin(self.time * 1.4 + f[2] * 9) * dt * 0.8
            else:
                f[3] += dt
        self.food = [f for f in self.food if f[3] < 9]

    def nibble(self, c: Creature, dt: float) -> bool:
        """Goes to nearby food. Sleepers and jellyfish aren't interested."""
        if not self.food or c.state != "swim" or c.asleep or c.kind not in ("fish", "crab", "snail"):
            return False
        reach = 34 if c.kind == "fish" else 16
        near = [f for f in self.food if f[1] > self.surface + 1 + c.seed * 3 and (c.kind == "fish" or f[1] > self.bottom - 2)]
        f = min(near, key=lambda f: abs(f[0] - c.x) + 2 * abs(f[1] - c.y), default=None)
        if f is None or abs(f[0] - c.x) + 2 * abs(f[1] - c.y) > reach:
            return False
        dx, dy = f[0] - c.x, f[1] - c.y
        wide, tall = art.cells(*c.look)
        if abs(dx) < wide / 2 + 0.6 and abs(dy) < tall / 2 + 0.6:
            self.food.remove(f)
            c.glad = 1.6
            return False
        fast = 5 + 3 * c.seed if c.kind == "fish" else 3
        c.way = 1 if dx > 0 else -1
        c.x += max(-fast * dt, min(fast * dt, dx))
        if not c.floor:
            c.y += max(-2.5 * dt, min(2.5 * dt, dy))
            c.y = max(self.surface + tall / 2, min(self.bottom - tall / 2 - 1, c.y))
        c.phase += dt * 8
        return True

    NET = 1.9            # Time the net takes to cross the aquarium (seconds)

    def cast_net(self, keys: set) -> None:
        self.net = 0.0
        self.netted = {k: -1.0 for k in [*self.netted, *keys] if (c := self.creatures.get(k)) and (c.alive or c.state == "caught")}       # What the last one holds stays in, or it would be counted twice

    def net_x(self) -> float:
        """The mouth of the net. Sweeps from left to right."""
        t = min(1.0, (self.net or 0) / self.NET)
        return -10 + (self.w * 0.86 + 10) * t * t * (3 - 2 * t)

    def net_step(self, dt: float) -> None:
        if self.net is None:
            return
        self.net += dt
        mouth, rise = self.net_x(), max(0.0, self.net - self.NET) * 16
        for i, (key, depth) in enumerate(self.netted.items()):
            c = self.creatures.get(key)
            if c is None:
                continue
            if depth < 0 and (mouth >= c.x or rise):           # Those at the far edge come in at the end
                self.netted[key] = depth = 1 + i * 0.618 % 1 * 9
            if depth >= 0:
                c.x += (mouth - depth - c.x) * min(1, dt * 12)
                c.y += (self.surface + (self.bottom - self.surface) * (0.35 + i * 0.382 % 1 * 0.3) - rise - c.y) * min(1, dt * (9 if rise else 2.5))
                c.way = -1
        if rise > self.h + 4:
            for key in self.netted:
                c = self.creatures.get(key)
                if c and c.state == "caught":
                    del self.creatures[key]
                elif c:                                     # If it is still holding out, it got away
                    c.y = min(max(c.y, self.surface + 2), self.bottom - 2)
                    self._set(c, "swim")
            self.net, self.netted = None, {}

    # ------------------------------------------------------------ Drawing

    def order(self) -> list[Creature]:
        """Back to front. Named leaders are in front of followers."""
        return sorted(self.creatures.values(), key=lambda c: (c.boss is None, c.floor, -c.size, c.proc.pid))

    def levels(self, wide: int) -> list[float]:
        """CPU use for each dot. The right end is 1 second ago. The history is scanned only once."""
        past, out = list(self.history if self.only is None else self.tide), [0.0] * wide
        at = len(past) - 1
        for x in range(wide - 1, -1, -1):
            when = self.time - (wide - 1 - x) * HISTORY - 1
            while at >= 0 and past[at][0] > when:
                at -= 1
            if at < 0:                                      # Older than the history
                out[:x + 1] = [past[0][1] if past else 0.0] * (x + 1)
                break
            t0, cpu = past[at]
            if at + 1 < len(past):
                t1, later = past[at + 1]
                t = (when - t0) / max(1e-6, t1 - t0)
                cpu += (later - cpu) * t * t * (3 - 2 * t)
            out[x] = cpu
        return out

    def water(self) -> list[tuple[int, int]]:
        """The surface. A CPU graph with now at the right end and the past toward the left."""
        wide, tall = self.w * 2, self.surface * dots.TALL
        loads = self.levels(wide)
        full = 100.0 if self.only is None else max(100.0, *loads)       # With several cores in use, stretch the scale
        self.crest = self.crest + (full - self.crest) * 0.3 if self.crest and self.only is not None else full
        fast, slow, high = self.time * 0.4, self.time * 0.25, max(0.0, tall - 3.5) / self.crest
        return contour(max(0, min(tall - 1, round(tall - 2 - cpu * high + 0.9 * math.sin(x / 5.5 + fast) + 0.6 * math.sin(x / 13 - slow))))
                       for x, cpu in enumerate(loads))

    def plants(self) -> list[tuple[int, int]]:
        spots, low = [], self.h * dots.TALL - 1
        for x, height, turn in self.weeds:
            for i in range(int(height)):
                lean = x + math.sin(self.time * 0.35 + turn + i * 0.22) * (0.6 + i / 9)
                for k in range(2 if i < height - 4 else 1):
                    spots.append((int(lean) + k, low - i))
        return spots

    def sand(self) -> tuple:
        """Sand and pebbles on the floor. Rises as the disk fills. It rarely changes, so the drawn one is reused."""
        full = round(self.sample.disk, 2) if self.sample else 0.0
        if self._sand[0] != (now := (full, self.w, self.h)):
            a, b, c = self.dune
            base = self.h * dots.TALL - 1
            tops = [min(base, round(base - full * 2 * dots.TALL + 1 - 1.1 * math.sin(x / 21 + a) - 0.8 * math.sin(x / 9.5 + b) - 0.5 * math.sin(x / 47 + c)))
                    for x in range(self.w * 2)] if full else []
            pebbles = [(x, tops[x] + 2 + int(k * (base - tops[x] - 1))) for x, k in self.pebbles if full and base - tops[x] > 2]
            self._sand = now, art.grid(contour(tops) + pebbles)
        return self._sand[1]

    def draw(self, canvas: Canvas, selected: tuple | None, names: bool | None = True, top: int = 0, lit: set = frozenset()) -> None:
        """top is the row the aquarium starts at. lit are the ones to brighten like a selection. With names set to None, only noteworthy ones get a name. Everything is laid down as dots and turned into characters at the very end."""
        put = lambda x, y, text, style: canvas.write(x, y + top, text, style) if 0 <= y < self.h else None
        canvas.sea = range(top, top + self.h)
        ink_at: dict[tuple[int, int], list] = {}            # For each cell [8 dots, color, light dots among them, how much to favor the light side, light color]

        def lay(cells, style, x=0, y=0, halo=(), mix=False, soft={}, lean=4, over="") -> None:
            """A cell has only one color, so if colors differ only the front one stays. With mix they are blended."""
            for i, j, bits in halo:                         # Clear one dot around it so overlapping ones stay apart
                cell = ink_at.get((x + i, y + j))
                if cell:
                    cell[0] &= ~bits
            for i, j, bits in cells:
                cell = ink_at.setdefault((x + i, y + j), [0, style, 0, 4, ""])
                if not (mix or cell[1] == style):
                    cell[0] = cell[2] = 0
                    cell[4] = ""
                cell[0] |= bits
                cell[1] = style
                if soft:
                    cell[2] |= soft.get((i, j), 0)
                    cell[3], cell[4] = lean, over

        tall_ = dots.TALL
        beat = int(self.time * 3), self.w, self.h, self.surface
        if self._slow[0] != beat:                           # Waves and weeds sway slowly, so three times a second is enough
            self._slow = beat, art.grid(self.water()), art.grid(self.plants())
        _, water, plants = self._slow
        thing = CHESTS[1] if self.open and self.season == CHESTS[0] else self.season
        sand, now = self.sand(), (self._slow, thing)
        if self._still[0] != now or self._still[1] is not sand:
            for x, y, bits in water:
                ink_at[x, y] = [bits, (*PAST, WATER)[min(3, x * 4 // self.w)], 0, 4, ""]
            lay(sand, SAND)
            lay(plants, LEAF)
            if thing and self.h >= 14:
                for cells, color, soft, over in layers(thing, int(self.w * 2 * 0.2), self.h * dots.TALL, beat[0]):
                    lay(cells, color, soft=soft, over=over)
            self._still = now, sand, {at: tuple(cell) for at, cell in ink_at.items()}
        else:
            ink_at.update((at, [*cell]) for at, cell in self._still[2].items())        # fresh lists: fish are drawn over them
        if self.season and self.h >= 14:
            if self.season == "tree":
                for x, y, big, k in self.presents():
                    for cells, color, soft, over in box(k, big, x, int(y)):
                        lay([c for c in cells if c[1] >= self.surface], color, soft=soft, over=over)
        if self.season != "tree":
            for k, (y, big) in enumerate(self.gifts):
                for cells, color, soft, over in shell(k, big, self.beach(k), int(y)):
                    lay([c for c in cells if c[1] >= self.surface], color, soft=soft, over=over)
        self._bobs(lay, water)
        for x, y, seed in self.bubbles:
            if seed > 1:                                    # From the chest. They start small and close together, then grow and spread
                risen = self.h - 5 - y
                x += math.sin(y * 0.7 + seed * 40) * min(1.2, risen / 6)
                big = risen > 1 + seed % 1 * 3
                if dots.COARSE:                             # Only ever grows. Going back and forth between two characters flickers
                    put(round(x), int(y), "·" if not big else "o" if seed % 1 < 0.35 and risen > 6 else "°", FOAM)
                else:
                    lay(art.grid((round(x * 2) + i, round(y * tall_) + j) for i in range(1 + big) for j in range(1 + big)), FOAM)
        for x, y, seed in self.bubbles if dots.COARSE else ():          # With coarse blocks, bubbles look like crumbs
            if seed < 1:
                put(round(x + math.sin(y / 2 + seed * 6)), int(y), "°" if seed > 0.6 else "·", FAINT)
        for x, y, seed in self.bubbles if not dots.COARSE else ():
            if seed > 1:
                continue
            px, py, big = round((x + math.sin(y / 2 + seed * 6)) * 2), round(y * tall_), 1 + (seed > 0.8)
            lay(art.grid((px + i, py + j) for i in range(big) for j in range(big)), FAINT)
        lay(art.grid((round(f[0] * 2) + i, round(f[1] * tall_)) for f in self.food for i in range(1 + (f[2] > 0.5))), LAMP)
        for x, age in self.splashes:                        # Drops splash in an arc
            spots = [(round(x * 2 + side * (2 + push * age * 22)), round(self.surface * tall_ - 3 - age * lift + age * age * 70))
                     for side in (-1, 1) for push, lift in ((0.35, 42), (0.8, 34), (1.2, 22))]
            lay(art.grid(spots), WATER)
        if dots.COARSE:                                     # Small letter pictures turn to mush, so use real characters
            for x, y, sign in [(x, y, "z") for x, y, _ in self.snores] + [(x + math.sin(age * 2) * 0.7, y, "♪♫"[k]) for x, y, age, k in self.notes]:
                put(round(x), round(y), sign, GRAY)
        for x, y, _ in self.snores if not dots.COARSE else ():
            lay(art.grid((round(x * 2) + i, round(y * tall_) + j) for j, row in enumerate(art.ZED)
                         for i, dot in enumerate(row) if dot == "#"), GRAY)

        for x, y, age, k in self.notes if not dots.COARSE else ():                     # Rises swaying
            lay(art.grid((round(x * 2 + math.sin(age * 2) * 1.5) + i, round(y * tall_) + j) for j, row in enumerate(art.NOTES[k])
                         for i, dot in enumerate(row) if dot == "#"), GRAY)

        if self.net is not None:
            self._mesh(lay)
        order = sorted(self.order(), key=lambda c: c.key == selected)        # The selected one goes to the very front
        for a, b in self.family(selected):                  # A dotted line between parent and child
            steps = int(max(abs(a.x - b.x) * 2, abs(a.y - b.y) * tall_) // 4)
            flow = self.time * 1.5 % 1                      # Flows from parent to child
            lay(art.grid((round((a.x + (b.x - a.x) * (i + flow) / steps) * 2), round((a.y + (b.y - a.y) * (i + flow) / steps) * tall_))
                         for i in range(steps)), GRAY)
        for c in order:
            if c.state not in ("swim", "enter"):
                continue
            if c.proc.online:
                self._motes(lay, put, self.stream(c), WATER)
            if c.proc.digging:
                self._motes(lay, put, self.grains(c), GRAIN)
            if c.proc.shiny:
                lay(art.grid(self.sparks(c)), SPARK) if not dots.COARSE else [put(x // 2, y // tall_, "+" if big else "·", SPARK) for x, y, big in self.glints(c)]
        porter = self.porter()
        for c in order:
            c.laden = c.key == porter
        places = {c.key: c.place() for c in order}
        for c in order:
            x, y, s = places[c.key]
            if c.state == "hooked":
                x += round(math.sin(c.since * 17) * 0.7)
            px, py, wide, tall = c.corner()
            flip = (lambda i: wide - 1 - i) if (c.facing or c.way) < 0 else (lambda i: i)
            frozen = c.proc.stopped and c.state in ("swim", "enter")
            if frozen:
                inside, edge = art.frost(wide, tall, flip(0) > 0, px & 1, py % tall_)
                lay(edge, ICE, px >> 1, py // tall_, inside)
            style = "" if c.key == selected or c.key in lit else c.color()
            lay(s.cells, style, x, y, () if frozen else s.halo, frozen, s.soft, 2 if dots.COARSE else 3 if c.kind == "fish" else 4)
            if c.kind == "fish" and c.boss is None and c.state in ("swim", "enter") and not (frozen or c.turning) and self.seen_at - c.proc.start >= DAY:
                green: dict[tuple, int] = {}                    # A little after a day, a lot after a week
                for i, j in art.moss(*c.look, self.seen_at - c.proc.start >= 7 * DAY):
                    for k in (0, 1) if dots.COARSE else (0,):
                        x_, y_ = px + flip(i), py + j + k
                        at = x_ // 2, y_ // tall_
                        green[at] = green.get(at, 0) | 1 << (y_ % tall_ * 2 + x_ % 2)
                for at, bits in green.items():
                    cell = ink_at.get(at)
                    if cell and cell[0] and cell[1] == style:       # A cell that isn't full has only one color. Moss must cover at least half to tint it
                        whole = cell[0] == len(dots.GLYPHS) - 1
                        if whole or COUNT[bits] * 2 >= COUNT[cell[0]]:
                            cell[2:] = [bits if whole else cell[0], 4, MOSS]
            if c.kind in ("fish", "crab") and c.boss is None and c.proc.orphan and c.state == "swim" and not (frozen or c.turning):
                rod, bulb = art.lantern(*c.look)
                lay(art.grid((px + flip(i), py + j) for i, j in rod), style)
                lay(art.grid((px + flip(i), py + j) for i, j in bulb), LAMP, mix=True)
            if AWAKE in c.holds and c.boss is None and c.state == "swim" and not (frozen or c.turning):
                self._cup(lay, c, put)
            if c.key in self.toiled and c.state == "swim" and not (frozen or c.turning):
                self._drops(lay, c, put)
            if c.laden:
                self._boxes(lay, c, flip)
        glyphs, full, low, high = dots.GLYPHS, len(dots.GLYPHS) - 1, max(0, -top), min(self.h, canvas.rows - top)
        rows, wide = canvas.cells, canvas.cols
        for (x, y), (bits, style, soft, lean, over) in ink_at.items():  # Tens of thousands of cells a second, so place them right here
            if bits and low <= y < high and 0 <= x < wide:
                soft &= bits
                if not soft:
                    rows[y + top][x] = glyphs[bits], style
                elif bits == full != soft and glyphs is not dots.BRAILLE:          # A full cell gets two colors, from text and background
                    rows[y + top][x] = glyphs[full ^ soft], f"{style};{(over or pale(style)).replace('38', '48', 1)}".lstrip(";")
                else:                                       # A cell where water shows has one color. Those bobbing up and down favor the body color, so the belly doesn't slosh
                    rows[y + top][x] = glyphs[bits], (over or pale(style)) if COUNT[soft] * lean >= COUNT[bits] * 2 else style
        for c in order:
            if c.state in ("hooked", "caught") and c.key not in self.netted:
                self._hook(put, c, *places[c.key])
        taken: dict[int, list] = {}
        for word, x in self.bobs.items():                   # The awaited name under the float
            text, row = fit(word, 18), self.surface + 1
            at = max(1, min(self.w - width(text) - 1, round(x + 1.5 - width(text) / 2)))
            if names is not None and row < self.h:
                taken.setdefault(row, []).append((at, at + width(text)))
                put(at, row, text, LAMP if self.awaited else GRAY)
        for c in sorted(reversed(order), key=lambda c: c.floor):        # Those on the floor come last. Their names sit above them, right under somebody swimming low
            on, c.named = c.key == selected, None
            if not on and (names is False or c.boss is not None or c.state in ("dead", "leave") or c.kind == "snail" and (not c.apart or c.proc.title in SHELLS) or c.key in self.netted
                           or not 0 < c.x < self.w):         # While coming in from the side, only after the body shows
                continue
            if names is None and (c.floor or not (c.cpu > 60 or c.proc.alone or max(c.net) >= BUSY_NET or max(c.disk) >= BUSY_DISK or c.gpu >= BUSY_GPU)):
                continue
            y = places[c.key][1]
            tag = c.tag()
            while (size := sum(width(text) for text, _ in tag)) > self.w - 2 and len(tag) > 2:       # In a narrow window the name matters most
                tag.pop()
            if size > self.w - 2:
                tag[0] = fit(tag[0][0], self.w - 2 - width(tag[1][0])), tag[0][1]
                size = sum(width(text) for text, _ in tag)
            at = max(1, min(self.w - size - 1, round(c.x - size / 2)))
            tall = art.dots_of(*c.look)[1]
            low = c.y * tall_ - tall / 2 + (tall + 3 if c.proc.stopped else art.belly(*c.look))
            row = math.ceil(round(low) / tall_)
            if c.sign:                                          # So text doesn't tremble along with the fish, move it only when it is far off
                at = c.sign[0] if abs(at - c.sign[0]) <= 1 and 1 <= c.sign[0] <= self.w - size - 1 else at
                row = c.sign[1] if (c.sign[1] - 1) * tall_ - 1 <= low <= c.sign[1] * tall_ + 1 else row
            c.sign = at, row
            row = row if row < self.h else y - 1 - c.proc.stopped
            free = lambda x, y: 1 <= x < self.w - size and 0 <= y < self.h and not any(x <= b + 1 and a <= x + size + 1 for a, b in taken.setdefault(y, []))
            aside = next(((at + d * way, row) for d in range(size // 2 + 1 + 6 * c.floor) for way in (1, -1) if free(at + d * way, row)), None)
            aside = aside or ((at, row + 1) if not c.floor and free(at, row + 1) else None)                 # If it overlaps a neighbor's name, shift a little under the body, and failing that go one row down
            c.mute = not aside
            if c.mute:
                continue
            at, row = aside
            taken[row].append((at, at + size))
            c.named = at, row, size
            tag[0] = tag[0][0], "1" if on else LAMP if c.key in self.bells else tag[0][1]
            for text, style in tag:
                put(at, row, text, style)
                at += width(text)

    @staticmethod
    def _motes(lay, put, spots: list, style: str) -> None:
        """Drifting specks. Round dot characters on terminals with coarse blocks."""
        if not dots.COARSE:
            return lay(art.grid(spots), style)
        for x, y in spots:
            put(x // 2, y // dots.TALL, "•", style)

    def stream(self, c: Creature) -> list[tuple[int, int]]:
        """Received data is sucked into the mouth, and sent data flows out behind the tail. The faster, the more specks."""
        wide, tall = art.dots_of(*c.look)
        spots = []
        for rate, side in zip(c.proc.net, (1, -1)):
            if rate < BUSY_NET:
                continue
            many = min(5, 2 + round(math.log2(rate / BUSY_NET) / 2))
            for i in range(many):
                gone = (self.time * 0.2 + i / many + c.seed) % 1
                far = 1 - gone if side > 0 else gone                # How far from the body
                x = c.x * 2 + (c.facing or c.way or 1) * side * (wide / 2 + far * 15)
                y = c.y * dots.TALL + math.sin(i * 2.4 + c.seed * 9) * (0.15 + far) * tall * 0.6
                spots.append((round(x), round(y)))
        return spots

    def grains(self, c: Creature) -> list[tuple[int, int]]:
        """Writing to disk drops sand, and reading calls it up from the floor. Those on the floor dig sideways."""
        wide, tall = art.dots_of(*c.look)
        spots, belly = [], c.y * dots.TALL + tall / 2
        deep = max(0, min(self.DEEP, self.h * dots.TALL - 6 - belly))
        for rate, falling in zip(c.proc.disk, (False, True)):
            if rate < BUSY_DISK:
                continue
            many = min(8, 4 + round(math.log2(rate / BUSY_DISK)))
            for i in range(many):
                turn, gone = divmod(self.time * 0.25 + i / many + c.seed, 1)
                side = (turn * 0.618 + i * 0.382) % 1 * 2 - 1       # Each speck falls in a different place
                if c.floor:
                    x, y = c.x * 2 + math.copysign(wide / 2 + 1 + (gone if falling else 1 - gone) * 9 * abs(side), side), c.y * dots.TALL + tall / 2 - 2 - 26 * gone * (1 - gone)
                else:
                    x, y = c.x * 2 + side * wide * 0.3, belly + (gone ** 1.5 if falling else (1 - gone) ** 1.5) * deep
                spots.append((round(x), round(y)))
        return spots

    def glints(self, c: Creature) -> list[tuple[int, int, bool]]:
        """Something using the graphics chip sparkles around it, more so the more it uses. From dot to star and back to dot."""
        wide, tall = art.dots_of(*c.look)
        spots = []
        for i in range(1 + round(min(100, c.proc.gpu) / 40)):
            turn, gone = divmod(self.time * 0.3 + i * 0.37 + c.seed, 1)
            angle = (turn * 0.618 + i * 0.29) % 1 * math.tau
            x, y = round(c.x * 2 + math.cos(angle) * (wide / 2 + 3)), round(c.y * dots.TALL + math.sin(angle) * (tall / 2 + 3))
            spots.append((x, y, 0.25 < gone < 0.7))
        return spots

    def sparks(self, c: Creature) -> list[tuple[int, int]]:
        return [(x + i, y + j) for x, y, big in self.glints(c) for i, j in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))[:5 if big else 1]]

    def _cup(self, lay, c: Creature, put=None) -> None:
        """What keeps the Mac awake has coffee in front of its mouth."""
        px, py, wide, tall = c.corner()
        x = px + wide + 2 if (c.facing or c.way) > 0 else px - len(art.CUP[0]) - 2
        name = math.ceil(round(c.y * dots.TALL - tall / 2 + art.belly(*c.look)) / dots.TALL) * dots.TALL      # The row of the name tag. Put the cup above it so it isn't covered
        y = dots.even(min(py + tall // 2 + (0 if c.floor else 1), name - len(art.CUP) if name < self.h * dots.TALL else self.h * dots.TALL))
        steam = int(self.time * 1.2 + c.seed * 9)
        if dots.COARSE:
            put(x // 2 + 1, y // dots.TALL - 1, "~≈"[steam % 2], GRAY)
        else:
            lay(art.grid((x + 1 + (steam + j) // 2 % 2 + (j > 0), y - 2 - j) for j in range(3)), GRAY)                 # One color per cell, so draw the steam first
        lay(art.grid((x + i, y + j) for j, row in enumerate(art.CUP) for i, dot in enumerate(row) if dot == "#"), MUG)

    @property
    def boxes(self) -> tuple:
        return self.sample.boxes if self.sample else ()

    def porter(self) -> tuple | None:
        """The whale to carry the containers. The biggest, if there are several."""
        if not self.boxes:
            return None
        whales = [c for c in self.creatures.values() if c.look[0] == "whale" and c.state in ("swim", "enter")]
        return max(whales, key=lambda c: (c.app_mb, c.key)).key if whales else None

    def _boxes(self, lay, c: Creature, flip) -> None:
        """Containers on its back. Up to three below and two above."""
        px, py, *_ = c.corner()
        for i, (_, state) in enumerate(self.boxes[:1 if c.turning else 5]):
            x, y = (4, 0) if c.turning else (8 + i * 4, 0) if i < 3 else (8 + (i - 3) * 4, -dots.TALL)
            lay(art.grid((px + flip(x + a), py + y + b) for a in range(3) for b in range(3)), {"": BOX, PAUSED: ICE}.get(state, ACCENT))

    def _bobs(self, lay, water) -> None:
        """One float for each thing waited for. It rides the waves but snaps to cells, so its two colors don't mix."""
        for x in self.bobs.values():
            left = max(0, min(self.w - 3, round(x)))
            row = min((j for i, j, _ in water if left <= i <= left + 2), default=self.surface - 1)
            top = max(0, min(self.surface - 1, row - (math.sin(self.time * 1.7 + x) > 0.4)))
            for part, color in (BOB[:3], ACCENT), (BOB[3:], MUG):
                y = top * dots.TALL + dots.TALL - 3 * (color == ACCENT)
                lay(art.grid((left * 2 + a, y + b) for b, line in enumerate(part) for a, dot in enumerate(line) if dot == "#"), color)

    def _drops(self, lay, c: Creature, put=None) -> None:
        """Something busy for long has sweat flying off behind its head."""
        px, py, wide, _ = c.corner()
        back = -1 if (c.facing or c.way) > 0 else 1
        head = px + wide / 2 - back * wide * 0.2
        for k in range(2):
            t = (self.time * 0.5 + c.seed + k * 0.5) % 1
            x, y = head + back * (2 + t * 9) * (1 if k else 0.45), py - 3 - 9 * t * (1 - t) * 1.6
            if dots.COARSE:
                if round(y) // dots.TALL >= self.surface:
                    put(round(x) // 2, round(y) // dots.TALL, "'", "1;" + ICE)
                continue
            lay(art.grid((round(x) + (i if back < 0 else 1 - i), round(y) + j) for j, row in enumerate(art.DROP) for i, dot in enumerate(row) if dot == "#"), ICE)

    def _mesh(self, lay) -> None:
        """The net sweeping past."""
        mouth, rise = round(self.net_x() * 2), max(0.0, self.net - self.NET) * 16 * dots.TALL
        top, low, long = self.surface * dots.TALL + 1, self.h * dots.TALL - 3, 34
        spots = []
        for i in range(long):                               # A bag that narrows toward the back
            shut = 1 - (i / long) ** 2 * 0.55
            mid, half = (top + low) / 2, (low - top) / 2 * shut
            for y in range(round(mid - half), round(mid + half) + 1):
                if (i + y) % 8 == 0 or (i - y) % 8 == 0 or i == 0:
                    spots.append((mouth - i, round(y - rise)))
        lay(art.grid(s for s in spots if s[1] >= 0), GRAY, mix=False)

    def _hook(self, put, c: Creature, x: int, y: int, s: art.Sprite) -> None:
        mouth = x + s.w if c.way > 0 else x - 1
        end = y + s.h // 2
        if c.state == "hooked":
            end = min(end, round(c.since * 30))
        for row in range(end):
            put(mouth, row, "│", ACCENT)
        put(mouth, end, "╯" if c.way > 0 else "╰", ACCENT)

    # ------------------------------------------------------------ Picking

    def family(self, key: tuple | None) -> list[tuple[Creature, Creature]]:
        """(parent, child) pairs linked to the selection. The same school is left out, since it already swims together."""
        me = self.creatures.get(key)
        if me is None or not me.alive:
            return []
        return [(c, me) if c.proc.pid == me.proc.ppid else (me, c) for c in self.creatures.values()
                if c.alive and c.state not in ("enter", "leave") and self.school(c.proc) != self.school(me.proc)
                and (c.proc.pid == me.proc.ppid or c.proc.ppid == me.proc.pid)]

    def pickable(self) -> list[Creature]:
        return [c for c in self.creatures.values() if self.here(c) and 0 <= c.x < self.w]

    def here(self, c: Creature) -> bool:
        """Not gone or going. One still being killed stays in view after the scope changes, but it isn't part of it."""
        return c.alive and c.state != "leave" and (self.only is None or c.key in self.only)

    def at(self, x: int, y: int) -> Creature | None:
        for c in reversed(self.order()):
            x0, y0, x1, y1 = c.bounds()
            if self.here(c) and x0 <= x <= x1 and y0 <= y <= y1:
                return c
        return None

    def toward(self, start: Creature, dx: int, dy: int) -> Creature | None:
        best, score = None, float("inf")
        for c in self.pickable():
            ax, ay = c.x - start.x, (c.y - start.y) * 2         # A character cell is twice as tall as it is wide
            ahead, side = ax * dx + ay * dy, abs(ax * dy) + abs(ay * dx)
            if c is not start and ahead > 0.5 and ahead + 2.2 * side < score:
                best, score = c, ahead + 2.2 * side
        return best
