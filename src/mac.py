"""Reading processes on macOS. Asks ps, lsof, pmset, ioreg, nettop and system functions."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import threading
import time
from functools import lru_cache

from .lang import tr
from .procs import AWAKE, MIC, RUNNERS, SOUND, Proc, apart, clean, mark_orphans, names, phrase
from .unix import UnixSource

GAP = 3                        # How long network use is measured over (seconds)

LINE = re.compile(r"\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+([\d.,]+)\s+(-?\d+)\s+(\S+)\s+(\S+)\s+"
                  r"(\w{3}\s+\w{3}\s+\d+\s+[\d:]+\s+\d{4})\s+(.*)")
_start_cache: dict[str, float] = {}


def parse_ps(output: str) -> list[Proc]:
    procs = []
    for line in output.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        pid, ppid, pgid, uid, rss, cpu, pri, tty, stat, started, comm = m.groups()
        born = _start_cache.get(started)
        if born is None:
            if len(_start_cache) > 20000:
                _start_cache.clear()
            born = _start_cache[started] = time.mktime(time.strptime(" ".join(started.split()), "%a %b %d %H:%M:%S %Y"))
        path = clean(comm.strip())
        name, app = names(path)
        procs.append(Proc(int(pid), int(ppid), int(uid), int(rss), float(cpu.replace(",", ".")),
                          stat, born, path, name, app, int(pgid), slow=int(pri) <= 4, tty=tty.strip("?-")))
    return procs


def managed() -> set[int] | None:
    """PIDs launchd looks after. Healthy apps have PID 1 as their parent too, so this is how orphans are told apart."""
    try:
        out = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return {int(pid) for pid in re.findall(r"^(\d+)\t", out.stdout, re.M)} or None


def run_ps(*select: str) -> list[Proc]:
    # Ask for the terminal with tdev, not tty. macOS ps takes twice as long when it looks up terminal names. A number will do
    env = {k: v for k, v in os.environ.items() if k != "LC_ALL"}
    env.update(LC_TIME="C", LC_NUMERIC="C", LC_CTYPE="UTF-8")
    out = subprocess.run(["ps", *(select or ("-axww",)), "-o",
                          "pid=,ppid=,pgid=,uid=,rss=,pcpu=,pri=,tdev=,stat=,lstart=,comm="],
                         capture_output=True, env=env, timeout=20, stdin=subprocess.DEVNULL)
    if out.returncode or not out.stdout:                        # An empty list would look as if everything had ended
        raise OSError("ps failed")
    return parse_ps(out.stdout.decode("utf-8", "replace"))


def parse_ports(output: str) -> dict[int, tuple]:
    """The output of lsof -F pn: {PID: (port, ...)}"""
    found: dict[int, set] = {}
    pid = 0
    for line in output.splitlines():
        if line[:1] == "p" and line[1:].isdigit():
            pid = int(line[1:])
        elif line[:1] == "n" and line.rsplit(":", 1)[-1].isdigit():
            found.setdefault(pid, set()).add(int(line.rsplit(":", 1)[-1]))
    return {pid: tuple(sorted(ports)) for pid, ports in found.items()}


def parse_holds(output: str) -> dict[int, tuple]:
    """{PID: (what it holds, ...)} from pmset -g assertions. Something held on another's behalf is put on the one that asked."""
    found: dict[int, set] = {}
    who, name, kind = 0, "", ""
    for line in output.splitlines():
        head = re.match(r"\s+pid (\d+)\((.*?)\): \[\w+\] [\d:]+ (\w+) named: (.*)", line)
        if head:
            who, name, kind, about = int(head[1]), head[2], head[3], head[4]
            if re.match(r"(Prevent|No)\w*Sleep", kind) and name not in ("powerd", "coreaudiod"):
                found.setdefault(who, set()).add(AWAKE)
        elif not line.startswith("\t"):
            who = 0
        elif who and (told := re.search(r"on behalf of '.*' \(pid (\d+)\)", line)):        # What caffeinate holds for someone else
            if AWAKE in found.get(who, ()):
                found.setdefault(int(told[1]), set()).add(AWAKE)
        elif who and name == "coreaudiod" and (told := re.search(r"Created for PID: (\d+)", line)):
            who = int(told[1])
        elif who and name == "coreaudiod" and "Resources:" in line:
            if "audio-out " in line:
                found.setdefault(who, set()).add(SOUND)
            if "audio-in " in line and "AudioTap" not in about:                          # Screen recording tapping the sound is not the microphone
                found.setdefault(who, set()).add(MIC)
    return {pid: tuple(sorted(kinds)) for pid, kinds in found.items()}


