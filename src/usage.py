"""An AI's remaining context and usage limits.

Processes alone don't tell, so numbers are read from two places.
- What the status line aquarium (--line) was given. It keeps them in a small file of its own (shelf).
- Codex session files. Only token_count lines are looked for, from the end, and the conversation is not read."""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .lang import MAC, WINDOWS, tr

EVERY = 10            # Read again only once in this long (seconds)
TAIL = 1 << 19        # Look only at this much from the end of a session file
FIRST = 1 << 20       # A first line longer than this is not read
OLD = 300             # Status lines are drawn again every 2 seconds, so numbers older than this were left behind when --line was taken out (seconds)
BASE = 12000          # What Codex always uses. The context left on its own screen leaves this out as well


@dataclass(frozen=True)
class Usage:
    left: float | None = None                      # Context left, %
    limits: tuple[tuple[float, int], ...] = ()     # (% used, how many minutes the limit covers, 0 if unknown)

    def facts(self) -> list[str]:
        return ([tr("{left:.0f}% context left", left=self.left)] if self.left is not None else []) + [
            tr("{used:.0f}% of {span}limit used", span=span(minutes), used=used) for used, minutes in self.limits]


def span(minutes: int) -> str:
    if minutes <= 0:
        return ""
    if minutes == 10080:
        return tr("weekly ")
    if minutes >= 1440:
        return tr("{round}-day ", round=round(minutes / 1440))
    return tr("{max}-hour ", max=max(1, round(minutes / 60)))


def flat(path: str) -> str:
    """A folder in comparable form. Codex on Windows writes \\ and we write /."""
    if not WINDOWS:
        return path
    path = path.replace("\\", "/")
    return (path[4:] if path.startswith("//?/") else path).rstrip("/").casefold()


