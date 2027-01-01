"""Reading and killing processes on Windows. It runs no other program and asks system functions."""
from __future__ import annotations

import ctypes
import io
import os
import re
import socket
import subprocess
import time
from ctypes import wintypes as w
from dataclasses import replace

from .lang import tr
from .procs import AWAKE, MIC, RUNNERS, SHELLS, SOUND, Pace, Proc, RealSource, clean
from .senses import Bill, Chip, Ears, Meter, Vigil

kernel, nt, user = (ctypes.WinDLL(name, use_last_error=True) for name in ("kernel32", "ntdll", "user32"))
advapi, iphlp = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("iphlpapi")
BIG, SIZE, PTR = ctypes.c_longlong, ctypes.c_size_t, ctypes.c_void_p
for call, back, takes in (
        (kernel.OpenProcess, w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)), (kernel.CloseHandle, w.BOOL, (w.HANDLE,)), (kernel.GetCurrentProcess, w.HANDLE, ()),
        (kernel.QueryFullProcessImageNameW, w.BOOL, (w.HANDLE, w.DWORD, w.LPWSTR, PTR)), (kernel.GetProcessTimes, w.BOOL, (w.HANDLE, PTR, PTR, PTR, PTR)),
        (kernel.CreateFileW, w.HANDLE, (w.LPCWSTR, w.DWORD, w.DWORD, PTR, w.DWORD, w.DWORD, w.HANDLE)), (kernel.CreateEventW, w.HANDLE, (PTR, w.BOOL, w.BOOL, w.LPCWSTR)),
        (kernel.ReadFile, w.BOOL, (w.HANDLE, PTR, w.DWORD, PTR, PTR)), (kernel.WriteFile, w.BOOL, (w.HANDLE, PTR, w.DWORD, PTR, PTR)), (kernel.WaitForSingleObject, w.DWORD, (w.HANDLE, w.DWORD)),
        (kernel.GetOverlappedResult, w.BOOL, (w.HANDLE, PTR, PTR, w.BOOL)), (kernel.CancelIo, w.BOOL, (w.HANDLE,)),
        (kernel.TerminateProcess, w.BOOL, (w.HANDLE, w.UINT)), (kernel.GetShortPathNameW, w.DWORD, (w.LPCWSTR, w.LPWSTR, w.DWORD)), (kernel.GetPriorityClass, w.DWORD, (w.HANDLE,)), (kernel.SetPriorityClass, w.BOOL, (w.HANDLE, w.DWORD)),
        (kernel.ReadProcessMemory, w.BOOL, (w.HANDLE, PTR, PTR, SIZE, PTR)), (kernel.GlobalMemoryStatusEx, w.BOOL, (PTR,)), (kernel.GetSystemPowerStatus, w.BOOL, (PTR,)),
        (nt.NtQuerySystemInformation, ctypes.c_long, (w.ULONG, PTR, w.ULONG, PTR)), (nt.NtQueryInformationProcess, ctypes.c_long, (w.HANDLE, w.ULONG, PTR, w.ULONG, PTR)),
        (nt.NtSuspendProcess, ctypes.c_long, (w.HANDLE,)), (nt.NtResumeProcess, ctypes.c_long, (w.HANDLE,)),
        (advapi.OpenProcessToken, w.BOOL, (w.HANDLE, w.DWORD, PTR)), (advapi.GetTokenInformation, w.BOOL, (w.HANDLE, w.DWORD, PTR, w.DWORD, PTR)), (advapi.GetLengthSid, w.DWORD, (PTR,)), (advapi.ConvertSidToStringSidW, w.BOOL, (PTR, PTR)), (kernel.LocalFree, PTR, (PTR,)), (kernel.GetExitCodeProcess, w.BOOL, (w.HANDLE, PTR)),
        (iphlp.GetExtendedTcpTable, w.DWORD, (PTR, PTR, w.BOOL, w.ULONG, w.ULONG, w.ULONG)),
        (user.IsWindowVisible, w.BOOL, (w.HWND,)), (user.GetWindowThreadProcessId, w.DWORD, (w.HWND, PTR)), (user.PostMessageW, w.BOOL, (w.HWND, w.UINT, w.WPARAM, w.LPARAM)),
        (user.CreateWindowExW, w.HWND, (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, PTR, PTR, PTR)), (user.DestroyWindow, w.BOOL, (w.HWND,)),
        (user.OpenClipboard, w.BOOL, (w.HWND,)), (user.EmptyClipboard, w.BOOL, ()), (user.CloseClipboard, w.BOOL, ()), (user.SetClipboardData, PTR, (w.UINT, PTR)),
        (kernel.GlobalAlloc, PTR, (w.UINT, SIZE)), (kernel.GlobalLock, PTR, (PTR,)), (kernel.GlobalUnlock, w.BOOL, (PTR,)), (kernel.GlobalFree, PTR, (PTR,))):
    call.restype, call.argtypes = back, takes
ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user.EnumWindows.argtypes = ENUM, w.LPARAM

