"""python3 -m unittest   (tests that really catch something only touch a sleep started right here)"""
import base64
import ctypes
import importlib.util
import json
import os
import re
import select
import shlex
import shutil
import signal
import socket
import struct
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

WINDOWS = sys.platform == "win32"
if not WINDOWS:
    import fcntl
    import pty
    import resource
    import termios
    import tty
unix = unittest.skipIf(WINDOWS, "윈도우에는 없는 것")
WINE = WINDOWS and hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")

os.environ["BOWLTOP_LANG"] = "ko"          # Compare in Korean whatever the system language is
from src import dots
from src import procs
from src import draw
from src import why
from src.draw import ACCENT, FROZEN, GRAY, ICE, LAMP, Canvas, Painter, char_width, fit, pale, still, width
from src.app import HOLDS, App, exact, listing, parse_keys, photo, spell
from src.only import Only, Tree, Want, homely, offers, parse
from src import fish as art
from src.fish import COATS, CUP, cells, sprite
from src.diary import Diary
from src import mac
from src.mac import NetMeter, parse_net, parse_ports, parse_ps
from src.procs import AWAKE, MIC, SOUND, DemoSource, Proc, RealSource, Sample, choose, descendants, mark_orphans, names, task_of
from src.season import season
from src.tape import GAP, Tape
from src.term import browse
from src.world import BOX, MUG, SIGNS, Creature, World, lasting

HERE = Path(__file__).resolve().parent.parent
CODE = HERE / "src"


def finish_off(pid: int) -> None:
    """Cleans up what a test started. Fine if it has already ended."""
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def proc(pid, name="app", mb=50, cpu=0, ppid=1, uid=501, start=1000.0, stat="S", path=None):
    return Proc(pid, ppid, uid, int(mb * 1024), cpu, stat, start, path or name, name, name)

dots.use(dots.SOLID)          # The same in whatever terminal it runs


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


class Reading(unittest.TestCase):
    def test_parse(self):
        got = parse_ps(" 12  1 12 501 2048 12.5 31 ttys001 S+   Thu Dec 24 00:39:16 2026     /Applications/My App.app/Contents/MacOS/My App\n"
                       "쓰레기 줄\n 13 12 12 501 0 0.0 4 ?? Z Thu Dec  3 00:39:16 2026 (old)\n")
        self.assertEqual([(p.pid, p.name, p.app, p.zombie) for p in got],
                         [(12, "My App", "My App", False), (13, "old", "old", True)])
        self.assertEqual([(p.slow, p.tty) for p in got], [(False, "ttys001"), (True, "")])

    def test_helpers_join_the_outer_app(self):
        self.assertEqual(names("/Applications/Zen.app/Contents/MacOS/plugin-container.app/Contents/MacOS/plugin-container"),
                         ("plugin-container", "Zen"))
        self.assertEqual(names("/Applications/Bitwarden.app.app/Contents/MacOS/Bitwarden"), ("Bitwarden", "Bitwarden"))
        self.assertEqual(names("/System/x/com.apple.WebKit.GPU.xpc/Contents/MacOS/com.apple.WebKit.GPU"), ("WebKit.GPU", "WebKit"))
        self.assertEqual(names("/x/com.raycast.macos.Pasteboard"), ("raycast.macos.Pasteboard", "raycast"))
        self.assertEqual(names("/usr/libexec/com.apple.geod"), ("geod", "geod"))
        self.assertEqual([names("/x/" + n)[0] for n in ("com.apple.", "app.py", "io.sh", "node.js", "com.x")], ["com.apple.", "app.py", "io.sh", "node.js", "com.x"])
        self.assertEqual(names("-zsh"), ("zsh", "zsh"))
        self.assertEqual(names("claude bg-spare")[1], "claude")
        self.assertEqual(names("Raycast Backend")[1], "Raycast Backend")

    def test_orphans(self):
        def one(pid, pgid, stat="S", path="/opt/x", **more):
            return Proc(**{**proc(pid, stat=stat, path=path, **more).__dict__, "pgid": pgid})
        app = "/Applications/A.app/Contents/MacOS/"
        procs = [one(10, 10), one(11, 4), one(12, 12, "Ss"), one(13, 13), one(14, 20), one(20, 20, ppid=7), one(15, 15, uid=0),
                 one(16, 16, path=app + "helper", name="A"), one(17, 17, path=app + "A", name="A"), one(18, 18, "Z")]
        found = {p.pid for p in mark_orphans(procs, {13, 17}, 501) if p.orphan}
        # 12 is independent by choice, 13 is looked after by launchd, 14 has a living group leader, 16 has a living app
        self.assertEqual(found, {10, 11})
        shells = [Proc(**{**one(30 + i, 90).__dict__, "name": name, "tty": tty}) for i, (name, tty) in enumerate((("zsh", "ttys001"), ("zsh", ""), ("node", "ttys001")))]
        # A shell on an open terminal is a prompt helper. Once the terminal closes, it is abandoned
        self.assertEqual({p.pid for p in mark_orphans(shells, set(), 501) if p.orphan}, {31, 32})
        self.assertFalse(any(p.orphan for p in mark_orphans(procs, None, 501)))

    def test_task(self):
        for name, args, want in (
                ("python3", "/usr/bin/python3 -u /a/b/train.py --lr 3", "train.py"), ("python3.14", "python3.14 -m http.server 80", "http.server"),
                ("Python", "Python -c import_this", ""), ("node", "node /x/vite/bin/vite.js", "vite.js"), ("node", "node /srv/shop/index.js", "shop/index.js"),
                ("java", "java -Xmx2g -jar /opt/minecraft.jar nogui", "minecraft.jar"), ("npm", "npm run dev", "dev"),
                ("zsh", "-zsh", ""), ("zsh", "/bin/zsh -lc make", ""), ("bash", "bash ./build.sh", "build.sh"), ("Zen", "Zen a.py", ""),
                ("python3", "", ""), ("python3", "python3", ""), ("node", "node /", ""),
                ("python3", "python3 -W ignore -X dev train.py", "train.py"), ("python3", "python3 -Ic print(1)", ""), ("python3", "python3 -Im pip list", "pip"),
                ("bash", "bash -eu -o pipefail build.sh", "build.sh"), ("sh", "sh -e build.sh", "build.sh"), ("bash", "bash -xc make", ""),
                ("node", "node -r ts-node/register srv.ts", "srv.ts"), ("node", "node -p 1+1", ""), ("bun", "bun run dev", "dev"),
                ("uv", "uv run --python 3.12 --with rich train.py", "train.py"), ("npm", "npm --prefix web run dev", "dev"),
                ("java", "java --add-opens java.base/java.lang=ALL-UNNAMED -jar /opt/a.jar", "a.jar"), ("java", "java -cp a.jar Main", ""),
                ("perl", "perl -ne print", ""), ("perl", "perl -w -I lib run.pl", "run.pl"), ("php", "php -r phpinfo();", ""), ("php", "php -d a=1 artisan serve", "artisan"),
                ("deno", "deno run -A main.ts", "main.ts"), ("npx", "npx vite", "vite"), ("ruby", "ruby bin/rails s", "rails"), ("dash", "dash x.sh", "x.sh"), ("py", "py -3 a.py", "a.py"), ("pythonw", "pythonw a.py", "a.py")):
            self.assertEqual(task_of(name, args), want, args)
        cursor, source = "/x/.local/share/cursor-agent/versions/1/", RealSource()
        for args, want in ((f"/x/bin/agent --use-system-ca {cursor}index.js", "cursor-agent"), (f"{cursor}rg index", "")):
            p = Proc(**{**proc(5, "agent").__dict__, "tty": "1", "uid": source.uid})
            source.commands[p.key, p.path] = args
            self.assertEqual(source._describe(p, 0, (0, 0), 0, 0).task.partition(" ")[0], want)

    def test_ports(self):
        out = "p10\nf3\nn*:3000\nf4\nn[::1]:3000\nn127.0.0.1:80\np11\nf1\nn/tmp/x\n"
        self.assertEqual(parse_ports(out), {10: (80, 3000)})
        self.assertEqual(parse_ports(""), {})

    def test_real_port_and_script(self):
        code = "import socket,time; s=socket.create_server(('127.0.0.1',0)); print(s.getsockname()[1],flush=True); time.sleep(60)"
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, "my_server.py")
            script.write_text(code)
            child = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True)
            try:
                port = int(child.stdout.readline())
                src = RealSource()
                src.me = 0                                  # So children of this test show up too
                p = next(p for p in src.sample().procs if p.pid == child.pid)
                self.assertEqual((p.title, p.app, p.ports), ("my_server.py", "my_server.py", (port,)))
                self.assertIn("my_server.py", p.args)
            finally:
                child.kill()
                child.communicate()

    def test_control_characters_never_reach_the_screen(self):
        got = parse_ps(" 12  1 12 501 2048 1.0 31 ?? S Thu Dec 24 00:39:16 2026 evil\x1b[2Jname\x07\n")
        self.assertNotIn("\x1b", got[0].name + got[0].path + got[0].app)

    def test_real(self):
        sample = RealSource().sample()
        me = [p for p in sample.procs if p.pid == os.getpid()]
        self.assertEqual(len(me), 1)
        self.assertLess(abs(time.time() - me[0].start), 3600)
        self.assertGreater(sample.mem_total, sample.mem_used)
        self.assertGreater(sample.mem_used, 0)

    def test_pace(self):
        from src.procs import Pace
        with mock.patch("src.procs.time.monotonic") as clock:
            pace, a, b = Pace(), (1, 1.0), (2, 1.0)
            clock.return_value = 100.0
            self.assertEqual(pace({a: (5.0, 100)}), {})
            clock.return_value = 102.0
            self.assertEqual(pace({a: (6.0, 100), b: (9.0, 0)}), {a: (0.5, 0.0)})
            clock.return_value = 102.1                          # Asked too soon, it gives the last answer
            self.assertEqual(pace({a: (6.1, 100), b: (9.0, 0)}), {a: (0.5, 0.0)})
            clock.return_value = 104.0
            self.assertEqual(pace({a: (6.0, 0), b: (13.0, 0)}), {a: (0.0, 0), b: (2.0, 0.0)})

    def test_choice(self):
        many = [proc(i, f"a{i % 40}", mb=i % 90) for i in range(2, 600)] + [proc(900, "zsh"), proc(901, "x", stat="Z")]
        first = choose(many, 30, 501, set(), {(2, 1000.0)}, 9999)
        self.assertLessEqual(len(first), 30)
        keys = {p.key for p in first}
        self.assertTrue({(2, 1000.0), (900, 1000.0), (901, 1000.0)} <= keys)
        self.assertEqual(keys, {p.key for p in choose(many, 30, 501, keys, {(2, 1000.0)}, 9999)})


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
        self.assertEqual([len(pages(here)) for here in "mlw"], [15, 15, 11])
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
        self.assertIn("postgres", [name for name, _, _ in app.others()])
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
        self.assertEqual(groups, {("zsh", "고아"): 3, ("dev-server", "고아"): 1, ("vim", "멈춤"): 1, ("train.py", "계속 바쁨"): 1})
        app.key("down"), app.key("enter")                   # If none were added, ask about the one pointed at
        self.assertEqual((app.mode, [p.name for p in app.caged]), ("confirm", ["dev-server"]))
        app.key("esc"), app.key("g")
        app.key(" ")                                        # Only the top group (zsh)
        app.key("enter")
        self.assertEqual((app.mode, app.action, app.answer), ("confirm", "net", 0))
        text = "".join("".join(c[0] for c in line) for line in app.draw().cells)
        for word in ("프로세스 3개를 끌까요", "zsh 3마리", "❯ 끄지 않기"):
            self.assertIn(word, text)
        before = len(app.source.procs)
        app.asked_at -= 1
        app.key("enter")                                    # The default is not to kill
        self.assertEqual((app.mode, len(app.source.procs)), ("watch", before))
        for key in ("g", " ", "enter", "down"):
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
        app.haul = (app.haul[0], app.haul[1] - 10)
        app.tick(0.1)
        self.assertEqual(app.world.caught, 3)
        self.assertIn("3개를 껐어요", app.message)

    def test_net_kills_are_noted_as_killed(self):
        app = self.app()
        for key in ("g", "down", "enter", "down"):
            app.key(key)
        app.asked_at -= 1
        app.key("enter")
        app.receive(app.source.sample())
        self.assertEqual([(e.proc.name, e.how) for e in app.diary.rows()], [("dev-server", "껐음")])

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
        for key in ("g", " ", "enter", "down"):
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
        said = lambda args: source.command(replace(proc(5, "x"), args=args))
        self.assertEqual(said("node server.js --port 3000"), "node server.js --port 3000")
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


