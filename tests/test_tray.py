"""The tray aquarium on Linux and Windows."""
import os
import re
import unittest
from dataclasses import replace
from unittest import mock

from tests.common import HERE, proc, WINDOWS, WINE
from src import VERSION, tray, tray_linux
from src.draw import width
from src.lang import tr
from src.procs import DemoSource
from src.tray import Tank, Tray, forgotten, groups


def flat(rows):
    for row in rows:
        yield row
        yield from flat(row.kids)


class Fake(DemoSource):
    """Practice processes, with what only a real source has."""
    def close(self):
        self.closed = True


class Pictures(unittest.TestCase):
    def test_every_size_is_filled(self):
        for wide in (16, 20, 22, 24, 32, 40, 48, 64):
            for level, cpu in ((0, 0), (0.5, 20), (1, 90), (3, 5000)):
                tank = Tank()
                tank.stock(level, "a", cpu, True)
                for _ in range(60):
                    tank.step(1.0)
                    dots = tank.picture(wide)
                    self.assertEqual(len(dots), wide * wide * 4)
                self.assertIn(bytes((0xF2, 0xC1, 0x4E, 255)), dots)          # The light

    def test_the_light_is_only_for_servers_left_behind(self):
        tank = Tank()
        tank.stock(0.5, "a", 20, False)
        self.assertNotIn(bytes((0xF2, 0xC1, 0x4E, 255)), tank.picture(22))

    def test_it_moves_little(self):
        """Easy on the eyes, and each new picture costs the panel some work."""
        for cpu, most in ((0, 1), (30, 1.5), (400, 3)):
            tank, seen = Tank(), []
            tank.stock(0.5, "a", cpu, False)
            for _ in range(120):
                tank.step(0.5)
                seen.append(tank.look(22))
            self.assertLessEqual(sum(a != b for a, b in zip(seen, seen[1:])) / 60, most, cpu)

    def test_the_same_fish_as_on_the_mac(self):
        text = (HERE / "src" / "bar" / "bar.swift").read_text("utf-8")
        rows = re.findall(r'"([#x.-]+)"', text[text.index("let bodies"):text.index("struct Ink")])
        for part in (*tray.BODIES, *(tail for _, tail in tray.TAILS)):
            self.assertTrue(any(tuple(rows[i:i + len(part)]) == part for i in range(len(rows))), part)


