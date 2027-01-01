"""Looking back in time"""
import io
import os
import socket
import subprocess
import sys
import time
import unittest
from dataclasses import replace
from unittest import mock

from tests.common import proc
from src.draw import char_width
from src.app import App, exact, listing, main, nothing, spell
from src.lang import WINDOWS, tr
from src.procs import DemoSource, Sample
from src.tape import GAP, Tape


class Rewind(unittest.TestCase):
    def test_clock_set_back(self):
        tape, sample = Tape(501), DemoSource().sample()
        for now in (1000, 1005, 500):
            tape.add(sample, now)
        tape.forget()
        self.assertTrue(all(tape.show(i).procs for i in range(3)))
        self.assertEqual([tape.find(when) for when in (1000, 1005, 500, 0)], [0, 1, 2, 2])

    """By boat, back in time."""

    def tape(self, loads, gap=GAP):
        tape = Tape(501)
        for i, load in enumerate(loads):
            procs = [replace(proc(7, "editor", 200, 3), ports=(3000,), net=(5e4, 1.0))] + [replace(proc(50 + k, "clang", 90, load), used=12.5) for k in range(2) if load > 50]
            tape.add(Sample(procs + [proc(100 + k, "idle", 1) for k in range(200)], 5, 9, 0.5, 1, 2, True), 10_000 + i * gap)
        return tape

    def test_what_comes_back(self):
        tape = self.tape([1, 90, 1])
        then = tape.show(1)
        self.assertEqual((then.at, then.count, then.mem_used, then.heat, then.saving), (10_005, 203, 5, 2, True))
        self.assertAlmostEqual(then.cpu, 183 / (os.cpu_count() or 1), places=3)
        clang = [p for p in then.procs if p.name == "clang"]
        self.assertEqual([(p.cpu, p.mb, p.used, p.key) for p in clang], [(90, 90, 12.5, (50, 1000.0)), (90, 90, 12.5, (51, 1000.0))])
        editor = next(p for p in then.procs if p.name == "editor")
        self.assertEqual((editor.ports, editor.net), ((3000,), (5e4, 1.0)))
        self.assertLess(len(then.procs), 80)
        self.assertEqual([p.name for p in tape.show(2).procs if p.name == "clang"], [])

    def test_every_five_seconds_for_six_hours(self):
        self.assertEqual(len(self.tape([1] * 100, 2.0).frames), 40)
        with mock.patch("src.tape.KEEP", 50):
            tape = self.tape([1] * 40)
        self.assertEqual((len(tape.frames), tape.frames[0][0]), (10, 10_000 + 30 * GAP))
        self.assertEqual([tape.find(t) for t in (0, 10_151, 10_153, 99_999)], [0, 0, 1, 9])
        tape.add(Sample([], 1, 2), 9_000)                                       # Doesn't stop even if the clock goes backward
        self.assertEqual(len(tape.frames), 11)

    def test_old_faces_are_forgotten(self):
        tape = Tape(501)
        with mock.patch("src.tape.KEEP", 50):
            for i in range(80):
                tape.add(Sample([replace(proc(1000 + i * 60 + k, f"job{k}", 9, 9), start=1000.0 + i) for k in range(60)], 1, 2), 10_000 + i * GAP)
        self.assertLess(len(tape.faces), 2100)
        self.assertGreater(len(tape.show(0).procs), 8)
        for i in range(len(tape.frames)):
            tape.show(i)

    def test_a_short_spike_stays_visible(self):
        tape = self.tape([1] * 400 + [90] + [1] * 400)
        for wide in (30, 220, 2000):
            levels = tape.levels(wide)
            self.assertEqual(len(levels), wide)
            self.assertGreater(max(levels), 100 / (os.cpu_count() or 1))
        with mock.patch.object(os, "cpu_count", return_value=2):
            tape = self.tape([1] * 100 + [90] * 8 + [1] * 50 + [70, 75, 72] + [1] * 9)
        self.assertEqual([i // 10 for i in tape.peaks()], [15, 10])
        self.assertEqual(self.tape([5] * 50).peaks(), [])

    def test_tells_what_was_busy_a_moment_ago(self):
        with mock.patch.object(os, "cpu_count", return_value=2):
            for loads, want in (([3] * 40 + [90] * 8 + [2] * 20, range(40, 48)), ([3] * 40 + [90] * 3 + [2] * 20, None), ([3] * 40 + [90] * 20, None),
                                ([90] * 10 + [2] * 300, None), ([90] * 60, None), ([90] * 9 + [2] * 2, None), ([3], None)):
                tape = self.tape(loads)
                found = tape.lately(10_000 + (len(loads) - 1) * GAP)
                self.assertTrue(found is None if want is None else found in want, (len(loads), found))
            app = App(DemoSource(), 110, 34)
            app.tape = self.tape([3] * 40 + [90] * 8 + [2] * 20)
            app.tape.uid = app.source.uid
            with mock.patch("time.time", return_value=10_000 + 68 * GAP):
                quiet = Sample([proc(7, "editor", 200, 3)], 5, 9)
                app.receive(quiet)
                text = "\n".join("".join(ch for ch, _ in row) for row in app.draw().cells)
                self.assertIn("CPU 92%, clang 2마리", text)
                app.key("r")
                self.assertIn(app.past.where, range(40, 48))
                app.key("esc")
                self.assertEqual(app.mode, "watch")

    @mock.patch("os.cpu_count", lambda: 10)                 # The made-up past has other waves on a computer with few cores
    def test_why_it_was_slow_then(self):
        """w while looking back is about that time, and nothing there can be killed or slowed."""
        app = App(DemoSource(), 110, 34, demo=True)
        app.receive(app.source.sample())
        text = lambda: "\n".join("".join(ch for ch, _ in row) for row in app.draw().cells)
        app.key("r")
        self.assertIn("왜 느렸나", text())
        while not any(p.name == "clang" for p in app.past.sample.procs):
            app.key("tab")
        here = app.past.where
        app.key("w")
        said = text()
        for word in ("왜 느렸나", time.strftime("%H:%M:%S", time.localtime(app.past.sample.at)), "clang", "지금은 모두 꺼졌어요", "돌아가기"):
            self.assertIn(word, said)
        for word in ("느리게", "끄기", "그 프로그램으로"):
            self.assertNotIn(word, said)
        for key in ("x", "s", "f", "g", "b", "c", "p", "enter"):
            app.key(key)
            self.assertEqual((app.mode, app.target, app.selected), ("why", None, None))
        app.receive(app.source.sample())
        self.assertIn("clang", text())
        app.key("esc")
        self.assertEqual((app.mode, app.past.where), ("back", here))
        app.key("w")
        app.key("left")
        self.assertEqual(app.mode, "back")
        self.assertLess(app.past.where, here)
        app.key("w")
        row = next(i for i, r in enumerate(app.reasons()) if any(name == "Browser" for name, *_ in r.who))
        for _ in range(row):
            app.key("down")
        self.assertIn("지금도 도는 것", text())
        app.key("enter")
        self.assertEqual((app.mode, app.past, app.world.creatures[app.selected].proc.app), ("watch", None, "Browser"))
        app.key("esc")
        app.key("r")
        app.key("w")
        app.key("d")                                                            # Other features come back to now
        self.assertEqual((app.mode, app.past), ("diary", None))

    @mock.patch("os.getpid", lambda: 999)            # In a container our own number may be one of the made-up ones
    def test_starting_with_something_to_find(self):
        for word, want in (("3000", "dev-server"), (":5432", "postgres"), ("dev-server", "dev-server"), ("99999", None), ("worker", None)):
            app = App(DemoSource(), 110, 34, demo=True)
            app.seek(word)
            self.assertIn(word, "".join(ch for row in app.draw().cells for ch, _ in row))
            app.receive(app.source.sample())
            self.assertEqual(app.mode, "watch" if want else "search", word)
            self.assertEqual(app.world.creatures[app.selected].proc.title if app.selected else None, want)
        app = App(DemoSource(), 110, 34, demo=True)
        app.seek("3000")
        app.key("back")                                                         # Once the user types, it doesn't jump
        app.receive(app.source.sample())
        self.assertEqual((app.mode, app.query), ("search", "300"))
        us = [replace(proc(os.getpid(), "bowltop.py", ppid=3), args="bowltop shop"), replace(proc(3, "zsh"), args="zsh -c 'bowltop shop'"),
              replace(proc(4, "node"), args="node shop.js"), replace(proc(5, "a"), args="a 3000"), replace(proc(6, "b"), ports=(3000,))]
        self.assertEqual([p.pid for p in exact("shop", us[:3], us)], [4])
        self.assertEqual([p.pid for p in exact("zsh", [us[1]], us)], [3])       # Unless it is what was asked for
        first = replace(proc(1, "init"), args="init sh -c 'bowltop shop'")
        self.assertEqual(exact("shop", [first, *us[:2]], [first, us[0], replace(us[1], ppid=1)]), [])
        self.assertEqual([p.pid for p in exact(":3000", us, us)], [6])
        self.assertEqual(exact("3000", us[:4], us), [])
        self.assertRegex(listing(DemoSource(), "3000"), r"^ *\d+  dev-server :3000  \d+MB  .+$")
        self.assertEqual(listing(DemoSource(), "nosuch"), "")

    def test_a_port_nobody_here_has(self):
        """Whether it is free is what was asked. One held by another user can't be seen, so it isn't called free."""
        source = DemoSource()
        self.assertEqual(nothing(source, "nosuch"), tr("bowltop: no such program"))
        self.assertEqual(nothing(source, "99999"), tr("bowltop: no such program"))
        self.assertIn(tr("Port {port} is free", port=9999), nothing(source, "localhost:9999"))
        source.vacant = lambda port: False
        self.assertIn(tr("Port {port} is taken by something not seen here, maybe another user's", port=9999), nothing(source, "9999"))
        source.vacant = lambda port: None
        self.assertEqual(nothing(source, "80"), tr("bowltop: no such program"))

    @unittest.skipIf(WINDOWS, "Windows shows every port")
    def test_whether_a_port_is_free(self):
        from src.unix import UnixSource
        vacant = lambda port: UnixSource.vacant(None, port)
        for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET, "")):
            with socket.socket(family) as s:
                s.bind((host, 0))
                s.listen()
                port = s.getsockname()[1]
                self.assertIs(vacant(port), False)
            self.assertIs(vacant(port), True)

    def test_a_wrong_option_is_named_in_a_line_or_two(self):
        for words, told in ((["--thme", "light"], "--theme"), (["--fps", "x"], "--fps"), (["--zzzz"], "--zzzz")):
            with mock.patch.object(sys, "argv", ["bowltop", *words]), mock.patch.object(sys, "stderr", io.StringIO()) as said, self.assertRaises(SystemExit) as end:
                main()
            self.assertEqual(end.exception.code, 2)
            self.assertIn(told, said.getvalue())
            self.assertLessEqual(said.getvalue().count("\n"), 3)

    def test_what_cannot_be_read_is_told_in_a_line(self):
        for words in (["--why"], ["node"]):
            with mock.patch.object(sys, "argv", ["bowltop", *words]), mock.patch.object(sys, "stderr", io.StringIO()) as said, mock.patch("src.app.time.sleep"), \
                    mock.patch("src.app.RealSource.sample", side_effect=subprocess.TimeoutExpired("ps", 5)), mock.patch("src.app.RealSource.watch_net"), mock.patch.object(sys, "stdout", io.StringIO()):
                self.assertEqual(main(), 1, words)
            self.assertEqual(said.getvalue().count("\n"), 1, said.getvalue())

    def test_words_measure_the_network_too(self):
        source = mock.Mock(sample=lambda: Sample([], 0, 0))
        with mock.patch("src.app.time.sleep"):
            spell(source, False)
        source.watch_net.assert_called_once_with()
        source.close.assert_called_once_with()

    def test_the_way_to_start_the_tray_is_not_offered(self):
        with mock.patch.object(sys, "argv", ["bowltop", "--bar", "stop"]), mock.patch.object(sys, "stderr", io.StringIO()) as said, self.assertRaises(SystemExit):
            main()
        self.assertIn("on, off", said.getvalue())
        self.assertNotIn("stay", said.getvalue())

    def test_small_ones_that_kept_the_disk_busy_are_noted(self):
        uid = DemoSource().uid
        many = [proc(1000 + i, f"app{i}", mb=500, cpu=20, uid=uid) for i in range(400)]
        busy = [replace(proc(5000, "backup", mb=1, uid=uid), disk=(3e8, 0.0)), replace(proc(5001, "sync", mb=1, uid=uid), net=(5e6, 0.0)), replace(proc(5002, "render", mb=1, uid=uid), gpu=90.0)]
        tape = Tape(uid)
        tape.add(Sample([*many, *busy], 0, 0), time.time())
        self.assertLessEqual({"backup", "sync", "render"}, {p.name for p in tape.show(0).procs})

    def test_words_only_tell_what_the_system_is_at(self):
        source = DemoSource()
        source.sample = lambda: Sample([proc(5, "mds_stores", cpu=300), proc(6, "mine", cpu=200)], 0, 0)
        said = spell(source, True).splitlines()
        self.assertEqual([("인덱싱" in line) for line in said if "PID" in line][:2], [True, False])

    @mock.patch("os.cpu_count", lambda: 10)
    def test_there_and_back(self):
        app = App(DemoSource(), 110, 34, demo=True)
        app.key("r")
        self.assertEqual(app.mode, "watch")                                     # Nothing noted yet
        app.receive(app.source.sample())
        app.key("ㄱ")
        self.assertEqual((app.mode, app.past.where), ("back", len(app.tape.frames) - 1))
        for _ in range(20):
            if any(p.name == "clang" for p in app.past.sample.procs):
                break
            app.key("tab")
        text = "\n".join("".join(ch for ch, _ in row) for row in app.draw().cells)
        for word in ("지난 시간", "분 전", "clang", "지금은 없음"):
            self.assertIn(word, text)
        self.assertTrue(all(c.state == "swim" for c in app.past.creatures.values()))
        self.assertFalse(any(c.proc.name == "clang" for c in app.world.creatures.values()))
        here = app.past.where
        app.key("x")                                                            # What is past can't be caught
        self.assertEqual((app.mode, app.target), ("back", None))
        app.key("left")
        self.assertLess(app.past.where, here)
        app.key(("click", 0, app.top))
        self.assertEqual(app.past.where, 0)
        app.key("left")
        app.receive(app.source.sample())
        self.assertEqual(app.past.where, 0)
        app.key("esc")
        self.assertEqual((app.mode, app.past), ("watch", None))

    def test_every_size(self):
        for cols, rows in ((110, 34), (80, 24), (60, 16), (46, 14), (200, 60)):
            app = App(DemoSource(), 110, 34, demo=True)
            app.receive(app.source.sample())
            app.key("r")
            app.resize(cols, rows)
            for key in ("tab", "tab", "left", "up", "up", "right", "down", "backtab"):
                app.key(key)
                app.tick(0.1)
                for row in app.draw().cells:
                    self.assertEqual(sum(char_width(ch) if ch else 0 for ch, _ in row), cols, (cols, rows, key))

    def test_shell_closing_while_looking_back(self):
        app, now = App(DemoSource(), 100, 30, demo=True, seed=1), time.time()
        shell, other = proc(7011, "zsh", uid=app.source.uid), proc(7012, "clang", cpu=150, uid=app.source.uid)
        for i in range(8):
            app.tape.add(Sample([other], 8 << 30, 16 << 30), now - (8 - i) * 5)
        app.receive(Sample([shell, other], 8 << 30, 16 << 30))
        app.show(shell)
        app.key("o")
        app.key("r")
        app.key("left")
        self.assertEqual(app.past.only, {shell.key})
        app.receive(Sample([other], 8 << 30, 16 << 30))
        self.assertEqual((app.only, app.past.only), (None, None))
        self.assertIn(other.key, app.past.creatures)
