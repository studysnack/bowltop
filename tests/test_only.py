"""Show only this, and the family tree"""
import ntpath
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from dataclasses import replace
from unittest import mock

from tests.common import proc
from src import procs
from src.app import App
from src.only import Only, Tree, Want, homely, offers, parse
from src.procs import DemoSource, RealSource, Sample


class JustThese(unittest.TestCase):
    def test_home_at_the_top(self):
        """In some containers HOME is /. Going up from a folder has to end there."""
        with mock.patch("src.only.HOME", ""):
            found = offers("deep", [proc(5, "node")], {}, 501, {5: "/srv/deep/er"})
        self.assertIn("/srv/deep", [o.want.folder for o in found])
        with mock.patch("src.only.HOME", "C:"), mock.patch("os.path.dirname", ntpath.dirname):       # A whole drive on Windows
            found = offers("deep", [proc(5, "node")], {}, 501, {5: "C:/deep/er"})
        self.assertIn("C:/deep", [o.want.folder for o in found])

    def test_named_after_the_picked_shell_is_gone(self):
        only = Only([Want("zsh", key=(5, 0.0))], 0)
        only.wants.clear()
        self.assertEqual(only.title, "zsh")

    """Show only this."""

    def family(self, *more):
        return [proc(10, "Code", mb=500), proc(11, "zsh", mb=4, ppid=10), proc(12, "node", mb=200, ppid=11), proc(13, "esbuild", mb=90, ppid=12),
                proc(20, "Zen", mb=900), proc(21, "tab", mb=100, ppid=20), proc(30, "node", mb=150), *more]

    def app(self, procs=None, cols=110, rows=32):
        app = App(DemoSource(), cols, rows, seed=1)
        app.receive(Sample(procs or self.family(), 1 << 30, 16 << 30))
        return app

    def names(self, app):
        return sorted(p.name for p in app.world.inside(app.everyone()))

    def swimming(self, app):
        return sorted(c.proc.name for c in app.world.creatures.values() if c.alive and c.state != "leave")

    def type(self, app, text):
        for c in text:
            app.key(c)

    def test_words(self):
        p = replace(proc(77, "Google Chrome Helper"), app="Google Chrome", ports=(3000,))
        for word, want in (("chrome", True), ("google chrome", True), ("CHROME", True), ("hrome", False), ("77", True), (":77", False), ("3000", True), (":3000", True), ("300", False), ("ai", False), ("고아", False)):
            self.assertEqual(Want(word).fits(p), want, word)
        self.assertFalse(Want("code").fits(proc(1, "opencode")))
        self.assertTrue(Want("고아").fits(replace(p, orphan=True)) and Want("ai").fits(replace(p, task="claude web")))
        self.assertFalse(Want("Google", exact=True).fits(p))
        self.assertEqual([w.word for w in parse(" claude, node,, claude ")], ["claude", "node"])

    def test_pick_a_fish_and_see_only_its_children(self):
        app = self.app()
        app.selected = (10, 1000.0)
        app.key("ㅐ")                                       # o on the Korean keyboard
        self.assertEqual(self.names(app), ["Code", "esbuild", "node", "zsh"])
        self.assertEqual(self.swimming(app), ["Code", "esbuild", "node", "zsh"])
        self.assertEqual(app.selected, (10, 1000.0))
        for _ in range(100):
            app.tick(0.1)
        self.assertEqual(sorted(c.proc.name for c in app.world.creatures.values()), ["Code", "esbuild", "node", "zsh"])       # All the others have left
        header = "".join(c for c, _ in app.draw().cells[1])
        self.assertIn("Code만", header)
        self.assertIn("메모리 794MB · 4마리", header)
        app.selected = (12, 1000.0)                         # Narrows further from inside
        app.key("o")
        self.assertEqual(self.names(app), ["esbuild", "node"])
        app.key("o")
        self.assertIsNone(app.world.only)
        self.assertEqual(self.swimming(app), sorted(p.name for p in self.family()))

    def test_leader_of_a_flock_means_the_flock(self):
        app = self.app([proc(i, "node", mb=100 + i) for i in range(50, 54)] + [proc(9, "Zen")])
        app.selected = next(c.key for c in app.world.creatures.values() if c.proc.name == "node" and c.boss is None)
        app.key("o")
        self.assertEqual(self.names(app), ["node"] * 4)
        app.key("o")                                        # Narrows to one of the four
        self.assertEqual(self.names(app), ["node"])

    def test_esc_lets_go_first_and_then_shows_everything(self):
        app = self.app()
        app.selected = (20, 1000.0)
        app.key("o")
        app.key("esc")
        self.assertEqual((app.selected, self.names(app)), (None, ["Zen", "tab"]))
        app.key("esc")
        self.assertIsNone(app.only)

    def test_wait_for_what_is_not_running_yet(self):
        app = self.app()
        app.key("o")
        self.type(app, "gradle")
        self.assertIn("아직 안 켜짐", "".join(c for row in app.draw().cells for c, _ in row))
        app.key("enter")
        self.assertEqual((self.names(app), list(app.world.bobs)), ([], ["gradle"]))
        screen = "".join(c for row in app.draw().cells for c, _ in row)
        self.assertIn("켜지기를 기다리는 중", screen)
        self.assertNotIn("0마리", screen)
        for _ in range(80):
            app.tick(0.1)
        at, now = app.world.bobs["gradle"], time.time()
        jobs = proc(90, "gradle", start=now), proc(91, "javac", ppid=90, start=now)
        app.receive(Sample(self.family(*jobs), 1 << 30, 16 << 30))
        self.assertEqual((self.names(app), app.world.bobs, app.message), (["gradle", "javac"], {}, "gradle: 켜졌어요"))
        c = app.world.creatures[jobs[0].key]
        self.assertEqual((c.state, c.x), ("born", at))      # Comes in where its float was
        app.receive(Sample(self.family(jobs[1]), 1 << 30, 16 << 30))
        self.assertEqual(self.names(app), ["javac"])        # Stays even if its parent ends first
        app.receive(Sample(self.family(), 1 << 30, 16 << 30))
        self.assertEqual((self.names(app), list(app.world.bobs)), ([], ["gradle"]))

    def test_restarted_program_is_followed_but_another_is_not(self):
        now = time.time()
        old, other = proc(40, "server", start=now - 500), proc(41, "server", start=now - 400)
        app = self.app([old, other])
        app.selected = old.key
        app.world.creatures[old.key].boss = (41, now - 400)                          # Only that one, even when it is a follower in a school
        app.key("o")
        self.assertEqual([p.pid for p in app.world.inside(app.everyone())], [40])
        app.receive(Sample([other], 0, 0))
        self.assertEqual(list(app.world.bobs), ["server"])
        app.receive(Sample([other, proc(45, "server", start=time.time())], 0, 0))
        self.assertEqual([p.pid for p in app.world.inside(app.everyone())], [45])

    def test_closed_shell_ends_it(self):
        app = self.app([proc(8, "zsh", mb=4), proc(9, "zsh", mb=4), proc(7, "vim", ppid=8), proc(6, "Zen")])
        app.selected = (8, 1000.0)
        app.key("o")
        self.assertEqual(self.names(app), ["vim", "zsh"])
        app.receive(Sample([proc(9, "zsh", mb=4), proc(6, "Zen")], 0, 0))
        self.assertEqual((app.only, app.world.only), (None, None))
        self.assertIn("닫혀서", app.message)

    def test_closed_shell_is_not_offered_again(self):
        shell, rest = Want("zsh", key=(8, 1000.0)), [proc(6, "Zen")]
        app = self.app([proc(8, "zsh", mb=4), *rest])
        for wants in ([shell], [shell, Want("Zen")], []):
            app.narrow(wants)
        app.key("o")
        self.assertEqual([o.name for o in app.offers("")][:2], ["zsh, Zen", "zsh"])
        app.receive(Sample(rest, 0, 0))
        self.assertEqual(app.recent, [[Want("Zen")]])
        app.key("enter")                                    # Picking the closed shell used to crash
        self.assertEqual(self.names(app), ["Zen"])

    def test_family_tree_stays_on_the_same_row(self):
        top, busy, calm = proc(5, "make", mb=9), proc(6, "one", ppid=5, cpu=90), proc(7, "two", ppid=5, cpu=1)
        app = self.app([top, busy, calm])
        app.selected = top.key
        for key in ("t", "down"):
            app.key(key)
        self.assertEqual(app.pointed(), busy.key)
        app.receive(Sample([top, replace(busy, cpu=1), replace(calm, cpu=90)], 0, 0))
        self.assertEqual((app.pointed(), app.cursor), (busy.key, 2))       # The rows traded places
        app.receive(Sample([busy], 0, 0))
        self.assertEqual(app.mode, "watch")                 # It used to stay open with nothing in it

    def test_home_is_shortened_only_where_it_ends(self):
        with mock.patch("src.only.HOME", "/Users/kim"), mock.patch("src.only.WINDOWS", False):
            self.assertEqual(homely("cp /Users/kim/a /Users/kimchi/b /Users/kim"), "cp ~/a /Users/kimchi/b ~")

    def test_helpers_started_by_launchd_belong_to_their_app(self):
        procs = [proc(5, "Safari"), proc(6, "WebContent"), proc(7, "other"), replace(proc(8, "worker"), pgid=5)]
        tree = Tree(procs, {6: 5})
        self.assertEqual(sorted(p.pid for p in tree.below(procs[:1]).values()), [5, 6])
        only = Only([Want("safari")], 0)
        only.sift([replace(procs[0], pgid=5), procs[1]], {}, 1)
        only.sift([replace(procs[0], pgid=5), procs[2], procs[3]], {}, 2)
        self.assertEqual({k[0] for k in only.keys}, {5, 8})          # Even if it lost its parent between samples, as long as it is in the same group

    def test_offers(self):
        found = offers("node", self.family(), {}, 501)
        self.assertEqual([(o.want.word, len(o.procs)) for o in found], [("node", 3)])
        found = offers("Code, no", self.family(proc(31, "notes")), {}, 501)
        self.assertEqual([(o.want.word, len(o.procs)) for o in found], [("no", 4), ("node", 3), ("notes", 1)])
        self.assertEqual([(o.want.word, len(o.procs)) for o in offers("", self.family(), {}, 501)][:2], [("Zen", 2), ("Code", 4)])
        app = self.app()
        app.key("o")
        self.type(app, "zen, no")
        app.key("enter")
        self.assertEqual(self.names(app), ["Zen", "esbuild", "node", "node", "tab"])
        self.assertIn("zen, node만", "".join(c for c, _ in app.draw().cells[1]))

    def test_commands_work_right_away(self):
        """Picking from the list leaves it selected, so other keys work right away. A fish on its way out isn't selected."""
        app = App(DemoSource(), 120, 30, demo=True, seed=1)
        app.receive(app.source.sample())
        for key in ("o", "down", "enter"):
            app.key(key)
        self.assertEqual({app.selected}, app.only.tops)
        name = app.world.creatures[app.selected].proc.title
        app.key("s")
        self.assertEqual(list(app.slowed), [app.selected])
        app.key("x")
        self.assertEqual((app.mode, app.target.title), ("confirm", name))
        app.key("esc")
        for _ in range(8):
            app.key("tab")
            self.assertTrue(app.near(app.selected))
        self.assertIsNotNone(app.only)

    def test_looking_outside_adds_it(self):
        app = self.app()
        app.narrow(parse("code"))
        app.key("/")
        self.type(app, "node")
        self.assertEqual([p.pid for p in app.matches()], [12, 30])                 # The ones inside first
        app.key("down")
        app.key("enter")
        self.assertEqual((app.only.title, app.selected), ("code, node", (30, 1000.0)))      # Doesn't drop what is being shown
        self.assertTrue(app.near((12, 1000.0)))
        app.narrow([Want("node", key=(12, 1000.0))])
        app.selected = (12, 1000.0)
        app.key("p")
        self.assertIn("맨 위", app.message)
        self.assertIsNotNone(app.only)

    def test_net_and_news_stay_inside(self):
        now = time.time()
        lost = [replace(proc(i, name, start=now - 9000), orphan=True) for i, name in ((60, "left"), (61, "right"))]
        app = self.app(lost)
        self.assertEqual(len(app.suspects()), 2)
        app.narrow(parse("left"))
        self.assertEqual([name for name, _, _ in app.suspects()], ["left"])
        self.assertEqual(app.troubles(), ["고아 1"])
        for p in lost:                                      # No notice when something outside ends
            app.diary.entries[p.key].busy = 300
        app.message = ""
        app.receive(Sample([lost[0]], 0, 0))
        self.assertEqual(app.message, "")
        app.receive(Sample([], 0, 0))
        self.assertIn("left", app.message)

    def test_water_shows_only_their_load(self):
        app = self.app([proc(5, "calm"), proc(6, "busy", cpu=300)])
        for _ in range(10):
            app.tick(2)
            app.receive(Sample([proc(5, "calm"), proc(6, "busy", cpu=300)], 0, 0))
        app.narrow(parse("calm"))
        app.world.water()
        self.assertEqual((max(app.world.levels(80)), round(app.world.crest)), (0, 100))
        app.narrow(parse("busy"))                           # Goes on from what they used until now
        self.assertEqual(app.world.levels(80)[-20:], [300.0] * 20)
        app.world.water()
        self.assertEqual(app.world.crest, 300)              # The scale must be right from the start, or the wave sticks to the ceiling
        self.assertGreater(len({y for _, y in app.world.water()}), 1)

    def test_how_long_it_took(self):
        app, t0 = self.app(), time.time()
        app.narrow(parse("make"))
        busy = lambda cpu, mb: replace(proc(91, "cc", ppid=90, cpu=cpu, mb=mb, start=t0 + 10), watts=36.0)
        with mock.patch("src.app.time.time") as clock:
            def at(second, *procs):
                clock.return_value = t0 + second
                app.receive(Sample(self.family(*procs), 1 << 30, 16 << 30))
            def go(first, seconds, load=400):
                make = proc(90 + first, "make", start=t0 + first)
                kid = replace(busy(load, 700), ppid=make.pid, start=t0 + first)
                for s in range(0, seconds, 2):
                    at(first + s + 1, make, *[kid] * (s != 4))
                at(first + seconds + 1)
                return first + seconds + 1
            at(1)
            end = go(10, 90)
            self.assertIsNotNone(app.only.run)              # A brief gap doesn't count as ending
            at(end + 2), at(end + 4)
            self.assertEqual(app.message, "make: 1분 30초 만에 끝났어요")
            self.assertEqual(app.record(app.only.runs[-1]), "1분 30초 · 최대 CPU 400% · 750MB · 2마리 · 0.9Wh")
            screen = "".join(c for row in app.draw().cells for c, _ in row)
            self.assertIn("지난번 1분 30초", screen)
            app.key("b")
            end = go(200, 60)
            at(end + 2), at(end + 4)
            self.assertEqual(app.alarms, ["make: 켜졌어요", "make: 1분 0초 만에 끝났어요. 지난번보다 30초 빨라요"])
            self.assertIn("그 전보다 30초 빠름", app.record(app.only.runs[-1]))

    def test_already_running_has_no_record(self):
        app = App(DemoSource(), 110, 32, seed=1)
        app.narrow(parse("code"))                           # When started with --only
        app.receive(Sample(self.family(), 1 << 30, 16 << 30))
        self.assertEqual((self.names(app), app.message), (["Code", "esbuild", "node", "zsh"], ""))
        self.assertFalse(app.only.run.whole)

    def test_unknown_folder_is_nowhere(self):
        from src.only import read, within
        self.assertEqual((within("", "/"), within("/tmp", "/"), read("/").fits(proc(5, "x"), "")), (False, True, False))

    def test_folder(self):
        home = procs.HOME
        places = {12: home + "/dev/shop/web", 30: home + "/dev/shopping", 21: home}
        app = self.app()
        app.source.places = lambda procs: places
        app.key("o")
        self.type(app, "shop")
        self.assertEqual([(o.want.word, sorted(p.pid for p in o.procs)) for o in app.offers("shop")][1:], [("~/dev/shop", [12, 13]), ("~/dev/shopping", [30])])
        app.key("down"), app.key("enter")
        self.assertEqual(self.names(app), ["esbuild", "node"])
        self.assertIn("~/dev/shop만", "".join(c for c, _ in app.draw().cells[1]))
        self.assertEqual(parse(".")[0].folder, os.path.realpath(".").replace("\\", "/"))
        self.assertEqual(parse("~/dev, x")[0], Want("~/dev", folder=os.path.realpath(home + "/dev").replace("\\", "/")))

    def test_families_live_together(self):
        now = time.time()
        ai = [replace(proc(i, "claude", mb=200, ppid=1, start=now - 5000 + i), task=f"claude {name}", app=f"claude {name}") for i, name in ((100, "shop"), (200, "blog"), (300, "game"))]
        kids = [proc(p.pid + k, name, mb=40, ppid=p.pid + (k > 1), start=now - 900 + k) for p in ai for k, name in ((1, "node"), (2, "git"), (3, "git"))]
        app = self.app(ai + kids + [proc(400, "ai-less"), proc(401, "airportd")], 120, 36)
        app.narrow(parse("ai"))
        self.assertEqual(len(self.names(app)), 12)          # airportd is not an AI
        fish = {c.proc.pid: c for c in app.world.creatures.values()}
        for p in ai:                                        # git lives beside the claude that ran it, even though the names are the same
            self.assertEqual({fish[p.pid + k].column for k in range(3) if fish[p.pid + k].boss is None}, {fish[p.pid].column})
            self.assertEqual(sorted(c.mates for pid, c in fish.items() if c.boss is None and p.pid < pid < p.pid + 9), [1, 2])
        late = proc(250, "pytest", mb=50, ppid=201, start=now)
        app.receive(Sample([*ai, *kids, late], 0, 0))
        self.assertEqual(app.world.creatures[late.key].column, fish[200].column)

    def test_rewind_stays_inside(self):
        t0 = time.time() - 4000
        with mock.patch("src.app.time.time", return_value=t0 - 5) as clock:
            app = self.app()

            def at(second, *procs, load=0):
                clock.return_value = t0 + second
                app.receive(Sample([replace(p, cpu=300) if p.name == "Zen" else p for p in self.family(*procs)], 0, 0))
            make = proc(90, "make", start=t0 + 30)
            job = lambda n: (make, proc(91 + n, "cc", ppid=90, cpu=180, mb=1, start=t0 + 30 + n))
            for s in range(0, 100, 5):                      # Once before looking
                at(s, *job(s) if 30 <= s < 60 else ())
            app.narrow(parse("make"))
            for s in range(100, 200, 5):                    # Once while looking
                at(s, *job(s) if 130 <= s < 160 else ())
            loads = app.tape.mine()[0]
            self.assertEqual([i for i, load in enumerate(loads) if load], [*range(7, 13), *range(27, 33)])
            self.assertEqual(max(loads), 180)
            app.key("r")                                    # It has already ended, so go to when it was busy
            self.assertEqual(sorted(c.proc.name for c in app.past.creatures.values()), ["cc", "make"])
            screen = "".join(c for row in app.draw().cells for c, _ in row)
            self.assertIn("make만", screen)
            self.assertIn("CPU  180%", screen)
            for _ in range(60):
                app.key("left"), app.draw()
            self.assertIn("켜져 있지 않던 때예요", "".join(c for row in app.draw().cells for c, _ in row))
            app.key("esc"), app.key("esc")
            app.key("r")
            self.assertIn("Zen", [c.proc.name for c in app.past.creatures.values()])
            self.assertEqual(max(app.tape.mine()[0]), max(f[1] for f in app.tape.frames))

    def test_name_is_filled_in(self):
        app = self.app([proc(10, "Terminal"), proc(11, "zsh", ppid=10), proc(12, "node", ppid=11), proc(13, "Notes")])
        self.assertEqual([o.name for o in app.offers("ter")], ["Terminal"])
        self.assertEqual(sorted(o.name for o in app.offers("no")), ["Notes", "no", "node", "~/projects/node"])       # With several matches, the text as typed can be picked too
        self.assertEqual([o.name for o in app.offers("make")], ["make"])                          # Even one that isn't running yet
        for key in ("o", *"ter", "enter"):
            app.key(key)
        self.assertEqual(self.names(app), ["Terminal", "node", "zsh"])
        app.receive(Sample([*app.everyone(), proc(14, "Terminal Helper")], 0, 0))
        self.assertIn("Terminal Helper", self.names(app))                                         # Similar names started later count too

    def test_the_name_of_an_ai_is_not_filled_in(self):
        """It goes on with a folder, and the next one may be started in another."""
        one, two = (replace(proc(pid, "claude"), app=f"claude {folder}", task=f"claude {folder}") for pid, folder in ((20, "shop"), (21, "api")))
        found = offers("claude", [one], {}, 501, {})
        self.assertEqual((found[0].name, found[0].want.fits(two)), ("claude", True))
        self.assertEqual([o.name for o in offers("claude shop", [one], {}, 501, {})], ["claude shop"])

    def test_numbers_used_again_over_the_hours(self):
        """A number that belonged to make may belong to a browser hours later, and its children aren't make's."""
        make, cc = proc(90, "make", start=1000.0), proc(91, "cc", ppid=90, start=1010.0)
        zen, tab = proc(90, "Zen", start=9000.0), proc(92, "tab", ppid=90, start=9010.0)
        for order in ([make, cc, zen, tab], [zen, tab, make, cc]):
            self.assertEqual(Only(parse("make"), 1.0).recall(order).inside, {make.key, cc.key})

    def test_hints_never_end_with_dots(self):
        app = self.app()
        for state in "", "code", "없는것":
            app.narrow(parse(state))
            for cols in range(40, 150):
                app.resize(cols, 28)
                for app.selected in (None, (20, 1000.0)) if not state else (None,):
                    last = "".join(c for c, _ in app.draw().cells[-1]).rstrip()
                    self.assertTrue(last.endswith("나가기"), (cols, last))

    def test_recent_ranges_come_first(self):
        app = self.app()
        for text in ("code", "zen, node", "code"):
            app.narrow(parse(text))
        app.narrow([])
        app.key("o")
        self.assertEqual([o.name for o in app.offers("")][:2], ["code", "zen, node"])
        app.key("down"), app.key("enter")
        self.assertEqual(self.names(app), ["Zen", "esbuild", "node", "node", "tab"])

    def test_lineage(self):
        app = self.app(self.family(*(proc(i, "worker", ppid=12, mb=1) for i in range(70, 75))))
        app.key("t")
        self.assertIn("먼저", app.message)
        app.selected = (12, 1000.0)
        app.key("ㅅ")
        self.assertEqual([(d, p[0].name, len(p)) for d, p in app.lineage()], [(0, "Code", 1), (1, "zsh", 1), (2, "node", 1), (3, "esbuild", 1), (3, "worker", 5)])
        self.assertEqual(app.cursor, 2)
        screen = "".join(c for row in app.draw().cells for c, _ in row)
        self.assertIn("worker 5마리", screen)
        app.key("up"), app.key("up"), app.key("o")
        self.assertEqual((app.selected, app.only.tops), ((10, 1000.0), {(10, 1000.0)}))
        app.key("esc"), app.key("t")                        # The whole current scope, if nothing is selected
        self.assertEqual(sum(len(ps) for _, ps in app.lineage()), 9)
        app.key("down"), app.key("enter")
        self.assertEqual((app.mode, app.selected), ("watch", (11, 1000.0)))
        loop = Tree([proc(1000, "a", ppid=1001), proc(1001, "b", ppid=1000)], {})
        self.assertEqual(len(loop.rows([proc(1000, "a", ppid=1001)])), 2)          # Stops even with tangled relations
        self.assertLess(len(loop.above(proc(1000, "a", ppid=1001), [proc(1000, "a", ppid=1001), proc(1001, "b", ppid=1000)])), 5)

    def test_every_size(self):
        source = DemoSource()
        for cols, rows in ((20, 6), (40, 12), (60, 16), (80, 24), (200, 60)):
            app = App(source, cols, rows, demo=True, seed=1)
            app.narrow(parse("browser, 고아, build, 없는것, 또없는것, 더없는것"))
            for i in range(30):
                app.receive(source.sample())
                app.tick(0.2)
                app.draw()
            app.key("o")
            app.key("esc"), app.key("t"), app.draw(), app.key("esc"), app.key("o")
            for key in "node", "down", "enter":
                self.type(app, key) if key == "node" else app.key(key)
                self.assertTrue(all(len(row) == cols for row in app.draw().cells))

    def test_script_run_by_a_shell_has_a_name(self):
        app = self.app([replace(proc(8, "bash", mb=4), task="deploy.sh", app="deploy.sh"), proc(9, "zsh", mb=4, ppid=8)])
        text = lambda: "".join(c for row in app.draw().cells[3:-5] for c, _ in row)
        self.assertNotIn("deploy.sh", text())
        app.narrow(parse("deploy"))
        self.assertIn("deploy.sh", text())
        self.assertNotIn("zsh", text())

    @unittest.skipUnless(sys.platform == "darwin", "macOS")
    def test_real_children(self):
        source, name = RealSource(), "bowltop_only_test"
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, name + ".sh")
            script.write_text("sleep 30 &\nsleep 30 &\nwait\n")
            only = Only([Want(name)], 0)
            first = source.sample().procs
            self.assertEqual(only.sift(first, source.owners(first), 1), [])
            self.assertEqual([w.word for w in only.waiting], [name])
            job = subprocess.Popen(["sh", "-c", 'bash "$0" & wait', str(script)], start_new_session=True, stderr=subprocess.DEVNULL)      # What the aquarium starts itself doesn't show in the aquarium
            try:
                for _ in range(20):
                    time.sleep(0.2)
                    procs = [p for p in source.sample().procs]
                    only.sift(procs, source.owners(procs), 2)
                    if sum(p.key in only.keys for p in procs) >= 3:
                        break
                self.assertEqual(sorted(p.name for p in procs if p.key in only.keys), ["bash", "sleep", "sleep"])
                os.kill(next(p.pid for p in procs if p.key in only.keys and p.name == "bash"), signal.SIGKILL)      # Kills only the parent. The child must still show
                time.sleep(0.2)
                procs = source.sample().procs
                only.sift(procs, source.owners(procs), 3)
                self.assertEqual(sorted(p.name for p in procs if p.key in only.keys), ["sleep", "sleep"])
            finally:
                try:
                    os.killpg(job.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                job.wait()

    def test_control_characters_in_a_folder(self):
        """A folder can have any name. It is shown and compared the way the folders of programs are read."""
        with tempfile.TemporaryDirectory() as home:
            odd = os.path.join(os.path.realpath(home), "repo\x1b[31mRED")
            want = parse(odd)[0]
            self.assertTrue((want.word + want.folder).isprintable())
            self.assertTrue(want.fits(proc(5, "node"), procs.clean(odd).replace("\\", "/")))
