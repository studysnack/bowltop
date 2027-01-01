"""Borrows the terminal and gives it back however things end. Windows reads keys differently from the rest."""
from __future__ import annotations

import codecs
import os
import select
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time

from .draw import STAND_IN

ON = "\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1000h\x1b[?1006h\x1b[?2004h\x1b[?1004h"
OFF = "\x1b[?2026l\x1b[?1004l\x1b[?2004l\x1b[?1006l\x1b[?1000l\x1b[?7h\x1b[0m\x1b[?25h\x1b[?1049l"


class Terminal:
    """macOS and Linux."""

    wide: frozenset = frozenset()            # Characters the console draws two cells wide, though we count one. Only Windows can say
    due = 0.0                                # Something was asked, and the terminal should have answered by then. 0 if nothing is pending

    def __init__(self, mouse: bool = True) -> None:
        mouse = mouse and not os.environ.get("STY")              # With the mouse on, GNU screen holds Esc back until the next key
        self.on = ON if mouse else ON.replace("\x1b[?1000h\x1b[?1006h", "")

    def __enter__(self):
        try:
            self.borrow()
            self.write(self.on)
        except BaseException:                                    # Nobody else would give it back
            if hasattr(self, "saved"):
                self.__exit__()
            raise
        return self

    def __exit__(self, *_exc) -> None:
        try:
            self.write(OFF)
            self.hush()
        except OSError:
            pass
        finally:
            self.give_back()

    def hush(self) -> None:
        """Takes in an answer still on its way. Otherwise the shell would get it as if it had been typed."""
        while (left := self.due - time.monotonic()) > 0 and self.wait(left):
            data = self.read()
            if not data or "\a" in data or "\x1b\\" in data:
                return

    def borrow(self) -> None:
        import termios
        import tty
        self.fd = sys.stdin.fileno()
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.saved = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        ours = termios.tcgetattr(self.fd)
        ours[0] &= ~(termios.IXON | termios.IXOFF)               # Ctrl+S would hold the screen still
        ours[3] &= ~termios.IEXTEN                               # On a Mac, Ctrl+Y would end it with an error and Ctrl+O throw away what is drawn
        termios.tcsetattr(self.fd, termios.TCSANOW, ours)
        self.ours = termios.tcgetattr(self.fd)

    def give_back(self) -> None:
        import termios
        try:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
        except termios.error:
            pass

    def hold(self) -> None:
        """Takes the terminal again if a program changed it. Node puts it back the way it found it when it ends, even from the background, and then keys wait for Enter."""
        import termios
        try:
            if termios.tcgetattr(self.fd) != self.ours:
                termios.tcsetattr(self.fd, termios.TCSANOW, self.ours)
        except termios.error:                                    # The terminal has closed. Reading tells
            pass

    def wait(self, seconds: float) -> bool:
        """Whether anything was pressed within that time."""
        self.hold()
        return bool(select.select([self.fd], [], [], seconds)[0])

    def read(self) -> str | None:
        """The characters pressed. None if the terminal has closed."""
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:                                  # Another reader was faster, on a terminal left set not to wait
            return ""
        except OSError:                                          # How Linux says that the terminal is gone
            return None
        return self.decoder.decode(data) if data else None

    @staticmethod
    def write(text: str) -> None:
        data = text.encode("utf-8", "replace")
        while data:
            try:
                data = data[os.write(sys.stdout.fileno(), data):]
            except BlockingIOError:                              # Some programs leave the terminal set not to wait. Then it refuses while it is full
                select.select([], [sys.stdout.fileno()], [], 1)


