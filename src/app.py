"""The aquarium: your running programs swim as fish."""
from __future__ import annotations

import argparse
import base64
import difflib
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from collections import Counter
from pathlib import Path

from . import VERSION, dots
from . import fish as art
from .draw import ACCENT, FAINT, GRAY, LAMP, Canvas, Painter, bright, fit, fold, heat, still, width
from .diary import CAUGHT, LONG, WORTH, Diary
from .guide import Guide
from .install import awake, bar, line, renew, udp
from .lang import LANGS, MAC, WINDOWS, also, tr
from .only import ADDRESS, Offer, Only, Run, Tree, Want, homely, number, offers, parse, tidy
from .procs import (AWAKE, HOME, LONG_ARGS, MIC, NAP, ORPHAN, SHELLS, SOUND, STATES, STOPPED, ZOMBIE, DemoSource, Proc, RealSource, Sampler,
                   clean, descendants, leader_of, says, unslow, vigil)
from .tape import Past, Tape, busiest
from .term import Console, Terminal, browse, copy, guard, notifies, notify, prepare, window
from .why import BAD, NOTE, Reason, chore, reasons
from .world import SIGNS, TOIL, Creature, World, ago, always, digging, lasting, size, speed, traffic

INK, BOLD, HOT = "", "1", "1;" + ACCENT
# The keys of each Korean letter, so keys work with the Korean keyboard on. In the order Unicode has them: first consonants, vowels, last consonants
LEADS, VOWELS, TAILS = "r r s e e f a q q t t d w w c z x v g".split(), "k o i o j p u p h hk ho hl y n nj np nl b m ml l".split(), ["", *"r r rt s sw sg e f fr fa fq ft fx fv fg a q qt t t d w c z x v g".split()]
JAMO = {chr(start + i): keys for start, row in ((0x3131, [*"r r rt s sw sg e e f fr fa fq ft fx fv fg a q q qt t t d w w c z x v g".split(), *VOWELS]), (0x1100, LEADS), (0x1161, VOWELS), (0x11A7, TAILS)) for i, keys in enumerate(row)}
PRESS = {"Tab": "tab", "Enter": "enter", "Esc": "esc", tr("Space"): " "}        # Key names as written in the hints. Single characters stay as they are
MIN_COLS, MIN_ROWS = 40, 12        # Any smaller than this, and the text goes away and only fish are shown
TYPED = 60           # The longest text to look for
REST = 20            # An AI quiet for this long (seconds) is taken to have finished its work
AWAY_FPS = 8         # While another window is in front. Processes are read half as often too
CROWDS = 0.25, 0.4, 0.65, 1.0, 1.4, 2.0      # How many fish + and - choose. 1 is what suits the window size
RECENT = tr("recent CPU")
ANYWHERE = frozenset("/owtrdgx?vsfbcpnm+=-_ ")        # Keys that work in every panel
GRAPH = 20           # Width of the selected fish's CPU graph
# Four groups: picking, looking, acting, and the rest
HELP = [(tr("Pick"), [(tr("Arrows Tab"), tr("pick")), (tr("Click"), tr("pick")), ("/", tr("find")), ("p", tr("go to parent")), ("Enter", tr("open server"))]),
        (tr("Look"), [("w", tr("why is it slow?")), ("o", tr("show only this")), ("t", tr("family tree")), ("r", tr("look back")), ("d", tr("ended programs"))]),
        (tr("Act"), [("x", tr("kill")), ("s", tr("slow down")), ("f", tr("pause it")), ("b", tr("notify at end")), ("c", tr("copy command"))]),
        (tr("Screen"), [("+ -", tr("more, fewer")), ("n", tr("hide names")), (tr("Space"), tr("hold still")), ("v", tr("hide all text")), ("q", tr("quit"))])]
LEGEND = [(tr("Size"), tr("memory")), (tr("Color"), "CPU"), (tr("Depth"), tr("age")), (tr("School"), tr("same app")),
          (tr("Jellyfish"), tr("system")), (tr("Snail"), tr("shell")), (tr("Crab"), tr("server")), (tr("Whale"), "Docker"), (tr("Octopus"), "AI"), (tr("Seahorse"), tr("database")),
          (tr("Turtle"), tr("slowed")), (tr("Lantern"), tr("orphan")), (tr("Ice"), tr("stopped")), (tr("Puffer"), tr("disk wait")),
          (tr("Bones"), tr("zombie")), (tr("Specks"), tr("network")), (tr("Note"), tr("sound", "holding")), (tr("Coffee"), tr("no sleep")), (tr("Surface"), tr("past CPU")), (tr("Sand"), tr("disk")), (tr("Slug"), tr("lost shell")), (tr("Moss"), tr("over a day"))]

ALL = tr("show all")            # The way back from "show only this"
ABSENT = {tr("Puffer"), tr("Bones"), *[tr("Coffee")] * (not vigil().parent.is_dir())} if WINDOWS else set()        # What this system can never show

TOPICS = [tr("busy"), tr("server"), tr("DB"), tr("orphan"), tr("stopped"), tr("zombie"), tr("memory"), tr("network"), tr("disk"), tr("GPU"), tr("battery"), tr("mic"), tr("sound"), tr("awake"), tr("AI")]
HOLDS = {MIC: (tr("using the mic"), ("mic", "microphone")), SOUND: (tr("playing sound"), ("sound", "speaker")), AWAKE: (tr("prevents sleep"), ("awake", "sleep", "coffee"))}      # Description and search words


def typed(text: str) -> str:
    """What to look for."""
    return text.strip().casefold()


