"""The tray on Windows: an icon by the clock and its menu, from system functions alone."""
from __future__ import annotations

import ctypes
import os
import struct
import subprocess
import time
from ctypes import wintypes as w

from . import VERSION
from .lang import LANG, tr
from .windows import PTR, kernel, user

shell = ctypes.WinDLL("shell32", use_last_error=True)
CALLED = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
NAME = "bowltop-tray"
CLOSE, ENDING, ENDED, TIMER, DESTROY, NOTHING, CLICK = 0x10, 0x11, 0x16, 0x113, 0x02, 0x00, 0x8001
ADD, CHANGE, REMOVE = 0, 1, 2


class Kind(ctypes.Structure):
    """WNDCLASSW"""
    _fields_ = [("style", w.UINT), ("call", CALLED), ("extra", ctypes.c_int), ("window_extra", ctypes.c_int), ("module", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE), ("brush", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class Icon(ctypes.Structure):
    """NOTIFYICONDATAW"""
    _fields_ = [("size", w.DWORD), ("window", w.HWND), ("id", w.UINT), ("has", w.UINT), ("message", w.UINT), ("icon", w.HICON), ("tip", w.WCHAR * 128), ("state", w.DWORD), ("mask", w.DWORD), ("info", w.WCHAR * 256),
                ("version", w.UINT), ("title", w.WCHAR * 64), ("how", w.DWORD), ("guid", ctypes.c_byte * 16), ("balloon", w.HICON)]


for call, back, takes in (
        (kernel.GetModuleHandleW, w.HMODULE, (w.LPCWSTR,)), (shell.Shell_NotifyIconW, w.BOOL, (w.DWORD, PTR)), (user.RegisterClassW, w.ATOM, (PTR,)), (user.FindWindowW, w.HWND, (w.LPCWSTR, w.LPCWSTR)), (user.GetWindowTextW, ctypes.c_int, (w.HWND, w.LPWSTR, ctypes.c_int)),
        (user.DefWindowProcW, ctypes.c_ssize_t, (w.HWND, w.UINT, w.WPARAM, w.LPARAM)), (user.GetMessageW, ctypes.c_int, (PTR, w.HWND, w.UINT, w.UINT)), (user.DispatchMessageW, ctypes.c_ssize_t, (PTR,)), (user.PostQuitMessage, None, (ctypes.c_int,)),
        (user.SetTimer, PTR, (w.HWND, PTR, w.UINT, PTR)), (user.RegisterWindowMessageW, w.UINT, (w.LPCWSTR,)), (user.GetSystemMetrics, ctypes.c_int, (ctypes.c_int,)), (user.SetProcessDPIAware, w.BOOL, ()),
        (user.CreateIconFromResourceEx, w.HICON, (PTR, w.DWORD, w.BOOL, w.DWORD, ctypes.c_int, ctypes.c_int, w.UINT)), (user.DestroyIcon, w.BOOL, (w.HICON,)), (user.CreatePopupMenu, w.HMENU, ()), (user.DestroyMenu, w.BOOL, (w.HMENU,)),
        (user.AppendMenuW, w.BOOL, (w.HMENU, w.UINT, PTR, w.LPCWSTR)), (user.TrackPopupMenu, w.BOOL, (w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, PTR)), (user.GetCursorPos, w.BOOL, (PTR,)), (user.SetForegroundWindow, w.BOOL, (w.HWND,))):
    call.restype, call.argtypes = back, takes


def missing() -> str:
    return ""


def running() -> str:
    """The version of the one that is there. It's the title of its window, which nobody sees."""
    window, title = user.FindWindowW(NAME, None), ctypes.create_unicode_buffer(64)
    return (user.GetWindowTextW(window, title, 64) and title.value or "?") if window else ""


def leave() -> bool:
    window = user.FindWindowW(NAME, None)
    if not window or not user.PostMessageW(window, CLOSE, 0, 0):
        return False
    until = time.monotonic() + 5                                 # What was slowed is put back first
    while running() and time.monotonic() < until:
        time.sleep(0.1)
    return not running()


def spawn(command: list[str]) -> None:
    from .tray import quiet
    quiet(command, creationflags=0x08000000 | 0x00000200, cwd=os.path.expanduser("~"))        # No window, and Ctrl+C in this terminal is not for it


def hint() -> str:
    return tr(". Windows may hide it behind ^ next to the clock. Drag it out to always see it")


def launch(command: list[str]) -> None:
    """Opens the big aquarium in a window of its own, in the terminal Windows is set to use."""
    subprocess.Popen(command, creationflags=0x00000010, cwd=os.path.expanduser("~"), env={**os.environ, "BOWLTOP_LANG": LANG})


def icon(dots: bytes, wide: int) -> int:
    """RGBA from the top to what an icon holds: a header, BGRA from the bottom, and a mask that isn't needed anymore."""
    flat = bytearray(dots)
    flat[0::4], flat[2::4] = flat[2::4], flat[0::4]
    rows = [bytes(flat[at:at + wide * 4]) for at in range(0, len(flat), wide * 4)]
    data = struct.pack("<IiiHHIIiiII", 40, wide, wide * 2, 1, 32, 0, 0, 0, 0, 0, 0) + b"".join(reversed(rows)) + bytes((wide + 31) // 32 * 4 * wide)
    return user.CreateIconFromResourceEx(data, len(data), True, 0x00030000, wide, wide, 0)


class Shown:
    def __init__(self, tray) -> None:
        self.tray, self.icon, self.seen, self.at, self.done = tray, 0, None, time.monotonic(), False
        user.SetProcessDPIAware()                                # Or the picture is drawn small and then blown up
        self.wide = max(16, user.GetSystemMetrics(49))           # SM_CXSMICON
        self.back = user.RegisterWindowMessageW("TaskbarCreated")
        self.call = CALLED(self.told)                            # Kept, because Windows calls it later
        kind = Kind(call=self.call, module=kernel.GetModuleHandleW(None), name=NAME)
        user.RegisterClassW(ctypes.byref(kind))
        self.window = user.CreateWindowExW(0, NAME, VERSION, 0, 0, 0, 0, 0, None, None, kind.module, None)       # Never shown. A message-only one wouldn't hear that the taskbar started again
        if not self.window:
            raise OSError("no window")

    def put(self, how: int) -> bool:
        what = Icon(size=ctypes.sizeof(Icon), window=self.window, id=1, has=1 | 2 | 4, message=CLICK, icon=self.icon, tip=self.tray.tip()[:127])
        return bool(shell.Shell_NotifyIconW(how, ctypes.byref(what)))

    def paint(self) -> None:
        now = time.monotonic()
        self.tray.tank.step(min(2.0, now - self.at))
        self.at, look = now, (self.tray.tank.look(self.wide), self.tray.tip())
        if look == self.seen:
            return
        old, self.icon = self.icon, icon(self.tray.tank.picture(self.wide), self.wide)
        if not self.put(CHANGE) and not self.put(ADD):           # Changing comes first, because adding fails when the icon is there. If both fail there is no taskbar yet, and the next turn tries again
            look = None
        self.seen = look
        if old:
            user.DestroyIcon(old)                                # Or they pile up

    def branch(self, rows: list, keys: list) -> int:
        menu = user.CreatePopupMenu()
        for row in rows:
            text = row.text.replace("&", "&&").replace("\t", " ")          # One & would underline the next letter
            if row.kids:
                user.AppendMenuW(menu, 0x10, self.branch(row.kids, keys), text)
            elif not text:
                user.AppendMenuW(menu, 0x800, None, None)
            elif row.key:
                keys.append(row.key)
                user.AppendMenuW(menu, 0, len(keys), text)
            else:
                user.AppendMenuW(menu, 0x1, None, text)          # Gray
        return menu

    def menu(self) -> None:
        self.tray.open = True
        self.tray.look()
        keys: list[tuple] = []
        menu, at = self.branch(self.tray.rows(), keys), w.POINT()
        user.GetCursorPos(ctypes.byref(at))
        user.SetForegroundWindow(self.window)                    # Or it stays open after a click elsewhere
        try:
            hit = user.TrackPopupMenu(menu, 0x100 | 0x80 | 0x2, at.x, at.y, 0, self.window, None)
        finally:
            self.tray.open = False
            user.DestroyMenu(menu)                               # Its branches go with it
        user.PostMessageW(self.window, NOTHING, 0, 0)
        if hit:
            key = keys[hit - 1]
            if key == ("bye",):
                user.PostMessageW(self.window, CLOSE, 0, 0)
            else:
                self.tray.do(key)

    def told(self, window: int, message: int, one: int, two: int) -> int:
        try:
            if message == TIMER:
                self.paint()
                return 0
            if message == CLICK:
                if two & 0xFFFF in (0x202, 0x205) and not self.tray.open:       # Either button
                    self.menu()
                return 0
            if message == self.back:                             # Explorer has started again, without our icon
                self.seen = None
                self.paint()
                return 0
            if message == ENDING:
                return 1
            if message == CLOSE or message == ENDED and one:
                self.end()
                if message == CLOSE:
                    user.DestroyWindow(window)
                return 0
            if message == DESTROY:
                user.PostQuitMessage(0)
                return 0
        except Exception:                                        # noqa: BLE001 - nothing may be raised into Windows
            return 0
        return user.DefWindowProcW(window, message, one, two)

    def end(self) -> None:
        if not self.done:
            self.done = True
            self.put(REMOVE)
            self.tray.close()

    def run(self) -> int:
        self.tray.start()
        self.paint()
        user.SetTimer(self.window, 1, 500, None)
        message = w.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user.DispatchMessageW(ctypes.byref(message))
        self.end()
        return 0


def run(tray) -> int:
    if running():
        return 1
    return Shown(tray).run()
