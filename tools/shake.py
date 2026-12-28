"""Mashes random keys and resizes the window in a real terminal screen: python3 tools/shake.py [seconds] [seed] [--rewind]
macOS and Linux only. Always runs with --demo. For real, x and Enter would kill actual programs. Sound and clipboard are replaced with fakes too."""
import argparse
import fcntl
import os
import pty
import random
import re
import select
import signal
import struct
import sys
import tempfile
import termios
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("seconds", type=float, nargs="?", default=30)
ap.add_argument("seed", type=int, nargs="?", default=1)
ap.add_argument("--rewind", action="store_true", help="look back in time often")
args = ap.parse_args()
rng = random.Random(args.seed)
KEYS = {"up": b"\x1b[A", "down": b"\x1b[B", "right": b"\x1b[C", "left": b"\x1b[D", "enter": b"\r", "esc": b"\x1b", "tab": b"\t", "backtab": b"\x1b[Z",
        "back": b"\x7f", "home": b"\x1b[H", "end": b"\x1b[F", "pgup": b"\x1b[5~", "del": b"\x1b[3~", "space": b" ", "mouse": None, "wheel": None,
        "paste": "\x1b[200~안\x1b[201~".encode(), "half": b"\xec\x95", "hold": b"\x13", "discard": b"\x0f", "suspend": b"\x19", "answer": b"\x1b[?1;2c", "old click": b"\x1b[M !!", "string": b"\x1bPx\x1b\\"}
KEYS.update({c: c.encode() for c in "abcdefghijklmnoprstuvwxyz/?0123456789[]-=+,.ABCDEFGHIJKLMNOPRSTUVWXYZㅁㄴㅇㄹㅎㅑㅏㅣ가한토쇼애👍\u200d🏽ｘก็"})       # Leave out q
OFTEN = ["up", "down", "left", "right", "enter", "tab", "esc", "mouse", "wheel"]
SIZES = [(100, 30), (80, 24), (60, 16), (150, 50), (40, 12), (30, 8), (20, 5), (220, 60), (5, 2), (110, 34)]


def resize(fd, size):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", size[1], size[0], 0, 0))


with tempfile.TemporaryDirectory() as fake:
    for name in ("open", "afplay", "say", "osascript", "pbcopy", "wl-copy", "xclip", "xsel", "tmux"):
        (Path(fake) / name).write_text("#!/bin/sh\ncat > /dev/null 2>&1 < /dev/null\n")
        (Path(fake) / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "TERM": "xterm-256color", "PYTHONDONTWRITEBYTECODE": "1"}
    now, end, pressed, runs, bad = (100, 30), time.time() + args.seconds, 0, 0, []
    while time.time() < end:
        runs += 1
        pid, fd = pty.fork()
        if pid == 0:
            time.sleep(0.05)
            os.execvpe(sys.executable, [sys.executable, str(HERE / "bowltop.py"), "--demo"], env)
        resize(fd, now)
        out, log, hot, code = b"", [], time.time() + 1.2, None
        while time.time() < end:
            if select.select([fd], [], [], 0.004)[0]:
                try:
                    got = os.read(fd, 65536)
                except OSError:
                    break
                if not got:
                    break
                out = (out + got)[-60000:]
            if time.time() < hot:
                continue
            key = "r" if args.rewind and rng.random() < 0.12 else rng.choice(OFTEN if rng.random() < 0.5 else list(KEYS))
            if rng.random() < 0.06:
                now = rng.choice(SIZES)
                resize(fd, now)
                log.append(str(now))
            x, y = rng.randrange(1, now[0] + 2), rng.randrange(1, now[1] + 2)
            data = KEYS[key]
            if key == "mouse":
                data = f"\x1b[<{(b := rng.choice([0, 0, 2, 35, 32]))};{x};{y}M\x1b[<{b};{x};{y}m".encode()
            if key == "wheel":
                data = f"\x1b[<{rng.choice([64, 65])};{x};{y}M".encode()
            try:
                os.write(fd, data)
            except OSError:
                break
            log.append(key)
            pressed, hot = pressed + 1, time.time() + rng.choice([0.01, 0.02, 0.05])
        ours = time.time() >= end - 0.1                      # We stop it because time is up
        if ours:
            os.kill(pid, signal.SIGTERM)
        stop = time.time() + 3
        while code is None:
            if select.select([fd], [], [], 0.02)[0]:
                try:
                    out = (out + os.read(fd, 65536))[-60000:]
                except OSError:
                    pass
            got, status = os.waitpid(pid, os.WNOHANG)
            if got:
                code = status
            elif time.time() > stop:
                os.kill(pid, signal.SIGKILL)
                code = os.waitpid(pid, 0)[1]
                log.append("did not quit, so it was killed")
                ours = False
        os.close(fd)
        text = re.sub(r"\x1b\[[0-9;?<>=]*[A-Za-z]", "", out.decode("utf-8", "replace"))
        if "Traceback" in text or not ours and code:
            bad.append((log[-8:], text[text.find("Traceback"):] if "Traceback" in text else text[-300:]))
print(f"{runs} runs, {pressed} keys, {len(bad)} errors")
for log, text in bad:
    print("Last keys", log, "\n" + text[-1500:])
sys.exit(bool(bad))
