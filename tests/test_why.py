"""Why it is slow, and what a system program is doing"""
import io
import os
import random
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from unittest import mock

from tests.common import proc
from src import mac, senses, why
from src.app import App, main
from src.procs import DemoSource, RealSource, Sample
from src.world import SIGNS, Creature, World


class Why(unittest.TestCase):
    """Why is it slow?"""

    def sample(self, *procs, **more) -> Sample:
        made = [replace(proc(10 + i, name, mb, cpu), **extra) for i, (name, mb, cpu, extra) in enumerate(procs)]
        return Sample(made, 8 << 30, 16 << 30, **more)

    def test_calm(self):
        self.assertEqual(why.reasons(self.sample(("a", 100, 3, {})), {}, 10), [])

    def test_cpu_and_who(self):
        r = why.reasons(self.sample(("clang", 100, 500, {}), ("game", 100, 350, {}), ("tiny", 10, 6, {})), {}, 10)[0]
        self.assertEqual((r.level, [w[:2] for w in r.who]), (why.BAD, [("clang", "500%"), ("game", "350%")]))
        self.assertIn("(86%)", r.what)

    def test_worst_first(self):
        found = why.reasons(self.sample(("a", 9000, 95, {"net": (3e6, 0.0)}), heat=2, tight=1, saving=True, disk=0.97), {}, 10)
        self.assertEqual([r.level for r in found], [2, 2, 1, 1, 0, 0])
        text = " ".join(r.what for r in found)
        for word in ("뜨거워서", "97%", "빠듯해요", "저전력", "코어 하나", "인터넷"):
            self.assertIn(word, text)

    def test_busy_devices(self):
        found = why.reasons(self.sample(("game", 100, 5, {"gpu": 90.0}), ("cp", 10, 5, {"disk": (4e8, 4e8)})), {}, 10)
        self.assertEqual([r.who[0][0] for r in found], ["cp", "game"])

    def test_leak(self):
        s = self.sample(("leaky", 900, 1, {}))
        self.assertIn("계속 느는", why.reasons(s, {s.procs[0].school: 700}, 10)[0].what)

    def test_chores_are_known(self):
        p = self.sample(("mdworker_shared", 1, 1, {}), ("node", 1, 1, {})).procs
        self.assertIn("Spotlight", why.chore(p[0]))
        self.assertEqual(why.chore(p[1]), "")

    def test_mood(self):
        self.assertEqual(mac.parse_mood("com.apple.system.thermalpressurelevel 2\n", " hibernatemode 3\n lowpowermode         1\n"), (2, True))
        self.assertEqual(mac.parse_mood("", " lowpowermode         0\n"), (0, False))

    def test_panel_and_pick(self):
        app = App(DemoSource(), 110, 34, demo=True)
        for _ in range(4):
            app.receive(app.source.sample())
        app.key("ㅈ")
        self.assertEqual(app.mode, "why")
        app.draw()
        busy = next(i for i, r in enumerate(app.reasons()) if r.who)
        for _ in range(busy):
            app.key("down")
        app.key("enter")
        self.assertEqual(app.mode, "watch")
        self.assertIsNotNone(app.selected)
        app.world.sample = replace(app.world.sample, procs=[])
        for size in ((110, 34), (60, 20), (44, 13)):
            app.resize(*size)
            app.mode = "why"
            app.draw()

    def test_says_how_much_power_was_saved(self):
        app = App(DemoSource(), 110, 34, demo=True)
        for _ in range(3):
            app.receive(app.source.sample())
        app.show(next(p for p in app.everyone() if p.title == "train.py"))
        app.key("s")
        app.easing = (*app.easing[:3], app.easing[3] - 9)
        app.receive(app.source.sample())
        self.assertIn("W로 줄었어요", app.message)

    def test_power_that_is_gone_was_not_saved(self):
        """On Windows there are moments when nobody's power can be told. That isn't 0W."""
        app = App(DemoSource(), 110, 34, demo=True)
        for _ in range(3):
            app.receive(app.source.sample())
        app.show(next(p for p in app.everyone() if p.title == "train.py"))
        app.key("s")
        app.easing, app.message = (*app.easing[:3], app.easing[3] - 9), ""
        sample = app.source.sample()
        app.receive(replace(sample, procs=[replace(p, watts=0.0) for p in sample.procs]))
        self.assertNotIn("줄었어요", app.message)

    def test_never_more_than_all_of_the_cpu(self):
        """Processes are timed one after another, so the sum may come out above it."""
        found = why.reasons(self.sample(("a", 100, 900, {})), {}, cores=4)
        self.assertIn("(100%)", found[0].what)