def parse_gpu(output: str) -> dict[int, int]:
    """{PID: time spent on the graphics chip since launch (ns)} from ioreg. One program appears several times."""
    found: dict[int, int] = {}
    for block in output.split("+-o ")[1:]:
        who = re.search(r'"IOUserClientCreator" = "pid (\d+),', block)
        if who:
            found[int(who[1])] = found.get(int(who[1]), 0) + sum(map(int, re.findall(r'"accumulatedGPUTime"=(\d+)', block)))
    return found


def parse_mood(heat: str, power: str) -> tuple[int, bool]:
    """(how hot it is, whether in low power mode)"""
    level = re.search(r"thermalpressurelevel\s+(\d+)", heat)
    return min(4, int(level[1])) if level else 0, bool(re.search(r"^\s*lowpowermode\s+1\s*$", power, re.M))


class Insides:
    """What ps doesn't know: memory including compressed and swapped-out parts, disk reads and writes, power used. Visible only for the user's own processes."""

    def __init__(self) -> None:
        self.ask = getattr(ctypes.CDLL(None), "proc_pid_rusage", None)
        self.buf = (ctypes.c_uint64 * 80)()                    # struct rusage_info_v6. The first two slots are a UUID
        self.kind = 6 if self.ask and not self.ask(os.getpid(), 6, ctypes.byref(self.buf)) else 4      # Older macOS doesn't know about power
        self.past: dict[tuple, tuple] = {}
        self.at = time.monotonic()
        self.tick = 1e-9                                       # The unit of CPU time (seconds). On Apple chips it isn't 1 ns
        if self.ask:
            base = (ctypes.c_uint32 * 2)()
            if not ctypes.CDLL(None).mach_timebase_info(ctypes.byref(base)) and base[1]:
                self.tick = base[0] / base[1] / 1e9

    def read(self, procs: list[Proc]) -> dict[tuple, tuple]:
        """{process: (memory in KB, (read rate, write rate), power, CPU time used)}"""
        if not self.ask:
            return {}
        now, out, past = time.monotonic(), {}, {}
        gap = max(0.5, now - self.at)
        for p in procs:
            if self.ask(p.pid, self.kind, ctypes.byref(self.buf)):
                continue
            total = self.buf[18], self.buf[19], self.buf[42] if self.kind == 6 else 0        # Power adds up in nJ
            old = self.past.get(p.key, total)                  # Something new is counted from the next time on
            past[p.key] = total
            read, wrote, energy = (max(0, b - a) / gap for a, b in zip(old, total))
            out[p.key] = self.buf[9] // 1024, (read, wrote), energy / 1e9, (self.buf[2] + self.buf[3]) * self.tick
        self.past, self.at = past, now
        return out


def folder_of(pid: int) -> str:
    """The folder the program is in. Empty if unknown."""
    try:
        buf = ctypes.create_string_buffer(2352)                # struct proc_vnodepathinfo
        got = ctypes.CDLL(None).proc_pidinfo(pid, 9, ctypes.c_uint64(0), buf, 2352)
    except (OSError, AttributeError):
        return ""
    return clean(buf.raw[152:152 + 1024].split(b"\0")[0].decode("utf-8", "replace")) if got == 2352 else ""


