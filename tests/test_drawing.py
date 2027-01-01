"""The picture: fish, dots, movement and seasons"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from itertools import product
from pathlib import Path
from dataclasses import replace
from unittest import mock

from tests.common import WINDOWS, HERE, proc, Screen, unix
from src import dots
from src import procs
from src import draw
from src import why
from src.draw import ACCENT, FROZEN, GRAY, ICE, LAMP, Canvas, Painter, char_width, fit, pale, still, width
from src.app import HOLDS, App, parse_keys, photo, spell
from src.only import Only, Want, parse
from src.fish import COATS, CUP, cells, sprite
from src.diary import Diary
from src import mac
from src.mac import parse_net
from src.procs import AWAKE, MIC, SOUND, DemoSource, Proc, RealSource, Sample
from src.world import BOX, MUG, SIGNS, Creature, World, lasting

if not WINDOWS:
    pass


class Drawing(unittest.TestCase):
    def test_updates_equal_a_full_redraw(self):
        app = App(DemoSource(), 90, 26, demo=True, seed=1)
        painter, screen = Painter(), Screen(90, 26)
        keys = {10: "tab", 20: "x", 30: "n", 40: "?", 50: "esc", 60: "/", 62: "ㅎ", 64: "한", 66: "back", 70: "esc", 80: "n"}
        for i in range(120):
            if i % 20 == 0:
                app.receive(app.source.sample())
            if i in keys:
                app.key(keys[i])
            app.tick(1 / 12)
            canvas = app.draw()
            screen.feed(painter.frame(canvas))
            for y in range(26):
                self.assertEqual(screen.cells[y], [c[0] for c in canvas.cells[y]], f"{i}번째 그림의 {y}줄")

    def test_cursor_rests_where_nothing_is(self):
        """An input method shows the letter being put together at the cursor, though it is hidden. It used to be left on whichever fish was drawn last."""
        for size in ((120, 30), (80, 24), (44, 12)):
            for keys in ("", "\t", "?", "x", "w", "d", "/", "/가나다", "o", "o가"):
                app = App(DemoSource(), *size, demo=True, seed=1)
                app.receive(app.source.sample())
                for key in keys:
                    app.key("tab" if key == "\t" else key)
                painter, places = Painter(), set()
                for _ in range(10):
                    app.tick(0.1)
                    canvas = app.draw()
                    if sent := painter.frame(canvas):
                        y, x = (int(n) - 1 for n in re.findall(r"\x1b\[(\d+);(\d+)H", sent)[-1])
                        places.add((x, y))
                        self.assertTrue(sent.endswith(f"\x1b[{y + 1};{x + 1}H\x1b[?2026l"))
                self.assertEqual(len(places), 1, (size, keys))
                self.assertNotIn(y, canvas.sea if y < app.edge else (), (size, keys))
                self.assertIn(canvas.cells[y][x][0], "▏" if keys[:1] in ("/", "o") and keys else " ", (size, keys))

    def test_letters_of_doubtful_width_never_shift_the_rest(self):
        """Terminals disagree on how wide some letters are. Whatever theirs is, what comes after has to stay in place."""
        for odd in ("👨\u200d👩\u200d👧", "👍🏽", "🇰🇷", "❤\ufe0f", "é", "e\u0301", "ก็", "\U0001fae9", "\u1112\u1161\u11ab", "ﷺ"):
            canvas, painter = Canvas(30, 2), Painter()
            canvas.write(0, 0, odd + "abc")
            for off in (-1, 0, 1):
                painter.again()
                cells, x, y = [[" "] * 30 for _ in range(2)], 0, 0
                for m in re.finditer(r"\x1b\[(\??[\d;]*)([A-Za-z])|(.)", painter.frame(canvas), re.S):
                    if m[2] == "H":
                        y, x = (int(n) - 1 for n in m[1].split(";"))
                    elif m[3]:
                        cells[y][x] = m[3]
                        x += char_width(m[3]) + off * (not m[3].isascii())
                at = next(i for i, (c, _) in enumerate(canvas.cells[0]) if c == "a")
                self.assertEqual("".join(cells[0][at:at + 3]), "abc", (odd, off))

    def test_every_size(self):
        for cols, rows in ((1, 1), (10, 3), (39, 11), (40, 12), (60, 18), (80, 24), (120, 32), (240, 70), (300, 14), (42, 90)):
            app = App(DemoSource(), 80, 24, demo=True, seed=2)
            app.receive(app.source.sample())
            app.resize(cols, rows)
            for key in ("tab", "x", "n", "?", "esc", "/", "e", "enter", "tab"):
                app.key(key)
                for _ in range(10):
                    app.tick(0.1)
                canvas = app.draw()
                self.assertEqual((len(canvas.cells), {len(r) for r in canvas.cells}), (rows, {cols}))
            app.receive(app.source.sample())

    def test_guide(self):
        """The guide has pictures only in a roomy window. All pictures and captions are visible and don't overlap."""
        for cols, rows in ((80, 24), (100, 30), (200, 60), (79, 24), (40, 12)):
            app = App(DemoSource(), cols, rows, demo=True, seed=1)
            app.receive(app.source.sample())
            app.key("?")
            for _ in range(30):
                app.tick(0.1)
                text = "\n".join("".join(c[0] for c in line) for line in app.draw().cells)
                for word in [w for words, *_ in app.guide.pages for w in ([words] if isinstance(words, str) else [t for t, _ in words])] if cols >= 80 else ["찾기", "나가기"]:
                    self.assertIn(word, text, (cols, rows))
            if cols >= 80:
                for i, (words, *_) in enumerate(app.guide.pages):
                    x, y = app.guide.middle(i)
                    row = app.top + int(y) + 2
                    for word in [words] if isinstance(words, str) else [t for t, _ in words]:
                        self.assertIn(word, text.split("\n")[row])
            app.key("q")                                    # Closes it, but doesn't quit
            self.assertEqual((app.mode, app.quit), ("watch", True))

    def test_help_words_stay_apart(self):
        """At 60 columns each has 18 cells, and one has to stay empty. The last of three keys has nothing after it."""
        code = ("from src.app import HELP, LEGEND; from src.draw import width\n"
                "keys = [row for _, rows in HELP for row in rows]\n"
                "print([k + ' ' + v for k, v in [*LEGEND, *(row for i, row in enumerate(keys) if i % 3 < 2)] if width(k + v) > 16])")
        for lang in ("ko", "en"):
            done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", cwd=HERE, env={**os.environ, "BOWLTOP_LANG": lang, "PYTHONIOENCODING": "utf-8"})
            self.assertEqual(done.stdout.strip(), "[]", done.stderr)

    def test_guide_pictures_fit(self):
        """From 80 columns, where the guide opens, nothing is cut off at the edge."""
        from src import guide
        for glyphs, here, cols in product((dots.SOLID, dots.QUARTER), "mlw", (80, 99, 120)):
            dots.use(glyphs)
            self.addCleanup(dots.use, dots.SOLID)
            with mock.patch.object(guide, "HERE", here):
                page = guide.Guide(cols, 24)
            page.w = cols + 10
            canvas = Canvas(cols + 10, 24)
            page.draw(canvas, None)
            self.assertEqual({c for row in canvas.cells for c, _ in row[cols:]}, {" "}, (here, cols))

    def test_guide_leaves_out_what_never_shows(self):
        """Windows doesn't tell who keeps the computer awake. Practice shows everything."""
        from src.draw import width
        from src.guide import PAGES, pages
        self.assertEqual([len(pages(here)) for here in "mlw"], [15, 15, 12])
        for _, _, crowd, _ in pages("w"):
            self.assertFalse(any(AWAKE in state.get("holds", ()) for *_, state in crowd))
        for words, more, crowd, _ in PAGES:
            self.assertLessEqual(width(more), 22, more)
            different = {(kind, *sorted(set(state) - {"path", "cpu", "toil"})) for kind, _, _, _, state in crowd if kind != "mate"}
            self.assertEqual(1 if isinstance(words, str) else len(words), len(different), words)       # Two different animals never share one name

    def test_memory_warning(self):
        for tight, word, style in ((0, "", GRAY), (1, " 빠듯함", LAMP), (2, " 모자람", ACCENT)):
            app = App(DemoSource(), 100, 30, demo=True, seed=1)
            sample = app.source.sample()
            sample.tight = tight
            app.receive(sample)
            row = app.draw().cells[app.top - 1]
            text = "".join(c for c, _ in row)
            self.assertIn("GB" + word + " ·", text)
            self.assertEqual({s for c, s in row if c and c in "메모"}, {style})

    def test_view_mode(self):
        app = App(DemoSource(), 100, 30, demo=True, seed=1)
        app.receive(app.source.sample())
        app.key("tab")
        app.key("v")
        for _ in range(60):
            app.tick(0.1)
        for c in app.world.creatures.values():
            if c.floor and c.state == "swim":
                self.assertAlmostEqual(c.y, app.world.ground(c), delta=0.2)
        cells = app.draw().cells
        self.assertEqual({c for row in cells for c, _ in row} - set(dots.GLYPHS), set())      # Pictures only, no text
        self.assertTrue(any(c != " " for c, _ in cells[-2]))         # The floor comes down to one row above the end
        app.key(("click", 50, 10))
        self.assertTrue(app.bare and app.world.food)
        app.key("x")                                        # Only comes back and does nothing else
        self.assertEqual((app.bare, app.mode, app.world.h), (False, "watch", app.tank()))

    def test_photo(self):
        text = photo(DemoSource(), 100, 22, True)
        self.assertEqual(len(text.split("\n")), 20)
        plain = re.sub(r"\x1b\[[\d;]*m", "", text)
        self.assertNotIn("\x1b", plain)                     # Nothing but color
        self.assertLessEqual(max(map(width, plain.split("\n"))), 100)
        for word in ("bowltop", "Browser", "Game"):
            self.assertIn(word, plain)
        self.assertNotIn("Tab", plain)

    def test_prints_anywhere(self):
        """An older encoding, closed input or output, or a user without a home folder doesn't end in an error."""
        run = [sys.executable, str(HERE / "bowltop.py"), "--demo"]
        for encoding in ("ascii", "euc-kr"):
            done = subprocess.run([*run, "--photo", "--lang", "ko"], capture_output=True, env={**os.environ, "PYTHONIOENCODING": encoding}, timeout=60)
            self.assertEqual((done.returncode, done.stderr), (0, b""), encoding)
            self.assertIn(b"Browser", done.stdout)
        if os.name == "posix":
            for closed in ("--photo >&-", "<&-", ">&-", "--why <&- >&- 2>&-"):
                done = subprocess.run(["sh", "-c", f'"$@" {closed}', "sh", *run], capture_output=True, timeout=60)
                self.assertNotIn(b"Traceback", done.stderr, closed)
        from src.usage import Codex
        with mock.patch.dict(os.environ, {"CODEX_HOME": ""}), mock.patch("os.path.expanduser", side_effect=lambda p: p), mock.patch.object(Path, "home", side_effect=RuntimeError):
            self.assertEqual(Codex().read([(1, "/x", 0.0)], 1.0), {})

    def test_wide_text(self):
        self.assertEqual(width("가a"), 3)
        self.assertEqual({char_width(c) for c in dots.SOLID + dots.BRAILLE}, {1})
        self.assertEqual(fit("가나다", 5), "가나…")
        canvas = Canvas(5, 1)
        canvas.write(0, 0, "가나다")                      # The last character would only half fit, so it isn't drawn
        self.assertEqual([c[0] for c in canvas.cells[0]], ["가", "", "나", "", " "])
        canvas.write(1, 0, "x")                             # A half-covered character is erased whole
        canvas.write(2, 0, "라")
        self.assertEqual([c[0] for c in canvas.cells[0]], [" ", "x", "라", "", " "])
        canvas.write(1, 0, "마")
        self.assertEqual([c[0] for c in canvas.cells[0]], [" ", "마", "", " ", " "])

    def test_sprites(self):
        for kind, sizes in (("fish", 5), ("jelly", 2), ("snail", 1), ("bone", 1), ("slug", 1), ("puff", 1),
                            ("crab", 2), ("turtle", 1), ("whale", 1), ("octopus", 5), ("seahorse", 5), *(("fish/" + coat, 5) for coat in COATS[1:])):
            for size in range(sizes):
                w, h = cells(kind, size)
                for beat in (0, 1):
                    for left in (False, True):
                        for dx, dy in ((0, 0), (1, 0), (0, 3), (1, 2)):
                            s = sprite(kind, size, beat, left, False, False, dx, dy)
                            self.assertTrue(w <= s.w <= w + 1 and h <= s.h <= h + 1, (kind, size))
                            self.assertTrue(all(0 <= x < s.w and 0 <= y < s.h and 0 < bits < 256 for x, y, bits in s.cells))
                            self.assertLess(sum(bin(b).count("1") for *_, b in s.cells),
                                            sum(bin(b).count("1") for *_, b in s.halo))
                awake, asleep = (sprite(kind, size, 0, False, z, False, 0, 0) for z in (False, True))
                on = {(x, y): bits for x, y, bits in awake.cells}
                self.assertTrue(all(bits and bits & ~on[at] == 0 for at, bits in awake.soft.items()), kind)     # Light dots only inside the picture
                self.assertEqual(awake != asleep, kind in ("jelly", "puff", "turtle", "whale") or kind in ("crab", "octopus", "seahorse") and size > 0 or kind.startswith("fish") and size > 0)      # Eyes close when asleep

    def test_holds(self):
        out = """Assertion status system-wide:
   PreventUserIdleDisplaySleep    1
Listed by owning process:
   pid 80(caffeinate): [0x000169be00019e1c] 04:45:56 PreventUserIdleSystemSleep named: "caffeinate command-line tool"  
\tDetails: caffeinate asserting on behalf of 'claude' (pid 79)
\tLocalized=THE CAFFEINATE TOOL IS PREVENTING SLEEP.
   pid 560(powerd): [0x0001507300019944] 06:33:50 PreventUserIdleSystemSleep named: "Powerd - Prevent sleep while display is on"  
   pid 74(Talk (2)): [0x000177ba0005a25d] 103:46:16 PreventUserIdleDisplaySleep named: "voice call"  
   pid 753(coreaudiod): [0x000177bc0001a25f] 03:46:14 PreventUserIdleSystemSleep named: "com.apple.audio.AudioTap-C5.context.preventuseridlesleep"  
\tCreated for PID: 806. 
\tResources: audio-in 852E2C03 
   pid 753(coreaudiod): [0x00015d3800019bad] 05:39:22 PreventUserIdleSystemSleep named: "com.apple.audio.BuiltInMicrophoneDevice.context.preventuseridlesleep"  
\tCreated for PID: 74. 
\tResources: audio-in BuiltInMicrophoneDevice 
   pid 753(coreaudiod): [0x00015d3700019bab] 05:39:22 PreventUserIdleSystemSleep named: "com.apple.audio.BuiltInSpeakerDevice.context.preventuseridlesleep"  
\tCreated for PID: 178. 
\tResources: audio-out BuiltInSpeakerDevice 
   pid 41(mdsync): [0x0001ac7f000b84a2] 00:01:07 BackgroundTask named: "com.apple.metadata.mds.scan"  
Kernel Assertions: 0x104=USB,MAGICWAKE
   id=571  level=255 0x100=MAGICWAKE creat=  mod= description=en0 owner=IOSkywalkNetworkBSDClient
"""
        self.assertEqual(mac.parse_holds(out), {80: (AWAKE,), 79: (AWAKE,), 74: tuple(sorted((AWAKE, MIC))), 178: (SOUND,)})
        for kind, found in (("NoIdleSleepAssertion", {9: (AWAKE,)}), ("NoDisplaySleepAssertion", {9: (AWAKE,)}), ("PreventDiskIdle", {})):        # Browsers still use the old names
            self.assertEqual(mac.parse_holds(f'   pid 9(Zen): [0x0001] 00:00:01 {kind} named: "video"  \n'), found)
        self.assertEqual(mac.parse_holds("엉뚱한 말\n\tCreated for PID: 3.\n"), {})

    def test_holds_are_shown(self):
        app = App(DemoSource(), 110, 34, demo=True, seed=3)
        app.receive(app.source.sample())
        heard = 0
        for i in range(5000):                               # Notes rise by chance, so 20 seconds can pass without one
            app.tick(1 / 12)
            heard += bool(app.world.notes)
            if heard and i > 240:
                break
        text = "\n".join("".join(c for c, _ in line) for line in app.draw().cells)
        self.assertIn("● 마이크", text)
        self.assertTrue(heard)
        self.assertEqual([p.title for p in app.search("잠")], ["train.py"])
        self.assertEqual({p.app for p in app.search("소리")}, {"Music", "Browser"})
        app.selected = next(c.key for c in app.world.creatures.values() if c.proc.title == "train.py" )
        self.assertIn(HOLDS[AWAKE][0], "".join(c for c, _ in app.draw().cells[-3]))
        quiet = proc(5, "agent", cpu=0)
        awake = Creature(replace(quiet, holds=(AWAKE,)), "fish", 20, 10, 1, holds=(AWAKE,), size=1, seed=0.5)
        self.assertTrue(awake.asleep)                       # Pale in color, but its eyes are open
        self.assertNotEqual(set(awake.place()[2].cells), set(Creature(quiet, "fish", 20, 10, 1, seed=awake.seed, size=1).place()[2].cells))
        app.key("x")
        self.assertIn("절전을 막는 중", "\n".join("".join(c for c, _ in line) for line in app.draw().cells))

    def test_names_step_aside(self):
        """Even at 80x24, no name stays missing because of a neighbor's, and names don't touch."""
        source = DemoSource()
        app = App(source, 80, 24, demo=True, seed=3)
        app.receive(source.sample())
        seen = hidden = 0
        for i in range(12 * 40):
            app.tick(1 / 12)
            if i % 24 == 23:
                app.receive(source.sample())
            if i % 12 == 0:
                app.draw()
                heads = [c for c in app.world.creatures.values() if c.boss is None and c.state == "swim"]
                seen, hidden = seen + len(heads), hidden + sum(c.mute for c in heads)
        self.assertLess(hidden, seen * 0.02)

    def test_demo_is_like_a_real_computer(self):
        """Practice mode mixes idle and busy ones, like the real thing."""
        procs = DemoSource().sample().procs
        self.assertGreater(sum(p.cpu < 0.1 for p in procs), len(procs) * 0.4)
        self.assertTrue(any(p.cpu > 60 for p in procs))

    def test_no_name_before_the_body(self):
        world, p = World(80, 24, 501, seed=1), proc(7, "늦게온것", cpu=3)
        c = Creature(p, "fish", -8, 10, 1, size=1, seed=0.3)
        world.creatures = {p.key: c}
        def said():
            canvas = Canvas(80, 24)
            world.draw(canvas, None)
            return "늦게온것" in "".join(ch for row in canvas.cells for ch, _ in row)
        self.assertFalse(said())
        c.x = 5
        self.assertTrue(said())

    def test_cup_is_never_under_the_name(self):
        full = {g: bits for bits, g in enumerate(dots.GLYPHS)}
        for size in range(5):
            for way in (-1, 1):
                for quarter in range(8):                    # Fish float between cells too
                    world = World(80, 24, 501, seed=1)
                    p = replace(proc(7, "아주아주아주아주 긴 이름표", mb=50, cpu=3), holds=(AWAKE, MIC))
                    world.creatures = {p.key: Creature(p, "fish", 40, 10 + quarter / 8, way, holds=p.holds, size=size, seed=0.3)}
                    canvas = Canvas(80, 24)
                    world.draw(canvas, None)
                    seen = sum(bin(full[c]).count("1") for row in canvas.cells for c, style in row if style == MUG and c in full)
                    self.assertEqual(seen, sum(row.count("#") for row in CUP), (size, way, quarter))

    def test_swelling(self):
        world = World(110, 30, 501, seed=1)
        def feed(at, mb, *others, start=0.0, path=None):
            leak = replace(proc(7, "leak", mb=mb, path=path), start=start)
            world.update(Sample([leak, *others], 1, 2), now=at)
            return world.gains.get(leak.school, 0.0), next(c for c in world.creatures.values() if c.proc.pid == 7)
        self.assertEqual([round(feed(1000 + i * 2, 100 + i * 50)[0]) for i in range(12)], [0] * 8 + [400, 450, 500, 550])
        gain, c = feed(1024, 700)
        self.assertIn("+600MB", c.label())
        self.assertEqual(feed(1026, 640)[0], 0)             # Taken back once it shrinks again
        self.assertEqual(feed(1060, 700)[0], 600)
        self.assertEqual(feed(1140, 720)[0], 0)             # What is over a minute old is forgotten
        big = "/Applications/Big.app/Contents/MacOS/Big"
        self.assertEqual([feed(2000 + i * 10, i * 300, start=1995, path=big)[0] for i in range(4)], [0] * 4)
        self.assertEqual(len(world.scales), 1)

    def test_belly(self):
        for kind, size in (("fish/", 1), ("fish/sail", 4), ("whale", 0), ("puff", 0), ("turtle", 0), ("snail", 0), ("crab", 1), ("jelly", 1)):
            for frame in range(8):
                s = sprite(kind, size, frame, False, False, False, 0, 0)
                self.assertTrue(0.05 < sum(bin(b).count("1") for b in s.soft.values()) / sum(bin(b).count("1") for *_, b in s.cells) < 0.7, kind)
        up, down = (sprite("fish/", 3, 0, False, False, dead, 0, 0).soft for dead in (False, True))
        self.assertGreater(min(y for _, y in up), 0)
        self.assertEqual(min(y for _, y in down), 0)                        # Belly up when dead
        for style in ("", "38;2;126;146;165", "38;5;109", "38;5;240"):
            self.assertRegex(pale(style), r"^38;(2;\d+;\d+;\d+|5;\d+)$")
        bright = lambda s: sum(map(int, pale(s).split(";")[2:]))
        with mock.patch.object(draw, "TRUECOLOR", True):
            pale.cache_clear()
            self.assertGreater(bright("38;2;126;146;165") - 437, 80)
            self.assertLess(bright("38;2;76;89;103") - 268, 100)             # Sleeping fish shouldn't brighten too
            pale.cache_clear()

    def test_two_colors_do_not_leak(self):
        c = Canvas(4, 1)
        c.cells[0][:3] = [("x", "38;5;1;48;5;2"), (" ", ""), ("y", "38;5;3")]
        self.assertEqual(still(c, 0, 1), "\x1b[0;38;5;1;48;5;2mx\x1b[0m \x1b[0;38;5;3my\x1b[0m")

    def test_bottom_area_fits(self):
        """At any size, the selected fish's name and controls are visible at the bottom."""
        for cols, rows in ((40, 12), (60, 18), (80, 24), (200, 60)):
            app = App(DemoSource(), cols, rows, demo=True, seed=4)
            app.receive(app.source.sample())
            app.key("tab")
            text = ["".join(c[0] for c in line) for line in app.draw().cells]
            self.assertIn("❯ Game", text[-3 if rows >= 24 else -2])
            self.assertIn("x 끄기", text[-1])
            app.key("x")
            text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
            self.assertIn("Game", "".join("".join(c[0] for c in line) for line in app.draw().cells[:-9 if rows > 18 else -7]))
            for word in ("끌까요", "❯ 끄지 않기", "Game", "Enter 확인"):
                self.assertIn(word, text, (cols, rows))

    def test_kept_background_looks_the_same(self):
        """Water, sand and plants are kept between frames, but every frame must look as if drawn from scratch."""
        for season in ("", "tree"):
            app = App(DemoSource(), 110, 32, demo=True, seed=3)
            app.world.season = season
            app.receive(app.source.sample())
            for _ in range(40):
                app.tick(1 / 15)
                kept = app.draw().cells
                app.world._still = None, None, {}
                self.assertEqual(kept, app.draw().cells)

    def test_surface_follows_the_scope_while_held_still(self):
        """Time stands still while paused, but choosing what to show still changes the surface at once."""
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        for _ in range(8):
            app.receive(app.source.sample())
            for _ in range(30):
                app.tick(1 / 15)
        app.key(" ")
        surface = lambda: [row[:] for row in app.draw().cells[app.top:app.top + app.world.surface]]
        whole = surface()
        app.narrow(parse("Terminal"))
        part = surface()
        self.assertNotEqual(whole, part)
        app.world._slow, app.world._still, app.world.crest = (None, (), ()), (None, None, {}), 0.0
        self.assertEqual(part, surface())
        app.narrow([])
        self.assertEqual(whole, surface())

    def test_clearing_a_row(self):
        written, cleared = Canvas(12, 2), Canvas(12, 2)
        for canvas in (written, cleared):
            canvas.write(1, 1, "물고기 a", GRAY)
        written.write(0, 1, " " * 12)
        cleared.clear(1)
        cleared.clear(9)                                  # Outside the screen: nothing happens
        self.assertEqual(written.cells, cleared.cells)

    def test_held_still_draws_less(self):
        """While paused it draws once a second, but keys, news and a resize show at once."""
        app = App(DemoSource(), 80, 24, demo=True, seed=1)
        app.receive(app.source.sample())
        self.assertTrue(app.due(100.0, False) and app.due(100.07, False))
        app.key(" ")
        self.assertTrue(app.paused and app.due(100.1, True))
        self.assertFalse(app.due(100.2, False) or app.due(101.0, False))
        self.assertTrue(app.due(101.2, False))
        self.assertTrue(app.due(101.3, True))
        app.key("?")                                      # Help has fish of its own that keep moving
        self.assertTrue(app.due(101.4, False) and app.due(101.5, False))

    def test_coming_and_going_while_held_still(self):
        """A kill finishes, a new pick swims in and the dead float away, while the rest stays put."""
        app = App(DemoSource(), 80, 24, demo=True, seed=3)
        app.receive(app.source.sample())
        app.key(" ")
        world, spot = app.world, lambda: {k: (c.x, c.y) for k, c in app.world.creatures.items()}
        game, still = next(c for c in world.creatures.values() if c.proc.title == "Game"), spot()

        def wait(seconds):
            for _ in range(seconds * 5):
                app.tick(0.2)

        world._set(game, "hooked")
        self.assertTrue(app.due(0.0, False) and app.due(0.1, False))
        wait(8)
        self.assertEqual((game.state, game.key in app.escaped, world.time), ("swim", True, 0.0))
        self.assertEqual({k: v for k, v in spot().items() if k != game.key}, {k: v for k, v in still.items() if k != game.key})
        app.show(next(p for p in app.everyone() if p.key not in world.creatures and not p.system))
        wait(12)
        self.assertTrue(world.creatures[app.selected].state == "swim" and 0 < world.creatures[app.selected].x < 80)
        world.update(replace(world.sample, procs=[p for p in app.everyone() if p.key != game.key]))
        wait(8)
        self.assertNotIn(game.key, world.creatures)
        self.assertFalse(world.moving)


