"""Reading processes on Linux. It reads /proc, asks the kernel about connections, and runs no other program but pactl, for sound. This covers WSL too."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import socket
import struct
import subprocess
import time
from dataclasses import replace

from .lang import tr
from .procs import MIC, SOUND, Pace, Proc, clean, mark_orphans, names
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


def parse_flows(data: bytes, uid: int) -> tuple[dict[int, tuple], bool]:
    """({inode: (bytes received, bytes sent)}, whether that was all) from one answer of the kernel (inet_diag_msg, then tcp_info). Leaves out what stays inside this computer."""
    out, at = {}, 0
    while at + 16 <= len(data):
        size, kind = struct.unpack_from("=IH", data, at)
        if kind == 3 or size < 16:                             # NLMSG_DONE
            return out, True
        if kind == 2:                                          # NLMSG_ERROR
            raise OSError("sock_diag")
        there = data[at + 40:at + 56]                          # The address at the other end
        near = there[0] == 127 if data[at + 16] == socket.AF_INET else there == bytes(15) + b"\1" or there[:13] == bytes(10) + b"\xff\xff\x7f"
        owner, inode = struct.unpack_from("=II", data, at + 80)
        part = at + 88
        while part + 4 <= at + size and inode and owner == uid and not near:
            room, what = struct.unpack_from("=HH", data, part)
            if what == 2 and room >= 140:                      # INET_DIAG_INFO. Kernels before 4.2 don't count bytes and answer with less
                sent, got = struct.unpack_from("=QQ", data, part + 124)
                out[inode] = got, sent
            if room < 4:
                break
            part += room + 3 & ~3
        at += size + 3 & ~3
    return out, False


def flows(uid: int) -> dict[int, tuple]:
    """How much each of the user's TCP connections has carried so far. No admin rights needed. There is no such count for UDP."""
    out = {}
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 4) as s:        # NETLINK_SOCK_DIAG
        s.settimeout(1)
        for family in (socket.AF_INET, socket.AF_INET6):
            ask = struct.pack("=BBBBI", family, 6, 2, 0, 0xFFF & ~(1 << 10)) + bytes(48)       # TCP, with tcp_info, in every state but LISTEN
            s.send(struct.pack("=IHHII", 16 + len(ask), 20, 0x301, 1, 0) + ask)
            done = False
            while not done:
                found, done = parse_flows(s.recv(1 << 18), uid)
                out.update(found)
    return out


def parse_streams(text: str) -> list[tuple[int, str, str]]:
    """[(PID, program, which source it records from)] of what is really running in pactl list sink-inputs or source-outputs."""
    out = []
    for block in re.split(r"^(?=\S)", text, flags=re.M):
        told = lambda key: m[1] if (m := re.search(rf"^\s+{key}(?:: | = )\"?([^\"\n]*)", block, re.M)) else ""
        pid = told(r"application\.process\.id")
        if pid.isdigit() and told("Corked") != "yes" and told("Mute") != "yes":
            out.append((int(pid), told(r"application\.process\.binary"), told("Source")))
    return out


def speaker(pid: int, program: str, procs: list[Proc]) -> int:
    """Which of these processes it is. An app in a sandbox (Flatpak) gives a number that only holds inside it, so the name has to match too. 0 if none does."""
    base = lambda p: p.path.rsplit("/", 1)[-1]
    same = [p for p in procs if not program or program in (p.name, base(p)) or base(p).startswith(program)]
    return pid if any(p.pid == pid for p in same) else min(same, key=lambda p: (p.start, p.pid)).pid if same and program else 0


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
        self.flowed: dict[int, tuple] | None = None            # What each connection had carried last time. None before the first look
        self.flowed_at = self.holds_at = float("-inf")
        self.sockets: dict[int, int] = {}                      # Whose connection it is: {inode: PID}
        self.metered = False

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

    def watch_net(self) -> None:
        self.metered = True

    def extras(self, procs: list[Proc]) -> None:
        mine = [p for p in procs if p.uid == self.uid and not p.zombie]
        self._read_ports(mine)
        self._read_net(mine)
        self._read_holds(mine)

    def _read_net(self, mine: list[Proc]) -> None:
        now, before = time.monotonic(), self.flowed
        if not self.metered or now - self.flowed_at < 1:
            return
        try:
            self.flowed = flows(self.uid)
        except (OSError, AttributeError, struct.error):        # An old kernel, or a sandbox that doesn't let us ask
            self.metered, self.rates = False, {}
            return
        gap, self.flowed_at = now - self.flowed_at, now
        if before is None:
            return
        moved = {}
        for inode, (got, sent) in self.flowed.items():
            was = before.get(inode, (0, 0))                    # A connection made since then has carried all of it since then
            was = was if was[0] <= got and was[1] <= sent else (0, 0)       # The number went to another connection
            if (got, sent) != was:
                moved[inode] = (got - was[0]) / gap, (sent - was[1]) / gap
        self.sockets = {inode: pid for inode, pid in self.sockets.items() if inode in self.flowed}
        if moved.keys() - self.sockets.keys():                 # Looking through every open file is the slow part, so only for connections not seen before
            for p in mine:
                for link in links(f"/proc/{p.pid}/fd"):
                    if link.startswith("socket:[") and int(link[8:-1]) in self.flowed:
                        self.sockets.setdefault(int(link[8:-1]), p.pid)
        rates: dict[int, tuple] = {}
        for inode, (got, sent) in moved.items():
            pid = self.sockets.get(inode, 0)
            down, up = rates.get(pid, (0.0, 0.0))
            rates[pid] = down + got, up + sent
        self.rates = rates

    def _read_holds(self, mine: list[Proc]) -> None:
        """Who plays sound or listens to the mic. PipeWire answers pactl just as PulseAudio does."""
        now = time.monotonic()
        if now < self.holds_at:
            return
        self.holds_at, self.holds = now + 4, {}
        home = os.environ.get("PULSE_SERVER") or f"{os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{self.uid}'}/pulse/native"
        if home.startswith("/") and not os.path.exists(home) or not shutil.which("pactl"):
            self.holds_at = now + 60
            return
        env = {**os.environ, "LC_ALL": "C", "PULSE_SERVER": home if ":" in home or not home.startswith("/") else f"unix:{home}"}        # With the place given, pactl never starts a sound server by itself
        ask = lambda *what: subprocess.run(["pactl", "list", *what], capture_output=True, stdin=subprocess.DEVNULL, timeout=2, env=env, check=True).stdout.decode("utf-8", "replace")
        try:
            playing, recording = parse_streams(ask("sink-inputs")), parse_streams(ask("source-outputs"))
            loops = {line.split("\t")[0] for line in ask("short", "sources").splitlines() if ".monitor\t" in line} if recording else set()        # Records what the speakers play, not the mic
        except (OSError, subprocess.SubprocessError):
            self.holds_at = now + 60
            return
        found: dict[int, tuple] = {}
        for hold, streams in ((MIC, [s for s in recording if s[2] not in loops]), (SOUND, playing)):
            for pid in {speaker(pid, program, mine) for pid, program, _ in streams} - {0}:
                found[pid] = *found.get(pid, ()), hold
        self.holds = found

    def _read_ports(self, mine: list[Proc]) -> None:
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
        for p in mine if waiting else ():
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
