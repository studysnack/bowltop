"""Show only this. Keeps just the chosen programs and what runs under them. Waits by name for ones that aren't running yet."""
from __future__ import annotations

import os
import re
from collections import deque
from dataclasses import dataclass
from functools import lru_cache

from .draw import width
from .lang import WINDOWS, also
from .procs import HOME, SHELLS, STATES, Proc, clean

QUIET = 4           # It counts as ended only after nothing has been there for this long (seconds). Builds have gaps in between
ADDRESS = re.compile(r"(?:\w+://)?(?:[\w-]+\.)*(?:localhost|\d+\.\d+\.\d+\.\d+|\[[\da-f:]*\]):(\d+)(?:[/?#].*)?")


@lru_cache(maxsize=256)
def starts(word: str) -> re.Pattern:
    """The start of a word in the name. chrome matches Google Chrome, but code doesn't match opencode."""
    return re.compile(r"(?<![^\W_])" + re.escape(word))


@dataclass(frozen=True)
class Want:
    word: str                       # A name, port, PID, ai, or a word such as orphan
    exact: bool = False             # Only an exactly equal name
    key: tuple | None = None        # The process, if chosen by picking a fish. Once it ends, wait for the same name to start again
    folder: str = ""                # What runs in this folder or below it

    @property
    def short(self) -> str:
        """What to call it on screen. Of a long folder the end tells which one it is, and the start would be all that fits."""
        return "…/" + os.path.basename(self.folder) if self.folder and width(self.word) > 24 and os.path.basename(self.folder) else self.word

    def fits(self, p: Proc, place: str = "") -> bool:
        if self.folder:
            return within(place, self.folder)
        word, names = self.word.casefold(), [n.casefold() for n in (p.title, p.app, p.name)]
        if self.exact or self.key:
            return word in names
        if (digits := number(word)) is not None:
            return digits in p.ports or word == str(p.pid)
        if word in also("ai", *STATES.values()):             # AirPlay is not an AI
            return p.agent if word in also("ai") else bool(p.trouble) and word in also(STATES[p.trouble])
        return any(starts(word).search(n) for n in names)


def number(word: str) -> int | None:
    """A number typed as a port or PID. isdigit is also true for ① and ², but int can't read them."""
    address = ADDRESS.fullmatch(word.strip().casefold())         # As copied from a browser or from what a server prints
    digits = address[1] if address else word.lstrip(":")
    return int(digits) if digits.isascii() and digits.isdigit() and len(digits) < 10 else None


def within(path: str, folder: str) -> bool:
    """Whether it is that folder or below it. Windows ignores case. An unknown place (empty) is inside nothing."""
    if not path:
        return False
    path, folder = path.rstrip("/") + "/", folder.rstrip("/") + "/"
    return path.lower().startswith(folder.lower()) if WINDOWS else path.startswith(folder)


def tidy(path: str) -> str:
    return "~" + path[len(HOME):] if HOME and within(path, HOME) else path


def homely(text: str) -> str:
    """Shortens the user's home folder in a command to ~."""
    for home in ((HOME.replace("/", "\\"),) if WINDOWS else ()) + (HOME,) if HOME else ():
        text = re.sub(re.escape(home) + r"(?![\w.-])", "~", text)      # /Users/kim is not the start of /Users/kimchi
    return text


def read(word: str) -> Want:
    """One name. If it looks like a folder, what runs in that folder."""
    if WINDOWS:
        word = word.replace("\\", "/")
    if word in (".", "..", "~") or word.startswith(("./", "../", "~/", "/")) or WINDOWS and word[1:3] == ":/":
        folder = os.path.realpath(os.path.expanduser(word)).replace("\\", "/")
        return Want(clean(tidy(folder)), folder=clean(folder))          # As the places of programs are read
    return Want(word)


def parse(text: str) -> list[Want]:
    """claude, node → both."""
    return [read(word) for word in dict.fromkeys(w.strip() for w in text.split(",")) if word]


