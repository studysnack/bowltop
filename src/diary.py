"""The aquarium's diary. Notes the programs that came and went while it was open. Nothing is saved to a file."""
from __future__ import annotations

from dataclasses import dataclass

from .lang import tr
from .procs import NAP, SHELLS, Proc

WORTH = 10          # Anything that lived shorter than this is not noted (seconds)
ENDED, CAUGHT = tr("ended"), tr("killed")
LONG = 60           # Tell the user when something that was busy for longer than this ends (seconds)


@dataclass
class Entry:
    proc: Proc
    mb: float = 0.0
    cpu: float = 0.0
    busy: float = 0.0           # Time spent using more than half a CPU core (seconds)
    seen: float = 0.0           # When it was last seen
    end: float | None = None
    how: str = ""               # ENDED, CAUGHT
    port: int = 0               # What it served on. Kept, because a server lets go of its port before it ends

    @property
    def lived(self) -> float:
        return max(0.0, (self.end or self.seen) - self.proc.start)


class Diary:
    def __init__(self, uid: int, me: int = 0) -> None:
        self.uid, self.me = uid, me             # me is the aquarium itself, which is no news
        self.opened: float | None = None
        self.entries: dict[tuple, Entry] = {}
        self.spent: dict[str, float] = {}       # Energy used per app since we started (J). What helpers use counts toward the app
        self.read: float | None = None          # When the last sample came
        self.nap = NAP                          # A longer gap than this was sleep
        self.slept = 0.0                        # How long the computer slept right before this sample

    def worth(self, p: Proc) -> bool:
        """App helpers, shells and system processes are left out; there are too many."""
        return (p.uid == self.uid and not p.system and not p.zombie and p.pid != self.me and p.name not in SHELLS
                and not (p.bundled and p.name != p.app))

    def update(self, procs: list[Proc], now: float, caught: set) -> list[Entry]:
        """Notes the new sample and returns what ended this time."""
        self.opened = self.opened or now
        gap, self.read = max(0.0, now - (self.read or now)), now
        gap, self.slept = (0.0, gap) if gap > self.nap else (gap, 0.0)                # Nothing was busy or used energy while asleep
        for p in procs:
            if p.watts > 0:
                self.spent[p.app] = self.spent.get(p.app, 0.0) + p.watts * gap
        alive, ended = {p.key: p for p in procs if not p.zombie}, []
        for key, p in alive.items():
            if not self.worth(p):
                continue
            e = self.entries.get(key)
            if e is None:
                e = self.entries[key] = Entry(p, seen=now)
            elif p.cpu > 50:
                e.busy += gap
            e.port = p.ports[0] if p.server else e.port
            e.proc, e.seen, e.mb, e.cpu = p, now, max(e.mb, p.mb), max(e.cpu, p.cpu)
        for key, e in list(self.entries.items()):
            if e.end is None and key not in alive:
                e.end, e.how = now, CAUGHT if key in caught else ENDED
                if e.seen - e.proc.start < WORTH and e.how != CAUGHT:
                    del self.entries[key]
                else:
                    ended.append(e)
        done = sorted((k for k, e in self.entries.items() if e.end), key=lambda k: self.entries[k].end)
        for key in done[:-300]:
            del self.entries[key]
        return ended

    def eaters(self, count: int = 3) -> tuple[float, list[tuple[str, int]]]:
        """All energy used since we started (Wh), and the (name, percent) of the apps that used most. Unknown during the first minute."""
        whole = sum(self.spent.values())
        if whole <= 0 or (self.read or 0) - (self.opened or 0) < 60:
            return 0.0, []
        top = sorted(self.spent.items(), key=lambda kv: -kv[1])[:count]
        return whole / 3600, [(app, round(100 * j / whole)) for app, j in top if j >= whole / 100]

    def rows(self) -> list[Entry]:
        """What started or ended after the aquarium opened, newest first."""
        found = [e for e in self.entries.values()
                 if e.end or self.opened and e.proc.start >= self.opened - 1 and e.lived >= WORTH]
        return sorted(found, key=lambda e: -(e.end or e.proc.start))
