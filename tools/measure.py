"""Measures how noisy to the eye, how overlapped and how heavy the aquarium is: python3 tools/measure.py noise|crowd|cost [--dots quarter] [--real]
noise  cells changing per second, flickering cells (back within 0.27 seconds), changing text cells. 474 / 8 / 23 on real processes at 110x32 on 2026-12-25. Before the fix it was 2239 / 78 / 301, and it hurt the eyes
crowd  pairs of leaders overlapping vertically in "show only this". Must be 0 with solid
cost   really runs it for 20 seconds and tells how much of a core it uses"""
import argparse
import os
import random
import sys
import time
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
os.environ["COLORTERM"] = "truecolor"
from src import dots
from src.app import App
from src.only import parse
from src.procs import DemoSource, RealSource, Sample

ap = argparse.ArgumentParser()
ap.add_argument("what", choices=("noise", "crowd", "cost"))
ap.add_argument("--dots", choices=("solid", "sixth", "quarter", "braille"), default="quarter")
ap.add_argument("--real", action="store_true", help="noise on the processes running right now")
args = ap.parse_args()
dots.use(getattr(dots, args.dots.upper()))


def noise():
    source = RealSource() if args.real else DemoSource()
    source.sample()
    time.sleep(3 if args.real else 0)                         # CPU is known only after reading twice
    sample = source.sample()
    for size in ((80, 24), (110, 32), (180, 48)):
        app = App(DemoSource(), *size, seed=5)
        app.receive(sample)
        for _ in range(15 * 12):
            app.tick(1 / 15)
        past, cells, flips, words = [], 0, 0, 0
        for _ in range(15 * 20):
            app.tick(1 / 15)
            now = [cell for row in app.draw().cells[app.top:app.top + app.world.h] for cell in row]
            if past:
                changed = [i for i, (a, b) in enumerate(zip(now, past[-1])) if a != b]
                cells += len(changed)
                words += sum(now[i][0].isalnum() or past[-1][i][0].isalnum() for i in changed)
                flips += sum(any(now[i] == old[i] for old in past[:-1]) for i in changed)
            past = (past + [now])[-4:]
        print(size, "changed cells", cells // 20, " flickering", flips // 20, " text", words // 20)


def crowd():
    from tests.test_bowltop import proc                         # This changes the kind of dot, so choose again
    dots.use(getattr(dots, args.dots.upper()))
    pairs = []
    for seed in range(40):
        rng, now = random.Random(seed), time.time()
        procs = [proc(10, "root", mb=300, start=now - 9e4)]
        for i in range(11, 11 + rng.randint(1, 60)):
            name = rng.choice(["a", "bb", "node", "git", "zsh", "helper-with-long-name", f"solo{i}", "worker"])
            procs.append(replace(proc(i, name, mb=rng.choice([5, 40, 200, 900]), cpu=rng.choice([0, 0, 3, 90]), ppid=rng.choice(procs).pid,
                                      start=now - 9e4 + i * 50), ports=(3000 + i,) if rng.random() < 0.05 else ()))
        for size in ((60, 18), (80, 24), (110, 32), (180, 48)):
            app = App(DemoSource(), *size, seed=seed)
            app.receive(Sample(procs, 1, 2))
            app.narrow(parse("root"))
            for _ in range(12 * 13):
                app.tick(1 / 12)
            app.draw()
            bosses = [c for c in app.world.creatures.values() if c.boss is None and c.alive and not c.floor]
            for column in {c.column for c in bosses}:
                line = sorted((c for c in bosses if c.column == column), key=lambda c: (c.home, c.proc.pid))
                pairs += [(b.bounds()[1] - a.bounds()[3] - 1, seed, size) for a, b in zip(line, line[1:]) if a.bounds()[3] >= b.bounds()[1]]
    print("160 cases, overlapping pairs", len(pairs), sorted(pairs)[:6])


def cost():
    import fcntl, pty, select, signal, struct, subprocess, termios
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(sys.executable, [sys.executable, str(HERE / "bowltop.py"), "--dots", args.dots])
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 36, 120, 0, 0))

    def pump(seconds):
        end, count = time.time() + seconds, 0
        while time.time() < end:
            if select.select([fd], [], [], 0.2)[0]:
                count += len(os.read(fd, 65536))
        return count

    def used():
        spent, kb = subprocess.run(["ps", "-o", "time=,rss=", "-p", str(pid)], capture_output=True, text=True).stdout.split()
        minutes, seconds = spent.rsplit(":", 1)
        return int(minutes.split(":")[-1]) * 60 + float(seconds), int(kb) // 1024
    pump(6)
    before, _ = used()
    wrote = pump(20)
    after, mb = used()
    print(f"{(after - before) / 20 * 100:.1f}% of one core, {mb}MB of memory, {wrote / 20 / 1024:.0f}KB/s to the terminal")
    os.kill(pid, signal.SIGTERM)                              # Only the one we started
    pump(1)
    os.waitpid(pid, 0)


{"noise": noise, "crowd": crowd, "cost": cost}[args.what]()