class Tree:
    """Who started whom. On macOS app helpers are started by PID 1 (launchd) too, so use the separate answer about which app they belong to (owners)."""

    def __init__(self, procs: list[Proc], owners: dict[int, int]) -> None:
        self.inside: set = set()
        self.up = {p.pid: owners.get(p.pid, p.ppid) if p.ppid <= 1 else p.ppid for p in procs}
        self.kids: dict[int, list[Proc]] = {}
        for p in procs:
            self.kids.setdefault(self.up[p.pid], []).append(p)

    def below(self, tops: list[Proc]) -> dict[tuple, Proc]:
        """These and everything under them."""
        out, todo = {p.key: p for p in tops}, list(tops)
        while todo:
            for p in self.kids.get(todo.pop().pid, ()):
                if p.key not in out:
                    out[p.key] = p
                    todo.append(p)
        return out

    def rows(self, tops: list[Proc], depth: int = 0) -> list[tuple[int, list[Proc]]]:
        """The rows of the family tree: (depth, processes). Childless siblings with the same name share a row."""
        weight = lambda p: -sum(q.mb + 20 * q.cpu for q in self.below([p]).values())        # Branches with something busy below come first
        out, todo, seen = [], [(depth, [p]) for p in sorted(tops, key=weight, reverse=True)], set()
        while todo:
            depth, ps = todo.pop()
            if ps[0].key in seen:
                continue
            seen |= {p.key for p in ps}
            out.append((depth, ps))
            groups: dict = {}
            for p in self.kids.get(ps[0].pid, ()) if len(ps) == 1 else ():
                groups.setdefault(p.key if p.pid in self.kids else p.title, []).append(p)
            order = sorted(groups.values(), key=lambda g: (sum(map(weight, g)), g[0].pid))
            todo += [(depth + 1, g) for g in reversed(order)]
        return out

    def above(self, p: Proc, procs: list[Proc]) -> list[Proc]:
        """The ancestors, going up. Topmost first."""
        by, out, pid = {q.pid: q for q in procs}, [], self.up.get(p.pid, 0)
        while pid > 1 and pid in by and by[pid] not in out and len(out) < 40:
            out.append(by[pid])
            pid = self.up.get(pid, 0)
        return out[::-1]


@dataclass
class Run:
    """One run, from start to end."""
    start: float
    whole: bool                     # Whether we watched it from the start
    end: float = 0.0                # When it was last seen
    gone: float | None = None       # When it went missing
    cpu: float = 0.0
    mb: float = 0.0
    many: int = 0
    joules: float = 0.0

    @property
    def took(self) -> float:
        return max(0.0, (self.end + (self.gone or self.end)) / 2 - self.start)       # It ended between being seen and not being seen


class Only:
    def __init__(self, wants: list[Want], now: float) -> None:
        self.wants, self.name = list(wants), ", ".join(w.short for w in wants)
        self.keys: set = set()                      # The processes in this scope now
        self.ever: set = set()                      # Everything that was ever in this scope. Used for looking back
        self.tops: set = set()                      # The ones among them with nobody above
        self.waiting: list[Want] | None = None      # Not running yet. Unknown before the first sample
        self.seen = {w: now for w in wants if w.key}        # When the picked one was last seen
        self.up: dict[int, int] = {}                # Who is whose parent in this scope
        self.groups: set = set()
        self.outside: set = set()                   # What was already running outside this scope. It never belongs to it
        self.run: Run | None = None                 # The run going on now
        self.done: Run | None = None                # The run that just ended
        self.runs: deque = deque(maxlen=20)         # Runs watched from start to end
        self.bell = False                           # Notify when it starts or ends
        self.at: float | None = None                # When this was last set

    @property
    def title(self) -> str:
        return ", ".join(w.short for w in self.wants) or self.name        # The picked shell may close before what it started

    @property
    def over(self) -> bool:
        """The picked shell has closed, so there is nothing more to show. zsh is common, so don't wait for the same name."""
        return not self.wants and not self.keys

    def recall(self, procs: list[Proc]) -> Tree:
        """Of what the tape recorded, the ones in this scope and their family. Ones from before "show only this" are recognized by name too."""
        tree, held, kids = Tree(procs, {}), {}, {}
        for p in procs:
            held.setdefault(p.pid, set()).add(p.key)
        for p in procs:                                         # Over hours a number may have belonged to several. The parent is the last one that started before the child
            if before := [key for key in held.get(p.ppid, ()) if key[1] <= p.start + 1]:
                kids.setdefault(max(before, key=lambda key: key[1]), []).append(p)
        inside = {p.key: p for p in procs if p.key in self.ever or any(not w.key and w.fits(p) for w in self.wants)}
        todo = list(inside)
        while todo:
            for p in kids.get(todo.pop(), ()):
                if p.key not in inside:
                    inside[p.key] = p
                    todo.append(p.key)
        tree.inside, tree.up = set(inside), {p.pid: tree.up[p.pid] for p in inside.values()}
        return tree

    @property
    def folders(self) -> bool:
        return any(w.folder for w in self.wants)

    def time(self, inside: list[Proc], now: float) -> Run | None:
        """Measures how long a run took and its peak use. If it just ended, returns it."""
        run, before = self.run, self.at
        self.at = now
        if inside:
            if run is None:
                born = min(p.start for p in inside if p.key in self.tops or not self.tops)
                run = self.run = Run(max(born, before - 3) if before else born, before is not None, now)
            run.joules += sum(p.watts for p in inside) * min(10.0, max(0.0, now - run.end))
            run.end, run.gone, run.many = now, None, max(run.many, len(inside))
            run.cpu, run.mb = max(run.cpu, sum(p.cpu for p in inside)), max(run.mb, sum(p.mb for p in inside))
        elif run:
            run.gone = run.gone or now
            if now - run.gone >= QUIET:
                self.run = None
                if run.whole:
                    self.runs.append(run)
                return run
        return None

    def quicker(self) -> float:
        """How many seconds faster the last run was than the one before. Differences within the sampling interval count as 0."""
        if len(self.runs) < 2:
            return 0.0
        gap = self.runs[-2].took - self.runs[-1].took
        return gap if abs(gap) >= max(3, 0.03 * self.runs[-2].took) else 0.0

    def sift(self, procs: list[Proc], owners: dict[int, int], now: float, places: dict[int, str] = {}) -> list[tuple[Want, Proc]]:
        """Sets the scope again. Returns what was waited for, if it has started."""
        before, tops, came = self.waiting or [], [], []
        self.waiting = []
        for want in list(self.wants):
            found = [p for p in procs if p.key == want.key] if want.key else [p for p in procs if want.fits(p, places.get(p.pid, ""))]
            if found and want.key:
                self.seen[want] = now
            elif want.key and want.word in SHELLS:
                self.wants.remove(want)
                continue
            elif want.key:
                found = [p for p in procs if want.fits(p) and p.start >= self.seen[want] - 2]
            tops += found
            if not found:
                self.waiting.append(want)
            elif want in before:
                came.append((want, min(found, key=lambda p: (p.start, p.pid))))
        # What once came in stays even if its parent ends first. Ones that lost their parent between samples are recognized by group number
        tops += [p for p in procs if p.key in self.keys or p.ppid <= 1 and p.pgid > 1 and p.pgid in self.groups and p.key not in self.outside]        # A browser shares its group with its helpers, so showing one helper must not bring the browser in
        tree = Tree(procs, owners)
        inside = tree.below(tops)
        pids = {p.pid for p in inside.values()}
        self.tops = {p.key for p in tops if tree.up[p.pid] not in pids}
        self.up = {pid: tree.up[pid] for pid in pids}
        self.keys, self.groups = set(inside), {p.pgid for p in inside.values()}
        self.outside = {p.key for p in procs} - self.keys
        self.ever |= self.keys
        self.done = self.time(list(inside.values()), now)
        return came


