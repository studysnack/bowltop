"""What Windows tells about the graphics chip and sound, for each program and without admin rights. Through PDH and COM, with only the standard library."""
from __future__ import annotations

import ctypes
import re
import threading
import time
from ctypes import wintypes as w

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
    """The "GPU Engine" counters."""

    def __init__(self) -> None:
        self.pdh = pdh = ctypes.WinDLL("pdh")
        for call, takes in ((pdh.PdhOpenQueryW, (w.LPCWSTR, SIZE, PTR)), (pdh.PdhAddEnglishCounterW, (PTR, w.LPCWSTR, SIZE, PTR)), (pdh.PdhCollectQueryData, (PTR,)),
                            (pdh.PdhGetFormattedCounterArrayW, (PTR, w.DWORD, PTR, PTR, PTR)), (pdh.PdhCloseQuery, (PTR,))):
            call.argtypes, call.restype = takes, w.DWORD
        self.query, self.counter, self.lock = PTR(), PTR(), threading.Lock()        # bowltop may close it while it is being read in the background
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)):
            raise OSError("pdh")
        if pdh.PdhAddEnglishCounterW(self.query, r"\GPU Engine(*)\Utilization Percentage", 0, ctypes.byref(self.counter)):
            self.close()
            raise OSError("no GPU Engine")

    def read(self) -> dict[int, float]:
        """How busy it was since the last read. Nothing the first time."""
        with self.lock:
            return self._read() if self.query else {}

    def _read(self) -> dict[int, float]:
        if self.pdh.PdhCollectQueryData(self.query):
            return {}
        size, many = w.DWORD(0), w.DWORD(0)
        for _ in range(3):                                     # The list can grow between asking how long it is and getting it
            room = ctypes.create_string_buffer(size.value + 1)
            size.value = size.value and len(room)
            said = self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x8200, ctypes.byref(size), ctypes.byref(many), room if size.value else None)       # As double, and not cut at 100
            if said != 0x800007D2:                             # PDH_MORE_DATA
                break
        if said or not size.value:
            return {}
        rows = ctypes.cast(room, ctypes.POINTER(Share))
        return busiest([(rows[i].name, rows[i].said.value) for i in range(many.value) if rows[i].said.status in (0, 1) and rows[i].name])

    def close(self) -> None:
        with self.lock:
            if self.query:
                self.pdh.PdhCloseQuery(self.query)
                self.query = PTR()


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
