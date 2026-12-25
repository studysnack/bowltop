"""Reading processes on Linux. It runs no other program and reads only /proc. This covers WSL too."""
from __future__ import annotations

import os
import re
import shlex
import time
from dataclasses import replace

from .lang import tr
from .procs import Pace, Proc, clean, mark_orphans, names
from .unix import UnixSource

HERTZ, PAGE = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE")
KERNEL = 0x00200000            # Work the kernel runs for itself. There are hundreds, so they stay out of the aquarium
GENTLE = 10                    # From this nice value on, it counts as pushed to the background
INITS = {"systemd", "init"}    # What adopts processes that lost their parent
# Killing these cuts off the screen, sound or login. Never touched, even when they belong to the user
DESKTOP = {"gnome-shell", "gnome-session", "gnome-session-binary", "gnome-session-b", "mutter", "kwin_x11", "kwin_wayland", "plasmashell", "ksmserver", "startplasma-x11", "startplasma-wayland",
           "xfce4-session", "xfwm4", "cinnamon", "cinnamon-session", "mate-session", "marco", "lxsession", "lxqt-session", "sway", "Hyprland", "i3", "openbox", "weston", "niri", "river", "labwc",
           "Xorg", "Xwayland", "X", "dbus-daemon", "dbus-broker", "dbus-broker-launch", "pipewire", "pipewire-pulse", "wireplumber", "pulseaudio", "gnome-keyring-daemon", "ibus-daemon", "fcitx5"}