class Keys(unittest.TestCase):
    def test_windows_console_records(self):
        """Only the characters pressed, from the INPUT_RECORDs the Windows console gives."""
        from src.term import typed
        key = lambda c, down=1, times=1: struct.pack("<HxxiHHHHI", 1, down, times, 0, 0, c, 0)
        records = key(0x1B) + key(0x5B) + key(0x41) + key(0x41, 0) + struct.pack("<Hxx16x", 4) + key(0xAC00) + key(0) + key(0x78, times=2)
        self.assertEqual(typed(records).decode("utf-16-le"), "\x1b[A가xx")
        self.assertEqual(parse_keys(typed(records).decode("utf-16-le"))[0], ["up", "가", "x", "x"])

    def test_parse(self):
        self.assertEqual(parse_keys("\x1b[A\x1bOBq\t"), (["up", "down", "q", "tab"], ""))
        self.assertEqual(parse_keys("\x1b[<0;5;7M\x1b[<0;5;7m"), ([("click", 4, 6)], ""))
        self.assertEqual(parse_keys("a\x1b["), (["a"], "\x1b["))
        self.assertEqual(parse_keys("\x1b", final=True), (["esc"], ""))
        self.assertEqual(parse_keys("\x1b[200~xy\x1b[201~n"), (["n"], ""))        # Pasting doesn't catch anything
        self.assertEqual(parse_keys("\x1b[200~xy")[0], [])