@lru_cache(maxsize=1)
def _host() -> int:
    """This computer, as the kernel names it. Asked once, because every answer would have to be given back."""
    return ctypes.CDLL(None).mach_host_self()


def memory() -> tuple[int, int]:
    """(used, total) in bytes. 0 if unknown."""
    try:
        total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        lib, said, count = ctypes.CDLL(None), (ctypes.c_uint32 * 38)(), ctypes.c_uint32(38)       # struct vm_statistics64, the numbers vm_stat prints
        page = ctypes.c_size_t.in_dll(lib, "vm_kernel_page_size").value                           # Not SC_PAGE_SIZE: under Rosetta that one is smaller
        if lib.host_statistics64(_host(), 4, said, ctypes.byref(count)):
            return 0, 0
        wired, purgeable, compressor, anonymous = said[3], said[22], said[32], said[35]
        return min(total, max(0, (anonymous - purgeable + wired + compressor) * page)), total
    except (OSError, AttributeError, ValueError):
        return 0, 0


def pressure() -> int:
    """How tight memory is: 0 fine, 1 tight, 2 very short. macOS grades this itself."""
    level, size = ctypes.c_int(0), ctypes.c_size_t(4)
    try:
        failed = ctypes.CDLL(None).sysctlbyname(b"kern.memorystatus_vm_pressure_level", ctypes.byref(level), ctypes.byref(size), None, 0)
    except (OSError, AttributeError):
        return 0
    return 0 if failed else {2: 1, 4: 2}.get(level.value, 0)


def parse_net(output: str) -> dict[int, tuple]:
    """{PID: (receive rate, send rate)} from the totals nettop printed twice, GAP seconds apart. Each line looks like `name.PID,in,out,`."""
    looks: list[dict] = []
    for line in output.splitlines():
        parts = line.rsplit(",", 3)
        pid = parts[0].rpartition(".")[2]
        if parts[0] == "":                                     # Start counting again at every header line
            looks.append({})
        elif looks and len(parts) == 4 and pid.isdigit() and parts[1].isdigit() and parts[2].isdigit():
            looks[-1][int(pid)] = int(parts[1]), int(parts[2])
    if len(looks) < 2:
        return {}
    return {pid: tuple(max(0, b - a) / GAP for a, b in zip(looks[0][pid], now)) for pid, now in looks[1].items() if pid in looks[0]}


class NetMeter:
    """How much each program uses the network. nettop takes 5 seconds to answer, so it runs in the background and we only check whether it is done."""

    CALL = ["nettop", "-P", "-L", "2", "-s", str(GAP), "-x", "-t", "external", "-J", "bytes_in,bytes_out"]

    def __init__(self) -> None:
        self.job: subprocess.Popen | None = None
        self.rates: dict[int, tuple] = {}
        self.broken = False
        self.lock = threading.Lock()                           # bowltop may stop it while it is being read in the background

    def read(self) -> None:
        with self.lock:
            if not self.broken:
                self._read()

    def _read(self) -> None:
        if self.job:
            if self.job.poll() is None:
                return
            with self.job.stdin, self.job.stdout as out:
                self.rates = parse_net(out.read().decode("utf-8", "replace"))
            self.broken = bool(self.job.returncode)
            self.job = None
        try:                                                   # With /dev/null as input, nettop spins and eats a whole CPU
            self.job = None if self.broken else subprocess.Popen(self.CALL, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                                 stderr=subprocess.DEVNULL)
        except OSError:
            self.broken = True

    def stop(self) -> None:
        with self.lock:
            self.broken = True                                 # Reading again must not start another
            if self.job:
                self.job.kill()
                self.job.wait()
                self.job.stdin.close()
                self.job.stdout.close()


