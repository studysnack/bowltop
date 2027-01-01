"""What Windows tells about the graphics chip, sound, power and sleep. Through PDH and COM, with only the standard library. Only who prevents sleep needs admin rights, once (--awake)."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import threading
import time
from ctypes import wintypes as w

from .procs import TASK, vigil

PTR, SIZE = ctypes.c_void_p, ctypes.c_size_t
RENDER, CAPTURE = 0, 1           # Speakers, microphones
ACTIVE = 1
LINGER = 5                       # Seconds a note stays after the last sound, so it doesn't blink between words


def engine_of(name: str) -> tuple[int, str]:
    """(PID, which engine of which chip) from names like pid_1234_luid_0x0_0xD3F5_phys_0_eng_3_engtype_3D. PID 0 if it isn't one."""
    found = re.match(r"pid_(\d+)_(luid_\w+?_phys_\d+_eng_\d+)", name)
    return (int(found[1]), found[2]) if found else (0, "")


def busiest(shares: list[tuple[str, float]]) -> dict[int, float]:
    """{PID: %}. The same engine is added up, then the busiest one counts, as in Task Manager. Drawing and playing a video at once is not twice the chip."""
    engines: dict[tuple, float] = {}
    for name, share in shares:
        at = engine_of(name)
        if at[0]:
            engines[at] = engines.get(at, 0.0) + share
    out: dict[int, float] = {}
    for (pid, _), share in engines.items():
        out[pid] = max(out.get(pid, 0.0), min(100.0, share))
    return out


class Value(ctypes.Structure):
    """PDH_FMT_COUNTERVALUE"""
    _fields_ = [("status", w.DWORD), ("value", ctypes.c_double)]


class Share(ctypes.Structure):
    """PDH_FMT_COUNTERVALUE_ITEM_W. Written flat it would be too short in 32-bit Python."""
    _fields_ = [("name", w.LPWSTR), ("said", Value)]


class Chip:
    """The "GPU Engine" counters, or others of the kind."""

    def __init__(self, what: str = r"\GPU Engine(*)\Utilization Percentage") -> None:
        self.pdh = pdh = ctypes.WinDLL("pdh")
        for call, takes in ((pdh.PdhOpenQueryW, (w.LPCWSTR, SIZE, PTR)), (pdh.PdhAddEnglishCounterW, (PTR, w.LPCWSTR, SIZE, PTR)), (pdh.PdhCollectQueryData, (PTR,)),
                            (pdh.PdhGetFormattedCounterArrayW, (PTR, w.DWORD, PTR, PTR, PTR)), (pdh.PdhCloseQuery, (PTR,))):
            call.argtypes, call.restype = takes, w.DWORD
        self.query, self.counter, self.lock = PTR(), PTR(), threading.Lock()        # bowltop may close it while it is being read in the background
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)):
            raise OSError("pdh")
        if pdh.PdhAddEnglishCounterW(self.query, what, 0, ctypes.byref(self.counter)):
            self.close()
            raise OSError("no such counter")

    def read(self) -> dict[int, float]:
        """How busy it was since the last read. Nothing the first time."""
        return busiest(self.rows())

    def rows(self) -> list[tuple[str, float]]:
        """[(name, value)], as they are."""
        with self.lock:
            return self._rows() if self.query else []

    def _rows(self) -> list[tuple[str, float]]:
        if self.pdh.PdhCollectQueryData(self.query):
            return []
        size, many = w.DWORD(0), w.DWORD(0)
        for _ in range(3):                                     # The list can grow between asking how long it is and getting it
            room = ctypes.create_string_buffer(size.value + 1)
            size.value = size.value and len(room)
            said = self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x8200, ctypes.byref(size), ctypes.byref(many), room if size.value else None)       # As double, and not cut at 100
            if said != 0x800007D2:                             # PDH_MORE_DATA
                break
        if said or not size.value:
            return []
        rows = ctypes.cast(room, ctypes.POINTER(Share))
        return [(rows[i].name, rows[i].said.value) for i in range(many.value) if rows[i].said.status in (0, 1) and rows[i].name]

    def close(self) -> None:
        with self.lock:
            if self.query:
                self.pdh.PdhCloseQuery(self.query)
                self.query = PTR()


class Meter:
    """How much power the processor draws (W), which it counts itself. Windows 11 passes it on. Nothing in a virtual machine, or where the chip doesn't tell."""

    def __init__(self) -> None:
        self.chip = Chip(r"\Energy Meter(*)\Power")

    def read(self) -> float:
        """The average since the last read. 0 if unknown."""
        return sum(much for name, much in self.chip.rows() if re.match(r"RAPL_Package\d+_PKG$", name, re.I)) / 1000       # In mW. The other rows are parts of it, or the memory

    def close(self) -> None:
        self.chip.close()


