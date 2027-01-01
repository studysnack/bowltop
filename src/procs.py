"""Reads the running processes and chooses which go into the aquarium."""
from __future__ import annotations

import http.client
import json
import os
import random
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from pathlib import Path

from .lang import MAC, WINDOWS, also, tr
from .usage import Gauges, Usage

SHELLS = {"zsh", "bash", "sh", "fish", "nu", "dash", "ash", "tmux", "ksh", "tcsh", "cmd", "powershell", "pwsh"}
# macOS or Linux manages what is in here. Killing it logs you out, or it comes right back.
PROTECTED_PATHS = ("/System/Library/", "/usr/libexec/", "/usr/sbin/", "/sbin/",
                   "/Library/Apple/", "/lib/systemd/", "/usr/lib/systemd/")
RUNNERS = re.compile(r"(python[\d.]*|pythonw|py|node|ruby|perl|php|deno|bun|java|uv|npm|npx|sh|bash|zsh|dash)$", re.I)
# For each runner: its name, options followed by code instead of a file, and options that take the next word
HABITS = [(re.compile(who, re.I), re.compile(code), frozenset(takes.split())) for who, code, takes in (
    (r"py", r"-[A-Za-z]*c", "-W -X"),
    (r"(ba|z|da)?sh$", r"-[A-Za-z]*c", "-o +o -O +O --rcfile --init-file"),
    (r"node|deno|bun", r"-p?e|-p|--eval|--print", "-r --require --import --loader --experimental-loader --preload -C --conditions"),
    (r"uv", r"-c", "-p --python --with --with-editable --with-requirements --extra --group --package --project --directory --env-file"),
    (r"np", r"-c|--call", "-C --prefix -w --workspace -p --package"),
    (r"java", r"-cp|-classpath|--class-path|-p", "--add-opens --add-exports --add-modules --add-reads --module-path"),
    (r"ruby|perl", r"-[lnpaswi0-9]*[eE]", "-I -r"),
    (r"php", r"-r", "-d"))]
WHALES = re.compile(r"((com\.)?docker|orbstack|colima|podman|lima|qemu|vmmem|containerd|utm|vmware|parallels|virtualbox)", re.I)      # A computer inside the computer
AGENTS = {"claude", "codex", "agy", "gemini", "opencode", "aider", "goose", "crush", "amp", "copilot", "cursor-agent", "qwen", "grok", "droid", "kimi"}      # AIs that work in a terminal. Each folder is its own school
EPHEMERAL = 32768 if sys.platform.startswith("linux") else 49152      # From here up the system hands out ports to anyone who asks for any
DATABASES = {"postgres", "postmaster", "redis-server", "valkey-server", "mysqld", "mariadbd", "mongod", "clickhouse", "clickhouse-server", "clickhouse-serv", "cockroach", "influxd", "neo4j", "sqlservr", "memcached"}      # Linux cuts names at 15 characters
CURSOR = re.compile(r"/cursor-agent/versions/[^/\s]+/index\.js(\s|$)")      # Cursor's CLI is node running this. It can be started as cursor-agent or just agent
UNSAFE = re.compile(r"[;&|<>$`\\\"'(){}\[\]*?!#~^]")      # Characters a shell reads with another meaning
NAP = 60                       # No sample for longer than this (seconds) means the computer was asleep
LONG_ARGS = 600                # Commands are remembered up to this length
BUSY_NET = 50_000              # It counts as using the network from this much per second (bytes)
BUSY_DISK = 5_000_000          # The same for disk, per second (bytes)
BUSY_GPU = 30                  # The same for the graphics chip (%). WindowServer, which draws the screen, normally uses about 20
MATES = 12                     # How many followers to show in one school
HOME = os.path.expanduser("~").replace("\\", "/").rstrip("/")      # Folders are written with / on Windows too
MIC, SOUND, AWAKE = "mic", "sound", "awake"      # Listening to the mic, playing sound, keeping the Mac awake
ORPHAN, STOPPED, ZOMBIE = tr("orphan"), tr("stopped"), tr("zombie")
STATES = {ORPHAN: "orphan", STOPPED: "stopped", ZOMBIE: "zombie"}          # What to look each one up by
PAUSED, SICK, LOOPING = tr("paused", "container"), tr("unhealthy"), tr("restarting")      # Container states
PROTECTED_NAMES = {"launchd", "loginwindow", "WindowServer", "systemd", "init", "kernel_task"}