class Menu(unittest.TestCase):
    def setUp(self):
        self.source, self.opened = Fake(), []
        self.tray = Tray(self.source, lambda: self.opened.append(1))
        self.tray.measure()

    def find(self, start, rows=None):
        return next(row for row in flat(rows or self.tray.rows()) if row.text.startswith(start))

    def test_servers_left_behind_come_first(self):
        rows = self.tray.rows()
        texts = [row.text for row in rows]
        self.assertEqual(texts[texts.index(tr("Left behind")) + 1], "dev-server :3000")
        self.assertIn("dev-server :3000", self.tray.tip())
        self.assertTrue(self.tray.tank.light)
        self.source.procs = [p for p in self.source.procs if p.name != "dev-server"]
        self.tray.measure()
        self.assertNotIn(tr("Left behind"), [row.text for row in self.tray.rows()])
        self.assertFalse(self.tray.tank.light)

    def test_a_long_name_does_not_make_the_menu_wide(self):
        self.source.procs = [replace(proc(10, "x" * 200), orphan=True, uid=self.source.uid, ports=(5173,))]
        self.tray.measure()
        self.assertLess(max(len(row.text) for row in flat(self.tray.rows())), 60)
        self.assertLess(len(self.tray.tip()), 80)

    def test_a_deep_folder_does_not_either(self):
        for place, want in (("~/shop", "~/shop"), ("~/" + "deep/" * 30 + "shop/web", "/deep/shop/web"), ("C:/" + "가" * 80, "…")):
            short = tray.brief(place)
            self.assertLessEqual(width(short), 40)
            self.assertTrue(short.endswith(want), short)

    def test_the_big_fish_stays_under_water(self):
        for level in range(0, 101, 5):
            for wide in (16, 20, 24, 32, 48):
                tank, n = Tank(), wide // max(1, wide // 16)
                tank.stock(level / 100, "a", 300, False)
                self.assertTrue(not tank.look(n)[1] or tank.top(n) + 1 <= n - 8, (level, wide))
        self.assertTrue(tank.look(16)[1])

    def test_what_holds_the_port_may_be_a_child(self):
        npm = replace(proc(10, "npm"), orphan=True, uid=501)
        node = replace(proc(11, "node"), ppid=10, ports=(5173,), uid=501)
        other = replace(proc(12, "node"), ppid=1, ports=(80,), uid=501)
        self.assertEqual(forgotten([other, node, npm], 501), [(npm, node)])
        self.assertEqual(forgotten([other, node, npm], 502), [])

    def test_a_database_may_be_left_on_purpose(self):
        base = replace(proc(10, "redis-server"), orphan=True, uid=501, ports=(6379,))
        shell = replace(proc(11, "sh"), orphan=True, uid=501)
        self.assertEqual(forgotten([base], 501), [])
        self.assertEqual(forgotten([shell, replace(base, ppid=11, orphan=False)], 501)[0][0], shell)

    def test_kills_only_after_asking_once_more(self):
        server = self.find("dev-server :3000")
        ask = self.find(tr("Kill"), server.kids)
        self.assertEqual(ask.key, ())                           # It only opens what asks
        choices = [row for row in ask.kids if row.key]
        self.assertEqual([row.text for row in choices], [tr("Don't kill"), tr("Kill it")])
        before = len(self.source.procs)
        self.tray.do(choices[0].key)
        self.assertTrue(self.tray.jobs.empty())
        self.tray.do(choices[1].key)
        self.tray.jobs.get()()
        self.assertEqual(len(self.source.procs), before - 1)
        self.assertFalse(any(p.name == "dev-server" for p in self.source.procs))

    def test_one_that_stays_is_killed_by_force_next(self):
        name = lambda: next(row for row in self.tray.rows() if row.text.startswith("Game"))
        self.tray.do(name().kids[-1].kids[-1].key)
        self.tray.jobs.get()()
        self.tray.measure()
        self.assertTrue(any(p.name == "Game" for p in self.source.procs))
        self.assertEqual(name().kids[-1].text, tr("Force kill"))
        self.tray.do(name().kids[-1].kids[-1].key)
        self.tray.jobs.get()()
        self.assertFalse(any(p.name == "Game" for p in self.source.procs))

    def test_the_server_under_a_shell_goes_too(self):
        npm = replace(proc(10, "npm"), orphan=True, uid=self.source.uid)
        node = replace(proc(11, "node"), ppid=10, ports=(5173,), uid=self.source.uid)
        self.source.procs, said = [npm, node], []
        self.tray.measure()
        self.source.kill_all = lambda procs, force=False: said.append(([p.name for p in procs], force)) or {p.key: None for p in procs}
        self.tray.act("kill", [npm.key])
        self.source.procs = [replace(node, ppid=1, orphan=True)]
        self.tray.measure()
        self.assertEqual(said, [(["npm"], False)])              # It may be on its way out, so it gets a moment
        with mock.patch.object(tray.time, "monotonic", return_value=tray.time.monotonic() + 2):
            self.tray.measure()
            self.tray.measure()
        self.assertEqual(said, [(["npm"], False), (["node"], False)])
        self.assertTrue(self.find(tr("Asked to quit, but it's still running")))
        self.assertTrue(self.find(tr("Force kill")))

    def test_a_server_that_goes_on_much_later_is_left_alone(self):
        npm = replace(proc(10, "npm"), orphan=True, uid=self.source.uid)
        node = replace(proc(11, "node"), ppid=10, ports=(5173,), uid=self.source.uid)
        self.source.procs = [npm, node]
        self.tray.measure()
        self.source.kill_all = lambda procs, force=False: {p.key: None for p in procs}
        self.tray.act("kill", [npm.key])
        self.source.kill_all = mock.Mock()
        with mock.patch.object(tray.time, "monotonic", return_value=tray.time.monotonic() + 60):
            self.source.procs = [replace(node, ppid=1, orphan=True)]
            self.tray.measure()
        self.source.kill_all.assert_not_called()

    def test_the_system_is_left_alone(self):
        rows = [row for row in self.tray.rows() if row.text.startswith("WindowServer")]
        self.assertEqual([[kid.key for kid in row.kids] for row in rows], [[()]])

    def test_what_was_slowed_is_put_back(self):
        game = next(p for p in self.source.procs if p.name == "Game")
        self.tray.act("slow", [game.key])
        self.tray.measure()
        row = next(row for row in self.tray.rows() if row.text.startswith("Game"))
        self.assertEqual(row.kids[0].text, tr("Back to full speed"))
        self.tray.close()
        self.assertFalse(next(p for p in self.source.procs if p.name == "Game").slow)
        self.assertTrue(self.source.closed)

    def test_what_was_slowed_along_is_put_back_too(self):
        """It stays slow after the one above it has ended."""
        top, kid = replace(proc(10, "launcher"), uid=self.source.uid), replace(proc(11, "worker"), ppid=10, uid=self.source.uid)
        self.source.procs = [top, kid]
        self.tray.measure()
        self.tray.act("slow", [top.key])
        self.tray.measure()
        self.source.procs = [replace(p, ppid=1) for p in self.source.procs if p.pid == 11]
        self.tray.measure()
        row = next(row for row in self.tray.rows() if row.text.startswith("worker"))
        self.assertEqual(row.kids[0].text, tr("Back to full speed"))
        self.tray.close()
        self.assertFalse(self.source.procs[0].slow)

    def test_what_was_slowed_along_outlives_the_one_in_between(self):
        uid = self.source.uid
        self.source.procs = [replace(proc(10, "launcher"), uid=uid), replace(proc(11, "wrapper"), ppid=10, uid=uid), replace(proc(12, "worker"), ppid=11, uid=uid)]
        self.tray.measure()
        self.tray.act("slow", [(10, 1000.0)])
        self.tray.measure()
        self.source.procs = [replace(p, ppid=1) for p in self.source.procs if p.pid != 11]
        for _ in range(2):
            self.tray.measure()
        self.tray.close()
        self.assertEqual([(p.name, p.slow) for p in self.source.procs], [("launcher", False), ("worker", False)])

    def test_another_of_the_same_name_stays_slow(self):
        ours, other = (replace(proc(pid, "render"), uid=self.source.uid) for pid in (44, 45))
        self.source.procs = [ours]
        self.tray.measure()
        self.tray.act("slow", [ours.key])
        self.source.procs.append(replace(other, slow=True))
        self.tray.measure()
        row = next(row for row in self.tray.rows() if row.text.startswith("render"))
        self.assertEqual(row.kids[0].text, tr("Back to full speed"))
        self.tray.do(row.kids[0].key)
        self.tray.jobs.get()()
        self.assertEqual([p.slow for p in self.source.procs], [False, True])

    def test_an_old_row_means_the_server_that_was_seen(self):
        """The shell may have gone on to start something else since the menu was opened."""
        uid = self.source.uid
        shell, node = replace(proc(10, "sh"), orphan=True, uid=uid), replace(proc(11, "node"), ppid=10, ports=(3000,), uid=uid)
        self.source.procs, said = [shell, node], []
        self.source.kill_all = lambda procs, force=False: said.append([p.pid for p in procs]) or {p.key: None for p in procs}
        self.tray.measure()
        key = self.find("node :3000").kids[-1].kids[-1].key
        self.source.procs = [shell, replace(proc(12, "python3"), ppid=10, ports=(8080,), uid=uid)]
        self.tray.measure()
        with mock.patch.object(tray, "notify") as told:
            self.tray.do(key)
            self.tray.jobs.get()()
            told.assert_called_once_with(tr("It's already gone"))
        self.assertEqual((said, self.tray.under), ([], {}))
        self.source.procs = [shell, replace(node, pid=13)]       # Started again by itself, which is still the one that was meant
        self.tray.measure()
        self.tray.do(key)
        self.tray.jobs.get()()
        self.assertEqual(said, [[10]])

    def test_one_opened_again_is_asked_first(self):
        """The one that wouldn't quit is still there, but the new one of the same name was never asked."""
        old, new = (replace(proc(pid, "Game"), uid=self.source.uid) for pid in (44, 45))
        self.source.procs, said = [old], []
        self.source.kill_all = lambda procs, force=False: said.append(([p.pid for p in procs], force)) or {p.key: None for p in procs}
        name = lambda: next(row for row in self.tray.rows() if row.text.startswith("Game")).kids[-1]
        self.tray.measure()
        for procs, text in (([old], tr("Kill")), ([old, new], tr("Kill")), ([old, new], tr("Force kill"))):
            self.source.procs = procs
            self.tray.measure()
            self.assertEqual(name().text, text)
            self.tray.do(name().kids[-1].key)
            self.tray.jobs.get()()
        self.assertEqual(said, [([44], False), ([44, 45], False), ([44, 45], True)])

    def test_one_under_a_shell_that_was_never_asked(self):
        """The shell was asked before and stayed, but what it runs now is new."""
        uid = self.source.uid
        shell, old, new = replace(proc(10, "sh"), orphan=True, uid=uid), *(replace(proc(pid, "node"), ppid=10, ports=(3000,), uid=uid) for pid in (11, 12))
        self.source.kill_all = lambda procs, force=False: {p.key: None for p in procs}
        for server, text in ((old, tr("Kill")), (old, tr("Force kill")), (new, tr("Kill"))):
            self.source.procs = [shell, server]
            self.tray.measure()
            ask = self.find("node :3000").kids[-1]
            self.assertEqual(ask.text, text, server.pid)
            self.tray.do(ask.kids[-1].key)
            self.tray.jobs.get()()

    def test_another_kind_of_server_on_the_same_port(self):
        uid = self.source.uid
        shell, node, other = replace(proc(10, "sh"), orphan=True, uid=uid), *(replace(proc(pid, name), ppid=10, ports=(3000,), uid=uid) for pid, name in ((11, "node"), (12, "python3")))
        self.source.procs, said = [shell, node], []
        self.source.kill_all = lambda procs, force=False: said.append(procs) or {p.key: None for p in procs}
        self.tray.measure()
        key = self.find("node :3000").kids[-1].kids[-1].key
        self.source.procs = [shell, other]
        self.tray.measure()
        with mock.patch.object(tray, "notify"):
            self.tray.do(key)
            self.tray.jobs.get()()
        self.assertEqual(said, [])

    def test_one_that_turned_into_a_database_is_left_alone(self):
        uid = self.source.uid
        npm, node = replace(proc(10, "npm"), orphan=True, uid=uid), replace(proc(11, "sh"), ppid=10, ports=(5173,), uid=uid)
        self.source.procs, said = [npm, node], []
        self.tray.measure()
        self.source.kill_all = lambda procs, force=False: said.append([p.pid for p in procs]) or {p.key: None for p in procs}
        self.tray.act("kill", [npm.key])
        self.source.procs = [replace(node, name="postgres", app="postgres", path="postgres", ppid=1, orphan=True)]
        self.tray.measure()
        with mock.patch.object(tray.time, "monotonic", return_value=tray.time.monotonic() + 2):
            self.tray.measure()
        self.assertEqual((said, self.tray.under), ([[10]], {}))

    def test_slowed_along_and_left_right_before_leaving(self):
        uid = self.source.uid
        self.source.procs = [replace(proc(10, "launcher"), uid=uid), replace(proc(11, "worker"), ppid=10, uid=uid)]
        self.tray.measure()
        self.tray.act("slow", [(10, 1000.0)])
        self.tray.measure()
        self.source.procs = [replace(p, ppid=1) for p in self.source.procs if p.pid == 11]
        self.tray.close()
        self.assertEqual([p.slow for p in self.source.procs], [False])

    def test_slowed_right_before_leaving_is_put_back(self):
        self.tray.start()
        self.tray.do(("slow", next(p for p in self.source.procs if p.name == "Game").key))
        self.tray.close()
        self.assertFalse(self.tray.worker.is_alive())
        self.assertFalse(next(p for p in self.source.procs if p.name == "Game").slow)

    def test_says_when_it_did_not_work(self):
        with mock.patch.object(tray, "notify") as told:
            self.tray.act("kill", [(1, 2.0)])
            told.assert_called_once_with(tr("It's already gone"))

    def test_groups(self):
        got = groups([replace(proc(1, "a", cpu=5), ppid=0), replace(proc(2, "a", cpu=6), ppid=1), proc(3, "b", cpu=50)])
        self.assertEqual([(g.name, g.cpu, [p.pid for p in g.tops]) for g in got], [("b", 50, [3]), ("a", 11, [1])])

    def test_one_from_before_an_upgrade_makes_way(self):
        for there, gone, begun in (("", 0, 1), ("0.0.1", 1, 1), (VERSION, 0, 0)):
            part = mock.Mock(missing=lambda: "", hint=lambda: "")
            part.running.side_effect = [there, VERSION]
            with mock.patch.object(tray, "front", lambda: part), mock.patch.object(tray.time, "sleep"), mock.patch("builtins.print"):
                self.assertEqual(tray.tray("on"), 0)
            self.assertEqual((part.leave.call_count, part.spawn.call_count), (gone, begun), there)

    def test_one_from_before_an_upgrade_that_stays(self):
        """Then the new one isn't there, so it doesn't say it is."""
        part = mock.Mock(missing=lambda: "", running=lambda: "0.0.1")
        with mock.patch.object(tray, "front", lambda: part), mock.patch.object(tray.time, "sleep"), mock.patch("builtins.print"):
            self.assertEqual(tray.tray("on"), 1)

    def test_starts_itself_again(self):
        with mock.patch.object(tray.sys, "argv", ["bowltop.py"]), mock.patch.object(tray, "WINDOWS", False):
            self.assertEqual(tray.again(), [tray.sys.executable, os.path.abspath("bowltop.py")])
        with mock.patch.object(tray.sys, "argv", [os.path.join("Scripts", "bowl")]), mock.patch.object(tray, "WINDOWS", True):
            self.assertEqual(tray.again(), [os.path.abspath(os.path.join("Scripts", "bowl")) + ".exe"])