def number(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e15 else None


def percent(x: float) -> float:
    return max(0.0, min(100.0, x))


def shelf() -> Path:
    """Where the status line aquarium keeps its files. The same choice as keep in src/line/os_*.h."""
    if MAC:                                                     # 65537 is _CS_DARWIN_USER_TEMP_DIR. TMPDIR may have been changed, so ask exactly as line.c does
        return Path(os.confstr(65537) or "/tmp")
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "bowltop"
    mine = Path(f"/run/user/{os.getuid()}")
    return mine if mine.is_dir() and mine.stat().st_uid == os.getuid() else Path.home() / ".cache" / "bowltop"


def noted(pid: int, born: float, now: float, old: float = OLD) -> Usage | None:
    """What the status line aquarium wrote. First line: when written, when born, three for position, context left, limit used, minutes it covers, when it resets."""
    try:
        words = (shelf() / f"bowltop-line-{pid}").read_text("utf-8", "replace").partition("\n")[0].split()
        left, used, minutes, resets = map(float, words[5:9])
        if abs(float(words[1]) - born) > 2 or now - float(words[0]) > old:        # Another process that only shares the number, or numbers from long ago
            return None
    except (OSError, ValueError, IndexError, RuntimeError):     # RuntimeError: no home folder
        return None
    fresh = used >= 0 and not 0 < resets <= now
    return Usage(percent(left) if left >= 0 else None, ((percent(used), int(minutes)),) if fresh else ())


class Codex:
    """The session files Codex leaves in ~/.codex/sessions."""

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or Path(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"))      # Path.home() stops with an error for a user without a home
        self.places: dict[str, str] = {}                        # session file -> folder it started in. Empty if not started from a terminal
        self.mixed: dict[str, float] = {}                       # A folder that several shared -> until when its files may be anyone's
        self.counts: dict[str, tuple[tuple, dict]] = {}         # session file -> (size and time, last numbers)

    def place(self, path: str) -> str:
        if path not in self.places:
            try:
                with open(path, "rb") as f:
                    line = f.readline(FIRST)
                if not line.endswith(b"\n"):                    # Not fully written yet
                    return ""
                it = json.loads(line)["payload"]
                self.places[path] = flat(it["cwd"]) if it.get("source") in ("cli", "exec") and not it.get("parent_thread_id") else ""
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return ""
        return self.places[path]

    def count(self, path: str, mark: tuple) -> dict:
        old = self.counts.get(path, ((), {}))
        if old[0] == mark:
            return old[1]
        found = dict(old[1])
        try:
            with open(path, "rb") as f:
                f.seek(max(0, mark[0] - TAIL))
                lines = f.read(TAIL + 4096).splitlines()
        except OSError:
            return found
        want = {"info", "rate_limits"}
        for line in reversed(lines):
            if not want:
                break
            if b'"token_count"' not in line[:400]:
                continue
            try:
                it = json.loads(line)["payload"]
                if it.get("type") == "token_count":
                    new = {k: it[k] for k in want if isinstance(it.get(k), dict)}
                    found.update(new)
                    want -= set(new)
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
        self.counts[path] = mark, found
        return found

    def read(self, desks: list[tuple[int, str, float]], now: float) -> dict[int, Usage]:
        """For each [(PID, folder, birth time)]. With two in one folder there is no telling whose context it is, so only the limits are given."""
        since, files = min(born for _, _, born in desks), []
        for folder, _, names in os.walk(self.home / "sessions"):
            for name in names:
                if name.startswith("rollout-") and name.endswith(".jsonl"):
                    path = os.path.join(folder, name)
                    try:
                        s = os.stat(path)
                    except OSError:
                        continue
                    if s.st_mtime >= since:
                        files.append((s.st_mtime, s.st_size, path))
        files.sort(reverse=True)
        out, shared = {}, Counter(flat(where) for _, where, _ in desks if where)
        births = {flat(where): min(born for _, other, born in desks if flat(other) == flat(where)) for _, where, _ in desks if where}
        written = Counter(where for at, _, path in files if at >= births.get(where := self.place(path), float("inf")))
        for where, many in shared.items():                      # Of two, one has left. What was written before then may be the other's. Two may have been there before we came, too
            known = self.mixed.get(where, now if written[where] > 1 else 0.0)
            self.mixed[where] = float("inf") if many > 1 else min(now, known)
        for pid, where, born in desks:
            path = next(((at, big, path) for at, big, path in files if at >= born and where and self.place(path) == flat(where)), None)
            if not path:
                continue
            seen = self.count(path[2], (path[1], path[0]))
            alone = shared[flat(where)] == 1 and path[0] > self.mixed[flat(where)]
            it = Usage(self.left(seen) if alone else None, self.limits(seen, now))
            if it != Usage():
                out[pid] = it
        here = {path for *_, path in files}
        self.counts = {k: v for k, v in self.counts.items() if k in here}
        return out

    @staticmethod
    def left(seen: dict) -> float | None:
        info = seen.get("info", {})
        last = info.get("last_token_usage")
        room, used = number(info.get("model_context_window")), number(last.get("total_tokens")) if isinstance(last, dict) else None
        if room is None or used is None or room <= BASE:
            return None
        return percent((1 - max(0.0, used - BASE) / (room - BASE)) * 100)

    @staticmethod
    def limits(seen: dict, now: float) -> tuple:
        out = []
        for key in ("primary", "secondary"):
            it = seen.get("rate_limits", {}).get(key)
            used = number(it.get("used_percent")) if isinstance(it, dict) else None
            if used is not None and not 0 < (number(it.get("resets_at")) or 0) <= now:         # A limit that has already reset is an old number
                out.append((percent(used), int(number(it.get("window_minutes")) or 0)))
        return tuple(out)


class Gauges:
    """The numbers for each running AI. Called by the background reader (Sampler)."""

    def __init__(self) -> None:
        self.codex, self.known, self.until, self.who = Codex(), {}, float("-inf"), ()

    def read(self, agents: list, desk) -> dict[int, Usage]:
        """agents are the AIs' Procs, and desk gives the folder for a PID."""
        who, tick = tuple(p.key for p in agents), time.monotonic()
        if who == self.who and tick < self.until:
            return self.known
        now, out = time.time(), {}
        for p in agents:
            it = noted(p.pid, p.start, now, float("inf") if p.task.startswith("agy") else OLD)        # agy draws only when something changes
            if it:
                out[p.pid] = it
        mine = {p.pid for p in agents}
        desks = [(p.pid, desk(p.pid), p.start) for p in agents if p.pid not in out and p.ppid not in mine and p.task.partition(" ")[0] == "codex"]
        if desks:
            out.update(self.codex.read(desks, now))
        self.known, self.until, self.who = out, tick + EVERY, who
        return out