@dataclass(frozen=True)
class Proc:
    pid: int
    ppid: int
    uid: int
    rss: int          # Memory (KB). On macOS the same value as Activity Monitor
    cpu: float        # One core is 100
    stat: str
    start: float      # Start time (epoch)
    path: str
    name: str
    app: str
    pgid: int = 0
    orphan: bool = False      # What started it died first and left it alone
    args: str = ""            # The whole command it was run with
    task: str = ""            # The script name that python3, node and the like are running
    ports: tuple = ()         # TCP ports it is listening on
    slow: bool = False        # Pushed back to the cores for work that can wait
    tty: str = ""             # Name or number of its terminal. Empty once the terminal closes
    net: tuple = (0.0, 0.0)   # Network receive and send rates (bytes per second)
    holds: tuple = ()         # What it holds: MIC, SOUND, AWAKE
    disk: tuple = (0.0, 0.0)  # Disk read and write rates (bytes per second)
    gpu: float = 0.0          # Share of the graphics chip it uses (%)
    watts: float = 0.0        # Power used by the CPU (W)
    used: float = 0.0         # CPU time used since birth (seconds). 0 if unknown
    core: bool = False        # Killing it cuts off the screen or login. Linux and Windows tell these by name

    @property
    def title(self) -> str:
        """What to call it. The file inside an app often has the app's name in lower case (zen in Zen.app), so use the app's own spelling."""
        return self.task or (self.app if self.app.casefold() == self.name.casefold() else self.name)

    @property
    def bundled(self) -> bool:
        """Inside a macOS app bundle. Python lives in Python.app too, but doesn't count as an app."""
        return ".app/" in self.path and "/Python.app/" not in self.path

    @property
    def key(self) -> tuple[int, float]:
        """PIDs are reused, so it is the same process only if the start time matches too."""
        return (self.pid, self.start)

    @property
    def mb(self) -> float:
        return self.rss / 1024

    @property
    def system(self) -> bool:
        return (self.core or self.pid <= 1 or self.name in PROTECTED_NAMES or self.path.startswith(PROTECTED_PATHS)
                or self.path.startswith("/System/") and "/Applications/" not in self.path)

    @property
    def zombie(self) -> bool:
        return self.stat.startswith("Z")

    @property
    def stopped(self) -> bool:
        """Stopped by a signal such as Ctrl+Z."""
        return self.stat.startswith(("T", "t"))

    @property
    def waiting(self) -> bool:
        """Waiting on I/O such as a disk, and can't even receive signals. U on macOS, D on Linux."""
        return self.stat.startswith(("U", "D"))

    @property
    def server(self) -> bool:
        """Listening on a port. Excludes ports apps use among themselves and ephemeral ones."""
        return bool(self.ports) and self.ports[0] < EPHEMERAL and not self.bundled

    @property
    def online(self) -> bool:
        """Using the network noticeably."""
        return max(self.net) >= BUSY_NET

    @property
    def digging(self) -> bool:
        """Reading or writing the disk noticeably."""
        return max(self.disk) >= BUSY_DISK

    @property
    def shiny(self) -> bool:
        """Using the graphics chip noticeably."""
        return self.gpu >= BUSY_GPU

    @property
    def virtual(self) -> bool:
        return is_whale(self.app)

    @property
    def agent(self) -> bool:
        """An AI whose working folder is known."""
        return self.task.partition(" ")[0] in AGENTS

    @property
    def starter(self) -> bool:
        """Only starts what a project says, as npm run dev does. On a Mac npm makes that its very name, so there is no task."""
        return self.title.partition(" ")[0] in ("npm", "npx", "pnpm", "yarn") or self.title.startswith("bun run ")

    @property
    def database(self) -> bool:
        """Holds data for other programs, so it shouldn't be killed lightly."""
        return self.name.lower() in DATABASES

    @property
    def alone(self) -> bool:
        """Swims alone instead of in a school."""
        return self.orphan or self.stopped

    @property
    def school(self) -> tuple:
        return (self.app, self.uid, self.pid if self.alone else 0)

    @property
    def trouble(self) -> str:
        """The name of an unusual state. Search finds it by this word too."""
        return ZOMBIE if self.zombie else STOPPED if self.stopped else ORPHAN if self.orphan else ""


@lru_cache(maxsize=1024)
def is_whale(app: str) -> bool:
    return bool(WHALES.match(app))


def says(q: str, *words: str) -> bool:
    """Whether the typed word means this. Any language will do. It can be cut short from two letters in Korean and four in English, since dis may be meant for Discord."""
    return any(q == word or len(q) >= (4 if word.isascii() else 2) and word.startswith(q) for word in also(*words))


def clean(text: str) -> str:
    """Anyone can choose a process name, so terminal control characters are removed."""
    if text.isascii() and text.isprintable():                  # Nearly everything ends here
        return text
    text = unicodedata.normalize("NFC", text)
    return "".join(c if c.isprintable() else "?" for c in text)


BUNDLE_ID = re.compile(r"(?:com\.apple\.(?=\w)|(?:com|org|net|io)\.(?=[^.]+\.\w))(.+)")


def names(comm: str) -> tuple[str, str]:
    """(process name, app name). The same app name means the same school."""
    comm = comm.strip()
    if "/" not in comm:
        name = comm.lstrip("-").strip("()") or "?"
        first = name.split(" ")[0]
        return name, (first if first.islower() else name)
    name = comm.rstrip("/").rsplit("/", 1)[-1] or "?"
    bundle, tag = re.search(r"/([^/]+?)(?:\.app)+/", comm), BUNDLE_ID.fullmatch(name)
    if tag:                                                    # com.apple.WebKit.GPU → WebKit.GPU in the WebKit school
        name = tag[1]
    return name, (bundle.group(1) if bundle else name.split(".")[0] if tag else name)


TRAY = re.compile(r"\bbow(?:l|ltop)(?:\.py|\.exe)?[\"']?\s+--bar stay\s*$")      # Our own aquarium in the tray. It is meant to go on alone
NPM = re.compile(r"(npm|npx|pnpm|yarn)(?:-cli)?(?:\.c?js)?")


def phrase(parts: list[str]) -> str:
    """The words of a command as one text, quoted where that is needed to tell them apart."""
    while parts and not parts[-1]:
        parts = parts[:-1]
    return shlex.join(parts) if len(parts) > 1 else "".join(parts)        # A single word is often a title the program wrote over itself


def apart(text: str) -> list[str]:
    """And back into words."""
    try:
        return shlex.split(text)
    except ValueError:                                         # It was so long that it got cut inside quotes
        return text.split()