class Wire(unittest.TestCase):
    """What is said over D-Bus."""
    def test_there_and_back(self):
        cases = [("a{sv}", {"a": ("s", "글"), "b": ("(iiay)", (1, 2, b"abc")), "c": ("as", ["q", "rr"])}, {"a": "글", "b": (1, 2, [97, 98, 99]), "c": ["q", "rr"]}),
                 ("(ia{sv}av)", (1, {}, [("i", 5), ("t", 7)]), (1, {}, [5, 7])), ("a(ii)", [(1, 2), (3, 4)], [(1, 2), (3, 4)]), ("ax", [], []), ("d", 1.5, 1.5), ("b", True, 1), ("g", "a{sv}", "a{sv}")]
        for start in range(8):
            for kind, value, want in cases:
                out = bytearray(start)
                tray_linux.pack(kind, value, out)
                self.assertEqual(tray_linux.unpack(kind, bytes(out), start), (want, len(out)), (kind, start))
        self.assertEqual(tray_linux.split("a{sv}u(ii)aay"), ["a{sv}", "u", "(ii)", "aay"])

    def test_where_the_bus_is(self):
        for text, want in (("unix:path=/run/user/1/bus,guid=ab", ["/run/user/1/bus"]), ("unix:abstract=/tmp/x%20y;tcp:host=a;unix:path=/b", ["\0/tmp/x y", "/b"]), ("", ["/run/9/bus"])):
            with mock.patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": text, "XDG_RUNTIME_DIR": "/run/9"}):
                self.assertEqual(tray_linux.addresses(), want)
        with mock.patch.dict(os.environ, clear=True):            # As over ssh or from cron
            self.assertEqual(tray_linux.addresses(), [])

    def test_same_name_of_another_user(self):
        source = Fake()
        source.procs = [proc(51, "python3", uid=0, cpu=22), proc(52, "python3", uid=source.uid, cpu=5)]
        held = Tray(source, lambda: None)
        held.measure()
        with mock.patch.object(tray_linux, "Bus"):
            shown = tray_linux.Shown(held)
        rows = [node for node in shown.layout[2] if node[1].get("label", ("", ""))[1].startswith("python3")]
        self.assertEqual(len({node[0] for node in rows}), 2)

    def test_menu(self):
        source = Fake()
        held = Tray(source, lambda: None)
        held.measure()
        with mock.patch.object(tray_linux, "Bus"):
            shown = tray_linux.Shown(held)
        shown.paint()
        kinds, (turn, (root, _, kids)) = shown.answer(tray_linux.BOARD, tray_linux.MENU, "GetLayout", [0, -1, []])
        tray_linux.pack("(" + kinds + ")", (turn, (root, {}, kids)), bytearray())       # It can be sent as it is
        for face in (tray_linux.ITEM, tray_linux.MENU):
            kinds, values = shown.answer(tray_linux.AT, tray_linux.PROPS, "GetAll", [face])
            tray_linux.pack(kinds, values[0], bytearray())
        first = shown.layout
        at = lambda node, text: next((kid for kid in node[2] if kid[1].get("label", ("", ""))[1].startswith(text)), None)
        kill = at(at(at(first, "dev-server :3000"), tr("Kill")), tr("Kill it"))[0]
        self.assertFalse(shown.menu("AboutToShow", [0])[1][0])                          # Nothing has changed
        source.procs = [replace(p, cpu=p.cpu + 50) for p in source.procs if p.name != "Notes"]
        held.measure()
        self.assertTrue(shown.menu("AboutToShow", [0])[1][0])
        self.assertEqual(at(at(at(shown.layout, "dev-server :3000"), tr("Kill")), tr("Kill it"))[0], kill)       # The same row keeps its number, however the menu changes around it
        shown.menu("Event", [kill, "clicked", 0, 0])
        held.jobs.get()()
        self.assertFalse(any(p.name == "dev-server" for p in source.procs))
        numbers = []

        def walk(node):
            numbers.append(node[0])
            for kid in node[2]:
                walk(kid)
        walk(shown.layout)
        self.assertEqual(len(numbers), len(set(numbers)))
        self.assertIsNone(shown.answer("/", "no.such", "Thing", []))
        shown.ids, shown.text = {f"old {i}": i for i in range(6000)}, None               # Too many to keep. What an old menu still shows must not mean another row now
        shown.refresh()
        fresh = shown.find(0)[2]
        self.assertTrue(fresh and all(kid[0] > max(numbers) for kid in fresh))
        self.assertNotIn(kill, shown.keys)
        shown.menu("Event", [shown.number((("bye",),), ("bye",)), "clicked", 0, 0])
        self.assertTrue(shown.done)