class Living(unittest.TestCase):
    def test_life(self):
        w = World(100, 30, 501, seed=1)
        w.update(Sample([proc(5), proc(6, "b")], 0, 0), now=2000)
        w.update(Sample([proc(5), proc(7, "c", start=2001.0), proc(8, "d", start=10.0)], 0, 0), now=2002)
        states = {k[0]: c.state for k, c in w.creatures.items()}
        self.assertEqual(states, {5: "swim", 6: "dead", 7: "born", 8: "enter"})
        for _ in range(120):
            w.step(0.1)
        self.assertEqual({k[0]: c.state for k, c in w.creatures.items()}, {5: "swim", 7: "swim", 8: "swim"})

    def test_states_look_different(self):
        w = World(120, 40, 501, seed=1)
        orphan = proc(5, "server", cpu=3)
        crowd = [Proc(**{**orphan.__dict__, "orphan": True}), proc(6, "vim", stat="T"), proc(7, "copy", stat="U", cpu=1),
                 Proc(**{**proc(8, "zsh").__dict__, "orphan": True}), proc(9, "zsh"), proc(10, "old", stat="Z")]
        for i in range(3):
            w.update(Sample(crowd, 0, 0), now=2000 + i)
        at = {k[0]: c for k, c in w.creatures.items()}
        self.assertEqual({k: c.look[0].split("/")[0] for k, c in at.items()}, {5: "fish", 6: "fish", 7: "puff", 8: "slug", 9: "snail", 10: "bone"})
        self.assertEqual([p.trouble for p in crowd], ["고아", "멈춤", "", "고아", "", "좀비"])
        for _ in range(100):
            w.step(0.1)
        before = at[6].x, at[5].x
        for _ in range(20):
            w.step(0.1)
        self.assertEqual(at[6].x, before[0])                # Frozen stays put, orphans swim
        self.assertNotEqual(at[5].x, before[1])
        canvas = Canvas(120, 40)
        w.draw(canvas, None)
        styles = {style for row in canvas.cells for _, style in row}
        self.assertTrue({ICE, FROZEN} <= styles)

    def test_loners_leave_the_school(self):
        w = World(120, 40, 501, seed=1)
        many = [proc(i, "node", ppid=5, cpu=1) for i in range(6, 9)]
        w.update(Sample([proc(5, "node", mb=300)] + many, 0, 0), now=2000)
        c = w.creatures[many[0].key]
        self.assertEqual(c.boss[0], 5)
        lost = Proc(**{**many[0].__dict__, "ppid": 1, "orphan": True})
        w.update(Sample([proc(5, "node", mb=300), lost] + many[1:], 0, 0), now=2002)
        self.assertEqual((c.boss, c.mates), (None, 1))

    def test_newcomers_do_not_move_the_others(self):
        w = World(120, 40, 501, seed=1)
        crowd = [proc(i, f"a{i}", start=float(i)) for i in range(5, 14)]
        w.update(Sample(crowd, 0, 0), now=2000)
        before = {k: c.column for k, c in w.creatures.items()}
        self.assertEqual(set(before.values()), {0, 1, 2})
        w.update(Sample(crowd + [proc(99, "new", start=2001.0)], 0, 0), now=2002)
        self.assertEqual(before, {k: w.creatures[k].column for k in before})

    def test_reused_pid_is_another_fish(self):
        w = World(100, 30, 501, seed=1)
        w.update(Sample([proc(5)], 0, 0), now=2000)
        w.update(Sample([proc(5, start=1999.0)], 0, 0), now=2002)
        self.assertEqual(sorted(c.state for c in w.creatures.values()), ["born", "dead"])

    def test_older_is_deeper_bigger_is_longer_busier_is_faster(self):
        w = World(50, 40, 501, seed=1)            # A width with a single zone
        old, new = proc(5, "old", mb=1000, cpu=90, start=1.0), proc(6, "new", mb=20, start=1000.0)
        w.update(Sample([old, new], 0, 0), now=2000)
        a, b = w.creatures[old.key], w.creatures[new.key]
        self.assertGreater(a.home, b.home)
        self.assertGreater(a.size, b.size)
        moved = [0.0, 0.0]
        for _ in range(100):
            before = a.x, b.x
            w.step(0.05)
            moved[0] += abs(a.x - before[0])
            moved[1] += abs(b.x - before[1])
        self.assertGreater(moved[0], moved[1] * 3)

    def test_ai_is_an_octopus(self):
        """It stays one with a port open, and trouble still shows."""
        ai = replace(proc(5, "claude", mb=300), task="claude shop")
        for change, look in (({}, "octopus"), ({"ports": (3000,)}, "octopus"), ({"slow": True}, "turtle"), ({"task": "", "name": "plain"}, "fish")):
            w = World(120, 40, 501, seed=1)
            p = replace(ai, **change)
            w.update(Sample([p], 0, 0), now=2000)
            self.assertEqual(w.creatures[p.key].look[0].split("/")[0], look, change)
            w.draw(Canvas(120, 40), None)

    def test_ai_keeps_its_place(self):
        """In a usual window the AI stays when other programs start."""
        app = App(DemoSource(), 120, 30, demo=True, seed=4)
        for _ in range(8):
            app.receive(app.source.sample())
            for _ in range(20):
                app.tick(0.1)
        self.assertTrue(any(c.proc.agent and c.state == "swim" for c in app.world.creatures.values()))

    def test_databases(self):
        """A seahorse even with a port open. Never among the likely ones, and killing it warns."""
        app = App(DemoSource(), 120, 30, demo=True, seed=4)
        old = time.time() - 5 * 86400
        base = replace(proc(5, "postgres", mb=20, start=old), ports=(5432,))
        idle = replace(proc(6, "api", mb=20, start=old), ports=(8000,))
        app.receive(Sample([base, idle], 1 << 30, 16 << 30))
        self.assertEqual((app.world.creatures[base.key].look[0], app.world.creatures[idle.key].look[0]), ("seahorse", "crab"))
        self.assertEqual([name for name, _, _ in app.suspects()], ["api"])
        self.assertIn("postgres :5432", [name for name, _, _ in app.others()])
        self.assertIn("데이터베이스", app.warning([base]))
        self.assertEqual(app.warning([idle]), "")
        self.assertEqual([p.name for p in app.search("서버")], ["postgres", "api"])          # Lowest port first
        self.assertEqual([p.name for p in app.search("db")], ["postgres"])
        inside = replace(proc(7, "helper", mb=20, start=old), ports=(6463,), path="/Applications/Chat.app/Contents/MacOS/helper")
        app.receive(Sample([base, idle, inside], 1 << 30, 16 << 30))
        self.assertEqual([p.name for p in app.search("서버")], ["postgres", "api"])          # Apps use ports among themselves, so they aren't servers
        self.assertEqual([p.name for p in app.search("포트")], ["postgres", "helper", "api"])

    def test_one_helper_of_a_browser(self):
        """Helpers share a process group with the browser. Showing one keeps it alone, but a child whose parent ended is still recognized."""
        main = replace(proc(50, "zen"), pgid=50)
        kids = [replace(proc(n, "plugin-container", ppid=50), pgid=50) for n in (51, 52, 53)]
        only = Only([Want("plugin-container", key=kids[0].key)], 2000)
        for second in range(4):
            only.sift([main, *kids], {}, 2000 + second * 2)
            self.assertEqual(only.keys, {kids[0].key})
        lost = replace(proc(60, "worker", start=2007), pgid=50)
        only.sift([main, *kids, lost], {}, 2008)
        self.assertEqual(only.keys, {kids[0].key, lost.key})

    def test_kill_list_names_what_goes_along(self):
        app = App(DemoSource(), 120, 30, demo=True, seed=4)
        app.receive(app.source.sample())
        app.key("x")
        for _ in range([name for name, _, _ in app.catch()].index("bash")):
            app.key("down")
        text = "\n".join("".join(c for c, _ in row) for row in app.draw().cells)
        self.assertRegex(text, r"같이 꺼질 수 있는 것 \d+마리: .*vite")
        name, why, ps = next(g for g in app.catch() if g[0] == "bash")
        kids = [q for q in app.family(ps[0].key)]
        app.catch = lambda: [(name, why, [ps[0], kids[0]])]                         # What is already picked isn't counted again
        app.cursor = 0
        text = "\n".join("".join(c for c, _ in row) for row in app.draw().cells)
        self.assertIn(f"같이 꺼질 수 있는 것 {len(kids) - 1}마리", text)

    def test_servers_live_on_the_floor(self):
        w = World(120, 40, 501, seed=1)
        web, mate, other = proc(5, "web", mb=300), proc(6, "web", ppid=5), proc(7, "plain")
        w.update(Sample([web, mate, other], 0, 0), now=2000)
        c, m = w.creatures[web.key], w.creatures[mate.key]
        self.assertEqual((c.kind, m.kind), ("fish", "fish"))
        web = Proc(**{**web.__dict__, "ports": (3000,)})                     # Ports become known later
        w.update(Sample([web, mate, other], 0, 0), now=2002)
        self.assertEqual((c.kind, m.kind, w.creatures[other.key].kind), ("crab", "crab", "fish"))
        for _ in range(100):
            w.step(0.1)
        self.assertAlmostEqual(c.y, w.ground(c), delta=0.2)
        self.assertAlmostEqual(m.y, w.ground(m), delta=0.2)
        canvas = Canvas(120, 40)
        w.draw(canvas, None)
        self.assertTrue(any("web 2 :3000" in "".join(cell[0] for cell in row) for row in canvas.cells))
        for path, ports, server in (("/Applications/A.app/Contents/MacOS/A", (3000,), False), ("a", (50000,), False), ("a", (80, 50000), True)):
            self.assertEqual(Proc(**{**proc(9, path=path).__dict__, "ports": ports}).server, server)

    def test_bones_are_named_after_the_parent(self):
        procs_ = [proc(5, "server"), proc(6, "<defunct>", ppid=5, stat="Z"), proc(7, "<defunct>", ppid=99, stat="Z"), proc(8, "sleep", ppid=5, stat="Z"), proc(9, "<defunct>", ppid=5)]
        self.assertEqual([p.title for p in procs.bones(procs_)], ["server", "server의 좀비", "<defunct>", "sleep", "<defunct>"])

    def test_agents_are_told_apart_by_folder(self):
        source = RealSource()
        source.uid = 501
        desks = {5: "/w/web", 6: "/w/api", 7: "/w/web", 8: procs.HOME, 9: "/", 10: "", 11: "/w/x"}
        make = lambda pid, name, tty="16", args="", uid=501: replace(proc(pid, name, uid=uid), tty=tty, args=args)
        with mock.patch.object(source, "folder_at", side_effect=lambda pid: desks[pid]) as asked:
            seen = {}
            for _ in range(2):
                for p in (*(make(n, "claude") for n in range(5, 11)), make(11, "node"), make(12, "claude", tty=""), make(13, "claude", uid=0), make(14, "claude bg-spare"), make(15, "vim")):
                    source.commands[p.key, p.path] = "node /usr/bin/codex" if p.name == "node" else p.name
                    seen[p.pid] = source._describe(p, p.rss, (0.0, 0.0), 0.0, 0.0)
        self.assertEqual({pid: p.title for pid, p in seen.items()}, {5: "claude web", 6: "claude api", 7: "claude web", 8: "claude ~", 9: "claude /", 10: "claude", 11: "codex x", 12: "claude", 13: "claude", 14: "claude bg-spare", 15: "vim"})
        self.assertEqual(asked.call_count, 7)                                  # The second time, it doesn't ask again
        self.assertEqual((seen[5].school == seen[7].school, seen[5].school == seen[6].school, seen[5].agent, seen[15].agent), (True, False, True, False))
        many = [proc(100 + n, f"app{n}", mb=100) for n in range(30)]           # Two in one folder are one school, but both are there to click
        self.assertLessEqual({5, 7}, {p.pid for p in procs.choose(many + [seen[5], seen[7]], 16, 501, set(), set(), 2000)})
        from src.usage import Usage
        app = App(DemoSource(), 160, 40, demo=True)
        pair = [replace(seen[5], start=1000), replace(seen[7], start=1100, rss=9000)]
        app.world.update(Sample(pair, 0, 0, usage={5: Usage(50.0, ((12.0, 300),)), 7: Usage(62.0, ((12.0, 300),))}), now=2000)
        told = {c.proc.pid: (c.boss is None, app.thoughts(c)) for c in app.world.creatures.values()}
        self.assertEqual(told, {5: (True, ["context 50%, 62% 남음", "5시간 한도 12% 씀"]), 7: (False, ["context 62% 남음", "5시간 한도 12% 씀"])})
        w = World(120, 40, 501, seed=1)
        w.update(Sample([replace(seen[5], app="claude my-long-project", task="claude my-long-project")], 0, 0), now=2000)
        self.assertIn("claude my-long-project", next(iter(w.creatures.values())).label())

    @mock.patch("src.world.season", lambda *_: "")                              # With 256 colors the treasure chest is the same brown as the containers
    def test_whale_carries_containers(self):
        w = World(120, 40, 501, seed=1)
        small, big = proc(6, "Docker", mb=50), proc(7, "qemu", mb=900)
        boxes = (("db", ""), ("redis", "멈춤"), ("web", ""), ("worker", "비정상"))
        for given, want in ((boxes, big.key), ((), None)):
            w.update(Sample([small, big], 0, 0, boxes=given), now=2000)
            for _ in range(40):
                w.step(0.1)
                canvas = Canvas(120, 40)
                w.draw(canvas, None)
                styles = [cell[1] for row in canvas.cells for cell in row if cell[0] != " "]
                self.assertEqual(w.porter(), want)
                self.assertEqual([c.key for c in w.creatures.values() if c.laden], [want] if want else [])
                self.assertEqual(BOX in styles, bool(want))
        self.assertIsNone(World(120, 40, 501, seed=1).porter())
        homes = []
        for given in (boxes[:3], boxes):                                       # Stacked in two layers, one more row is cleared above
            w = World(46, 30, 501, seed=1)
            for _ in range(2):
                w.update(Sample([big, proc(5, "late", start=1900.0)], 0, 0, boxes=given), now=2000)
                w.draw(Canvas(46, 30), None)
            late, whale = (next(c.home for c in w.creatures.values() if c.proc.pid == pid) for pid in (5, 7))
            homes.append(whale - late)
        self.assertGreater(homes[1], homes[0])

    def test_port_of_a_container(self):
        """Docker holds the ports of every container. Finding one said only "Docker", and killing that stops them all."""
        body = [{"Names": ["/web"], "State": "running", "Ports": [{"PrivatePort": 80, "PublicPort": 3000, "Type": "tcp"}, {"IP": "::", "PrivatePort": 80, "PublicPort": 3000, "Type": "tcp"}]},
                {"Names": ["/db"], "State": "running", "Ports": [{"PrivatePort": 5432, "Type": "tcp"}]}, {"Names": ["/mail"], "State": "running", "Ports": None}]
        boxes = procs.parse_boxes(json.dumps(body).encode())
        self.assertEqual((boxes, [box.ports for box in boxes]), ((("db", ""), ("mail", ""), ("web", "")), [(), (), (3000,)]))
        app = App(DemoSource(), 80, 24, demo=True, seed=3)
        for ports in ((1111, 2222, 3000), ()):                  # Linux doesn't tell whose port it is when Docker belongs to root
            whale = replace(proc(6, "com.docker.backend", mb=150), ports=ports)
            app.receive(Sample([whale, proc(7, "web-thing", mb=5)], 0, 0, boxes=boxes))
            app.mode, app.query = "search", "3000"
            row = next(text for cells in app.draw().cells if "backend" in (text := "".join(c for c, _ in cells)) and "❯" in text)
            self.assertIn("· web", row)
            self.assertEqual(":3000" in row, bool(ports))
            self.assertEqual(app.meant("localhost:3000"), [whale])                # So bowltop 3000 goes to it, in a pipe too
        self.assertIn("컨테이너 3개도 같이 멈춰요", app.warning([whale]))
        self.assertEqual(app.search("5432"), [])                 # Only inside the container, so nothing here is reached by it

    def test_container_found_without_a_whale_in_view(self):
        """A small window may have no room for the whale. Finding its container brings it in."""
        app = App(DemoSource(), 60, 24, demo=True, seed=3)
        crowd = [proc(5, "Docker Desktop", mb=90), proc(6, "com.docker.backend", mb=150), proc(7, "web-thing", mb=5)]
        app.receive(Sample(crowd, 0, 0, boxes=(("bt-web", ""), ("bt-db", ""))))
        for gone in [c.key for c in app.world.creatures.values() if c.look[0] == "whale"]:
            del app.world.creatures[gone]
        self.assertIsNone(app.world.porter())
        self.assertEqual([p.pid for p in app.search("bt-db")], [6])
        self.assertEqual(app.search("nothing-like-it"), [])
        app.key("/")
        for key in "bt-db":
            app.key(key)
        app.key("enter")
        for _ in range(30):
            app.tick(0.1)
        self.assertEqual((app.selected, app.world.porter()), (crowd[1].key, crowd[1].key))

    def test_container_that_keeps_restarting(self):
        self.assertEqual(why.reasons(Sample([proc(6, "Docker")], 0, 0, boxes=(("db", ""), ("web", "비정상"))), {}, 10), [])
        found = why.reasons(Sample([proc(6, "Docker")], 0, 0, boxes=(("db", ""), ("web", "재시작 반복"))), {}, 10)
        self.assertEqual((len(found), "(web)" in found[0].what, "docker logs web" in found[0].tip), (1, True, True))

    @unix
    def test_asking_docker(self):
        said = json.dumps([{"Names": ["/web"], "Image": "nginx", "State": "running", "Status": "Up 2 hours (healthy)"}, {"Names": ["/db"], "State": "running", "Status": "Up 3 minutes (unhealthy)"},
                           {"Names": ["/a\u001b[31m"], "State": "paused", "Status": "Up 1 second (Paused)"}, {"Names": None, "Image": "redis:7", "State": "restarting", "Status": "Restarting (1)"}]).encode()
        chunked = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n%x\r\n%s\r\n0\r\n\r\n" % (len(said), said)
        whole = (("a?[31m", "멈춤"), ("db", "비정상"), ("redis:7", "재시작 반복"), ("web", ""))
        with tempfile.TemporaryDirectory() as folder:
            path, heard = folder + "/d.sock", []
            server = socket.socket(socket.AF_UNIX)
            server.bind(path)
            server.listen(4)

            def serve(answers) -> None:
                for answer in answers:
                    conn, _ = server.accept()
                    heard.append(conn.recv(4096).split(b"\r\n")[0])
                    conn.sendall(answer)
                    conn.close()
            answers = {chunked: whole, b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n": (), b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}": (), b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\n[1]": (), b"nonsense": (), b"": ()}
            threading.Thread(target=serve, args=(list(answers),), daemon=True).start()
            with mock.patch.dict(os.environ, {"DOCKER_HOST": "unix://" + path}):
                for want in answers.values():
                    self.assertEqual(procs.read_boxes(), want)
            server.close()
            self.assertEqual(set(heard), {b"GET /containers/json HTTP/1.1"})         # It only asks
        with mock.patch.dict(os.environ, {"DOCKER_HOST": "tcp://10.0.0.1:2375"}):
            self.assertEqual((procs.docks(), procs.read_boxes()), ([], ()))

    def test_slow_ones_are_turtles_and_docker_is_a_whale(self):
        w = World(120, 40, 501, seed=1)
        slow = Proc(**{**proc(5, "encode", cpu=100).__dict__, "slow": True})
        w.update(Sample([slow, proc(6, "Docker")], 0, 0), now=2000)
        self.assertEqual({k[0]: c.look for k, c in w.creatures.items()}, {5: ("turtle", 0), 6: ("whale", 0)})
        c, x = w.creatures[slow.key], []
        for _ in range(50):
            w.step(0.1)
            x.append(c.x)
        self.assertLess(max(abs(a - b) for a, b in zip(x, x[1:])), 0.2)       # Slow even when busy

    def test_schools_start_together(self):
        world = World(120, 32, 501, seed=1)
        world.update(DemoSource().sample())
        mates = [c for c in world.creatures.values() if c.boss in world.creatures]
        self.assertGreater(len(mates), 5)
        for c in mates:                                                # Beside the leader from the very first screen. --photo takes this one
            self.assertAlmostEqual(c.x, world.creatures[c.boss].x + c.slot[0], places=3)

    def test_every_drawing_forgets_the_old_dots(self):
        from src import season
        self.addCleanup(dots.use, dots.GLYPHS)
        dots.use(dots.SOLID)
        before = season.box(0, True, 5, 9), season.shell(0, True, 5, 9)
        dots.use(dots.SIXTH)
        self.assertNotEqual((season.box(0, True, 5, 9), season.shell(0, True, 5, 9)), before)

    def test_mates_do_not_cover_the_boss(self):
        w = World(120, 40, 501, seed=3)
        crowd = [proc(5, "zen", mb=500, cpu=3)] + [proc(i, "zen", mb=80, cpu=1, ppid=5) for i in range(6, 12)]
        w.update(Sample(crowd, 0, 0), now=2000)
        boss, hits, seen = w.creatures[crowd[0].key], 0, 0
        for i in range(600):
            w.step(0.1)
            x0, y0, x1, y1 = boss.bounds()
            for c in w.creatures.values():
                if c is not boss:
                    a0, b0, a1, b1 = c.bounds()
                    seen += 1
                    hits += a0 <= x1 and x0 <= a1 and b0 <= y1 and y0 <= b1
        self.assertLess(hits / seen, 0.02)

    def test_big_schools_fit_their_place(self):
        for cols, rows in ((200, 50), (120, 28), (80, 22), (90, 45)):
            w = World(cols, rows, 501, seed=3)
            crowd = [proc(i * 100 + k, f"app{i}", mb=700 if not k else 120 - k, cpu=2, ppid=1 if not k else i * 100)
                     for i in range(1, 6) for k in range(30 if i == 1 else 4)]
            w.update(Sample(crowd, 0, 0), now=2000)
            hits = seen = 0
            for i in range(500):
                w.step(0.1)
                boxes = [c.bounds() for c in w.creatures.values() if c.proc.app == "app1"]
                for k, (x0, y0, x1, y1) in enumerate(boxes):
                    self.assertTrue(x0 >= -1 and x1 <= cols, (cols, rows, x0, x1))
                    for a0, b0, a1, b1 in boxes[:k]:
                        seen += 1
                        hits += min(a1, x1) - max(a0, x0) >= 1 and min(b1, y1) - max(b0, y0) >= 1
            self.assertLess(hits / seen, 0.01, (cols, rows))

    def test_born_beside_the_parent(self):
        w = World(120, 40, 501, seed=3)
        shell, crowd = proc(5, "zsh"), [proc(i, f"app{i}") for i in range(20, 30)]
        w.update(Sample([shell, *crowd], 0, 0), now=2000)
        for _ in range(30):
            w.step(0.1)
        child, stray = (Proc(**{**proc(pid, name, ppid=up).__dict__, "start": 2001.0}) for pid, name, up in ((8, "build", 7), (9, "alone", 1)))
        w.update(Sample([shell, *crowd, proc(7, "make", uid=0, ppid=5, mb=0), child, stray], 0, 0), now=2002)
        mother, a, b = w.creatures[shell.key], w.creatures[child.key], w.creatures[stray.key]
        self.assertLess(abs(a.x - mother.x) + abs(a.y - mother.y), 1)         # Skips the ones in between
        self.assertEqual((a.state, b.state, b.y), ("enter", "born", -1))
        for _ in range(200):
            w.step(0.1)
        self.assertEqual(a.state, "swim")
        self.assertAlmostEqual(a.y, a.home, delta=1)

    def test_internet(self):
        out = (",bytes_in,bytes_out,\nzen.1,13000000,70,\na.b, c.2,900,50,\ngone.3,1,1,\n"
               ",bytes_in,bytes_out,\nzen.1,16000000,370,\na.b, c.2,400,50,\nnew.4,9,9,\nbroken,1,2,\n")
        self.assertEqual(parse_net(out), {1: (1_000_000, 100), 2: (0, 0)})            # If it shrinks, the connection was dropped
        self.assertEqual((parse_net(""), parse_net(out[:60])), ({}, {}))
        app = App(DemoSource(), 120, 34, demo=True, seed=1)
        app.receive(app.source.sample())
        text = "\n".join("".join(c for c, _ in row) for row in app.draw().cells)
        self.assertIn(f"Browser 14 {SIGNS[0]}3.4MB/s", text)
        self.assertIn(f"{SIGNS[1]}620KB/s", text)
        app.key("/")
        for c in "인터":
            app.key(c)
        self.assertEqual([p.app for p in app.matches()], ["Browser", "Chat"])
        c = next(c for c in app.world.creatures.values() if c.proc.name == "Browser")
        for c.facing, side in ((1, 1), (-1, -1)):
            down = [x for x, _ in app.world.stream(Creature(Proc(**{**c.proc.__dict__, "net": (1e6, 0)}), "fish", 50, 9, side, size=2, facing=c.facing))]
            self.assertTrue(all((x - 100) * side > 0 for x in down))                 # Received data is in front of the mouth

    def test_small_windows_show_a_strip(self):
        for cols, rows in ((100, 5), (60, 8), (30, 9), (39, 30), (120, 11)):
            app = App(DemoSource(), 100, 30, demo=True, seed=1)
            app.receive(app.source.sample())
            app.key("tab")
            app.key("x")
            app.resize(cols, rows)
            before = len(app.source.procs)
            for key in ("y", "enter", "x", "enter", "g", "s", ("click", 5, 2)):       # Nothing is caught while unseen
                app.asked_at = 0
                app.key(key)
                app.tick(0.1)
                self.assertEqual((len(app.draw().cells), app.mode, app.selected), (rows, "watch", None))
            self.assertEqual(len(app.source.procs), before)
            self.assertTrue(app.world.food)
            app.resize(100, 30)
            self.assertIn("bowltop", "".join(c for c, _ in app.draw().cells[1]))
            app.resize(cols, rows)
            app.key("q")
            self.assertTrue(app.quit)

    def test_feeding(self):
        w = World(100, 30, 501, seed=1)
        w.update(Sample([proc(5, cpu=5), proc(6, "sleeper", cpu=0)], 0, 0), now=2000)
        a, b = w.creatures[(5, 1000.0)], w.creatures[(6, 1000.0)]
        w.feed(a.x + 12)
        self.assertEqual(len(w.food), 9)
        glad = False
        for _ in range(400):
            w.step(0.1)
            glad = glad or a.glad > 0
            self.assertEqual(b.glad, 0)                     # Doesn't wake sleeping fish
            self.assertTrue(0 <= a.x <= 100 and w.surface <= a.y <= w.bottom)
        self.assertTrue(glad)
        self.assertEqual(w.food, [])                        # What is left goes away eventually too

    def test_nobody_swims_out(self):
        app = App(DemoSource(), 80, 24, demo=True, seed=5)
        for i in range(2000):
            if i % 20 == 0:
                app.receive(app.source.sample())
            app.tick(0.1)
            for c in app.world.creatures.values():
                if c.state == "swim":
                    self.assertTrue(0 <= c.x <= 80 or c.boss and -60 <= c.x <= 140, c)
        self.assertLess(len(app.world.creatures), 60)


    def test_everyone_gets_in_however_narrow_or_slow(self):
        other = proc(20, "b")
        world = World(80, 24, 501, seed=1)
        boss = replace(proc(10, "my-long-application", mb=500, cpu=150), net=(3e6, 0.0))
        mates = [proc(11 + i, "my-long-application", cpu=5, ppid=10) for i in range(6)]
        world.update(Sample([other], 0, 0), now=2000)
        world.update(Sample([other, boss, *mates], 0, 0), now=2002)
        for _ in range(300):
            world.step(0.2)
        self.assertEqual(world.creatures[boss.key].state, "swim")
        world = World(16, 12, 501, seed=1)
        iced = proc(10, "vim", stat="T")
        world.update(Sample([other], 0, 0), now=2000)
        world.update(Sample([iced], 0, 0), now=2002)
        for _ in range(300):
            world.step(0.1)
        self.assertEqual(world.creatures[iced.key].state, "swim")

    def test_long_name_tag_in_a_narrow_window(self):
        for cols in (16, 24, 40):
            world = World(cols, 12, 501, seed=1)
            busy = replace(proc(10, "claude-with-a-long-name", mb=300, cpu=95), net=(3.4e6, 0.0), disk=(0.0, 5e7), gpu=80.0, holds=("mic",))
            world.update(Sample([busy], 0, 0), now=4000)
            canvas = Canvas(cols, 12)
            for _ in range(100):
                world.step(0.1)
            world.draw(canvas, selected=busy.key)
            at, row, size = world.creatures[busy.key].named
            self.assertTrue(at >= 1 and at + size <= cols - 1)
            self.assertIn("claude", "".join(c for c, _ in canvas.cells[row]))

    def test_net_takes_everyone_once(self):
        app = App(DemoSource(), 100, 30, demo=True, seed=1)
        a, b = proc(10, "a"), proc(11, "b")
        app.receive(Sample([a, b], 0, 0))
        world = app.world
        world.creatures[a.key].x = 92.0
        world.cast_net({a.key})
        for _ in range(25):
            world.step(0.1)
        self.assertGreaterEqual(world.netted[a.key], 0)                 # Even from the far edge
        world.update(Sample([b], 0, 0), now=2002)
        before = world.caught                                       # The app counts what the net took
        world.creatures[a.key].y = -5.0
        world.cast_net({b.key})
        world.step(0.1)
        self.assertEqual(world.caught, before)

    def test_control_characters_never_reach_the_terminal(self):
        canvas = Canvas(20, 1)
        canvas.write(0, 0, "a\x1b[31m\x07b\x9b")
        self.assertEqual("".join(c for c, _ in canvas.cells[0]).strip(), "a[31mb")
        self.assertEqual(width("\x1b"), 0)


class Changing(unittest.TestCase):
    def look(self, before: Proc, after: Proc) -> tuple:
        world = World(100, 30, 501, seed=1)
        for p in before, after:
            world.update(Sample([p, proc(7, "other")], 1, 2), now=5000.0)
        return world.creatures[after.key].kind

    def test_the_living_can_turn_into_a_zombie(self):
        self.assertEqual(self.look(proc(9, "node"), proc(9, "node", stat="Z")), "bone")

    def test_a_shell_can_become_another_program(self):          # sh -c "setup; exec node"
        self.assertEqual(self.look(proc(9, "zsh"), proc(9, "node")), "fish")

    def test_odd_digits_are_only_letters(self):                 # Characters where isdigit is true but int fails
        app = App(DemoSource(), 100, 30, demo=True, seed=1)
        app.receive(app.source.sample())
        for word in "①", "²", ":²", "9" * 50:
            self.assertEqual(app.search(word), [])
            self.assertFalse(parse(word)[0].fits(proc(9, "node")))


class Eaters(unittest.TestCase):
    """Energy used since it was opened."""

    def test_adds_up(self):
        me, diary = 501, Diary(501)
        base = DemoSource().sample().procs[0]
        a, b = (replace(base, pid=n, uid=me, app=app, watts=w) for n, app, w in ((11, "Zen", 3.0), (12, "Zen", 3.0), )[:1] + ((13, "작은것", 2.0),))
        for t in range(0, 58, 2):
            diary.update([a, b], 1000.0 + t, set())
        self.assertEqual(diary.eaters(), (0.0, []))           # Not a minute yet
        for t in range(58, 122, 2):
            diary.update([a, b, replace(a, pid=12, watts=5.0)], 1000.0 + t, set())
        whole, top = diary.eaters()
        self.assertEqual([app for app, _ in top], ["Zen", "작은것"])
        self.assertAlmostEqual(whole * 3600, 120 * 5 + 64 * 5, delta=1)
        self.assertEqual(sum(n for _, n in top), 100)

    def test_sleep_does_not_count(self):
        diary = Diary(501)
        p = replace(DemoSource().sample().procs[0], watts=6.0, app="Zen")
        for t in (0, 2, 7200):
            diary.update([p], 1000.0 + t, set())
        self.assertAlmostEqual(diary.eaters()[0] * 3600, 2 * 6, delta=0.1)

    def test_a_night_asleep_is_not_work(self):
        app, now = App(DemoSource(), 100, 30), time.time()
        job, agent = proc(5, "make", cpu=120, start=now - 5), replace(proc(6, "claude", cpu=30, start=now - 5), task="claude web", app="claude web")
        with mock.patch("src.app.time.time") as clock:
            def go(secs, cpu):
                nonlocal now
                for _ in range(secs // 2):
                    now += 2
                    clock.return_value = now
                    app.receive(Sample([job, replace(agent, cpu=cpu)], 0, 0))
            go(40, 30)
            now += 8 * 3600
            go(40, 30)
            self.assertLess(app.diary.entries[job.key].busy, 90)
            self.assertNotIn("make", [name for name, _, _ in app.suspects()])
            go(24, 0)
        self.assertIn("claude web: 1분 일하고", app.message)


class Season(unittest.TestCase):
    """What sits on the floor only at certain times of year."""

    def test_days(self):
        from src.season import season
        self.assertEqual([season(*d) for d in ((12, 14), (12, 15), (12, 24), (12, 28), (12, 31), (1, 3), (1, 4), (10, 31), (7, 1))],
                         ["chest", "tree", "tree", "chest", "purse", "purse", "chest", "pumpkin", "chest"])

    def test_treasure_chest_lets_out_bubbles(self):
        with mock.patch("src.world.season", return_value="chest"):
            app = App(DemoSource(), 110, 34, demo=True)
        w = app.world
        app.draw()
        x, y = int(110 * 2 * 0.2) // 2 + 3, app.top + w.h - 2
        self.assertFalse(w.chest(x + 20, w.h - 2))
        for picked in (None, "someone"):
            app.selected, w.bubbles, w.food = picked, [], []
            app.key(("click", x, y))
            self.assertTrue(w.open and len(w.bubbles) == 3 and not w.food)        # Food isn't dropped, and the selection stays
            self.assertEqual(app.selected, picked)
            app.selected = None
            app.draw()
            for _ in range(15):
                app.tick(0.1)
            self.assertGreater(len(w.bubbles), 3)         # More follow the first three
            for _ in range(40):
                app.tick(0.1)
            self.assertEqual(w.open, 0)
        w.season = "tree"
        self.assertFalse(w.chest(x, w.h - 2))

    def test_drawn_where_it_fits(self):
        from src.season import THINGS
        for name in THINGS:
            for cols, rows in ((100, 24), (40, 14), (200, 50), (30, 5)):
                world = World(cols, rows, 501, seed=1)
                world.season = name
                world.update(DemoSource().sample())
                world.draw(Canvas(cols, rows), None)

    def test_nobody_stands_in_front_of_the_tree(self):
        shells = [proc(n, "zsh", mb=4, start=1000.0 + n) for n in range(20, 26)]
        for cols, rows in ((120, 34), (100, 24), (160, 46)):
            w = World(cols, rows, 501, seed=1)
            w.season = "tree"
            w.update(Sample(shells, 0, 0), now=2000)
            spans = [w.patch(i, 6) for i in range(6)]
            tree = int(cols * 0.2)
            self.assertTrue(all(0 <= a < b <= 1 and (b * cols <= tree or a * cols >= tree + 7) for a, b in spans), spans)
            self.assertTrue(all(a[1] <= b[0] + 1e-9 for a, b in zip(spans, spans[1:])))
            for _ in range(300):
                w.step(0.1)
                for c in w.creatures.values():
                    px, _, wide, _ = c.corner()
                    self.assertTrue(px + wide <= tree * 2 + 4 or px >= (tree + 7) * 2 - 4, (cols, px, tree))
        for big in (True, False, True):                     # Leaves room in front of the gifts too
            w.gift(big, sunk=True)
        self.assertEqual([x for x, _, _, _ in w.presents()], [40, 29, 45])
        self.assertTrue(all(b * 160 <= 28 + 1e-6 or a * 160 >= 50 - 1e-6 for a, b in (w.patch(i, 6) for i in range(6))))
        w.season = ""
        self.assertEqual(w.patch(1, 6), (1 / 6, 2 / 6))

    def test_presents_for_long_jobs(self):
        with mock.patch("src.world.season", return_value="tree"):
            app = App(DemoSource(), 110, 34)
        now = time.time()
        job = Proc(77, 1, 501, 9000, 100.0, "R", now - 5000, "/usr/bin/clang", "clang", "clang")
        for ends in (False, True):
            for k in range(20):
                with mock.patch("time.time", return_value=now + k * 5 + 200 * ends):
                    app.receive(Sample([proc(7, "editor", 200, 3)] + [job] * (not ends), 5, 9))
            self.assertEqual(len(app.world.gifts), int(ends))
        self.assertTrue(app.world.gifts[0][1])                                  # A job over 10 minutes gets a big box
        for _ in range(8):
            app.world.gift(False)
        self.assertEqual(len(app.world.gifts), 5)
        for cols, rows in ((110, 34), (60, 16), (46, 14), (200, 60)):
            app.resize(cols, rows)
            for _ in range(200):
                app.tick(0.1)
            app.draw()
            self.assertEqual({g[0] for g in app.world.gifts}, {app.world.h - 1})
        from src.season import SHELLS, ink
        clam, rib = ink("C48A80"), ink("DDB8AB")
        for name, there in (("", True), ("pumpkin", True), ("tree", False)):               # Without a tree, shells instead of gifts
            for cols, rows in ((110, 34), (46, 14), (30, 6)):
                world = World(cols, rows, 501, seed=1)
                world.season = name
                for big in (True, False, False, True, False, False):
                    world.gift(big, sunk=True)
                world.update(Sample([proc(7, "editor")], 0, 0), now=2000)
                canvas = Canvas(cols, rows)
                world.draw(canvas, None)
                styles = " ".join(cell[1] for row in canvas.cells for cell in row)
                self.assertEqual((len(world.gifts), clam in styles, SHELLS[1] in styles), (5, there, there), (name, cols))
                if there and rows > 6:
                    self.assertIn(rib[3:], styles)                            # Goes in as the background of the shell's cells

    def test_a_shell_says_what_it_is(self):
        with mock.patch("src.world.season", return_value="chest"):
            app = App(DemoSource(), 120, 30, demo=True, seed=4)
            app.receive(app.source.sample())
        app.world.creatures.clear()
        app.key(("click", app.world.beach(0) + 3, app.top + app.world.h - 1))
        self.assertIn("오래 걸린 작업", app.message)
        self.assertEqual((app.world.food, app.selected), ([], None))

    def test_comes_in_from_the_near_side(self):
        """After "show only this" everyone is home within seconds, however wide the window."""
        for cols, rows in ((180, 48), (120, 30)):
            source = DemoSource()
            app = App(source, cols, rows, demo=True, seed=3)
            app.receive(source.sample())
            app.narrow([Want("vim")])
            for _ in range(80):
                app.tick(0.1)
            app.narrow([])
            coming = [c for c in app.world.creatures.values() if c.state == "enter"]
            self.assertGreater(len(coming), 10)
            for c in coming:
                self.assertEqual(c.x < 0, sum(c.span) / 2 < 0.5 if abs(sum(c.span) / 2 - 0.5) > 0.01 else c.way > 0, c.proc.title)
            for _ in range(130):
                app.tick(0.1)
            self.assertEqual([c.proc.title for c in app.world.creatures.values() if c.state == "enter"], [])

    def test_crab_settles_in_a_narrow_place(self):
        world = World(40, 24, 501, seed=1)
        crab = Creature(replace(proc(7, "web"), ports=(80,)), "crab", 3, 20, 1, size=1, seed=0.3)
        crab.state, crab.span, crab.reach = "enter", (0.0, 0.3), (8.0, 8.0)
        world.creatures = {crab.key: crab}
        for _ in range(60):
            world._move(crab, 0.1)
        self.assertEqual(crab.state, "swim")

    def test_light_background(self):
        """Warnings and names can be read on white, faint things stay fainter than the rest, and a dark background changes nothing."""
        from src.draw import bright, drawn, ink, plain, sunlit
        def stands(style, art):
            code = [int(n) for n in sunlit.__wrapped__(style, art).split(";")]
            return 1.05 / (bright(plain(code[1:])) + 0.05)
        for many in (True, False):                                                  # With 256 colors too, as in the Mac's own Terminal
            with mock.patch("src.draw.TRUECOLOR", many):
                gray, faint, busy, care, ice, net, disk, gpu = map(ink, ("8E979F", "59626B", "E07A55", "F2D48F", "A9CBD6", "5F8199", "B09A76", "B3A2D6"))
                for color in (gray, busy, care, ice, net, disk, gpu):
                    self.assertGreaterEqual(stands(color, False), 4.2, (color, many))
                self.assertLess(stands(faint, False), stands(gray, False))
                self.assertEqual(len({sunlit.__wrapped__(c, False) for c in (gray, faint, busy, care, ice, net, disk, gpu)}), 8)       # Each still means its own thing
                self.assertGreater(stands(care, True), 1.8)                          # A lantern isn't lost in the white
        self.assertEqual(sunlit("1", False), "1")
        self.assertRegex(sunlit(f"{LAMP};{ICE.replace('38', '48', 1)}", True), r"^38;.*;48;")
        self.assertEqual([drawn(c) for c in "▟█─⣿a가°"], [True] * 4 + [False] * 3)
        app = App(DemoSource(), 80, 24, demo=True, seed=1)
        app.receive(app.source.sample())
        canvas, night, day = app.draw(), Painter(), Painter()
        dark = night.frame(canvas)
        self.assertEqual(day.frame(canvas), dark)
        day.tint(False)
        self.assertEqual(day.frame(canvas), "")
        day.tint(True)
        self.assertNotEqual(day.frame(canvas), dark)                               # Everything is painted again
        day.tint(False)
        self.assertEqual(day.frame(canvas), dark)

    def test_way_back_stays_in_narrow_windows(self):
        for cols in (40, 50, 60, 80):
            app = App(DemoSource(), cols, 20, demo=True, seed=2)
            app.receive(app.source.sample())
            app.tick(0.1)
            app.key("down")
            app.key("o")
            app.tick(0.1)
            foot = "".join(c for c, _ in app.draw().cells[-1])
            self.assertIn("모두 보기", foot, cols)
            self.assertIn("나가기", foot, cols)

    def test_few_colors(self):
        """With 256 colors gray stays gray and what means something keeps its hue."""
        from src.draw import ink, plain
        with mock.patch("src.draw.TRUECOLOR", False):
            tell = lambda hexa: plain([int(n) for n in ink(hexa).split(";")][1:])
            for gray in ("8E979F", "59626B"):
                self.assertLess(max(tell(gray)) - min(tell(gray)), 12)
            r, g, b = tell("5F8199")                                                # Network
            self.assertTrue(r < g < b)
            r, g, b = tell("9A6B48")                                                # The wood of the chest
            self.assertTrue(r > g > b)

    def test_windows_graphics_names(self):
        from src.senses import Ears, Guid, busiest, engine_of
        name = "pid_{}_luid_0x00000000_0x0000{}_phys_0_eng_{}_engtype_{}".format
        self.assertEqual(engine_of(name(1234, "D3F5", 3, "3D")), (1234, "luid_0x00000000_0x0000D3F5_phys_0_eng_3"))
        self.assertEqual(engine_of("_Total"), (0, ""))
        ears = Ears.__new__(Ears)                                               # A chime stays a few seconds
        ears.heard = {5: 100.0, 6: 103.0}
        self.assertEqual([ears.lately(now) for now in (104.0, 106.0, 109.0)], [{5, 6}, {6}, set()])
        self.assertEqual(busiest([(name(5, "A", 0, "3D"), 30.0), (name(5, "A", 0, "3D"), 4.5), (name(5, "B", 0, "3D"), 20.0), (name(5, "A", 1, "VideoDecode"), 12.0), (name(6, "A", 0, "3D"), 130.0), ("what", 9.0)]), {5: 34.5, 6: 100.0})
        self.assertEqual(bytes(Guid.of("BCDE0395-E52F-467C-8E3D-C4579291692E")).hex(), "9503debc2fe57c468e3dc4579291692e")

    def test_consoles_that_draw_some_letters_wide(self):
        """What is sent there takes one cell each, so nothing moves. Everything we draw needs a stand-in."""
        from src.draw import STAND_IN, Canvas, narrow
        import unicodedata
        wide, seen = frozenset(STAND_IN), set()
        self.assertTrue(all(b.isascii() and len(b) == 1 for b in STAND_IN.values()))
        dots.use(dots.QUARTER)
        self.addCleanup(dots.use, dots.SOLID)
        app = App(DemoSource(), 120, 36, demo=True, seed=3)
        app.receive(app.source.sample())
        for key in ("", "?", "esc", "x", "esc", "t", "esc", "w", "esc", "r", "esc", "/", "esc", "o", "esc", "down", "k"):
            if key:
                app.key(key)
            for _ in range(40):
                app.tick(0.1)
                seen |= {c for row in app.draw().cells for c, _ in row}
        odd = {c for c in seen if c and not c.isascii() and unicodedata.east_asian_width(c) in "AN" and not "\u2580" <= c <= "\u259f"}
        self.assertIn("·", odd)
        self.assertEqual(odd - set(STAND_IN), set())
        self.assertEqual("".join(narrow(c, wide) for c in "좀비 1 · Я█▂a…"), "좀비 1 - ?█▂a.")
        self.assertEqual(narrow("·", frozenset()), "·")
        from src.world import SIGNS, traffic
        with mock.patch.object(sys.modules["src.world"], "SIGNS", ["받기 ", "보내기 "]):
            self.assertEqual((traffic((3.4e6, 1)), traffic((1, 6.2e5))), ("받기 3.4MB/s", "보내기 620KB/s"))
        self.assertEqual([sign.strip() for sign in SIGNS], ["↓", "↑"])
        self.assertEqual([narrow("♪", wide), narrow("♪", wide - {"♫"})], ["#", "♫"])
        for cols, key in ((60, "w"), (80, "t"), (120, "w"), (120, "t")):                # Not ^v, which reads as Ctrl+V
            app = App(DemoSource(), cols, 30, demo=True, seed=3)
            app.spelled = True
            app.receive(app.source.sample())
            app.key(key)
            last = "".join(c for row in app.draw().cells[-6:] for c, _ in row)
            self.assertIn("방향키", last)
            self.assertNotIn("↑↓", last)
        canvas = Canvas(12, 2)
        canvas.sea = range(1, 2)
        canvas.write(0, 1, "·", "")
        canvas.write(0, 0, "좀비 1 · 끝", "")
        painter = Painter()
        painter.wide = wide
        sent = painter.frame(canvas)
        self.assertIn("\x1b[1;8H-\x1b[1;10H끝", sent)
        self.assertIn("\x1b[2;1H.", sent)

    def test_mouse_stays_off_in_screen(self):
        """GNU screen would hold Esc back until the next key."""
        from src.term import Terminal
        for where, mouse, want in (({"STY": ""}, True, True), ({"STY": "12.pts-0.pc"}, True, False), ({"STY": ""}, False, False)):
            with mock.patch.dict(os.environ, where):
                self.assertEqual("\x1b[?1000h" in Terminal(mouse).on, want)

    def test_background_answer_is_not_typing(self):
        white, black = "\x1b]11;rgb:ffff/fefe/fdfd", "\x1b]11;rgb:28/2c/34"
        self.assertEqual(parse_keys(f"a{white}\x07b{black}\x1b\\c"), (["a", "light", "b", "dark", "c"], ""))
        for cut in range(2, len(white) + 1):                                      # However it is split, no letter of it becomes a key
            events, waiting = parse_keys(white[:cut])
            self.assertEqual((events, waiting), ([], white[:cut]))
            self.assertEqual(parse_keys(waiting + white[cut:] + "\x07"), (["light"], ""))
        self.assertEqual(parse_keys("\x1b]10;rgb:0/0/0\x07x"), (["x"], ""))
        self.assertEqual(parse_keys("\x1b]1q")[0][-1], "q")                       # Only what can still become an answer is held back
        self.assertEqual(parse_keys("\x1b", final=True), (["esc"], ""))

    def test_names_stay_with_their_owners(self):
        """A crab's name sits right above it, so it must not get between somebody swimming low and that one's own name."""
        self.addCleanup(dots.use, dots.GLYPHS)
        for kind in (dots.QUARTER, dots.SOLID):
            dots.use(kind)
            for cols, rows in ((80, 24), (120, 30)):
                app = App(DemoSource(), cols, rows, demo=True, seed=1)
                app.receive(app.source.sample())
                for i in range(200):
                    app.tick(0.1)
                    app.draw()
                    named = [c for c in app.world.creatures.values() if c.named and c.state == "swim"]
                    for crab in (c for c in named if c.floor):
                        for c in (c for c in named if not c.floor):
                            (a, row, wide), (b, low, size) = crab.named, c.named
                            self.assertFalse(a < b + size and b < a + wide and row <= low, (cols, i, crab.proc.title, c.proc.title))

    def test_cells_hold_two_colors(self):
        from src.season import THINGS
        for name, (rows, _) in THINGS.items():
            self.assertEqual({len(r) for r in rows}, {len(rows[0])}, name)
            self.assertEqual((len(rows[0]) % 2, len(rows) % 4), (0, 0), name)
            for y in range(0, len(rows), 4):
                for x in range(0, len(rows[0]), 2):
                    found = "".join(r[x:x + 2] for r in rows[y:y + 4])
                    self.assertLessEqual(len(set(found) - {"."}), 1 if "." in found else 2, (name, x, y))


class Toil(unittest.TestCase):
    """Something busy without a break sweats."""

    def feed(self, world, now, cpu, **more):
        world.update(Sample([replace(proc(7, "grind", 100, cpu, start=1000.0), **more)], 1, 2), now=now)
        return next(c for c in world.creatures.values() if c.proc.pid == 7)

    def test_counts_from_when_it_got_busy(self):
        world = World(100, 24, 501, seed=1)
        self.assertEqual(self.feed(world, 5000, 5).toil, 0)
        for t in range(5002, 5300, 2):
            c = self.feed(world, t, 95 if t % 40 else 10)                       # Even with a short breather
        self.assertEqual(c.toil, 0)
        self.assertEqual(self.feed(world, 5400, 95).toil, 0)                    # After a long gap, as when the Mac slept, count from the start
        for t in range(5402, 5722, 2):
            c = self.feed(world, t, 95)
        self.assertTrue(310 <= c.toil <= 322, c.toil)
        self.assertIn("5분째", c.label())
        for t in range(5722, 5750, 2):
            c = self.feed(world, t, 3)
        self.assertEqual((c.toil, "분째" in c.label()), (0, False))

    def test_busy_before_the_tank_was_opened(self):
        for used, want in ((3900, 4000), (100, 0), (0, 0)):                     # Busy all along, just became busy, unknown
            self.assertEqual(self.feed(World(100, 24, 501, seed=1), 5000, 95, used=used).toil, want)

    def test_a_busy_one_inside_a_school(self):
        """A runaway browser tab shows on the leader's name tag, and that fish does the sweating."""
        world, big = World(110, 30, 501, seed=1), "/Applications/Big.app/Contents/MacOS/Big"
        lead = replace(proc(7, "Big", 900, 2, path=big), start=100.0)
        tab = replace(proc(8, "Big", 80, 97, ppid=7, path=big), start=1000.0, used=3900)
        world.update(Sample([lead, tab], 1, 2), now=5000)
        first, second = (next(c for c in world.creatures.values() if c.proc.pid == pid) for pid in (7, 8))
        self.assertEqual((first.boss, second.boss), (None, lead.key))
        self.assertIn("97% 1시간째", first.label())
        for c in (first, second):
            c.state, c.turning, c.x, c.y = "swim", 0, 30 + c.proc.pid * 4, 15
        with mock.patch.object(World, "_drops") as drops:
            world.draw(Canvas(110, 30), None)
        self.assertEqual([call.args[1].key for call in drops.call_args_list], [tab.key])

    def test_words(self):
        self.assertEqual([lasting(s) for s in (300, 3599, 7300, 200000)], ["5분째", "59분째", "2시간째", "2일째"])

    def test_drops_stay_off_the_body(self):
        world = World(100, 24, 501, seed=1)
        c = self.feed(world, 5000, 95, used=3900)
        c.state, c.turning = "swim", 0
        for k in range(40):
            world.time, spots = k / 9, []
            c.facing = c.way = 1 if k % 2 else -1
            world._drops(lambda cells, *a: spots.extend(cells), c)
            self.assertEqual(len({y for _, y, _ in spots if y * 4 >= c.corner()[1]}), 0)

    def test_find_and_say(self):
        app = App(DemoSource(), 110, 34, demo=True)
        app.receive(app.source.sample())
        self.assertEqual([p.title for p in app.search("바쁨")], ["train.py"])
        self.assertEqual([p.title for p in app.search("땀")], ["train.py"])
        self.assertIn("45분째", spell(DemoSource(), True) + next(c for c in app.world.creatures.values() if c.proc.title == "train.py").label())