class Bill:
    """Splits the power of the processor among programs by CPU use. Windows tells nobody's own share, so this is a guess: some work draws half again as much as other work.
    A processor at rest draws power too, and that is nobody's. How much it is shows once the load has gone up and down a little. Until then nothing is said."""
    MOST, FEWEST = 150, 6            # How many past looks to learn from

    def __init__(self) -> None:
        self.past: list[tuple[float, float]] = []              # (CPU use of everyone in cores, W)
        self.known = 0.0, 0.0

    def __call__(self, drawn: float, loads: dict) -> dict:
        """{who: W} from {who: cores in use}."""
        load = sum(loads.values())
        if drawn <= 0:
            return {}
        self.past = [*self.past, (load, drawn)][-self.MOST:]
        each, rest = self.known = self.line() or self.known    # A long job keeps the load steady, and what was learned before still holds
        if not each or not load:
            return {}
        usual = each * load                                    # What such a load draws on average, and then what was really drawn now, unless that is far off. Never more than all of it: on battery the same load draws much less
        whole = min(drawn, max(usual * 0.6, min(usual * 1.6, drawn - rest)))
        return {who: whole * much / load for who, much in loads.items()}

    def line(self) -> tuple[float, float] | None:
        """(W for each core in use, W at rest). None while that can't be told."""
        many = len(self.past)
        if many < self.FEWEST:
            return None
        x, y = (sum(at[i] for at in self.past) / many for i in (0, 1))
        wide = sum((a - x) ** 2 for a, _ in self.past)
        both, tall = sum((a - x) * (b - y) for a, b in self.past), sum((b - y) ** 2 for _, b in self.past)
        if wide / many < 0.15 ** 2 or both <= 0 or both * both < 0.3 * wide * tall:        # It hardly changed, or not along with the load
            return None
        each = min(both / wide, y / x)                         # At rest it can't draw less than nothing
        return each, y - each * x


def system(name: str) -> str:
    """A program of Windows itself. By its name alone, one of the same name in the current folder would run."""
    said = ctypes.create_unicode_buffer(260)
    ctypes.WinDLL("kernel32").GetSystemDirectoryW(said, 260)
    return said.value + "\\" + name


def asleep() -> int:
    """What is being prevented right now: 1 sleep, 2 turning the screen off, 3 both. Anyone may ask this much, but not who does it."""
    call, out = ctypes.WinDLL("powrprof").CallNtPowerInformation, w.ULONG()
    call.argtypes, call.restype = (ctypes.c_int, PTR, w.ULONG, PTR, w.ULONG), ctypes.c_long
    return out.value & 3 if call(16, None, 0, ctypes.byref(out), 4) == 0 else 0


def askers(said: str) -> set[str]:
    """The programs in what powercfg /requests prints, as paths without the drive. Windows writes \\Device\\HarddiskVolume3 in its place."""
    return {found.replace("\\", "/").casefold() for found in re.findall(r"^\[[^\]]*\] \\Device\\[^\\\r\n]+(\\[^\r\n]+\.exe)[ \t\r]*$", said, re.M | re.I)}


class Vigil:
    """Who keeps the computer awake. Windows tells only administrators, so with --awake the user adds a task that runs powercfg /requests and nothing else. Here it is only started, and its answer read."""
    AGAIN = 20                       # Seconds between asking, and how old an answer may be at most is twice that

    def __init__(self) -> None:
        self.file = vigil()
        self.asked, self.state, self.job = float("-inf"), 0, None
        self.since = 0.0                                       # An answer from before this is about somebody who has let go since
        if not self.file.parent.is_dir():
            raise OSError("not turned on")

    def read(self) -> set[str]:
        state, now = asleep(), time.monotonic()
        if state and not self.state:
            self.since = time.time() - 0.1
        if not state:
            self.state = 0
            return set()
        if (state != self.state or now - self.asked > self.AGAIN) and (self.job is None or self.job.poll() is not None):
            self.asked, self.state = now, state
            self.job = subprocess.Popen([system("schtasks.exe"), "/run", "/tn", TASK], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)       # No window
        try:
            if self.file.stat().st_mtime < max(self.since, time.time() - self.AGAIN * 2 - 10):
                return set()
            with open(self.file, "rb") as f:
                return askers(f.read(1 << 18).decode("oem" if os.name == "nt" else "utf-8", "replace"))
        except OSError:                                        # Not written yet
            return set()


class Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> "Guid":
        raw = bytes.fromhex(text.replace("-", ""))
        return cls(int.from_bytes(raw[:4], "big"), int.from_bytes(raw[4:6], "big"), int.from_bytes(raw[6:8], "big"), (ctypes.c_ubyte * 8)(*raw[8:]))


ENUMERATOR, DEVICES = Guid.of("BCDE0395-E52F-467C-8E3D-C4579291692E"), Guid.of("A95664D2-9614-4F35-A746-DE8DB63617E6")
MANAGER, SESSION, METER = Guid.of("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), Guid.of("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), Guid.of("C02216F6-8C67-4B5B-9D00-D008E73E0064")


class Com:
    """One COM object. Calls its functions by their place in the table, and lets go of it at the end of a with."""

    def __init__(self, at: PTR) -> None:
        self.at = at

    def __enter__(self) -> "Com":
        return self

    def __exit__(self, *_exc) -> None:
        self.call(2)                                           # Release

    def call(self, place: int, *args: tuple) -> int:
        """args are (type, value) pairs."""
        table = ctypes.cast(self.at, ctypes.POINTER(ctypes.POINTER(PTR)))[0]
        return ctypes.WINFUNCTYPE(ctypes.c_long, PTR, *(kind for kind, _ in args))(table[place])(self.at, *(value for _, value in args))

    def get(self, place: int, *args: tuple) -> "Com":
        """Another object, which the function hands over in its last argument."""
        out = PTR()
        if self.call(place, *args, (PTR, ctypes.byref(out))) < 0 or not out:
            raise OSError("com")
        return Com(out)

    def number(self, place: int, kind=ctypes.c_int):
        out = kind()
        if self.call(place, (PTR, ctypes.byref(out))) < 0:
            raise OSError("com")
        return out.value


class Ears:
    """Who plays sound and who listens to the microphone, on every speaker and microphone there is."""

    def __init__(self) -> None:
        self.ole = ctypes.WinDLL("ole32")
        self.ole.CoInitializeEx.argtypes = PTR, w.DWORD
        self.ole.CoCreateInstance.argtypes = PTR, PTR, w.DWORD, PTR, PTR
        self.ole.CoInitializeEx.restype = self.ole.CoCreateInstance.restype = ctypes.c_long
        self.heard: dict[int, float] = {}                      # When each was last heard

    def read(self) -> tuple[set[int], set[int]]:
        """(PIDs that play sound, PIDs that use the microphone)"""
        self.ole.CoInitializeEx(None, 0)                       # Once for each thread that asks. Doing it again does no harm
        at = PTR()
        if self.ole.CoCreateInstance(ctypes.byref(ENUMERATOR), None, 23, ctypes.byref(DEVICES), ctypes.byref(at)) < 0 or not at:
            raise OSError("no sound service")
        listening = set()
        with Com(at) as all_:
            for flow in (RENDER, CAPTURE):
                for pid, level in self.sessions(all_, flow):
                    if flow == CAPTURE:                        # A quiet microphone is still on
                        listening.add(pid)
                    elif level > 0:                            # Some keep a silent stream open for good
                        self.heard[pid] = time.monotonic()
        return self.lately(time.monotonic()), listening

    def lately(self, now: float) -> set[int]:
        """Those heard in the last few seconds. Even if the stream has closed since, or a short chime would hardly show."""
        self.heard = {pid: then for pid, then in self.heard.items() if now - then < LINGER}
        return set(self.heard)

    def sessions(self, all_: Com, flow: int) -> list[tuple[int, float]]:
        """[(PID, how loud)] of the active ones."""
        out = []
        with all_.get(3, (ctypes.c_int, flow), (w.DWORD, 1)) as devices:                                      # EnumAudioEndpoints, only those plugged in
            for i in range(devices.number(3, w.UINT)):
                try:                                           # A device may be unplugged while we ask, or a program end. The rest still count
                    with devices.get(4, (w.UINT, i)) as device, \
                            device.get(3, (PTR, ctypes.byref(MANAGER)), (w.DWORD, 23), (PTR, None)) as manager, manager.get(5) as sessions:       # Activate, GetSessionEnumerator
                        for j in range(sessions.number(3)):
                            try:
                                with sessions.get(4, (ctypes.c_int, j)) as plain, plain.get(0, (PTR, ctypes.byref(SESSION))) as one:
                                    if one.number(3) == ACTIVE and (pid := one.number(14, w.DWORD)):
                                        with one.get(0, (PTR, ctypes.byref(METER))) as meter:
                                            out.append((pid, meter.number(3, ctypes.c_float)))
                            except OSError:
                                continue
                except OSError:
                    continue
        return out
