"""What the tests share. It comes first in every one of them, since the language is decided as soon as src is imported."""
import ctypes
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import unittest
from pathlib import Path

os.environ["BOWLTOP_LANG"] = "ko"          # Compare in Korean whatever the system language is
from src import dots
from src.draw import char_width
from src.procs import Proc

dots.use(dots.SOLID)          # The same in whatever terminal it runs

WINDOWS = sys.platform == "win32"
unix = unittest.skipIf(WINDOWS, "윈도우에는 없는 것")
WINE = WINDOWS and hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")
HERE = Path(__file__).resolve().parent.parent
CODE = HERE / "src"


def finish_off(pid: int) -> None:
    """Cleans up what a test started. Fine if it has already ended."""
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def free_port() -> int:
    """A port a server would be given on purpose. Asking for port 0 gives a temporary one, and those are never shown."""
    while True:
        port = random.randrange(20000, 32000)
        try:
            with socket.socket() as s:
                s.bind(("127.0.0.1", port))
            return port
        except OSError:
            pass


def proc(pid, name="app", mb=50, cpu=0, ppid=1, uid=501, start=1000.0, stat="S", path=None):
    return Proc(pid, ppid, uid, int(mb * 1024), cpu, stat, start, path or name, name, name)


class Screen:
    """A tiny terminal that draws exactly what Painter sends."""

    def __init__(self, cols, rows):
        self.cells = [[" "] * cols for _ in range(rows)]

    def feed(self, text):
        x = y = 0
        for m in re.finditer(r"\x1b\[(\??[\d;]*)([A-Za-z])|(.)", text, re.S):
            args, kind, c = m.groups()
            if kind == "H":
                y, x = (int(v) - 1 for v in args.split(";"))
            elif kind == "J":
                self.cells = [[" "] * len(r) for r in self.cells]
            elif c:
                row = self.cells[y]
                if row[x] == "" and x:
                    row[x - 1] = " "
                w = char_width(c)
                for i in range(x, x + w):
                    if i + 1 < len(row) and row[i + 1] == "":
                        row[i + 1] = " "
                row[x] = c
                if w == 2:
                    row[x + 1] = ""
                x += w


CC = shutil.which("gcc") if WINDOWS else shutil.which("clang") or shutil.which("gcc")
SHELL = next((place for place in (["C:/Program Files/Git/bin/bash.exe"] if WINDOWS else ["/bin/zsh", "/bin/bash"]) if Path(place).exists()), "")
READY = os.environ.get("BOWLTOP_TEST_LINE")               # One already built, to test the very file that goes into the packages
LINE = "bowltop-line" + ".exe" * WINDOWS


def end(job: subprocess.Popen) -> None:
    """Ends a test process and everything under it."""
    if WINDOWS:
        subprocess.run(["taskkill", "/f", "/t", "/pid", str(job.pid)], capture_output=True)
    else:
        os.killpg(job.pid, signal.SIGKILL)
    job.wait()