def slurp(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def links(folder: str) -> list[str]:
    """Where the links in a folder point. Skips the ones closed while reading."""
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        try:
            out.append(os.readlink(f"{folder}/{name}"))
        except OSError:
            continue
    return out


def born() -> float:
    """When the computer was started. Process start times count from here."""
    return float(re.search(rb"^btime (\d+)", slurp("/proc/stat"), re.M)[1])


def parse_stat(line: bytes) -> tuple[str, list[bytes]]:
    """(name, everything from the third field on) of /proc/PID/stat. Names can hold parentheses and spaces, so cut at the last parenthesis."""
    head, _, rest = line.rpartition(b")")
    return head.partition(b"(")[2].decode("utf-8", "replace"), rest.split()


def call(comm: str, path: str) -> tuple[str, str]:
    """(process name, app name). Uses the executable's name when known. comm is cut off at 15 characters."""
    base = path.rsplit("/", 1)[-1]
    if not base or base in ("busybox", "toybox", "coreutils") or base[0].isdigit():       # Binaries that act as many commands, and names like versions/2.0.1
        return names(comm)
    return names(path)


def parse_listen(table: str, uid: int) -> dict[str, int]:
    """Only the listening sockets in /proc/net/tcp: {inode: port}. 0A is LISTEN."""
    rows = (line.split() for line in table.splitlines()[1:])
    return {r[9]: int(r[1].rsplit(":", 1)[1], 16) for r in rows if len(r) > 9 and r[3] == "0A" and (int(r[7]) == uid or uid == 0)}


def cared(group: str, pid: int) -> bool:
    """Whether systemd looks after it, judging by its cgroup. Apps started from the desktop have systemd as their parent too, so an app's main process is excluded here."""
    unit = group.rstrip("/").rsplit("/", 1)[-1]
    if unit.endswith(".service"):
        return True
    app = re.search(r"-(\d+)\.scope$", unit)
    return unit.startswith("snap.") or bool(app and unit.startswith("app-") and int(app[1]) == pid)


def parse_strain(text: str) -> int:
    """/proc/pressure/memory, as 0-2 from the time spent stalled waiting for memory (% of the last 10 seconds)."""
    some, full = (float(m[1]) if (m := re.search(rf"^{kind} avg10=([\d.]+)", text, re.M)) else 0.0 for kind in ("some", "full"))
    return 2 if full >= 10 else 1 if some >= 10 else 0


class LinuxSource(UnixSource):
    def __init__(self) -> None:
        super().__init__()
        self.boot = born()
        self.pace, self.digs = Pace(), Pace()
        self.paths: dict[tuple, str] = {}                      # (PID, start time, name) → executable
        self.nices: dict[tuple, int] = {}                      # The original nice of what we slowed down

    def read(self) -> list[Proc]:
        procs, now, cores = self.again(), time.time(), os.cpu_count() or 1
        rates = self.pace({p.key: (p.used,) for p in procs})
        first = lambda p: min(cores, p.used / max(0.5, now - p.start))        # For something new, the average since it was born
        return [replace(p, cpu=100 * (rates[p.key][0] if p.key in rates else first(p))) for p in procs]

    def again(self) -> list[Proc]:
        out, paths = [], {}
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                comm, f = parse_stat(slurp(f"/proc/{pid}/stat"))
                uid = os.stat(f"/proc/{pid}").st_uid
                if int(f[6]) & KERNEL or f[0] in b"Xx":
                    continue
                whole, shared = map(int, slurp(f"/proc/{pid}/statm").split()[1:3])
            except (OSError, ValueError, IndexError):
                continue                                       # It ended while we were reading
            start = round(self.boot + int(f[19]) / HERTZ, 2)
            at = pid, start, comm
            path = self.paths.get(at)
            if path is None:
                try:
                    path = clean(re.sub(r" \(deleted\)$", "", os.readlink(f"/proc/{pid}/exe")))
                except OSError:
                    path = ""                                  # Someone else's, or a zombie
            paths[at] = path
            name, app = call(clean(comm), path)
            out.append(Proc(int(pid), int(f[1]), uid, max(0, whole - shared) * PAGE // 1024, 0.0, f[0].decode() + "s" * (f[3] == pid.encode()), start,
                            path or name, name, app, int(f[2]), slow=int(f[16]) >= GENTLE, tty="" if f[4] == b"0" else f[4].decode(),
                            used=(int(f[11]) + int(f[12])) / HERTZ, core=name in DESKTOP))
        self.paths = paths
        return out

    def mark(self, procs: list[Proc]) -> list[Proc]:
        homes = frozenset(p.pid for p in procs if p.name in INITS and (p.pid == 1 or p.uid == self.uid))        # The user's own systemd adopts orphans too
        looked = set()
        for p in procs:
            if p.ppid in homes and p.uid == self.uid:
                try:
                    lines = slurp(f"/proc/{p.pid}/cgroup").decode("utf-8", "replace").splitlines()
                except OSError:
                    continue
                if any(cared(line.split(":", 2)[2], p.pid) for line in lines if line.split(":", 2)[1] in ("", "name=systemd")):
                    looked.add(p.pid)
        return mark_orphans(procs, looked, self.uid, homes)

    def argv(self, pid: int) -> list[str]:
        try:
            text = slurp(f"/proc/{pid}/cmdline").decode("utf-8", "replace").rstrip("\0")
        except OSError:
            return []
        return text.split("\0") if text else []

    def spoken(self, new: dict[int, tuple]) -> dict[int, str]:
        out = {}
        for pid in new:
            parts = self.argv(pid)
            out[pid] = shlex.join(parts) if len(parts) > 1 else "".join(parts)        # A single word is often a title the program wrote over itself
        return out

    def words(self, args: str) -> list[str]:
        try:
            return shlex.split(args)
        except ValueError:                                     # It was so long that it got cut inside quotes
            return args.split()

    def extras(self, procs: list[Proc]) -> None:
        now = time.monotonic()
        if now < self.ports_at:
            return
        self.ports_at = now + 6
        waiting: dict[str, int] = {}
        for kind in ("tcp", "tcp6"):
            try:
                waiting.update(parse_listen(slurp(f"/proc/net/{kind}").decode(), self.uid))
            except OSError:
                pass
        found: dict[int, set] = {}
        for p in procs if waiting else ():
            if p.uid != self.uid or p.zombie:
                continue
            for link in links(f"/proc/{p.pid}/fd"):
                if link.startswith("socket:[") and link[8:-1] in waiting:
                    found.setdefault(p.pid, set()).add(waiting[link[8:-1]])
        self.ports = {pid: tuple(sorted(ports)) for pid, ports in found.items()}

    def inside(self, procs: list[Proc]) -> dict[tuple, tuple]:
        """Disk use is visible only for the user's own processes. Power can't be known at all."""
        totals = {}
        for p in procs:
            if p.uid == self.uid and not p.zombie:
                try:
                    io = dict(line.split(b": ") for line in slurp(f"/proc/{p.pid}/io").splitlines())
                    totals[p.key] = int(io[b"read_bytes"]), int(io[b"write_bytes"])
                except (OSError, ValueError, KeyError):
                    continue
        rates = self.digs(totals)
        return {p.key: (p.rss, rates.get(p.key, (0.0, 0.0)), 0.0, p.used) for p in procs}

    def memory(self) -> tuple[int, int]:
        try:
            info = {k: int(v) * 1024 for k, v in re.findall(r"^(\w+):\s+(\d+)", slurp("/proc/meminfo").decode(), re.M)}
            return info["MemTotal"] - info["MemAvailable"], info["MemTotal"]
        except (OSError, KeyError):
            return 0, 0

    def pressure(self) -> int:
        try:
            return parse_strain(slurp("/proc/pressure/memory").decode())
        except OSError:                                        # An old kernel, or it is turned off
            return 0

    def folder_at(self, pid: int) -> str:
        try:
            return clean(os.readlink(f"/proc/{pid}/cwd"))
        except OSError:
            return ""

    def sticky(self, proc: Proc) -> bool:
        """Anyone can raise nice, but lowering it usually needs admin rights. In a container even root may lack that right (CAP_SYS_NICE)."""
        import resource
        able = re.search(rb"^CapEff:\s*(\w+)", slurp("/proc/self/status"), re.M)
        limit = resource.getrlimit(resource.RLIMIT_NICE)[0]
        return not (able and int(able[1], 16) >> 23 & 1 or limit >= 20 or limit == resource.RLIM_INFINITY)

    def slow(self, proc: Proc, on: bool) -> str | None:
        """Raises nice to 19 or puts it back. Linux keeps it per thread, so go one by one."""
        base = self.nices.get(proc.key, 0)                     # Where children born while it was slow go back to

        def move(now: Proc) -> None:
            home = self.nices.get(now.key)
            for tid in map(int, os.listdir(f"/proc/{now.pid}/task")):
                try:
                    was = os.getpriority(os.PRIO_PROCESS, tid)
                    if on and tid == now.pid:
                        self.nices.setdefault(now.key, was)
                    os.setpriority(os.PRIO_PROCESS, tid, max(was, 19) if on else min(was, home) if home is not None else base if was >= GENTLE else was)
                except ProcessLookupError:                     # Short-lived threads can end in the meantime
                    if tid == now.pid:
                        raise
            if not on:
                self.nices.pop(now.key, None)
        problem = self._each(self.kin(proc), move)[proc.key]
        if problem and not on:
            return tr("되돌리려면 관리자 권한이 필요해요: ", "Undoing this needs admin rights: ") + self.undo(proc, "slow")
        return problem

    def undo(self, proc: Proc, what: str) -> str:
        if what == "freeze":
            return f"kill -CONT {proc.pid}"
        base, homes = self.nices.get(proc.key, 0), {}
        for p in self.slowed_kin(proc):
            homes.setdefault(self.nices.get(p.key, base), []).append(f"$(ls /proc/{p.pid}/task)")        # renice -p changes only one thread, so name them all
        return "; ".join(f"sudo renice -n {nice} -p {' '.join(tasks)}" for nice, tasks in homes.items())
