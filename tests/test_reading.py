"""Reading processes, and what is left of an AI's context and limits"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.common import WINDOWS, proc
from src.app import App
from src.mac import parse_ports, parse_ps
from src.procs import DemoSource, Proc, RealSource, choose, mark_orphans, names, task_of

if not WINDOWS:
    pass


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
        copied = [one(41, 90, name="xclip"), one(42, 90, name="wl-copy"), one(43, 90, name="clip.py")]         # Killing what holds the clipboard loses what was copied
        self.assertEqual({p.pid for p in mark_orphans(copied, set(), 501) if p.orphan}, {43})
        self.assertFalse(any(p.orphan for p in mark_orphans(procs, None, 501)))

    def test_task(self):
        for name, args, want in (
                ("python3", "/usr/bin/python3 -u /a/b/train.py --lr 3", "train.py"), ("python3.14", "python3.14 -m http.server 80", "http.server"),
                ("Python", "Python -c import_this", ""), ("node", "node /x/vite/bin/vite.js", "vite.js"), ("node", "node /srv/shop/index.js", "shop/index.js"),
                ("java", "java -Xmx2g -jar /opt/minecraft.jar nogui", "minecraft.jar"), ("npm", "npm run dev", "npm run dev"),
                ("node", "npm run dev", "npm run dev"), ("node", ["npm run dev --port 3000"], "npm run dev"), ("node", ["npm run dev", "", ""], "npm run dev"), ("node", "npm exec vite", "npm exec vite"),
                ("node", ["C:\\Program Files\\nodejs\\node.exe", "C:\\Program Files\\nodejs\\node_modules\\npm\\bin\\npm-cli.js", "run", "dev"], "npm run dev"),
                ("node", "node /usr/bin/npm ci", "npm ci"), ("node", "node /usr/local/bin/pnpm run dev", "pnpm run dev"), ("node", "node /usr/bin/yarn dev", "yarn dev"), ("node", "node /x/pnpm.cjs --silent dev", "pnpm dev"), ("node", "node /srv/npm/start.js", "start.js"),
                ("zsh", "-zsh", ""), ("zsh", "/bin/zsh -lc make", ""), ("bash", "bash ./build.sh", "build.sh"), ("Zen", "Zen a.py", ""),
                ("python3", "", ""), ("python3", "python3", ""), ("node", "node /", ""),
                ("python3", "python3 -W ignore -X dev train.py", "train.py"), ("python3", "python3 -Ic print(1)", ""), ("python3", "python3 -Im pip list", "pip"),
                ("bash", "bash -eu -o pipefail build.sh", "build.sh"), ("sh", "sh -e build.sh", "build.sh"), ("bash", "bash -xc make", ""),
                ("node", "node -r ts-node/register srv.ts", "srv.ts"), ("node", "node -p 1+1", ""), ("bun", "bun run dev", "bun run dev"), ("bun.exe", "bun run build:web", "bun run build:web"), ("bun", "bun run server.ts", "server.ts"), ("bun", "bun --watch a.ts", "a.ts"),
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

    def test_our_own_tray_is_no_orphan(self):
        source = RealSource()
        for args, lost in (("python3 /usr/share/bowltop/bowltop.py --bar stay", False), (r'"C:\Python\python.exe" "C:\my files\bowltop.py" --bar stay', False), (r"C:\Scripts\bowl.exe --bar stay", False),
                           ("python3 bowltop.py --demo", True), ("python3 train.py --bar stay", True)):
            p = Proc(10, 1, source.uid, 1, 0.0, "S", 5.0, "/usr/bin/python3", "python3", "python3", orphan=True)
            source.commands = {(p.key, p.path): args}
            self.assertEqual(source._describe(p, 0, (0, 0), 0, 0).orphan, lost, args)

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

    def test_words_of_a_command(self):
        from src.procs import apart, phrase
        for words in (["python3", "/a b/train it.py", "--x=1"], ["a"], ["node", "it's", ""]):
            self.assertEqual(apart(phrase(list(words))), words if words[-1] else words[:-1])
        self.assertEqual(phrase(["title: of its own", "", ""]), "title: of its own")
        self.assertEqual(apart("sh 'cut off he"), ["sh", "'cut", "off", "he"])

    @unittest.skipIf(WINDOWS, "맥과 리눅스")
    def test_a_script_in_a_folder_with_spaces(self):
        with tempfile.TemporaryDirectory() as home:
            script = Path(home) / "my shop" / "train it.py"
            script.parent.mkdir()
            script.write_text("print(1, flush=True); import time; time.sleep(60)")
            child = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE)
            try:
                child.stdout.readline()
                me = RealSource()
                me.me = 0
                self.assertEqual(next(p for p in me.sample().procs if p.pid == child.pid).task, "train it.py")
            finally:
                child.kill()
                child.communicate()

    @unittest.skipUnless(sys.platform == "darwin", "macOS에서만")
    def test_slow_answers_are_asked_again_soon(self):
        """It had just worked, so it was only busy. What it said before is no longer true."""
        src = RealSource()
        for read, known, at in ((src._read_ports, "ports", "ports_at"), (src._read_holds, "holds", "holds_at")):
            for was, soon in (({5: (3000,)}, True), ({}, False)):
                setattr(src, known, was)
                setattr(src, at, float("-inf"))
                with mock.patch("src.mac.subprocess.run", side_effect=subprocess.TimeoutExpired("x", 4)):
                    read()
                self.assertEqual((getattr(src, known), getattr(src, at) - time.monotonic() < 60), ({}, soon), known)

    def test_the_language_picked_last(self):
        from src.lang import asked
        for args, want in ((["--lang", "ko", "--lang", "en"], "en"), (["--lang=en", "--lang=ko"], "ko"), (["--lang", "ko", "--", "--lang", "en"], "ko"), ([], "fr")):
            self.assertEqual(asked(args, {"BOWLTOP_LANG": "fr"}), want, args)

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

    def test_codex_after_the_other_has_left(self):
        """What the one that left wrote last isn't the context of the one that stays."""
        from src.usage import Codex
        now = time.time()
        with tempfile.TemporaryDirectory() as home:
            codex, one, two = Codex(Path(home)), (1, "/a", now - 99), (2, "/a", now - 50)
            pages = [self.record(home, name, "/a", self.count(used)) for name, used in (("old", 32000), ("new", 112000))]
            for page, ago in zip(pages, (20, 10)):
                os.utime(page, (now - ago, now - ago))
            left = lambda at, *desks: [u.left for u in codex.read(list(desks), at).values()]
            self.assertEqual(left(now - 9, one, two), [None, None])
            self.assertEqual(left(now - 5, one), [None])
            self.assertEqual(left(now, one), [None])
            os.utime(pages[0], (now + 1, now + 1))                                      # Now it has written something itself
            self.assertEqual(left(now + 2, one), [90.0])

    def test_codex_when_two_were_there_before_us(self):
        """One of the two has ended, and which of the records is whose can't be told."""
        from src.usage import Codex
        now = time.time()
        with tempfile.TemporaryDirectory() as home:
            pages = [self.record(home, name, "/a", self.count(used)) for name, used in (("old", 32000), ("new", 112000))]
            for page, ago in zip(pages, (20, 10)):
                os.utime(page, (now - ago, now - ago))
            codex, one = Codex(Path(home)), (1, "/a", now - 99)
            left = lambda at: [u.left for u in codex.read([one], at).values()]
            self.assertEqual([left(now), left(now + 1)], [[None], [None]])
            os.utime(pages[0], (now + 2, now + 2))
            self.assertEqual(left(now + 3), [90.0])
            late = Codex(Path(home)).read([(1, "/a", now - 15)], now + 3)                # An older record is from before this one started
            self.assertEqual([u.left for u in late.values()], [None])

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
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"COPILOT_HOME": home + "/copilot", "QWEN_HOME": ""}), mock.patch.object(install.Path, "home", return_value=Path(home)), \
                mock.patch.object(install, "build", return_value=True), mock.patch("builtins.print"):
            for who, place in (("agy", ".gemini/antigravity-cli"), ("copilot", "copilot"), ("qwen", ".qwen")):
                page = Path(home, place, "settings.json")
                self.assertEqual((install.line(who, "on"), page.parent.exists()), (1, False))            # Doesn't create folders for tools that aren't in use
                page.parent.mkdir(parents=True)
                page.write_text('{"model": "x"}')
                other = Path(home, who + "-other")               # Doesn't write through a link someone else left there
                other.write_text("그대로")
                page.with_name("settings.json.bowltop").symlink_to(other)
                self.assertEqual(install.line(who, "on"), 0)
                now = json.loads(page.read_text())
                self.assertIn("bowltop-line", (now["ui"] if who == "qwen" else now)["statusLine"]["command"])
                self.assertEqual((other.read_text(), page.is_symlink()), ("그대로", False))
                self.assertEqual((install.line(who, "off"), json.loads(page.read_text())), (0, {"model": "x"}))
            kept = {"ui": {"theme": "x"}}                        # Qwen's other screen settings stay, and so does a status line of the user's own
            page.write_text(json.dumps(kept))
            self.assertEqual((install.line("qwen", "on"), json.loads(page.read_text())["ui"]["theme"]), (0, "x"))
            self.assertEqual((install.line("qwen", "off"), json.loads(page.read_text())), (0, kept))
            for text in ('{"ui": {"statusLine": {"type": "preset"}}}', '{"ui": 3}', "// 메모\n{}"):
                page.write_text(text)
                self.assertEqual((install.line("qwen", "on"), page.read_text()), (1, text))
            if os.getuid() == 0:                                 # Nothing is read-only to root
                return
            page.write_text("{}")
            page.parent.chmod(0o555)                             # Kept in a read-only folder, as Nix does
            try:
                self.assertEqual((install.line("qwen", "on"), page.read_text()), (1, "{}"))
            finally:
                page.parent.chmod(0o755)