def task_of(name: str, args: str | list[str]) -> str:
    """python3 train.py --lr 3 → train.py. Empty if unknown."""
    name = re.sub(r"\.exe$", "", name)                          # npm installs bun under that name on Linux too
    if not RUNNERS.match(name):
        return ""
    words = args.split() if isinstance(args, str) else list(args)
    if name.lower() == "node":                                 # npm writes "npm run dev" over its command. On Windows it stays node npm-cli.js run dev
        told = words[0].split() + words[1:] if words and re.match(r"np[mx] ", words[0]) else words
        for i, word in enumerate(told[:2]):
            if npm := NPM.fullmatch(re.split(r"[/\\]", word)[-1]):
                return " ".join([npm[1], *[w for w in told[i + 1:] if w and not w.startswith("-")][:2]])
    words = words[1:]
    if name in ("npm", "bun") and len(words) > 1 and words[0] == "run" and re.fullmatch(r"[\w:-]+", words[1]) and words[1][0] != "-":
        return f"{name} run {words[1]}"                        # dev alone says little. bun run server.ts is server.ts
    if name in ("uv", "npm", "npx", "deno", "bun"):
        words = [w for w in words if w not in ("run", "tool", "x", "exec", "start")] or words
    code, takes = next((code, takes) for who, code, takes in HABITS if who.match(name))
    value = False
    for i, word in enumerate(words):
        if value or word in takes:                             # train.py is the name in python3 -W ignore train.py, not ignore
            value = not value
            continue
        if code.fullmatch(word):
            return ""                                          # A one-liner has no name
        if word in ("-m", "-jar") and i + 1 < len(words):
            return words[i + 1].rsplit("/", 1)[-1]
        if not word.startswith("-"):
            parts = [w for w in word.rstrip("/").split("/") if w]
            if not parts:
                return ""
            if parts[-1] in ("index.js", "main.py", "__main__.py", "main.js", "server.js", "cli.js", "app.py") and len(parts) > 1:
                return "/".join(parts[-2:])                    # For common names, include the folder
            return parts[-1]
    return ""


CLIPBOARD = {"xclip", "xsel", "wl-copy"}       # They stay behind on purpose, holding what was copied. Killing one loses it


def mark_orphans(procs: list[Proc], cared: set[int] | None, uid: int, homes: frozenset = frozenset({1})) -> list[Proc]:
    """An orphan is one handed to PID 1 (homes) after its parent died, not looked after by the system (cared), and not independent by its own choice (a session leader).

    Shells attached to an open terminal are excluded. They are helpers that prompts such as powerlevel10k start that way on purpose."""
    if cared is None:
        return procs
    alive = {p.pid for p in procs if not p.zombie}
    lost = {p.pid for p in procs if p.ppid in homes and p.uid == uid and not p.system and not p.zombie
            and "s" not in p.stat and p.pid not in cared and p.name not in CLIPBOARD and not (p.tty and p.name in SHELLS) and (p.pgid == p.pid or p.pgid not in alive)}
    whole = {p.app for p in procs if p.bundled and p.pid not in lost}      # Exclude helpers of an app whose main process is alive
    return [replace(p, orphan=True) if p.pid in lost and not (p.bundled and p.app in whole) else p for p in procs]


def disk() -> float:
    """How full the disk is (0-1). 0 if unknown."""
    try:
        s = shutil.disk_usage(HOME or "/")
        return 1 - s.free / s.total if s.total else 0.0
    except OSError:
        return 0.0


@dataclass
class Sample:
    procs: list[Proc]
    mem_used: int
    mem_total: int
    disk: float = 0.0         # How full the disk is
    tight: int = 0            # How tight memory is (0-2)
    heat: int = 0             # How much heat is slowing it down (0-4)
    saving: bool = False      # Low power mode
    boxes: tuple = ()         # The containers on the whale, as (name, state)
    usage: dict = field(default_factory=dict)        # AI's PID -> context left and limits (Usage)

    @cached_property
    def cpu(self) -> float:
        """Share of the whole computer in use (0-100)."""
        return min(100.0, sum(p.cpu for p in self.procs) / (os.cpu_count() or 1))


class Dock(http.client.HTTPConnection):
    """Talks to Docker through its socket file, or its named pipe on Windows. It only asks, and never gives orders."""

    def __init__(self, path: str) -> None:
        super().__init__("docker", timeout=1.5)
        self.path = path

    def connect(self) -> None:
        if WINDOWS:
            from .windows import Pipe
            self.sock = Pipe(self.path, self.timeout)
            return
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def docks() -> list[str]:
    """Where the Docker socket may be."""
    asked = os.environ.get("DOCKER_HOST", "")
    if asked:
        kind, _, place = asked.partition("://")                # Don't ask a Docker on another computer
        return [place.replace("/", "\\")] if WINDOWS and kind == "npipe" and place.startswith("//./pipe/") else [place] if kind == "unix" and not WINDOWS else []
    if WINDOWS:                                                 # Named pipes instead of socket files
        return [r"\\.\pipe\dockerDesktopLinuxEngine", r"\\.\pipe\docker_engine"]
    return [os.path.expanduser(p) for p in (os.environ.get("XDG_RUNTIME_DIR", "/run") + "/docker.sock", "~/.docker/run/docker.sock", "~/.orbstack/run/docker.sock", "~/.colima/default/docker.sock", "/var/run/docker.sock")]


class Box(tuple):
    """(name, state) of a container. It also knows by which ports of this computer it is reached."""
    ports: tuple = ()


def parse_boxes(body: bytes) -> tuple:
    """(name, state) of running containers. The state is "", PAUSED, SICK or LOOPING."""
    out = []
    for box in json.loads(body):
        name = clean(((box.get("Names") or [""])[0]).lstrip("/") or str(box.get("Image", "?")))
        state, status = box.get("State", ""), box.get("Status", "")
        out.append(Box((name, PAUSED if state == "paused" else LOOPING if state == "restarting" else SICK if "(unhealthy)" in status else "")))
        out[-1].ports = tuple(sorted({port for way in box.get("Ports") or () if isinstance(port := way.get("PublicPort"), int)}))
    return tuple(sorted(out))


def read_boxes() -> tuple:
    for path in docks():
        if not WINDOWS and not os.path.exists(path):           # Looking at a pipe already opens it, and a missing one fails at once anyway
            continue
        dock = Dock(path)
        try:
            dock.request("GET", "/containers/json")
            answer = dock.getresponse()
            if answer.status == 200:
                return parse_boxes(answer.read())
        except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException) as problem:       # It is starting up, or we lack permission
            if WINDOWS and isinstance(problem, TimeoutError):  # Both pipes lead to the same Docker, so the other would keep us waiting too
                break
        finally:
            dock.close()
    return ()