class Console(Terminal):
    """Windows. Asks the console to speak in control sequences like other systems."""

    def borrow(self) -> None:
        import ctypes
        from ctypes import wintypes as w
        self.api = api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.GetStdHandle.restype, api.GetStdHandle.argtypes = w.HANDLE, (w.DWORD,)
        for call, takes in ((api.GetConsoleMode, (w.HANDLE, ctypes.c_void_p)), (api.SetConsoleMode, (w.HANDLE, w.DWORD)), (api.WaitForSingleObject, (w.HANDLE, w.DWORD)),
                            (api.GetNumberOfConsoleInputEvents, (w.HANDLE, ctypes.c_void_p)), (api.ReadConsoleInputW, (w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.c_void_p))):
            call.argtypes = takes
        self.keys, self.screen = api.GetStdHandle(-10 & 0xFFFFFFFF), api.GetStdHandle(-11 & 0xFFFFFFFF)
        self.count, self.saved = w.DWORD(), []
        self.decoder = codecs.getincrementaldecoder("utf-16-le")("replace")
        # Input side: turn off line input and echo (6) and mouse text selection (0x40), turn on control sequences (0x200). Ctrl+C (1) stays
        for handle, off, on in ((self.keys, 0x46, 0x281), (self.screen, 0, 0x5)):
            mode = w.DWORD()
            api.GetConsoleMode(handle, ctypes.byref(mode))
            self.saved.append((handle, mode.value))
            api.SetConsoleMode(handle, mode.value & ~off | on)
        self.wide = self.too_wide(STAND_IN)

    def too_wide(self, letters) -> frozenset:
        """Which of these take two cells. Draws each one and looks how far the cursor went. It depends on the font, so there is no other way to know."""
        import ctypes
        look, info, out = self.api.GetConsoleScreenBufferInfo, ctypes.create_string_buffer(22), set()       # CONSOLE_SCREEN_BUFFER_INFO: size (4 bytes), then the cursor
        look.argtypes = ctypes.c_void_p, ctypes.c_void_p
        for c in letters:
            self.write("\r" + c)
            if look(self.screen, info) and int.from_bytes(info.raw[4:6], "little") > 1:
                out.add(c)
        self.write("\r\x1b[K")
        return frozenset(out)

    def give_back(self) -> None:
        for handle, mode in self.saved:
            self.api.SetConsoleMode(handle, mode)

    def wait(self, seconds: float) -> bool:
        return self.api.WaitForSingleObject(self.keys, max(0, round(seconds * 1000))) == 0

    def read(self) -> str | None:
        """The console also sends news such as window size changes. Take only pressed characters. An INPUT_RECORD is 20 bytes."""
        import ctypes
        if not self.api.GetNumberOfConsoleInputEvents(self.keys, ctypes.byref(self.count)):
            return None
        room = max(1, min(4096, self.count.value))
        buf = ctypes.create_string_buffer(20 * room)
        if not self.count.value:
            return ""
        if not self.api.ReadConsoleInputW(self.keys, buf, room, ctypes.byref(self.count)):
            return None
        return self.decoder.decode(typed(buf.raw[:20 * self.count.value]))

    @staticmethod
    def write(text: str) -> None:
        sys.stdout.buffer.write(text.encode("utf-8", "replace"))
        sys.stdout.buffer.flush()


def typed(records: bytes) -> bytes:
    """Only the characters pressed (not released) in the INPUT_RECORDs. UTF-16 as is."""
    out = b""
    for at in range(0, len(records), 20):
        r = records[at:at + 20]
        if r[:2] == b"\x01\0" and r[4:8] != bytes(4) and r[14:16] != b"\0\0":
            out += r[14:16] * max(1, int.from_bytes(r[8:10], "little"))
    return out


def spoken(stream) -> str:
    """The encoding to print in on Windows. What reads a pipe there, such as more or PowerShell, takes it for the one of the console. Files, Git Bash and those who ask get UTF-8."""
    if any(os.environ.get(name) for name in ("MSYSTEM", "PYTHONIOENCODING", "PYTHONUTF8")):
        return "utf-8"
    try:
        if not stat.S_ISFIFO(os.fstat(stream.fileno()).st_mode):
            return "utf-8"
        import ctypes
        return codecs.lookup(f"cp{ctypes.WinDLL('kernel32').GetConsoleOutputCP()}").name       # 0 without a console
    except (OSError, ValueError, LookupError):
        return "utf-8"


def prepare() -> None:
    """Makes sure text can always be printed. On Windows it also makes colors work."""
    for name, mode in (("stdin", "r"), ("stdout", "w"), ("stderr", "w")):
        if getattr(sys, name) is None:                          # Started with it closed, as some schedulers do
            setattr(sys, name, open(os.devnull, mode, encoding="utf-8"))
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):                      # Other systems may be set to an older encoding without our characters. Those become ?
            stream.reconfigure(errors="replace", **({"encoding": spoken(stream)} if sys.platform == "win32" else {}))
    if sys.platform == "win32" and sys.stdout.isatty():
        os.system("")                                           # This one line turns on the console's control sequences


