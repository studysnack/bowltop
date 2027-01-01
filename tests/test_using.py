"""Keys, panels, finding and killing. Tests that really kill something only touch a sleep started right here"""
import os
import re
import shlex
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from pathlib import Path
from dataclasses import replace
from unittest import mock

from tests.common import finish_off, HERE, proc, unix, WINDOWS, WINE
from src import dots
from src import procs
from src import why
from src.draw import width
from src.app import App, parse_keys, run
from src.lang import tr
from src.only import Want, number
from src import fish as art
from src.fish import COATS, sprite
from src.diary import Diary, Entry
from src.mac import NetMeter
from src.procs import DemoSource, Proc, RealSource, Sample, descendants
from src.season import season
from src.term import browse

if not WINDOWS:
    import pty
    import resource


class Handy(unittest.TestCase):
    def app(self, cols: int, rows: int) -> App:
        app = App(DemoSource(), cols, rows, demo=True, seed=1)
        app.receive(app.source.sample())
        app.draw()
        return app

    def test_caps_lock(self):
        app = self.app(100, 30)
        app.key("X")
        self.assertEqual(app.mode, "net")
        app.key("esc")
        app.key("/")
        app.key("X")
        self.assertEqual(app.query, "X")                        # Typed text stays as is
        app.key("esc")
        app.key("Q")
        self.assertTrue(app.quit)

    def test_narrow_windows_keep_the_way_to_help(self):
        app = self.app(60, 18)
        for _ in range(2):                                      # With and without a selection
            last = "".join(ch for ch, _ in app.draw().cells[-1])
            self.assertIn("? ", last)
            self.assertIn("x ", last)
            app.key("down")

    def test_a_closed_pipe_is_not_an_error(self):
        done = subprocess.run(f"{shlex.quote(sys.executable)} bowltop.py --demo --why | true", shell=True, capture_output=True, cwd=Path(__file__).resolve().parent.parent) if os.name != "nt" else None
        self.assertEqual(done.stderr if done else b"", b"")