def bones(procs: list[Proc]) -> list[Proc]:
    """A zombie that lost its name is called by the name of the parent that didn't collect it."""
    if not any(p.zombie and p.name == "<defunct>" for p in procs):
        return procs
    up = {p.pid: p.name for p in procs if not p.zombie}
    return [replace(p, name=(who := tr("bones of {up}", up=up[p.ppid])), app=who) if p.zombie and p.name == "<defunct>" and p.ppid in up else p for p in procs]


class Pace:
    """How fast values that only add up (CPU time, bytes read and written) grow per second."""

    def __init__(self) -> None:
        self.past: dict[tuple, tuple] = {}
        self.known: dict[tuple, tuple] = {}
        self.at = float("-inf")

    def __call__(self, totals: dict[tuple, tuple]) -> dict[tuple, tuple]:
        """New ones are left out. Asked again too soon, it returns the last answer."""
        now = time.monotonic()
        if now - self.at >= 0.3:
            self.known = {k: tuple(max(0, b - a) / (now - self.at) for a, b in zip(self.past[k], v)) for k, v in totals.items() if k in self.past}
            self.past, self.at = totals, now
        return self.known


def kept(name: str) -> Path:
    """Where compiled programs go. The install folder may be read-only or vanish on upgrade (brew), so they go in the user's folder."""
    if MAC:
        return Path.home() / "Library" / "Application Support" / "bowltop" / name
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "bowltop" / name
    data = os.environ.get("XDG_DATA_HOME") or ""
    return (Path(data) if os.path.isabs(data) else Path.home() / ".local" / "share") / "bowltop" / name


TASK = "bowltop awake"                                          # The task that --awake adds on Windows


@lru_cache(maxsize=None)
def vigil() -> Path:
    """Where that task writes what it was told. In Program Files, where only an administrator can write. Windows is asked where that is, because anyone can change the environment."""
    place = "C:/Program Files"
    if WINDOWS:
        import ctypes
        said = ctypes.create_unicode_buffer(260)
        if ctypes.WinDLL("shell32").SHGetFolderPathW(None, 0x26, None, 0, said) == 0 and said.value:
            place = said.value
    return Path(place) / TASK / "requests.txt"