LOOK, PEEK, STOP, PAUSE, TUNE = 0x1000, 0x0410, 0x0001, 0x0800, 0x0200      # Access rights for a process: look, read inside, kill, freeze, slow down
MSYS = re.compile(r"/usr/bin/[^/]+$", re.I)                                # Programs of Git Bash. One that turns into another starts anew without a parent, as in npm run dev, so having none says nothing
IDLE, NORMAL = 0x40, 0x20                                                  # Priorities
WINDIR = os.environ.get("SystemRoot", "C:\\Windows").replace("\\", "/").lower() + "/"
# Things people start themselves even though they are in the Windows folder. Killing the others could cut off the screen or login, so they are never touched
OURS = SHELLS | {"notepad", "mspaint", "calc", "wsl", "ssh", "scp", "sftp", "curl", "tar", "ftp", "ping", "robocopy", "xcopy", "findstr", "more", "tree", "timeout", "cscript", "wscript", "mmc", "regedit", "msiexec", "certutil"}
CORE = {"explorer", "conhost", "openconsole", "sihost", "dwm", "csrss", "winlogon", "wininit", "lsass", "services", "svchost", "smss", "fontdrvhost", "taskhostw", "ctfmon", "runtimebroker"}


class Text(ctypes.Structure):
    _fields_ = [("bytes", w.USHORT), ("room", w.USHORT), ("at", PTR)]


class Life(ctypes.Structure):
    """SYSTEM_PROCESS_INFORMATION. The threads follow it."""
    _fields_ = [("next", w.ULONG), ("threads", w.ULONG), ("private_set", BIG), ("faults", w.ULONG), ("most", w.ULONG), ("cycles", BIG), ("born", BIG), ("user", BIG), ("system", BIG),
                ("name", Text), ("priority", w.LONG), ("pid", PTR), ("ppid", PTR), ("handles", w.ULONG), ("session", w.ULONG), ("key", PTR), ("peak_virtual", SIZE), ("virtual", SIZE), ("page_faults", w.ULONG),
                ("peak_set", SIZE), ("set", SIZE), ("q1", SIZE), ("q2", SIZE), ("q3", SIZE), ("q4", SIZE), ("pagefile", SIZE), ("peak_pagefile", SIZE), ("private", SIZE),
                ("reads", BIG), ("writes", BIG), ("others", BIG), ("read", BIG), ("wrote", BIG), ("other", BIG)]


class Strand(ctypes.Structure):
    """SYSTEM_THREAD_INFORMATION"""
    _fields_ = [("kernel", BIG), ("user", BIG), ("born", BIG), ("waited", w.ULONG), ("start", PTR), ("pid", PTR), ("tid", PTR), ("priority", w.LONG), ("base", w.LONG), ("switches", w.ULONG), ("state", w.ULONG), ("why", w.ULONG)]