@unittest.skipUnless(WINDOWS and (not WINE or os.environ.get("DISPLAY")), "Windows only")          # Wine makes no windows without a screen
class Taskbar(unittest.TestCase):
    def test_icon_and_menu(self):
        from src import tray_windows as part
        held = Tray(Fake(), lambda: None)
        held.measure()
        shown = part.Shown(held)
        self.assertEqual(part.running(), VERSION)
        made = part.icon(held.tank.picture(shown.wide), shown.wide)
        self.assertTrue(made and part.user.DestroyIcon(made))
        keys = []
        done, put = [], shown.put
        shown.put = lambda how: done.append((how, put(how))) or done[-1][1]
        shown.seen = None                                        # As after a while without a taskbar. The icon is there, so adding it fails
        shown.paint()
        if (part.CHANGE, True) in done:                          # Some test computers have no taskbar at all
            self.assertIsNotNone(shown.seen)
            done.clear()
            shown.told(shown.window, shown.back, 0, 0)           # Explorer has started again
            self.assertTrue(done and shown.seen)
        menu = shown.branch(held.rows(), keys)
        self.assertTrue(menu and part.user.DestroyMenu(menu))
        self.assertIn(("bye",), keys)
        shown.told(shown.window, part.CLOSE, 0, 0)
        self.assertTrue(held.source.closed)
        self.assertFalse(part.running())