class MacSource(UnixSource):
    def __init__(self) -> None:
        super().__init__()
        self.holds_at = self.gpu_at = self.mood_at = float("-inf")
        self.insides = Insides()
        self.gpu_past: tuple[float, dict[int, int]] = 0.0, {}
        self.meter: NetMeter | None = None                     # Attached only when the aquarium stays open
        self.cared: set[int] | None = None                     # The last answer of managed(), about whom, and when to ask again
        self.cared_for: set = set()
        self.cared_at = float("-inf")

    def read(self) -> list[Proc]:
        return run_ps()

    def mark(self, procs: list[Proc]) -> list[Proc]:
        """Asks launchd again only when it has a child we haven't asked about, or after 30 seconds."""
        now, children = time.monotonic(), {p.key for p in procs if p.ppid == 1 and p.uid == self.uid}
        if self.cared is None or now >= self.cared_at or not children <= self.cared_for:
            self.cared, self.cared_for, self.cared_at = managed(), children, now + 30
        return mark_orphans(procs, self.cared, self.uid)

    def extras(self, procs: list[Proc]) -> None:
        self._read_ports()
        self._read_holds()
        self._read_gpu()
        self._read_mood()
        if self.meter:
            self.meter.read()
            self.rates = self.meter.rates

    def inside(self, procs: list[Proc]) -> dict[tuple, tuple]:
        return self.insides.read(procs)

    def memory(self) -> tuple[int, int]:
        return memory()

    def pressure(self) -> int:
        return pressure()

    def folder_at(self, pid: int) -> str:
        return folder_of(pid)

    def watch_net(self) -> None:
        self.meter = NetMeter()

    def close(self) -> None:
        if self.meter:
            self.meter.stop()

    def spoken(self, new: dict[int, tuple]) -> dict[int, str]:
        which = ["-ax"] if len(new) > 200 else ["-p", ",".join(map(str, new))]
        try:
            out = subprocess.run(["ps", "-ww", *which, "-o", "pid=,args="], capture_output=True, env={**os.environ, "LC_ALL": "en_US.UTF-8"}, timeout=10,
                                 stdin=subprocess.DEVNULL).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError):
            return {}                                          # Read it again next time
        lines = (line.strip().partition(" ") for line in out.splitlines())
        said = {int(pid): args for pid, _, args in lines if pid.isdigit()}
        for pid in said.keys() & new.keys():                   # ps puts only spaces between the words, so a script in a folder with spaces would lose its name
            if RUNNERS.match(new[pid][1].rsplit("/", 1)[-1].lstrip("-")) and (whole := phrase(self.argv(pid))):
                said[pid] = whole
        return said

    def words(self, args: str) -> list[str]:
        return apart(args)

    def argv(self, pid: int) -> list[str]:
        """ps joins the words with spaces, so ask the kernel instead (KERN_PROCARGS2). The order is count, executable, zeros, words, environment variables.
        The zeros only pad to 8 bytes. Skipping every zero would shift by one when the first word is empty, and bring along environment variables, which can hold secrets."""
        size = ctypes.c_size_t(os.sysconf("SC_ARG_MAX"))
        buf = ctypes.create_string_buffer(size.value)
        if ctypes.CDLL(None).sysctl((ctypes.c_int * 3)(1, 49, pid), 3, buf, ctypes.byref(size), None, ctypes.c_size_t(0)) or size.value < 4:
            return []
        said = buf.raw[:size.value]
        many, end = int.from_bytes(said[:4], "little", signed=True), said.find(b"\0", 4)
        if many <= 0 or end < 0:
            return []
        return [word.decode("utf-8", "replace") for word in said[4 + (end - 4) // 8 * 8 + 8:].split(b"\0")[:many]]

    @staticmethod
    def later(now: float, known: dict) -> tuple[float, dict]:
        """When to try again after something was missing or slow, and what to show until then. Only busy if it has just worked, so soon. Otherwise a long while, because asking costs something."""
        return now + (30 if known else 300), {}

    def _read_ports(self) -> None:
        now = time.monotonic()
        if now < self.ports_at:
            return
        self.ports_at = now + 6
        try:                                                   # -b: don't hang on a disconnected network drive
            out = subprocess.run(["lsof", "-b", "-w", "-nP", "-a", "-u", str(self.uid), "-iTCP", "-sTCP:LISTEN", "-F", "pn"],
                                 capture_output=True, timeout=4, stdin=subprocess.DEVNULL).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError):
            self.ports_at, self.ports = self.later(now, self.ports)
            return
        self.ports = parse_ports(out)

    def _read_holds(self) -> None:
        now = time.monotonic()
        if now < self.holds_at:
            return
        self.holds_at = now + 4
        try:
            out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, timeout=4, stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            self.holds_at, self.holds = self.later(now, self.holds)
            return
        self.holds = parse_holds(out.decode("utf-8", "replace"))

    def _read_mood(self) -> None:
        """Whether the Mac slowed itself down from heat, and whether it is in low power mode."""
        now = time.monotonic()
        if now < self.mood_at:
            return
        self.mood_at = now + 10
        said = []
        for command in (["notifyutil", "-g", "com.apple.system.thermalpressurelevel"], ["pmset", "-g"]):
            try:
                said.append(subprocess.run(command, capture_output=True, timeout=4, stdin=subprocess.DEVNULL).stdout.decode("utf-8", "replace"))
            except (OSError, subprocess.SubprocessError):
                said.append("")
        self.mood = parse_mood(*said)

    def owners(self, procs: list[Proc]) -> dict[int, int]:
        """Which app something started by launchd belongs to. Asks the same place Activity Monitor does."""
        ask = getattr(ctypes.CDLL(None), "responsibility_get_pid_responsible_for_pid", None)
        if ask is None:
            return {}
        found = {p.pid: ask(p.pid) for p in procs if p.ppid <= 1}
        return {pid: owner for pid, owner in found.items() if owner > 1 and owner != pid}

    def _read_gpu(self) -> None:
        """Only works on Apple chips."""
        now = time.monotonic()
        if now < self.gpu_at:
            return
        self.gpu_at = now + 5
        try:
            out = subprocess.run(["ioreg", "-r", "-c", "AGXDeviceUserClient", "-d1", "-w0"], capture_output=True, timeout=4, stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            out = b""
        total, (at, past) = parse_gpu(out.decode("utf-8", "replace")), self.gpu_past
        self.gpu = {pid: min(100.0, max(0, ns - past[pid]) / (now - at) / 1e7) for pid, ns in total.items() if pid in past}
        self.gpu_past = now, total
        if not total:
            self.gpu_at = now + 300

    def slow(self, proc: Proc, on: bool) -> str | None:
        """Pushes to the background or brings back, children included."""
        def move(now: Proc) -> None:
            if subprocess.run(["taskpolicy", "-b" if on else "-B", "-p", str(now.pid)], capture_output=True, timeout=5,
                              stdin=subprocess.DEVNULL).returncode:
                raise PermissionError
        problem = self._with_kin(proc, move, on)
        if problem or on:
            return problem
        time.sleep(0.05)                                      # -B doesn't bring back what macOS itself put in the background
        try:
            left = run_ps()
        except (OSError, subprocess.SubprocessError):
            return None
        return tr("macOS slowed this one down itself, so it can't be undone") if any(p.key == proc.key and p.slow for p in left) else None

    def undo(self, proc: Proc, what: str) -> str:
        if what == "freeze":
            return f"kill -CONT {proc.pid}"
        pids = [str(p.pid) for p in self.slowed_kin(proc)]             # taskpolicy takes one at a time
        return f"taskpolicy -B -p {pids[0]}" if len(pids) == 1 else f"echo {' '.join(pids)} | xargs -n1 taskpolicy -B -p"