class Insides(unittest.TestCase):
    """The true size of memory, disk, the graphics chip."""

    def test_gpu_lines(self):
        text = """+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x1>
    {
      "AppUsage" = ({"API"="Metal","lastSubmittedTime"=5,"accumulatedGPUTime"=700},{"API"="Metal","lastSubmittedTime"=0,"accumulatedGPUTime"=30})
      "IOUserClientCreator" = "pid 618, WindowServer"
    }
+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x2>
    {
      "IOUserClientCreator" = "pid 77, a, b"
      "AppUsage" = ()
    }
+-o AGXDeviceUserClient  <class AGXDeviceUserClient, id 0x3>
    {
      "IOUserClientCreator" = "pid 618, WindowServer"
      "AppUsage" = ({"API"="Metal","lastSubmittedTime"=5,"accumulatedGPUTime"=4})
    }
"""
        self.assertEqual((mac.parse_gpu(text), mac.parse_gpu("")), ({618: 734, 77: 0}, {}))

    @unittest.skipUnless(sys.platform == "darwin", "macOS에서만")
    def test_gpu_share(self):
        source, now = RealSource(), [100.0]
        block = lambda ns: f'+-o A\n "AppUsage" = ({{"accumulatedGPUTime"={ns}}})\n "IOUserClientCreator" = "pid 5, x"\n'.encode()
        source.gpu_at = 0.0
        with mock.patch("src.procs.time.monotonic", lambda: now[0]), mock.patch("src.procs.subprocess.run") as run:
            for ns, want in ((10**9, {}), (3 * 10**9, {5: 40.0}), (10**9, {5: 0.0})):       # It may shrink when a window closes
                run.return_value.stdout = block(ns)
                source._read_gpu()
                self.assertEqual(source.gpu, want)
                now[0] += 5
            run.return_value.stdout = b""                                                    # Intel Macs
            source._read_gpu()
            self.assertEqual((source.gpu, source.gpu_at), ({}, now[0] + 300))

    @unittest.skipUnless(sys.platform == "darwin", "macOS에서만")
    def test_memory_and_disk_of_a_real_process(self):
        code = "import os, sys, time; b = bytearray(os.urandom(1 << 20) * 120); f = open(sys.argv[1], 'wb'); print(1, flush=True); sys.stdin.readline(); f.write(b[:40 << 20]); f.flush(); os.fsync(f.fileno()); print(2, flush=True); sys.stdin.readline()"
        with tempfile.TemporaryDirectory() as d:
            child = subprocess.Popen([sys.executable, "-c", code, os.path.join(d, "x")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                child.stdout.readline()
                inside, me = mac.Insides(), [p for p in mac.run_ps("-p", str(child.pid))]
                kb, disk, watts, used = inside.read(me)[me[0].key]
                self.assertTrue(120_000 < kb < 260_000, kb)
                self.assertEqual((disk, watts), ((0, 0), 0))
                inside.at -= 1
                child.stdin.write("\n")
                child.stdin.flush()
                child.stdout.readline()
                _, (_, wrote), watts, used = inside.read(me)[me[0].key]
                spent = subprocess.run(["ps", "-o", "time=", "-p", str(child.pid)], capture_output=True, text=True).stdout.strip()
                self.assertAlmostEqual(used, sum(float(x) * 60 ** i for i, x in enumerate(reversed(spent.split(":")))), delta=0.1)
                self.assertGreater(wrote, 15_000_000)
                virtual = subprocess.run(["sysctl", "-n", "kern.hv_vmm_present"], capture_output=True, text=True).stdout.strip() == "1"        # Power isn't measured there, as on GitHub
                self.assertTrue(0 < watts < 60 or not watts and (virtual or inside.kind == 4), watts)
            finally:
                child.kill()
                child.wait()
                child.stdin.close()
                child.stdout.close()
        self.assertEqual(mac.Insides().read([replace(me[0], pid=1)]), {})                    # Can't see someone else's

    def test_power_is_split_by_use(self):
        """Windows only tells what the whole processor draws: here 40W at rest and 14W for each core in use."""
        bill, rng = senses.Bill(), random.Random(1)
        drawn = lambda load: 40 + 14 * load + rng.uniform(-3, 3)
        self.assertEqual(bill(0.0, {"a": 1.0}), {})                # No such counter here
        for _ in range(20):
            self.assertEqual(bill(40 + rng.uniform(-3, 3), {"a": 0.02, "b": 0.03}), {})     # At rest there is no telling yet
        for load in (2.0, 4.0, 1.0, 0.1, 3.0, 0.2):
            said = bill(drawn(load), {"a": load * 0.75, "b": load * 0.25})
        for load in (4.0, 2.0):
            said = bill(drawn(load), {"a": load * 0.75, "b": load * 0.25, "c": 0.0})
            self.assertAlmostEqual(said["a"] / said["b"], 3)
            self.assertTrue(0.7 < sum(said.values()) / (14 * load) < 1.3, (load, said))
            self.assertEqual(said["c"], 0)
        self.assertLess(bill(drawn(0.05), {"a": 0.05})["a"], 2)    # What the processor draws at rest isn't put on whoever does a little
        self.assertEqual(bill(50.0, {}), {})

    def test_power_that_does_not_follow_the_load(self):
        bill = senses.Bill()
        for i in range(60):
            said = bill(60.0 if i % 2 else 30.0, {"a": [0.1, 0.1, 3.0, 3.0][i % 4]})
        self.assertEqual(said, {})

    def test_power_of_a_long_job(self):
        """Nothing new is learned while the load stays the same, and what was learned before still holds. What is given out is never more than what is drawn."""
        bill = senses.Bill()
        for load in (0.1, 2.0, 4.0, 1.0, 3.0, 0.2, 4.0):
            bill(40 + 14 * load, {"a": load})
        for _ in range(senses.Bill.MOST + 20):
            said = bill(96.0, {"a": 3.0, "b": 1.0})
        self.assertAlmostEqual(said["a"], 42, delta=1)
        self.assertLessEqual(sum(bill(12.0, {"a": 4.0}).values()), 12.0)       # Unplugged, the same work draws much less

    def test_a_guess_looks_like_one(self):
        app = App(DemoSource(), 110, 34, demo=True)
        self.assertEqual([app.power(w) for w in (4.13, 41.0)], ["4.1W", "41.0W"])
        app.source.guessed = True
        self.assertEqual([app.power(w) for w in (0.00005, 0.62, 0.97, 4.13, 9.7, 41.3)], ["약 0.0W", "약 0.6W", "약 1W", "약 4W", "약 10W", "약 41W"])
        for _ in range(3):
            app.receive(app.source.sample())
        app.show(max(app.everyone(), key=lambda p: p.watts))
        self.assertIn("약 ", "".join(c for row in app.draw().cells[-4:] for c, _ in row).replace("\0", ""))

    def test_who_asked_to_stay_awake(self):
        said = ("DISPLAY:\r\n[PROCESS] \\Device\\HarddiskVolume3\\Program Files\\My Player\\play it.exe\r\nVideo Wake Lock\r\n\r\n"
                "SYSTEM:\r\n[DRIVER] Realtek Audio (HDAUDIO\\FUNC_01)\r\nAn audio stream is currently in use.\r\n[프로세스] \\Device\\HarddiskVolume3\\Apps\\Zen.exe\r\n"
                "[SERVICE] \\Device\\HarddiskVolume3\\Windows\\System32\\svchost.exe (UsoSvc)\r\n\r\nEXECUTION:\r\nNone.\r\n")
        self.assertEqual(senses.askers(said), {"/program files/my player/play it.exe", "/apps/zen.exe"})
        self.assertEqual(senses.askers("DISPLAY:\r\nNone.\r\n"), set())

    def test_the_folder_tells_that_all_of_it_worked(self):
        """Made last and removed last, so a step that fails halfway can be tried again."""
        from src import install
        on, off = install.allowing(), install.forbidding()
        self.assertLess(on.index("SetSecurityDescriptor"), on.index("New-Item"))
        self.assertLess(off.index("Unregister-ScheduledTask"), off.index("Remove-Item"))
        for script in (on, off):
            self.assertTrue(script.startswith("$ErrorActionPreference = 'Stop'"))
            self.assertNotRegex(script, r"(?i)\$env:(?!PSModulePath = )|%")       # Any program of the user can change the environment, so nothing in it is believed

    @unittest.skipIf(sys.platform == "win32", "윈도우가 아닌 곳")
    def test_only_windows_needs_to_be_asked(self):
        with mock.patch.object(sys, "argv", ["bowltop", "--awake"]), mock.patch.object(sys, "stderr", io.StringIO()) as told:
            self.assertEqual(main(), 1)
        self.assertIn("윈도우에서만", told.getvalue())

    def test_sand_and_sparks(self):
        for kind, y in (("fish", 5), ("fish", 27), ("crab", 27)):
            w = World(80, 30, 501, seed=1)
            for disk in ((0, 6e6), (9e8, 0), (5e6, 5e6)):
                c = Creature(replace(proc(1), disk=disk, gpu=95.0), kind, 40, y, 1, facing=1)
                for k in range(50):
                    w.time = k / 7
                    self.assertTrue(4 <= len(w.grains(c)) <= 16)
                    for px, py in w.grains(c):
                        self.assertTrue(abs(px - 80) < 30 and 0 <= py < 120, (kind, px, py))
                    for px, py in w.sparks(c):
                        self.assertTrue(abs(px - 80) < 20 and abs(py - y * 4) < 20)
        c = Creature(proc(1, name="build"), "fish", 40, 5, 1, facing=1)
        c.disk, c.gpu = (2e6, 6.4e7), 41.0
        self.assertIn(" 쓰기 64MB/s GPU 41%", c.label())
        c.disk, c.gpu = (4e6, 1e6), 29.0
        self.assertNotIn("/s", c.label())

    def test_search(self):
        app = App(DemoSource(), 120, 36, demo=True, seed=3)
        app.receive(app.source.sample())
        app.tick(0.1)
        app.draw()
        for word, want in (("디스크", ["backup", "encode"]), ("gpu", ["Game"]), ("그래픽", ["Game"])):
            self.assertEqual([p.title for p in app.search(word)][:2], want)
        for word, want in (("디스크", "읽기 120MB/s"), ("gpu", "74%"), ("인터넷", f"{SIGNS[0]}3.4MB/s"), ("game", "")):
            app.query = word
            self.assertEqual(app.why(app.search(word)[0]), want)