class RealSource:
    """The real processes. What differs by system is in mac.py, linux.py and windows.py, and calling this gives the right one."""

    uid = 0
    guessed = False            # Whether the power of each program is only a guess
    faint = 0.05               # Less power than this (W) isn't worth telling

    def __new__(cls):
        if cls is RealSource:
            if sys.platform == "darwin":
                from .mac import MacSource as cls
            elif sys.platform == "win32":
                from .windows import WindowsSource as cls
            else:
                from .linux import LinuxSource as cls
        return object.__new__(cls)

    def __init__(self) -> None:
        self.me = os.getpid()
        self.commands: dict[tuple, str] = {}
        self.altered: set[tuple] = set()                       # Whose command holds line breaks and the like, which are not shown as they are
        self.desks: dict[tuple, tuple[str, float]] = {}        # The folder an AI works in, and when to ask again
        self.gauges = Gauges()
        self.ports: dict[int, tuple] = {}
        self.berths: tuple[dict, dict] = {}, {}                # Those ports, and when each process that was there then had started
        self.ports_at = float("-inf")                          # When to ask about ports next
        self.holds: dict[int, tuple] = {}
        self.gpu: dict[int, float] = {}
        self.rates: dict[int, tuple] = {}                      # Network rates
        self.mood = 0, False
        self.boxes, self.boxes_at = (), float("-inf")

    # Filled in by each system -------------------------------------------------

    def read(self) -> list[Proc]:
        """All processes there are now."""
        raise NotImplementedError

    def again(self) -> list[Proc]:
        """For checking again right before killing. Doesn't disturb ongoing measurements."""
        return self.read()

    def mark(self, procs: list[Proc]) -> list[Proc]:
        """Picks out the orphans."""
        return procs

    def spoken(self, new: dict[int, tuple]) -> dict[int, str]:
        """{PID: the whole command it was run with}"""
        return {}

    def words(self, args: str) -> list[str]:
        """The command as words. Honors quotes where they can be trusted."""
        return args.split()

    def extras(self, procs: list[Proc]) -> None:
        """Things asked only now and then, such as ports."""

    def inside(self, procs: list[Proc]) -> dict[tuple, tuple]:
        """{process: (memory in KB, (read rate, write rate), power, CPU time used)}"""
        return {}

    def memory(self) -> tuple[int, int]:
        """(used, total) in bytes. 0 if unknown."""
        return 0, 0

    def pressure(self) -> int:
        """How tight memory is: 0 fine, 1 tight, 2 very short."""
        return 0

    def folder_at(self, pid: int) -> str:
        """The folder the program is in. Empty if unknown."""
        return ""

    def owners(self, procs: list[Proc]) -> dict[int, int]:
        """Which app something started by the system on its behalf belongs to."""
        return {}

    def watch_net(self) -> None:
        """Starts measuring the network too. Only when the aquarium stays open."""

    def close(self) -> None:
        """Stops what was measuring in the background."""

    def end(self, now: Proc, force: bool) -> None:
        raise NotImplementedError

    def hold(self, now: Proc, on: bool) -> None:
        raise NotImplementedError

    def slow(self, proc: Proc, on: bool) -> str | None:
        raise NotImplementedError

    def sticky(self, proc: Proc) -> bool:
        """Whether slowing down can't be undone. If so, ask first."""
        return False

    def vacant(self, port: int) -> bool | None:
        """Whether a port that none of the programs here has is really free. None if that can't be told. Windows shows the ports of everyone."""
        return True

    def argv(self, pid: int) -> list[str]:
        """The command exactly as words. An empty list if unknown."""
        return []

    def command(self, proc: Proc) -> str:
        """A command that means the same when pasted. The one on screen has lost its quotes, so what follows a ; could run as another command. Empty if it can't be kept exact."""
        parts = self.argv(proc.pid) if proc.uid == self.uid else []
        text = proc.args or proc.path
        if not parts and text == proc.path:
            parts = [text]
        if parts:
            title = not any(parts[1:]) and (len(parts) > 1 or parts[0] != proc.path and re.search(r"\s", parts[0]))        # A title the program wrote over itself, not a command
            text = "" if title or not parts[0] or re.match(r"\w+=", parts[0]) else shlex.join(parts)        # FOO=bar first would set FOO and run the next word
        elif proc.uid == self.uid and text != proc.path or UNSAFE.search(text) or re.match(r"\s*(\w+=|\S+:(\s|$))", text) or " " in proc.path and text.startswith(proc.path):        # "nginx: worker process" is a title too
            return ""
        return text if text.isprintable() and "\ufffd" not in text else ""

    def recipe(self, place: str, command: str) -> str:
        """One line that can start it again later."""
        return (f"cd {shlex.quote(place)} && " if place else "") + command

    def undo(self, proc: Proc, what: str) -> str:
        """The command that undoes a freeze or slow after leaving the aquarium."""
        return ""

    # The same everywhere ------------------------------------------------------

    def sample(self) -> Sample:
        procs = bones(self.mark([p for p in self.read() if p.ppid != self.me]))        # Exclude things like the ps we just called
        self._read_commands(procs)
        self.extras(procs)
        if self.ports is not self.berths[0]:                   # Just read again
            self.berths = self.ports, {p.pid: p.start for p in procs}
        self._read_boxes(procs)
        inside = self.inside(procs)
        procs = [self._describe(p, *inside.get(p.key, (p.rss, p.disk, p.watts, p.used))) for p in procs]
        agents = [p for p in procs if p.agent and p.uid == self.uid]
        return Sample(procs, *self.memory(), disk(), self.pressure(), *self.mood, self.boxes, self.gauges.read(agents, self.folder_at) if agents else {})

    def _describe(self, p: Proc, rss: int, disk: tuple, watts: float, used: float) -> Proc:
        args = self.commands.get((p.key, p.path), "")
        task = "" if p.bundled else "cursor-agent" if CURSOR.search(args) else task_of(p.name, self.words(args))
        if (task or p.name) in AGENTS and p.tty and p.uid == self.uid:
            task = self._agent(p, task or p.name)
        return replace(p, args=args, task=task, app=task or p.app, orphan=p.orphan and not TRAY.search(args), rss=rss, disk=disk, watts=watts, used=used, gpu=self.gpu.get(p.pid, 0.0), ports=self.ports.get(p.pid, ()) if self.berths[1].get(p.pid, p.start) == p.start else (), holds=self.holds.get(p.pid, ()),
                       net=self.rates.get(p.pid, (0.0, 0.0)))

    def _agent(self, p: Proc, name: str) -> str:
        """Like "claude my-project". Folders rarely change, so ask only every 30 seconds."""
        now = time.monotonic()
        where, until = self.desks.get(p.key, ("", 0.0))
        if now >= until:
            where = self.folder_at(p.pid)
            self.desks = {k: v for k, v in self.desks.items() if v[1] > now - 60}       # Forget the ones that ended
            self.desks[p.key] = where, now + 30
        return f"{name} {'~' if where == HOME else os.path.basename(where) or '/'}" if where else name

    def _read_commands(self, procs: list[Proc]) -> None:
        """Command lines rarely change, so read only the new ones."""
        new = {p.pid: (p.key, p.path) for p in procs if (p.key, p.path) not in self.commands}
        here = {(p.key, p.path) for p in procs}
        self.commands = {k: v for k, v in self.commands.items() if k in here}
        self.altered &= {key for key, _ in here}
        for pid, args in (self.spoken(new) if new else {}).items():
            if pid in new:
                self.commands[new[pid]] = clean(args.strip())[:LONG_ARGS]
                if not args.strip().isprintable():             # What is on screen isn't the command itself
                    self.altered.add(new[pid][0])

    def folder(self, proc: Proc) -> str:
        return self.folder_at(proc.pid) if proc.uid == self.uid else ""

    def places(self, procs: list[Proc]) -> dict[int, str]:
        """The folder of each of the user's processes run from a terminal."""
        return {p.pid: place for p in procs if p.uid == self.uid and not p.system and not p.bundled and not p.zombie for place in [self.folder_at(p.pid)] if place not in ("", "/")}

    def _read_boxes(self, procs: list[Proc]) -> None:
        """Asks Docker about containers only when there is a whale."""
        if not any(p.virtual for p in procs):
            self.boxes, self.boxes_at = (), float("-inf")
        elif time.monotonic() >= self.boxes_at:
            self.boxes_at = time.monotonic() + 5
            self.boxes = read_boxes()

    def hosts(self, everyone: list[Proc]) -> set[int]:
        """This aquarium and everything above it. Killing those closes the aquarium too."""
        parents = {p.pid: p.ppid for p in everyone}
        pid, seen = self.me, set()
        while pid > 1 and pid not in seen:
            seen.add(pid)
            pid = parents.get(pid, 0)
        return seen

    def protected(self, proc: Proc, everyone: list[Proc]) -> str | None:
        """Why it must not be caught. None if it may."""
        if proc.zombie:
            return tr("This process has already ended, so there's nothing to do")
        if proc.pid == self.me:
            return tr("That's this aquarium. Press q to leave")
        if proc.pid <= 1 or proc.uid != self.uid:
            return tr("It belongs to the system or another user, so it can't be touched")
        if proc.system:
            return tr("The system looks after this one, so it's left alone")
        if proc.pid in self.hosts(everyone):
            return tr("The aquarium is running in this terminal. Killing it would close both")
        return None

    def kill(self, proc: Proc, force: bool) -> str | None:
        """Asks it to quit. With force, kills it at once. Returns the reason on failure."""
        return self.kill_all([proc], force)[proc.key]

    def kill_all(self, procs: list[Proc], force: bool = False) -> dict[tuple, str | None]:
        """Several at once. {process: reason for failure, or None}"""
        return self._each(procs, lambda now: self.end(now, force))

    def freeze(self, proc: Proc, on: bool) -> str | None:
        """Freezes or thaws. Once thawed it goes on with what it was doing."""
        return self._each([proc], lambda now: self.hold(now, on))[proc.key]

    def kin(self, proc: Proc) -> list[Proc]:
        """This, and everything under it that may be slowed along with it."""
        everyone = self.again()
        if all(p.key != proc.key for p in everyone):             # It has ended, and what is under that number now may be another's
            return [proc]
        return [proc] + [p for p in descendants(everyone, proc.pid) if p.uid == self.uid and not p.system and not p.zombie]

    def slowed_kin(self, proc: Proc) -> list[Proc]:
        """This, and what is under it and still slow. For the command that undoes it."""
        try:
            return [proc] + [p for p in self.kin(proc)[1:] if p.slow]
        except (OSError, subprocess.SubprocessError):
            return [proc]

    def _with_kin(self, proc: Proc, act, on: bool) -> str | None:
        """For the whole family, or for none of it: if the children can't be read, undoing would forget them."""
        try:
            family = self.kin(proc)
        except (OSError, subprocess.SubprocessError):
            return tr("Couldn't double-check the process, so nothing was done")
        if on:                                                 # If this one can't be, its children aren't either: nobody would remember them
            problem = self._each(family[:1], act)[proc.key]
            if not problem and family[1:]:
                self._each(family[1:], act)
            return problem
        said, failed = self._each(family, act), (tr("Not allowed to do that"), tr("That didn't work"))        # When undoing, a child that stays slow counts too
        return said[proc.key] or next((problem for problem in said.values() if problem in failed), None)

    def _each(self, procs: list[Proc], act) -> dict[tuple, str | None]:
        """Checks again that each is really the same process and may be touched, then goes one by one."""
        try:
            everyone = self.again()
        except (OSError, subprocess.SubprocessError):
            return {p.key: tr("Couldn't double-check the process, so nothing was done") for p in procs}
        here, result = {p.key: p for p in everyone}, {}
        for p in procs:
            now = here.get(p.key)
            reason = self.protected(now, everyone) if now else tr("It's already gone")
            if not reason:
                try:
                    act(now)
                except ProcessLookupError:
                    reason = tr("It's already gone")
                except PermissionError:
                    reason = tr("Not allowed to do that")
                except (OSError, subprocess.SubprocessError):
                    reason = tr("That didn't work")
            result[p.key] = reason
        return result