@unix
class RealTerminal(unittest.TestCase):
    def start(self, *args, size=(24, 80)):
        pid, fd = pty.fork()
        if pid == 0:
            os.environ.update(TERM="xterm-256color", COLORTERM="truecolor", HOME=tempfile.gettempdir())        # Away from the aquariums really built on this computer
            os.environ.pop("XDG_DATA_HOME", None)
            os.execv(sys.executable, [sys.executable, str(HERE / "bowltop.py"), *args])
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
        return pid, fd

    def read(self, fd, seconds):
        out, end = b"", time.time() + seconds
        while time.time() < end:
            if select.select([fd], [], [], 0.05)[0]:
                try:
                    data = os.read(fd, 65536)
                except OSError:
                    break
                if not data:
                    break
                out += data
        return out.decode("utf-8", "replace")

    def until(self, fd, sign):
        """Reads until this shows up, however slow the computer is."""
        text, end = "", time.time() + 20
        while sign not in text and time.time() < end:
            text += self.read(fd, 0.1)
        self.assertIn(sign, text)

    def finish(self, pid):
        for _ in range(50):
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                return os.waitstatus_to_exitcode(status)
            time.sleep(0.1)
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        self.fail("끝나지 않았다")

    def test_run_resize_quit(self):
        for args in (["--demo"], []):
            pid, fd = self.start(*args)
            text = self.read(fd, 2.0)
            self.assertTrue("\x1b[?1049h" in text and "bowltop" in text)
            fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 130, 0, 0))
            self.assertIn("\x1b[2J", self.read(fd, 0.6))
            os.write(fd, b"\t?")
            self.assertIn("포트 서버", self.read(fd, 1.0))
            os.write(fd, b"?\x1b[O")                         # Draws slowly while another window is in front
            self.read(fd, 0.4)
            slow = self.read(fd, 1.5).count("\x1b[?2026h")
            os.write(fd, b"\x1b[I")
            self.read(fd, 0.4)
            looks = (self.read(fd, 1.5).count("\x1b[?2026h") for _ in range(6))        # A busy computer may miss frames for a while
            self.assertTrue(any(look > slow * 1.15 for look in looks), slow)
            os.write(fd, b"\x1b")
            self.read(fd, 0.3)
            os.write(fd, b"q")
            tail = self.read(fd, 0.6)
            self.assertIn("\x1b[?1049l", tail)
            self.assertNotIn("Traceback", tail)
            self.assertEqual(self.finish(pid), 0)
            os.close(fd)

    def test_late_answer_stays_out_of_the_shell(self):
        """Over a slow connection the terminal may tell its background only after q. The shell must not get it as typing."""
        pid, fd = pty.fork()
        if pid == 0:
            subprocess.run([sys.executable, str(HERE / "bowltop.py"), "--demo"], env={**os.environ, "TERM": "xterm-256color"})
            time.sleep(0.5)
            tty.setcbreak(0, termios.TCSANOW)
            os.write(1, b"<" + (os.read(0, 99) if select.select([0], [], [], 0)[0] else b"clean").replace(b"\x1b", b"^") + b">")
            os._exit(0)
        text, start = "", time.time()
        while "]11;?" not in text and time.time() - start < 20:
            text += self.read(fd, 0.05)
        os.write(fd, b"q")
        text = self.read(fd, 0.3)
        os.write(fd, b"\x1b]11;rgb:ffff/ffff/ffff\x07")
        while not text.endswith(">") and time.time() - start < 20:
            text += self.read(fd, 0.2)
        os.close(fd)
        self.finish(pid)
        self.assertTrue(text.endswith("<clean>"), text[-60:])

    @unittest.skipUnless(sys.platform == "darwin", "메뉴 막대는 맥에만 있다")
    def test_big_aquarium_opens_after_an_upgrade(self):
        """The file the menu bar opens is outside the install folder and points at a place (a link) that stays right after upgrades."""
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home:
            old, link = Path(home) / "0.1.0", Path(home) / "opt it's"
            old.mkdir()
            link.symlink_to(old)
            (old / "bowltop.py").write_text("print('열렸다')", "utf-8")
            with mock.patch.object(bowltop, "kept", lambda name: Path(home) / name), mock.patch.object(bowltop, "build", return_value=True), mock.patch.object(sys, "argv", [str(link / "bowltop.py")]), \
                    mock.patch.object(bowltop.subprocess, "run", return_value=mock.Mock(returncode=1)), mock.patch.object(bowltop.subprocess, "Popen") as opened, mock.patch("builtins.print"):
                self.assertEqual(bowltop.bar(), 0)
            start = opened.call_args[1]["env"]["BOWLTOP_OPEN"]
            self.assertIn(shlex.quote(str(link / "bowltop.py")), Path(start).read_text("utf-8"))
            self.assertEqual(subprocess.run([start], capture_output=True, text=True).stdout.strip(), "열렸다")

    def test_a_crash_lets_paused_programs_go_on(self):
        """Even when the aquarium dies from an error, it puts back what was paused or slowed before leaving."""
        from src import app as bowltop
        source, left = DemoSource(), []
        source.watch_net = source.close = lambda: None
        source.freeze = lambda p, on: left.append(("freeze", p.pid, on))
        source.slow = lambda p, on: left.append(("slow", p.pid, on))

        def crash(app, *_):
            one, two = source.procs[:2]
            app.iced[one.key], app.slowed[two.key] = (one, 0.0), two
            raise RuntimeError("일부러 낸 오류")
        with mock.patch.object(bowltop, "RealSource", return_value=source), mock.patch.object(bowltop, "run", crash), mock.patch.object(bowltop, "prepare"), mock.patch.object(bowltop, "renew"), \
                mock.patch.object(sys, "argv", ["bowltop"]), mock.patch("sys.stdin.isatty", return_value=True, create=True), mock.patch("sys.stdout") as out:
            out.isatty.return_value = True
            with self.assertRaises(RuntimeError):
                bowltop.main()
        self.assertEqual(left, [("freeze", source.procs[0].pid, False), ("slow", source.procs[1].pid, False)])

    def test_version(self):
        """Both commands and all packages use this version."""
        from src import app as bowltop
        self.assertRegex(bowltop.VERSION, r"^\d+\.\d+\.\d+$")
        done = subprocess.run([sys.executable, str(HERE / "bowltop.py"), "--version"], capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), f"bowltop {bowltop.VERSION}")
        self.assertIn(f"\n## {bowltop.VERSION}\n", (HERE / "CHANGELOG.md").read_text("utf-8"))          # Becomes the release notes

    def test_screen_is_given_back_when_killed(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            pid, fd = self.start("--demo")
            self.until(fd, "\x1b[?1049h")
            os.kill(pid, sig)
            self.until(fd, "\x1b[?1049l")
            self.assertEqual(self.finish(pid), 0)
            os.close(fd)

    def test_told_how_to_undo_the_whole_family(self):
        """Slowing takes the children along, so the command printed on leaving has to bring them back too."""
        source = RealSource()
        source.me = 0
        top = subprocess.Popen(["/bin/sh", "-c", "sleep 60 & echo $!; wait"], stdout=subprocess.PIPE, text=True, start_new_session=True)
        try:
            kid = int(top.stdout.readline())
            find = lambda: {p.pid: p for p in source.again() if p.pid in (top.pid, kid)}
            self.assertIsNone(source.slow(find()[top.pid], True))
            self.assertEqual([p.slow for p in find().values()], [True, True])
            said = source.undo(find()[top.pid], "slow")
            if sys.platform == "darwin":
                subprocess.run(["sh", "-c", said], check=True)
                self.assertEqual([p.slow for p in find().values()], [False, False])
            else:                                                # Needs admin rights there
                self.assertEqual(said, f"sudo renice -n 0 -p $(ls /proc/{top.pid}/task) $(ls /proc/{kid}/task)")
        finally:
            os.killpg(top.pid, signal.SIGKILL)
            top.communicate()

    def test_waits_when_the_terminal_is_full(self):
        """Some programs leave the terminal set not to wait, and then a big picture doesn't go in at once."""
        from src.term import Terminal
        out, into = os.pipe()
        os.set_blocking(into, False)
        got, text = [], "가" * 200_000

        def drain():
            time.sleep(0.2)
            while data := os.read(out, 65536):
                got.append(data)
        reader = threading.Thread(target=drain)
        reader.start()
        try:
            with mock.patch("src.term.sys.stdout", mock.Mock(fileno=lambda: into)):
                Terminal.write(text)
        finally:
            os.close(into)
            reader.join()
            os.close(out)
        self.assertEqual(b"".join(got).decode(), text)

    def test_not_a_terminal(self):
        """winget starts an app this way to see whether it works. Any code but 0 looks broken to it."""
        for options, code in (((), 0), (("--demo",), 2)):
            done = subprocess.run([sys.executable, str(HERE / "bowltop.py"), *options], stdin=subprocess.DEVNULL, capture_output=True, env={**os.environ, "BOWLTOP_LANG": "en", "PYTHONIOENCODING": "utf-8"}, timeout=60)
            self.assertEqual(done.returncode, code, done.stderr)
            self.assertIn(b"run this in a terminal", done.stderr if code else done.stdout)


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


class MenuBar(unittest.TestCase):
    """The small aquarium in the menu bar."""
    source = CODE / "bar" / "bar.swift"

    def test_same_things_are_protected(self):
        from src.procs import PROTECTED_NAMES, PROTECTED_PATHS
        text = self.source.read_text(encoding="utf-8")
        names, paths = (re.findall(r'"([^"]+)"', re.search(r"let %s[^=]*= \[(.*?)\]" % what, text)[1]) for what in ("systemNames", "systemPaths"))
        self.assertEqual((set(names), tuple(paths)), (set(PROTECTED_NAMES), PROTECTED_PATHS))

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS와 swiftc가 있어야 한다")
    def test_builds_and_knows_this_test(self):
        with tempfile.TemporaryDirectory() as folder:
            made, busy = Path(folder) / "bar", Path(folder) / "very_busy_job.py"
            done = subprocess.run(["swiftc", str(self.source), "-o", str(made)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-800:])
            busy.write_text("while True: pass\n")
            job = subprocess.Popen([sys.executable, "-W", "ignore", str(busy)])
            try:
                once = subprocess.run([str(made), "--once"], capture_output=True, text=True, timeout=30).stdout
                menu = subprocess.run([str(made), "--menu"], capture_output=True, text=True, timeout=30, env={**os.environ, "BOWLTOP_WORDS": str(CODE / "locales" / "ko.json")}).stdout
            finally:
                job.kill()
                job.wait()
            self.assertIn("very_busy_job.py", once)
            line = next(x for x in menu.splitlines() if x.startswith("very_busy_job.py"))
            self.assertIn("느리게 돌리기", line)
            self.assertNotIn("끝내기", line)                  # One without a window isn't offered Quit
            self.assertIn("큰 어항 열기", menu)
            shot = Path(folder) / "a.png"
            subprocess.run([str(made), "--shot", str(shot)], check=True, timeout=30)
            self.assertTrue(shot.read_bytes().startswith(b"\x89PNG"))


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


@unittest.skipIf(not CC and not READY, "C 컴파일러가 있어야 한다")
class StatusLine(unittest.TestCase):
    """The two-line aquarium in Claude Code's status line. Real settings are never touched."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        home = mock.patch.dict(os.environ, {"HOME": cls.folder.name, "LOCALAPPDATA": cls.folder.name})        # Without /run/user it writes at home
        home.start()
        cls.addClassCleanup(home.stop)
        cls.made = Path(READY or Path(cls.folder.name, LINE))
        if READY:
            return
        done = subprocess.run([CC, "-g", "-Wall", "-Wextra", "-Werror", *([] if WINDOWS else ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]), str(CODE / "line" / "line.c"), "-o", str(cls.made), "-lm"], capture_output=True, text=True)
        assert not done.returncode, done.stderr[-1500:]

    def setUp(self):
        from src.usage import shelf
        (shelf() / f"bowltop-line-{os.getpid()}").unlink(missing_ok=True)       # Otherwise it still tells what ended in the test before

    def draw(self, text='{"context_window": {"remaining_percentage": 63}}', cols=116, pid=None, **env):
        env = {**os.environ, "COLUMNS": str(cols), "TERM_PROGRAM": "ghostty", "TERM_PROGRAM_VERSION": "1.2.0", "BOWLTOP_LINE_PID": str(pid or 999999), **env}
        done = subprocess.run([str(self.made)], input=text.encode("utf-8", "surrogatepass"), capture_output=True, env=env, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, b""), text[:200])
        return re.sub(r"\x1b\[[\d;]*m", "", done.stdout.decode())

    def words(self, *a, **k):
        return [re.sub(r"^[^가-힣A-Za-z0-9…]+", "", line) for line in self.draw(*a, **k).splitlines()]

    def test_what_it_reads(self):
        self.assertEqual(self.words()[0], "context 63% 남음")
        tricky = {"session_name": '"context_window": {"remaining_percentage": 1} \\', "model": {"context_window": {"remaining_percentage": 2}}, "list": [{"rate_limits": 3}, "}"],
                  "context_window": {"current_usage": {"remaining_percentage": 4}, "remaining_percentage": 8.4}, "rate_limits": {"five_hour": {"used_percentage": 72, "resets_at": time.time() + 3700}}}
        self.assertEqual(self.words(json.dumps(tricky)), ["context 8% 남음", "5시간 한도 72% 씀, 1시간 1분 뒤 다시"])
        self.assertEqual(self.words('{"context_window": {"remaining_percentage": null}, "rate_limits": {"five_hour": {"used_percentage": 12}}}'), ["context 100% 남음", "5시간 한도 12% 씀"])

    def test_other_tools(self):
        """agy gives limits as a remaining fraction per name, and Copilot gives the context on its own screen separately."""
        agy = {"context_window": {"remaining_percentage": 85.76}, "quota": {"a}{": {"remaining_fraction": 0.9}, "gemini-weekly": {"remaining_fraction": 0.3, "reset_in_seconds": 7300, "more": {"x": ["}"]}}, "off": {"remaining_fraction": 0, "disabled": True}}}
        self.assertEqual(self.words(json.dumps(agy)), ["context 86% 남음", "주간 한도 70% 씀, 2시간 1분 뒤 다시"])
        self.assertEqual(self.words('{"quota": {"gemini-5h": {"remaining_fraction": 0.5}}}')[1], "5시간 한도 50% 씀")
        self.assertEqual(self.words('{"quota": {"other": {"remaining_fraction": 0.5}}}')[1], "한도 50% 씀")
        self.assertEqual(self.words('{"quota": {"at": 123, "s": "a,}", "l": [{"x": "]"}, 1], "n": null, "gemini-5h": {"remaining_fraction": 0.5}, "z": 1}}')[1], "5시간 한도 50% 씀")
        self.assertEqual(self.words('{"context_window": {"remaining_percentage": 80, "current_context_used_percentage": 40}}')[0], "context 60% 남음")
        for text in ('{"quota": {', '{"quota": {"a"', '{"quota": {"a": 3}}', '{"quota": {"a": {"remaining_fraction": null}}}', '{"quota": {"a": {"b": "', '{"quota": []}', '{"quota": {"a": {"remaining_fraction": 0.5, "reset_in_seconds": 1e300}}}'):
            self.assertEqual(len(self.draw(text).splitlines()), 2, text)

    def test_big_aquarium_reads_it(self):
        from src.usage import Usage, noted
        now, born = time.time(), next(p.start for p in RealSource().sample().procs if p.pid == os.getpid())
        self.draw('{"context_window": {"remaining_percentage": 63}, "rate_limits": {"five_hour": {"used_percentage": 12, "resets_at": %d}}}' % (now + 99), pid=os.getpid())
        self.assertEqual(noted(os.getpid(), born, now), Usage(63.0, ((12.0, 300),)))
        self.assertEqual(noted(os.getpid(), born, now + 200), Usage(63.0))                 # The limit is past its reset time
        self.assertIsNone(noted(os.getpid(), born, now + 400))                             # Left behind after --line was taken out
        self.assertEqual(noted(os.getpid(), born, now + 400, float("inf")), Usage(63.0))
        self.assertIsNone(noted(os.getpid(), born - 50, now))                              # Another one that only shares the number
        self.draw("", pid=os.getpid())
        self.assertEqual(noted(os.getpid(), born, now), Usage())

    @unittest.skipUnless(WINDOWS, "윈도우에서만")
    def test_where_it_writes_on_windows(self):
        """The name of the folder may hold letters ordinary file functions can't open."""
        from src.usage import shelf
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.folder.name + "\\홍 길동 é"}):
            os.mkdir(os.environ["LOCALAPPDATA"])
            self.draw()
            old = shelf() / "bowltop-line-3"
            old.write_text("x")
            os.utime(old, (1, 1))
            self.draw()
            self.assertEqual(os.listdir(shelf()), ["bowltop-line-999999"])
        with mock.patch.dict(os.environ):                       # Nowhere to write is no reason to fail, or to leave files where it was called
            del os.environ["LOCALAPPDATA"]
            before = set(os.listdir())
            self.assertIn("context 63%", self.draw())
            self.assertEqual(set(os.listdir()), before)

    @unittest.skipIf(WINDOWS or sys.platform == "darwin", "맥에는 임시 폴더가 늘 있다")
    def test_where_it_writes_without_a_login_folder(self):
        """In a container or over some SSH setups there is no /run/user. Both sides must then agree on the folder at home, never /tmp."""
        from src.usage import shelf
        if Path(f"/run/user/{os.getuid()}").is_dir():
            self.assertEqual(shelf(), Path(f"/run/user/{os.getuid()}"))
            return
        old = Path(self.folder.name, ".cache", "bowltop", "bowltop-line-3")
        self.draw()
        old.write_text("x")
        os.utime(old, (1, 1))
        self.draw()
        self.assertEqual(shelf(), old.parent)
        self.assertTrue((shelf() / "bowltop-line-999999").exists())
        self.assertFalse(old.exists())                          # Nobody empties this folder, so old ones are cleared out
        self.assertEqual(old.parent.stat().st_mode & 0o777, 0o700)

    def test_only_ghostty_gets_its_own_dots(self):
        """Everywhere else it uses blocks nearly every font has, and never braille, which shimmers."""
        own = lambda **env: bool(re.search("[\U0001cd00-\U0001fbff]", self.draw(**env)))
        self.assertEqual([own(TERM_PROGRAM_VERSION=v) for v in ("1.1.3", "1.2.0", "1.10.0", "2.0", "이상함")], [False, True, True, True, False])
        for left in range(0, 101, 5):
            drawn = "".join(line[:48] for line in self.draw('{"context_window": {"remaining_percentage": %d}}' % left, TERM_PROGRAM="Apple_Terminal").splitlines())
            self.assertLessEqual(set(drawn), set(" ▂▄▆█▘▝▀▖▌▞▛▗▚▐▜▙▟"), left)
            self.assertTrue(set(drawn) & set("▌▐▙▟▛▜▞▚"), left)               # The big fish is there

    def test_english(self):
        done = subprocess.run([str(self.made), "en"], input=b'{"context_window": {"remaining_percentage": 63}, "rate_limits": {"five_hour": {"used_percentage": 72}}}', capture_output=True, env={**os.environ, "BOWLTOP_LINE_PID": "999999"})
        text = re.sub(r"\x1b\[[\d;]*m", "", done.stdout.decode())
        self.assertIn("63% context left", text)
        self.assertIn("72% of 5-hour limit used", text)
        self.assertNotRegex(text, "[가-힣]")

    def test_strange_input_and_sizes(self):
        good = '{"context_window": {"remaining_percentage": 63}, "rate_limits": {"five_hour": {"used_percentage": 99, "resets_at": 1e18}}}'
        for text in ("", "{", '{"', '{"context_window"', '{"context_window":', '{"context_window":{"remaining_percentage":', "[1]", "null", "}" * 99, "{" * 9999, '{"context_window":{"remaining_percentage":1e999}}',
                     '{"context_window":{"remaining_percentage":-5}}', '{"a":"' + "x" * 200000 + '","context_window":{"remaining_percentage":7}}', "\x00\x01", good[:-9]):
            self.assertEqual(len(self.draw(text).splitlines()), 2, text[:60])
        for cols in (1, 5, 10, 20, 30, 45, 64, 80, 116, 300, 9999, -3, "글"):
            for line in self.draw(good, cols=cols).splitlines():
                self.assertLessEqual(width(line), max(0, cols - 4) if isinstance(cols, int) and cols > 0 else 76, cols)

    @unittest.skipUnless(SHELL, "셸이 있어야 한다")
    def test_commands_become_fish(self):
        room = Path(self.folder.name)
        (room / "shell-snapshots").mkdir()
        (room / "shell-snapshots" / "x.sh").write_text("")
        (room / "아주바쁜시험.py").write_text("while True: pass\n")
        (room / "서버.py").write_text("import http.server\nh = http.server.HTTPServer(('127.0.0.1', 0), None)\nprint(h.server_port, flush=True)\nh.serve_forever()\n")
        start = lambda *c: [SHELL, "-c", f"source {shlex.quote(room.as_posix())}/shell-snapshots/x.sh; {shlex.join(c)}; true"]
        me = os.getpid()
        other = subprocess.Popen([SHELL, "-c", "sleep 60; true"], start_new_session=True, stdout=subprocess.DEVNULL)       # Not something Claude ran
        server = subprocess.Popen(start(sys.executable, str(room / "서버.py")), stdout=subprocess.PIPE, start_new_session=True, text=True, env={**os.environ, "PYTHONUTF8": "1"})
        busy = None
        try:
            port = int(server.stdout.readline())
            self.assertEqual(self.words(pid=me)[1], f"서버.py :{port}")
            busy = subprocess.Popen(start(sys.executable, str(room / "아주바쁜시험.py")), start_new_session=True)
            time.sleep(1.2)
            self.draw(pid=me)
            time.sleep(5)
            self.assertRegex(self.words(pid=me)[1], r"^아주바쁜시험\.py \d초 · \S.*$")
            self.assertRegex(self.words(cols=40, pid=me)[1], r"^아주바쁜시험")
            end(busy)
            self.assertEqual(self.words(pid=me)[1], f"서버.py :{port}")
            end(server)
            self.assertRegex(self.words(pid=me)[1], r"^(서버|아주바쁜시험)\.py 끝남, \d+초$")
        finally:
            for job in (other, server, busy):
                if job and job.poll() is None:
                    end(job)
            server.stdout.close()

    @unittest.skipUnless(SHELL, "셸이 있어야 한다")
    def test_shell_opened_ahead_of_time(self):
        """Claude Code may open a shell first and hand it the command later. While it waits it is no command, and the time counts from when the work began."""
        room = Path(self.folder.name) / "ahead"
        room.mkdir()
        (room / "late.py").write_text("import time; time.sleep(60)")
        shell = subprocess.Popen([SHELL, "-c", ': __CLAUDE_MARK_PATH; read -r line; eval "$line"; read -r line'], stdin=subprocess.PIPE, start_new_session=True, **({"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}))
        try:
            time.sleep(7)
            self.assertEqual(self.words(pid=os.getpid())[1], "")
            shell.stdin.write((shlex.join([Path(sys.executable).as_posix(), (room / "late.py").as_posix()]) + "\n").encode())
            shell.stdin.flush()
            time.sleep(3)
            said = self.words(pid=os.getpid())[1]
            self.assertRegex(said, r"^late\.py \d초$")
            self.assertLess(int(re.search(r"(\d+)초", said)[1]), 6)
            time.sleep(2)
            again = self.words(pid=os.getpid())[1]                # The same one as before, not another that has just begun
            self.assertGreater(int(re.search(r"(\d+)초", again)[1]), int(re.search(r"(\d+)초", said)[1]))
        finally:
            end(shell)
            shell.stdin.close()

    @unittest.skipUnless(SHELL, "셸이 있어야 한다")
    def test_script_in_a_shell_opened_ahead_of_time(self):
        """A script often has nothing but shells running. It was taken for a shell that still waits, and then for one that had ended."""
        script = Path(self.folder.name, "build.sh")
        script.write_bytes(b"while :; do :; done\n")
        shell = subprocess.Popen([SHELL, "-c", ': __CLAUDE_MARK_PATH; read -r line; eval "$line"; read -r line'], stdin=subprocess.PIPE, start_new_session=True, **({"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}))
        try:
            shell.stdin.write(f"'{Path(SHELL).as_posix()}' '{script.as_posix()}'\n".encode())
            shell.stdin.flush()
            time.sleep(6)
            for _ in range(3):
                self.assertRegex(self.words(pid=os.getpid())[1], r"^build\.sh \d+초$")
        finally:
            end(shell)
            shell.stdin.close()

    @unittest.skipUnless(WINDOWS and SHELL, "윈도우에서만")
    def test_git_bash_loses_parents(self):
        """There a shell that turns into another program starts anew without a parent, as in npm run dev. It still belongs to the command, and isn't an orphan."""
        room = Path(self.folder.name) / "npm"
        (room / "shell-snapshots").mkdir(parents=True)
        (room / "shell-snapshots" / "x.sh").write_text("")
        (room / "serve.py").write_text("import http.server\nh = http.server.HTTPServer(('127.0.0.1', 0), None)\nopen('port', 'w').write(str(h.server_port))\nh.serve_forever()\n")
        (room / "npm").write_bytes(f"#!/bin/sh\n'{Path(sys.executable).as_posix()}' serve.py\n".encode())
        began = time.time()
        job = subprocess.Popen([SHELL, "-c", "source ./shell-snapshots/x.sh; eval 'sh ./npm'; true"], cwd=room, creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        source, ours = RealSource(), []
        try:
            for _ in range(60):
                time.sleep(0.5)
                if (room / "port").exists() and (room / "port").read_text():
                    break
            self.assertEqual(self.words(pid=os.getpid())[1], f"serve.py :{(room / 'port').read_text()}")
            ours = [p for p in source.sample().procs if p.start >= began - 1 and (p.name in ("sh", "bash") or "serve.py" in p.args)]
            self.assertTrue(any(p.name == "sh" and not p.ppid for p in ours), ours)          # What this test is about
            self.assertFalse([p.name for p in ours if p.orphan])
        finally:
            end(job)
            for p in ours:
                subprocess.run(["taskkill", "/f", "/pid", str(p.pid)], capture_output=True)

    @unittest.skipUnless(WINDOWS and SHELL and not WINE, "진짜 윈도우에서만")
    def test_commands_from_powershell(self):
        """On Windows Claude also runs commands in PowerShell, which reads no snapshot, with a cmd in between. Its own helper isn't a command. And when the status line itself is called through a shell, that shell is no command."""
        nap = Path(self.folder.name, "nap.py")
        nap.write_text("import time; time.sleep(60)")
        helper = subprocess.Popen(["powershell", "-NoProfile", "-EncodedCommand", base64.b64encode("Start-Sleep 60".encode("utf-16-le")).decode()])
        job = None
        try:
            time.sleep(4)
            self.assertEqual(self.words(pid=os.getpid())[1], "")
            job = subprocess.Popen(f'cmd /d /s /c "powershell -NoProfile -Command "$__claudeCodeScript = 1; & \'{sys.executable}\' \'{nap}\'; exit""')
            for _ in range(30):                     # PowerShell can be slow to start
                time.sleep(1)
                said = self.words(pid=os.getpid())[1]
                if "nap.py" in said:
                    break
            self.assertRegex(said, r"^nap\.py \d+초$")
        finally:
            for one in filter(None, (helper, job)):
                end(one)

    @unittest.skipUnless(WINDOWS and SHELL and not WINE, "진짜 윈도우에서만")
    def test_powershell_opened_ahead_of_time(self):
        """Claude Code opens these too, and ends them after 15 seconds if they aren't needed. Only /q tells them apart."""
        nap = Path(self.folder.name, "later.py")
        nap.write_text("import time; time.sleep(60)")
        job = subprocess.Popen(f'cmd /q /d /s /c "powershell -NoProfile -Command "$__claudeCodeScript = 1; $null = [Console]::In.ReadLine(); & \'{sys.executable}\' \'{nap}\'; exit""', stdin=subprocess.PIPE)
        try:
            time.sleep(8)
            self.assertEqual(self.words(pid=os.getpid())[1], "")
            job.stdin.write(b"go\r\n")
            job.stdin.flush()
            for _ in range(30):
                time.sleep(1)
                said = self.words(pid=os.getpid())[1]
                if "later.py" in said:
                    break
            self.assertRegex(said, r"^later\.py [0-5]초$")        # Counted from when the work began
        finally:
            end(job)
            job.stdin.close()
        for shell in (["powershell", "-NoProfile", "-Command"], [SHELL, "-c"]):
            env = {k: v for k, v in os.environ.items() if k != "BOWLTOP_LINE_PID"}
            done = subprocess.run([*shell, self.made.as_posix() + " en; exit"], input=b'{"context_window": {"remaining_percentage": 63}}', capture_output=True, env=env, timeout=60)
            self.assertIn(b"63% context left", done.stdout, (shell, done.stderr))
            self.assertNotRegex(re.sub(r"\x1b\[[\d;]*m", "", done.stdout.decode()), r"command|powershell|bash")
            self.assertTrue(Path(self.folder.name, "bowltop", f"bowltop-line-{os.getpid()}").exists(), shell)        # It found its way up to us
            Path(self.folder.name, "bowltop", f"bowltop-line-{os.getpid()}").unlink()

    @unittest.skipUnless(SHELL, "셸이 있어야 한다")
    def test_options_are_not_names(self):
        """python3 -W ignore job.py is job.py, not ignore."""
        room = Path(self.folder.name) / "options"
        (room / "shell-snapshots").mkdir(parents=True)
        (room / "shell-snapshots" / "x.sh").write_text("")
        (room / "job.py").write_text("import time; time.sleep(60)")
        for options in (["-W", "ignore"], ["-X", "dev", "-u"]):
            kid = subprocess.Popen([SHELL, "-c", f"source {shlex.quote(room.as_posix())}/shell-snapshots/x.sh; {shlex.join([sys.executable, *options, str(room / 'job.py')])}; true"], start_new_session=True)
            try:
                time.sleep(3 if WINDOWS else 1)
                self.assertRegex(self.words(pid=os.getpid())[1], r"^job\.py \d초$", options)
            finally:
                end(kid)

    @unittest.skipIf(WINDOWS or not CC, "거의 모든 윈도우에는 컴파일러가 없다")
    def test_rebuilds_only_when_the_source_changed(self):
        """Writes nothing into the install folder, and judges by contents, not file times."""
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home, mock.patch("builtins.print"):
            source, made = Path(home) / "src" / "a.c", Path(home) / "new folder" / "a"
            source.parent.mkdir()
            source.write_text("int main(void) { return 3; }")
            for text, code in ((None, 3), ("int main(void) { return 4; }", 4)):
                if text:
                    source.write_text(text)
                    os.utime(source, (1, 1))
                self.assertTrue(bowltop.build(source, made, CC))
                self.assertEqual(subprocess.run([str(made)]).returncode, code)
            self.assertTrue(bowltop.build(source, made, "없는도구"))              # Doesn't build again if it is the same
            source.write_text("망가짐")
            self.assertFalse(bowltop.build(source, made, CC))
            self.assertEqual((subprocess.run([str(made)]).returncode, [p.name for p in source.parent.iterdir()]), (4, ["a.c"]))

    @unittest.skipIf(WINDOWS or not CC, "거의 모든 윈도우에는 컴파일러가 없다")
    def test_renews_after_an_upgrade(self):
        """The status line aquarium is built again when bowltop itself has changed, but never if it wasn't there, and a failure leaves the old one."""
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home, mock.patch.object(bowltop, "kept", lambda name: Path(home) / name), mock.patch("builtins.print") as said:
            bowltop.renew()
            self.assertEqual(os.listdir(home), [])
            made, mark = Path(home) / "bowltop-line", Path(home) / "bowltop-line.sum"
            made.write_text("old")
            mark.write_text("an older version")
            with mock.patch.object(bowltop, "compiler", lambda: "없는도구"):
                bowltop.renew()
            self.assertEqual(made.read_text(), "old")
            bowltop.renew()
            self.assertNotEqual(made.read_bytes(), b"old")
            self.assertTrue(bowltop.current(HERE / "src" / "line" / "line.c", made))
            self.assertEqual(sorted(os.listdir(home)), ["bowltop-line", "bowltop-line.sum"])
            said.assert_not_called()                                               # It runs behind the aquarium, where a word would spoil the screen

    @unittest.skipUnless(WINDOWS, "윈도우에서만")
    def test_ready_made_on_windows(self):
        """Packages bring it already built. It is copied out, replaced after an upgrade even while it runs, and written into the settings in a form every shell takes."""
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home, mock.patch("builtins.print"), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": home, "CLAUDE_CONFIG_DIR": home, "COPILOT_HOME": home, "QWEN_HOME": home}):
            ready, made, page = Path(home, "given", "bowltop-line.exe"), Path(home, "bowltop", "bowltop-line.exe"), Path(home, "settings.json")
            ready.parent.mkdir()
            shutil.copyfile(self.made, ready)
            with mock.patch.object(bowltop, "liner", return_value=(ready, made)):
                for who in ("claude", "copilot", "qwen"):
                    self.assertEqual(bowltop.line(who, "on"), 0)
                    now = json.loads(page.read_text("utf-8"))
                    command = (now["ui"] if who == "qwen" else now)["statusLine"]["command"]
                    self.assertNotIn('"', command)
                    self.assertNotIn("/" if who != "claude" else "\\", command)
                    shells = [["cmd", "/c"]] if who != "claude" else [[SHELL, "-c"], ["powershell", "-NoProfile", "-Command"]] if SHELL else []
                    for shell in shells:
                        done = subprocess.run([*shell, command], input=b'{"context_window": {"remaining_percentage": 63}}', capture_output=True, timeout=60)
                        self.assertIn(b"63%", done.stdout, (shell, command, done.stderr))
                    self.assertEqual((bowltop.line(who, "off"), json.loads(page.read_text("utf-8"))), (0, {}))
                running = subprocess.Popen([str(made)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
                ready.write_bytes(ready.read_bytes() + b"a newer one")
                bowltop.renew()
                self.assertEqual(made.read_bytes(), ready.read_bytes())
                running.communicate()
                ready.write_bytes(ready.read_bytes() + b"!")
                bowltop.renew()
                self.assertEqual(len(list(made.parent.glob("*.old"))), 1)
                made.unlink()
                bowltop.renew()
                self.assertFalse(made.exists())                 # Never put there unless the user turned it on

    def test_the_old_one_stays_if_the_new_one_cannot_move_in(self):
        """On Windows a virus scanner may still hold the new file."""
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home, mock.patch.object(bowltop, "WINDOWS", True):
            source, made = Path(home, "ready.exe"), Path(home, "bowltop-line.exe")
            source.write_bytes(b"new")
            made.write_bytes(b"old")
            move = Path.replace

            def held(self, to):
                if self.suffix == ".new":
                    raise PermissionError
                return move(self, to)
            with mock.patch.object(Path, "replace", held):
                self.assertFalse(bowltop.build(source, made, "", quiet=True))
            self.assertEqual((made.read_bytes(), sorted(p.name for p in Path(home).iterdir())), (b"old", ["bowltop-line.exe", "ready.exe"]))
            self.assertTrue(bowltop.build(source, made, "", quiet=True))
            self.assertEqual(made.read_bytes(), b"new")

    def test_a_home_with_spaces(self):
        """No way of quoting works in both Git Bash and PowerShell, so the part with spaces is left to ~."""
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(bowltop, "WINDOWS", True):
            home = Path(folder).resolve() / "Hong Gil (dong)"
            made = home / "AppData" / "Local" / "bowltop" / "bowltop-line.exe"
            with mock.patch.object(bowltop.Path, "home", return_value=home):
                self.assertEqual(bowltop.calling("claude", made), "~/AppData/Local/bowltop/bowltop-line.exe")

    def test_line_ends_in_settings_stay(self):
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": home}), mock.patch.object(bowltop, "build", return_value=True), mock.patch("builtins.print"):
            page = Path(home) / "settings.json"
            for text in (b'{\n  "model": "x"\n}\n', b'{\r\n  "model": "x"\r\n}\r\n', b'\xef\xbb\xbf{\r\n  "model": "x"\r\n}\r\n'):
                page.write_bytes(text)
                self.assertEqual((bowltop.line("claude", "on"), bowltop.line("claude", "off"), page.read_bytes()), (0, 0, text))
            page.write_bytes(b"")                       # Empty is as good as none
            self.assertEqual(bowltop.line("claude", "on"), 0)
            self.assertIn("statusLine", json.loads(page.read_text("utf-8")))

    @unittest.skipIf(WINDOWS, "링크를 만들려면 관리자 권한이 있어야 한다")
    def test_settings(self):
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": home}), mock.patch.object(bowltop, "build", return_value=True), mock.patch("builtins.print"):
            page, real = Path(home) / "settings.json", Path(home) / "진짜.json"
            self.assertEqual((bowltop.line("claude", "off"), page.exists()), (0, False))
            self.assertEqual(bowltop.line("claude", "on"), 0)
            self.assertIn("bowltop-line", json.loads(page.read_text())["statusLine"]["command"])
            old = {"model": "x", "hooks": {"가": [1]}, "theme": "dark"}
            page.unlink()
            real.write_text(json.dumps(old))
            real.chmod(0o600)
            page.symlink_to(real)
            self.assertEqual((bowltop.line("claude", "on"), bowltop.line("claude", "on")), (0, 0))
            self.assertEqual((page.is_symlink(), real.stat().st_mode & 0o777), (True, 0o600))
            self.assertEqual({k: v for k, v in json.loads(real.read_text()).items() if k != "statusLine"}, old)
            self.assertEqual((bowltop.line("claude", "off"), json.loads(real.read_text())), (0, old))
            for text in ('{"statusLine": {"type": "command", "command": "내것.sh"}}', "{망가짐", "[]"):       # Someone else's, and unreadable ones, stay as they are
                real.write_text(text)
                self.assertEqual((bowltop.line("claude", "on"), real.read_text()), (1, text))


class HowMuchIsLeft(unittest.TestCase):
    """An AI's remaining context and limits."""

    def record(self, home, name, cwd, *events, source="cli", **meta):
        page = Path(home) / "sessions" / "2026" / "01" / "02" / f"rollout-{name}.jsonl"
        page.parent.mkdir(parents=True, exist_ok=True)
        lines = [{"type": "session_meta", "payload": {"cwd": cwd, "source": source, **meta}}, *({"type": "event_msg", "payload": e} for e in events)]
        page.write_text("".join(json.dumps(x, separators=(",", ":")) + "\n" for x in lines), "utf-8")
        return page

    @staticmethod
    def count(used, limit=11.0, minutes=300, resets=9e9):
        return {"type": "token_count", "info": {"last_token_usage": {"total_tokens": used}, "total_token_usage": {"total_tokens": 9e6}, "model_context_window": 212000},
                "rate_limits": {"primary": {"used_percent": limit, "window_minutes": minutes, "resets_at": resets}, "secondary": None}}

    def test_codex(self):
        from src.usage import Codex, Usage
        now = time.time()
        with tempfile.TemporaryDirectory() as home:
            read = lambda *desks: Codex(Path(home)).read(list(desks), now)
            self.assertEqual(read((1, "/a", now - 9)), {})
            page = self.record(home, "a", "/a", self.count(30000), self.count(112000), {"type": "agent_message", "message": '"token_count" 이라는 말'}, {"type": "token_count", "info": None, "rate_limits": None})
            self.assertEqual(read((1, "/a", now - 9)), {1: Usage(50.0, ((11.0, 300),))})                  # The last numbers. 12000 is what Codex always uses
            self.assertEqual(read((1, "/b", now - 9)), {})                                              # Another folder
            self.assertEqual(read((1, "/a", now + 99)), {})                                             # A session from before it was started
            self.assertEqual(read((1, "/a", now - 9), (2, "/a", now - 5)), {k: Usage(None, ((11.0, 300),)) for k in (1, 2)})       # There is no telling whose context it is
            self.record(home, "b", "/b", self.count(999999, 40.0, 10080, now - 1))
            self.assertEqual(read((1, "/b", now - 9)), {1: Usage(0.0)})                                 # Limits that have already reset are left out
            self.record(home, "c", "/c", self.count(12000), source="vscode")                            # Not started from a terminal
            self.record(home, "d", "/d", self.count(12000), parent_thread_id="x")                       # A sub-worker
            self.assertEqual(read((1, "/c", now - 9), (2, "/d", now - 9)), {})
            for broken in ("", "{", "[]\n", '{"payload": 3}\n', page.read_text("utf-8")[:-40], page.read_text("utf-8").replace("212000", '"많이"').replace("11.0", "null")):
                page.write_text(broken, "utf-8")
                read((1, "/a", now - 9))
            codex = Codex(Path(home))
            page = self.record(home, "a", "/a", self.count(112000))
            codex.read([(1, "/a", now - 9)], now)
            with open(page, "a", encoding="utf-8") as f:                                                # Even if long text fills the end, what was read before isn't forgotten
                f.write(json.dumps({"payload": {"type": "x", "text": "가" * (1 << 18)}}) + "\n")
            self.assertEqual(codex.read([(1, "/a", now - 9)], now)[1].left, 50.0)

    def test_words(self):
        from src.usage import Usage
        self.assertEqual(Usage(63.4, ((12.0, 300), (5.0, 10080), (11.0, 43200), (1.0, 0))).facts(), ["context 63% 남음", "5시간 한도 12% 씀", "주간 한도 5% 씀", "30일 한도 11% 씀", "한도 1% 씀"])
        self.assertEqual(Usage().facts(), [])

    def test_windows_folders_are_the_same_folder(self):
        from src import usage
        with mock.patch.object(usage, "WINDOWS", True):
            self.assertEqual({usage.flat(p) for p in ("C:/Users/me/Proj", r"c:\Users\me\proj", "\\\\?\\C:\\Users\\me\\Proj")}, {"c:/users/me/proj"})
            with tempfile.TemporaryDirectory() as home:                 # two in one folder, written differently
                now = time.time()
                self.record(home, "a", r"C:\Proj", self.count(112000))
                self.assertEqual([u.left for u in usage.Codex(Path(home)).read([(1, "C:/Proj", now - 9), (2, "c:/proj", now - 9)], now).values()], [None, None])

    def test_it_shows(self):
        app = App(DemoSource(), 120, 36, demo=True)
        app.receive(app.source.sample())
        ai = next(p for p in app.everyone() if p.agent)
        app.show(ai)
        text = "\n".join("".join(str(c[0]) for c in row) for row in app.draw().cells)
        self.assertIn("context 63% 남음 · 5시간 한도 38% 씀", text)
        app.query = "ai"
        self.assertRegex(app.why(ai), r"^(일하는|쉬는) 중 · context 63%$")

    @unittest.skipIf(os.name == "nt", "상태 줄 어항은 아직 윈도우에서 안 된다")
    def test_other_status_lines(self):
        from src import app as bowltop
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"COPILOT_HOME": home + "/copilot", "QWEN_HOME": ""}), mock.patch.object(bowltop.Path, "home", return_value=Path(home)), \
                mock.patch.object(bowltop, "build", return_value=True), mock.patch("builtins.print"):
            for who, place in (("agy", ".gemini/antigravity-cli"), ("copilot", "copilot"), ("qwen", ".qwen")):
                page = Path(home, place, "settings.json")
                self.assertEqual((bowltop.line(who, "on"), page.parent.exists()), (1, False))            # Doesn't create folders for tools that aren't in use
                page.parent.mkdir(parents=True)
                page.write_text('{"model": "x"}')
                other = Path(home, who + "-other")               # Doesn't write through a link someone else left there
                other.write_text("그대로")
                page.with_name("settings.json.bowltop").symlink_to(other)
                self.assertEqual(bowltop.line(who, "on"), 0)
                now = json.loads(page.read_text())
                self.assertIn("bowltop-line", (now["ui"] if who == "qwen" else now)["statusLine"]["command"])
                self.assertEqual((other.read_text(), page.is_symlink()), ("그대로", False))
                self.assertEqual((bowltop.line(who, "off"), json.loads(page.read_text())), (0, {"model": "x"}))
            kept = {"ui": {"theme": "x"}}                        # Qwen's other screen settings stay, and so does a status line of the user's own
            page.write_text(json.dumps(kept))
            self.assertEqual((bowltop.line("qwen", "on"), json.loads(page.read_text())["ui"]["theme"]), (0, "x"))
            self.assertEqual((bowltop.line("qwen", "off"), json.loads(page.read_text())), (0, kept))
            for text in ('{"ui": {"statusLine": {"type": "preset"}}}', '{"ui": 3}', "// 메모\n{}"):
                page.write_text(text)
                self.assertEqual((bowltop.line("qwen", "on"), page.read_text()), (1, text))
            if os.getuid() == 0:                                 # Nothing is read-only to root
                return
            page.write_text("{}")
            page.parent.chmod(0o555)                             # Kept in a read-only folder, as Nix does
            try:
                self.assertEqual((bowltop.line("qwen", "on"), page.read_text()), (1, "{}"))
            finally:
                page.parent.chmod(0o755)


class English(unittest.TestCase):
    """Started in English, no Korean remains anywhere."""

    def run_in(self, code: str, *args, **env) -> str:
        done = subprocess.run([sys.executable, *(("-c", code) if code else ()), *args], capture_output=True, env={**{k: v for k, v in os.environ.items() if not k.startswith(("LC_", "LANG", "BOWLTOP"))}, "PYTHONIOENCODING": "utf-8", **env}, cwd=HERE, timeout=300)
        self.assertNotIn(b"Traceback", done.stderr, done.stderr.decode("utf-8", "replace"))
        return (done.stdout + done.stderr).decode("utf-8", "replace")

    def words(self):
        spec = importlib.util.spec_from_file_location("words", HERE / "tools" / "words.py")
        words = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(words)
        return words

    def test_language_files(self):
        """Every text can be looked up, and every language file fits the code."""
        from src.lang import LANGS
        words = self.words()
        texts = words.collect()
        self.assertGreater(len(texts["screen"]), 400)
        self.assertEqual(LANGS, ("en", *sorted(p.stem for p in (CODE / "locales").iterdir())))
        for path in (CODE / "locales").iterdir():
            self.assertEqual(words.wrong(words.read(path), texts), [], path.name)
        self.assertEqual((CODE / "line" / "words.h").read_text("utf-8"), words.table(), "run python3 tools/words.py")
        en, spent = "{caught} killed", "%s done, %s"
        self.assertEqual(words.wrong({"screen": {en: "«{caught}»", "Pick": ""}, "status line": {spent: "«%s» %s"}}, texts), [])
        for bad in ({en: "{cought}"}, {en: "{caught"}, {en: " {caught}"}, {en: "{caught} "}, {en: "{caught}\n"}, {"gone": "x"}):
            self.assertEqual(len(words.wrong({"screen": bad}, texts)), 1, bad)
        for bad in ({"status line": {spent: "%s"}}, {"menu bar": {"Quit": "%s"}}, {"scren": {}}):
            self.assertEqual(len(words.wrong(bad, texts)), 1, bad)

    def test_another_language(self):
        """A made-up one goes through every screen. What isn't translated yet is in English."""
        words = self.words()
        with tempfile.TemporaryDirectory() as home:
            shutil.copytree(CODE, Path(home, "src"), ignore=shutil.ignore_patterns("__pycache__"))
            texts, path = words.collect(Path(home, "src")), Path(home, "src", "locales", "xx.json")
            made = {en: re.sub(r"\S(?:.*\S)?", lambda m: f"«{m[0]}»", en) for en in texts["screen"]}
            made["orphan"], made["why is it slow?"] = "verwaist", ""
            words.write(path, {"screen": made, "search": {"port": "hafen"}}, texts)
            book = words.read(path)
            self.assertEqual((book["screen"], book["search"]["port"], words.wrong(book, texts)), (made, "hafen", []))
            with mock.patch.dict(globals(), HERE=Path(home)):
                text = self.run_in(self.SCREENS.replace("(44, 14)", "(60, 16)"), BOWLTOP_LANG="xx-YY.UTF-8")
                found = self.run_in("from src.app import App, DemoSource\napp = App(DemoSource(), 110, 32, demo=True, seed=3)\napp.receive(app.source.sample())\nfor q in ('verwaist', '«server»', 'orphan'):\n app.query = q\n print(len(app.matches()))", BOWLTOP_LANG="xx")
        self.assertIn("«Don't kill»", text)
        self.assertIn("why is it slow?", text)
        self.assertNotIn("«why is it slow?»", text)
        self.assertEqual([line for line in text.splitlines() if re.search("[가-힣ㄱ-ㅎ]", line)], [])
        orphans, servers, same = map(int, found.split())
        self.assertTrue(orphans and servers and orphans == same, found)

    def test_a_broken_language_file(self):
        """English is shown instead, and one saved by Notepad works."""
        from src import lang
        with tempfile.TemporaryDirectory() as home, mock.patch("src.lang.LOCALES", Path(home)):
            for text, want in (("", {}), ('{"screen": {"a', {}), ("[]", {}), ('{"screen": []}', {}), ('\ufeff{"screen": {"a": "b"}}', {"screen": {"a": "b"}}), (None, {})):
                Path(home, "xx.json").write_text(text, "utf-8") if text is not None else Path(home, "xx.json").unlink()
                self.assertEqual(lang.book.__wrapped__("xx"), want, text)

    def test_which_language(self):
        from src.lang import asked, choose, system
        with mock.patch("src.lang.LANGS", ("ko", "en", "pt", "pt_br", "zh_tw")):
            self.assertEqual([choose(x) for x in ("ko_KR.UTF-8", "ko", "kok-IN", "pt-BR", "pt_PT@euro", "zh_TW.Big5", "zh-CN", "C", "", "fr")], ["ko", "ko", "en", "pt_br", "pt", "zh_tw", "en", "en", "en", "en"])
        self.assertEqual([asked(a.split(), e) for a, e in (("--lang en", {}), ("--demo --lang=ko", {"BOWLTOP_LANG": "en"}), ("--demo", {"BOWLTOP_LANG": "en"}), ("--lang", {}))], ["en", "ko", "en", ""])
        self.assertEqual(system({"LC_ALL": "ko_KR.UTF-8", "LANG": "en_US.UTF-8"}), "ko_KR.UTF-8")
        with mock.patch("src.lang.MAC", False), mock.patch("src.lang.WINDOWS", False):
            self.assertEqual([system(e) for e in ({"LANG": "ko_KR.UTF-8"}, {"LC_MESSAGES": "en_US.UTF-8", "LANG": "ko_KR.UTF-8"}, {"LC_ALL": "C", "LANG": "ko_KR"}, {})], ["ko_KR.UTF-8", "en_US.UTF-8", "ko_KR", "en"])
        with mock.patch("src.lang.MAC", True), mock.patch("src.lang.WINDOWS", False), mock.patch("src.lang.subprocess.run") as run:       # Korean if the system is Korean, even when LANG is en_US
            for said, want in (('(\n    "ko-KR",\n    "en-KR"\n)\n', "ko-KR"), ('(\n    en\n)\n', "en"), ("", "en_US.UTF-8")):
                run.return_value.stdout = said
                self.assertEqual(system({"LANG": "en_US.UTF-8"}), want)

    def test_finds_while_typing(self):
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        app.receive(app.source.sample())
        app.key("/")
        for typed in ("orph", "orphan", "고아"):
            self.assertEqual({p.trouble for p in app.search(typed)}, {"고아"}, typed)

    SCREENS = """
import sys, time
from src import procs
from dataclasses import replace
from src.app import App
from src.procs import DemoSource
from src.only import parse
from src.tape import Tape
def look(app, what):
    text = "\\n".join("".join(c for c, _ in row) for row in app.draw().cells)
    print("##", what, "\\n" + text)
past = Tape.rehearse                                             # Making up the past is slow, and most screens don't show it
Tape.rehearse = lambda *a: None
for cols, rows in ((80, 24), (130, 40), (44, 14)):
    for demo in (True, False):
        for keys in ("", "tab", "tab x", "tab f", "tab t", "tab b", "tab s", "tab c", "tab p", "tab o", "x", "x space enter", "x a enter", "x a enter y", "w", "?", "d", "/", "/ b u s y", "/ d i s k", "/ m e m o r y", "/ z q z q", "o", "o z q z", "o z q z enter", "r", "r left left", "-", "- - - -", "+ + + + +", "space", "g"):
            app = App(DemoSource(), cols, rows, demo=demo, seed=3)
            app.receive(app.source.sample())
            if keys[:1] in ("", "r"):
                past(app.tape, app.world.sample, time.time())
            for _ in range(12):
                app.tick(0.1)
            app.receive(app.source.sample())
            for key in keys.split():
                app.key({"space": " "}.get(key, key))
                app.asked_at -= 1
                look(app, keys)
                app.message_until = 0
            look(app, keys)
app = App(DemoSource(), 160, 40, demo=True, seed=3)
app.receive(app.source.sample())
for p in app.everyone():
    app.show(p)
    look(app, p.name)
    print(app.source.protected(p, app.everyone()), app.warning([p]))
"""

    def test_every_screen(self):
        text = self.run_in(self.SCREENS, BOWLTOP_LANG="en")
        self.assertIn("Don't kill", text)
        self.assertIn("Family tree", text)
        self.assertEqual([line for line in text.splitlines() if re.search("[가-힣ㄱ-ㅎ]", line)], [])

    def test_words_only(self):
        for args in (["--help"], ["--why", "--demo"], ["--photo", "--demo"], []):
            self.assertNotRegex(self.run_in("", str(HERE / "bowltop.py"), "--lang", "en", *args), "[가-힣]", args)
        code = """
from dataclasses import replace
from src.procs import LOOPING, DemoSource, Sample
from src import why
s = DemoSource().sample()
ps = [replace(p, net=(3e6, 0), disk=(9e8, 9e8), gpu=50.0) for p in s.procs]
for cores in (1, 400):
    for tight in (0, 1, 2):
        for r in why.reasons(Sample(ps, 1, 2, 0.97, tight, 2, True, (("web", LOOPING),)), {ps[0].school: 900}, cores, {p.key: 900 for p in ps}):
            print(r.what, r.tip)
print(*why.CHORES.values())
"""
        text = self.run_in(code, BOWLTOP_LANG="en")
        self.assertIn("docker logs web", text)
        self.assertNotRegex(text, "[가-힣]")

    def test_korean_lives_in_its_file(self):
        """The code holds no Korean to show, and nothing is missing from the file that does."""
        import ast
        words = self.words()
        book = words.read(CODE / "locales" / "ko.json")
        self.assertEqual([key for part, keys in words.collect().items() for key in keys if not book[part].get(key)], [])
        hangul = "[\uac00-\ud7a3]"                              # Whole letters. Single ones are the keys of the Korean keyboard
        for path in sorted(CODE.glob("*.py")):
            self.assertEqual([n.value for n in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(n, ast.Constant) and re.search(hangul, str(n.value))], [], path.name)
        for name in words.NATIVE.values():
            self.assertEqual(re.findall(hangul, (CODE / name).read_text("utf-8")), [], name)


@unittest.skipUnless(WINDOWS, "윈도우에서만")
class Windows(unittest.TestCase):
    """Reading and killing with system functions. Only on ones started here."""

    def setUp(self):
        self.src = RealSource()
        self.src.me = -1                                        # So ones started by this test show up too
        place = tempfile.TemporaryDirectory(prefix="work dir ")
        self.addCleanup(place.cleanup)
        self.place = Path(place.name).resolve()

    def start(self, name, code):
        (self.place / name).write_text("import sys\nprint(1, flush=True)\n" + code, "utf-8")
        child = subprocess.Popen([sys.executable, str(self.place / name)], cwd=self.place, stdout=subprocess.PIPE)
        self.addCleanup(child.communicate)
        self.addCleanup(child.kill)
        child.stdout.readline()
        return child

    def find(self, child):
        return next((p for p in self.src.sample().procs if p.pid == child.pid), None)

    def test_reads(self):
        server = self.start("내 서버.py", "import http.server\nh = http.server.HTTPServer(('127.0.0.1', 0), None)\nprint(h.server_port, flush=True)\nh.serve_forever()\n")
        port = int(server.stdout.readline())
        p = self.find(server)
        self.assertEqual((p.title, p.ports, p.uid, p.system, p.stopped, p.slow), ("내 서버.py", (port,), self.src.uid, False, False, False))
        self.assertIn(str(self.place / "내 서버.py"), p.args)
        self.assertEqual(Path(self.src.folder(p)), self.place)
        self.assertLess(abs(p.start - time.time()), 30)
        self.assertGreater(p.rss, 1000)
        sample = self.src.sample()
        self.assertTrue(0 < sample.mem_used < sample.mem_total)
        self.assertTrue(any(q.system for q in sample.procs))
        for q in sample.procs:                                  # No system process can be killed
            if q.system or q.uid != self.src.uid:
                self.assertIsNotNone(self.src.protected(q, sample.procs), q)

    def test_freezes_slows_and_kills(self):
        busy = self.start("busy.py", "while True: pass\n")
        self.find(busy)
        time.sleep(1)
        p = self.find(busy)
        self.assertGreater(p.cpu, 50)
        self.assertIsNone(self.src.slow(p, True))
        self.assertTrue(self.find(busy).slow)
        self.assertIsNone(self.src.slow(p, False))
        self.assertFalse(self.find(busy).slow)
        self.assertIsNone(self.src.freeze(p, True))
        self.find(busy)
        time.sleep(1)
        still = self.find(busy)
        self.assertTrue(still.stopped)
        self.assertLess(still.cpu, 10)
        self.assertIsNone(self.src.freeze(p, False))
        time.sleep(1)
        self.assertGreater(self.find(busy).cpu, 30)
        impostor = replace(p, start=p.start - 50)
        self.assertEqual(self.src.kill(impostor, False), "이미 사라졌어요")
        self.assertIsNone(self.src.kill(p, False))
        self.assertEqual(busy.wait(10), 1)

    def test_closing_the_window_puts_things_back(self):
        """Windows ends us as soon as the handler returns, so what was paused has to go on before that."""
        done = self.place / "done"
        code = ("import ctypes, sys, time; from pathlib import Path; from src.term import guard\n"
                f"guard(lambda *_: None, lambda: (time.sleep(0.5), Path({str(done)!r}).write_text('ok')))\n"
                "k, u = ctypes.WinDLL('kernel32'), ctypes.WinDLL('user32')\nk.GetConsoleWindow.restype = ctypes.c_void_p\n"
                "u.PostMessageW(ctypes.c_void_p(k.GetConsoleWindow()), 0x10, 0, 0)\ntime.sleep(20)\nPath(sys.argv[1]).write_text('still here')\n")
        hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
        child = subprocess.Popen([sys.executable, "-c", code, str(self.place / "late")], cwd=HERE, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden)
        self.addCleanup(child.kill)
        child.wait(15)
        self.assertTrue(done.exists())
        self.assertFalse((self.place / "late").exists())

    def test_network(self):
        """TCP that stays inside this computer is counted too, so nothing has to leave it."""
        self.src.watch_net()
        if not self.src.metered:
            self.skipTest("이 윈도우는 인터넷 사용을 안 알려 준다")
        code = "import socket, sys, time\ns = socket.create_connection(('127.0.0.1', int(sys.argv[1])))\nsys.stdin.readline()\ns.sendall(bytes(3_000_000))\nprint(1, flush=True)\ntime.sleep(60)"
        with socket.create_server(("127.0.0.1", 0)) as door:
            child = subprocess.Popen([sys.executable, "-c", code, str(door.getsockname()[1])], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.addCleanup(child.communicate)
            self.addCleanup(child.kill)
            end, _ = door.accept()
            self.addCleanup(end.close)
            self.src.sample()
            child.stdin.write(b"\n")
            child.stdin.flush()
            left = 3_000_000
            while left:
                left -= len(end.recv(65536))
            child.stdout.readline()
            time.sleep(1)
            down, up = next(p.net for p in self.src.sample().procs if p.pid == child.pid)
            self.assertTrue(3e5 < up < 3.3e6 and down < up / 10, (down, up))

    def test_asking_docker(self):
        """Through a named pipe. A Docker that is starting takes the call and says nothing."""
        from multiprocessing.connection import Listener
        said = b'[{"Names": ["/web"], "State": "running"}, {"Names": ["/db"], "State": "paused"}]'
        good = [b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(said) + said[:20], said[20:]]
        place, heard = rf"\\.\pipe\bowltop-test-{os.getpid()}", []
        quiet = threading.Event()

        def serve(server, answers) -> None:
            for answer in answers:
                with server.accept() as conn:
                    heard.append(conn.recv_bytes().split(b"\r\n")[0])
                    if answer is None:
                        quiet.wait(20)
                    for part in answer or ():
                        conn.send_bytes(part)
        with mock.patch.dict(os.environ, {"DOCKER_HOST": "npipe://" + place.replace("\\", "/")}):
            self.assertEqual(procs.docks(), [place])
            self.assertEqual(procs.read_boxes(), ())                            # No Docker
            with Listener(place) as server:
                thread = threading.Thread(target=serve, args=(server, [good, [b"nonsense"], [], None]), daemon=True)
                thread.start()
                self.assertEqual(procs.read_boxes(), (("db", procs.PAUSED), ("web", "")))
                self.assertEqual([procs.read_boxes(), procs.read_boxes()], [(), ()])
                start = time.monotonic()
                self.assertEqual(procs.read_boxes(), ())
                self.assertTrue(1 < time.monotonic() - start < 6)
                quiet.set()
                thread.join(5)
        self.assertEqual(set(heard), {b"GET /containers/json HTTP/1.1"})
        self.assertTrue(procs.is_whale("com.docker.backend"))
        with mock.patch.dict(os.environ, {"DOCKER_HOST": "tcp://10.0.0.1:2375"}):
            self.assertEqual(procs.docks(), [])

    def test_chip_and_sound_fail_quietly(self):
        """A server has neither. Then nothing is shown, and it is asked again only a minute later."""
        self.src.sample()
        self.src.senses_at = 0
        self.src.sample()
        self.assertEqual(set(self.src.senses) | set(self.src.numb), {"chip", "ears"})
        broken = mock.Mock(side_effect=[OSError, mock.Mock(read=lambda: {7: 1.0})])
        self.assertEqual([self.src._sense("x", broken, {}) for _ in range(3)], [{}] * 3)
        self.assertEqual(broken.call_count, 1)
        self.src.numb["x"] = 0
        self.assertEqual(self.src._sense("x", broken, {}), {7: 1.0})
        del self.src.senses["x"]
        self.assertTrue(all(0 <= share <= 100 for share in self.src.gpu.values()))
        self.assertTrue(all(set(holds) <= {MIC, SOUND} for holds in self.src.holds.values()))
        self.src.close()
        self.assertEqual(self.src.senses, {})

    def test_console_tells_how_wide_letters_are(self):
        done = self.place / "wide"
        code = ("import sys; from pathlib import Path; from src.term import Console, prepare; from src.draw import STAND_IN\nprepare()\nc = Console()\nc.borrow()\n"
                f"Path({str(done)!r}).write_text(ascii((c.too_wide('a가'), len(c.wide))))\n")
        hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
        child = subprocess.Popen([sys.executable, "-c", code], cwd=HERE, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden)
        self.addCleanup(child.kill)
        child.wait(15)
        self.assertRegex(done.read_text(), r"^\(frozenset\(\{'\\uac00'\}\), \d+\)$")

    def test_notification_says_what_ended(self):
        """Everything but showing it. Putting in the title used to lose the place for the text."""
        from src.term import TOAST
        look = TOAST.rpartition("\n")[0] + "\n$x.GetXml()"
        said = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", look], capture_output=True, text=True, timeout=60, env={**os.environ, "BOWLTOP_TITLE": "bowltop", "BOWLTOP_TEXT": "job.py ended"})
        self.assertRegex(said.stdout, r"(?s)>bowltop</text>.*>job\.py ended</text>", said.stderr)

    def test_a_new_window_sees_what_was_left_paused(self):
        """What to do is told as words, since no command undoes all of it. Another bowltop has to recognize them."""
        busy = self.start("busy.py", "while True: pass\n")
        p = self.find(busy)
        self.assertFalse(self.src.faces[p.key][2])
        self.assertIsNone(self.src.slow(p, True))
        self.assertIsNone(self.src.freeze(p, True))
        other = RealSource()
        other.me = -1
        other.sample()
        time.sleep(1)
        seen = next(q for q in other.sample().procs if q.pid == busy.pid)
        self.assertEqual((seen.stopped, seen.slow), (True, True))
        self.assertIn(f"{busy.pid}", self.src.undo(p, "slow"))
        self.assertIsNone(other.freeze(seen, False))
        self.assertIsNone(other.slow(seen, False))

    def test_orphans(self):
        """Only a script whose parent ended first is an orphan. This test isn't."""
        middle = subprocess.run([sys.executable, "-c", "import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid)"], stdout=subprocess.PIPE, text=True)
        pid = int(middle.stdout)
        self.addCleanup(lambda: subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True))
        seen = {p.pid: p.trouble for p in self.src.sample().procs}
        self.assertEqual((seen[pid], seen[os.getpid()]), ("고아", ""))

    def test_words(self):
        from src import windows
        self.assertEqual(windows.split(r'"C:\Program Files\node.exe" "D:\내 폴더\a.js" --port=3000'), ["C:/Program Files/node.exe", "D:/내 폴더/a.js", "--port=3000"])
        self.assertEqual(self.src.recipe("C:/it's", '"a b.exe" 1'), "cd 'C:\\it''s'; & \"a b.exe\" 1")
        said = lambda args: self.src.command(replace(proc(5, "x"), args=args))
        self.assertEqual(said('"C:/Program Files (x86)/a.exe" -v'), '"C:/Program Files (x86)/a.exe" -v')
        self.assertEqual([said(a) for a in ("a.exe x; calc", 'a.exe "$(calc)"', 'a.exe \u201c" ; calc ; "\u201d', 'a.exe "x', "a.exe \u2019x")], [""] * 5)
        self.assertEqual(self.src.recipe("C:/a\u2019; calc; #", "a.exe"), "cd 'C:\\a\u2019\u2019; calc; #'; a.exe")
        bare = lambda args: self.src.command(replace(proc(5, "x", path="C:/Program Files (x86)/a.exe"), args=args))
        self.assertEqual([bare(""), bare("C:\\Program Files (x86)\\a.exe -v")], ['"C:\\Program Files (x86)\\a.exe"', '"C:\\Program Files (x86)\\a.exe" -v'])


@unittest.skipUnless(sys.platform.startswith("linux"), "리눅스에서만")
class Linux(unittest.TestCase):
    """Reading /proc."""

    def test_lines(self):
        from src import linux
        self.assertEqual(linux.parse_stat(b"7 (a) b (c)) S 1 7 7 0 -1 4194304\n"), ("a) b (c)", [b"S", b"1", b"7", b"7", b"0", b"-1", b"4194304"]))
        self.assertEqual([linux.call(*a) for a in (("node", "/usr/bin/node"), ("a-very-long-nam", "/opt/a-very-long-name"), ("ls", "/bin/busybox"), ("claude", "/home/me/versions/2.0.1"), ("sshd", ""))],
                         [("node",) * 2, ("a-very-long-name",) * 2, ("ls",) * 2, ("claude",) * 2, ("sshd",) * 2])
        table = ("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
                 "   0: 0100007F:0BB8 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 111 1\n"
                 "   1: 0100007F:0BB9 0100007F:0BB8 01 00000000:00000000 00:00000000 00000000  1000        0 222 1\n"
                 "   2: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 333 1\n")
        self.assertEqual((linux.parse_listen(table, 1000), linux.parse_listen(table, 0)), ({"111": 3000}, {"111": 3000, "333": 22}))
        user = "/user.slice/user-1000.slice/user@1000.service/app.slice/"
        self.assertEqual([linux.cared(user + unit, 50) for unit in ("syncthing.service", "app-gnome-firefox-50.scope", "app-gnome-firefox-49.scope", "vte-spawn-aa.scope", "snap.code.code-1.scope")], [True, True, False, False, True])
        self.assertFalse(linux.cared("/user.slice/user-1000.slice/session-2.scope", 50))
        strain = "some avg10={} avg60=0.00 avg300=0.00 total=0\nfull avg10={} avg60=0.00 avg300=0.00 total=0\n"
        self.assertEqual([linux.parse_strain(strain.format(*a)) for a in ((0, 0), (12.5, 3), (40, 22.1))] + [linux.parse_strain("")], [0, 1, 2, 0])

    def test_network(self):
        """Counts what one connection carries, and only what leaves this computer."""
        from src import linux
        try:
            linux.flows(os.getuid())
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 9))                              # Sends nothing. Only finds our own address
                home = s.getsockname()[0]
        except OSError:
            self.skipTest("연결을 물어볼 수 없는 곳이다")
        code = ("import socket, sys, time\ns = socket.create_connection((sys.argv[1], int(sys.argv[2])))\nprint(1, flush=True)\nsys.stdin.readline()\n"
                "s.sendall(bytes(3_000_000))\nprint(1, flush=True)\ntime.sleep(60)")
        for place, seen in ((home, True), ("127.0.0.1", False)):
            if place.startswith("127.") and seen:
                continue
            src = RealSource()
            src.me = 0
            src.watch_net()
            with socket.create_server((place, 0)) as door:
                child = subprocess.Popen([sys.executable, "-c", code, place, str(door.getsockname()[1])], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                self.addCleanup(child.communicate)
                self.addCleanup(child.kill)
                end, _ = door.accept()
                self.addCleanup(end.close)
                child.stdout.readline()
                src.sample()
                child.stdin.write(b"\n")
                child.stdin.flush()
                left = 3_000_000
                while left:
                    left -= len(end.recv(65536))
                child.stdout.readline()
                time.sleep(1.2)
                down, up = next(p.net for p in src.sample().procs if p.pid == child.pid)
                self.assertTrue(5e5 < up < 3.1e6 and down < 1000 if seen else up == down == 0, (place, down, up))
                time.sleep(1.1)
                self.assertEqual(next(p.net for p in src.sample().procs if p.pid == child.pid), (0.0, 0.0))

    def test_udp_helper_talks(self):
        """One that answers, one without the permission, and one that says nothing."""
        from src import linux
        with tempfile.TemporaryDirectory() as room, mock.patch.dict(os.environ, {"XDG_DATA_HOME": room}):
            self.assertEqual(linux.Udp().ask(), {})                             # Not turned on
            fake = Path(room) / "bowltop" / "bowltop-udp"
            fake.parent.mkdir()
            for body, first in (("while read x; do echo '53 0 100'; echo '443 5000 200'; echo .; done", {53, 443}), ("exit 77", set()), ("exec sleep 30", set())):
                fake.write_text(f"#!/bin/sh\n{body}\n")
                fake.chmod(0o755)
                helper = linux.Udp()
                helper.at -= 10
                said = helper.ask()
                self.assertEqual(set(said), first, body)
                if first:
                    self.assertTrue(400 < said[443][0] < 501, said)
                    self.assertEqual(set(helper.ask()), first)
                self.assertEqual(bool(helper.job), bool(first))
                helper.close()

    @unittest.skipUnless(CC and hasattr(os, "getuid") and os.getuid() == 0, "관리자이고 C 컴파일러가 있어야 한다")
    def test_udp(self):
        """Really counts. The packets go to an address set aside for examples, where nobody listens."""
        with tempfile.TemporaryDirectory() as room, mock.patch.dict(os.environ, {"XDG_DATA_HOME": room}), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            made = Path(room) / "bowltop" / "bowltop-udp"
            made.parent.mkdir()
            subprocess.run([CC, "-O2", "-Wall", "-Wextra", "-Werror", str(HERE / "src" / "line" / "udp.c"), "-o", str(made)], check=True)
            try:
                s.connect(("192.0.2.1", 9))
            except OSError:
                self.skipTest("인터넷이 없다")
            if subprocess.run([str(made)], stdin=subprocess.DEVNULL, capture_output=True).returncode:
                self.skipTest("패킷을 볼 수 없는 곳이다")
            src = RealSource()
            src.me = 0
            src.watch_net()
            self.addCleanup(src.close)
            src.sample()
            for _ in range(200):
                s.send(bytes(1000))
            time.sleep(1.2)
            up = next(p.net for p in src.sample().procs if p.pid == os.getpid())[1]
            self.assertTrue(80_000 < up < 206_000, up)

    def test_sound(self):
        from src import linux
        text = """Sink Input #67
\tDriver: PipeWire
\tSink: 55
\tCorked: {}
\tMute: {}
\tProperties:
\t\tapplication.name = "Firefox"
\t\tapplication.process.id = "{}"
\t\tapplication.process.binary = "firefox"
"""
        self.assertEqual(linux.parse_streams(text.format("no", "no", 41) + "\n" + text.format("yes", "no", 42) + "\n" + text.format("no", "yes", 43)), [(41, "firefox", "")])
        self.assertEqual(linux.parse_streams(""), [])
        self.assertEqual(linux.parse_streams("Source Output #3\n\tSource: 7\n\tCorked: no\n\tProperties:\n\t\tapplication.process.id = \"9\"\n"), [(9, "", "7")])
        crowd = [proc(41, "firefox", path="/usr/lib/firefox/firefox"), proc(44, "firefox", start=500.0, path="/app/lib/firefox/firefox"), proc(2, "bwrap", path="/usr/bin/bwrap")]
        self.assertEqual([linux.speaker(*a, crowd) for a in ((41, "firefox"), (2, "firefox"), (2, "spotify"), (2, ""), (99, ""))], [41, 44, 0, 2, 0])        # 2 is only its number inside the sandbox

    def test_who_keeps_it_awake(self):
        from src import linux
        rows = [["sleep:idle", "backup", "Backing up", "block", 1000, 10], ["idle", "mpv", "Playing", "block-weak", 1000, 11], ["sleep", "NetworkManager", "Turns off", "delay", 0, 12], ["sleep", "mine", "Saves", "delay", 1000, 13],
                ["handle-lid-switch", "gsd-power", "Lid", "block", 1000, 14], ["sleep", "root's", "", "block", 0, 15]]
        self.assertEqual(linux.parse_awake(json.dumps({"type": "a(ssssuu)", "data": [rows]}), 1000), {10, 11})
        self.assertEqual(linux.parse_awake('{"type":"a(ssssuu)","data":[[]]}', 1000), set())

    def test_graphics_chip(self):
        """AMD and Intel tell through fdinfo. No machine with such a chip was at hand, so the files are made up from the kernel's documents."""
        from src import linux
        old = "drm-driver:\tamdgpu\ndrm-pdev:\t0000:03:00.0\ndrm-client-id:\t7\ndrm-engine-gfx:\t{} ns\ndrm-engine-dec:\t{} ns\n"
        new = "drm-driver:\txe\ndrm-pdev:\t0000:00:02.0\ndrm-client-id:\t9\ndrm-cycles-vcs:\t{}\ndrm-total-cycles-vcs:\t{}\ndrm-engine-capacity-vcs:\t2\n"
        self.assertEqual(linux.parse_drm(old.format(5, 6)), ("0000:03:00.0 7", {"gfx": (5, 0), "dec": (6, 0)}))
        self.assertEqual(linux.parse_drm(new.format(50, 100)), ("0000:00:02.0 9", {"vcs": (25, 100)}))
        self.assertEqual(linux.parse_drm("pos:\t0\nflags:\t02\n"), (" ", {}))
        src = RealSource()
        crowd = [proc(41, "game"), proc(42, "video"), proc(43, "idle")]
        busy = {41: old.format(0, 0), 42: new.format(0, 0), 43: old.format(9, 9)}
        clock = 100.0
        with mock.patch("src.linux.glob.glob", return_value=["/dev/dri/renderD128"]), mock.patch("src.linux.os.listdir", return_value=["3", "4", "5"]), \
                mock.patch("src.linux.os.readlink", side_effect=lambda at: "/dev/null" if at.endswith("/5") else "/dev/dri/renderD128"), \
                mock.patch("src.linux.slurp", side_effect=lambda at: busy[int(at.split("/")[2])].encode()), mock.patch("src.linux.time.monotonic", side_effect=lambda: clock):
            src._read_gpu(crowd)
            self.assertEqual(set(src.gpu.values()), {0.0})
            clock += 5
            busy[41], busy[42] = old.format(2_500_000_000, 1_000_000_000), new.format(800, 1000)
            src._read_gpu(crowd)
            self.assertEqual({pid: round(share, 3) for pid, share in src.gpu.items()}, {41: 50.0, 42: 40.0, 43: 0.0})          # Open twice, but counted once
            clock += 5
            busy[41] = old.format(1, 1)                                         # Going back is not work
            src._read_gpu(crowd)
            self.assertEqual(src.gpu[41], 0.0)

    def test_nvidia(self):
        from src import linux
        said = "# gpu         pid   type     sm    mem    enc    dec    jpg    ofa    command \n# Idx           #    C/G      %      %      %      %      %      %    name \n" \
               "    0       1234     G     37      3      -      -      -      -    my game     \n    1       1234     C     20      0      -      -      -      -    my game     \n    0         77   C+G      -      -      -      -      -      -    idle        \n"
        self.assertEqual(linux.parse_pmon(said), {1234: 57.0})
        self.assertEqual(linux.parse_pmon("# gpu        pid  type    sm   mem   enc   dec   command\n# Idx          #   C/G     %     %     %     %   name\n    0          -     -     -     -     -     -   -              \n"), {})
        self.assertEqual(linux.parse_pmon("Not supported on the device(s)"), {})
        with tempfile.TemporaryDirectory() as room:
            fake = Path(room) / "nvidia-smi"
            fake.write_text(f"#!/bin/sh\necho >> {room}/asked\ncat <<'E'\n{said}E\n")
            fake.chmod(0o755)
            src = RealSource()
            with mock.patch.dict(os.environ, {"PATH": f"{room}:{os.environ['PATH']}"}):
                src._ask_nvidia(False)
                self.assertIsNone(src.smi)                                      # Nothing has the chip open, so it may be asleep
                with mock.patch("src.linux.dozing", return_value=True):
                    src._ask_nvidia(True)
                    self.assertIsNone(src.smi)
                src._ask_nvidia(True)
                src.smi.wait(10)
                src._ask_nvidia(True)
                self.assertEqual(src.smi_said, {1234: 57.0})
                src.close()
                fake.write_text("#!/bin/sh\necho 'not supported'\nexit 3\n")
                src._ask_nvidia(True)
                src.smi.wait(10)
                src._ask_nvidia(True)
                self.assertEqual((src.smi, src.smi_said), (None, {}))           # Not asked again for a while

    def test_busy_now_not_since_birth(self):
        """How much it uses now, not the average since birth as ps gives."""
        src, code = RealSource(), "import sys, time; t = time.time()\nwhile time.time() < t + 1.5: pass\nprint(1, flush=True); time.sleep(60)"
        src.me = 0
        child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        try:
            src.sample()
            time.sleep(1)
            self.assertGreater(next(p.cpu for p in src.sample().procs if p.pid == child.pid), 60)
            child.stdout.readline()
            src.sample()
            time.sleep(0.6)
            now = next(p for p in src.sample().procs if p.pid == child.pid)
            self.assertLess(now.cpu, 10)
            self.assertGreater(now.used, 1)
        finally:
            child.kill()
            child.communicate()

    def test_slow(self):
        src = RealSource()
        src.me = 0
        child = subprocess.Popen([sys.executable, "-c", "import threading, time; threading.Thread(target=time.sleep, args=(60,), daemon=True).start(); print(1, flush=True); time.sleep(60)"], stdout=subprocess.PIPE)
        try:
            child.stdout.readline()
            find = lambda: next(p for p in src.sample().procs if p.pid == child.pid)
            p = find()
            self.assertFalse(p.slow)
            self.assertIsNone(src.slow(p, True))
            self.assertTrue(find().slow)
            self.assertEqual({os.getpriority(os.PRIO_PROCESS, int(t)) for t in os.listdir(f"/proc/{child.pid}/task")}, {19})       # All threads included
            back = src.slow(p, False)
            if src.sticky(p):
                self.assertIn(f"sudo renice -n 0 -p $(ls /proc/{child.pid}/task)", back)
            else:
                self.assertEqual((back, find().slow), (None, False))
        finally:
            child.kill()
            child.communicate()

    def test_slow_goes_back_to_its_own_nice(self):
        src = RealSource()
        src.me = 0
        child = subprocess.Popen(["nice", "-n", "5", sys.executable, "-c", "print(1, flush=True); import time; time.sleep(60)"], stdout=subprocess.PIPE)
        try:
            child.stdout.readline()
            find = lambda: next(p for p in src.sample().procs if p.pid == child.pid)
            p = find()
            self.assertIsNone(src.slow(p, True))
            self.assertEqual(os.getpriority(os.PRIO_PROCESS, child.pid), 19)
            back = src.slow(p, False)
            if src.sticky(p):
                self.assertIn(f"sudo renice -n 5 -p $(ls /proc/{child.pid}/task)", back)
            else:
                self.assertEqual((back, os.getpriority(os.PRIO_PROCESS, child.pid), src.nices), (None, 5, {}))
        finally:
            child.kill()
            child.communicate()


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


class Rewind(unittest.TestCase):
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


class JustThese(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