class Fishing(unittest.TestCase):
    def test_picked_one_ends_before_enter(self):
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        app.receive(app.source.sample())
        app.key("x")
        app.key(" ")
        with mock.patch.object(app, "basketful", lambda: []):
            app.key("enter")
        self.assertEqual((app.mode, app.basket), ("net", set()))

    def test_found_by_its_whole_folder(self):
        for home in ("/home/kim", ""):                           # Empty when it is /, as in some containers
            with mock.patch("src.app.HOME", home), mock.patch("src.only.HOME", home), mock.patch("src.procs.HOME", home):
                app = App(DemoSource(), 110, 32, demo=True, seed=3)
                app.receive(app.source.sample())
                place = next(place for p in app.everyone() if (place := app.source.folder(p)))
                short = [p.pid for p in app.search("~" + place[len(home):])]
                self.assertTrue(short)
                for word in (place, place + "/"):
                    self.assertEqual([p.pid for p in app.search(word)], short)
                    app.seek(word)
                    self.assertEqual([p.pid for p in app.matches()], short)
                self.assertEqual(app.search("~" + place.rsplit("/", 1)[1]), [])          # ~foo is not a folder in the home folder
                self.assertLess(len(app.search("~")), len(app.everyone()))
                if home:
                    self.assertLessEqual(set(short), {p.pid for p in app.search("~")})
                with mock.patch("src.app.WINDOWS", True):
                    app.seek(place.replace("/", "\\"))
                    self.assertEqual([p.pid for p in app.matches()], short)

    def test_a_child_that_stays_slow_is_not_forgotten(self):
        source = RealSource()
        top, kid = (replace(p, uid=source.uid) for p in (proc(50, "a"), proc(51, "b", ppid=50)))

        def act(now):
            if now.pid == 51:
                raise PermissionError
        with mock.patch.object(source, "again", lambda: [top, kid]):
            self.assertIsNone(source._with_kin(top, act, True))
            self.assertTrue(source._with_kin(top, act, False))

    def test_slows_all_or_nobody(self):
        """If the one picked can't be slowed, its children would stay slow with nothing to remember them by."""
        source = RealSource()
        top, kid = (replace(p, uid=source.uid) for p in (proc(50, "a"), proc(51, "b", ppid=50)))
        for second, why in (([top, kid], PermissionError), ([replace(kid, ppid=1)], None)):        # Not allowed, and gone a moment later
            done = []

            def act(now):
                if now.pid == 50 and why:
                    raise why
                done.append(now.pid)
            with mock.patch.object(source, "again", side_effect=[[top, kid], second, second]):
                self.assertTrue(source._with_kin(top, act, True))
            self.assertEqual(done, [])

    def test_ports_stay_with_their_process(self):
        """They are read every few seconds, and another process may get the number meanwhile."""
        source = RealSource()
        source.ports = {70: (3000,)}
        old, new = proc(70, "node", start=1000.0), proc(70, "cc", start=2000.0)
        with mock.patch.object(source, "extras"), mock.patch.object(source, "mark", lambda ps: ps), mock.patch.object(source, "_read_commands"), mock.patch.object(source, "inside", return_value={}):
            for now, want in ((old, (3000,)), (old, (3000,)), (new, ())):
                with mock.patch.object(source, "read", return_value=[now]):
                    self.assertEqual(source.sample().procs[0].ports, want)
            source.ports = {70: (4000,)}                         # Read again
            with mock.patch.object(source, "read", return_value=[new]):
                self.assertEqual(source.sample().procs[0].ports, (4000,))

    @unittest.skipUnless(sys.platform == "darwin", "macOS")
    def test_ps_that_fails_is_not_an_empty_computer(self):
        """It would look as if everything had ended, and what was paused would be forgotten."""
        from src import mac
        with mock.patch("src.mac.subprocess.run", return_value=mock.Mock(stdout=b"", returncode=1)):
            self.assertRaises(OSError, mac.run_ps)

    def test_a_second_batch_does_not_forget_the_first(self):
        app = App(DemoSource(), 110, 32, seed=3)
        uid = app.source.uid
        npm, node, other = replace(proc(500, "npm"), uid=uid, orphan=True), replace(proc(501, "node", ppid=500), uid=uid, ports=(3000,)), replace(proc(502, "editor"), uid=uid)
        now = replace(app.source.sample(), procs=[npm, node, other])
        app.source.sample = lambda: now
        app.source.kill_all = lambda procs, force=False: {p.key: None for p in procs}
        app.receive(now)
        for p in (npm, other):
            app.caged, app.action = [p], "net"
            app.cast()
        app.haul = (app.haul[0], app.haul[1] - 7, app.haul[2])
        app.tick(0.1)
        self.assertEqual((app.escaped, app.under), ({npm.key, other.key}, {}))

    def test_what_became_a_database_is_left_alone(self):
        """A shell may turn into another program and keep its number."""
        app = App(DemoSource(), 110, 32, seed=3)
        uid, asked = app.source.uid, []
        npm, shell = replace(proc(500, "node", ppid=400), uid=uid, task="npm run dev"), replace(proc(501, "sh", ppid=500), uid=uid)
        sample = lambda *more: replace(DemoSource().sample(), procs=list(more))
        app.source.kill = lambda p, force=False: None
        app.source.kill_all = lambda procs, force=False: asked.extend(procs) or {p.key: None for p in procs}
        app.receive(sample(npm, shell))
        app.target, app.action, app.force = npm, "kill", False
        app.cast()
        base = replace(proc(501, "postgres"), uid=uid, ports=(5432,))
        app.receive(sample(base))
        app.under = {k: (ps, force, gone - 2, asked) for k, (ps, force, gone, asked) in app.under.items()}
        app.receive(sample(base))
        self.assertEqual((asked, app.under), ([], {}))

    def test_told_as_soon_as_all_are_gone(self):
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        app.receive(app.source.sample())
        for key in ("x", " ", "enter", "down"):
            app.key(key)
        app.asked_at -= 1
        app.key("enter")
        app.haul = (app.haul[0], app.haul[1] - 2.5, app.haul[2])              # Well before the 6 seconds it waits for stubborn ones
        app.tick(0.1)
        self.assertTrue(app.haul)                                # The last sample is from before, so nobody knows yet
        app.source.procs = [p for p in app.source.procs if p.key not in app.haul[0]]
        app.receive(app.source.sample())
        app.tick(0.1)
        self.assertIsNone(app.haul)
        self.assertIn("껐어요", app.message)

    def test_says_when_a_server_is_left_behind(self):
        app = App(DemoSource(), 110, 32, seed=3)
        uid = app.source.uid
        shell, server = replace(proc(500, "zsh", ppid=400), uid=uid), replace(proc(501, "node", ppid=500), uid=uid, ports=(3000,))
        alone = replace(proc(502, "sleep", ppid=400), uid=uid)
        sample = lambda *more: replace(app.source.sample(), procs=list(more))
        app.receive(sample(replace(shell, orphan=True), server))         # Already so when the aquarium was opened. The first screen tells about those
        self.assertNotIn(":3000", app.message)
        app.receive(sample(shell, server, alone))
        app.receive(sample(shell, server, replace(alone, orphan=True)))         # Holds no port
        self.assertNotIn(":3000", app.message)
        for other in (replace(alone, name="redis-server", ports=(6379,)), replace(alone, ports=(60123,))):         # A database may be left on purpose, and a port from the system is no server
            app.receive(sample(shell, server, other))
            app.message = ""
            app.receive(sample(shell, server, replace(other, orphan=True)))
            self.assertEqual(app.message, "")
        app.receive(sample(replace(shell, orphan=True), server))         # The shell is the orphan, but the server is what matters
        self.assertIn("node :3000", app.message)
        self.assertLessEqual(width(app.message), 76)
        app.receive(sample(shell, server))
        app.key("away")
        app.receive(sample(replace(shell, orphan=True), server))
        self.assertGreater(app.message_until, time.monotonic() + 3600)          # Still there when the user comes back
        app.key("here")
        self.assertLess(app.message_until, time.monotonic() + 31)

    def test_a_kind_is_not_looked_for_in_commands(self):
        app = App(DemoSource(), 110, 32, seed=3)
        shell, server = replace(proc(500, "bash"), args="bash -c 'http.server'"), replace(proc(501, "node"), ports=(3000,))
        app.receive(replace(app.source.sample(), procs=[shell, server]))
        self.assertEqual([p.pid for p in app.search("server")], [501])
        self.assertEqual([p.pid for p in app.search("http.serv")], [500])

    def test_told_when_the_one_is_gone(self):
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        app.receive(app.source.sample())
        server = next(p for p in app.everyone() if 3000 in p.ports)
        app.select(app.world.creatures[server.key])
        app.key("x")
        self.assertIn("3000", "\n".join("".join(c for c, _ in row) for row in app.draw().cells[app.edge:]))         # The port, before anything is killed
        app.asked_at -= 1
        app.key("down")
        app.key("enter")
        self.assertIn(tr("{title}: killing…", title=server.title), app.message)
        app.receive(app.source.sample())
        self.assertIn(tr("{title}: killed", title=server.title), app.message)
        self.assertEqual(app.closing, {})

    def test_says_who_still_holds_the_port(self):
        """Workers of a server outlive it. Being told it was killed is not enough when the port isn't free."""
        app = App(DemoSource(), 110, 32, seed=3)
        uid = app.source.uid
        master = replace(proc(500, "gunicorn", ppid=400), uid=uid, ports=(3000,))
        workers = [replace(proc(pid, "worker", ppid=500), uid=uid, ports=(3000,)) for pid in (501, 502)]
        left = [replace(w, ppid=1, orphan=True) for w in workers]
        sample = lambda *more: replace(app.source.sample(), procs=list(more))
        for rest, told in ((left, "worker"), ([], "")):
            app.receive(sample(master, *workers))
            app.closing, app.message = {master.key: ("", master.ports, time.monotonic())}, ""
            app.receive(sample(*rest))
            self.assertIn(tr("{title}: killed", title="gunicorn"), app.message)                 # First only that. Many workers need a moment to leave
            app.message, app.freed = "", (app.freed[0], app.freed[1] - (2 if rest else 10), app.freed[2])
            app.receive(sample(*rest))
            self.assertEqual(("3000" in app.message, told in app.message), (bool(rest), True))
            self.assertIsNone(app.freed)
            self.assertLessEqual(width(app.message), 76)
        app.receive(sample(master))
        app.closing = {master.key: ("", master.ports, time.monotonic())}
        app.receive(sample())
        again = replace(master, pid=600, start=time.time())
        app.freed = (app.freed[0], app.freed[1] - 2, app.freed[2])
        app.receive(sample(replace(again, ports=())))            # Its port isn't known yet
        self.assertIsNotNone(app.freed)
        app.receive(sample(again))                               # Something starts it again by itself
        self.assertIn(tr("{title} :{port}: started again", title="gunicorn", port=3000), app.message)

    def test_says_when_the_server_under_npm_stays(self):
        """npm has no port of its own, so the one under it has to be watched."""
        for word in ("space", ""):                               # Together with others, and alone
            app = App(DemoSource(), 110, 32, seed=3)
            uid = app.source.uid
            npm, node = replace(proc(500, "npm", ppid=1), uid=uid, orphan=True), replace(proc(501, "node", ppid=500), uid=uid, ports=(3000,))
            sample = lambda *more: replace(app.source.sample(), procs=list(more))
            app.source.sample = lambda now=app.source.sample(): now
            app.source.kill = lambda p, force=False: None
            app.source.kill_all = lambda procs, force=False: {p.key: None for p in procs}
            app.receive(sample(npm, node))
            if word:
                app.caged, app.action = [npm], "net"
                app.cast()
                self.assertEqual(app.haul[2], {3000})
            else:
                app.target, app.action, app.force = npm, "kill", False
                app.cast()
                app.receive(sample(replace(node, ppid=1, orphan=True)))
                for _ in range(2):                               # First it is asked too, and only if that doesn't help we say so
                    self.assertNotIn("3000", app.message)
                    app.freed = (app.freed[0], app.freed[1] - 2, app.freed[2])
                    app.under = {k: (left, force, gone - 2, asked) for k, (left, force, gone, asked) in app.under.items()}
                    app.receive(sample(replace(node, ppid=1, orphan=True)))
                self.assertIn("3000", app.message)
                self.assertIn("node", app.message)

    def test_what_npm_started_goes_too(self):
        """On Windows nothing tells them that npm was closed."""
        for how in ("kill", "net"):
            for task, base, meant in (("npm run dev", "node", [501, 502]), ("npm run dev", "mongod", [501]), ("", "node", [])):
                app = App(DemoSource(), 110, 32, seed=3)
                uid, asked = app.source.uid, []
                npm = replace(proc(500, "node", ppid=400), uid=uid, task=task)
                kids = [replace(proc(501, "cmd", ppid=500), uid=uid), replace(proc(502, base, ppid=501), uid=uid, ports=(3000,))]
                sample = lambda *more: replace(DemoSource().sample(), procs=list(more))
                app.source.sample = lambda now=app.source.sample(): now
                app.source.kill = lambda p, force=False: None
                app.source.kill_all = lambda procs, force=False: asked.append([p.pid for p in procs]) or {p.key: None for p in procs}
                app.receive(sample(npm, *kids))
                app.target, app.caged, app.action, app.force = npm, [npm], how, False
                self.assertEqual(app.company([npm]), (len(meant), 2 - len(meant)))
                app.mode = "confirm"
                text = "\n".join("".join(c for c, _ in row) for row in app.draw().cells)
                self.assertEqual(tr("Child processes that will be killed too: {count}", count=len(meant)) in text.replace("\0", ""), bool(meant), text)
                app.cast()
                asked.clear()
                app.receive(sample(npm, *kids))
                left = [replace(kids[0], ppid=0, orphan=True), kids[1]]
                app.receive(sample(*left))
                self.assertEqual(asked, [])                      # They may be on their way out
                app.under = {k: (ps, force, gone - 2, asked) for k, (ps, force, gone, asked) in app.under.items()}
                app.receive(sample(*left))
                self.assertEqual(asked, [meant] if meant else [], (how, task, base))
                self.assertEqual(app.under, {})

    def test_what_starts_others(self):
        for name, task, want in (("node", "npm run dev", True), ("npm run dev", "", True), ("bun", "bun run dev", True), ("node", "server.js", False), ("bun", "server.ts", False), ("zsh", "", False)):
            self.assertEqual(replace(proc(5, name), task=task).starter, want, (name, task))

    def test_one_that_stayed_takes_nobody_along_later(self):
        app = App(DemoSource(), 110, 32, seed=3)
        npm, node = replace(proc(500, "node", ppid=400), uid=app.source.uid, task="npm run dev"), replace(proc(501, "node", ppid=500), uid=app.source.uid, ports=(3000,))
        sample = replace(app.source.sample(), procs=[npm, node])
        app.source.sample = lambda: sample
        app.source.kill = lambda p, force=False: None
        app.receive(sample)
        app.target, app.action, app.force = npm, "kill", False
        app.cast()
        self.assertTrue(app.under)
        app.world.creatures[npm.key].since = 7
        app.tick(0.1)
        self.assertIn(npm.key, app.escaped)
        self.assertEqual(app.under, {})

    def test_a_port_number_is_not_looked_for_in_commands(self):
        app = App(DemoSource(), 110, 32, seed=3)
        server, other = replace(proc(500, "node"), ports=(3000,)), replace(proc(501, "tail"), args="tail -n 3000 log")
        app.receive(replace(app.source.sample(), procs=[server, other]))
        self.assertEqual([p.pid for p in app.search("3000")], [500])
        app.receive(replace(app.source.sample(), procs=[other]))
        self.assertEqual([p.pid for p in app.search("3000")], [501])             # Better than nothing

    def test_finds_by_address(self):
        """As a server prints it and as the browser shows it."""
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        app.receive(app.source.sample())
        for text in ("localhost:3000", "http://localhost:3000/", "https://127.0.0.1:3000/a/b?c=1#d", "http://[::1]:3000", "0.0.0.0:3000", ":3000"):
            self.assertTrue(all(3000 in p.ports for p in app.search(text)) and app.search(text), text)
        for text in ("redis:7", "example.com:3000", "12:30", "localhost"):          # Not an address on this computer, or no port in it
            self.assertIsNone(number(text), text)

    def test_says_which_container_was_found(self):
        app = App(DemoSource(), 80, 24, demo=True, seed=3)
        app.receive(app.source.sample())
        app.seek("web")
        self.assertIn("Docker · web", "\n".join("".join(c for c, _ in row) for row in app.draw().cells))

    def test_knows_when_the_terminal_is_shared(self):
        app = App(DemoSource(), 110, 32, seed=3)
        me = replace(proc(os.getpid(), "python3", ppid=60), tty="5")
        shell, job, other = replace(proc(60, "zsh"), tty="5"), replace(proc(61, "node", ppid=60), tty="5"), replace(proc(62, "node"), tty="6")
        ours = replace(proc(63, "ps", ppid=os.getpid()), tty="5")
        with mock.patch.object(app.source, "hosts", lambda procs: {60, os.getpid()}):
            self.assertFalse(app.crowded([me, shell, other, ours]))
            self.assertTrue(app.crowded([me, shell, other, ours, job]))

    def test_family_of_a_number_that_went_to_another(self):
        """Its children are strangers, so they must not be slowed along with it."""
        source = RealSource()
        old, new, kid = proc(50, "a", start=1.0), proc(50, "b", start=9.0), proc(51, "c", ppid=50, start=9.5)
        mine = [replace(p, uid=source.uid) for p in (old, new, kid)]
        with mock.patch.object(source, "again", lambda: mine[1:]):
            self.assertEqual([p.pid for p in source.kin(mine[0])], [50])
            self.assertEqual([p.pid for p in source.kin(mine[1])], [50, 51])
        with mock.patch.object(source, "again", side_effect=OSError):
            self.assertTrue(source._with_kin(mine[0], lambda now: self.fail(), False))         # Doing it to the parent alone would leave the children slow for good

    def test_nothing_left_to_undo_for_what_has_ended(self):
        from src.lang import tr
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        gone, stuck = proc(50, "a"), proc(51, "b")
        app.slowed = {p.key: p for p in (gone, stuck)}
        with mock.patch.object(app.source, "slow", lambda p, on: tr("It's already gone") if p is gone else "x"):
            app.restore()
        self.assertEqual(list(app.slowed), [stuck.key])

    def app(self):
        app = App(DemoSource(), 100, 30, demo=True, seed=1)
        app.receive(app.source.sample())
        return app

    def pick(self, app, name):
        for key in ["/", *name, "enter"]:
            app.key(key)
        self.assertEqual(app.world.creatures[app.selected].proc.name, name)
        return app.selected

    def test_needs_a_yes(self):
        app = self.app()
        key = self.pick(app, "Notes")
        for no in ("n", "esc", "q", "enter", "tab"):
            app.mode = "watch"
            app.key("x")
            app.asked_at -= 1
            app.key(no)
            self.assertNotEqual(app.world.creatures[key].state, "hooked", no)
            self.assertFalse(app.quit)
        app.key("x")
        app.key("enter")
        app.asked_at -= 1
        app.key("enter")                                    # The default is not to kill
        self.assertEqual(app.mode, "watch")
        self.assertNotEqual(app.world.creatures[key].state, "hooked")
        app.key("x")
        app.key("y")                                        # A y right after the question is ignored
        self.assertEqual(app.mode, "confirm")
        app.asked_at -= 1
        app.key("ㅛ")
        self.assertEqual(app.world.creatures[key].state, "hooked")
        app.receive(app.source.sample())
        self.assertEqual(app.world.creatures[key].state, "caught")
        for _ in range(40):
            app.tick(0.1)
        self.assertEqual(app.world.caught, 1)

    def test_freeze_and_thaw(self):
        app = self.app()
        key = self.pick(app, "Music")
        app.key("f")
        app.asked_at -= 1
        app.key("enter")                                    # The default is not to kill
        self.assertFalse(app.world.creatures[key].proc.stopped or app.iced)
        app.key("ㄹ")
        app.asked_at -= 1
        app.key("y")
        app.receive(app.source.sample())
        c = app.world.creatures[key]
        self.assertTrue(c.proc.stopped and app.iced and c.state != "hooked")
        app.key("f")                                        # Thawing doesn't ask
        self.assertEqual(app.mode, "watch")
        app.receive(app.source.sample())
        self.assertFalse(app.world.creatures[key].proc.stopped)
        app.source.freeze(c.proc, True)                      # If it stops again after thawing, say so
        app.thawed[key] -= 2
        app.receive(app.source.sample())
        self.assertIn("fg", app.message)

    def test_paused_twice_before_it_shows(self):
        """Windows counts each pause, so a second one would outlast going on."""
        app = self.app()
        self.pick(app, "Music")
        app.key("f")
        app.asked_at -= 1
        app.key("y")
        app.source.freeze = mock.Mock(return_value=None)
        app.key("f")
        self.assertEqual((app.mode, app.source.freeze.call_args.args[1], app.iced), ("watch", False, {}))

    def test_family(self):
        app = self.app()
        self.pick(app, "python3")
        self.assertIn("부모 bash", "".join(c[0] for c in app.draw().cells[-3]))
        app.key("p")
        me = app.world.creatures[app.selected]
        self.assertEqual(me.proc.name, "bash")
        self.assertIn("python3", {child.proc.name for parent, child in app.world.family(me.key) if parent is me})
        app.key("p")
        self.assertIn("시스템", app.message)

    def test_find_by_port(self):
        app = self.app()
        for query in ("3000", ":3000"):
            app.key("/")
            for c in query:
                app.key(c)
            self.assertEqual(app.matches()[0].name, "dev-server")
            app.key("enter")
            text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
            self.assertIn("포트 3000", text)
            self.assertIn("dev-server :3000", text)
            self.assertIn("./dev-server --port 3000 --watch", text)
        app.key("/")
        for c in "epochs":                                  # Also finds words inside the command
            app.key(c)
        self.assertEqual([p.title for p in app.matches()], ["train.py"])

    def test_paste(self):
        """Pasted text is looked for. It never presses keys, whatever is in it."""
        app = self.app()
        query = lambda: (app.mode, app.query)
        for text, want in (("http://localhost:3000/x?y=1", "http://localhost:3000/x?y=1"), ("  ➜  Local:   http://localhost:5173/\n  ➜  Network: use --host", "http://localhost:5173/"),
                           ("\n dev-server \n", "dev-server"), ("q", "q"), ("가\x1b[A" + "x" * 99, "가[A" + "x" * 57)):
            app.key(("paste", text))
            self.assertEqual(query(), ("search", want))
            app.key("esc")
        app.key(("paste", " \n"))
        self.assertEqual(app.mode, "watch")
        for key in ("/", ("paste", "localhost:"), ("paste", "3000")):
            app.key(key)
        self.assertEqual((app.query, app.matches()[0].name), ("localhost:3000", "dev-server"))
        app.key("esc")
        for key in ("o", *"node", ",", ("paste", "bash")):
            app.key(key)
        self.assertEqual(query(), ("only", "node,bash"))
        app.key("esc")
        self.pick(app, "dev-server")
        app.key("x")
        app.asked_at -= 1
        app.key(("paste", "y\ny\n"))                        # Not an answer
        self.assertEqual((app.mode, app.closing), ("confirm", {}))

    def test_editing_what_is_typed(self):
        app = self.app()
        for mode in "/o":
            app.key(mode)
            app.query = "~/src/web app"
            for want in ("~/src/web ", "~/src/", "~/", "", ""):
                app.key("word")
                self.assertEqual(app.query, want)
            app.key("a")
            app.key("wipe")
            self.assertEqual(app.query, "")
            app.query = "x" * 55 + "끝"
            for cols in (40, 80):                           # The end stays in sight
                app.resize(cols, 24)
                self.assertIn("끝▏", "".join(c[0] for line in app.draw().cells for c in line))
            app.key("esc")

    def test_narrow_windows_say_everything(self):
        """What to do and what to watch out for isn't cut short, and Enter stays in the hints."""
        app = self.app()
        text = lambda: "\n".join("".join(c[0] for c in line) for line in app.draw().cells[app.edge:])
        app.resize(44, 16)
        for key in "/o":
            app.key(key)
            self.assertIn("Enter", text().splitlines()[-1])
            app.key("esc")
        app.key("w")
        tip = app.reasons()[0].tip
        self.assertGreater(width(tip), 40)
        self.assertIn(tip.replace(" ", ""), re.sub(r"\s", "", text()))
        app.key("esc")
        for key in ("o", *"~/a/long/way/down/to/web"):
            app.key(key)
        self.assertIn("…/web", text())
        app.key("esc")
        whale = next(p for p in app.everyone() if p.virtual)
        app.show(whale)
        app.key("x")
        self.assertIn(app.warning([whale]).replace(" ", ""), re.sub(r"\s", "", text()))

    def test_what_is_killed_is_at_work_itself(self):
        app = self.app()
        app.key("x")
        app.cursor = next(i for i, g in enumerate(app.catch()) if g[0].startswith("dev-server"))
        app.point = app.catch()[app.cursor][:2]
        app.key("enter")
        text = "".join(c[0] for line in app.draw().cells for c in line)
        self.assertIn("지금 일하고 있어요", text)

    def test_keys_in_the_list_of_ended_programs(self):
        """They are about the row pointed at, not the fish picked before the list was opened."""
        app = self.app()
        before = self.pick(app, "Notes")
        server = next(p for p in app.everyone() if p.name == "dev-server")
        gone = proc(99999, "gone", start=time.time() - 100)
        now = time.time()
        app.diary = Diary(501)
        app.diary.update([server, gone], now - 50, set())
        app.diary.opened = server.start
        app.diary.update([server], now, set())
        rows = [e.proc.name for e in app.diary.rows()]
        self.assertEqual(set(rows), {"dev-server", "gone"})
        for key in "sfbp":
            app.key("d")
            app.cursor = rows.index("gone")
            app.key(key)
            self.assertEqual((app.mode, app.message, app.slowed, app.world.bells), ("diary", "이미 끝난 프로세스예요", {}, set()))
            app.key("esc")
        app.key("d")
        app.cursor = rows.index("gone")
        app.key("x")                                        # Nothing to kill there, so the whole list
        self.assertEqual(app.mode, "net")
        app.key("esc")
        app.selected = before
        app.key("d")
        app.cursor = rows.index("dev-server")
        app.key("x")
        self.assertEqual((app.mode, app.target.name), ("confirm", "dev-server"))

    def test_diary(self):
        d = Diary(501)
        old, job, blink = proc(5, "old", start=10.0), proc(6, "job", start=1001.0, cpu=90), proc(7, "blink", start=1001.0)
        helper = Proc(**{**proc(8, "Helper", start=1001.0, path="/Applications/A.app/Contents/Helper").__dict__, "app": "A"})
        d.update([old], 1000.0, set())
        self.assertEqual(d.rows(), [])                      # What was already there is noted only when it ends
        d.update([old, job, blink, helper, proc(9, "zsh", start=1001.0)], 1002.0, set())
        d.update([old, job], 1062.0, set())
        self.assertEqual([(e.proc.name, e.how) for e in d.rows()], [("job", "")])
        ended = d.update([], 1100.0, {old.key})
        self.assertEqual({(e.proc.name, e.how) for e in ended}, {("old", "껐음"), ("job", "끝남")})
        job_entry = next(e for e in d.rows() if e.proc.name == "job")
        self.assertEqual((job_entry.lived, job_entry.busy, job_entry.cpu), (99.0, 60.0, 90))
        app = self.app()
        app.diary = d
        for size in ((40, 12), (80, 24), (120, 40)):
            app.resize(*size)
            app.key("d")
            text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
            self.assertTrue("끝난 프로그램" in text and "job" in text and "껐음" in text, size)
            app.key("down")
            self.assertEqual(app.mode, "diary")
            app.key("ㅇ")
            self.assertEqual(app.mode, "watch")

    def test_history_is_kept_for_everyone(self):
        app = self.app()
        for _ in range(60):
            app.receive(app.source.sample())
        self.assertEqual({len(app.world.trails[p.key]) for p in app.everyone() if p.app == "Browser"}, {40})
        self.assertEqual(set(app.world.trails), {p.key for p in app.everyone()})
        before = [len(v) for v in app.world.trails.values()]
        self.pick(app, "Notes")                             # Bringing it in through search doesn't note it twice
        self.assertEqual(before, [len(v) for v in app.world.trails.values()])

    def test_stubborn_needs_force(self):
        app = self.app()
        key = self.pick(app, "Game")
        for force in (False, True):
            app.key("x")
            self.assertEqual(app.force, force)
            app.asked_at -= 1
            app.key("y")
            app.receive(app.source.sample())
            for _ in range(70):
                app.tick(0.1)
        self.assertNotIn(key, app.world.creatures)

    def test_start_again_what_was_killed(self):
        """The command is noted while the program is alive, because nobody can tell once it is gone."""
        app = self.app()
        key = self.pick(app, "dev-server")
        app.key("x")
        app.asked_at -= 1
        app.key("y")
        self.assertIn("다시 켤 명령은 d", app.message)
        app.receive(app.source.sample())
        for _ in range(30):
            app.tick(0.1)
        text = lambda: "\n".join("".join(ch for ch, _ in row) for row in app.draw().cells)
        app.key("d")
        self.assertRegex(text(), r"❯ \d\d:\d\d  dev-server .*껐음")
        self.assertIn("c 다시 켤 명령 복사", text())
        app.key("c")
        self.assertEqual((app.mode, app.clipboard), ("watch", f"cd {procs.HOME}/projects/dev-server && ./dev-server --port 3000 --watch"))
        self.pick(app, "encode")
        app.key("x")
        app.asked_at -= 1
        app.key("y")
        self.assertNotIn("다시 켤", app.message)                                  # Told only once
        last = next(e for e in app.diary.entries.values() if not e.end and app.recipes[e.proc.key][1])
        kept, last.proc = app.recipes[last.proc.key][1], replace(last.proc, args="")
        with mock.patch.object(app.source, "command", lambda proc: ""):         # Just before it ends, its command can no longer be read
            app.remember()
        self.assertEqual(app.recipes[last.proc.key][1], kept)
        app.source.command = lambda proc: ""                                    # One that can't be kept exact is never offered
        app.recipes = {}
        app.remember()
        app.clipboard = ""
        app.key("d")
        self.assertNotIn("명령 복사", text())
        app.key("c")
        self.assertEqual((app.clipboard, "복사하지 않았어요" in app.message), ("", True))
        self.assertLessEqual(app.recipes.keys(), app.diary.entries.keys())

    def test_net(self):
        app = self.app()
        app.key("g")
        groups = {(name, why): len(ps) for name, why, ps in app.suspects()}
        self.assertEqual(groups, {("zsh", "고아"): 3, ("dev-server :3000", "고아"): 1, ("vim", "멈춤"): 1, ("train.py", "계속 바쁨"): 1})
        app.key("enter")                                    # If none were added, ask about the one pointed at. Servers come first
        self.assertEqual((app.mode, [p.name for p in app.caged]), ("confirm", ["dev-server"]))
        app.key("esc"), app.key("g")
        app.key("down"), app.key(" ")                       # Only the second group (zsh)
        app.key("enter")
        self.assertEqual((app.mode, app.action, app.answer), ("confirm", "net", 0))
        text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
        for word in ("프로세스 3개를 끌까요", "zsh 3마리", "❯ 끄지 않기"):
            self.assertIn(word, text)
        before = len(app.source.procs)
        app.asked_at -= 1
        app.key("enter")                                    # The default is not to kill
        self.assertEqual((app.mode, len(app.source.procs)), ("watch", before))
        for key in ("g", "down", " ", "enter", "down"):
            app.key(key)
        app.asked_at -= 1
        app.key("enter")
        self.assertEqual(before - len(app.source.procs), 3)
        self.assertTrue(any(p.name == "dev-server" for p in app.source.procs) and any(p.name == "vim" for p in app.source.procs))
        app.receive(app.source.sample())
        for _ in range(100):
            app.tick(0.1)
        self.assertEqual((app.world.net, app.world.netted), (None, {}))
        self.assertFalse(any(c.proc.name == "zsh" and c.proc.orphan for c in app.world.creatures.values()))
        app.haul = (app.haul[0], app.haul[1] - 10, app.haul[2])
        app.tick(0.1)
        self.assertEqual(app.world.caught, 3)
        self.assertIn("3개를 껐어요", app.message)

    def test_net_kills_are_noted_as_killed(self):
        app = self.app()
        for key in ("g", "enter", "down"):
            app.key(key)
        app.asked_at -= 1
        app.key("enter")
        app.receive(app.source.sample())
        self.assertEqual([(e.proc.name, e.how) for e in app.diary.rows()], [("dev-server", "껐음")])
        app.haul = (app.haul[0], app.haul[1] - 10, app.haul[2])
        app.tick(0.1)
        self.assertEqual(app.message, "dev-server :3000: 껐어요")          # Only one, so by its name
        app.key("d")
        self.assertIn("dev-server :3000", "".join(c for row in app.draw().cells[app.edge:] for c, _ in row))

    def test_season_changes_at_midnight(self):
        app = self.app()
        app.world.day, app.world.season = (0, 0), "없음"
        app.receive(app.source.sample())
        self.assertEqual((app.world.day, app.world.season), (time.localtime()[1:3], season(*time.localtime()[1:3])))

    def test_folder_shown_follows_the_program(self):
        app = self.app()
        self.pick(app, "Game")
        for place in ("/tmp/one", "/tmp/two"):
            with mock.patch.object(app.source, "folder", return_value=place):
                app.receive(app.source.sample())
                app.draw()
            self.assertEqual(list(app.folders.values()), [place])

    def test_numbers_are_never_cut(self):
        """162% cut to 16… reads as another number."""
        fixed = mock.patch.object(os, "cpu_count", return_value=8)                 # With many cores the same load is no reason to be slow
        fixed.start()
        self.addCleanup(fixed.stop)
        app = self.app()
        app.key("w")
        for cols in range(40, 130):
            app.resize(cols, 24)
            rows = ["".join(c[0] for c in row).rstrip() for row in app.draw().cells[app.edge:]]
            for row in rows:
                if "●" in row or "○" in row:
                    self.assertNotRegex(row, r"\d[\d.]*…|\d$", cols)
        app.resize(100, 24)
        self.assertRegex("".join(c[0] for row in app.draw().cells for c in row), r"Game \d+%   train\.py \d+%   \w+ \d+%")

    def test_what_matters_is_not_cut_when_narrow(self):
        """Being at work and the column names stay whole. Age and the note make way."""
        app = self.app()
        for cols in range(66, 100):
            app.resize(cols, 24)
            app.key("g")
            rows = ["".join(c[0] for c in row).rstrip() for row in app.draw().cells[app.edge + 2:app.edge + 6]]
            self.assertFalse([row for row in rows if row.endswith("…")], cols)
            app.key("esc")
            self.pick(app, "Browser")
            app.key("t")
            self.assertTrue("".join(c[0] for c in app.draw().cells[app.edge + 1]).rstrip().endswith("PID" if cols >= 72 else ("memory", "메모리")), cols)
            app.key("esc")

    def test_search_with_nothing_found_stays_open(self):
        app = self.app()
        for key in ("/", "z", "z", "z", "enter"):
            app.key(key)
        text = "".join(c[0] for row in app.draw().cells for c in row)
        self.assertEqual((app.mode, app.query, "Enter" in text), ("search", "zzz", False))

    def test_pointer_never_leaves_the_list(self):
        app = self.app()
        app.key("/")
        app.cursor = 99                                     # The list got shorter while pointing at its end
        rows = ["".join(c[0] for c in row) for row in app.draw().cells[app.edge:]]
        self.assertEqual((sum(row.startswith("  ❯") for row in rows), app.cursor), (1, len(app.topics()) - 1))

    def test_one_being_killed_is_not_picked_from_another_scope(self):
        app = self.app()
        game = self.pick(app, "Game")
        app.key("x")
        app.asked_at -= 1
        app.key("y")
        app.narrow([Want("Browser", exact=True)])
        self.assertIn(game, app.world.creatures)
        self.assertNotIn(game, [c.key for c in app.world.pickable()])

    def test_app_name_keeps_its_spelling(self):
        zen = replace(proc(5, "zen"), app="Zen")
        self.assertEqual((zen.title, replace(zen, name="gpu-helper").title, replace(zen, task="job.py").title), ("Zen", "gpu-helper", "job.py"))

    def test_page_keys(self):
        self.assertEqual(parse_keys("\x1b[5~\x1b[6~\x1b[3~"), (["pageup", "pagedown"], ""))
        app = self.app()
        app.key("pagedown")                                 # Does nothing outside lists
        self.assertEqual((app.mode, app.selected), ("watch", None))
        app.key("g")
        app.key("pagedown")
        self.assertEqual(app.cursor, 8)
        app.key("pageup")
        self.assertEqual(app.cursor, 0)

    def test_net_holds_everything(self):
        """Can be picked without being an orphan. Only an app's main process is added, and rows don't swap while choosing."""
        now = time.time()
        path = lambda p, app: replace(p, path=f"/Applications/{app}.app/Contents/MacOS/{p.name}", app=app)
        mine = [path(proc(10, "Zen", mb=900, start=now - 50), "Zen"), path(proc(11, "tab", mb=300, ppid=10, start=now - 40), "Zen"), proc(20, "node", mb=200, start=now - 30),
                proc(21, "node", mb=100, ppid=20, start=now - 20), proc(30, "node", mb=10, start=now - 20), replace(proc(40, "lost", mb=5, start=now - 20), orphan=True), proc(50, "root-thing", uid=0)]
        app = App(DemoSource(), 110, 32, seed=1)
        app.receive(Sample(mine, 0, 0))
        app.key("x")
        self.assertEqual([(name, why, [p.pid for p in ps]) for name, why, ps in app.catch()], [("lost", "고아", [40]), ("Zen", "", [10]), ("node", "", [20, 30])])
        app.key("a")
        self.assertEqual([p.pid for p in app.basketful()], [40])               # Adding all takes only the likely ones
        app.key("a"), app.key("down"), app.key("down"), app.key(" ")
        app.receive(Sample([replace(p, rss=p.rss * 90) if p.name == "node" else p for p in mine[:5]], 0, 0))
        self.assertEqual([g[0] for g in app.catch()], ["Zen", "node"])         # Even if it grows heavier, or one before it vanishes
        self.assertEqual((app.catch()[app.cursor][0], [p.pid for p in app.basketful()]), ("node", [20, 30]))
        text = "".join(c for row in app.draw().cells for c, _ in row)
        self.assertIn("프로세스 2개", text)
        app.key("enter")
        self.assertIn("프로세스 2개를 끌까요?", "".join(c for row in app.draw().cells for c, _ in row).replace("  ", " "))

    def test_every_terminal_gets_solid_dots(self):
        for name, version, want in (("ghostty", "1.3.1", "SOLID"), ("iTerm.app", "3.7.10", "SIXTH"), ("iTerm.app", "3.4.20", "QUARTER"), ("Apple_Terminal", "470", "QUARTER"), ("", "", "QUARTER")):
            with mock.patch.dict(os.environ, {"TERM_PROGRAM": name, "TERM_PROGRAM_VERSION": version}):
                self.assertIs(dots.pick(), getattr(dots, want), name)
        self.assertEqual((len(set(dots.SIXTH)), dots.SIXTH[1], dots.SIXTH[21], dots.SIXTH[42], dots.SIXTH[62], dots.SIXTH[63]), (64, "\U0001fb00", "▌", "▐", "\U0001fb3b", "█"))
        was = dots.GLYPHS
        self.addCleanup(dots.use, was)
        self.assertEqual([dots.QUARTER[n] for n in (0, 1, 4, 5, 16, 64, 170, 240, 255)], [" ", "▘", "▘", "▘", "▖", "▖", "▐", "▄", "█"])
        for glyphs, tall in ((dots.SIXTH, 3), (dots.SOLID, 4), (dots.QUARTER, 4), (dots.BRAILLE, 4)):
            dots.use(glyphs)
            for cols, rows in ((110, 32), (80, 24), (60, 16), (30, 8)):
                app = App(DemoSource(), cols, rows, seed=2)
                app.receive(app.source.sample())
                for key in ("", "?", "esc", "tab", "x", "esc", "r", "esc", "g", " ", "esc", "v"):
                    app.key(key) if key else None
                    for _ in range(20):
                        app.tick(0.1)
                    seen = {c for row in app.draw().cells for c, _ in row if 0x1CC00 <= ord(c or " ") <= 0x1FBFF or 0x2580 <= ord(c or " ") <= 0x259F or 0x2800 <= ord(c or " ") <= 0x28FF}
                    self.assertTrue(seen <= set(glyphs), (tall, cols, key, seen - set(glyphs)))

    def test_quarter_art(self):
        """Art for the Mac's own Terminal: rows are equally wide, dots come in pairs, and each has one eye. About as many cells as the original art."""
        was = dots.GLYPHS
        self.addCleanup(dots.use, was)
        kinds = [(f"fish/{coat}".rstrip("/"), size) for coat in COATS for size in range(5)] + [("jelly", 0), ("jelly", 1), ("crab", 0), ("crab", 1), *((kind, size) for kind in ("octopus", "seahorse") for size in range(5)),
                 *((k, 0) for k in ("snail", "slug", "puff", "turtle", "bone", "whale")), ("whale", 1)]
        dots.use(dots.SOLID)
        fine = {at: art.dots_of(*at) for at in kinds}
        dots.use(dots.QUARTER)
        for at in kinds:
            for frame in range(8):
                rows = art.bitmap(*at, frame, False)
                self.assertEqual(len({len(row) for row in rows}), 1, at)
                self.assertEqual(rows[::2], rows[1::2])
                self.assertLessEqual(len(art.underside(*at)), len(rows))
                self.assertEqual(sprite(*at, frame, False, False, False, 1, 2).w, (len(rows[0]) + 2) // 2)
            wide, tall = art.dots_of(*at)
            self.assertLessEqual(abs(wide - fine[at][0]), 1, at)
            self.assertLessEqual(abs(tall - fine[at][1]), 3, at)
            if at[0].startswith("fish") and at[1]:
                self.assertGreater(sum(map(sum, art.bitmap(*at, 0, True))), sum(map(sum, art.bitmap(*at, 0, False))), at)       # Eyes close when asleep

    def test_it_is_calm(self):
        """Easy on the eyes: slow even when busy, name tags don't tremble, and several are resting."""
        app = App(DemoSource(), 150, 40, seed=4)
        app.receive(app.source.sample())
        for _ in range(150):
            app.tick(1 / 15)
        was, signs, still, fast = {}, 0, 0, 0.0
        for i in range(15 * 20):
            app.tick(1 / 15)
            app.draw()
            for c in app.world.creatures.values():
                if c.boss is None and c.state == "swim":
                    x, sign = was.get(c.key, (c.x, c.sign))
                    fast, signs = max(fast, abs(c.x - x) * 15), signs + (sign != c.sign)
                    still += c.resting
                    was[c.key] = c.x, c.sign
        self.assertLess(fast, 6)
        self.assertLess(signs / 20 / len(was), 0.5)                            # One name tag moves less than once in 2 seconds
        self.assertGreater(still / 300 / len(was), 0.25)

    def test_nobody_rests_on_the_way_home(self):
        """When "show only this" changes the zones, it doesn't rest before reaching its own."""
        app = App(DemoSource(), 110, 32, seed=1)
        app.receive(app.source.sample())
        for _ in range(90):
            app.tick(1 / 15)
        for key in ["o", *"ter", "enter"]:
            app.key(key)
        for _ in range(15 * 25):
            app.tick(1 / 15)
        for c in app.world.creatures.values():
            if c.boss is None and c.alive and not c.floor and c.state == "swim":
                self.assertTrue(c.span[0] * 110 - 2 <= c.x <= c.span[1] * 110 + 2, (c.proc.title, c.x, c.span))
                self.assertFalse(c.resting and app.world.touching(c), c.proc.title)

    def test_net_leaves_the_busy_ones(self):
        app = self.app()
        app.source.procs.append(proc(5000, "sh", start=time.time() - 900))
        app.source.procs[-1] = Proc(**{**app.source.procs[-1].__dict__, "orphan": True, "args": "sh -c zip.py"})
        app.source.procs.append(proc(5001, "zip.py", cpu=80, ppid=5000, start=time.time() - 900))
        app.receive(app.source.sample())
        app.key("g")
        text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
        self.assertIn("zip.py 돌리는 중", text)
        app.key("a")                                        # Adding all leaves out those at work
        self.assertNotIn(5000, {p.pid for p in app.basketful()})
        self.assertNotIn("dev-server", {p.name for p in app.basketful()})
        self.assertEqual(len(app.basketful()), 4)
        while app.catch()[app.cursor][0] != "sh":
            app.key("down")
        app.key(" ")
        app.key("enter")
        text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
        self.assertIn("지금 zip.py 일을 하고 있어요", text)
        self.assertIn("딸린 1마리", text)

    def test_mouse_on_words(self):
        """Hints and lists can be clicked. Still, one click never kills."""
        app = self.app()

        def click(word, nth=0):
            lines = ["".join(c or "\0" for c, _ in row) for row in app.draw().cells]
            y = [y for y, line in enumerate(lines) if word in line.replace("\0", "")][nth]
            app.key(("click", next(x for x in range(len(lines[y])) if lines[y][x:].replace("\0", "").startswith(word)), y))
        before = len(app.source.procs)
        click("x 끄기")
        self.assertEqual(app.mode, "net")
        names = [g[0] for g in app.catch()]
        click("○ " + names[2], -1)
        self.assertEqual((app.cursor, app.catch()[app.cursor][0], app.basket), (2, names[2], set()))
        click("○ " + names[2], -1)                                     # Clicking the pointed row again adds it
        self.assertEqual({name for name, _ in app.basket}, {names[2]})
        click("Enter 끄기")
        self.assertEqual((app.mode, app.answer), ("confirm", 0))
        app.asked_at -= 1
        click("끄기", -1)
        click("끄기", -1)                                   # However many clicks, it only picks
        self.assertEqual((app.mode, app.answer, len(app.source.procs)), ("confirm", 1, before))
        click("Esc 취소")
        self.assertEqual((app.mode, len(app.source.procs)), ("watch", before))
        click("고아 ")
        self.assertEqual((app.mode, app.query), ("search", "고아"))
        app.key("esc")
        app.key("g")
        app.draw()
        app.key("wheeldown")
        self.assertEqual(app.cursor, 1)
        app.key("esc")
        app.key("wheeldown")                                # Nothing happens in the aquarium
        self.assertEqual((app.mode, app.selected), ("watch", None))
        self.assertEqual(parse_keys("\x1b[<64;5;5M\x1b[<65;5;5M"), (["wheelup", "wheeldown"], ""))

    def test_fewer_or_more_fish(self):
        app = App(DemoSource(), 120, 32, seed=3)
        app.receive(app.source.sample())
        living = lambda: sum(c.alive and c.state != "leave" for c in app.world.creatures.values())
        app.key("tab")
        chosen, usual = app.selected, living()
        for _ in range(9):
            app.key("-")
        self.assertIn("더 줄일 수 없어요", app.message)
        self.assertLess(living(), usual / 2)
        self.assertIn(chosen, app.world.creatures)          # The selection stays
        for _ in range(9):
            app.key("+")
        self.assertIn("더 늘릴 수 없어요", app.message)
        self.assertGreater(living(), usual)
        app.resize(100, 30)                                 # What was picked carries over when the panel changes
        self.assertGreater(app.world.cap, 100 * 25 // 105)

    def test_screen_saver(self):
        for event in ("x", " ", "wheelup", ("click", 5, 5)):
            app = App(DemoSource(), 100, 30, seed=3)
            app.saver = True
            app.view(True)
            app.receive(app.source.sample())
            app.key("away")                                 # Going to another window isn't pressing a key
            self.assertFalse(app.quit)
            app.key(event)
            self.assertEqual((app.quit, app.mode, len(app.world.food)), (True, "watch", 0))
        app = App(DemoSource(), 100, 30, seed=3)
        app.saver = True
        app.view(True)
        app.receive(app.source.sample())
        app.resize(30, 8)                                   # Still no text after the window was tiny for a while
        app.resize(100, 30)
        self.assertNotIn("bowltop", "".join(c for row in app.draw().cells for c, _ in row))

    def test_moss(self):
        """Something running for over a day grows moss on its back, and more after a week. Always on the top edge only, so it doesn't look like an eye."""
        from src.world import MOSS
        was = dots.GLYPHS
        self.addCleanup(dots.use, was)
        for glyphs in (dots.SOLID, dots.SIXTH, dots.QUARTER):
            dots.use(glyphs)
            many = []
            for days in (0.5, 2, 9):
                app = App(DemoSource(), 80, 24, seed=1)
                app.receive(Sample([proc(5, "old", mb=900, start=time.time() - days * 86400)], 0, 0))
                app.tick(0.1)
                many.append(sum(MOSS in style or MOSS.replace("38", "48", 1) in style for row in app.draw().cells for _, style in row))
            self.assertEqual(many[0], 0)
            self.assertTrue(0 < many[1] <= many[2], many)
            for size in range(5):
                rows = art.bitmap("fish", size, 0, True)
                for x, y in art.moss("fish", size, True):
                    self.assertTrue(rows[y][x] and not any(rows[k][x] for k in range(y)))

    def test_the_pointed_fish_is_not_hidden(self):
        """The fish a list points at isn't hidden by the bottom panel."""
        app = App(DemoSource(), 120, 30, seed=3)
        app.receive(app.source.sample())
        for _ in range(60):
            app.tick(0.1)
        app.key("/")
        for name in ("Game", "bash", "vim", "Browser"):
            app.query, app.cursor = name.casefold(), 0
            canvas, key = app.draw(), app.matches()[0].key
            if key in app.world.creatures:
                rule = next(y for y, row in enumerate(canvas.cells) if row[0][0] == row[50][0] == "─" and y > 6)
                body = [y for y, row in enumerate(canvas.cells[:rule]) for c, style in row if c in dots.GLYPHS and c != " " and (style == "" or style.startswith("48;"))]
                self.assertTrue(body, name)

    def test_net_catches_only_what_was_shown(self):
        """A new orphan that appears while the question is up is left alone, even with the same name."""
        app = self.app()
        for key in ("g", "down", " ", "enter", "down"):
            app.key(key)
        late = Proc(**{**next(p for p in app.source.procs if p.name == "zsh" and p.orphan).__dict__, "pid": 7777})
        app.source.procs.append(late)
        app.receive(app.source.sample())
        self.assertIn(late.key, {p.key for p in app.basketful()})
        app.asked_at -= 1
        app.key("enter")
        self.assertIn(late.key, {p.key for p in app.source.procs})
        self.assertEqual(sum(p.name == "zsh" and p.orphan for p in app.source.procs), 1)

    def test_copy(self):
        app = self.app()
        app.key("c")
        self.assertEqual(app.clipboard, "")
        self.pick(app, "python3")
        app.source.folder = lambda p: "/tmp/내 폴더"
        app.key("ㅊ")
        self.assertTrue(app.clipboard.startswith("cd '/tmp/내 폴더' && python"), app.clipboard)
        app.clipboard, c = "", app.world.creatures[app.selected]
        c.proc = Proc(**{**c.proc.__dict__, "args": "rm " + "a" * 700})
        app.key("c")
        self.assertEqual((app.clipboard, "너무 길어서" in app.message), ("", True))

    @unix
    def test_copy_keeps_the_words_apart(self):
        code = "import time; print('a > b'); time.sleep(20)"           # Without the quotes, what follows ; becomes another command
        job = subprocess.Popen([sys.executable, "-c", code, "두 낱말", "$HOME"], stdout=subprocess.DEVNULL)
        self.addCleanup(lambda: (job.kill(), job.wait()))
        source = RealSource()
        for _ in range(50):                                            # Until exec is done
            if "time.sleep" in " ".join(source.argv(job.pid)):
                break
            time.sleep(0.05)
        said = source.command(next(p for p in source.again() if p.pid == job.pid))
        self.assertEqual(shlex.split(said)[1:], ["-c", code, "두 낱말", "$HOME"])

    @unittest.skipUnless(sys.platform == "darwin", "macOS")
    def test_launchd_is_asked_only_about_new_children(self):
        from src import mac
        source, me = mac.MacSource(), os.getuid()
        one = lambda pid, start=1.0, ppid=1: replace(proc(pid), ppid=ppid, uid=me, start=start, pgid=pid, stat="S", tty="")
        lost = lambda *procs: [p.pid for p in source.mark(list(procs)) if p.orphan]
        with mock.patch("src.mac.managed", return_value={501}) as ask:
            self.assertEqual((lost(one(501), one(502, ppid=501)), ask.call_count), ([], 1))
            self.assertEqual((lost(one(501), one(502, ppid=501)), ask.call_count), ([], 1))       # Nothing new
            self.assertEqual((lost(one(501), one(502)), ask.call_count), ([502], 2))              # Its parent ended: noticed at once
            self.assertEqual((lost(one(502)), ask.call_count), ([502], 2))
            ask.return_value = {502}
            self.assertEqual((lost(one(502, start=9.0)), ask.call_count), ([], 3))                # Another process with the same number
            ask.return_value = None
            source.cared_at = 0
            self.assertEqual((lost(one(502, start=9.0)), ask.call_count), ([], 4))                # No answer: call nobody an orphan, and ask again
            lost(one(502, start=9.0))
            self.assertEqual(ask.call_count, 5)

    @unittest.skipUnless(sys.platform == "darwin", "macOS")
    def test_memory_is_what_vm_stat_says(self):
        from src import mac
        said = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
        many = lambda word: int(re.search(re.escape(word) + r":\s+(\d+)", said)[1])
        pages = many("Anonymous pages") - many("Pages purgeable") + many("Pages wired down") + many("Pages occupied by compressor")
        used, total = mac.memory()
        self.assertAlmostEqual(used / total, pages * int(re.search(r"page size of (\d+)", said)[1]) / total, delta=0.05)

    @unittest.skipUnless(sys.platform == "darwin", "맥의 KERN_PROCARGS2")
    def test_an_empty_first_word_does_not_leak_the_environment(self):
        job = subprocess.Popen(["", "20"], executable="/bin/sleep", env={"SECRET": "LEAKED"})
        self.addCleanup(lambda: (job.kill(), job.wait()))
        source = RealSource()
        for _ in range(50):
            if (words := source.argv(job.pid)) == ["", "20"]:
                break
            time.sleep(0.05)
        self.assertEqual(words, ["", "20"])

    @unix                                                               # Windows has its own rules, tested with the rest of Windows
    def test_copy_refuses_what_it_cannot_keep(self):
        source = RealSource()
        source.argv = lambda pid: []                                   # When it couldn't be found out
        said = lambda args: source.command(replace(proc(5, "x", uid=source.uid + 1), args=args))
        self.assertEqual(said("node server.js --port 3000"), "node server.js --port 3000")
        self.assertEqual(source.command(replace(proc(5, "sh", uid=source.uid), args="sh -c read word")), "")       # Our own always tell, unless they have ended. Then nobody knows where the quotes were
        self.assertEqual([said("x; rm -rf ~"), said("x $(id)"), said("x `id`"), said("PATH=/tmp x"), said("nginx: worker process")], [""] * 5)
        self.assertEqual(said("ssh me@host:22 -p 5"), "ssh me@host:22 -p 5")
        app_, there = "/Applications/My App.app/My App", replace(proc(5, "x"), uid=source.uid, args="")
        self.assertEqual(source.command(replace(there, path=app_)), f"'{app_}'")
        self.assertEqual(source.command(replace(there, path=app_, args=app_ + " -v")), "")
        for words, want in (([app_], f"'{app_}'"), (["rm -rf /tmp/x"], ""), (["title", "", ""], ""), (["", "-v"], ""), (["node"], "node"), (["a", "\ufffd"], "")):
            source.argv = lambda pid, words=words: words
            self.assertEqual(source.command(replace(there, path=app_)), want, words)
        app = self.app()
        self.pick(app, "python3")
        app.source.command = lambda p: ""
        app.key("c")
        self.assertEqual((app.clipboard, "그대로 옮길 수 없는" in app.message), ("", True))

    def test_net_never_offers_what_is_protected(self):
        app = App(RealSource(), 100, 30)
        app.receive(app.source.sample())
        app.key("x")                                        # Pressed with nothing selected, it picks from the list
        self.assertEqual(app.mode, "net")
        for _, _, ps in app.catch():
            for p in ps:
                self.assertIsNone(app.source.protected(p, app.everyone()))

    def test_searching_for_ai(self):
        app = self.app()
        make = lambda pid, where, cpu: replace(proc(pid, "claude", cpu=cpu), task="claude " + where, app="claude " + where)
        app.receive(Sample([make(5, "web", 0.0), proc(6, "maild", mb=900), make(7, "api", 4.0), proc(8, "vim")], 0, 0))
        self.assertEqual([p.title for p in app.search("ai")], ["claude api", "claude web"])
        app.mode, app.query = "search", "ai"
        rows = ["".join(cell[0] for cell in row) for row in app.draw().cells]
        found = [r for r in rows if "claude" in r and "중" in r]
        self.assertEqual((len(found), len({width(r[:r.index("MB")]) for r in found})), (2, 1))         # Rows line up even with Korean mixed in
        self.assertEqual([app.why(p) for p in app.search("ai")], ["일하는 중", "쉬는 중"])
        self.assertEqual([p.title for p in app.search("web")], ["claude web"])
        app.receive(Sample([proc(6, "maild", mb=900)], 0, 0))
        self.assertEqual([p.title for p in app.search("ai")], ["maild"])

    def test_bell_on_an_agent_rings_when_it_rests(self):
        app = self.app()
        agent, kid = replace(proc(5, "claude", start=time.time() - 900), task="claude web", app="claude web"), proc(6, "clang", ppid=5, start=time.time() - 90)
        show = lambda cpu, load=0.0: Sample([replace(agent, cpu=cpu), replace(kid, cpu=load)], 0, 0)
        app.receive(show(0.0))
        app.selected = agent.key
        app.key("b")
        self.assertIn("일을 마치면", app.message)
        with mock.patch("src.app.time.time") as clock:
            at = time.monotonic() + 1e6
            #      idle                     working                a command runs       briefly quiet works again    rest
            for cpu, load, secs, rang in ((0.0, 0, 60, 0), (3.0, 0, 30, 0), (0.0, 90, 60, 0), (0.0, 0, 16, 0), (2.0, 0, 4, 0), (0.2, 0, 16, 0), (0.0, 0, 8, 1), (3.0, 0, 30, 1), (0.0, 0, 60, 1)):
                for _ in range(secs // 2):
                    at += 2
                    clock.return_value = at
                    app.receive(show(cpu, load))
                self.assertEqual(len(app.alarms), rang, (cpu, load, secs))
        self.assertEqual((app.alarms, app.world.bells, app.working), (["claude web: 1분 일하고 쉬고 있어요"], set(), {}))
        self.assertEqual([big for _, big in app.world.gifts[2:]], [False])          # One on the floor as well, if it worked over a minute. Not for the 28-second one

    def test_a_server_opens_in_the_browser(self):
        app = self.app()
        mine = dict(start=time.time() - 60)
        web, db, other = replace(proc(5, "vite", **mine), ports=(3000, 9229)), replace(proc(6, "postgres", **mine), ports=(5432,)), replace(proc(7, "nginx", uid=0, **mine), ports=(80,))
        app.receive(Sample([web, db, other, proc(8, "calm", **mine)], 0, 0))
        for p, url in ((web, "http://localhost:3000"), (db, ""), (other, ""), (proc(8, "calm", **mine), "")):
            app.selected, app.address = p.key, ""
            app.demo = False
            app.key("enter")
            self.assertEqual(app.address, url, p.name)
            text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
            self.assertEqual("Enter 열기" in text, bool(url), p.name)
        app.selected, app.address, app.demo = web.key, "", True
        app.key("enter")
        self.assertEqual(app.address, "")                   # Practice never opens anything
        self.assertIn("localhost:3000", app.message)

    @unix
    def test_copies_with_what_the_computer_has(self):
        """Many terminals ignore a request to copy, so it is only called copied when a tool here did it."""
        from src.term import copy
        with tempfile.TemporaryDirectory() as home:
            for name in ("pbcopy", "wl-copy", "xclip", "xsel", "tmux"):
                Path(home, name).write_text(f'#!/bin/sh\nPATH=/usr/bin:/bin\n[ -e "{home}/no-$(basename "$0")" ] && exit 1\necho "$(basename "$0") $*: $(cat)" >> "{home}/log"\n')
                Path(home, name).chmod(0o755)

            def tried(text="cd ~/내 폴더", broken=(), system="linux", **env):
                for old in Path(home).glob("no-*"):
                    old.unlink()
                for name in broken:
                    Path(home, f"no-{name}").touch()
                Path(home, "log").write_text("")
                with mock.patch.dict(os.environ, {"PATH": home, **env}, clear=True), mock.patch("src.term.sys.platform", system):
                    worked = copy(text)
                return worked, Path(home, "log").read_text("utf-8").splitlines()
            self.assertEqual(tried(system="darwin", TMUX="x"), (True, ["pbcopy : cd ~/내 폴더"]))
            self.assertEqual(tried(WAYLAND_DISPLAY="w", DISPLAY=":0"), (True, ["wl-copy : cd ~/내 폴더"]))
            self.assertEqual(tried(DISPLAY=":0", broken=["xclip"]), (True, ["xsel -ib: cd ~/내 폴더"]))
            self.assertEqual(tried(), (False, []))                                        # No desktop
            self.assertEqual(tried(DISPLAY=":0", SSH_TTY="x", TMUX="x"), (False, ["tmux load-buffer -w -: cd ~/내 폴더"]))        # Not into the clipboard of the far computer
            self.assertEqual(tried(system="darwin", SSH_CONNECTION="x"), (False, []))

    @unittest.skipUnless(WINE or WINDOWS and os.environ.get("CI"), "쓰는 사람의 클립보드를 덮지 않는다")
    def test_copies_on_windows(self):
        from src.term import copy
        self.assertTrue(copy("cd C:/내 폴더 && python x.py é"))
        got = subprocess.run([sys.executable, "-c", "import ctypes; from src.windows import user, kernel, PTR; user.GetClipboardData.restype = PTR; user.OpenClipboard(None); print(ascii(ctypes.wstring_at(kernel.GlobalLock(user.GetClipboardData(13)))))"], capture_output=True, text=True, cwd=HERE)
        self.assertEqual(got.stdout.strip(), ascii("cd C:/내 폴더 && python x.py é"), got.stderr)

    def test_says_copied_only_when_it_was(self):
        from src.app import clip
        app, term = self.app(), mock.Mock()
        with mock.patch("src.app.copy", return_value=True):
            app.say("복사했어요")
            clip(term, app, "x")
        self.assertEqual((app.message, term.write.called), ("복사했어요", False))
        with mock.patch("src.app.copy", return_value=False):
            clip(term, app, "x")
        self.assertIn("맡겼어요", app.message)
        self.assertIn("]52;c;eA==", term.write.call_args[0][0])

    @unix
    def test_a_browser_that_does_not_open(self):
        """Without a browser xdg-open fails a moment later. One that is closed hours later doesn't count."""
        for code, slow, want in ((3, 0, ["http://x"]), (0, 0, []), (1, 60, [])):
            lost, clock = [], iter((100.0, 100.0 + slow))
            with mock.patch("src.term.subprocess.Popen") as opened, mock.patch("src.term.time.monotonic", lambda: next(clock)), mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
                os.environ.pop("SSH_CONNECTION", None), os.environ.pop("SSH_TTY", None)
                opened.return_value.wait.return_value = code
                with mock.patch("src.term.threading.Thread", lambda target, daemon: mock.Mock(start=target)):
                    self.assertTrue(browse("http://x", lost))
            self.assertEqual(lost, want)

    @unix
    def test_promises_a_notification_only_if_it_can(self):
        from src.term import notifies
        with tempfile.TemporaryDirectory() as home:
            for system, env, tool, want in (("darwin", {}, False, True), ("darwin", {"SSH_TTY": "x"}, False, False), ("linux", {"DISPLAY": ":0"}, True, True), ("linux", {"DISPLAY": ":0"}, False, False), ("linux", {}, True, False)):
                Path(home, "notify-send").unlink(missing_ok=True)
                if tool:
                    Path(home, "notify-send").touch(0o755)
                with mock.patch.dict(os.environ, {"PATH": home, **env}, clear=True), mock.patch("src.term.sys.platform", system):
                    self.assertEqual(notifies(), want, (system, env, tool))
        app = self.app()
        self.pick(app, "python3")
        app.demo = False
        for can in (True, False):
            app.world.bells.clear()
            with mock.patch("src.app.notifies", return_value=can):
                app.key("b")
            self.assertEqual(("알림으로" in app.message, "소리" in app.message), (can, True))

    @unix
    def test_browser_is_not_opened_far_away(self):
        with mock.patch("src.term.subprocess.Popen") as opened:
            with mock.patch.dict(os.environ, {"SSH_CONNECTION": "1 2 3 4", "DISPLAY": ":0"}):
                self.assertFalse(browse("http://localhost:1", []))
            opened.assert_not_called()
            with mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
                os.environ.pop("SSH_CONNECTION", None), os.environ.pop("SSH_TTY", None)
                self.assertTrue(browse("http://localhost:1", []))
            opened.assert_called_once()

    def test_slow_and_bell(self):
        app = self.app()
        key = self.pick(app, "python3")
        app.key("s")
        app.receive(app.source.sample())
        self.assertEqual(app.world.creatures[key].look[0], "turtle")
        self.assertIn(key, app.slowed)
        app.key("s")
        app.receive(app.source.sample())
        self.assertFalse(app.world.creatures[key].proc.slow or app.slowed)
        app.key("ㅠ")                                       # b on the Korean keyboard
        self.assertIn(key, app.world.bells)
        app.receive(app.source.sample())
        self.assertEqual(app.alarms, [])
        app.source.procs = [p for p in app.source.procs if p.key != key]
        app.receive(app.source.sample())
        self.assertEqual((len(app.alarms), app.world.bells), (1, set()))
        self.assertIn("train.py", app.alarms[0])

    def test_a_long_message_keeps_its_end(self):
        """What to do comes last, and with a long name that was the part cut off. The buttons stay."""
        for pick in (False, True):
            app = self.app()
            app.resize(80, 24)
            if pick:
                self.pick(app, "python3")
            app.say("a-server-with-quite-a-long-name.py: killed. To start it again, copy its command from d")
            rows = ["".join(c for c, _ in row).strip() for row in app.draw().cells[app.edge + 1:]]
            self.assertEqual(rows[:2], ["a-server-with-quite-a-long-name.py: killed.", "To start it again, copy its command from d"])
            self.assertIn("q ", rows[2])

    def test_servers_of_one_name_are_listed_by_port(self):
        """They were one row, "node x3", so closing one meant closing all of them, and nothing told which was which."""
        app = self.app()
        base = next(p for p in app.source.procs if p.title == "dev-server")
        node = lambda pid, **more: replace(base, pid=pid, name="node", path="/usr/bin/node", args="node server.js", task="", **more)
        app.source.procs += [node(9000, ports=(3000,)), node(9001, ports=(3001,)), node(9002, ports=(3001,)),
                             node(9003, ports=()), replace(node(9004, ports=(5173,)), ppid=9003, orphan=False)]
        app.receive(app.source.sample())
        app.key("x")
        rows = {name: [p.pid for p in ps] for name, why, ps in app.catch() if why and name.startswith("node")}
        self.assertEqual(rows, {"node :3000": [9000], "node :3001": [9001, 9002], "node :5173": [9003]})
        self.assertRegex(app.catch()[0][0], r":\d+$")            # Where the notice about a server left behind says it is
        at = next(i for i, g in enumerate(app.catch()) if g[0] == "node :3000")
        for _ in range(at):
            app.key("down")
        app.source.procs = [replace(p, ports=(4000,)) if p.pid == 9000 else p for p in app.source.procs]
        app.receive(app.source.sample())
        self.assertEqual(app.catch()[app.cursor][2][0].pid, 9000)           # Another port while choosing must not move the row away
        app.key("enter")
        self.assertEqual([p.pid for p in app.caged], [9000])
        self.assertIn("node :3000", "".join(c for row in app.draw().cells for c, _ in row))

    def test_finding_by_memory_or_cpu_lists_the_heaviest(self):
        """Memory listed only what was growing, so usually nothing at all."""
        app = self.app()
        for word, load in (("메모리", lambda p: p.mb), ("memory", lambda p: p.mb), ("CPU", lambda p: p.cpu)):
            found = app.search(word.casefold())
            self.assertEqual(found, sorted(found, key=load, reverse=True), word)
            self.assertEqual(load(found[0]), max(map(load, app.everyone())), word)
        grown = next(p for p in app.everyone() if p.name == "Notes")
        app.world.gains[grown.school] = 300
        app.answers = None, {}                              # It answers the same for one sample
        self.assertEqual({p.school for p in app.search("memory")}, {grown.school})          # What is growing still comes alone

    def test_a_name_with_the_word_in_it_does_not_hide_the_heaviest(self):
        app = self.app()
        crowd = [proc(6, "ReportSystemMemory", mb=1), proc(7, "big", mb=900), proc(8, "small", mb=30), proc(9, "Memo", mb=20)]
        app.receive(Sample(crowd, 0, 0))
        names = lambda q: [p.name for p in app.search(q)]
        self.assertEqual(names("memory"), ["big", "small", "Memo", "ReportSystemMemory"])
        self.assertEqual(names("memo"), ["Memo", "ReportSystemMemory"])

    def test_narrow_windows_still_tell_servers_apart(self):
        app = self.app()
        app.resize(40, 12)
        for word in ("server", "서버", "dev"):
            app.mode, app.query, app.cursor = "search", word, 0
            rows = ["".join(c for c, _ in row) for row in app.draw().cells[app.edge + 2:]]
            self.assertTrue(any("dev" in row and ":3000" in row and "1047" in row for row in rows), (word, rows))

    def test_children_left_slow_are_remembered(self):
        """Only what started them was remembered, so once that had ended nothing told how to undo it."""
        app = self.app()
        kids = Counter(p.ppid for p in app.source.procs)
        top = next(p for p in app.source.procs if kids[p.pid] and not app.source.protected(p, app.source.procs))
        under = descendants(app.source.procs, top.pid)
        app.source.slow(top, True)
        app.slowed = {top.key: top}
        app.receive(app.source.sample())
        self.assertEqual(list(app.slowed), [top.key])
        app.source.procs = [replace(p, ppid=1) if p.ppid == top.pid else p for p in app.source.procs if p.key != top.key]
        app.receive(app.source.sample())
        self.assertEqual(set(app.slowed), {p.key for p in under if p.ppid == top.pid})
        app.restore()
        self.assertFalse(app.slowed or any(p.slow for p in app.source.procs if p.key in {q.key for q in under}))

    def test_children_left_slow_right_away_are_remembered(self):
        """The one above may end before the next look."""
        app = self.app()
        kids = Counter(p.ppid for p in app.source.procs)
        top = next(p for p in app.source.procs if kids[p.pid] and p.key in app.world.creatures and not app.source.protected(p, app.source.procs))
        under = {p.key for p in descendants(app.source.procs, top.pid)}
        app.show(top)
        app.key("s")
        app.source.procs = [replace(p, ppid=1) if p.ppid == top.pid else p for p in app.source.procs if p.key != top.key]
        app.receive(app.source.sample())
        self.assertTrue(app.slowed)
        app.restore()
        self.assertFalse(any(p.slow for p in app.source.procs if p.key in under))

    def test_undoes_everything_when_the_window_closes(self):
        """If the window closes there is no way to say how to undo it, so what was paused or slowed is put back on its own."""
        app = self.app()
        ps = {p.name: p for p in app.source.procs}
        a, b, c = ps["Game"], ps["Notes"], ps["Mail"]
        self.assertEqual([app.source.freeze(a, True), app.source.freeze(c, True), app.source.slow(b, True)], [None] * 3)
        app.iced, app.slowed = {a.key: (a, 0.0), c.key: (c, 0.0)}, {b.key: b}
        real = app.source.freeze
        with mock.patch.object(app.source, "freeze", side_effect=lambda p, on: "안 돼요" if p.key == c.key else real(p, on)):
            app.restore()
        now = {p.key: p for p in app.source.procs}
        self.assertEqual((now[a.key].stopped, now[b.key].slow, list(app.iced), app.slowed), (False, False, [c.key], {}))

    def test_words_are_about_what_it_does(self):
        """db is in the middle of sandboxed too. Only real databases count, and a word nothing fits isn't offered."""
        app = App(DemoSource(), 100, 30, demo=True)
        names = [replace(proc(5, "SandboxedWorker"), start=time.time()), replace(proc(6, "WindowServer"), start=time.time()), proc(7, "mailbox", start=time.time())]
        app.receive(Sample(names, 0, 0))
        self.assertEqual(app.topics(), [])
        self.assertEqual([[p.pid for p in app.search(q)] for q in ("db", "ai", "server")], [[5], [7], [6]])       # Typed, they are still names
        app.receive(Sample([*names, proc(8, "postgres", start=time.time()), replace(proc(9, "web", start=time.time()), ports=(3000,)), replace(proc(10, "claude", start=time.time()), task="claude shop")], 0, 0))
        found = {word: [p.pid for p in ps] for word, ps in app.topics()}
        self.assertEqual((found["DB"], found["서버"], found["AI"]), ([8], [9], [10]))
        self.assertEqual([[p.pid for p in app.search(q)] for q in ("db", "ai", "server")], [[8], [10], [9, 6]])

    def test_find_offers_words_first(self):
        """With nothing typed, it shows the words that match something now, and picking one is the same as typing it."""
        app = self.app()
        app.key("/")
        words = {word: len(ps) for word, ps in app.topics()}
        self.assertEqual((words["고아"], words["멈춤"], words["좀비"]), (4, 1, 1))
        self.assertIn("4마리  ", "".join(c for row in app.draw().cells for c, _ in row))
        for _ in range(list(words).index("멈춤")):
            app.key("down")
        app.key("enter")
        self.assertEqual((app.mode, app.query, [p.name for p in app.matches()]), ("search", "멈춤", ["vim"]))
        app.key("enter")
        self.assertEqual((app.mode, app.world.creatures[app.selected].proc.name), ("watch", "vim"))
        app.key("/")
        app.receive(Sample([proc(5, "quiet", mb=1)], 1 << 30, 16 << 30))
        app.key("enter")                                        # Fine even when nothing matches
        self.assertEqual((app.mode, app.query), ("search", ""))

    def test_acts_right_from_the_lists(self):
        """Slows or kills right from "why slow" and the family tree. Killing asks first there too."""
        app = self.app()
        app.key("w")
        app.key("x")
        first = app.target
        self.assertEqual((app.mode, app.action, app.answer, app.selected), ("confirm", "kill", 0, first.key))
        app.key("esc")
        app.key("w")
        app.key("s")
        self.assertEqual((app.mode, list(app.slowed)), ("watch", [first.key]))
        app.key("t")
        app.key("x")
        self.assertEqual((app.mode, app.action, app.answer), ("confirm", "kill", 0))
        app.key("esc")
        self.assertIn(first.key, {p.key for p in app.source.procs})

    def test_first_screen_points_at_what_could_go(self):
        app = self.app()
        line = lambda: "".join(c for row in app.draw().cells for c, _ in row)
        app.world.time = 0
        self.assertIn("골라 보세요", line())                    # First of all, how to pick
        app.world.time = 60
        self.assertIn(f"꺼도 될 만한 것이 {len(app.suspects())}개 있어요", line())
        app.key("n")
        self.assertIn("n을 누르면 다시 나와요", line())

    def test_asks_first_when_slowing_cannot_be_undone(self):
        app = self.app()
        app.demo, key = False, self.pick(app, "python3")
        with mock.patch.object(app.source, "sticky", return_value=True):
            app.key("s")
            self.assertEqual((app.mode, app.action, app.answer), ("confirm", "slow", 0))
            self.assertIn("관리자 권한", "".join(c for row in app.draw().cells for c, _ in row))
            app.asked_at -= 1
            app.key("enter")                                    # The default is not to kill
            self.assertFalse(app.slowed)
            app.key("s")
            app.asked_at -= 1
            app.key("down")
            app.key("enter")
        self.assertIn(key, app.slowed)
        app.receive(app.source.sample())
        self.assertTrue(app.world.creatures[key].proc.slow)
        app.key("s")                                            # Putting it back doesn't ask
        self.assertEqual((app.mode, app.slowed), ("watch", {}))

    def test_other_keys_work_in_every_window(self):
        """Keys of other features work without closing a panel. Except panels where you type, and the one that asks before killing."""
        opens = {"x": "net", "w": "why", "d": "diary", "?": "help", "/": "search", "r": "back"}
        for first in "xwtd?r":
            for then, mode in opens.items():
                app = self.app()
                for _ in range(8):
                    app.receive(app.source.sample())
                    app.tape.frames.extend(list(app.tape.frames)[:1] * (6 - len(app.tape.frames)))
                if first not in "xr":                       # With a selection, x asks right away
                    self.pick(app, "Game")
                app.key(first)
                self.assertNotEqual(app.mode, "watch", first)
                app.key(then)
                app.draw()
                want = "watch" if first == then else "back" if first + then == "rx" else "confirm" if then == "x" and first in "wtd?" else mode
                self.assertEqual(app.mode, want, (first, then))
        for first, mode in (("x", "net"), ("w", "why")):         # Keys that only change the view leave the panel open
            app = self.app()
            app.key(first)
            app.key("n")
            self.assertEqual((app.mode, app.labels), (mode, False))
        app = self.app()
        app.key("w")
        app.key("o")                                        # Shows only the one pointed at
        self.assertEqual((app.mode, len(app.only.tops)), ("watch", 1))

    def test_messages_leave_the_buttons(self):
        """The buttons below stay while a message is up, and clicking the message doesn't lose the selection."""
        for cols, rows in ((120, 30), (80, 24), (80, 20)):
            app = App(DemoSource(), cols, rows, demo=True, seed=1)
            app.receive(app.source.sample())
            self.pick(app, "Game")
            app.key("b")
            lines = ["".join(c for c, _ in row) for row in app.draw().cells]
            self.assertIn("알려 줄게요", "".join(lines[-3:]))
            self.assertIn("x 끄기", lines[-1])
            chosen = app.selected
            for y in (*range(app.edge, rows), 0):
                app.draw()
                app.key(("click", cols - 1, y))
                self.assertEqual((app.selected, app.mode), (chosen, "watch"))

    def test_click_on_water_feeds(self):
        app = self.app()
        spot = next((x, y) for y in range(4, 20) for x in range(100) if app.world.at(x, y - app.top) is None)
        app.key(("click", *spot))
        self.assertEqual(len(app.world.food), 9)
        self.pick(app, "Game")
        app.key(("click", *spot))                           # With a selection, it only lets go
        self.assertEqual((len(app.world.food), app.selected), (9, None))

    def test_folder_and_descendants(self):
        self.assertEqual(os.path.realpath(RealSource().folder_at(os.getpid())), os.path.realpath(os.getcwd()))
        self.assertEqual(RealSource().folder_at(99999999), "")
        tree = [proc(2), proc(3, ppid=2), proc(4, ppid=3), proc(5, ppid=1), proc(6, ppid=7), proc(7, ppid=6)]
        self.assertEqual({p.pid for p in descendants(tree, 2)}, {3, 4})
        self.assertEqual({p.pid for p in descendants(tree, 6)}, {7})       # Ends even if they are each other's parent

    @unittest.skipUnless(sys.platform == "darwin", "taskpolicy가 있어야 한다")
    def test_really_slows_the_whole_family(self):
        src = RealSource()
        pid = self.spawn("exec sh -c 'sleep 301 & wait'")
        family = lambda: [p for p in src.sample().procs if pid in (p.pid, p.ppid)]
        self.assertEqual([p.slow for p in family()], [False, False])
        self.assertIsNone(src.slow(self.find(src, pid), True))
        self.assertEqual([p.slow for p in family()], [True, True])
        self.assertIsNone(src.slow(self.find(src, pid), False))
        self.assertEqual([p.slow for p in family()], [False, False])
        subprocess.run(["pkill", "-P", str(pid)])

    @unittest.skipUnless(sys.platform == "darwin", "nettop이 있어야 한다")
    def test_net_meter_is_cheap(self):
        used = lambda: sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2])
        meter, before = NetMeter(), used()
        meter.read()
        for _ in range(100):
            if meter.job.poll() is not None:
                break
            time.sleep(0.1)
        meter.read()
        self.assertFalse(meter.broken)
        self.assertLess(used() - before, 0.5)                   # With the wrong input it takes 4 seconds
        meter.stop()
        self.assertIsNotNone(meter.job.returncode)

    @unittest.skipUnless(sys.platform == "darwin", "taskpolicy가 있어야 한다")
    def test_says_so_when_macos_slowed_it(self):
        src = RealSource()
        pid = self.spawn("exec taskpolicy -c background sleep 302")
        time.sleep(0.2)
        self.assertTrue(self.find(src, pid).slow)
        self.assertIn("macOS", src.slow(self.find(src, pid), False))

    @unittest.skipUnless(Path("/bin/zsh").exists(), "zsh가 있어야 한다")
    def test_really_closes_a_shell(self):
        pid, fd = pty.fork()
        if pid == 0:
            os.execl("/bin/zsh", "zsh", "-f", "-i")
        threading.Thread(target=self.drain, args=(fd,), daemon=True).start()       # If nobody reads it, it stalls while ending
        try:
            time.sleep(0.6)
            src = RealSource()
            src.me = 0
            p = self.find(src, pid)
            os.kill(pid, signal.SIGTERM)                    # This alone doesn't make a shell leave
            time.sleep(0.4)
            self.assertIsNotNone(self.find(src, pid))
            self.assertEqual(src.kill_all([p, proc(999999)]), {p.key: None, (999999, 1000.0): "이미 사라졌어요"})
            time.sleep(0.6)
            self.assertIsNone(self.find(src, pid))
        finally:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
            os.close(fd)

    @staticmethod
    def drain(fd):
        try:
            while os.read(fd, 4096):
                pass
        except OSError:
            pass

    @unix
    def test_protected(self):
        src = RealSource()
        everyone = src.sample().procs
        table = {p.pid: p for p in everyone}
        for pid in (1, os.getpid(), os.getppid()):
            self.assertIsNotNone(src.protected(table[pid], everyone), pid)
        for p in everyone:
            if p.uid != os.getuid() or p.name == "loginwindow":
                self.assertIsNotNone(src.protected(p, everyone), p)

    def spawn(self, script):
        """Starts one process that isn't a child of this test."""
        out = subprocess.run(["/bin/sh", "-c", f"{script} >/dev/null 2>&1 & echo $!"], capture_output=True, text=True)
        pid = int(out.stdout)
        self.addCleanup(finish_off, pid)
        time.sleep(0.5)
        return pid

    def find(self, src, pid):
        return next((p for p in src.sample().procs if p.pid == pid and not p.zombie), None)

    @unix
    def test_really_kills_only_the_right_one(self):
        src = RealSource()
        pid = self.spawn("exec sleep 300")
        p = self.find(src, pid)
        impostor = Proc(**{**p.__dict__, "start": p.start - 50})
        self.assertEqual(src.kill(impostor, False), "이미 사라졌어요")     # A stranger that only shares the PID
        self.assertIsNotNone(self.find(src, pid))
        self.assertIsNone(src.kill(p, False))
        time.sleep(0.5)
        self.assertIsNone(self.find(src, pid))

    @unix
    def test_real_orphan_and_frozen(self):
        src = RealSource()
        first = next(p.name for p in src.sample().procs if p.pid == 1)
        lone = "고아" if first in ("launchd", "systemd", "init") else ""        # Containers often have nothing that adopts orphans
        if sys.platform == "linux":
            from src.linux import cared
            if any(cared(line.partition("::")[2], 0) for line in Path("/proc/self/cgroup").read_text().splitlines()):
                lone = ""                                                       # Started inside a systemd service, as on GitHub: systemd looks after it
        out = subprocess.run(["/bin/sh", "-c", "exec 2>/dev/null; sleep 300 >/dev/null & echo $!"], capture_output=True, text=True, preexec_fn=os.setpgrp)
        pid = int(out.stdout)
        self.addCleanup(finish_off, pid)
        time.sleep(0.5)
        self.assertEqual(self.find(src, pid).trouble, lone)
        os.kill(pid, signal.SIGSTOP)
        time.sleep(0.3)
        p = self.find(src, pid)
        self.assertEqual(p.trouble, "멈춤")
        self.assertIsNone(src.freeze(p, False))
        time.sleep(0.3)
        self.assertEqual(self.find(src, pid).trouble, lone)
        self.assertIsNone(src.freeze(p, True))
        time.sleep(0.3)
        p = self.find(src, pid)
        self.assertTrue(p.stopped)
        self.assertIsNone(src.kill(p, False))              # Caught in one go even when stopped
        time.sleep(0.5)
        self.assertIsNone(self.find(src, pid))

    @unix
    def test_gone_at_the_first_signal(self):
        src, sent = RealSource(), []
        src.me = 999_999                                    # In a container this test itself may be PID 5 or 6
        for p, first in ((replace(proc(5, "zsh"), uid=src.uid), signal.SIGHUP), (replace(proc(6, "node"), uid=src.uid, stat="T"), signal.SIGTERM)):
            def kill(pid, sign):
                sent.append(sign)
                if sign != first:
                    raise ProcessLookupError
            with mock.patch.object(src, "again", return_value=[p]), mock.patch("os.kill", kill):
                self.assertIsNone(src.kill(p, False))           # If the first signal made it leave, it was caught
            self.assertEqual(sent[0], first)
            sent.clear()
            with mock.patch.object(src, "again", return_value=[p]), mock.patch("os.kill", side_effect=ProcessLookupError):
                self.assertEqual(src.kill(p, False), "이미 사라졌어요")

    @unix
    def test_force(self):
        src = RealSource()
        pid = self.spawn(f"exec {sys.executable} -c 'import signal,time; signal.signal(15, signal.SIG_IGN); time.sleep(300)'")
        p = self.find(src, pid)
        self.assertIsNone(src.kill(p, False))
        time.sleep(0.5)
        self.assertIsNotNone(self.find(src, pid))
        self.assertIsNone(src.kill(p, True))
        time.sleep(0.5)
        self.assertIsNone(self.find(src, pid))


class Panels(unittest.TestCase):
    """What the bottom panels say, and what stays in sight above them."""

    def open(self, cols, rows, keys=""):
        app = App(DemoSource(), cols, rows, demo=True, seed=3)
        app.receive(app.source.sample())
        for _ in range(60):
            app.tick(0.1)
        for key in keys.split():
            app.key({"space": " "}.get(key, key))
        return app

    def text(self, app):
        return ["".join(c for c, _ in row).rstrip() for row in app.draw().cells]

    def test_what_is_about_to_be_killed_stays_in_sight(self):
        app = self.open(80, 24, "x enter")
        self.assertEqual((app.mode, app.action), ("confirm", "net"))
        self.assertTrue(any(":3000" in row for row in self.text(app)[:app.edge]))
        with mock.patch.object(app.world, "draw") as draw:
            app.draw()
        self.assertEqual(draw.call_args[0][4], {p.key for p in app.caged})

    def test_what_does_not_quit_can_be_forced_from_the_list(self):
        """It used to be asked politely every time, unless its fish was picked in the aquarium."""
        app = self.open(100, 30)
        asked = []
        app.source.kill_all = lambda procs, force=False: asked.append((sorted(p.title for p in procs), force)) or {p.key: app.source.kill(p, force) for p in procs}

        def kill(*names):
            app.key("x")
            for name in names:
                app.point = next(g[:2] for g in app.catch() if g[0].startswith(name))
                app.catch()
                app.key(" ")
            app.key("enter")
            shown = self.text(app)
            app.asked_at -= 1
            app.key("y")
            app.haul = app.haul[0], app.haul[1] - 10, app.haul[2]
            app.receive(app.source.sample())
            app.tick(0.1)
            return "\n".join(shown)
        self.assertNotIn("강제", kill("Game"))
        self.assertEqual((asked, app.message), ([(["Game"], False)], "Game: 안 꺼졌어요. x에서 다시 고르면 강제로 꺼요"))
        app.key("x")
        self.assertTrue(any("Game" in row and "안 꺼짐" in row for row in self.text(app)))
        app.key("esc")
        shown = kill("Game", "vim")
        self.assertIn("강제로 꺼요: 1개", shown)
        self.assertEqual((asked[1:], app.message), ([(["vim"], False), (["Game"], True)], "2개를 껐어요"))

    def test_paused_here_is_not_ctrl_z(self):
        """And a paused server never answers, so opening it isn't offered."""
        app = self.open(120, 30)
        p = next(p for p in app.everyone() if p.title == "dev-server")
        app.show(p)
        self.assertIn("Enter 열기", self.text(app)[-1])
        app.key("f")
        app.asked_at -= 1
        app.key("y")
        app.receive(app.source.sample())
        rows = "\n".join(self.text(app)[app.edge:])
        self.assertIn("잠깐 멈춰 둠", rows)
        self.assertNotIn("Ctrl+Z", rows)
        self.assertNotIn("Enter 열기", rows)
        app.key("enter")
        self.assertIn("f를 누르면", app.message)
        app.show(next(p for p in app.everyone() if p.title == "Game"))
        app.key("enter")
        self.assertIn("서버가 아니에요", app.message)

    def test_two_projects_with_the_same_command_are_two_rows(self):
        """Both are npm run dev, and closing one used to close the other as well."""
        app = self.open(100, 30)
        shell = next(p for p in app.everyone() if p.name == "zsh")
        for i, port in enumerate((4100, 4101)):
            npm = replace(shell, pid=8000 + 10 * i, ppid=shell.pid, start=time.time() - 900, name="npm run dev", app="node", task="", path="/bin/node", orphan=False, stat="S")
            app.source.procs += [npm, replace(npm, pid=npm.pid + 1, ppid=npm.pid, name="node", ports=(port,))]
        app.receive(app.source.sample())
        app.key("x")
        names = [name for name, _, _ in app.catch()]
        self.assertTrue({"npm run dev :4100", "npm run dev :4101"} <= set(names), names)
        self.assertFalse([name for name in names if name.startswith(("Terminal :", "zsh :"))], names)
        app.key("esc")
        app.show(next(p for p in app.everyone() if p.pid == 8010))
        self.assertIn("포트 4101", self.text(app)[app.edge + 1])
        app.key("enter")
        self.assertIn("localhost:4101", app.message)
        app.key("x")
        self.assertTrue(any("npm run dev" in row and "4101" in row for row in self.text(app)))
        app.key("esc")
        app.key("esc")                                           # Once it is gone, the news and the list of ended programs still tell which one it was
        app.key("x")
        app.point = ("npm run dev :4101", "")
        app.key("enter")
        app.asked_at -= 1
        app.key("y")
        app.receive(app.source.sample())
        app.haul = app.haul[0], app.haul[1] - 10, app.haul[2]
        app.tick(0.1)
        self.assertEqual(app.message, "npm run dev :4101: 껐어요")
        app.key("d")
        self.assertTrue(any("npm run dev :4101" in row for row in self.text(app)))

    def test_a_long_folder_is_called_by_its_end(self):
        from src.only import Only, Want
        long = Want("~/work/clients/somebody/website", folder="/Users/kim/work/clients/somebody/website")
        self.assertEqual((Only([long], 0.0).title, Only([long], 0.0).name), ("…/website",) * 2)
        self.assertEqual([Want("~/shop", folder="/Users/kim/shop").short, Want("a-very-long-name-of-a-program").short], ["~/shop", "a-very-long-name-of-a-program"])

    def test_finds_what_was_typed_with_the_korean_keyboard_on(self):
        app = self.open(80, 24, "/")
        for c in "퍗ㄷ":                                         # v i t e
            app.key(c)
        rows = self.text(app)[app.edge:]
        self.assertIn("퍗ㄷ▏  vite", rows[1])
        self.assertIn("vite :5173", rows[2])
        app.key("enter")
        self.assertEqual(app.world.creatures[app.selected].proc.title, "vite")
        for query, meant in (("고아", "고아"), ("서버", "서버"), ("vite", "vite"), ("ㅋㅋㅋㅋ", "ㅋㅋㅋㅋ"), ("ㅔㅐㄴㅅㅎㄱㄷㄴ", "postgres")):       # Korean words that find something stay as they are
            self.assertEqual(app.heard(query), meant)
        self.assertEqual([p.title for p in app.meant("ㅔㅐㄴㅅㅎㄱㄷㄴ")], ["postgres"])
        app = self.open(80, 24, "o")
        for c in "Game,퍗ㄷ":
            app.key(c)
        self.assertIn("▏  Game,vite", self.text(app)[app.edge + 1])
        app.key("enter")
        self.assertEqual([w.word for w in app.only.wants], ["Game", "vite"])
        app.key("o")
        for c in "새것":                                         # Not running yet, so it may really be called that
            app.key(c)
        self.assertEqual(app.named(app.query), "새것")

    def test_the_aquarium_is_not_in_its_own_list(self):
        diary = Diary(501, 42)
        diary.update([], 1000.0, set())
        diary.update([proc(42, "bowltop.py"), proc(43, "job")], 1015.0, set())
        self.assertEqual([e.proc.pid for e in diary.rows()], [43])

    def test_a_short_list_covers_little(self):
        app = self.open(100, 30, "d")
        app.diary.entries.clear()
        for i in range(12):
            p = replace(app.everyone()[0], pid=70000 + i)
            app.diary.entries[p.key] = Entry(p, end=time.time(), how="끝남")
            self.text(app)
            self.assertEqual(app.rows - app.edge, min(10, max(3, i + 1)) + 4)

    def test_a_zombie_did_quit(self):
        """A parent may never collect what was killed. It used to be said that it didn't quit."""
        app = self.open(100, 30)
        p = next(p for p in app.everyone() if p.title == "vim")
        app.show(p)
        app.source.kill = lambda proc, force: None
        app.key("x")
        app.asked_at -= 1
        app.key("y")
        app.source.procs = [replace(q, stat="Z", slow=True) if q.key == p.key else q for q in app.source.procs]
        app.receive(app.source.sample())
        self.assertIn("껐어요", app.message)
        for _ in range(80):
            app.tick(0.1)
        self.assertIn("껐어요", app.message)
        self.assertNotIn(p.key, app.escaped)
        self.assertNotIn("늦춰", "".join(self.text(app)))

    def test_what_ended_meanwhile_is_no_longer_asked_about(self):
        app = self.open(100, 30, "x space down space enter")
        gone = app.caged[0]
        for left in (app.caged[1:], []):
            app.source.procs = [p for p in app.source.procs if p.key != gone.key and (left or p.key not in {q.key for q in app.caged})]
            app.receive(app.source.sample())
            self.assertEqual([p.key for p in app.caged], [p.key for p in left])
        self.assertEqual((app.mode, app.message), ("watch", "이미 사라졌어요"))

    def test_says_which_of_several_is_working(self):
        self.assertIn("  지금 일하고 있어요", self.text(self.open(100, 30, "x enter")))
        self.assertIn("  dev-server: 지금 일하고 있어요", self.text(self.open(100, 30, "x space down space enter")))

    def test_narrow_windows_keep_names_and_the_ends_of_messages(self):
        self.assertTrue(any("dev-server :3000" in row for row in self.text(self.open(60, 18, "x"))[7:]))
        app = self.open(60, 18, "tab s")
        rows = self.text(app)
        self.assertEqual("  " + app.message, "  " + " ".join(row.strip() for row in rows[-3:-1]))
        self.assertIn("도움말" if not app.selected else "더 보기", rows[-1])
        self.assertFalse([row for row in self.text(self.open(60, 18, "o")) if "이것만 " in row and "…" in row])

    def test_a_tiny_window_says_only_what_matters(self):
        rows = self.text(self.open(44, 14, "x"))
        self.assertTrue(any(":3000" in row and row.endswith("일하는 중") for row in rows), rows)
        self.assertFalse([row for row in rows[7:-2] if row.endswith("…")], rows)

    def test_no_zero_after_the_hours(self):
        from src.world import ago
        self.assertEqual([ago(s) for s in (3600, 3660, 86400, 86400 + 3599, 90000, 2 * 86400 + 59 * 60)], ["1시간", "1시간 1분", "1일", "1일", "1일 1시간", "2일"])


class Elsewhere(unittest.TestCase):
    """Keys mean what the open panel points at, never the fish picked before it was opened."""

    def app(self, *ps):
        app = App(DemoSource(), 100, 30, demo=True, seed=1)
        app.receive(Sample(list(ps), 8 << 30, 16 << 30) if ps else app.source.sample())
        return app

    def nobody(self):
        """Opens the reasons on a full disk, which is nobody's fault, with a fish picked earlier."""
        app = self.app()
        app.key("tab")
        quiet = [replace(p, cpu=1.0, gpu=0.0, disk=(0.0, 0.0), net=(0.0, 0.0)) for p in app.world.sample.procs]
        app.receive(replace(app.world.sample, disk=0.96, procs=quiet))
        app.world.toiled.clear()
        app.world.gains.clear()
        app.answers = None, {}
        app.key("w")
        app.cursor = next(i for i, r in enumerate(app.reasons()) if not r.who)
        self.assertIsNotNone(app.selected)
        return app

    def test_a_reason_with_nobody_to_blame(self):
        app = self.nobody()
        app.key("x")
        self.assertEqual((app.mode, app.target), ("net", None))
        for key, mode in (("s", "watch"), ("f", "watch"), ("o", "only"), ("p", "watch"), ("b", "watch")):
            app = self.nobody()
            app.key(key)
            self.assertEqual((app.mode, app.target, app.selected, app.only), (mode, None, None, None), key)
            self.assertFalse(app.slowed or app.iced or app.world.bells, key)

    def test_an_ended_row(self):
        for key, mode in (("o", "only"), ("t", "diary")):
            app = self.app()
            app.key("tab")
            done = proc(8888, "done_job", uid=app.source.uid, start=time.time() - 500)
            app.diary.update([*app.everyone(), done], time.time() - 2, set())
            app.diary.update(app.everyone(), time.time(), set())
            app.key("d")
            self.assertEqual(app.diary.rows()[0].proc.title, "done_job")
            app.key(key)
            self.assertEqual((app.mode, app.only), (mode, None), key)

    def test_a_command_named_as_an_app(self):
        uid, home = DemoSource().uid, "/Applications/Docker.app/Contents/"
        main = replace(proc(8001, "Docker", mb=200, uid=uid, path=home + "MacOS/Docker"), app="Docker")
        helper = replace(proc(8002, "Helper", mb=100, uid=uid, path=home + "Helpers/Helper"), app="Docker")
        typed = proc(8003, "Docker", uid=uid, path="/usr/local/bin/Docker")
        for ps in ((typed, main, helper), (main, helper, typed)):
            self.assertEqual([(name, sorted(p.pid for p in ps)) for name, _, ps in self.app(*ps).others()], [("Docker", [8001, 8003])])

    def test_children_of_a_closed_shell_stay(self):
        uid = DemoSource().uid
        shell, child, other = proc(7001, "zsh", uid=uid), proc(7002, "node", ppid=7001, uid=uid), proc(7003, "python3", uid=uid)
        app = self.app(shell, child, other)
        app.show(shell)
        app.key("o")
        app.receive(Sample([replace(child, ppid=1), other], 8 << 30, 16 << 30))
        app.show(other)
        self.assertEqual(app.only.keys, {child.key, other.key})
        app.receive(Sample([replace(child, ppid=1), other], 8 << 30, 16 << 30))
        self.assertEqual(app.only.keys, {child.key, other.key})

    def test_parent_is_the_app_it_was_started_for(self):
        uid = DemoSource().uid
        safari = replace(proc(500, "Safari", uid=uid, path="/Applications/Safari.app/Contents/MacOS/Safari"), app="Safari")
        helper, lost = proc(501, "WebKit.GPU", uid=uid), replace(proc(502, "node", uid=uid), orphan=True)
        app = self.app(safari, helper, lost)
        app.source.owners = lambda procs: {501: 500, 502: 500}
        app.answers = None, {}
        app.show(helper)
        app.key("p")
        self.assertEqual(app.selected, safari.key)
        app.show(lost)
        app.key("p")
        self.assertEqual(app.selected, lost.key)

    def test_slowed_along_and_left_by_the_one_in_between(self):
        uid = DemoSource().uid
        ps = [proc(10, "launcher", uid=uid), proc(11, "wrapper", ppid=10, uid=uid), proc(12, "worker", ppid=11, uid=uid)]
        app = self.app(*ps)
        app.source.procs = ps
        app.show(ps[0])
        app.key("s")
        app.receive(Sample(app.source.procs, 8 << 30, 16 << 30))
        app.source.procs = [replace(p, ppid=1) for p in app.source.procs if p.pid != 11]
        for _ in range(2):
            app.receive(Sample(app.source.procs, 8 << 30, 16 << 30))
        app.restore()
        self.assertEqual([(p.name, p.slow) for p in app.source.procs], [("launcher", False), ("worker", False)])

    def test_ports_of_a_moment_ago_are_still_looked_at(self):
        app = self.app()
        app.loosen([3000], 50.0)
        app.loosen([], 60.0)
        self.assertEqual((app.freed[0], app.freed[2]), ({3000}, 50.0))
        app.loosen([8080], 60.0)
        self.assertEqual((app.freed[0], app.freed[2]), ({3000, 8080}, 50.0))

    def test_address_in_a_row_ends_where_it_ends(self):
        for row, want in (("Server listening on http://127.0.0.1:3000/, ready in 120ms", "http://127.0.0.1:3000/"), ("http://localhost:5173/app (press h)", "http://localhost:5173/app"),
                          ("Running (http://localhost:80/)", "http://localhost:80/")):
            app = self.app()
            app.key("o")
            app.key(("paste", row))
            self.assertEqual(app.query, want)

    def screen(self, app):
        return ["".join(c for c, _ in row).replace("\0", "") for row in app.draw().cells]

    def test_a_syllable_answers_nothing(self):
        """A Korean letter put together holds several keys, and one of them may be y."""
        app = self.app()
        for start in ("watch", "confirm"):
            for letter in "요교표가너":
                app.show(next(p for p in app.everyone() if p.name == "Game"))
                app.mode = "watch"
                if start == "confirm":
                    app.key("x")
                    app.asked_at -= 9
                with mock.patch.object(app, "cast") as cast:
                    app.key(letter)
                    cast.assert_not_called()
                if start == "confirm":
                    self.assertEqual((app.mode, app.answer), ("confirm", 0), letter)

    def test_nothing_in_the_panel(self):
        """With no row there is nothing to act on, whatever was picked before."""
        for panel, empty in (("w", "reasons"), ("g", "catch")):
            for key, mode in (("s", "watch"), ("o", "only"), ("b", "watch")):
                app = self.app()
                app.key("tab")
                with mock.patch.object(app, empty, return_value=[]):
                    app.key(panel)
                    app.key(key)
                self.assertEqual((app.mode, app.selected, app.only), (mode, None, None), (panel, key))
                self.assertFalse(app.slowed or app.world.bells)

    def test_only_this_from_outside_the_scope(self):
        uid = DemoSource().uid
        top, job, other = proc(10, "launcher", uid=uid), proc(11, "pytest", ppid=10, uid=uid), proc(12, "Game", uid=uid, cpu=300)
        for panel, want in (("t", top), ("w", other)):
            app = self.app(top, job, other)
            app.show(job)
            app.key("o")
            if panel == "w":
                app.pass_on("o", other)
            else:
                app.key("t")
                app.cursor = 0
                app.key("o")
            self.assertEqual((app.only and app.only.tops, app.selected), ({want.key}, want.key), panel)
            self.assertEqual([[w.key for w in r] for r in app.recent], [[job.key]], panel)

    def test_a_helper_does_not_stand_in_for_its_app(self):
        uid, home = DemoSource().uid, "/Applications/Safari.app/Contents/MacOS/"
        main, helper = (replace(proc(pid, name, mb=mb, uid=uid, path=home + name), app="Safari") for pid, name, mb in ((2001, "Safari", 100), (2002, "Helper", 900)))
        app = self.app(main, helper)
        app.source.owners = lambda procs: {2002: 2001}
        app.answers = None, {}
        self.assertEqual([[p.pid for p in ps] for _, _, ps in app.others()], [[2001]])
        app = self.app(replace(main, stat="T"), replace(helper, ppid=2001))
        self.assertEqual(([[p.pid for p in ps] for _, _, ps in app.suspects()], app.others()), ([[2001]], []))

    def test_white_is_only_what_the_panel_points_at(self):
        app = self.app()
        game = next(p for p in app.everyone() if p.name == "Game")
        app.show(game)
        with mock.patch.object(app.world, "draw") as draw:
            app.draw()
            self.assertEqual(draw.call_args[0][1], game.key)
            app.key("g")
            app.point = next(g[:2] for g in app.catch() if game not in g[2])
            app.draw()
            self.assertEqual((draw.call_args[0][1], bool(draw.call_args[0][4])), (None, True))
            app.key("esc")
            app.draw()
            self.assertEqual(draw.call_args[0][1], game.key)

    def test_an_orphan_adopted_by_another_has_no_parent(self):
        uid = DemoSource().uid
        keeper, lost = proc(1500, "systemd", uid=uid), replace(proc(1501, "node", ppid=1500, uid=uid), orphan=True)
        app = self.app(keeper, lost)
        self.assertIsNone(app.above(lost))

    def test_the_graph_covers_no_words(self):
        app = App(DemoSource(), 80, 24, demo=True, seed=1)
        for _ in range(8):
            app.receive(app.source.sample())
        whale = next(p for p in app.everyone() if p.name.startswith("Docker") or p.app == "Docker")
        app.world.sample = replace(app.world.sample, boxes=[(name, "") for name in ("frontend-webapp", "postgres-primary", "redis-cache-01", "celery-worker-1", "nginx-proxy")])
        app.show(whale)
        with mock.patch.object(app, "graph") as graph:
            rows = self.screen(app)
        x, y, wide = graph.call_args[0][2:]
        row = [c for c, _ in app.draw().cells[y]]
        self.assertIn("frontend", next(r for r in rows if "❯" in r))
        with mock.patch.object(app, "graph"):
            self.assertEqual("".join(c for c, _ in app.draw().cells[y][x:x + wide]).strip(), "", row)

    def test_who_it_was_is_told_in_a_narrow_window(self):
        app = App(DemoSource(), 60, 20, demo=True, seed=1)
        app.receive(app.source.sample())
        game = next(p for p in app.everyone() if p.name == "Game")
        found = [why.Reason(why.BAD, "The disk is read and written nonstop (500MB/s)", [("Game", "500MB/s", [game])], "A tip"),
                 why.Reason(why.BAD, "Memory has run short", [("Game", "4.0GB", [game])], "A tip")]
        with mock.patch.object(app, "reasons", return_value=found):
            app.key("w")
            rows = self.screen(app)
            self.assertTrue(any("Memory has run short" in row and "Game 4.0GB" in row for row in rows), rows)
            self.assertTrue(any("Game 500MB/s" in row for row in rows), rows)

    def test_gone_by_now_is_told_in_a_narrow_window(self):
        for cols in (60, 64, 72, 80, 120):
            app = App(DemoSource(), cols, 24, demo=True, seed=1)
            uid = app.source.uid
            job = replace(proc(900, "a_rather_long_name_of_a_job", cpu=400, uid=uid), watts=40.0)
            for procs in ([job], [job], []):
                app.receive(Sample([proc(5, "Notes", uid=uid), *procs], 8 << 30, 16 << 30))
                app.tape.due = 0
            app.tape.frames.extend(list(app.tape.frames)[:1] * 6)
            app.key("r")
            app.past.sample = replace(app.past.sample, procs=[job])
            self.assertTrue(any(row.rstrip().endswith("지금은 없음") and "CPU  400%" in row for row in self.screen(app)), (cols, self.screen(app)))

    def test_killing_one_with_a_bell_is_no_news(self):
        app = self.app()
        game = next(p for p in app.everyone() if p.name == "Game")
        app.source.kill = lambda p, force=False: None
        app.show(game)
        app.key("b")
        app.target, app.action, app.force = game, "kill", False
        app.cast()
        app.receive(Sample([p for p in app.everyone() if p.key != game.key], 8 << 30, 16 << 30))
        self.assertEqual((app.alarms, app.world.bells), ([], set()))
        self.assertIn(tr("{title}: killed", title="Game"), app.message)

    def test_a_shell_that_went_on_to_another_server(self):
        """The row said :3000, and that one is gone."""
        uid = DemoSource().uid
        shell, old = replace(proc(10, "sh", uid=uid), orphan=True), replace(proc(11, "node", ppid=10, uid=uid), ports=(3000,))
        app, asked = self.app(shell, old), []
        app.source.kill_all = lambda procs, force=False: asked.extend(procs) or {p.key: None for p in procs}
        app.key("x")
        app.key("enter")
        self.assertEqual([p.pid for p in app.caged], [10])
        app.receive(Sample([shell, replace(proc(12, "python3", ppid=10, uid=uid), ports=(8080,))], 8 << 30, 16 << 30))
        app.cast()
        self.assertEqual((asked, app.message), ([], tr("It's already gone")))

    def test_one_of_several_that_stays_takes_nobody_along_later(self):
        uid = DemoSource().uid
        npm, node, other = replace(proc(10, "node", uid=uid), task="npm run dev"), replace(proc(11, "node", ppid=10, uid=uid), ports=(3000,)), proc(12, "Game", uid=uid)
        app = self.app(npm, node, other)
        app.source.kill_all = lambda procs, force=False: {p.key: None for p in procs}
        app.caged, app.action = [npm, other], "net"
        app.cast()
        self.assertTrue(app.under)
        real = time.monotonic
        with mock.patch("src.app.time.monotonic", lambda: real() + 20):
            app.receive(Sample([npm, node], 8 << 30, 16 << 30))
        self.assertEqual(app.under, {})

    def test_slowed_along_and_left_right_before_leaving(self):
        """The one that was slowed has ended since the last look, and the one under it is still slow."""
        uid = DemoSource().uid
        app = self.app(proc(10, "launcher", uid=uid), proc(11, "worker", ppid=10, uid=uid))
        app.source.procs = app.everyone()
        app.show(app.source.procs[0])
        app.key("s")
        app.receive(Sample(app.source.procs, 8 << 30, 16 << 30))
        app.source.procs = [replace(p, ppid=1) for p in app.source.procs if p.pid == 11]
        app.restore()
        self.assertEqual([p.slow for p in app.source.procs], [False])

    def test_a_folder_that_cannot_be_shown_as_it_is(self):
        """Pasting cd with a name made fit for the screen would go elsewhere, or nowhere."""
        app = App(DemoSource(), 100, 30, seed=1)
        job = proc(900, "node", uid=app.source.uid)
        app.source.command = lambda p: "node x.js"
        for folder, ok in (("/tmp/plain", True), ("/tmp/없는?폴더", False), (tempfile.gettempdir(), True)):
            app.source.folder = lambda p: folder
            self.assertEqual(bool(app.recipe(job)), ok, folder)

    def test_every_reason_can_be_seen(self):
        app = self.app()
        found = [why.Reason(why.BAD, f"reason {i}", [], "") for i in range(9)]
        with mock.patch.object(app, "reasons", return_value=found):
            app.key("w")
            for i in range(9):
                text = "\n".join("".join(c for c, _ in row) for row in app.draw().cells)
                self.assertIn(f"● reason {i}", next(row for row in text.split("\n") if "❯" in row))
                app.key("down")


class SplitKeys(unittest.TestCase):
    """A terminal far away may send one key in two pieces."""

    def hear(self, *pieces):
        """What the aquarium does with these, each coming a moment after the one before."""
        app, sampler = App(DemoSource(), 100, 30, demo=True, seed=1), mock.Mock(rest=1, error="")
        app.receive(app.source.sample())
        sampler.take.return_value = None
        left, heard, real = list(pieces), [], app.key

        class Far:
            wide, due, pause = frozenset(), 0.0, 0

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def write(self, text):
                pass

            def wait(self, seconds):
                self.pause += 1
                if self.pause % 3 == 1 and left:
                    return True
                time.sleep(min(seconds, 0.01))
                return not left and self.pause > 30

            def read(self):
                return left.pop(0) if left else None

        def key(event):
            heard.append(event)
            real(event)
        with mock.patch("src.app.Terminal", return_value=Far()), mock.patch("src.app.Console", return_value=Far()), mock.patch("src.app.guard"), mock.patch("src.app.window", return_value=(100, 30)), \
                mock.patch.object(app, "key", key):
            run(app, sampler, 30)
        return heard

    def test_rest_of_a_key_is_waited_for(self):
        self.assertEqual(self.hear("\x1b[200", "~q\x1b[201~"), [("paste", "q")])
        self.assertEqual(self.hear("\x1b[", "A"), ["up"])
        self.assertEqual(self.hear("\x1b[<0;5", ";6M"), [("click", 4, 5)])

    def test_odd_ones_are_swallowed(self):
        for odd in ("\x1b[<0;1:2;3M", "\x1b[<0;;3M", "\x1bO5P", "\x1bO1;2Q"):
            self.assertEqual(parse_keys(odd + "a"), (["a"], ""), odd)
        self.assertEqual(parse_keys("\x1bO1;5A"), (["up"], ""))

    def test_second_signal_lets_it_put_things_back(self):
        app, kept = App(DemoSource(), 100, 30, demo=True), []
        with mock.patch("src.app.guard", lambda stop, last: kept.append(stop)), mock.patch("src.app.Painter", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                run(app, mock.Mock(), 15)
        with self.assertRaises(KeyboardInterrupt):
            kept[0]()
        self.assertTrue(app.cut and app.quit)
        kept[0]()

class Keys(unittest.TestCase):
    def test_click_without_a_place(self):
        self.assertEqual(parse_keys("\x1b[<0;;Mq")[0], ["q"])

    def test_windows_console_records(self):
        """Only the characters pressed, from the INPUT_RECORDs the Windows console gives."""
        from src.term import typed
        key = lambda c, down=1, times=1: struct.pack("<HxxiHHHHI", 1, down, times, 0, 0, c, 0)
        records = key(0x1B) + key(0x5B) + key(0x41) + key(0x41, 0) + struct.pack("<Hxx16x", 4) + key(0xAC00) + key(0) + key(0x78, times=2)
        self.assertEqual(typed(records).decode("utf-16-le"), "\x1b[A가xx")
        self.assertEqual(parse_keys(typed(records).decode("utf-16-le"))[0], ["up", "가", "x", "x"])

    def test_what_a_terminal_may_send_never_counts_as_keys(self):
        for sent in ("\x1b[?1;2c", "\x1b[>0;1c", "\x1b[M !!", "\x1b[[A", "\x1bP1$rx\x1b\\", "\x1b_Gx\x1b\\", "\x1b]52;c;x\x07", "\x1b[120;2:3u", "\x1b[1 q", "\x1b[201~", "\ufffd"):
            self.assertEqual(parse_keys(sent + "z"), (["z"], ""), repr(sent))
        for half in ("\x1b[?1", "\x1b[M !", "\x1b[[", "\x1b[1 "):
            self.assertEqual(parse_keys(half), ([], half))

    def test_korean_letters_are_the_keys_they_were_typed_with(self):
        from src.app import plain, strokes
        self.assertEqual([strokes(c) for c in "토쇼뷁가힣ㅁㄳㅘ\u1110\u1169\u11bb"], ["xh", "ty", "qnpfr", "rk", "glg", "a", "rt", "hk", "x", "h", "t"])
        self.assertEqual([plain(c) for c in ("ㅌ", "Ｘ", "X", "\u3000", "토", "up")], ["x", "x", "x", " ", "토", "up"])
        for letters, mode in (("ㅌ", "net"), ("애", "only"), ("객", "only"), ("ㅈ", "why")):
            app = App(DemoSource(), 100, 30, demo=True, seed=1)
            app.receive(app.source.sample())
            app.key(letters)
            self.assertEqual((app.mode, app.query), (mode, ""), letters)
        app.key("esc")
        for c in "/토":                                          # Where one types, it is text
            app.key(c)
        self.assertEqual(app.query, "토")
        app.key("esc")
        app.key(("paste", "\u1112\u1161\u11ab"))               # Taken apart, as the Finder gives it
        self.assertEqual(app.query, "한")

    def test_parse(self):
        self.assertEqual(parse_keys("\x1b[A\x1bOBq\t"), (["up", "down", "q", "tab"], ""))
        self.assertEqual(parse_keys("\x1b[<0;5;7M\x1b[<0;5;7m"), ([("click", 4, 6)], ""))
        self.assertEqual(parse_keys("a\x1b["), (["a"], "\x1b["))
        self.assertEqual(parse_keys("\x1b", final=True), (["esc"], ""))
        self.assertEqual(parse_keys("\x1b[200~xy\x1b[201~n"), ([("paste", "xy"), "n"], ""))        # Pasting doesn't press any keys
        self.assertEqual(parse_keys("\x1bb\x1bf\x1b\x7f\x17\x15"), (["left", "right", "word", "word", "wipe"], ""))          # Option on the Mac's Terminal
        self.assertEqual(parse_keys("\x1bq"), (["esc", "q"], ""))
        self.assertEqual(parse_keys("\x1b[200~xy")[0], [])