def descendants(procs: list[Proc], pid: int) -> list[Proc]:
    """Children, grandchildren and everything below."""
    kids: dict[int, list[Proc]] = {}
    for p in procs:
        kids.setdefault(p.ppid, []).append(p)
    out, todo, seen = [], [pid], {pid}
    while todo:
        for p in kids.get(todo.pop(), ()):
            if p.pid not in seen:
                seen.add(p.pid)
                out.append(p)
                todo.append(p.pid)
    return out


def unslow(source, slowed: list[Proc], brood: dict, procs: list[Proc]) -> list[Proc]:
    """Puts these back to full speed. If one has ended, what was slowed along with it may still be there. Returns the ones that stay slow."""
    here = {p.key: p for p in procs}

    def back(p: Proc, under: list[Proc]) -> list[Proc]:
        problem = source.slow(p, False)
        if problem != tr("It's already gone"):
            return [p] if problem else []
        return [q for kid in under if kid.ppid == p.pid for q in back(kid, under)]
    return [q for p in slowed for q in back(p, [here[k] for k in brood.get(p.key, ()) if k in here])]


class DemoSource:
    """Fake processes. Catching them does nothing."""
    guessed, faint = False, RealSource.faint

    APPS = [("Browser", 1400, 14, 6), ("Editor", 620, 5, 3), ("Chat", 420, 4, 4), ("Music", 260, 2, 4),
            ("node", 310, 3, 60), ("python3", 900, 1, 130), ("Terminal", 120, 1, 5), ("Notes", 90, 1, 0),
            ("Mail", 180, 2, 0), ("Game", 1900, 1, 210), ("clangd", 480, 1, 2), ("Photos", 150, 1, 0), ("Docker", 700, 2, 0)]          # Most are idle, as on a real computer

    BOXES = (("db", ""), ("redis", PAUSED), ("web", ""), ("worker", SICK))

    def __init__(self, seed: int = 7) -> None:
        self.rng = random.Random(seed)
        self.uid, self.me, self.next = 501, 99999, 1000
        self.t0 = time.time()
        self.procs: list[Proc] = []
        for app, mb, count, cpu in self.APPS:
            boss = self._add(app, app, 1, mb * 0.35, cpu, self.rng.uniform(600, 90000))
            for k in range(count - 1):
                self._add(app, app + " Helper", boss, mb * self.rng.uniform(0.02, 0.2), cpu / 3 if k % 4 == 0 else 0,
                          self.rng.uniform(60, 600))
        for shell in ("zsh", "zsh", "tmux", "bash"):
            last = self._add(shell, shell, 1, 4, 0, self.rng.uniform(60, 9000))
        self.procs = [replace(p, app="vite") if p.app == "node" else p for p in self.procs]
        kids = {"node": ("vite", "node vite --port 5173", (5173,)), "python3": ("train.py", "python3 train.py --epochs 40", ())}
        self.procs = [replace(p, ppid=last, app=kids[p.name][0], task=kids[p.name][0], args=kids[p.name][1], ports=kids[p.name][2])
                      if p.name in kids else p for p in self.procs]
        for system, mb, cpu in (("WindowServer", 300, 40), ("mds_stores", 150, 3), ("coreaudiod", 40, 5)):
            self._add(system, system, 1, mb, cpu, 100000, uid=0)
        self._add("old_job", "old_job", 1, 0, 0, 500, stat="Z")
        self._add("dev-server", "dev-server", 1, 140, 12, 7000, orphan=True)
        self.procs[-1] = replace(self.procs[-1], ports=(3000,), args="./dev-server --port 3000 --watch")
        for age in (8000, 90000, 91000):
            self._add("zsh", "zsh", 1, 4, 0, age, orphan=True)
        self._add("encode", "encode", 1, 210, 90, 900)
        self.procs[-1] = replace(self.procs[-1], slow=True, args="./encode --in lecture.mov --out lecture.mp4")
        self.procs = [replace(p, net=(3.4e6, 9e4)) if p.name == "Browser" else replace(p, net=(2e4, 6.2e5)) if p.name == "Chat" else p for p in self.procs]
        self.procs = [replace(p, gpu=74.0) if p.name == "Game" else replace(p, disk=(0.0, 4.8e7)) if p.name == "encode" else p for p in self.procs]
        self.procs = [replace(p, holds=holds[p.name]) if p.name in (holds := {"Music": (SOUND,), "Browser": (SOUND,), "Chat": (MIC,), "python3": (AWAKE,)}) else p for p in self.procs]
        self.procs = [replace(p, start=time.time() - 2700, used=3300.0) if p.name == "python3" else p for p in self.procs]      # 45 minutes into training
        self.procs = [replace(p, start=time.time() - 9 * 86400) if p.name == "clangd" else p for p in self.procs]      # Left running and forgotten
        self._add("vim", "vim", 1, 70, 0, 3000, stat="T")
        self._add("postgres", "postgres", 1, 95, 0.6, 2 * 86400)
        self.procs[-1] = replace(self.procs[-1], ports=(5432,), args="postgres -D ~/data")
        self._add("backup", "backup", 1, 90, 3, 1500, stat="U")
        self.procs[-1] = replace(self.procs[-1], disk=(1.2e8, 0.0))
        window = next(p.pid for p in self.procs if p.app == "Terminal")                  # A family for practicing the tree and "show only this"
        ai = self._add("claude shop", "claude", self._add("zsh", "zsh", window, 4, 0, 5000), 190, 4, 4900)
        self.procs[-1] = replace(self.procs[-1], task="claude shop", args="claude")
        test = self._add("pytest", "python3", self._add("sh", "sh", ai, 2, 0, 41), 80, 6, 40)
        self.procs[-1] = replace(self.procs[-1], task="pytest", args="python3 -m pytest -n 4")
        for _ in range(4):
            self._add("worker", "worker", test, 45, 14, 38)

    def _add(self, app, name, ppid, mb, cpu, age, uid=501, stat="S", orphan=False) -> int:
        self.next += 1
        self.procs.append(Proc(self.next, ppid, uid, int(mb * 1024), cpu, stat, time.time() - age,
                               f"/demo/{name}", name, app, self.next, orphan, name))
        return self.next

    def sample(self) -> Sample:
        self.procs = [replace(p, cpu=max(0.0, p.cpu * self.rng.uniform(0.8, 1.25))) if p.cpu < 300 else
                      replace(p, cpu=p.cpu * 0.6) for p in self.procs]
        self.procs = [replace(p, rss=p.rss + 45_000 if p.rss < 3_500_000 else 170_000) if p.name == "clangd" else p for p in self.procs]      # Leaking
        if self.rng.random() < 0.3:
            self._add("build", "build", 1, self.rng.uniform(20, 200), self.rng.uniform(20, 95), 0)
        jobs = [p for p in self.procs if p.app == "build" and time.time() - p.start > 8 + p.pid % 30]
        for p in jobs[:1]:
            self.procs.remove(p)
        self.procs = [replace(p, watts=p.cpu * (0.002 if p.slow else 0.055)) for p in self.procs]
        return Sample(list(self.procs), 11 << 30, 16 << 30, 0.62, boxes=self.BOXES if any(p.virtual for p in self.procs) else (), usage={p.pid: Usage(63.0, ((38.0, 300),)) for p in self.procs if p.agent})

    def protected(self, proc: Proc, everyone: list[Proc]) -> str | None:
        return RealSource.protected(self, proc, everyone)     # The rules are the same as the real ones

    def kill(self, proc: Proc, force: bool) -> str | None:
        reason = self.protected(proc, self.procs)
        if reason:
            return reason
        if proc.name == "Game" and not force:                  # One stubborn fish makes for better practice
            return None
        gone = {proc.pid} | {p.pid for p in self.procs if p.ppid == proc.pid}
        self.procs = [p for p in self.procs if p.pid not in gone]
        return None

    def kill_all(self, procs: list[Proc], force: bool = False) -> dict[tuple, str | None]:
        return {p.key: self.kill(p, force) for p in procs}

    def sticky(self, proc: Proc) -> bool:
        return False

    def vacant(self, port: int) -> bool | None:
        return True

    def command(self, proc: Proc) -> str:
        return proc.args or proc.path

    def recipe(self, place: str, command: str) -> str:
        return RealSource.recipe(self, place, command)

    def hosts(self, everyone: list[Proc]) -> set[int]:
        return set()

    def slow(self, proc: Proc, on: bool) -> str | None:
        reason = self.protected(proc, self.procs)
        if reason:
            return reason
        if all(p.key != proc.key for p in self.procs):
            return tr("It's already gone")
        family = {proc.pid} | {p.pid for p in descendants(self.procs, proc.pid)}
        self.procs = [replace(p, slow=on) if p.pid in family else p for p in self.procs]
        return None

    def owners(self, procs: list[Proc]) -> dict[int, int]:
        return {}

    def places(self, procs: list[Proc]) -> dict[int, str]:
        return {p.pid: place for p in procs for place in [self.folder(p)] if place}

    def folder(self, proc: Proc) -> str:
        return HOME + "/projects/" + (proc.task or proc.name).split(".")[0] if proc.name in ("node", "python3", "dev-server", "encode") else ""

    def freeze(self, proc: Proc, on: bool) -> str | None:
        reason = self.protected(proc, self.procs)
        if reason:
            return reason
        self.procs = [replace(p, stat="T" if on else "S", cpu=0.0 if on else max(p.cpu, 5.0)) if p.key == proc.key else p
                      for p in self.procs]
        return None