def strokes(event) -> str:
    """The keys pressed for a Korean letter, which arrives as one once it is put together. Empty for anything else."""
    if not isinstance(event, str) or len(event) != 1:
        return ""
    n = ord(event) - 0xAC00
    return LEADS[n // 588] + VOWELS[n // 28 % 21] + TAILS[n % 28] if 0 <= n < 11172 else JAMO.get(event, "")


def latin(text: str) -> str:
    """The same keys with the English keyboard on."""
    return "".join(strokes(c) or c for c in text)


def plain(event):
    """The character to read as a command key. The same key even with the Korean keyboard, full-width letters or Caps Lock on."""
    if not isinstance(event, str) or len(event) != 1:
        return event
    if keys := strokes(event):
        return keys if len(keys) == 1 else event
    return chr(ord(event) - 0xFEE0).lower() if "\uff01" <= event <= "\uff5e" else " " if event == "\u3000" else event.lower()


def took(seconds: float) -> str:
    """Time taken. Down to the second within an hour, so runs are easy to compare."""
    s = max(0, round(seconds))
    return tr("{minutes}m {seconds}s", minutes=s // 60, seconds=s % 60) if 60 <= s < 3600 else ago(s)


PAGES = {"5": "pageup", "6": "pagedown"}
KEYS = {"A": "up", "B": "down", "C": "right", "D": "left", "Z": "backtab", "I": "here", "O": "away"}
ALTS = {"b": "left", "f": "right", "\x7f": "word", "\b": "word"}      # Option with an arrow or Backspace, as the Mac's Terminal sends them. Read as Esc, they would close the panel
# Anything a terminal may send, known here or not. What isn't swallowed whole would count as keys. After [[ is a function key of the Linux console, and after [M a click in the old form
SEQUENCE = re.compile(r"\x1b(?:\[\[[A-E]|\[M[\s\S]{3}|\[([<-?]?[\d;:]*)[ -/]*([@-LN-Z\\-~]|(?<=[\d;])M)|O[\d;]*([A-Za-z]))")
HALF = re.compile(r"\x1b(?:\[(?:[<-?]?[\d;:]*[ -/]*|\[|M[\s\S]{0,2})|O[\d;]*)?")
STRING = re.compile(r"\x1b[\]PX^_][^\x07\x1b]*(?:\x07|\x1b\\)")            # An answer nobody asked for
ASK = "\x1b]11;?\a"                                          # What color is the background?
TOLD = re.compile(r"\x1b\](?:11;rgba?:([\da-fA-F]+)/([\da-fA-F]+)/([\da-fA-F]+)[/\da-fA-F]*|1\d*;[^\x07\x1b]*)(?:\x07|\x1b\\)")
TELLING = re.compile(r"\x1b\](1(1(;([rgba]{0,4}(:[\da-fA-F/]{0,30}\x1b?)?)?)?)?)?")           # The answer, cut off halfway. Its letters must never count as keys


def parse_keys(data: str, final: bool = False) -> tuple[list, str]:
    """Turns incoming characters into a list of keys. An unfinished control sequence is left as the second value."""
    events: list = []
    while data:
        if data.startswith("\x1b[200~"):                    # Pasted text stays in one piece, so its letters never count as keys
            end = data.find("\x1b[201~")
            if end < 0:
                return events, "" if final else data
            events.append(("paste", data[6:end]))
            data = data[end + 6:]
            continue
        if data[0] == "\x1b":
            if m := TOLD.match(data):
                data = data[m.end():]
                if m[1]:
                    events.append("light" if bright([int(v, 16) * 255 / (16 ** len(v) - 1) for v in m.groups()]) > 0.3 else "dark")
                continue
            if len(data) > 1 and TELLING.fullmatch(data):
                return events, "" if final else data
            if m := STRING.match(data):
                data = data[m.end():]
                continue
            if m := SEQUENCE.match(data):
                data = data[m.end():]
                args, last, ss3 = m.groups()
                if args and args.startswith("<"):
                    nums = args[1:].split(";")
                    if last == "M" and len(nums) == 3 and nums[0] == "0" and all(n.isdigit() for n in nums):
                        events.append(("click", int(nums[1]) - 1, int(nums[2]) - 1))
                    elif last == "M" and nums[0] in ("64", "65"):
                        events.append("wheelup" if nums[0] == "64" else "wheeldown")
                elif last == "~" and args in PAGES:
                    events.append(PAGES[args])
                elif (last or ss3) in KEYS:
                    events.append(KEYS[last or ss3])
                continue
            if HALF.fullmatch(data):
                if not final:
                    return events, data
                events.append("esc")
                return events, ""
            if data[1] in ALTS:
                events.append(ALTS[data[1]])
                data = data[2:]
                continue
            events.append("esc")
            data = data[1:]
            continue
        c, data = data[0], data[1:]
        if c == "\ufffd":                                       # Broken bytes, not a key
            continue
        events.append({"\t": "tab", "\r": "enter", "\n": "enter", "\x7f": "back", "\b": "back", "\x17": "word", "\x15": "wipe"}.get(c, c))
    return events, ""


def patience(waiting: str) -> float:
    """How long to wait for the rest of something cut off halfway (seconds). Over ssh it may arrive in two pieces, and what is left of it must not count as keys."""
    if waiting == "\x1b":                                       # Most likely the key itself
        return 0.05
    return 3.0 if waiting.startswith(("\x1b[200~", "\x1b]1")) else 0.5


def per_sample(ask):
    """Asking the same thing about the same sample returns the last answer. The screen is drawn fifteen times a second, but a sample comes every 2 seconds."""
    def answer(self, *args):
        sample, known = self.answers
        if sample is not self.world.sample:
            self.answers = self.world.sample, known = self.world.sample, {}
        at = ask.__name__, *args
        if at not in known:
            known[at] = ask(self, *args)
        return known[at]
    return answer


class App:
    def __init__(self, source, cols: int, rows: int, demo: bool = False, seed: int | None = None) -> None:
        self.source, self.demo = source, demo
        self.cols, self.rows = cols, rows
        self.bare = False                   # All text is cleared away and only fish are shown
        self.world = World(cols, self.tank(), source.uid, seed)
        self.selected: tuple | None = None
        self.mode = "watch"                 # watch, confirm, search, only, tree, help, diary, net
        self.target: Proc | None = None
        self.force = False
        self.action = "kill"                # What the confirm panel is asking about: kill, freeze, net
        self.basket: set = set()            # The groups put in the net
        self.rank: dict = {}                # The order each group was first seen in since the net was opened
        self.point: tuple | None = None     # The group the net points at
        self.berths: dict = {}              # The port each process is listed under in the net
        self.called: dict = {}              # What each of those was called. The port is forgotten along with the process
        self.haul: tuple | None = None      # (what was caught with the net, when)
        self.closing: dict = {}             # What was asked to quit one at a time: (the tip to go with the news that it did, its ports, when)
        self.under: dict = {}               # What was asked to quit and may leave others running: (those, by force or not, when it was seen gone, when it was asked)
        self.freed: tuple | None = None     # (ports that should be free now, since when, when it was asked)
        self.sampled_at = 0.0               # When the last sample came
        self.shared = False                 # Another program may write into this terminal
        self.slowed: dict = {}              # What was slowed down here
        self.brood: dict = {}               # What was under each of those in the last sample
        self.easing: tuple | None = None    # What was just slowed down (name, family, power it was using, when)
        self.alarms: list = []              # Notifications waiting to go out
        self.clipboard = ""                 # Text to send to the clipboard
        self.address = ""                   # What to open in the browser
        self.caged: list = []               # What was in the net at the moment the confirm panel opened
        self.folders: dict = {}
        self.cut = False                    # Whether it ended without the user pressing quit
        self.iced: dict = {}                # What was frozen here
        self.thawed: dict = {}              # What was just thawed, and when
        self.asked_at = 0.0
        self.answer = 0                     # The line picked in the confirm panel. 0 is to leave it alone
        self.query, self.cursor = "", 0
        self.diary = Diary(source.uid, source.me)
        self.labels, self.paused = True, False
        self.spelled = False                # Arrow keys as a word, where the console can't draw arrows in one cell
        self.drawn = float("-inf")          # when the last frame was drawn
        self.message, self.message_until = "", 0.0
        self.escaped: set = set()           # Fish that resisted once
        self.quit = False
        self.saver = False                  # Screen saver. Any key ends it
        self.away = False                   # Another window is in front. The terminal tells us
        self.answers: tuple = None, {}      # (sample, answers already given for it). See per_sample
        self.guide: Guide | None = None     # Made when help is opened
        self.tape = Tape(source.uid)
        self.past: Past | None = None       # An aquarium that exists only while looking back
        self.working: dict = {}             # Working AIs: (since when, when last busy)
        self.lately: tuple | None = None    # The busy time that just passed (when, in one line)
        self.only: Only | None = None       # Show only this
        self.recipes: dict = {}             # What was ended or may end: (its command, one line that starts it again)
        self.tipped = False                 # Whether the way to start something again was told
        self.sought = ""                    # What was asked for on the command line, until it is found
        self.recent: list[list[Want]] = []  # Scopes seen before, newest first
        self.root: tuple | None = None      # Whom the family tree is about
        self.edge = rows                    # The row the bottom panel starts at. Clicking empty space below it does nothing
        self.zones: list = []               # Clickable places on the screen (row, left, right, what a click does). Written afresh on every draw
        self.resample = lambda: None

    # ------------------------------------------------------------ State

    @property
    def top(self) -> int:
        """The row the aquarium starts at. With enough room, one row above the title is left empty."""
        return 0 if self.bare or self.strip else 2 if self.rows >= 20 else 1

    @property
    def strip(self) -> bool:
        """A small window with no room for text."""
        return self.cols < MIN_COLS or self.rows < MIN_ROWS

    def tank(self) -> int:
        return max(1, self.rows) if self.strip else max(1, self.rows - 1) if self.bare else max(1, self.rows - self.top - (4 if self.roomy else 3))

    @property
    def roomy(self) -> bool:
        return self.rows >= 24

    @property
    def airy(self) -> int:
        """How many rows to leave empty between a list and the hints."""
        return int(self.rows >= 28)

    def resize(self, cols: int, rows: int) -> None:
        if (cols, rows) != (self.cols, self.rows):
            self.cols, self.rows = cols, rows
            if self.strip:
                self.mode, self.selected, self.bare, self.past = "watch", None, self.saver, None
            self.world.resize(cols, self.tank())
            if self.past:
                self.past.resize(cols, max(1, rows - self.top - 6 - self.airy))

    def view(self, bare: bool) -> None:
        self.bare = bare
        self.world.resize(self.cols, self.tank())

    def say(self, text: str, seconds: float = 4.5) -> None:
        self.message, self.message_until = text, time.monotonic() + seconds

    def everyone(self) -> list[Proc]:
        return self.world.sample.procs if self.world.sample else []

    def crowded(self, procs: list[Proc]) -> bool:
        """Whether something else runs in this terminal, such as a server started with & before the aquarium. What it prints lands on the picture."""
        me = next((p for p in procs if p.pid == os.getpid()), None)
        if self.demo or me is None or me.tty in ("", "con"):     # On Windows every console looks the same
            return False
        ours = self.source.hosts(procs) | {p.pid for p in descendants(procs, me.pid)}
        return any(p.tty == me.tty and p.pid not in ours and p.name not in SHELLS and not p.name.startswith("gitstatus") and not p.zombie for p in procs)

    def abandoned(self, procs: list[Proc]) -> None:
        """Says so when a server loses what started it while we watch, as when its terminal is closed. It goes on holding its port, and that is easy to forget."""
        before, going = {p.key: p for p in self.everyone()}, {*(self.haul[0] if self.haul else ()), *(q.key for left, *_ in self.under.values() for q in left)}
        for p in procs:
            if p.orphan and not p.database and p.uid == self.source.uid and p.key in before and not before[p.key].orphan and self.near(p.key):
                server = next((q for q in [p, *descendants(procs, p.pid)] if q.server and q.key not in going), None)
                if server:
                    return self.say(tr("{title} :{port}: left behind by what started it. It's at the top of x", title=fit(server.title, 20), port=server.ports[0]), 86400 if self.away else 15)        # Waits until the user is back

    def inherit(self, procs, here: dict) -> None:
        """What was slowed along with something stays slow after that, or what joined them, has ended. From then on it is remembered on its own."""
        slowed = {k: p for k, p in self.slowed.items() if k in here}
        under = {q.key for p in slowed.values() for q in [p, *descendants(procs, p.pid)]}        # The one in between may end as well, and then the top no longer leads to it
        left = {p.pid: p for key in self.slowed for k in self.brood.get(key, ()) if k not in under and (p := here.get(k)) and p.slow}
        self.slowed = {**slowed, **{p.key: p for p in left.values() if p.ppid not in left}}
        self.brood = {k: [p.key for p in descendants(procs, p.pid) if p.uid == self.source.uid and not p.system] for k, p in self.slowed.items()}

    def beneath(self, p: Proc) -> list[Proc]:
        """What has to go too when this is closed, because it was what the user meant: everything npm run dev started, or the server under something left behind."""
        family = [q for q in self.family(p.key) if not q.database]
        return family if p.starter else [q for q in family if q.server][:1] if p.orphan and not p.server else []

    def moved(self, p: Proc) -> bool:
        """Whether a shell listed under the port of a server has gone on to start another one. That isn't what the row said."""
        port, now = self.berths.get(p.key, 0), self.moorings(p)
        return bool(port and now and port not in now and not p.starter)

    def company(self, chosen: list[Proc]) -> tuple[int, int]:
        """How many go along when these are killed: (those we see to, those that may)."""
        keys = {p.key for p in chosen}
        sure = {q.key for p in chosen for q in self.beneath(p)} - keys
        return len(sure), len({q.key for p in chosen for q in self.family(p.key)} - keys - sure)

    def follow(self, here: dict) -> None:
        """npm and shells may end without telling those under them. On Windows they never do. After a moment to leave, those are asked as well."""
        now = time.monotonic()
        for key, (left, force, gone, asked) in list(self.under.items()):
            if not any(q.key in here for q in left) or key in here and now - asked > 6:        # If it goes much later, that is no news about our asking
                del self.under[key]
            elif key not in here and gone is None:
                self.under[key] = left, force, now, asked
            elif key not in here and now - gone > 1.5:
                del self.under[key]
                told = self.source.kill_all([q for q in left if q.key in here and not here[q.key].database], force)       # A shell may have turned into one since
                for k, problem in told.items():
                    if not problem and (c := self.world.creatures.get(k)) and c.alive:
                        self.world._set(c, "hooked")
                if self.freed:
                    self.freed = self.freed[0], now, self.freed[2]       # They get a moment too

    def loosen(self, ports, asked: float) -> None:
        """These ports should be free now. Those of a moment ago are still to be looked at."""
        if ports:
            before = self.freed or (set(), 0, asked)
            self.freed = before[0] | set(ports), time.monotonic(), min(asked, before[2])

    def still_held(self, procs) -> None:
        """Workers of a server often outlive it and keep its port, and some servers are started again by themselves. They get a moment to leave, then we say who is there."""
        if self.freed is None or (since := time.monotonic() - self.freed[1]) < 1.5:
            return
        ports, _, asked = self.freed
        port, holding = next(((port, ps) for port in sorted(ports) if (ps := [p for p in procs if port in p.ports])), (0, []))
        if holding or since > 9:                                 # Ports are read every 6 seconds
            self.freed = None
        if holding and holding[0].start > time.time() - (time.monotonic() - asked) - 0.5:
            self.say(tr("{title} :{port}: started again", title=fit(holding[0].title, 30), port=port), 15)
        elif holding:
            who = fit(holding[0].title, 20) + (tr(" ×{n}", n=len(holding)) if len(holding) > 1 else "")
            self.say(tr("Port {port} is still held by {who}", port=port, who=who) + (tr(". See the top of x") if all(p.orphan for p in holding) else ""), 15)

    def receive(self, sample) -> None:
        self.sampled_at, self.shared = time.monotonic(), self.crowded(sample.procs)
        hooked = {k for k, c in self.world.creatures.items() if c.state == "hooked"}
        pinned = hooked | ({self.selected} if self.selected else set())
        aim = self.pointed()
        closed = False
        if self.only:
            self.sift(sample.procs)
            closed = not self.only                               # The shell being watched has closed. Say that first
        self.abandoned(sample.procs)
        now = {p.key for p in sample.procs}                      # A closed shell never comes back, so don't offer to show it again
        self.recent = [r for r in ([w for w in r if not w.key or w.word not in SHELLS or w.key in now] for r in self.recent) if r]
        self.world.turn_day()
        self.world.update(sample, pinned)
        if self.demo and not self.tape.frames:
            self.tape.rehearse(sample, time.time())
            self.world.gift(True, sunk=True)
            self.world.gift(False, sunk=True)
        self.tape.add(sample, time.time(), self.world.only or set())
        busy = self.tape.lately(time.time())
        if busy is None:
            self.lately = None
        elif self.lately is None or self.lately[0] != self.tape.frames[busy][0]:
            then = self.tape.show(busy)
            _, name, ps = busiest(then.procs)[0]
            self.lately = then.at, f"CPU {then.cpu:.0f}%, {fit(name, 24)}" + (tr(" ×{count}", count=len(ps)) if len(ps) > 1 else "")
        if self.past:
            self.past.where = self.tape.find(self.past.sample.at)
        for e in self.diary.update(sample.procs, time.time(), hooked | (self.haul[0] if self.haul else set())):
            if e.busy >= LONG and e.how != CAUGHT and self.near(e.proc.key):
                self.world.gift(e.lived >= 600)
                self.say(tr("{title}: finished after {ago}", title=e.proc.title, ago=ago(e.lived)), 12)
        for p in sample.procs:
            if p.starter and p.key in self.diary.entries and (ports := self.moorings(p)):
                self.diary.entries[p.key].port = ports[0]        # Tells one npm run dev from another once it has ended
        self.remember()
        here = {p.key: p for p in sample.procs if not p.zombie}
        self.follow(here)
        self.still_held(here.values())
        for key in self.closing.keys() - here.keys():
            (tip, ports, asked), e = self.closing.pop(key), self.diary.entries.get(key)
            self.loosen(ports, asked)
            if e or key in self.world.creatures:
                self.say(tr("{title}: killed", title=e.proc.title if e else self.world.creatures[key].proc.title) + "." * bool(tip) + tip, 8 if tip else 4.5)
        for key in self.world.bells - here.keys() - hooked - (self.haul[0] if self.haul else set()):        # Killing it was no surprise
            e = self.diary.entries.get(key)
            text = tr("{title}: finished after {ago}", title=e.proc.title, ago=ago(e.lived)) if e else tr("The program you were waiting for has finished")
            self.alarms.append(text)
            self.say(text, 30)
        run = self.only.done if self.only else None
        if run:
            quick = self.only.quicker() if run.whole else 0
            self.tell(tr("{title}: finished in {took}", title=self.only.title, took=took(run.took)) + ("" if not quick else tr(", {took} faster than last time", took=took(quick)) if quick > 0 else tr(", {took} slower than last time", took=took(-quick))), self.only.bell)
        self.world.bells &= here.keys()
        self.rested(here, time.time())
        self.folders = {}                                        # Asked again for each sample, because a shell can move to another folder
        self.inherit(sample.procs, here)
        self.berths = {k: port for k, port in self.berths.items() if k in here}
        now, still = time.monotonic(), {p.key: p for p in sample.procs if p.stopped}
        if self.easing and now - self.easing[3] > 5:             # How much was saved. It takes a couple of samples to know
            name, keys, before, _ = self.easing
            after, self.easing = sum(p.watts for p in sample.procs if p.key in keys), None
            if before >= 0.5 and after < before * 0.7 and keys & here.keys() and any(p.watts for p in sample.procs):        # None at all means that it couldn't be told just now
                self.say(tr("{name}: power went down from {before} to {after}", name=name, before=self.power(before), after=self.power(after)), 8)
        self.iced = {k: p for k, p in self.iced.items() if k in still or now - p[1] < 5}
        for key, when in list(self.thawed.items()):
            if now - when > 1:
                del self.thawed[key]
                if key in still:                                 # Programs that use the screen can't wake up by themselves in the background
                    self.say(tr("{title}: stopped again. Type fg in the terminal it came from", title=still[key].title), 8)
        c = self.world.creatures.get(self.selected)
        if self.selected and (c is None or not c.alive):
            if c and c.state == "dead" and not closed:
                self.say(tr("{title}: ended by itself", title=c.proc.title))
            self.selected = None
        if self.mode == "tree" and (self.root not in {p.key for p in sample.procs} if self.root else not self.lineage()):
            self.mode = "watch"                                  # The one the family tree was about has ended, so there is nothing left to show
        if aim is not None:                                      # Rows trade places as the numbers change. Stay on the same one
            self.cursor = next((i for i, row in enumerate(self.listed()) if row == aim), self.cursor)
        if self.sought:
            self.found()
        if self.mode == "confirm" and self.target and self.target.key not in {p.key for p in sample.procs}:
            self.mode = "watch"
        if self.mode == "confirm" and self.action == "net":      # What ended while we were asking is no longer in question
            self.caged = [p for p in self.caged if p.key in here]
            if not self.caged:
                self.mode = "watch"
                self.say(tr("It's already gone"))

    def listed(self) -> list:
        """What each row of the open list stands for. The net keeps its own order, so it isn't here."""
        return ([ps[0].key for _, ps in self.lineage()] if self.mode == "tree" else [p.key for p in self.matches()] if self.mode == "search"
                else [o.want for o in self.offers(self.named(self.query))] if self.mode == "only" else [e.proc.key for e in self.diary.rows()] if self.mode == "diary" else [])

    def pointed(self):
        """The row the user moved to. None at the top, where the best match belongs."""
        rows = self.listed() if self.cursor else []
        return rows[self.cursor] if self.cursor < len(rows) else None

    @per_sample
    def at_work(self, pid: int) -> bool:
        """Whether an AI is working. It is near 0% at rest, and always over 1% at work, because it keeps drawing text."""
        return sum(p.cpu for p in self.everyone() if p.pid == pid) + sum(p.cpu for p in descendants(self.everyone(), pid)) >= 0.8

    def rested(self, here: dict, now: float) -> None:
        """An AI doesn't exit when its work is done, so going quiet after working counts as one job finished."""
        self.working = {k: v for k, v in self.working.items() if k in here}
        for key, p in here.items():
            if not p.agent:
                continue
            since, last = self.working.get(key, (now, 0.0))
            if last:
                since, last = since + self.diary.slept, last + self.diary.slept      # A night with the lid closed is neither work nor rest
            if self.at_work(p.pid):
                self.working[key] = since, now
            elif last and now - last >= REST:
                del self.working[key]
                text = tr("{title}: worked for {ago}, resting now", title=p.title, ago=ago(last - since))
                if last - since >= LONG and self.near(key):
                    self.world.gift(last - since >= 600)
                    self.say(text, 12)
                if key in self.world.bells:
                    self.world.bells.discard(key)
                    self.alarms.append(text)
                    self.say(text, 30)

    def near(self, key: tuple) -> bool:
        """Whether it is inside the scope being shown."""
        return self.world.only is None or key in self.world.only

    def sift(self, procs: list[Proc], fresh: bool = False) -> None:
        """Sets the scope of "show only this" again. What just ended stays once more, so that news of it can be told."""
        old = self.only.keys
        places = self.source.places(procs) if self.only.folders else {}
        for want, p in self.only.sift(procs, self.source.owners(procs), time.time(), places):
            if want.short in self.world.bobs:
                self.world.hail[p.key] = self.world.bobs[want.short]
            self.tell(tr("{title}: started", title=p.title), self.only.bell)
        if self.only.over:
            self.say(tr("{name}: closed, so everything is back", name=self.only.name), 8)
            self.only = self.tape.only = None
            self.world.focus(None, fresh=True)
            return self.past.visit(self.past.where) if self.past else None
        self.world.focus(self.only.keys | old, [w.short for w in self.only.waiting], fresh, self.only.up)
        self.world.awaited = self.only.bell

    def tell(self, text: str, ring: bool) -> None:
        self.say(text, 30 if ring else 8)
        if ring:
            self.alarms.append(text)

    def power(self, much: float, unit: str = "W", digits: int = 1) -> str:
        """As in 4.1W. Where it is only a guess, it says so and leaves out what nobody can know."""
        return tr("~{much}", much=f"{much:.{int(much < 0.95)}f}{unit}") if self.source.guessed else f"{much:.{digits}f}{unit}"

    def record(self, run: Run) -> str:
        """2m 13s · peak CPU 640% · 3.1GB · 14 fish · 41s faster than the last"""
        gap, power = self.only.quicker(), run.joules / 3600
        return self.facts(took(run.took), tr("peak CPU {cpu:.0f}%", cpu=run.cpu), size(run.mb), tr("{many} fish", many=run.many), *[self.power(power, "Wh")] * (power >= 0.05),
                          *[tr("{took} faster than before", took=took(gap)) if gap > 0 else tr("{took} slower than before", took=took(-gap))] * bool(gap))

    def narrow(self, wants: list[Want], along: Only | None = None) -> None:
        """Shows only this. An empty list shows everything again. What along showed stays."""
        if self.only:
            self.recent = [r for r in [self.only.wants, *self.recent] if r][:3]
        self.only = self.tape.only = Only(wants, time.time()) if wants else None
        if self.only and along:                                  # Including what outlived the shell that was picked
            self.only.keys, self.only.ever = set(along.keys), set(along.ever)
        self.recent = [r for r in self.recent if r != wants]
        self.answers = None, {}                                  # Answers such as what to catch with the net change now
        sample = self.world.sample
        if self.only and sample:
            self.sift(sample.procs, fresh=True)
        else:                                                    # If nothing has been read yet, wait in an empty aquarium
            self.world.focus(set() if self.only else None, fresh=True)
        if self.selected and not self.near(self.selected):
            self.selected = None
        if sample:
            self.world.update(sample, {self.selected} if self.selected else set())

    def alone(self) -> None:
        """Only the selected fish and what is under it. If that is already all that's shown, everything again."""
        c = self.world.creatures.get(self.selected)
        if c is None:
            self.mode, self.query, self.cursor = "only", "", 0
            return
        if self.topmost(c):
            self.narrow([])
            return self.say(tr("Showing everything again"))
        p = c.proc
        flock = c.boss is None and c.mates > 1 and not c.apart and c.kind in ("fish", "crab")      # The whole school, if it is the leader
        want = Want(p.app, exact=True) if flock else Want(p.title, key=p.key)
        self.narrow([want])
        self.say(tr("Showing only {word}. Press o again to see everything", word=want.word), 8)

    def single(self, p: Proc) -> None:
        """Only this one, picked in a panel. From outside the current scope it takes its place, and isn't added to it first."""
        if not self.near(p.key):
            self.narrow([])
        self.show(p)
        self.alone()

    def topmost(self, c: Creature) -> bool:
        """Whether it is the only top of the current scope. With several, the scope can still narrow to one of them."""
        return bool(self.only) and self.only.tops == {c.key}

    @per_sample
    def offers(self, text: str) -> list[Offer]:
        everyone = self.everyone()
        return offers(text, everyone, self.owners(), self.source.uid, self.places(), self.recent)

    @per_sample
    def owners(self) -> dict[int, int]:
        return self.source.owners(self.everyone())

    @per_sample
    def places(self) -> dict[int, str]:
        return self.source.places(self.everyone())

    @per_sample
    def lineage(self) -> list[tuple[int, list[Proc]]]:
        """The family tree: ancestors and descendants of the selection, or the whole current scope if nothing is selected."""
        everyone = self.everyone()
        tree, me = Tree(everyone, self.owners()), next((p for p in everyone if p.key == self.root), None)
        if me is None:
            return tree.rows([p for p in everyone if self.only and p.key in self.only.tops])
        up = tree.above(me, everyone)
        return [(i, [p]) for i, p in enumerate(up)] + tree.rows([me], len(up))

    def key_tree(self, event: str) -> None:
        rows = self.lineage()
        self.cursor = max(0, min(self.cursor, len(rows) - 1))
        if event in ("esc", "q", "t"):
            self.mode = "watch"
        elif event in ("up", "k", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "j", "tab"):
            self.cursor = min(max(0, len(rows) - 1), self.cursor + 1)
        elif event in ("enter", "o", "x") and rows:
            self.mode = "watch"
            p = max(rows[self.cursor][1], key=lambda p: p.cpu)
            if event == "o":
                return self.single(p)
            self.show(p)
            if event == "x":
                self.ask("kill")
        else:
            self.pass_on(event, max(rows[self.cursor][1], key=lambda p: p.cpu) if rows else None)

    def key_only(self, event: str) -> None:
        found = self.offers(self.named(self.query))
        if event == "esc":
            self.mode = "watch"
        elif event in ("up", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "tab"):
            self.cursor = min(max(0, len(found) - 1), self.cursor + 1)
        elif event == "enter":
            self.mode = "watch"
            if found:                                            # Keeps what was typed before the comma and picks only the last one
                before, o = parse(self.named(self.query).rpartition(",")[0]), found[min(self.cursor, len(found) - 1)]
                self.selected = None
                self.narrow([*before, *(w for w in (o.want, *o.more) if w not in before)])
                if len(self.only.tops) == 1:                     # If there is only one, select it, so it can be killed or slowed right away
                    self.selected = next(iter(self.only.tops))
                    self.world.update(self.world.sample, {self.selected})
        else:
            self.typing(event)

    def tick(self, dt: float) -> None:
        self.world.step(dt, self.paused)
        if self.guide and self.mode == "help":
            self.guide.step(dt)
        if self.past:
            self.past.step(dt)
        if self.haul and (time.monotonic() - self.haul[1] > 6 or self.haul[1] < self.sampled_at and time.monotonic() - self.haul[1] > self.world.NET
                          and not any(p.key in self.haul[0] and not p.zombie for p in self.everyone())):        # As soon as all of them are gone
            keys, asked, ports = self.haul
            self.loosen(ports, asked)
            left = {p.key: p for p in self.everyone() if p.key in keys and not p.zombie}
            self.haul = None
            self.escaped |= left.keys()
            self.under = {k: v for k, v in self.under.items() if k not in left}       # If it goes much later, that is no news about our asking
            self.world.caught += len(keys) - len(left)
            one = next((name for key, name in self.called.items() if key in keys), "") if len(keys) == 1 and not left else ""
            news = [tr("{title}: killed", title=one) if one else tr("Killed {count}", count=len(keys) - len(left))] * (len(keys) > len(left))
            if left:
                name = fit(next(iter(left.values())).title, 16)
                news += [tr("{count} didn't quit, like {fit}", fit=name, count=len(left)) if len(left) > 1 else tr("{fit} didn't quit", fit=name), tr("Pick it in x again to force it")]
            self.say(". ".join(news), 8)
        for c in self.world.creatures.values():
            if c.state == "hooked" and c.since > 6:
                self.world._set(c, "swim")
                if c.proc.zombie:                                # It did quit. Only its parent hasn't collected it
                    continue
                self.escaped.add(c.key)
                self.closing.pop(c.key, None)                    # The same here
                self.under.pop(c.key, None)
                self.say(tr("{title}: didn't quit. Press x again to force it", title=c.proc.title), 8)

    def due(self, now: float, news: bool) -> bool:
        """Whether to draw this frame. Little moves while the view is held still, so once a second is enough for clocks and messages."""
        held = self.paused and not (self.past or self.haul or self.mode == "help" or self.world.moving)
        if held and not news and now < self.drawn + 1:
            return False
        self.drawn = now
        return True

    def select(self, c: Creature | None) -> None:
        self.selected = c.key if c else None

    # ------------------------------------------------------------ Controls

    def key(self, event) -> None:
        if event in ("here", "away"):
            self.away = event == "away"
            self.message_until = min(self.message_until, time.monotonic() + 30)
            return
        if self.saver:
            self.quit = True
            return
        if isinstance(event, tuple) and event[0] == "paste":
            return self.paste(event[1])
        if event in ("wheelup", "wheeldown", "pageup", "pagedown"):        # Only in lists. Brushing past the aquarium does nothing
            if self.strip or self.bare or self.mode not in ("net", "why", "tree", "search", "only", "diary"):
                return
            for _ in range(7 if event.startswith("page") else 0):
                self.key("up" if event == "pageup" else "down")
            event = event[5:] if event.startswith("wheel") else event[4:]
        if len(keys := strokes(event)) > 1 and not self.bare and self.mode not in ("search", "only", "confirm"):        # A question is answered with one key
            for key in keys:
                self.key(key)
                if self.quit or self.mode in ("search", "only", "confirm"):  # The rest was never meant as text, or as an answer
                    break
            return
        self.sought = ""
        zones, self.zones = self.zones, []                       # Used only once, so an old spot isn't clicked after the screen has changed
        if isinstance(event, tuple):
            hit = next((do for y, left, right, do in reversed(zones) if y == event[2] and left <= event[1] < right), None)
            if hit is not None:
                return self.press(hit)
        if self.strip:                                           # Nothing should be caught while it can't be seen
            if plain(event) == "q":
                self.quit = True
            elif plain(event) == "m":
                self.world.feed()
            elif isinstance(event, tuple):
                self.world.feed(event[1])
            return
        if self.bare:                                            # Any key comes back. A click only drops food there
            if not isinstance(event, tuple):
                return self.view(False)
            return None if self.world.chest(event[1], event[2] - self.top) else self.world.feed(event[1])
        if self.mode == "back":
            return self.key_back(event)
        if isinstance(event, tuple):
            if not self.top <= event[2] < self.edge:             # Empty parts of the message or the header. Don't lose the selection
                return
            if self.mode == "help":                              # Don't select a fish hidden behind the guide
                self.mode = "watch"
            elif self.mode in ("watch", "diary"):
                watching, self.mode = self.mode == "watch", "watch"
                x, y = event[1], event[2] - self.top
                found = self.world.at(x, y)
                if self.world.chest(x, y) and found is None:     # The treasure chest opens even behind a crab. The selection stays
                    return
                if found is None and self.world.souvenir(x, y):
                    return self.say(tr("One is left here each time a long job finishes. A big one took over 10 minutes"), 8)
                if watching and found is None and 0 <= y < self.world.h and not self.selected:
                    self.world.feed(x)                           # Clicking empty water drops food
                self.select(found)
            return
        if self.mode == "search":
            return self.key_search(event)
        if self.mode == "only":
            return self.key_only(event)
        event = plain(event)
        if self.mode == "net":
            return self.key_net(event)
        if self.mode == "why":
            return self.key_why(event)
        if self.mode == "tree":
            return self.key_tree(event)
        if self.mode == "confirm":
            if event in ("y", "Y", "enter"):
                if time.monotonic() - self.asked_at < 0.35:    # Ignore accidental repeated presses
                    return
                if event != "enter" or self.answer == 1:
                    self.cast()
                else:
                    self.mode = "watch"
            elif event in ("up", "down", "j", "k", "tab", "backtab"):
                self.answer = 1 - self.answer
            elif event in ("n", "N", "esc", "q", "x"):
                self.mode = "watch"
            return
        if self.mode == "diary":
            return self.key_diary(event)
        if self.mode == "help":                                  # Close, and if the key belongs to another feature, do that as well
            self.mode = "watch"
            if event != "q" and (event == "?" or event not in ANYWHERE):
                return
        if event == "q":
            self.quit = True
        elif event == "esc":
            if self.only and not self.selected:
                self.narrow([])
            self.selected = None
        elif event == "enter":
            self.visit()
        elif event == "o":
            self.alone()
        elif event == "t":
            if not (self.selected or self.only and self.only.tops):
                return self.say(tr("Pick a fish first, with the arrow keys or the mouse"))
            self.mode, self.root, self.answers = "tree", self.selected, (None, {})
            self.cursor = next((i for i, (_, ps) in enumerate(self.lineage()) if ps[0].key == self.selected), 0)
        elif event == "?":
            self.mode = "help"
        elif event == "d":
            self.mode, self.cursor = "diary", 0
        elif event == "/":
            self.mode, self.query, self.cursor = "search", "", 0
        elif event == "v":
            self.selected = None
            self.view(True)
        elif event == "n":
            self.labels = not self.labels
            self.say(tr("Names are back") if self.labels else tr("Names are hidden. Press n to bring them back"))
        elif event == " ":
            self.paused = not self.paused
        elif event in ("+", "=", "-", "_"):
            self.crowd(1 if event in "+=" else -1)
        elif event == "x":
            self.ask("kill") if self.selected in self.world.creatures else self.cast_about()        # From the list, if nothing is selected
        elif event == "f":
            self.ask("freeze")
        elif event == "s":
            self.slow()
        elif event == "b":
            self.bell()
        elif event == "c":
            self.copy()
        elif event == "g":
            self.cast_about()
        elif event == "w":
            self.mode, self.cursor = "why", 0
        elif event == "m":
            self.world.feed()
        elif event == "r":
            self.rewind()
        elif event == "p":
            self.parent()
        elif event in ("tab", "backtab"):
            self.cycle(1 if event == "tab" else -1)
        elif event in ("left", "h", "down", "j", "up", "k", "right", "l"):
            dx, dy = {"left": (-1, 0), "h": (-1, 0), "right": (1, 0), "l": (1, 0),
                      "up": (0, -1), "k": (0, -1), "down": (0, 1), "j": (0, 1)}[event]
            now = self.world.creatures.get(self.selected)
            if now is None:
                self.cycle(1)
            else:
                self.select(self.world.toward(now, dx, dy) or now)

    def paste(self, text: str) -> None:
        """Pasted text is something to find, wherever it is pasted. It is never read as keys."""
        text = "".join(filter(str.isprintable, next((row for row in text.splitlines() if row.strip()), ""))).strip()
        if (number(text) is None or " " in text) and (address := ADDRESS.search(text.casefold())):            # A whole row that a server printed
            text = re.split(r"[\s,)]", address[0], maxsplit=1)[0]
        if not text or self.strip or self.bare or self.mode not in ("watch", "search", "only"):
            return
        if self.mode == "watch":
            self.mode, self.query = "search", ""
        self.query, self.cursor = unicodedata.normalize("NFC", self.query + text)[:TYPED], 0       # Names copied from the Mac's Finder come with Korean taken apart

    def typing(self, event: str) -> None:
        """The keys that change what is typed, the same in every panel with a text field."""
        query = (self.query[:-1] if event == "back" else re.sub(r"[^\s,/]*[\s,/]*$", "", self.query, count=1) if event == "word" else "" if event == "wipe"
                 else unicodedata.normalize("NFC", self.query + event) if len(event) == 1 and event.isprintable() and len(self.query) < TYPED else None)
        if query is not None:
            self.query, self.cursor = query, 0

    def entry(self, head: str) -> str:
        """What is typed, as far as there is room for it. The end stays in sight, because that is where one types."""
        text, room = self.query, self.cols - 5 - width(head)
        if width(text) > room:
            while width(text) > room - 1:
                text = text[1:]
            text = "…" + text
        return text

    def pass_on(self, event: str, on: Proc | None = None) -> None:
        """A key the open panel doesn't use. Other features work without closing the panel first. on is what the panel points at."""
        if event not in ANYWHERE:
            return
        mode, self.mode = self.mode, "watch"
        if not on and mode in ("why", "net") and event in "sfbcpotx":       # Nothing is pointed at: a full disk is nobody's fault, least of all that of the fish picked earlier
            self.selected = None
        if on and event == "o":
            return self.single(on)
        if on and event in "sfbcpotx":
            self.show(on)
        self.key(event)
        if event in "nm+=-_ " and self.mode == "watch":          # Keys that only change the view leave the panel open
            self.mode = mode

    def press(self, do) -> None:
        """A mouse click on a hint, a list row or a state in the header."""
        if isinstance(do, str):
            return self.key(do)
        what, which = do
        if what == "find":
            self.mode, self.query, self.cursor = "search", which, 0
        elif self.mode == "confirm":                             # Only picks. Killing takes the confirm as well
            self.answer = which
        elif which == self.cursor:                               # Clicking the pointed row again picks it
            self.key(" " if self.mode == "net" else "enter")
        else:
            if self.mode == "net" and which < len(groups := self.catch()):
                self.point = groups[which][:2]
            self.cursor = which

    def crowd(self, step: int) -> None:
        """More fish, or fewer with only the big ones left."""
        at = CROWDS.index(self.world.many) + step
        if not 0 <= at < len(CROWDS):
            return self.say(tr("That's as few as it gets") if step < 0 else tr("That's as many as it gets"))
        was, self.world.many = self.world.cap, CROWDS[at]
        self.world.resize(self.cols, self.world.h)
        if self.world.cap == was:                                # A small or large window won't change any further
            self.world.many = CROWDS[at - step]
            return self.say(tr("That's as few as this window gets") if step < 0 else tr("That's as many as this window holds"))
        if self.world.sample:
            self.world.update(self.world.sample, {self.selected} if self.selected else set())
        self.say(tr("Showing up to {cap} fish", cap=self.world.cap) + (tr(", a good fit for this window") if self.world.many == 1 else tr(", keeping the heaviest") if step < 0 else ""))

    def cycle(self, step: int) -> None:
        order = sorted(self.world.pickable(), key=lambda c: (-c.proc.rss, c.proc.pid))
        if not order:
            return
        keys = [c.key for c in order]
        at = keys.index(self.selected) + step if self.selected in keys else (0 if step > 0 else -1)
        self.selected = keys[at % len(keys)]

    def show(self, proc: Proc) -> None:
        """Selects. Brings in something that wasn't in the aquarium."""
        if not self.near(proc.key):
            bell = self.only.bell                                # Adds one instead of dropping what is being shown
            self.narrow([*self.only.wants, Want(proc.title, key=proc.key)], self.only)
            self.only.bell = bell
            self.say(tr("Showing {title} too", title=proc.title), 8)
        self.selected = proc.key
        self.world.update(self.world.sample, {proc.key})

    def above(self, p: Proc) -> Proc | None:
        """Its parent, or the app that macOS started it for. An orphan has none."""
        pid = 0 if p.orphan else p.ppid if p.ppid > 1 else self.owners().get(p.pid, 0)        # systemd --user may have adopted it
        return next((q for q in self.everyone() if q.pid == pid and pid > 1), None)

    def parent(self) -> None:
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("Pick a fish first, with the arrow keys or the mouse"))
        up = self.above(c.proc)
        if up is not None and not self.near(up.key):
            return self.say(tr("{title}: this is the top here. Show everything to go higher", title=c.proc.title))
        if up is None:
            return self.say(tr("{title}: has no parent", title=c.proc.title) if c.proc.orphan else tr("{title}: its parent is the system", title=c.proc.title))
        self.show(up)

    def slow(self) -> None:
        """Moves it to low priority or back. Asks first only where it can't be undone (Linux)."""
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("Pick a fish first, with the arrow keys or the mouse"))
        on = not c.proc.slow
        if on and self.source.sticky(c.proc):
            return self.ask("slow")
        self.ease(c, on)

    def ease(self, c: Creature, on: bool) -> None:
        name = c.proc.title
        problem = self.source.protected(c.proc, self.everyone()) or self.source.slow(c.proc, on)
        self.say(problem or (tr("{name}: now runs slowly and makes way for others. Press s for full speed", name=name) if on else tr("{name}: back to full speed", name=name)), 7)
        if not problem:
            self.slowed.pop(c.key, None)
            family = [c.proc, *self.family(c.key)]
            self.easing = (name, {p.key for p in family}, sum(p.watts for p in family), time.monotonic()) if on else None
            if on:
                self.slowed[c.key] = c.proc
                self.brood[c.key] = [p.key for p in family[1:] if p.uid == self.source.uid and not p.system]       # It may end before the next look
            self.resample()

    def bell(self) -> None:
        c = self.world.creatures.get(self.selected)
        if c is None and self.only:                              # The whole current scope, if nothing is selected
            self.only.bell = self.world.awaited = not self.only.bell
            return self.say(f"{self.only.title}: " + ((tr("you'll get a sound and a notification when it starts and when it's done") if self.demo or notifies() else tr("you'll hear a sound when it starts and when it's done")) if self.only.bell else tr("won't notify you anymore")))
        if c is None:
            return self.say(tr("Pick a fish first, with the arrow keys or the mouse"))
        if c.proc.zombie:
            return self.say(tr("This process has already ended"))
        self.world.bells ^= {c.key}
        self.say(f"{c.proc.title}: " + (tr("won't notify you anymore") if c.key not in self.world.bells else (tr("when it finishes working,") if c.proc.agent else tr("when it ends,")) + (tr(" you'll get a sound and a notification") if self.demo or notifies() else tr(" you'll hear a sound"))))

    def copy(self) -> None:
        """Copies the folder and command, so something killed can be started again later."""
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("Pick a fish first, with the arrow keys or the mouse"))
        self.hand(c.proc, self.recipe(c.proc))

    def recipe(self, proc: Proc) -> str:
        """One line that starts it again. Empty if it can't be kept exact. Only while it is alive."""
        command = self.source.command(proc) if len(proc.args) < LONG_ARGS else ""       # Running a cut-off command could do something unintended
        place = self.source.folder(proc) if command and not proc.bundled else ""
        if not (self.demo or place.isascii() and "?" not in place or os.path.isdir(place)):        # Made fit to be shown, its name is no longer the name
            return ""
        return self.source.recipe(place if place != "/" else "", command) if command else ""

    def site(self) -> str:
        """The address of the server picked. Empty if a browser has nothing to show for it."""
        c = self.world.creatures.get(self.selected)
        p = c.proc if c else None
        p = next((q for q in self.family(p.key) if q.server and not q.database), p) if p and p.starter and not p.server else p       # npm has it one below
        return f"http://localhost:{p.ports[0]}" if p and p.server and p.uid == self.source.uid and not (p.system or p.database or p.zombie) else ""

    def visit(self) -> None:
        url, c = self.site(), self.world.creatures.get(self.selected)
        if url and c.proc.stopped:                               # The browser would wait for an answer that never comes
            self.say(tr("{title}: paused, so it can't answer. Press f to go on", title=c.proc.title))
        elif url and self.demo:
            self.say(tr("Just practice, so it isn't really opened: {url}", url=url))
        elif url:
            self.address = url
        elif c:
            self.say(tr("{title}: not a server you can open in a browser", title=c.proc.title))

    def hand(self, proc: Proc, recipe: str) -> None:
        if not recipe:
            return self.say(tr("The command is too long, so it wasn't copied") if len(proc.args) >= LONG_ARGS else tr("This command can't be copied exactly, so it wasn't copied"))
        self.clipboard = recipe
        self.say(tr("Copied: {recipe}", recipe=recipe))

    def remember(self) -> None:
        """How to start each program again, noted while it is alive. Once it has ended, nobody can tell."""
        known, self.recipes = self.recipes, {}
        for key, e in self.diary.entries.items():
            args, recipe = known.get(key, (None, ""))
            self.recipes[key] = (args, recipe) if e.end or args == e.proc.args else (e.proc.args, self.recipe(e.proc) or recipe)      # One that is just ending has lost its command, and some write a title over it

    def key_diary(self, event: str) -> None:
        found = self.diary.rows()
        e = found[min(self.cursor, len(found) - 1)] if found else None
        if event in ("up", "k", "backtab", "down", "j", "tab"):
            self.cursor = max(0, min(len(found) - 1, self.cursor + (1 if event in ("down", "j", "tab") else -1)))
        elif event == "c" and e:                                 # To start again what has ended, or was killed by mistake
            self.mode = "watch"
            self.hand(e.proc, self.recipes.get(e.proc.key, (None, ""))[1])
        elif event == "enter" and e and not e.end:
            self.mode = "watch"
            self.show(e.proc)
        elif event not in ANYWHERE or event == "d":              # Any other key closes it
            self.mode = "watch"
        elif e and e.end and event in "sfbpt":                   # Not to the fish picked earlier, which isn't what the row says
            self.say(tr("This process has already ended"))
        else:
            if e and e.end and event in "xo":                    # From the list
                self.selected = None
            self.pass_on(event, e.proc if e and not e.end else None)

    def berth(self, p: Proc, kin: bool = False) -> str:
        """The port that tells one server from another of the same name, as in " :3000". Stays the same while the net is open, or the row being pointed at would turn into another."""
        if p.key not in self.berths or self.mode not in ("net", "confirm"):
            self.berths[p.key] = next((q.ports[0] for q in [p, *(self.family(p.key) if kin else ())] if q.server), 0)
        port = self.berths[p.key]
        return f" :{port}" if port else ""

    @staticmethod
    def fronts(p: Proc) -> bool:
        """Whether it goes by the port of the server under it. npm and scripts do. A terminal, a shell one types in and an AI are more than that server."""
        return p.starter or bool(p.task) and not p.agent

    @per_sample
    def suspects(self) -> list[tuple[str, str, list[Proc]]]:
        """What is worth catching with the net: (name, reason, processes). Nothing is picked automatically."""
        found: dict[tuple, list[Proc]] = {}
        everyone, now = self.everyone(), time.time()
        apps = {p.pid for p in everyone if p.bundled}                  # Servers run by an app are the app's own business
        for p in everyone:
            if p.uid != self.source.uid or p.system or p.zombie or p.database or not self.near(p.key):        # A database is quiet for days and still needed
                continue
            e = self.diary.entries.get(p.key)
            lost = p.orphan or p.stopped
            why = (p.trouble if lost
                   else tr("idle on port {port}", port=p.ports[0]) if p.server and p.cpu < 1 and p.ppid not in apps and now - p.start > 86400
                   else tr("busy nonstop") if p.key in self.world.toiled else "")
            if why and not self.source.protected(p, everyone):
                port = self.berth(p, lost or self.fronts(p)) if lost or p.key in self.world.toiled else ""       # npm has no port of its own, but the one under it does. An idle server has it in the reason
                found.setdefault((p.title + port, why), []).append(p)
        rank = {ORPHAN: 0, STOPPED: 1}
        return sorted(((name, why, ps) for (name, why), ps in found.items()),
                      key=lambda g: (rank.get(g[1], 2), not any(self.berths.get(p.key) for p in g[2]), -len(g[2]), -sum(p.rss for p in g[2]), g[0]))       # A forgotten server before forgotten shells

    @per_sample
    def others(self) -> list[tuple[str, str, list[Proc]]]:
        """Everything else that can be killed. Only the main process of an app, and only the topmost of the rest. Helpers go along with them."""
        found: dict[str, list[Proc]] = {}
        everyone, odd = self.everyone(), {p.key for _, _, ps in self.suspects() for p in ps}
        apps: dict[str, list[Proc]] = {}
        for p in everyone:
            if p.bundled and p.uid == self.source.uid and not (p.system or p.zombie):
                apps.setdefault(p.app, []).append(p)
            if p.uid == self.source.uid and not (p.system or p.zombie) and p.key not in odd and self.near(p.key):
                found.setdefault(p.app if p.bundled else p.title, []).append(p)
        out, owned = [], self.owners()
        for name, ps in found.items():
            pids, app = {p.pid for p in ps}, [p for p in ps if p.bundled]
            every = apps.get(name, app)
            main = [leader_of([p for p in every if p.pid not in owned] or every)] if app else []        # Of the whole app. A helper must not stand in for one that is above, or can't be killed
            if main and not self.near(main[0].key):
                main = [leader_of(app)]
            tops = [p for p in main if p.key not in odd] + [p for p in ps if not p.bundled and p.ppid not in pids]        # A command may have the name of an app
            tops = [p for p in tops if not self.source.protected(p, everyone)]
            docks: dict[str, list[Proc]] = {}
            for p in tops:
                docks.setdefault("" if p.bundled else self.berth(p, self.fronts(p)), []).append(p)        # Two projects may both be npm run dev, and closing one must not close the other
            out += [(name + port, "", ps) for port, ps in docks.items()]
        return sorted(out, key=lambda g: (-self.weigh(g[2])[0] - 3 * self.weigh(g[2])[1], g[0]))

    def weigh(self, procs: list[Proc]) -> tuple[float, float]:
        """Memory (MB) and CPU, descendants included."""
        every = {q.key: q for p in procs for q in [p, *self.family(p.key)]}.values()
        return sum(q.mb for q in every), sum(q.cpu for q in every)

    def catch(self) -> list[tuple[str, str, list[Proc]]]:
        """Everything the net can hold, likely ones first. Keeps the first-seen order, so rows don't swap while the user is choosing."""
        groups = [*self.suspects(), *self.others()]
        for g in groups:
            self.rank.setdefault(g[:2], len(self.rank))
        groups.sort(key=lambda g: self.rank[g[:2]])
        self.cursor = next((i for i, g in enumerate(groups) if g[:2] == self.point), max(0, min(self.cursor, len(groups) - 1)))
        self.point = groups[self.cursor][:2] if groups else None
        return groups

    def cast_about(self) -> None:
        """Opens the net."""
        self.mode, self.cursor, self.basket, self.rank, self.point = "net", 0, set(), {}, None

    @per_sample
    def family(self, key: tuple) -> list[Proc]:
        """All descendants of this process."""
        return descendants(self.everyone(), key[0])

    def moorings(self, p: Proc) -> list[int]:
        """The ports that should be free once this is gone. npm and shells have none of their own, and may end without the server under them."""
        return [*p.ports, *(port for q in self.family(p.key) if q.server for port in q.ports)]

    def work(self, procs: list[Proc]) -> str:
        """What these processes and their descendants are doing now. Empty if idle."""
        family = [q for p in procs for q in [p, *self.family(p.key)] if q.cpu >= 1 or MIC in q.holds or SOUND in q.holds]
        return max(family, key=lambda q: q.cpu).title if family else ""

    def warning(self, procs: list[Proc]) -> str:
        """What would be noticed right after killing: a call or music cuts off, or the computer can sleep again."""
        family = [q for p in procs for q in [p, *self.family(p.key)]]
        holds, bases = {hold for q in family for hold in q.holds}, list(dict.fromkeys(q.title for q in family if q.database))
        if self.world.boxes and any(p.virtual for p in procs):
            return tr("All its containers stop too ({count}). For just one, use docker stop", count=len(self.world.boxes))
        return (tr("{fit} is a database. Programs using it may fail", fit=fit(', '.join(bases), 24)) if bases else
                tr("It's using the mic. A call or recording would be cut off") if MIC in holds else tr("It's playing sound right now") if SOUND in holds
                else tr("It's keeping the computer awake. Without it the computer may sleep") if AWAKE in holds else "")

    def basketful(self) -> list[Proc]:
        return [p for name, why, ps in self.catch() if (name, why) in self.basket for p in ps]

    def key_net(self, event: str) -> None:
        groups = self.catch()
        step = {"up": -1, "k": -1, "down": 1, "j": 1, "tab": 1, "left": -8, "right": 8}.get(event, 0)
        if event in ("esc", "q", "g", "x"):
            self.mode = "watch"
        elif step and groups:
            self.cursor = max(0, min(len(groups) - 1, self.cursor + step))
            self.point = groups[self.cursor][:2]
        elif event == "/":
            self.mode, self.query, self.cursor = "search", "", 0
        elif event == " " and groups:
            self.basket ^= {groups[self.cursor][:2]}
        elif event == "a":
            every = {g[:2] for g in groups if g[1] and not self.work(g[2])}      # Only the likely ones. Those at work and all the others can only be added one at a time
            self.basket = set() if self.basket >= every else every
        elif event == "enter" and groups:
            if not self.basket:                                  # The one pointed at, if none were added
                self.basket = {groups[self.cursor][:2]}
            self.action, self.mode, self.target, self.force = "net", "confirm", None, False
            self.caged = self.basketful()                        # Leave alone what appeared while we were asking
            if not self.caged:                                   # What was picked has ended meanwhile
                self.mode, self.basket = "net", set()
                return self.say(tr("It's already gone"))
            self.asked_at, self.answer = time.monotonic(), 0
        elif event != " ":
            self.pass_on(event, max(groups[self.cursor][2], key=lambda p: p.cpu) if groups else None)

    def reasons(self) -> list[Reason]:
        """Why it is slow, or why it was at the time being shown."""
        if self.past:
            return reasons(self.past.sample, self.past.gains, toiled=self.past.toiled)
        return self.now_slow()

    @per_sample
    def now_slow(self) -> list[Reason]:
        return reasons(self.world.sample, self.world.gains, toiled=self.world.toiled) if self.world.sample else []

    def key_why(self, event: str) -> None:
        found = self.reasons()
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        if self.past and event not in ("up", "k", "backtab", "down", "j", "tab"):       # What is past can only be looked at. Its programs may be gone
            if event == "enter" and found:
                alive = {p.key: p for p in self.everyone()}
                mine = next((alive[p.key] for _, _, ps in found[self.cursor].who for p in ps if p.key in alive), None)
                if mine is None:
                    return
                self.mode, self.past = "watch", None
                return self.show(mine)
            if event in ("esc", "q", "w", "r", "left", "right", "h", "l"):
                self.mode = "back"
                return self.key_back(event) if event in ("left", "right", "h", "l") else None
            if event in ANYWHERE and event not in "sfbcpxg":
                self.key_back(event)
            return
        if event in ("esc", "q", "w"):
            self.mode = "watch"
        elif event in ("up", "k", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "j", "tab"):
            self.cursor = min(max(0, len(found) - 1), self.cursor + 1)
        else:
            mine, everyone = [p for _, _, ps in (found[self.cursor].who if found else []) for p in ps[:1]], self.everyone()
            one = next((p for p in mine if not self.source.protected(p, everyone)), mine[0] if mine else None)       # The ones we can act on first
            if event == "enter":
                self.mode = "watch"
                return self.show(one) if one else None
            self.pass_on(event, one)                             # Slows or kills right from here. Killing still asks

    def rewind(self) -> None:
        """Back in time. Starts from the busy time that just passed, or else from now."""
        if len(self.tape.frames) < 6:
            self.say(tr("No history yet. It takes a note every 5 seconds"))
            return
        self.mode, self.selected = "back", None
        self.past = Past(self.cols, max(1, self.rows - self.top - 6 - self.airy), self.source.uid, self.tape)
        peaks = self.tape.peaks() if self.only and not self.only.run else []             # If what was being shown has already ended, go to when it was busy
        self.past.visit(peaks[0] if peaks else self.tape.find(self.lately[0]) if self.lately and not self.only else len(self.tape.frames) - 1)

    def key_back(self, event) -> None:
        past, last = self.past, len(self.tape.frames) - 1
        event = event if isinstance(event, tuple) else plain(event)
        step = max(1, round(last / (self.cols * 2)))             # One dot at a time; up and down jump further
        to = past.where
        if event in ("esc", "q", "r", "enter"):
            self.mode, self.past = "watch", None
            return
        if event == "n":
            self.labels = not self.labels
            return
        if event == "w":                                         # Why it was slow then
            self.mode, self.cursor = "why", 0
            return
        if event in ("/", "o", "t", "d", "?", "v"):              # Comes back to now and does that. Keys that kill or slow aren't taken from an old screen
            self.mode, self.past = "watch", None
            return self.key(event)
        if isinstance(event, tuple):                             # Clicking the wave sends the boat there
            if self.top <= event[2] < self.top + past.surface:
                to = round(event[1] / max(1, self.cols - 1) * last)
        elif event in ("tab", "backtab"):
            peaks, near = self.tape.peaks(), max(2, last // 40)
            before = [i for i in peaks if i < past.where - near] if event == "tab" else [i for i in reversed(peaks) if i > past.where + near]
            if peaks and (before or event == "tab"):
                to = before[0] if before else peaks[0]
        else:
            to += {"left": -step, "h": -step, "right": step, "l": step, "up": -12 * step, "k": -12 * step, "down": 12 * step, "j": 12 * step}.get(event, 0)
        to = max(0, min(last, to))
        if to != past.where:
            past.visit(to)

    def ask(self, action: str) -> None:
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("Pick a fish first, with the arrow keys or the mouse"))
        if c.state == "hooked":
            return
        reason = self.source.protected(c.proc, self.everyone())
        if reason:
            return self.say(reason)
        if action == "freeze" and (c.proc.stopped or c.key in self.iced):       # Thawing needs no permission. Just paused, it may not show yet
            problem = self.source.freeze(c.proc, False)
            self.say(problem or tr("{title}: running again", title=c.proc.title))
            if not problem:
                self.thawed[c.key] = time.monotonic()
                self.iced.pop(c.key, None)
                self.resample()
            return
        self.target, self.action, self.mode = c.proc, action, "confirm"
        self.force = action == "kill" and c.key in self.escaped
        self.asked_at, self.answer = time.monotonic(), 0

    def restore(self) -> None:
        """Puts back what was paused or slowed here. Only what couldn't be restored remains."""
        left = lambda problem: problem and problem != tr("It's already gone")
        self.iced = {k: v for k, v in list(self.iced.items()) if left(self.source.freeze(v[0], False))}        # A copy, because on Windows this may run beside the main thread
        self.slowed = {p.key: p for p in unslow(self.source, list(self.slowed.values()), self.brood, self.everyone())}

    def cast(self) -> None:
        if self.action == "net":
            self.called = {p.key: p.title + self.berth(p) for p in self.caged}       # As the panel says it, so before it closes
        self.mode, proc = "watch", self.target
        if self.action == "net":
            self.caged = [p for p in self.caged if not self.moved(p)]
            if not self.caged:
                return self.say(tr("It's already gone"))
            stubborn = [p for p in self.caged if p.key in self.escaped]
            result = {k: v for some, force in (([p for p in self.caged if p not in stubborn], False), (stubborn, True)) if some for k, v in self.source.kill_all(some, force).items()}
            keys = {k for k, problem in result.items() if not problem}
            if not keys:
                return self.say(next((v for v in result.values() if v), tr("There's nothing to kill")))
            self.under.update({p.key: (left, p in stubborn, None, time.monotonic()) for p in self.caged if p.key in keys and (left := self.beneath(p))})
            self.world.cast_net(keys)
            before, _, ports = self.haul or (set(), 0, set())    # Those of a moment ago may still be on their way
            self.haul = (keys | before, time.monotonic(), ports | {port for p in self.caged if p.key in keys for port in self.moorings(p)})
            self.say(tr("Killing {count}…", count=len(keys)), 6)
            return self.resample()
        c = self.world.creatures.get(proc.key) if proc else None
        if c is None or not c.alive:
            return self.say(tr("It's already gone"))
        if self.action == "freeze":
            problem = self.source.freeze(proc, True)
            self.say(problem or tr("{title}: paused. Press f to go on", title=proc.title))
            if not problem:
                self.iced[proc.key] = (proc, time.monotonic())
                self.resample()
            return
        if self.action == "slow":
            return self.ease(c, True)
        left, problem = self.beneath(proc), self.source.kill(proc, self.force)
        if problem:
            return self.say(problem)
        if left:
            self.under[proc.key] = left, self.force, None, time.monotonic()
        self.world._set(c, "hooked")
        tip = "" if self.tipped or not self.recipes.get(proc.key, (None, ""))[1] else tr(" To start it again, copy its command from d")        # Said only once
        self.tipped = self.tipped or bool(tip)
        self.closing[proc.key] = tip, self.moorings(proc), time.monotonic()
        self.say(tr("{title}: killing…", title=proc.title) + tip, 8 if tip else 4.5)
        self.resample()

    def seek(self, text: str) -> None:
        """Starts with something to find, as in bowltop 3000."""
        text = tidy(text.replace("\\", "/") if WINDOWS else text)[:TYPED]                                   # The shell has already turned ~ into the whole path
        self.mode, self.query, self.cursor, self.sought = "search", text, 0, text

    def found(self) -> None:
        """Goes straight to it if there is only one it can be. Otherwise the list stays open to pick from."""
        hits = self.meant(self.sought)
        if hits:
            self.sought = ""
        if len(hits) == 1 and not self.strip:
            self.mode = "watch"
            self.show(hits[0])

    def meant(self, q: str) -> list[Proc]:
        """What was asked for on the command line. On Linux the port of a container belongs to root, so nobody seems to have it, but Docker told us."""
        q = self.heard(typed(q))
        found = self.search(q)
        return exact(q, found, self.everyone()) or [p for p in found if p.virtual and number(q) is not None and self.packed(typed(q))][:1]

    def matches(self) -> list[Proc]:
        return self.search(self.heard(typed(self.query)))

    @per_sample
    def heard(self, q: str) -> str:
        """What was meant. If nothing goes by that name, the Korean keyboard may have been left on, and those keys spell one that is there."""
        return other if (other := latin(q)) != q and not self.search(q) and self.search(other) else q

    @per_sample
    def named(self, text: str) -> str:
        """The same for "show only this", where each name between commas counts by itself."""
        there = lambda name: any(o.procs for o in self.offers(name))
        return ",".join(latin(part) if latin(part) != part and not there(part) and there(latin(part)) else part for part in text.split(","))

    @per_sample
    def topics(self) -> list[tuple[str, list[Proc]]]:
        """Words to show before anything is typed. Only the ones that match something now."""
        return [(word, found) for word in TOPICS if (found := [p for p in self.search(typed(word)) if self.means(p, typed(word))])]

    @per_sample
    def lacking(self, q: str) -> str:
        """What to say when nothing was found. For a port, whether it is free is what was really asked."""
        port = number(q)
        free = self.source.vacant(port) if port and port < 65536 else None
        return tr("Port {port} is free", port=port) if free else tr("Port {port} is taken by something not seen here, maybe another user's", port=port) if free is False else ""

    def means(self, p: Proc, q: str) -> bool:
        """Whether the word says what this one is or does, rather than being somewhere in its name."""
        return bool(p.agent if q in also("ai") else p.trouble and says(q, STATES[p.trouble]) or self.measure(p, q)[0] or any(q in also(*HOLDS[hold][1]) for hold in p.holds))

    def packed(self, q: str) -> list[str]:
        """The containers this word finds, by a part of the name or by a port. Docker holds the ports of all of them, so the process alone says nothing."""
        port = number(q)
        return [box[0] for box in self.world.boxes if len(q) > 1 and q in box[0].casefold() or port is not None and port in getattr(box, "ports", ())]

    @per_sample
    def search(self, q: str) -> list[Proc]:
        if not q:
            return []
        flat = lambda text: text.replace("\\", "/") if WINDOWS else text         # Folders are kept with / there too
        q, port, home = flat(q), number(q), HOME.casefold()
        if home and (q + "/").startswith(home + "/"):            # Folders are kept with ~, commands with the whole path
            q = "~" + q[len(home):]
        q = q.rstrip("/") or q                                   # As Tab leaves it
        long = len(q) > 1 or q == "~"
        whole = (home + q[1:] if q == "~" or q.startswith("~/") else q) or q
        found, porter = [], None
        places = {pid: tidy(place).casefold() for pid, place in self.places().items()} if long else {}
        if self.packed(q):                                       # A whale can also be found by container name, even if a small window has no room for one now
            porter = self.world.porter() or next((p.key for p in sorted(self.everyone(), key=lambda p: -p.rss) if p.virtual), None)
        for p in self.everyone():
            name, app = p.title.casefold(), p.app.casefold()
            rank = (0 if port in p.ports else 1 if q == str(p.pid) else 2 if name.startswith(q)
                    else 3 if q in name or q in app or q in p.name.casefold() else 4 if long and (q in (args := flat(p.args.casefold())) or whole in args or q in (place := places.get(p.pid, "")) or whole in place) else None)
            much = self.measure(p, q)[1]
            if self.means(p, q):
                if q in also("ai", "db"):                            # So short that many names have it in the middle. AIs go busiest first
                    found.append((-1, -p.cpu if q in also("ai") else -much, -p.rss, p.pid, p))
                    continue
                rank = 2
            if p.key == porter and rank is None:
                rank = 2
            if rank is not None:
                found.append((rank, -much if rank == 2 else 0, -p.rss, p.pid, p))
        whole = q in also("memory", "cpu")                       # Cut short, as in memo, it may be the name of an app
        if (whole or not any(f[0] < 4 for f in found)) and (load := says(q, "memory") and (lambda p: p.mb) or says(q, "cpu") and (lambda p: p.cpu)):       # What is growing, or else the heaviest. Those that only have the word in their name come after
            most = [f for f in found if self.means(f[4], q)] or [(2, -load(p), -p.rss, p.pid, p) for p in sorted(self.everyone(), key=load)[-20:] if load(p) >= 1]
            found = most + [(3, *f[1:]) for f in found if f[0] < 4 and f[4].key not in {m[4].key for m in most}]
        if found and min(f[0] for f in found) < 0:               # Names containing "ai" or "db" only when there is no AI or database at all
            found = [f for f in found if f[0] < 0]
        if any(port in f[4].ports for f in found) or any(self.means(f[4], q) for f in found):              # "server" somewhere in the command of a shell says nothing when there are servers, nor does a port number
            found = [f for f in found if f[0] < 4]
        return [p for *_, p in sorted(found, key=lambda f: (not self.near(f[4].key), f[:4]))]        # Inside the current scope first

    def measure(self, p: Proc, q: str) -> tuple[str, float]:
        """When searching by network, disk, gpu, battery, memory or busy: (text, amount) this one uses. Empty if it is another word or nothing is used."""
        gain, toil = self.world.gains.get(p.school), self.world.toiled.get(p.key)
        return ((tr("{time}", "so far", time=ago(time.time() - p.start)), -p.ports[0]) if p.server and says(q, "server") or p.ports and says(q, "port") else
                (tr("database"), p.mb) if p.database and says(q, "db", "database") else
                (traffic(p.net), sum(p.net)) if p.online and says(q, "internet", "network") else
                (digging(p.disk), sum(p.disk)) if max(p.disk) >= 5e5 and says(q, "disk") else
                (f"{p.gpu:.0f}%", p.gpu) if p.gpu >= 3 and says(q, "gpu", "graphics") else
                (self.power(p.watts, digits=2), p.watts) if p.watts >= self.source.faint * 0.4 and says(q, "power", "battery") else
                (f"+{size(gain)}", gain) if gain and says(q, "memory") else
                (lasting(toil), toil) if toil and q in also("busy", "sweat") else ("", 0.0))

    def key_search(self, event: str) -> None:
        found = self.matches() if self.query.strip() else self.topics()
        if event == "esc":
            self.mode = "watch"
        elif event in ("up", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "tab"):
            self.cursor = min(max(0, len(found) - 1), self.cursor + 1)
        elif event == "enter" and not self.query.strip():       # Picking a word is the same as typing it
            if found:
                self.query, self.cursor = found[min(self.cursor, len(found) - 1)][0], 0
        elif event == "enter":
            if found:                                            # With nothing found it stays open, so what was typed can be fixed
                self.mode = "watch"
                self.show(found[min(self.cursor, len(found) - 1)])
        else:
            self.typing(event)

    # ------------------------------------------------------------ Screen

    def draw(self) -> Canvas:
        canvas, self.zones = Canvas(self.cols, self.rows), []
        if self.cols < 16 or self.rows < 4:
            canvas.write(0, self.rows // 2, fit(tr(" Window too small"), self.cols), GRAY)
            return canvas
        if self.strip:
            self.world.draw(canvas, None, None)
            return canvas
        if self.bare:
            self.world.draw(canvas, None, False)
            return canvas
        foot = {"help": self.foot_help, "diary": self.foot_diary, "net": self.foot_net, "why": self.foot_why, "search": self.foot_search, "only": self.foot_only, "tree": self.foot_tree, "confirm": self.foot_confirm, "back": self.foot_back}.get(
            self.mode, self.foot_watch)
        c, top = self.world.creatures.get(self.selected), self.top
        if c and self.mode == "confirm" and self.target:                        # Push the aquarium up so what is being caught can be seen
            top -= max(0, c.bounds()[3] + self.top + 2 - foot(canvas))
        lit = set()
        if self.mode == "net":                                   # Moving between rows lights up the matching fish
            groups = self.catch()
            lit = {p.key for p in groups[self.cursor][2]} if groups else set()
        if self.mode == "confirm" and self.action == "net":      # What is about to be killed
            lit = {p.key for p in self.caged}
        if self.mode == "search":
            found = self.matches()
            lit = {found[min(self.cursor, len(found) - 1)].key} if found else set()
        if self.mode == "why":
            found = self.reasons()
            lit = {p.key for _, _, ps in found[min(self.cursor, len(found) - 1)].who for p in ps} if found else set()
        if self.mode == "only":
            found = self.offers(self.named(self.query))
            lit = {p.key for p in found[min(self.cursor, len(found) - 1)].tops} if found else set()
        if self.mode == "tree":
            rows = self.lineage()
            lit = {p.key for p in rows[min(self.cursor, len(rows) - 1)][1]} if rows else set()
        there = (self.past or self.world).creatures
        low = [(b := there[k]).bounds()[3] + (not b.floor) for k in lit if k in there]
        if low:                                                  # If the pointed fish is hidden by the bottom panel, push the aquarium up until even its name tag shows
            top -= max(0, max(low) + self.top + 1 - foot(canvas))
        if self.past:
            self.past.draw(canvas, None, self.labels, top, lit)
        elif self.mode != "help" or not self.pictures:
            listed = self.mode in ("net", "why", "tree", "search", "only") or self.mode == "confirm" and self.action == "net"
            self.world.draw(canvas, None if listed and self.selected not in lit else self.selected, self.labels, top, lit)        # Only what the panel points at is white
        self.header(canvas)
        foot(canvas)
        return canvas

    def line(self, canvas: Canvas, y: int, parts: list, x: int = 2) -> int:
        """[(text, style), ...] on one row, shortened if it overflows. With a third item it is clickable, and list rows can be clicked anywhere."""
        for text, style, *do in parts:
            text = fit(text, self.cols - 2 - x)
            canvas.write(x, y, text, style)
            if text == "▏":                                      # Where one types
                canvas.caret = x, y
            if do and text:
                self.zones.append((y, 0, self.cols, do[0]) if do[0][0] == "row" else (y, x, x + width(text), do[0]))
            x += width(text)
        return x

    def foot(self, canvas: Canvas, lines: list, accent: bool = False) -> int:
        """Draws the bottom area and returns its first row, which is a horizontal line."""
        lines = lines[-(self.rows - 2):]
        y = self.edge = self.rows - len(lines) - 1
        for row in range(y, self.rows):
            canvas.clear(row)
        canvas.write(0, y, "─" * self.cols, ACCENT if accent else FAINT)
        for i, parts in enumerate(lines, y + 1):
            self.line(canvas, i, parts)
        return y

    def folded(self, text: str, style: str, indent: int = 0) -> list:
        """One row, or two when it is too long for the window."""
        return [[(" " * indent + part, style)] for part in fold(text, self.cols - 4 - indent) if part]

    def hints(self, *keys: tuple[str, str], lead: str = "", indent: int = 2) -> list:
        """The hints on the last row. Keys bright, actions dim, and clickable. When short of room, the longest goes first, but the first, the last, help and the way back always stay."""
        keys = [(tr("Arrows") if self.spelled and key in ("↑↓", "←→") else key, word) for key, word in keys]
        room = self.cols - 4 - indent - (width(lead) + 3 if lead else 0)
        while keys and sum(width(k + w) + 4 for k, w in keys) - 3 > room:
            if len(keys) == 3 and keys[1][0] == "Enter" and keys[0][0] in ("↑↓", tr("Arrows")):       # A list says by itself that one can move in it
                keys.pop(0)
                continue
            spare = [i for i, (key, word) in enumerate(keys) if 0 < i < len(keys) - 1 and key != "?" and word != ALL]
            keys.pop(max(spare, key=lambda i: (width("".join(keys[i])), i)) if spare else max(0, len(keys) - 2))
        parts = [(" " * indent + (lead + "   " if lead else ""), GRAY)]
        for i, (key, word) in enumerate(keys):
            do = [PRESS.get(key, key)] if key in PRESS or len(key) == 1 else []
            parts += [("   " * (i > 0), INK), (key, INK, *do), (f" {word}", GRAY, *do)]
        return parts

    def pointer(self, on: bool, i: int) -> tuple:
        """The start of a list row. The same in every list."""
        return "❯ " if on else "  ", ACCENT, ("row", i)

    @staticmethod
    def facts(*items: str) -> str:
        return " · ".join(items)

    @per_sample
    def troubles(self) -> list[str]:
        counts = {ORPHAN: 0, STOPPED: 0, ZOMBIE: 0}
        for p in self.world.inside(self.everyone()):
            if p.trouble:
                counts[p.trouble] += 1
        return [f"{word} {n}" for word, n in counts.items() if n]

    def header(self, canvas: Canvas) -> None:
        world = self.past or self.world
        sample = world.sample
        for row in range(self.top):
            canvas.clear(row)
        back = time.time() - sample.at if self.past else 0
        only = self.only
        x = self.line(canvas, self.top - 1, [("bowltop", BOLD), (tr("  demo") if self.demo else "", GRAY), (tr("  {ago} ago", ago=ago(back)) if back >= 10 else "", ACCENT),
                                             ("  " + fit(only.title, max(8, self.cols // 3)) if only else "", ACCENT), (tr(" only") if only else "", GRAY)])
        if not sample:
            return
        fish = lambda shown, every: [(tr("{shown} of {every} fish", every=every, shown=shown) if shown < every else tr("{every} fish", every=every), GRAY)]
        if only:                                                 # What all of these use together. One core is 100, as on the fish's name tags
            mine, shown = world.inside(sample.procs), sum(c.alive and c.state != "leave" for c in world.creatures.values())
            cpu = sum(p.cpu for p in mine)
            items = [[("CPU ", GRAY), (f"{cpu:.0f}%", heat(cpu))], [(tr("RAM "), GRAY), (size(sum(p.mb for p in mine)), INK)], fish(shown, len(mine))] if mine else []
        else:
            items = [[("CPU ", GRAY), (f"{sample.cpu:.0f}%", heat(sample.cpu))]]
            if sample.mem_total:
                tight = ("", tr(" tight"), tr(" short"))[sample.tight]
                items.append([(tr("RAM "), ("", LAMP, ACCENT)[sample.tight] or GRAY), (f"{sample.mem_used / 2**30:.0f}/{sample.mem_total / 2**30:.0f}GB{tight}", ("", LAMP, ACCENT)[sample.tight])])
            items.append(fish(sum(c.alive for c in world.creatures.values()), sample.count if self.past else len(sample.procs)))
        if not self.past:                                        # Clicking a state finds only those
            items += [[(text, GRAY, ("find", text.split()[0]))] for text in self.troubles()]
            if self.world.caught:
                items.append([(tr("{caught} killed", caught=self.world.caught), GRAY)])
        long = lambda: sum(width(text) for item in items for text, *_ in item) + 3 * (len(items) - 1)
        while items and long() > self.cols - x - 4:
            items.pop()
        if items:
            self.line(canvas, self.top - 1, [part for i, item in enumerate(items) for part in [(" · " * (i > 0), FAINT), *item]], self.cols - 2 - long())

    def state(self, c: Creature) -> str:
        """An unusual state, in a word or two."""
        p = c.proc
        if p.zombie:
            parent = next((q.name for q in self.everyone() if q.pid == p.ppid), tr("its parent"))
            return tr("zombie, {fit} never collected it", fit=fit(parent, 16))
        return (tr("paused by you") if p.stopped and p.key in self.iced else (tr("paused") if WINDOWS else tr("stopped, as with Ctrl+Z")) if p.stopped else tr("orphan, its parent died first") if p.orphan
                else tr("waiting, likely on the disk") if c.look[0] == "puff" else "")

    @per_sample
    def around(self, key: tuple) -> tuple[Proc | None, bool]:
        """The parent of a fish, and whether it may be killed. For display only: killing always asks the source again."""
        p, everyone = self.world.creatures[key].proc, self.everyone()
        return self.above(p), not self.source.protected(p, everyone)

    def foot_watch(self, canvas: Canvas) -> int:
        c = self.world.creatures.get(self.selected)
        keys = [("/", tr("find")), ("o", tr("show only this")), ("w", tr("why is it slow?")), ("x", tr("kill")), ("?", tr("help")), ("q", tr("quit"))]
        if self.only:
            keys[:2] = [("Esc", ALL), ("o", tr("show only another")), ("b", tr("don't notify") if self.only.bell else tr("notify me") if self.only.run else tr("notify on start")), ("/", tr("find"))]
            if not self.only.keys:                               # Nothing here to kill yet
                keys.remove(("x", tr("kill")))
        if c:
            p = c.proc
            facts = [size(p.mb), f"CPU {p.cpu:.0f}%" + (" " + self.power(p.watts) if p.watts >= self.source.faint else "") + (f" {lasting(self.world.toiled[p.key])}" if p.key in self.world.toiled else ""), ago(time.time() - p.start), f"PID {p.pid}"]
            state = self.state(c)
            if state:
                facts.insert(0, state)
            up, safe = self.around(c.key)
            if up and up.app != p.app:
                facts.insert(-2, tr("parent {fit}", fit=fit(up.title, 16)))
            if p.slow and c.look[0] != "jelly" and not p.zombie:
                facts.insert(0, tr("slowed by you") if p.key in self.slowed else (tr("slowed by macOS") if MAC else tr("low priority")))
            if p.key in self.world.bells:
                facts.insert(0, tr("notify me", "AI") if p.agent else tr("notify me"))
            if c.gain:
                facts.insert(0, tr("memory +{size} in a minute", size=size(c.gain)))
            facts[0:0] = [HOLDS[hold][0] for hold in c.holds] + [tr("database")] * p.database
            if c.key == self.world.porter():
                facts.insert(0, tr("containers ") + ", ".join(fit(name, 14) + (f"({how})" if how else "") for name, how in self.world.boxes[:4])
                             + (tr(" and {count} more", count=len(self.world.boxes) - 4) if len(self.world.boxes) > 4 else ""))
            if p.agent:
                facts[0:0] = self.thoughts(c)
            if p.online:
                facts.insert(bool(state), tr("network ") + " ".join(sign + speed(rate) for sign, rate in zip(SIGNS, p.net) if rate >= 1000))
            if max(p.disk) >= 1e6:
                facts.insert(bool(state), tr("disk ") + ", ".join(f"{speed(rate)} {what}" for what, rate in zip((tr("read"), tr("write")), p.disk) if rate >= 1e6))
            if p.gpu >= 3:
                facts.insert(bool(state), f"GPU {p.gpu:.0f}%")
            if ports := self.moorings(p) if p.starter else p.ports:
                facts.insert(bool(state), tr("port ") + ", ".join(map(str, ports[:3])) + ("…" if len(ports) > 3 else ""))
            if c.mates > 1:
                facts.append(tr("school of {mates}, {size}", mates=c.mates, size=size(c.app_mb)))
            name = fit(p.title, max(10, self.cols // 3))
            graph = (GRAPH if self.cols >= 100 else GRAPH // 2) if self.roomy and self.cols >= 72 else 0
            aside = graph + width(RECENT) + 4 if graph else 0
            room = self.cols - 6 - aside
            space = self.cols - width(name) - 10 - (graph + 3 if graph else 0)
            while len(facts) > 1 and width(self.facts(*facts)) > space:
                facts.pop()
            prompt = [("❯ ", ACCENT), (name, BOLD), ("  " + fit(self.facts(*facts), max(1, self.cols - width(name) - 8 - (graph + 1 if graph else 0))), GRAY)]
            keys = [("?", tr("more")), ("q", tr("quit"))]
            if safe:
                keys[:0] = [("x", tr("force kill") if c.key in self.escaped else tr("kill")), ("s", tr("full speed") if p.slow else tr("slow down")),
                            *[("f", tr("go on"))] * p.stopped, *[("Enter", tr("open"))] * bool(self.site() and not p.stopped),
                            ("b", tr("don't notify") if p.key in self.world.bells else tr("notify me", "AI") if p.agent else tr("notify me"))]
            keys.insert(-2, ("o", ALL if self.topmost(c) else tr("show only this")))
        else:
            how = tr("Pick a fish with the arrow keys or the mouse")
            prompt = [("❯ ", GRAY), (how if width(how) <= self.cols - 6 else tr("Pick a fish with the arrow keys"), FAINT)]
            if self.only and self.only.waiting:
                prompt[1:] = [(fit(", ".join(w.short for w in self.only.waiting), self.cols // 2), LAMP if self.only.bell else INK), (tr("  waiting for it to start"), GRAY)]
            elif self.only and self.only.run and self.only.run.whole:
                prompt[1:] = [(fit(self.only.title, self.cols // 2), LAMP if self.only.bell else INK), (tr("  running for {took}", took=took(self.only.run.took)), GRAY)]
            elif self.lately and not self.only:
                prompt[1:] = [(tr("{ago} ago: {lately}", ago=ago(time.time() - self.lately[0]), lately=self.lately[1]), LAMP), ("   ", INK), ("r", INK, "r"), (tr(" go there"), GRAY, "r")]
            elif not self.only and self.world.time > 15 and (odd := self.suspects()):       # First of all, how to pick
                prompt[1:] = [(tr("{count} programs you may want to kill", count=len(odd)) if len(odd) > 1 else tr("1 program you may want to kill"), GRAY), ("   ", INK), ("x", INK, "x"), (tr(" see"), GRAY, "x")]
            graph = 0
        if self.world.sample is None:
            hint = [(tr("  Filling the tank…"), GRAY)]
        else:
            hint = self.hints(*keys)
        command: list = [(tr("  Last run ") + self.record(self.only.runs[-1]), GRAY)] if not c and self.only and self.only.runs else []
        if c and self.roomy:                                     # The command it is running, as is
            command = self.running(p, room)
            if len(command) == 1 and homely(p.args or p.path) == p.title:        # Nothing the row above doesn't say
                command = []
        told = [("  " + self.message, ACCENT)] if time.monotonic() < self.message_until else [(tr("  Paused · press Space to go on"), GRAY)] if self.paused else []
        if told and graph and width(told[0][0]) > room + 2:      # The graph makes way while a long message is up
            graph = 0
        rows = ([prompt, told or command, hint] if c else [told or prompt, command, hint]) if self.roomy else [told or prompt, hint]       # The buttons below stay even while a message is up
        if told:                                                 # What to do comes last in a message, so a long one takes two rows rather than losing its end
            first, rest = fold(told[0][0], self.cols - 4)
            if rest:
                rows[:1 + self.roomy] = [[(first, told[0][1])], [("  " + rest, told[0][1])]]
        y = self.foot(canvas, rows)
        if graph:
            self.graph(canvas, c, self.cols - 2 - graph, y + 1, graph)
        return y

    def graph(self, canvas: Canvas, c: Creature, x: int, y: int, wide: int) -> None:
        """Recent CPU of the selection. Two rows high, with now at the right end. The scale grows past 100%."""
        past = list(self.world.trails.get(c.key, ()))[-wide * 2:]
        if len(past) < 3:                                   # One or two dots look like a stain
            return
        canvas.write(x - width(RECENT) - 1, y + 1, RECENT, FAINT)
        canvas.write(x, y + 1, "▁" * wide, FAINT)                # The part not filled yet, to show how far the graph goes
        top = max(100.0, *past)
        high = 2 * dots.TALL
        spots = [(wide * 2 - len(past) + i, high - 1 - k) for i, cpu in enumerate(past) for k in range(max(1, round(cpu / top * high)))]
        for i, j, bits in art.grid(spots):
            now = past[max(0, min(len(past) - 1, i * 2 + 1 - (wide * 2 - len(past))))]
            canvas.write(x + i, y + j, dots.GLYPHS[bits], heat(now))

    def foot_back(self, canvas: Canvas) -> int:
        """What was busy at the time the boat is over."""
        then, here = self.past.sample, {p.key for p in self.everyone()}
        busy = [b for b in busiest(self.past.inside(then.procs))[:3] if b[0] >= 5]
        gone = tr("   gone now")
        lines: list = [[(tr("Look back"), HOT), (time.strftime("  %H:%M:%S", time.localtime(then.at)), INK), (tr("   goes back to {clock}", clock=time.strftime('%H:%M', time.localtime(self.tape.frames[0][0]))), GRAY)]]
        wide = min(28, self.cols - 34 - width(gone) * any(not any(p.key in here for p in ps) for _, _, ps in busy))
        drained = wide >= 12                                     # Power makes way in a narrow window
        wide = wide if drained else max(6, wide + 8)
        for load, name, ps in busy:
            many = tr(" ×{count}", count=len(ps)) if len(ps) > 1 else ""
            text = fit(name, wide - width(many)) + many
            left = sum(p.key in here for p in ps)
            power = sum(p.watts for p in ps)
            lines.append([("  " + text + " " * (wide - width(text) + 2), INK), (f"CPU {load:>4.0f}%", heat(load)), (f"  {size(sum(p.mb for p in ps)):>7}", GRAY), ((f"{'':{max(1, 8 - width(said))}}{said}" if (said := self.power(power) if power >= self.source.faint else "") else " " * 8) * drained, GRAY),
                          ("" if left else gone, FAINT)])
        if len(lines) == 1:
            lines.append([(tr("  It was quiet then") if self.past.inside(then.procs) else tr("  It wasn't running then"), GRAY)])
        lines += [[]] * (4 - len(lines))
        hot = (tr("it was hot and slowed down"),) if then.heat else ()
        lines += [[]] * self.airy
        lines.append(self.hints(("←→", tr("earlier, later")), ("Tab", tr("busy times")), ("w", tr("why slow?")), ("Esc", tr("back to now")), lead="".join(hot)))
        return self.foot(canvas, lines)

    def running(self, p: Proc, room: int, placed: bool = True) -> list:
        """The command it is running, as is, after the folder it runs in."""
        if placed and p.key not in self.folders:
            self.folders[p.key] = self.source.folder(p)
        text, place = homely(p.args or p.path), tidy(self.folders[p.key]) if placed else ""
        if not place or place == "/" or p.bundled:
            return [("  " + fit(text, room), FAINT)]
        place = fit(place, room // 2)
        return [("  " + place + "  ", GRAY), (fit(text, room - width(place) - 2), FAINT)]

    def foot_net(self, canvas: Canvas) -> int:
        """Choose what to kill. The likely ones come first."""
        groups = self.catch()
        show = max(3, min(9, self.rows - 10, len(groups)))
        first = max(0, min(self.cursor - show + 1, len(groups) - show))
        odd = sum(1 for g in groups if g[1])
        lines: list = [[(tr("Kill"), HOT), (tr("  Which ones?"), GRAY), (f"  {self.cursor + 1}/{len(groups)}" if len(groups) > show else "", FAINT),
                        (tr("  {odd} likely ones are at the top", odd=odd) if odd and self.cols >= 66 else "", FAINT)]]
        now, wide = time.time(), max(12, min(30, self.cols - 46))
        if wide < 30:                                            # Names get what the rest leaves over
            most = max((width(self.facts(why or "CPU 100%", ago(now - min(p.start for p in ps)))) + 2 for _, why, ps in groups), default=0)
            wide = max(wide, min(30, self.cols - 19 - most, max((width(name) + (width(tr(" ×{count}", count=len(ps))) if len(ps) > 1 else 0) for name, _, ps in groups), default=0)))
        for i, (name, why, ps) in enumerate(groups[first:first + show], first):
            on, full = i == self.cursor, (name, why) in self.basket
            head, _, port = name.rpartition(" :")                # A long name is shortened, never its port
            name, port = (head, f" :{port}") if head and port.isdigit() else (name, "")
            many = port + (tr(" ×{count}", count=len(ps)) if len(ps) > 1 else "")
            text = fit(name, wide - width(many)) + many
            busy, (heavy, cpu) = self.work(ps), self.weigh(ps)
            facts, age = why or (f"CPU {cpu:.0f}%" if cpu >= 1 else tr("idle")), tr("{time}", "so far", time=ago(now - min(p.start for p in ps)))
            if any(p.key in self.escaped for p in ps):
                why = facts = tr("didn't quit")
            doing = " · " + (tr("working") if busy == name else tr("running {fit}", fit=fit(busy, 16))) if busy and why else ""
            left = self.cols - wide - 19
            if width(self.facts(facts, age) + doing) <= left:    # When narrow, being at work matters most, and age least
                facts = self.facts(facts, age)
            elif doing and width(facts + doing) > left:
                facts, doing = "", doing[3:]
            lines.append([self.pointer(on, i), ("● " if full else "○ ", ACCENT if full else FAINT),
                          (text + " " * (wide - width(text) + 2), ACCENT if on else INK),
                          (f"{size(heavy):>7}  ", GRAY),
                          (facts, GRAY), (doing, LAMP)])
        if not groups:
            lines.append([(tr("  Nothing here can be killed"), GRAY)])
        lines += [[]] * (show + 3 - len(lines))
        if groups:                                               # A name alone isn't enough, so show the command too
            ps = groups[self.cursor][2]
            kids = {q.key: q.title for p in ps for q in self.family(p.key) if q not in ps}
            names = [name for name, _ in Counter(kids.values()).most_common() if name not in {p.title for p in ps}]
            along = tr("{count} may go with it: {names}", count=len(kids), names=', '.join(names)) if names else ""
            command = self.running(ps[0], max((self.cols - 6) // 3, self.cols - 9 - width(along)) if along else self.cols - 6, len(ps) == 1)        # The names matter more than the end of a long command
            lines[-1] = [*command, (fit("   " + along, self.cols - 4 - sum(width(text) for text, _ in command)) if along else "", GRAY)]
        chosen = self.basketful()
        keys = [("Enter", tr("kill")), (tr("Space"), tr("pick several"))] * bool(groups) + [("/", tr("find"))] + [("a", tr("all likely ones"))] * bool(odd) + [("Esc", tr("close"))]
        lines.append(self.hints(*keys, lead=(tr("{count} processes", count=len(chosen)) if len(chosen) != 1 else tr("1 process")) if chosen else ""))
        return self.foot(canvas, lines)

    def foot_why(self, canvas: Canvas) -> int:
        """Reasons for being slow, and the culprits."""
        found, sample = self.reasons(), (self.past or self.world).sample
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        lines: list = [[(tr("Why was it slow?"), HOT), (time.strftime("  %H:%M:%S", time.localtime(sample.at)), INK)] if self.past else [(tr("Why slow?"), HOT)]]
        if sample and not any(r.level > NOTE for r in found):
            room = tr(", memory {mem_used:.0%}", mem_used=sample.mem_used / sample.mem_total) if sample.mem_total else ""
            lines[0].append(("  " + (tr("Nothing looked slow.") if self.past else tr("Nothing looks slow.")) + tr(" CPU {cpu:.0f}%{room}, disk {disk:.0%} full", cpu=sample.cpu, room=room, disk=sample.disk), GRAY))
        wide = max([width(r.what) for r in found] + [0])
        first, hidden = max(0, self.cursor - 6), ()
        for i, r in enumerate(found[first:first + 7], first):
            on, much = i == self.cursor, wide if self.cols - wide > 31 else width(r.what)        # Side by side only where there is room for it
            room, who = self.cols - much - 11, ""
            for name, load, _ in r.who:                          # Only as many as fit whole. A number cut short reads as another number
                gap = "   " * bool(who)
                name, full = fit(name, max(0, min(18, room - width(who + gap + load) - 1))), name
                if name != full and width(name) < (8 if who else 4) or not name:
                    break
                who += f"{gap}{name} {load}"
            hidden = r.who[0][:2] if on and r.who and not who else hidden
            lines.append([self.pointer(on, i), ("● " if r.level else "○ ", ACCENT if r.level == BAD else LAMP if r.level else FAINT), (r.what + " " * (much - width(r.what) + 3) * bool(who), ACCENT if on else INK), (who, GRAY)])
        has = bool(found and found[self.cursor].who)
        if found:
            r = found[self.cursor]
            busy = next(((name, chore(p)) for name, _, ps in r.who for p in ps[:1] if chore(p)), None)
            if self.past:
                here = {p.key for p in self.everyone()}
                left = [name for name, _, ps in r.who if any(p.key in here for p in ps)]
                has = bool(left)                                 # Nothing to go to if they are gone
                tip = tr("{name}: {doing}", name=busy[0], doing=busy[1]) if busy else tr("Still running: {names}", names=', '.join(left)) if left else tr("All of them are gone now") if r.who else ""
            else:
                tip = tr("{name}: {doing}. It quiets down when it's done", name=busy[0], doing=busy[1]) if busy else r.tip
            lines += [[], *[[("  " + " ".join(hidden), INK)]] * bool(hidden), *(self.folded(tip, GRAY, 2) or [[]])]       # The keys below act on somebody, so say on whom
        elif not self.past:
            lines += [[], *self.folded(tr("  If just one app feels stuck, it may have hung. Find it with / and restart it").strip(), GRAY, 2)]
        lines += [[]] * self.airy
        acts = [("Enter", tr("go to it")), *[("s", tr("slow down")), ("x", tr("kill"))] * (not self.past)]
        lines.append(self.hints(*[("↑↓", tr("pick a reason"))] * (len(found) > 1), *acts * has, ("Esc", tr("back") if self.past else tr("close"))))
        return self.foot(canvas, lines)

    def foot_confirm(self, canvas: Canvas) -> int:
        p = self.target
        if self.action == "net":
            return self.foot_confirm_net(canvas)
        cold, late = self.action == "freeze", self.action == "slow"
        sure, kids = (0, 0) if cold or late else self.company([p])
        ports = self.moorings(p) if p.starter else p.ports
        lines = [[(tr("Pause this program?") if cold else tr("Slow it down?") if late else tr("Force kill this program?") if self.force else tr("Kill this program?"), HOT)], [],
                 [("  ", INK), (fit(p.title, self.cols // 2), BOLD), ("  " + self.facts(*[tr("port ") + ", ".join(map(str, ports[:3]))] * bool(ports), size(p.mb), f"PID {p.pid}"), GRAY)], []]
        if self.demo:
            lines.append([(tr("It's only practice, so nothing real happens"), GRAY)])
        elif cold:
            lines.append([(tr("The program really stops. Press f again and it goes on"), INK)])
        elif late:
            lines.append([(tr("Bringing it back to full speed needs admin rights"), INK)])
        else:
            lines.append([(tr("It really will be killed. Unsaved work may be lost"), INK)]
                         if self.cols >= 66 else [(tr("Really kills it. Unsaved work is lost"), INK)])
        if not late and self.warning([p]):
            lines += self.folded(self.warning([p]), LAMP)
        if sure:
            lines.append([(tr("Child processes that will be killed too: {count}", count=sure), GRAY)])
        if kids:
            lines.append([(tr("{kids} of its children may go with it", kids=kids), GRAY)])
        lines.append([])
        keep = tr("Don't pause") if cold else tr("Leave it") if late else tr("Don't kill")
        for i, text in enumerate((keep, tr("Pause it") if cold else tr("Slow it down") if late else tr("Kill it"))):
            on = self.answer == i
            lines.append([self.pointer(on, i), (text, ACCENT if on else INK)])
        lines += [[], self.hints(("↑↓", tr("pick")), ("Enter", tr("confirm")), ("Esc", tr("cancel")), indent=0)]
        if len(lines) > self.rows - 6:                           # Drop the empty rows in a short window
            lines = [line for line in lines if line]
        return self.foot(canvas, lines, accent=True)

    def foot_confirm_net(self, canvas: Canvas) -> int:
        chosen = self.caged
        counts: dict[str, int] = {}
        for p in chosen:
            name = p.title + self.berth(p)
            counts[name] = counts.get(name, 0) + 1
        what = ", ".join(name + (tr(" ×{n}", n=n) if n > 1 else "") for name, n in counts.items())
        busy, (sure, kids) = self.work(chosen), self.company(chosen)
        stubborn = sum(p.key in self.escaped for p in chosen)
        lines = [[(tr("Kill these {count} processes?", count=len(chosen)) if len(chosen) > 1 else tr("Force kill this program?") if stubborn else tr("Kill this program?"), HOT)], [], [("  " + fit(what, self.cols - 16), BOLD), ("  " + size(self.weigh(chosen)[0]), GRAY)], [],
                 [(tr("It's only practice, so nothing real happens"), GRAY) if self.demo else
                  (tr("They really will be killed. Unsaved work may be lost") if self.cols >= 66 else tr("They really will be killed"), INK)]]
        if stubborn and len(chosen) > 1:
            lines.append([(tr("Didn't quit last time, so force killed now: {count}", count=stubborn), LAMP)])
        if busy:
            lines.append([((tr("It's working right now") if len(counts) == 1 else tr("{fit} is working right now", fit=fit(busy, 20))) if busy in {p.title for p in chosen} else tr("It's busy running {fit}", fit=fit(busy, 20)), LAMP)])
        if self.warning(chosen):
            lines += self.folded(self.warning(chosen), LAMP)
        if sure:
            lines.append([(tr("Child processes that will be killed too: {count}", count=sure), GRAY)])
        if kids:
            lines += self.folded(tr("{count} of their children will go too, or stay as orphans", count=kids), GRAY)
        lines.append([])
        for i, text in enumerate((tr("Don't kill"), tr("Kill"))):
            on = self.answer == i
            lines.append([self.pointer(on, i), (text, ACCENT if on else INK)])
        lines += [[], self.hints(("↑↓", tr("pick")), ("Enter", tr("confirm")), ("Esc", tr("cancel")), indent=0)]
        if len(lines) > self.rows - 6:
            lines = [line for line in lines if line]
        return self.foot(canvas, lines, accent=True)

    @property
    def pictures(self) -> bool:
        """Whether the window can fit the picture guide."""
        return self.cols >= 80 and self.rows >= 24

    def foot_help(self, canvas: Canvas) -> int:
        def table(rows: list) -> list:
            columns = 4 if self.cols >= 80 else 3 if self.cols >= 60 else 2
            wide, lines = (self.cols - 4) // columns, []
            for i in range(0, len(rows), columns):
                lines.append([part for k, w in rows[i:i + columns]
                              for part in ((k, INK), (" " + w + " " * (wide - width(k + w) - 1), GRAY))])
            return lines

        if self.cols >= 80:                                      # With enough room, one group per column
            wide = (self.cols - 4) // len(HELP)
            keys = [[(name + " " * (wide - width(name)), FAINT) for name, _ in HELP], *table([(rows[i] if i < len(rows) else ("", "")) for i in range(5) for _, rows in HELP])]
        else:
            keys = table([k for _, rows in HELP for k in rows])
        if self.pictures:
            y = self.foot(canvas, [*keys, *[[], [(tr("Deeper has run longer · moss means over a day · the surface is recent CPU · the sand is how full the disk is") if self.cols >= 112 else tr("Deeper = older · moss = over a day · surface = recent CPU · sand = disk"), FAINT)]] * self.airy])
            if self.guide is None or (self.guide.w, self.guide.h) != (self.cols, y - self.top):
                self.guide = Guide(self.cols, y - self.top, self.demo)
            self.guide.show(canvas, self.top)
            return y
        lines, legend = keys, table([row for row in LEGEND if self.demo or row[0] not in ABSENT])
        return self.foot(canvas, lines + ([[], *legend] if len(lines) + len(legend) + 6 <= self.rows else []))

    def foot_diary(self, canvas: Canvas) -> int:
        """Programs that came and went, newest first."""
        found = self.diary.rows()
        show = max(3, min(10, self.rows - 10, len(found))) if found else 1       # No more of the aquarium is covered than needed
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        first = max(0, min(self.cursor - show + 1, len(found) - show))
        lines: list = [[(tr("Ended programs"), HOT), (tr("  Since you opened the aquarium"), GRAY)]]
        whole, eaters = self.diary.eaters()
        if eaters:                                          # If they don't all fit, drop the smallest first
            total = tr(" ({whole} in all)", whole=self.power(whole, "Wh")) if whole >= 0.1 else ""
            while len(eaters) > 1 and width(self.facts(*(f"{fit(a, 18)} {n}%" for a, n in eaters)) + total) > self.cols - 16:
                eaters.pop()
            lines.append([(tr("  Energy  "), GRAY), (self.facts(*(f"{fit(a, 18)} {n}%" for a, n in eaters)), INK), (total, FAINT)])
        head = len(lines)
        wide = min(26, self.cols - (61 if self.cols >= 80 else 24))
        for i, e in enumerate(found[first:first + show], first):
            port = f" :{e.port}" if e.port else ""               # Which of several, when they share a name
            name = fit(e.proc.title, wide - width(port)) + port
            clock = time.strftime("%H:%M", time.localtime(e.end or e.proc.start))
            peak = self.facts(tr("peak {size}", size=size(e.mb)), f"CPU {e.cpu:.0f}%") if self.cols >= 80 else ""
            took = ago(e.lived)
            lines.append([self.pointer(i == self.cursor, i), (f"{clock}  ", GRAY), (name + " " * (wide - width(name) + 2), ACCENT if i == self.cursor else INK if e.end else GRAY),
                          (took + " " * max(1, 13 - width(took)) if peak else took + " ", GRAY), (peak + " " * (26 - width(peak)) if peak else "", FAINT),
                          (e.how or tr("running"), ACCENT if e.how == CAUGHT else FAINT)])
        if not found:
            lines.append([(tr("  Nothing yet. It lists what ran for over {worth} seconds", worth=WORTH), GRAY)])
        lines += [[]] * (show + head + self.airy - len(lines))
        e = found[self.cursor] if found else None
        lines.append(self.hints(*[("↑↓", tr("pick"))] * (len(found) > 1), *[("c", tr("copy its command"))] * bool(e and self.recipes.get(e.proc.key, (None, ""))[1]),
                                *[("Enter", tr("show"))] * bool(e and not e.end), ("Esc", tr("close")), lead=f"{self.cursor + 1}/{len(found)}" if len(found) > show else ""))
        return self.foot(canvas, lines)

    def why(self, p: Proc) -> str:
        """The amount, if found by network, disk, gpu or memory. Only when there is one, so it isn't confused with a name that is the same word."""
        q = self.heard(typed(self.query))
        if q == "ai":
            if not p.agent:
                return ""
            mind = self.minds().get(p.pid)
            return (tr("working") if self.at_work(p.pid) else tr("idle")) + (tr(" · {left:.0f}% context", left=mind.left) if mind and mind.left is not None and self.cols >= 80 else "")
        return self.measure(p, q)[0]

    def thoughts(self, c) -> list[str]:
        """An AI's context left and limits. A leader stands for its school, so it gives the context of each one, oldest first."""
        minds, school = self.minds(), self.world.school(c.proc)
        family = [c.proc] if c.boss is not None or c.mates < 2 else sorted((p for p in self.world.sample.procs if p.agent and self.world.school(p) == school), key=lambda p: p.start)
        known = [minds[p.pid] for p in family if p.pid in minds]
        if len(known) < 2:
            return known[0].facts() if known else []
        lefts, newest = [f"{m.left:.0f}%" for m in known if m.left is not None], max(known, key=lambda m: m.limits)       # They share one limit, and it only goes up until it resets
        return ([tr("{names} context left", names=', '.join(lefts))] if lefts else []) + newest.facts()[newest.left is not None:]

    def minds(self) -> dict:
        """Context left and limits for each AI. Not recorded for past times."""
        return self.world.sample.usage if self.world.sample and not self.past else {}

    def foot_search(self, canvas: Canvas) -> int:
        show = max(3, min(8, self.rows - 9))
        typed = bool(self.query.strip())
        found = self.matches() if typed else self.topics()
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        first = max(0, min(self.cursor - show + 1, len(found) - show))
        written = self.query.strip().casefold()
        meant = self.heard(written)
        aside = f"  {meant}" if meant != written else ""         # What the Korean letters were read as
        lines: list = [[(tr("Find "), HOT), (self.entry(tr("Find ")), INK), ("▏", ACCENT)] + ([(aside, FAINT)] if self.query else [(tr("Type a name, port or PID, or pick one below"), FAINT)])]
        room = min(72, self.cols - 6)
        for i, (word, ps) in enumerate(found[first:first + show] if not typed else [], first):
            on, seen = i == self.cursor, ", ".join(dict.fromkeys(p.title for p in ps))
            lines.append([self.pointer(on, i), (word + " " * (10 - width(word)), ACCENT if on else INK), (tr("{count:>3} fish  ", count=len(ps)) + fit(seen, room - 22), GRAY)])
        rows, typed_in = [(p, self.why(p)) for p in found[first:first + show]] if typed else [], meant
        most = max((width(why) for _, why in rows), default=0)
        for i, (p, why) in enumerate(rows, first):
            right = " " * ((max(13, most) if most and room >= 60 else most) - width(why)) + why + (f"  CPU {p.cpu:>3.0f}%" if room >= 60 or typed_in == "cpu" else "") + (f"  {size(p.mb):>7}" if room >= 48 or not most else "") + f"  {p.pid:>6}"
            left, q = p.title if p.app in p.title else f"{p.title} ({p.app})", typed_in
            if p.virtual and q not in left.casefold():           # It is here because of a container on its back, so say which
                left += "".join(f" · {name}" for name in self.packed(q))
            ports = "".join(f" :{port}" for port in sorted(p.ports, key=lambda port: port != number(q))[:2 if room >= 60 else 1])         # The one asked for first. A long name is shortened, never its port
            left = fit(left, room - width(right) - width(ports) - 1) + ports
            on = i == self.cursor
            lines.append([self.pointer(on, i), (left + " " * (room - width(right) - width(left)), ACCENT if on else INK), (right, ACCENT if on else GRAY)])
        if typed and not found:
            lines += self.folded(self.lacking(typed_in) or tr("  No such fish").strip(), GRAY, 2)
        lines += [[]] * (show + 1 + self.airy - len(lines))
        at = f"{min(self.cursor, len(found) - 1) + 1}/" if len(found) > show else ""
        lines.append(self.hints(*[("↑↓", tr("pick")), ("Enter", tr("show"))] * bool(found), ("Esc", tr("close")), lead=tr("{at}{count} fish", at=at, count=len(found)) if found and typed else ""))
        return self.foot(canvas, lines)

    def foot_tree(self, canvas: Canvas) -> int:
        """Who started whom. The indented ones are children."""
        rows = self.lineage()
        show = max(3, min(len(rows), self.rows // 2 - 3))
        self.cursor = max(0, min(self.cursor, len(rows) - 1))
        first = max(0, min(self.cursor - show // 2, len(rows) - show))
        wide = self.cols >= 72
        room, now = min(self.cols - 6, 92), time.time()
        heads = tr(" CPU   memory") + (tr("         age     PID") if wide else "")
        title, note = tr("  {sum} fish", sum=sum(len(ps) for _, ps in rows)), tr(". Children are indented")
        title += note if width(tr("Family tree") + title + note + heads) <= room else ""
        lines: list = [[(tr("Family tree"), HOT), (title + " " * (room + 2 - width(tr("Family tree") + title + heads)), GRAY), (heads, FAINT)]]
        for i, (depth, ps) in enumerate(rows[first:first + show], first):
            on, p, cpu = i == self.cursor, ps[0], sum(p.cpu for p in ps)
            right = f"{cpu:>4.0f}%  {size(sum(p.mb for p in ps)):>7}"
            if wide:
                age = ago(now - min(p.start for p in ps))
                right += "  " + " " * (11 - width(age)) + age + (f"  {p.pid:>6}" if len(ps) == 1 else " " * 8)
            left = "  " * min(depth, 12) + p.title + (tr(" ×{count}", count=len(ps)) if len(ps) > 1 else "") + "".join(f" :{port}" for port in p.ports[:2])
            state = f"  {p.trouble}" if p.trouble else ""
            left = fit(left, room - width(right + state) - 2)
            asleep = cpu < 0.1 and not on
            lines.append([self.pointer(on, i), (left, ACCENT if on else GRAY if asleep else INK), (state + " " * (room - width(left + state + right)), LAMP), (right, ACCENT if on else FAINT if asleep else GRAY)])
        lines += [[]] * self.airy
        lines.append(self.hints(("↑↓", tr("move")), ("Enter", tr("pick")), ("o", tr("show only this")), ("x", tr("kill")), ("Esc", tr("close"))))
        return self.foot(canvas, lines)

    def foot_only(self, canvas: Canvas) -> int:
        """Choose what to show alone. Something not running yet can be given by name."""
        show = max(3, min(8, self.rows - 9))
        found = self.offers(self.named(self.query))
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        first = max(0, min(self.cursor - show + 1, len(found) - show))
        told = tr("name, folder, port, PID. Not running yet is fine. Commas for several")
        while width(told) > self.cols - 5 - width(tr("Only ")) and ". " in told:                # Whole sentences only
            told = told.rpartition(". ")[0]
        aside = f"  {self.named(self.query)}" if self.named(self.query) != self.query else ""
        lines: list = [[(tr("Only "), HOT), (self.entry(tr("Only ")), INK), ("▏", ACCENT)] + ([(aside, FAINT)] if self.query else [(told, FAINT)])]
        room = min(64, self.cols - 6)
        typed = bool(self.query.rpartition(",")[2].strip())
        for i, o in enumerate(found[first:first + show], first):
            on, cold = i == self.cursor, not o.procs
            right = "" if cold else tr("  CPU {cpu:>4.0f}%  {size:>7}  {count:>3} fish", cpu=o.cpu, size=size(o.mb), count=len(o.procs)) if room >= 48 else f"  CPU {o.cpu:>4.0f}%  {size(o.mb):>7}"
            note = (tr("  seen before") if not typed and i < len(self.recent) else tr("  not running yet. It'll show up when it starts") if cold else tr("  folder") if o.want.folder
                    else tr("  all") if typed and not i and len(found) > 1 else "")
            if cold and width(note) > room // 2:                 # When narrow, what was typed matters more than what comes next
                note = note.partition(".")[0]
            left = o.name if not o.want.folder or o.more else "…/" + os.path.basename(o.name) if width(o.name) > room - width(right + note) - 1 else o.name
            left = fit(left, room - width(right) - width(note) - 1)
            lines.append([self.pointer(on, i), (left, ACCENT if on else INK), (note + " " * (room - width(left + note + right)), FAINT), (right, ACCENT if on else GRAY)])
        lines += [[]] * (show + 1 + self.airy - len(lines))
        lines.append(self.hints(("↑↓", tr("pick")), ("Enter", tr("show only this")), ("Esc", tr("close"))))
        return self.foot(canvas, lines)


def lit(theme: str) -> bool:
    """Whether the background is light, as far as can be known without asking. Some terminals leave a note such as 0;15 (text;background)."""
    back = os.environ.get("COLORFGBG", "").rpartition(";")[2]
    return theme == "light" or theme == "auto" and back in ("7", "15")


def clip(term, app: App, text: str) -> None:
    """Copies, and says so only when it is known to have worked."""
    if copy(text):
        return
    term.write(f"\x1b]52;c;{base64.b64encode(text.encode('utf-8', 'replace')).decode()}\a")       # The terminal can do it even over ssh, if it wants to
    app.say(tr("Asked the terminal to copy this. If it won't paste, type it: {text}", text=text), 8)


def run(app: App, sampler: Sampler, fps: float, mouse: bool = True, theme: str = "dark") -> None:
    def stop(*_args) -> None:
        if app.cut:                                              # Already leaving. A second signal must not stop us from putting things back
            return
        app.cut = app.quit = True
        raise KeyboardInterrupt

    guard(stop, lambda: None if app.demo else app.restore())
    painter = Painter(lit(theme))
    asks = theme == "auto" and not WINDOWS and os.environ.get("TERM") not in ("linux", "dumb")
    app.resample = sampler.wake.set
    sampler.start()
    with (Console if WINDOWS else Terminal)(mouse) as term:
        waiting, last, news, lost = "", time.monotonic(), True, []        # lost: addresses no browser opened
        whole = heard = last                                     # When everything was last sent, and when a key last came
        painter.wide, app.spelled = term.wide, "↑" in term.wide
        if app.spelled:                                          # v3.4MB/s would read as a version
            SIGNS[:] = tr("in "), tr("out ")

        def ask() -> None:                                       # The answer comes among the keys, so nothing waits for it. A terminal that never answered isn't asked again
            if asks and not term.due:
                term.due = time.monotonic() + 1
                term.write(ASK)

        def take(events: list) -> None:
            for event in events:
                if event in ("light", "dark"):
                    term.due = 0.0
                    painter.tint(event == "light")
                    continue
                if event in ("here", "\x0c"):                    # Another program may have written over the aquarium. Ctrl+L, as in other terminal programs
                    painter.again()
                if isinstance(event, str) and len(event) == 1 and not event.isascii():       # Put together by an input method, which drew on the screen by itself
                    painter.again()
                if event == "\x0c" and not app.saver:            # Any key ends the screen saver, this one too
                    continue
                if event == "here":                              # The theme may have changed while another window was in front
                    ask()
                app.key(event)

        ask()
        while not app.quit:
            size = window()
            news = news or size != (app.cols, app.rows)          # something to show even while held still
            app.resize(*size)
            sample = sampler.take()
            news = news or bool(sample)
            if sample:
                app.receive(sample)
            elif sampler.error and time.monotonic() > app.message_until:
                app.say(sampler.error)
            while app.alarms:
                term.write("\a")
                text = app.alarms.pop()
                if not app.demo:
                    notify(text)
            if app.clipboard:
                clip(term, app, app.clipboard)
                app.clipboard = ""
            if app.address:
                if browse(app.address, lost):
                    app.say(tr("Opened in the browser: {address}", address=app.address))
                else:                                            # Over ssh the browser is on another computer
                    lost.append(app.address)
                app.address = ""
            if lost:
                address = lost.pop()
                app.say(tr("No browser to open here, so the address was copied: {address}", address=address))
                clip(term, app, address)
            now = time.monotonic()
            app.tick(min(0.2, now - last))
            last = now
            if app.shared and now - whole > 3:
                painter.again()
                whole = now
            if app.due(now, news):
                term.write(painter.frame(app.draw()))
            news = False
            deadline = now + 1 / (min(fps, AWAY_FPS) if app.away else fps)
            if app.away != (sampler.rest > 1):
                sampler.rest = 1 + app.away
                if not app.away:                                 # A new sample as soon as the user comes back
                    sampler.wake.set()
            while not app.quit:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                if term.wait(min(left, 0.02) if waiting else left):
                    data = term.read()
                    if data is None:
                        app.cut = True
                        return                                   # The terminal has closed
                    heard = time.monotonic()
                    events, waiting = parse_keys(waiting + data)
                    news = news or bool(events)
                    take(events)
                elif waiting:
                    now = time.monotonic()                       # A lone Esc may be where the answer was cut. A paste whose end never comes must not swallow every key from then on
                    events, waiting = parse_keys(waiting, final=now > term.due and now - heard > patience(waiting) or now - heard > 3)
                    news = news or bool(events)
                    take(events)


def exact(q: str, found: list[Proc], everyone: list[Proc]) -> list[Proc]:
    """What was meant by the words given at the start. A number is a port or a PID, not part of some command. Those words are in our own command too, and in what started us."""
    q, port = q.strip().casefold(), number(q.strip())
    if port is not None:
        return [p for p in found if port in p.ports] or [p for p in found if p.pid == port]
    parents, mine, pid = {p.pid: p.ppid for p in everyone}, set(), os.getpid()
    while pid > 0 and pid not in mine:                           # In a container number 1 may be what started us
        mine.add(pid)
        pid = parents.get(pid, 0)
    return [p for p in found if p.pid not in mine or p.pid != os.getpid() and any(q in name.casefold() for name in (p.title, p.app, p.name))]


def listing(source, q: str) -> str:
    """What was found, in words only, for a pipe or a script."""
    app = App(source, 80, 24)
    app.receive(source.sample())
    now, out = time.time(), []
    for p in app.meant(q):
        name = p.title if p.app in p.title else f"{p.title} ({p.app})"
        if p.virtual and typed(q) not in name.casefold():
            name += "".join(f" · {box}" for box in app.packed(typed(q)))
        facts = name + "".join(f" :{port}" for port in p.ports), size(p.mb), ago(now - p.start), tidy(source.folder(p)) if not p.bundled else ""
        out.append(f"{p.pid:>7}  " + clean("  ".join(filter(None, facts))))
    return "\n".join(out)


def nothing(source, q: str) -> str:
    """What to say in a pipe when nothing was found."""
    lacking = App(source, 80, 24).lacking(q)
    return f"bowltop: {lacking}" if lacking else tr("bowltop: no such program")


def photo(source, cols: int, rows: int, demo: bool, only: list = [], light: bool = False) -> str:
    """One picture of the aquarium now. Text only, so it makes a nice greeting when a terminal opens."""
    app = App(source, cols, rows + 3, demo=demo)
    app.narrow(only)
    sample = source.sample()
    app.receive(sample)
    for _ in range(20):                                          # Time for fish to turn and bubbles to rise
        app.tick(0.1)
    return still(app.draw(), app.top - 1, app.top + app.world.h, light)


def spell(source, demo: bool) -> str:
    """Why things are slow, in words only. Measures twice and looks at what was used in between."""
    try:
        if not demo:
            source.watch_net()
        source.sample()
        if not demo:
            if sys.stderr.isatty():
                print(tr("Watching for about 5 seconds…"), file=sys.stderr)
            time.sleep(5.2)                                      # The graphics chip is measured every 5 seconds
        sample, now = source.sample(), time.time()
    finally:
        if not demo:
            source.close()
    found = reasons(sample, {}, toiled={p.key: now - p.start for p in sample.procs if always(p, now) and now - p.start >= TOIL})
    lines = [f"{'●' if r.level else '○'} {r.what}" + "".join(f"\n    {name} {much}  (PID {ps[0].pid})" + (f"  {chore(ps[0])}" if chore(ps[0]) else "") for name, much, ps in r.who) for r in found]
    if not any(r.level for r in found):
        lines.insert(0, tr("Nothing looks slow. CPU {cpu:.0f}%, memory {mem_used:.0%}, disk {disk:.0%} full", cpu=sample.cpu, mem_used=sample.mem_used / max(1, sample.mem_total), disk=sample.disk))
    return "\n".join(lines)


def tell(make) -> int:
    """Prints text and exits. Ctrl+C halfway or a pipe that closes early (| head) doesn't spill a Python error."""
    try:
        print(make(), flush=True)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (OSError, subprocess.SubprocessError) as problem:     # Such as a ps that failed or took too long
        return unread(problem)
    return 0


def unread(problem: Exception) -> int:
    print("bowltop: " + tr("Couldn't read processes: {name__}", name__=type(problem).__name__), file=sys.stderr)
    return 1


class Options(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        """Only what is wrong. All the options before it would push it off a small window."""
        wrong = re.search(r": (--[\w-]+)", message) if message.startswith("unrecognized") else None
        close = difflib.get_close_matches(wrong[1], [name for name in self._option_string_actions if name != "--claude"], 1) if wrong else []
        if message.startswith("unrecognized arguments: "):
            message = tr("unknown option: {what}", what=message.partition(": ")[2])
        elif m := re.fullmatch(r"argument (\S+): expected .*argument", message):
            message = tr("{option} needs something after it", option=m[1])
        elif m := re.fullmatch(r"argument (\S+): invalid choice: .*\(choose from (.*)\)", message):
            message = tr("{option} takes one of these: {choices}", option=m[1], choices=m[2].replace("'", ""))
        elif m := re.fullmatch(r"argument (\S+): invalid float value: '(.*)'", message):
            message = tr("{option} takes a number, not {what}", option=m[1], what=m[2])
        self.exit(2, f"bowltop: {message}\n" + (tr("Did you mean {option}?", option=close[0]) + "\n" if close else "") + tr("To see the options: bowltop --help") + "\n")


def main() -> int:
    prepare()
    ap = Options(prog="bowltop", description=tr("A terminal aquarium where your running programs swim as fish"))
    ap.add_argument("find", nargs="*", metavar=tr("FIND"), help=tr("find this right away: a name, port, PID or folder (e.g. bowltop 3000)"))
    ap.add_argument("--demo", action="store_true", help=tr("practice with fake processes (killing them does nothing)"))
    ap.add_argument("--only", metavar=tr("NAME"), help=tr("show only this program and what runs under it. Waits if it isn't running yet. Commas for several (e.g. --only claude,node)"))
    ap.add_argument("--fps", type=float, default=15, help=tr("frames per second (default 15)"))
    ap.add_argument("--dots", choices=("auto", "solid", "sixth", "quarter", "braille"), default="auto",
                    help=tr("how to draw dots. solid suits Ghostty, sixth iTerm, quarter any other terminal. Use braille if the fish look broken"))
    ap.add_argument("--theme", choices=("auto", "light", "dark"), default="auto", help=tr("the terminal's background. Set light or dark if the text is hard to read"))
    ap.add_argument("--every", type=float, default=2, help=tr("seconds between readings (default 2)"))
    ap.add_argument("--saver", action="store_true", help=tr("screen saver. Fish only, no text. Any key ends it"))
    ap.add_argument("--no-mouse", action="store_true", help=tr("leave the mouse alone, so you can select text in the terminal"))
    ap.add_argument("--bar", nargs="?", const="on", choices=("on", "off", *["stay"] * (sys.argv[1:] == ["--bar", "stay"])), metavar="{on,off}", help=tr("put a little aquarium in the menu bar, or in the tray on Linux and Windows. Add off to take it out"))        # stay is what on starts, and nothing to offer
    ap.add_argument("--line", nargs="+", metavar="AI", help=tr("put a two-line aquarium in the status line of claude, agy, copilot or qwen. Add off to take it out"))
    ap.add_argument("--udp", nargs="?", const="on", choices=("on", "off"), help=tr("count UDP in network use too. Needs admin rights once to allow it. Add off to turn it off (Linux)"))
    ap.add_argument("--awake", nargs="?", const="on", choices=("on", "off"), help=tr("show what keeps the computer awake. Needs admin rights once to allow it. Add off to turn it off (Windows)"))
    ap.add_argument("--claude", nargs="?", const="on", choices=("on", "off"), help=argparse.SUPPRESS)        # The old name. The same as --line claude
    ap.add_argument("--why", action="store_true", help=tr("just say in words why things are slow, then exit"))
    ap.add_argument("--photo", action="store_true", help=tr("print one still picture and exit"))
    ap.add_argument("--version", action="version", version=f"bowltop {VERSION}", help=tr("print the version and exit"))
    ap.add_argument("--lang", choices=LANGS, help=tr("language of the screen. Follows the system language by default"))
    args = ap.parse_args()
    if args.dots != "auto":
        dots.use({"solid": dots.SOLID, "sixth": dots.SIXTH, "quarter": dots.QUARTER, "braille": dots.BRAILLE}[args.dots])
    if args.bar:
        return bar(args.bar)
    if args.claude:
        args.line = ["claude", args.claude]
    if args.udp:
        return udp(args.udp)
    if args.awake:
        return awake(args.awake)
    if args.line:
        who, how = args.line[0], args.line[1:] or ["on"]
        if who not in ("claude", "agy", "copilot", "qwen") or how not in (["on"], ["off"]):
            ap.error(tr("--line takes claude, agy, copilot or qwen, then off to take it out"))
        return line(who, how[0])
    source = DemoSource() if args.demo else RealSource()
    if args.why:
        return tell(lambda: spell(source, args.demo))
    if args.photo:
        cols, rows = window()
        return tell(lambda: photo(source, max(MIN_COLS, cols), max(MIN_ROWS, min(rows - 2, 22)), args.demo, parse(args.only or ""), lit(args.theme)))
    sought = " ".join(args.find).strip()
    if sought and not sys.stdout.isatty():
        try:
            told = listing(source, sought)
        except (OSError, subprocess.SubprocessError) as problem:
            return unread(problem)
        if told:
            return tell(lambda: told)
        print(nothing(source, sought), file=sys.stderr)
        return 1                                                 # As grep does
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        where = tr("run this in a terminal") + (tr(". In Git Bash, put winpty in front") if WINDOWS else "")
        if len(sys.argv) > 1:
            ap.error(where)
        ap.print_help()                                         # winget checks an app by starting it with no terminal and no options, and takes any code but 0 for a broken one
        print(f"\nbowltop: {where}")
        return 0
    app = App(source, *window(), demo=args.demo)
    app.narrow(parse(args.only or ""))
    if sought:
        app.seek(sought)
    if args.saver:
        app.saver = True
        app.view(True)
    if not args.demo:
        source.watch_net()
        if not (Path(__file__).resolve().parent.parent / ".git").exists():       # A copy being worked on must not replace the one in use
            threading.Thread(target=renew, daemon=True).start()
    try:
        every = max(0.5, min(args.every, 3600))
        app.diary.nap = app.world.nap = max(NAP, 3 * every)
        run(app, Sampler(source, every), max(1, min(60, args.fps)), not args.no_mouse, args.theme)
    except KeyboardInterrupt:
        pass
    except BaseException:                                        # Even if the aquarium crashes, don't leave other programs paused
        if not args.demo:
            app.cut = True
            app.restore()
        raise
    finally:
        if not args.demo:
            source.close()
    if app.cut and not args.demo:                                # If the window was closed, nobody will read the text below, so put things back ourselves
        app.restore()
    if app.iced and not args.demo:                               # It's easy to forget something left frozen
        print(tr("Some programs are still paused. To let them go on:"))
        for proc, _ in app.iced.values():
            print(f"  {source.undo(proc, 'freeze')}    # {clean(proc.title)}")
    if app.slowed and not args.demo:
        print(tr("Some programs are still slowed down. To bring them back:"))
        for proc in app.slowed.values():
            print(f"  {source.undo(proc, 'slow')}    # {clean(proc.title)}")
    return 0