class Memory(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("load", w.DWORD)] + [(name, ctypes.c_ulonglong) for name in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")]


class Power(ctypes.Structure):
    _fields_ = [("plugged", w.BYTE), ("battery", w.BYTE), ("percent", w.BYTE), ("saver", w.BYTE), ("left", w.DWORD), ("full", w.DWORD)]


def when(filetime: int) -> float:
    """100 ns units counted from 1601, to epoch seconds."""
    return round(filetime / 1e7 - 11644473600, 3)


def lives() -> list[tuple[Life, str, bool]]:
    """[(process, name, whether frozen)]. One request gets them all."""
    size, need = 1 << 20, w.ULONG(0)
    while True:
        buf = ctypes.create_string_buffer(size)
        status = nt.NtQuerySystemInformation(5, buf, size, ctypes.byref(need)) & 0xFFFFFFFF
        if status != 0xC0000004:                               # If the buffer is too small, try again with a bigger one
            break
        size = max(size * 2, need.value + 65536)
    if status:
        raise OSError(f"NtQuerySystemInformation {status:#x}")
    out, at = [], 0
    while True:
        p = Life.from_buffer_copy(buf, at)
        name = ctypes.wstring_at(p.name.at, p.name.bytes // 2) if p.name.at else ""
        strands = (Strand.from_buffer(buf, at + ctypes.sizeof(Life) + i * ctypes.sizeof(Strand)) for i in range(p.threads))
        out.append((p, name, p.threads > 0 and all(s.state == 5 and s.why == 5 for s in strands)))        # It is waiting, and the reason is Suspended
        if not p.next:
            return out
        at += p.next


class Door:
    """Holds one process open. If the PID went to another in the meantime, it isn't opened."""

    def __init__(self, pid: int, access: int, start: float | None = None) -> None:
        self.handle = kernel.OpenProcess(access | LOOK, False, pid)
        if not self.handle:
            code = ctypes.get_last_error()
            raise ProcessLookupError if code == 87 else PermissionError if code == 5 else OSError(code)
        if start is not None:
            times = [w.FILETIME() for _ in range(4)]
            kernel.GetProcessTimes(self.handle, *map(ctypes.byref, times))
            if abs(when(times[0].dwHighDateTime << 32 | times[0].dwLowDateTime) - start) > 0.01:
                self.close()
                raise ProcessLookupError

    def close(self) -> None:
        kernel.CloseHandle(self.handle)

    def __enter__(self):
        return self.handle

    def __exit__(self, *_exc) -> None:
        self.close()


def check(done: int) -> None:
    """A system function returning 0 has failed."""
    if not done:
        raise PermissionError if ctypes.get_last_error() == 5 else OSError(ctypes.get_last_error())


def path_of(handle: int) -> str:
    buf, size = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
    return buf.value.replace("\\", "/") if kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) else ""


def owner_of(handle: int) -> bytes:
    """Whose it is (SID). Empty if unknown."""
    token, buf, need = w.HANDLE(), ctypes.create_string_buffer(256), w.DWORD()
    if not advapi.OpenProcessToken(handle, 8, ctypes.byref(token)):
        return b""
    try:
        if not advapi.GetTokenInformation(token, 1, buf, 256, ctypes.byref(need)):
            return b""
        sid = PTR.from_buffer(buf).value
        return ctypes.string_at(sid, advapi.GetLengthSid(sid))
    finally:
        kernel.CloseHandle(token)


def me() -> str:
    """Who the user is, as in S-1-5-21-…"""
    sid, text = ctypes.create_string_buffer(owner_of(kernel.GetCurrentProcess())), w.LPWSTR()
    check(advapi.ConvertSidToStringSidW(sid, ctypes.byref(text)))
    try:
        return text.value or ""
    finally:
        kernel.LocalFree(ctypes.cast(text, PTR))


class Launch(ctypes.Structure):
    """SHELLEXECUTEINFOW"""
    _fields_ = [("size", w.DWORD), ("mask", w.ULONG), ("owner", PTR), ("verb", w.LPCWSTR), ("file", w.LPCWSTR), ("words", w.LPCWSTR), ("folder", w.LPCWSTR), ("show", ctypes.c_int), ("made", PTR),
                ("ids", PTR), ("kind", w.LPCWSTR), ("key", PTR), ("hot", w.DWORD), ("icon", PTR), ("job", PTR)]


def elevate(script: str) -> int | None:
    """Runs this in PowerShell after Windows has asked for admin rights. Gives its exit code, or None if the user said no."""
    call = ctypes.WinDLL("shell32", use_last_error=True).ShellExecuteExW
    call.argtypes, call.restype = (PTR,), w.BOOL
    asked = Launch(size=ctypes.sizeof(Launch), mask=0x40, verb="runas", file=os.environ.get("SystemRoot", r"C:\Windows") + r"\System32\WindowsPowerShell\v1.0\powershell.exe",
                   words=subprocess.list2cmdline(["-NoProfile", "-NonInteractive", "-Command", script]), show=0)
    if not call(ctypes.byref(asked)) or not asked.job:
        return None
    try:
        kernel.WaitForSingleObject(asked.job, 60000)
        code = w.DWORD()
        check(kernel.GetExitCodeProcess(asked.job, ctypes.byref(code)))
        return code.value
    finally:
        kernel.CloseHandle(asked.job)


def boxed(handle: int) -> bool:
    """Whether it runs in an app container. Windows itself freezes only such Store apps. Others from the Store, such as Notepad, are ordinary programs. True if unknown."""
    token, answer, need = w.HANDLE(), w.DWORD(1), w.DWORD()
    if advapi.OpenProcessToken(handle, 8, ctypes.byref(token)):
        advapi.GetTokenInformation(token, 29, ctypes.byref(answer), 4, ctypes.byref(need))        # TokenIsAppContainer
        kernel.CloseHandle(token)
    return bool(answer.value)


def carried(handle: int) -> tuple[int, int] | None:
    """(bytes received, bytes sent) so far, TCP and UDP alike. It isn't in the documents, so older Windows may not know it: None. What stays inside this computer is counted too."""
    said, need = (ctypes.c_ulonglong * 2)(), w.ULONG()
    status = nt.NtQueryInformationProcess(handle, 114, said, ctypes.sizeof(said), ctypes.byref(need))        # ProcessNetworkIoCounters
    return None if status else (said[0], said[1])


def command_of(handle: int) -> str:
    size = w.ULONG(0)
    nt.NtQueryInformationProcess(handle, 60, None, 0, ctypes.byref(size))
    buf = ctypes.create_string_buffer(size.value + 64)
    if nt.NtQueryInformationProcess(handle, 60, buf, len(buf), ctypes.byref(size)):
        return ""
    text = Text.from_buffer(buf)
    return ctypes.wstring_at(text.at, text.bytes // 2) if text.at else ""


def inside(pid: int, wide: int, narrow: int) -> str:
    """One string from what the process was given at startup (RTL_USER_PROCESS_PARAMETERS). Its place differs between 64-bit and 32-bit."""
    size = ctypes.sizeof(PTR)
    try:
        with Door(pid, PEEK) as handle:
            basic, need = (PTR * 6)(), w.ULONG()
            if nt.NtQueryInformationProcess(handle, 0, basic, ctypes.sizeof(basic), ctypes.byref(need)) or not basic[1]:
                return ""
            params, text = PTR(), Text()
            check(kernel.ReadProcessMemory(handle, basic[1] + size * 4, ctypes.byref(params), size, None))
            check(kernel.ReadProcessMemory(handle, params.value + (wide if size == 8 else narrow), ctypes.byref(text), ctypes.sizeof(text), None))
            buf = ctypes.create_string_buffer(text.bytes + 2)
            check(kernel.ReadProcessMemory(handle, text.at, buf, text.bytes, None))
    except (OSError, TypeError):
        return ""
    return buf.raw[:text.bytes].decode("utf-16-le", "replace")


def folder_of(pid: int) -> str:
    """The folder the program is in. There is no official function for it."""
    place = clean(inside(pid, 0x38, 0x24)).replace("\\", "/")
    return place if len(place) <= 3 else place.rstrip("/")


def copy(text: str) -> bool:
    """Puts text on the clipboard. It needs a window to belong to, so one is made for a moment."""
    window = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, -3, None, None, None)        # HWND_MESSAGE, which never shows
    if not window:
        return False
    try:
        for _ in range(10):                                      # Another program may be holding it right now
            if user.OpenClipboard(window):
                break
            time.sleep(0.02)
        else:
            return False
        try:
            raw = text.encode("utf-16-le", "replace") + b"\0\0"
            block = kernel.GlobalAlloc(2, len(raw))              # GMEM_MOVEABLE
            spot = kernel.GlobalLock(block) if block else None
            if not spot:
                return False
            ctypes.memmove(spot, raw, len(raw))
            kernel.GlobalUnlock(block)
            if user.EmptyClipboard() and user.SetClipboardData(13, block):       # CF_UNICODETEXT. From here on Windows owns the block
                return True
            kernel.GlobalFree(block)
            return False
        finally:
            user.CloseClipboard()
    finally:
        user.DestroyWindow(window)


def short(path: str) -> str:
    """The old 8-letter form of a path, which never has spaces. The path itself if this disk keeps none."""
    buf = ctypes.create_unicode_buffer(32768)
    return buf.value if kernel.GetShortPathNameW(path, buf, len(buf)) else path


def split(args: str) -> list[str]:
    """A Windows command line as words. \\\\ in paths becomes /, so it is handled like on other systems."""
    return [part.replace('"', "").replace("\\", "/") for part in re.findall(r'(?:[^\s"]|"[^"]*"?)+', args)]


def listening() -> dict[int, tuple]:
    """{PID: (listening TCP port, ...)}"""
    found: dict[int, set] = {}
    for family, row, port, pid in ((2, 24, 8, 20), (23, 56, 20, 52)):          # IPv4, IPv6. The size of a row and the positions within it
        size = w.DWORD(0)
        iphlp.GetExtendedTcpTable(None, ctypes.byref(size), False, family, 3, 0)
        buf = ctypes.create_string_buffer(size.value + 4096)
        size.value = len(buf)
        if iphlp.GetExtendedTcpTable(buf, ctypes.byref(size), False, family, 3, 0):
            continue
        number = lambda at: int.from_bytes(buf.raw[at:at + 4], "little")
        for i in range(number(0)):
            at = 4 + i * row
            found.setdefault(number(at + pid), set()).add(socket.ntohs(number(at + port) & 0xFFFF))
    return {pid: tuple(sorted(ports)) for pid, ports in found.items()}


def windows_of() -> dict[int, list[int]]:
    """{PID: visible windows}"""
    found: dict[int, list[int]] = {}

    def see(hwnd: int, _: int) -> bool:
        if user.IsWindowVisible(hwnd):
            pid = w.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.setdefault(pid.value, []).append(hwnd)
        return True
    check(user.EnumWindows(ENUM(see), 0))                       # With half of the list, something with a window would be killed without being asked
    return found


class Later(ctypes.Structure):
    """OVERLAPPED"""
    _fields_ = [("status", SIZE), ("count", SIZE), ("at", ctypes.c_ulonglong), ("event", w.HANDLE)]


class Pipe(io.RawIOBase):
    """A named pipe that gives up after a while. An ordinary open file would wait for good for a Docker that is only starting. Has just what http.client needs from a socket."""

    def __init__(self, path: str, seconds: float) -> None:
        self.until, self.handle, self.event = time.monotonic() + seconds, None, None
        handle = kernel.CreateFileW(path, 0xC0000000, 0, None, 3, 0x40110000, None)        # Read and write, one that exists, not waiting, and it may not act in our name
        if handle in (None, PTR(-1).value):
            raise OSError(ctypes.get_last_error(), "pipe")
        self.handle, self.event = handle, kernel.CreateEventW(None, True, False, None)

    def _do(self, act, room, size: int) -> int:
        """Reads or writes, and says how much. 0 when the other end has closed."""
        later, count = Later(event=self.event), w.DWORD()
        if not act(self.handle, room, size, None, ctypes.byref(later)):
            code = ctypes.get_last_error()
            if code in (109, 233):                             # The other end has closed
                return 0
            if code not in (234, 997):                         # More to come, or on its way
                raise OSError(code, "pipe")
            if code == 997 and kernel.WaitForSingleObject(self.event, max(0, round(1000 * (self.until - time.monotonic())))):
                kernel.CancelIo(self.handle)
                kernel.GetOverlappedResult(self.handle, ctypes.byref(later), ctypes.byref(count), True)       # Until it has really stopped, Windows may still write into our memory
                raise TimeoutError("pipe")
        if not kernel.GetOverlappedResult(self.handle, ctypes.byref(later), ctypes.byref(count), True) and ctypes.get_last_error() not in (109, 233, 234):
            raise OSError(ctypes.get_last_error(), "pipe")
        return count.value

    def readable(self) -> bool:
        return True

    def readinto(self, into) -> int:
        room = ctypes.create_string_buffer(len(into))
        count = self._do(kernel.ReadFile, room, len(into))
        into[:count] = room.raw[:count]
        return count

    def sendall(self, data: bytes) -> None:
        while data:
            count = self._do(kernel.WriteFile, data, len(data))
            if not count:
                raise OSError("pipe")
            data = data[count:]

    def makefile(self, *_args) -> io.BufferedReader:
        return io.BufferedReader(self)

    def close(self) -> None:
        for handle in (self.handle, self.event):
            if handle:
                kernel.CloseHandle(handle)
        self.handle = self.event = None
        super().close()


class WindowsSource(RealSource):
    guessed = True
    uid = 1000                 # Windows has no numeric users, so the user's own count as 1000 and others as 0

    def __init__(self) -> None:
        super().__init__()
        self.pace = Pace()
        self.faces: dict[tuple, tuple[bool, str, bool]] = {}   # For each process (whether it is the user's, path, whether Windows may freeze it)
        self.widowed: set[tuple] = set()                       # Its parent ended first
        self.held: set[tuple] = set()                          # What was paused here
        self.classes: dict[tuple, int] = {}                    # The original priority of what was slowed here
        self.mine = owner_of(kernel.GetCurrentProcess()) or None        # Never the same as one that can't be told
        self.flow, self.metered, self.stays = Pace(), False, False
        self.senses: dict[str, object] = {}                    # The graphics chip and sound
        self.numb: dict[str, float] = {}                       # When to ask again after one failed
        self.senses_at = float("-inf")
        self.bill, self.watts = Bill(), {}

    def face(self, pid: int) -> tuple[bool, str, bool]:
        try:
            with Door(pid, 0) as handle:
                path = clean(path_of(handle))
                return owner_of(handle) == self.mine, path, any(place in path.lower() for place in ("/systemapps/", "/immersivecontrolpanel/")) or "/windowsapps/" in path.lower() and boxed(handle)
        except OSError:
            return False, "", False

    def idle(self, pid: int) -> bool:
        try:
            with Door(pid, 0) as handle:
                return kernel.GetPriorityClass(handle) == IDLE
        except OSError:
            return False

    def read(self) -> list[Proc]:
        procs, now, cores = self.again(), time.time(), os.cpu_count() or 1
        rates = self.pace({p.key: (p.used, *p.disk) for p in procs})
        first = lambda p: (min(cores, p.used / max(0.5, now - p.start)), 0.0, 0.0)        # For something new, the average since it was born
        found = ((p, rates.get(p.key) or first(p)) for p in procs)
        return [replace(p, cpu=100 * cpu, disk=(read, wrote)) for p, (cpu, read, wrote) in found]

    def again(self) -> list[Proc]:
        """disk doesn't hold rates yet, but the total read and written so far."""
        seen, faces, out = lives(), {}, []
        births = {p.pid or 0: p.born for p, _, _ in seen}
        consoles = {p.ppid for p, name, _ in seen if name.lower() in ("conhost.exe", "openconsole.exe")}
        for p, name, frozen in seen:
            if not p.pid:                                      # PID 0 is idle time
                continue
            key = p.pid, when(p.born)
            own, path, naps = faces[key] = self.faces.get(key) or self.face(p.pid)
            name = clean(re.sub(r"\.exe$", "", name, flags=re.I)) or "?"
            low = path.lower()
            core = name.lower() in CORE or low.startswith(WINDIR) and name.lower() not in OURS
            parent = p.ppid or 0
            if parent not in births or births[parent] > p.born:       # Its parent ended first, and another process may be using that number
                if parent:
                    self.widowed.add(key)
                parent = 0
            frozen = frozen and not naps                       # Windows itself freezes some Store apps that aren't in view
            out.append(Proc(p.pid, parent, self.uid if own else 0, (p.private or p.pagefile) // 1024, 0.0, "T" if frozen or key in self.held else "S", key[1], path or name, name, name,
                            slow=own and 0 < p.priority <= 4 and self.idle(p.pid), tty="con" if p.pid in consoles else "", disk=(p.read, p.wrote), used=(p.user + p.system) / 1e7, core=core))
        self.faces, self.held, self.widowed = faces, self.held & faces.keys(), self.widowed & faces.keys()
        up, seated = {p.pid: p.ppid for p in out}, {p.pid for p in out if p.tty or p.name == "WindowsTerminal"}

        def indoors(pid: int) -> bool:
            """Whether it runs inside a console. Goes up the parents to see."""
            for _ in range(40):
                if pid in seated or not pid:
                    break
                pid = up.get(pid, 0)
            return pid in seated
        return [replace(p, tty="con") if not p.tty and indoors(p.pid) else p for p in out]

    def mark(self, procs: list[Proc]) -> list[Proc]:
        """On Windows healthy apps often outlive their parent. Only shells and scripts left without a window count as orphans."""
        lost = {p.pid for p in procs if p.key in self.widowed and p.uid == self.uid and not p.system and not MSYS.search(p.path) and (p.name.lower() in SHELLS or RUNNERS.match(p.name))}
        try:
            lost = lost and lost - windows_of().keys()
        except OSError:                                        # Then nobody is called an orphan
            lost = set()
        return [replace(p, orphan=True) if p.pid in lost else p for p in procs]

    def spoken(self, new: dict[int, tuple]) -> dict[int, str]:
        out = {}
        for pid in new:
            try:
                with Door(pid, 0) as handle:
                    out[pid] = command_of(handle)
            except OSError:
                continue
            out[pid] = out[pid] or inside(pid, 0x70, 0x40)     # Old Windows (before 8) and Wine
        return out

    def words(self, args: str) -> list[str]:
        return split(args)

    def watch_net(self) -> None:
        self.metered, self.stays = carried(kernel.GetCurrentProcess()) is not None, True

    def close(self) -> None:
        for name in ("chip", "meter"):
            if self.senses.get(name):
                self.senses[name].close()
        self.senses = {}

    def _sense(self, name: str, kind, nothing):
        """What one of them says. If it fails, there may be no graphics chip or sound service here, or it is only starting again. So it is asked again a minute later."""
        now = time.monotonic()
        if now < self.numb.get(name, now):
            return nothing
        try:
            if name not in self.senses:
                self.senses[name] = kind()
            return self.senses[name].read()
        except (OSError, AttributeError, ValueError):
            self.numb[name] = now + 60
            self.senses.pop(name, None)
            return nothing

    def _read_net(self, procs: list[Proc]) -> None:
        totals = {}
        for p in procs if self.metered else ():
            if p.uid == self.uid:
                try:
                    with Door(p.pid, 0) as handle:
                        said = carried(handle)
                except OSError:
                    continue
                if said:
                    totals[p.key] = said
        self.rates = {key[0]: rate for key, rate in self.flow(totals).items()}

    def extras(self, procs: list[Proc]) -> None:
        now = time.monotonic()
        self._read_net(procs)
        if now >= self.senses_at:
            self.senses_at = now + 1
            self.gpu = self._sense("chip", Chip, {})
            playing, recording = self._sense("ears", Ears, (set(), set()))
            awake = self.awake(procs, self._sense("vigil", Vigil, set()) if self.stays else set())        # The tray shows no coffee, so it doesn't ask
            self.holds = {pid: (*([MIC] if pid in recording else ()), *([SOUND] if pid in playing else ()), *([AWAKE] if pid in awake else ())) for pid in playing | recording | awake}
            self.watts = self.bill(self._sense("meter", Meter, 0.0), {p.key: p.cpu / 100 for p in procs})
        if now < self.ports_at:
            return
        self.ports_at = now + 6
        self.ports = listening()
        power = Power()
        self.mood = 0, bool(kernel.GetSystemPowerStatus(ctypes.byref(power)) and power.saver == 1)

    def awake(self, procs: list[Proc], paths: set[str]) -> set[int]:
        """The user's programs at these paths. Of an app with many processes only the topmost, since it can't be told which one it was.
        With several of them that don't belong together nobody is named, rather than the wrong one. Shells and python and the like never do: one may start another for something else."""
        mine: dict[str, dict[int, Proc]] = {}
        for p in procs:
            if p.uid == self.uid and p.path[1:2] == ":" and p.path[2:].casefold() in paths:
                mine.setdefault(p.path, {})[p.pid] = p
        tops = ([p for p in same.values() if p.ppid not in same or len(same) > 1 and (RUNNERS.match(p.name) or p.name.lower() in SHELLS)] for same in mine.values())
        return {top[0].pid for top in tops if len(top) == 1}

    def inside(self, procs: list[Proc]) -> dict[tuple, tuple]:
        return {p.key: (p.rss, p.disk, self.watts.get(p.key, 0.0), p.used) for p in procs}

    def weigh(self) -> Memory:
        found = Memory(size=ctypes.sizeof(Memory))
        kernel.GlobalMemoryStatusEx(ctypes.byref(found))
        return found

    def memory(self) -> tuple[int, int]:
        found = self.weigh()
        return found.total - found.free, found.total

    def pressure(self) -> int:
        load = self.weigh().load
        return 2 if load >= 96 else 1 if load >= 90 else 0

    def folder_at(self, pid: int) -> str:
        return folder_of(pid)

    def hosts(self, everyone: list[Proc]) -> set[int]:
        """Windows Terminal isn't always the shell's parent. If we run inside it, protect it by name."""
        here = {p.pid for p in everyone if p.name == "WindowsTerminal"} if os.environ.get("WT_SESSION") else set()
        return super().hosts(everyone) | here

    def end(self, now: Proc, force: bool) -> None:
        """If it has a window, ask it to close; if not, kill it at once. Windows has no signal that asks a program to quit."""
        asked = [] if force else windows_of().get(now.pid, [])
        with Door(now.pid, PAUSE if asked and now.stopped else STOP, now.start) as handle:
            if asked:
                for hwnd in asked:
                    check(user.PostMessageW(hwnd, 0x10, 0, 0))        # WM_CLOSE
                if now.stopped:                                # A paused one must be woken up to hear it
                    if nt.NtResumeProcess(handle) < 0:
                        raise PermissionError
                    self.held.discard(now.key)
            else:
                check(kernel.TerminateProcess(handle, 1))

    def hold(self, now: Proc, on: bool) -> None:
        with Door(now.pid, PAUSE, now.start) as handle:
            if (nt.NtSuspendProcess if on else nt.NtResumeProcess)(handle) < 0:
                raise PermissionError
        (self.held.add if on else self.held.discard)(now.key)

    def slow(self, proc: Proc, on: bool) -> str | None:
        """Sets the lowest priority, and efficiency mode if possible. Children included."""
        def move(now: Proc) -> None:
            with Door(now.pid, TUNE, now.start) as handle:
                if on:
                    self.classes.setdefault(now.key, kernel.GetPriorityClass(handle) or NORMAL)
                was = self.classes.get(now.key, NORMAL)
                check(kernel.SetPriorityClass(handle, IDLE if on else was))
                quiet = (w.ULONG * 3)(1, 1, int(on))                   # PROCESS_POWER_THROTTLING_STATE
                try:
                    kernel.SetProcessInformation(w.HANDLE(handle), 4, quiet, ctypes.sizeof(quiet))
                except AttributeError:                             # Not in old Windows
                    pass
                if not on:
                    self.classes.pop(now.key, None)            # It may have another one by the next time
        return self._with_kin(proc, move, on)

    def command(self, proc: Proc) -> str:
        """Windows commands arrive with their quotes. PowerShell gives another meaning to things like ; outside quotes, and to $ and ` anywhere."""
        if proc.key in self.altered:
            return ""
        path, text = proc.path.replace("/", "\\"), proc.args
        for head in (path, re.sub(r"\.exe$", "", path, flags=re.I)):       # A path with spaces written without quotes. Windows runs it, with or without .exe
            if not text or " " in head and text.replace("/", "\\").casefold().startswith(head.casefold()) and text[len(head):][:1] in ("", " ", "\t"):
                text = f'"{path}"' + text[len(head):]
                break
        if not text.isprintable() or re.search(r"[\u201c-\u201e\ufffd]", text) or '\\"' in text:       # PowerShell reads curly quotes as quotes too, and doesn't take \\" for a quote inside quotes
            return ""
        return "" if re.search(r"[;,&|<>(){}@#'\u2018-\u201b$`\"]", re.sub(r'"[^"$`]*"', "", text)) else text

    def recipe(self, place: str, command: str) -> str:
        """Makes it safe to paste into PowerShell."""
        flag, there = "-LiteralPath " * bool(re.search(r"[\[\]]", place)), re.sub("(['\u2018-\u201b])", r"\1\1", place.replace("/", "\\"))        # Curly ones are read as single quotes too, so double them the same way
        return (f"cd {flag}'{there}'; " if place else "") + ("& " if command.startswith('"') else "") + command

    def undo(self, proc: Proc, what: str) -> str:
        key = "f" if what == "freeze" else "s"                     # Windows has no command that thaws, or that turns efficiency mode off
        return tr("open bowltop again, find PID {pid} and press {key}", pid=proc.pid, key=key)