class Sampler(threading.Thread):
    """Reads in the background so the screen never freezes."""

    def __init__(self, source, every: float) -> None:
        super().__init__(daemon=True)
        self.source, self.every = source, every
        self.rest = 1                                          # How many times less often to read
        self.latest: Sample | None = None
        self.error = ""
        self.wake = threading.Event()

    def run(self) -> None:
        while True:
            try:
                self.latest = self.source.sample()
                self.error = ""
            except Exception as exc:      # noqa: BLE001 - the aquarium goes on even if one read fails
                self.error = tr("Couldn't read processes: {name__}", name__=type(exc).__name__)
            self.wake.wait(self.every * self.rest)
            self.wake.clear()

    def take(self) -> Sample | None:
        sample, self.latest = self.latest, None
        return sample


def leader_of(members: list[Proc]) -> Proc:
    """The leader of a school: the largest one whose parent isn't in it."""
    pids = {p.pid for p in members}
    tops = [p for p in members if p.ppid not in pids] or members
    return max(tops, key=lambda p: (p.rss, -p.pid))


def gather(procs: list[Proc], cap: int, uid: int, shown: set, pinned: set, now: float, floor: int, crew: dict[int, int] = {}) -> list[Proc]:
    """For "show only this", puts in all that fit. Only shells are limited by the width of the floor."""
    shells = sorted((p for p in procs if p.name in SHELLS and not p.zombie and p.uid == uid and p.key not in pinned),
                    key=lambda p: (p.key not in shown, -p.start))
    left = {p.key for p in shells[max(0, floor):]}
    kept = {p.key: p for p in procs if p.key not in left}
    work = lambda p: f"{p.title} {crew.get(p.pid, 0)}"
    works = Counter(work(p) for p in kept.values() if p.name not in SHELLS)
    if len(kept) <= cap and len(works) <= max(3, cap // 2) and max(works.values(), default=0) <= MATES + 1:
        return list(kept.values())
    return [kept[p.key] for p in choose([replace(p, app=work(p)) for p in kept.values()], cap, uid, shown, pinned, now, MATES)]      # One school per kind of work


def choose(procs: list[Proc], cap: int, uid: int, shown: set, pinned: set, now: float, most: int = 0) -> list[Proc]:
    """Chooses what goes into the aquarium. Ones already shown get a slight preference, so they don't keep coming and going."""
    def weight(p: Proc) -> float:
        w = p.mb + 3 * p.cpu + 1
        if p.uid == uid and not p.system and now - p.start < 15:
            w += 60                                            # Show the newborn
        if p.online or p.digging or p.shiny or MIC in p.holds or SOUND in p.holds or p.agent:       # With two AIs in one folder, both should be there to click
            w += 120
        return w * (1.35 if p.key in shown else 1)

    picked: dict[tuple, Proc] = {p.key: p for p in procs if p.key in pinned}
    zombies = sorted((p for p in procs if p.zombie), key=lambda p: p.pid)[:2]
    shells = sorted((p for p in procs if p.name in SHELLS and not p.zombie and p.uid == uid),
                    key=lambda p: (p.key not in shown, -p.start))
    room = max(1, min(4, cap // 8))
    lost = [p for p in shells if p.alone][:max(1, room // 2)]              # Even with many abandoned shells, only half
    snails = lost + [p for p in shells if not p.alone][:room - len(lost)]
    alone = sorted((p for p in procs if p.alone and p.uid == uid and not p.system and p.name not in SHELLS),
                   key=lambda p: (p.key not in shown, -weight(p)))[:max(1, cap // 6)]
    for p in zombies + snails + alone:
        picked[p.key] = p

    schools: dict[tuple, list[Proc]] = {}
    for p in procs:
        if not p.zombie and p.name not in SHELLS:
            schools.setdefault((p.school, p.uid == uid and not p.system), []).append(p)
    order = sorted(schools.items(), key=lambda kv: -sum(map(weight, kv[1])) - 500 * any(p.agent or p.database for p in kv[1]))        # An AI shouldn't lose its place to every app that starts, and a database is too light to get one
    jelly_left, apps_left, rest = max(1, cap // 8), max(3, int(cap * 0.5) - len(alone) - len(zombies)), []
    for (_app, mine), members in order:
        if apps_left == 0 or len(picked) >= cap:
            break
        if not mine:
            if jelly_left == 0:
                continue
            jelly_left -= 1
        boss = leader_of(members)
        apps_left -= boss.key not in picked
        picked[boss.key] = boss
        if mine:
            mates = sorted((p for p in members if p.key != boss.key), key=lambda p: -weight(p))
            rest += mates[:most or max(1, min(MATES, cap // 4))]                # Any more won't fit in one zone
    for p in sorted(rest, key=lambda p: -weight(p)):
        if len(picked) >= cap:
            break
        picked[p.key] = p
    return list(picked.values())