@dataclass(frozen=True)
class Offer:
    """One row to choose from."""
    want: Want
    tops: tuple                     # What matches this name directly
    procs: tuple                    # And everything under it
    more: tuple = ()                # What to show together with it, when picking a scope seen before

    @property
    def name(self) -> str:
        return ", ".join(w.word for w in (self.want, *self.more))

    @property
    def cpu(self) -> float:
        return sum(p.cpu for p in self.procs)

    @property
    def mb(self) -> float:
        return sum(p.mb for p in self.procs)


def offers(text: str, procs: list[Proc], owners: dict[int, int], uid: int, places: dict[int, str] = {}, recent: list = []) -> list[Offer]:
    """What matches the typed text. The top row is the text as typed; below are matching folders and each running program. With nothing typed, scopes seen before come first."""
    tree, word = Tree(procs, owners), text.rpartition(",")[2].strip()
    typed = read(word)

    def offer(want: Want, tops: list[Proc], *more: Want) -> Offer:
        return Offer(want, tuple(tops), tuple(tree.below(tops).values()), more)

    def hits(*wants: Want) -> list[Proc]:
        return [p for p in procs if any(p.key == w.key if w.key else w.fits(p, places.get(p.pid, "")) for w in wants)]

    apps: dict[str, list[Proc]] = {}
    for p in procs:
        if p.uid == uid and not p.system and not p.zombie and (typed.fits(p) if word else p.name not in SHELLS):
            apps.setdefault(p.app, []).append(p)
    found = sorted((offer(Want(app, exact=True), tops) for app, tops in apps.items()), key=lambda o: (-o.mb - 3 * o.cpu, o.want.word))
    if not word:
        return [offer(wants[0], hits(*wants), *wants[1:]) for wants in recent] + found
    whole, homes = offer(typed, hits(typed)), {}
    for place in set(places.values()):                      # The folder it is in, and folders above it, whose name matches
        while place not in (HOME, os.path.dirname(place)) and within(place, HOME):        # Ends at the top too: HOME can be / in a container, or a whole drive
            if starts(word.casefold()).match(os.path.basename(place).casefold()) or typed.folder and within(place, typed.folder):
                homes[place] = Want(tidy(place), folder=place)
            place = os.path.dirname(place)
    rooms = sorted((offer(want, hits(want)) for want in homes.values() if want != typed), key=lambda o: (-len(o.procs), o.want.word))
    if len(found) == 1 and set(found[0].procs) == set(whole.procs) and not (typed.word.casefold() != found[0].want.word.casefold() and any(p.agent for p in found[0].tops)):       # The name of an AI goes on with its folder, and the next one may be in another
        app, found = found[0].want.word, []
        if app.casefold().startswith(typed.word.casefold()):                # If there is only one, complete the name. Similar ones started later still match
            whole = offer(Want(app), hits(Want(app)))
    return [whole, *rooms[:3], *found]