def guard(stop, last=lambda: None) -> None:
    """On a signal to quit, restore the screen before leaving. last is for Windows, which ends us the moment its window closes."""
    for name in ("SIGTERM", "SIGHUP", "SIGINT", "SIGQUIT", "SIGBREAK"):     # Started in the background, Ctrl+C is inherited as ignored, so set them all
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    if hasattr(signal, "SIGTSTP"):
        signal.signal(signal.SIGTSTP, signal.SIG_IGN)            # So Ctrl+Z doesn't stop it with a broken screen
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes as w

        def closing(event: int) -> bool:
            """Runs in a thread of its own. Python only notes SIGBREAK for later, and there is no later: Windows ends the process as soon as this returns."""
            if event not in (2, 5, 6):                           # Window closed, logging off, shutting down. The rest are signals as usual
                return False
            last()
            return True
        guard.kept = ctypes.WINFUNCTYPE(w.BOOL, w.DWORD)(closing)         # Windows calls it later, so it must not be thrown away
        ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(guard.kept, True)


TOAST = """$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(1)
$t = @($x.GetElementsByTagName('text'))
$null = $t[0].AppendChild($x.CreateTextNode($env:BOWLTOP_TITLE)); $null = $t[1].AppendChild($x.CreateTextNode($env:BOWLTOP_TEXT))
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($x))"""


def notify(text: str) -> None:
    """A system notification. If it can't be shown, move on quietly. The text is passed separately, never spliced into the command."""
    title, more = "bowltop", {}
    if sys.platform == "darwin":
        call = ["osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", title, text]
    elif sys.platform == "win32":
        call = ["powershell", "-NoProfile", "-NonInteractive", "-Command", TOAST]
        more = {"env": {**os.environ, "BOWLTOP_TITLE": title, "BOWLTOP_TEXT": text}, "creationflags": 0x08000000}      # Don't open a window
    else:
        call = ["notify-send", "--", title, text]

    def send() -> None:
        try:
            subprocess.run(call, capture_output=True, timeout=10, stdin=subprocess.DEVNULL, **more)
        except (OSError, subprocess.SubprocessError):
            pass
    threading.Thread(target=send, daemon=True).start()


def copy(text: str) -> bool:
    """Puts text on the clipboard. False if nobody here can say it got there. Then the terminal has to be asked as well (OSC 52), but many ignore that without a word."""
    calls, far = [], any(map(os.environ.get, ("SSH_CONNECTION", "SSH_TTY")))         # Over ssh the clipboard is on another computer
    if not far:
        if sys.platform == "win32":
            from .windows import copy as put
            if put(text):
                return True
        elif sys.platform == "darwin":
            calls.append(["pbcopy"])
        else:
            calls += [["wl-copy"]] * bool(os.environ.get("WAYLAND_DISPLAY")) + [["xclip", "-selection", "clipboard"], ["xsel", "-ib"]] * bool(os.environ.get("DISPLAY"))
    for call in calls:
        if fed(call, text, LC_ALL="en_US.UTF-8") if sys.platform == "darwin" else fed(call, text):      # Without a language set, pbcopy garbles Korean
            return True
    if os.environ.get("TMUX"):                                   # It ignores OSC 52 from programs inside, but passes on what it is handed (-w, from 3.2)
        fed(["tmux", "load-buffer", "-w", "-"], text) or fed(["tmux", "load-buffer", "-"], text)
    return False


def fed(call: list[str], text: str, **env) -> bool:
    try:
        return subprocess.run(call, input=text.encode("utf-8", "replace"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2, env={**os.environ, **env}).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def notifies() -> bool:
    """Whether a notification would be seen. Over ssh it shows on another computer."""
    if any(map(os.environ.get, ("SSH_CONNECTION", "SSH_TTY"))):
        return False
    return sys.platform in ("darwin", "win32") or bool(shutil.which("notify-send")) and any(map(os.environ.get, ("DISPLAY", "WAYLAND_DISPLAY")))


def browse(url: str, lost: list) -> bool:
    """Opens an address in the browser. False if this isn't the computer the user sits at, or it has no desktop. If it turns out a moment later that no browser opened, the address is put in lost."""
    if any(map(os.environ.get, ("SSH_CONNECTION", "SSH_TTY"))):
        return False
    try:
        if sys.platform == "win32":
            os.startfile(url)
            return True
        if sys.platform != "darwin" and not any(map(os.environ.get, ("DISPLAY", "WAYLAND_DISPLAY"))):
            return False
        job = subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    began = time.monotonic()

    def wait() -> None:                                          # It may turn into the browser itself, so nothing on the screen waits for it
        if job.wait() and time.monotonic() - began < 10:
            lost.append(url)
    threading.Thread(target=wait, daemon=True).start()
    return True


def window() -> tuple[int, int]:
    try:
        size = os.get_terminal_size(sys.stdout.fileno())
    except OSError:
        return 80, 24
    return (size.columns or 80), (size.lines or 24)
