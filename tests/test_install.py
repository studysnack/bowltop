"""The menu bar and status line aquariums, and putting them in place"""
import base64
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.common import CC, CODE, end, free_port, HERE, LINE, READY, SHELL, WINDOWS, WINE
from src.draw import width
from src.procs import RealSource


class MenuBar(unittest.TestCase):
    """The small aquarium in the menu bar."""
    source = CODE / "bar" / "bar.swift"

    def test_same_things_are_protected(self):
        from src.procs import DATABASES, PROTECTED_NAMES, PROTECTED_PATHS, SHELLS
        text = self.source.read_text(encoding="utf-8")
        names, paths, bases = (re.findall(r'"([^"]+)"', re.search(r"let %s[^=]*= \[(.*?)\]" % what, text)[1]) for what in ("systemNames", "systemPaths", "databases"))
        self.assertEqual((set(names), tuple(paths)), (set(PROTECTED_NAMES), PROTECTED_PATHS))
        self.assertEqual(set(bases), DATABASES)
        self.assertEqual(set(re.findall(r'"([^"]+)"', re.search(r"shells: Set<String> = \[(.*?)\]", text)[1])), SHELLS)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS와 swiftc가 있어야 한다")
    def test_builds_and_knows_this_test(self):
        with tempfile.TemporaryDirectory() as folder:
            made, busy = Path(folder) / "bar", Path(folder) / "very_busy_job.py"
            done = subprocess.run(["swiftc", str(self.source), "-o", str(made)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-800:])
            busy.write_text("while True: pass\n")
            job = subprocess.Popen([sys.executable, "-W", "ignore", str(busy)])
            shop = Path(folder) / "shop.py"                    # A server whose starter is gone
            shop.write_text("import random, socket, time\ns = socket.socket()\nwhile s.connect_ex(('127.0.0.1', port := random.randrange(20000, 40000))) == 0:\n    s = socket.socket()\ns = socket.socket()\ns.bind(('127.0.0.1', port))\ns.listen()\ntime.sleep(60)\n")
            pid = int(subprocess.run(["bash", "-c", 'set -m; "$0" "$1" >/dev/null 2>&1 & echo $!', sys.executable, str(shop)], capture_output=True, text=True, cwd=folder).stdout)
            try:
                once = subprocess.run([str(made), "--once"], capture_output=True, text=True, timeout=30).stdout
                menu = subprocess.run([str(made), "--menu"], capture_output=True, text=True, timeout=30, env={**os.environ, "BOWLTOP_WORDS": str(CODE / "locales" / "ko.json")}).stdout
            finally:
                job.kill()
                job.wait()
                os.kill(pid, signal.SIGKILL)
            self.assertIn("very_busy_job.py", once)
            server = next(x for x in menu.splitlines() if x.startswith("shop.py :"))
            self.assertRegex(server, r"초째 켜져 있어요 .*브라우저로 열기 / 끄기 \(저장 안 한 내용은 사라질 수 있어요 / 끄지 않기 / 끄기\)")
            self.assertRegex(server, r" > (?=.{,40} / )…/\S*" + re.escape(Path(folder).name) + " / ")       # A long folder doesn't make the menu wide
            line = next(x for x in menu.splitlines() if x.startswith("very_busy_job.py"))
            self.assertIn("느리게 돌리기", line)
            self.assertNotIn("끝내기", line)                  # One without a window isn't offered Quit
            self.assertIn("큰 어항 열기", menu)
            shot = Path(folder) / "a.png"
            subprocess.run([str(made), "--shot", str(shot)], check=True, timeout=30)
            self.assertTrue(shot.read_bytes().startswith(b"\x89PNG"))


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

    def test_when_a_limit_ends_is_never_cut(self):
        text = json.dumps({"rate_limits": {"five_hour": {"used_percentage": 100, "resets_at": time.time() + 4 * 3600 + 59 * 60 + 30}}})
        for cols in (80, 90, 120):
            self.assertEqual(self.words(text, cols=cols)[1], "5시간 한도 100% 씀, 4시간 59분 뒤 다시", cols)
            english = subprocess.run([str(self.made), "en"], input=text.encode(), capture_output=True, env={**os.environ, "COLUMNS": str(cols), "BOWLTOP_LINE_PID": "999999"}).stdout.decode()
            self.assertIn("100% of 5-hour limit used, back in 4h 59m", re.sub(r"\x1b\[[\d;]*m", "", english), cols)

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
        # One with only a temporary port is no server, and one with several is known by the lowest
        (room / "아주바쁜시험.py").write_text("import socket\ns = socket.create_server(('127.0.0.1', 0))\nwhile True: pass\n")
        port, higher = sorted((free_port(), free_port()))
        (room / "서버.py").write_text(f"import socket, time\nall = [socket.create_server(('127.0.0.1', p)) for p in (0, {higher}, {port})]\nprint('ready', flush=True)\ntime.sleep(60)\n")
        start = lambda *c: [SHELL, "-c", f"source {shlex.quote(room.as_posix())}/shell-snapshots/x.sh; {shlex.join(c)}; true"]
        me = os.getpid()
        other = subprocess.Popen([SHELL, "-c", "sleep 60; true"], start_new_session=True, stdout=subprocess.DEVNULL)       # Not something Claude ran
        server = subprocess.Popen(start(sys.executable, str(room / "서버.py")), stdout=subprocess.PIPE, start_new_session=True, text=True, env={**os.environ, "PYTHONUTF8": "1"})
        busy = None
        try:
            server.stdout.readline()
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

    @unittest.skipUnless(SHELL and not WINDOWS, "셸이 있어야 한다")
    def test_a_shell_that_becomes_a_script(self):
        """Run by a shell, a script is a shell too by its first word."""
        room = Path(self.folder.name) / "exec script"
        (room / "shell-snapshots").mkdir(parents=True)
        (room / "shell-snapshots" / "x.sh").write_text("")
        script = room / "deploy.sh"
        script.write_text("echo 1\nwhile :; do :; done\n")          # Busy itself, because of two that do nothing the one below gives the name
        job = subprocess.Popen([SHELL, "-c", f"source {shlex.quote(str(room))}/shell-snapshots/x.sh; echo 0; read line; exec {shlex.join([SHELL, str(script)])}"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True, text=True)
        try:
            job.stdout.readline()
            self.draw(pid=os.getpid())
            job.stdin.write("\n")
            job.stdin.flush()
            job.stdout.readline()
            for _ in range(3):
                self.assertRegex(self.words(pid=os.getpid())[1], r"^deploy\.sh")
                time.sleep(0.1)
        finally:
            end(job)
            job.stdin.close()
            job.stdout.close()

    @unittest.skipUnless(SHELL and not WINDOWS, "셸이 있어야 한다")
    def test_a_shell_that_becomes_its_command(self):
        """With exec the same process goes on under another name."""
        room = Path(self.folder.name) / "exec"
        (room / "shell-snapshots").mkdir(parents=True)
        (room / "shell-snapshots" / "x.sh").write_text("")
        (room / "오래.py").write_text("import time; print(1, flush=True); time.sleep(60)\n")
        job = subprocess.Popen([SHELL, "-c", f"source {shlex.quote(str(room))}/shell-snapshots/x.sh; echo 0; read line; exec {shlex.join([sys.executable, str(room / '오래.py')])}"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True, text=True, env={**os.environ, "PYTHONUTF8": "1"})
        try:
            job.stdout.readline()
            self.draw(pid=os.getpid())
            job.stdin.write("\n")
            job.stdin.flush()
            job.stdout.readline()
            for _ in range(4):
                self.assertRegex(self.words(pid=os.getpid())[1], r"^오래\.py")
                time.sleep(0.1)
        finally:
            end(job)
            job.stdin.close()
            job.stdout.close()

    @unittest.skipUnless(WINDOWS and SHELL, "윈도우에서만")
    def test_git_bash_loses_parents(self):
        """There a shell that turns into another program starts anew without a parent, as in npm run dev. It still belongs to the command, and isn't an orphan."""
        room = Path(self.folder.name) / "npm"
        (room / "shell-snapshots").mkdir(parents=True)
        (room / "shell-snapshots" / "x.sh").write_text("")
        (room / "serve.py").write_text(f"import http.server\nh = http.server.HTTPServer(('127.0.0.1', {free_port()}), None)\nopen('port', 'w').write(str(h.server_port))\nh.serve_forever()\n")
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

    @unittest.skipUnless(SHELL, "셸이 있어야 한다")
    def test_a_long_korean_name(self):
        """It is cut between letters, or the time behind it would be lost."""
        room = Path(self.folder.name) / "long"
        (room / "shell-snapshots").mkdir(parents=True)
        (room / "shell-snapshots" / "x.sh").write_text("")
        for name in ("가" * 17, "a" + "가" * 17, "ab" + "가" * 30):
            (room / f"{name}.py").write_text("import time; time.sleep(60)", "utf-8")
            kid = subprocess.Popen([SHELL, "-c", f"source {shlex.quote(room.as_posix())}/shell-snapshots/x.sh; {shlex.join([sys.executable, str(room / f'{name}.py')])}; true"], start_new_session=True)
            try:
                time.sleep(3 if WINDOWS else 1)
                self.assertRegex(self.words(pid=os.getpid(), cols=160)[1], r"^a?b?가{15,16} \d초$", name)
            finally:
                end(kid)

    @unittest.skipIf(WINDOWS or not CC, "거의 모든 윈도우에는 컴파일러가 없다")
    def test_a_mac_without_the_tools(self):
        """clang and swiftc are always there, and only open a window asking to install the real ones."""
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.object(install, "MAC", True), mock.patch.object(install.shutil, "which", return_value="/usr/bin/clang"), \
                mock.patch.object(install.subprocess, "run", return_value=mock.Mock(returncode=2)) as run, mock.patch("builtins.print"):
            source = Path(home) / "a.c"
            source.write_text("int main(void) { return 0; }")
            self.assertFalse(install.build(source, Path(home) / "a", "clang"))
        self.assertEqual([call[0][0][0] for call in run.call_args_list], ["xcode-select"])

    def test_the_helper_is_built_again_only_for_itself(self):
        """Building it again loses the permission it was given."""
        from src import install
        with tempfile.TemporaryDirectory() as home:
            line, udp = Path(home) / "line.c", Path(home) / "udp.c"
            line.write_text("1")
            udp.write_text("2")
            before = install.stamp(line), install.stamp(udp)
            line.write_text("3")
            self.assertEqual([install.stamp(p) == was for p, was in zip((line, udp), before)], [False, True])
            line.write_text("1")
            udp.write_text("4")
            self.assertEqual([install.stamp(p) == was for p, was in zip((line, udp), before)], [True, False])

    @unittest.skipUnless(sys.platform == "darwin", "macOS에서만")
    def test_the_big_aquarium_speaks_the_same_language(self):
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.object(install, "kept", lambda name: Path(home) / name), mock.patch.object(install, "build", return_value=True), \
                mock.patch.object(install.subprocess, "run", return_value=mock.Mock(returncode=1)), mock.patch.object(install.subprocess, "Popen"), mock.patch.object(install, "LANG", "en"), mock.patch("builtins.print"):
            self.assertEqual(install.bar(), 0)
            said = (Path(home) / "bowltop.command").read_text()
        self.assertIn("BOWLTOP_LANG=en\n", said)

    def test_someone_elses_command_is_not_ours(self):
        from src import install
        for said, want in (("/x/bowltop/bowltop-line", True), ("/x/bowltop/bowltop-line en", True), ("FOO=1 /x/bowltop/bowltop-line", False), ("/x/bowltop/bowltop-line always", False),
                           (r"C:\x\OTHER\BOWLTO~1.EXE", False)):
            self.assertEqual(bool(install.ours(said)), want, said)

    @unittest.skipUnless(CC, "C 컴파일러가 있어야 한다")
    def test_rebuilds_only_when_the_source_changed(self):
        """Writes nothing into the install folder, and judges by contents, not file times."""
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch("builtins.print"):
            source, made = Path(home) / "src" / "a.c", Path(home) / "new folder" / "a"
            source.parent.mkdir()
            source.write_text("int main(void) { return 3; }")
            for text, code in ((None, 3), ("int main(void) { return 4; }", 4)):
                if text:
                    source.write_text(text)
                    os.utime(source, (1, 1))
                self.assertTrue(install.build(source, made, CC))
                self.assertEqual(subprocess.run([str(made)]).returncode, code)
            self.assertTrue(install.build(source, made, "없는도구"))              # Doesn't build again if it is the same
            source.write_text("망가짐")
            self.assertFalse(install.build(source, made, CC))
            self.assertEqual((subprocess.run([str(made)]).returncode, [p.name for p in source.parent.iterdir()]), (4, ["a.c"]))

    @unittest.skipIf(WINDOWS or not CC, "거의 모든 윈도우에는 컴파일러가 없다")
    def test_renews_after_an_upgrade(self):
        """The status line aquarium is built again when bowltop itself has changed, but never if it wasn't there, and a failure leaves the old one."""
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.object(install, "kept", lambda name: Path(home) / name), mock.patch("builtins.print") as said:
            install.renew()
            self.assertEqual(os.listdir(home), [])
            made, mark = Path(home) / "bowltop-line", Path(home) / "bowltop-line.sum"
            made.write_text("old")
            mark.write_text("an older version")
            with mock.patch.object(install, "compiler", lambda: "없는도구"):
                install.renew()
            self.assertEqual(made.read_text(), "old")
            install.renew()
            self.assertNotEqual(made.read_bytes(), b"old")
            self.assertTrue(install.current(HERE / "src" / "line" / "line.c", made))
            self.assertEqual(sorted(os.listdir(home)), ["bowltop-line", "bowltop-line.sum"])
            said.assert_not_called()                                               # It runs behind the aquarium, where a word would spoil the screen

    @unittest.skipUnless(WINDOWS, "윈도우에서만")
    def test_ready_made_on_windows(self):
        """Packages bring it already built. It is copied out, replaced after an upgrade even while it runs, and written into the settings in a form every shell takes."""
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch("builtins.print"), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": home, "CLAUDE_CONFIG_DIR": home, "COPILOT_HOME": home, "QWEN_HOME": home}):
            ready, made, page = Path(home, "given", "bowltop-line.exe"), Path(home, "bowltop", "bowltop-line.exe"), Path(home, "settings.json")
            ready.parent.mkdir()
            shutil.copyfile(self.made, ready)
            with mock.patch.object(install, "liner", return_value=(ready, made)):
                for who in ("claude", "copilot", "qwen"):
                    self.assertEqual(install.line(who, "on"), 0)
                    now = json.loads(page.read_text("utf-8"))
                    command = (now["ui"] if who == "qwen" else now)["statusLine"]["command"]
                    self.assertNotIn('"', command)
                    self.assertNotIn("/" if who != "claude" else "\\", command)
                    shells = [["cmd", "/c"]] if who != "claude" else [[SHELL, "-c"], ["powershell", "-NoProfile", "-Command"]] if SHELL else []
                    for shell in shells:
                        done = subprocess.run([*shell, command], input=b'{"context_window": {"remaining_percentage": 63}}', capture_output=True, timeout=60)
                        self.assertIn(b"63%", done.stdout, (shell, command, done.stderr))
                    self.assertEqual((install.line(who, "off"), json.loads(page.read_text("utf-8"))), (0, {}))
                running = subprocess.Popen([str(made)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
                ready.write_bytes(ready.read_bytes() + b"a newer one")
                install.renew()
                self.assertEqual(made.read_bytes(), ready.read_bytes())
                running.communicate()
                ready.write_bytes(ready.read_bytes() + b"!")
                install.renew()
                self.assertEqual(len(list(made.parent.glob("*.old"))), 1)
                made.unlink()
                install.renew()
                self.assertFalse(made.exists())                 # Never put there unless the user turned it on

    def test_the_old_one_stays_if_the_new_one_cannot_move_in(self):
        """On Windows a virus scanner may still hold the new file."""
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.object(install, "WINDOWS", True):
            source, made = Path(home, "ready.exe"), Path(home, "bowltop-line.exe")
            source.write_bytes(b"new")
            made.write_bytes(b"old")
            move = Path.replace

            def held(self, to):
                if self.suffix == ".new":
                    raise PermissionError
                return move(self, to)
            with mock.patch.object(Path, "replace", held):
                self.assertFalse(install.build(source, made, "", quiet=True))
            self.assertEqual((made.read_bytes(), sorted(p.name for p in Path(home).iterdir())), (b"old", ["bowltop-line.exe", "ready.exe"]))
            self.assertTrue(install.build(source, made, "", quiet=True))
            self.assertEqual(made.read_bytes(), b"new")

    def test_a_home_with_spaces(self):
        """No way of quoting works in both Git Bash and PowerShell, so the part with spaces is left to ~."""
        from src import install
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(install, "WINDOWS", True):
            home = Path(folder).resolve() / "Hong Gil (dong)"
            made = home / "AppData" / "Local" / "bowltop" / "bowltop-line.exe"
            with mock.patch.object(install.Path, "home", return_value=home):
                self.assertEqual(install.calling("claude", made), "~/AppData/Local/bowltop/bowltop-line.exe")

    def test_the_name_is_never_shortened(self):
        """Windows would make BOWLTO~1.EXE of it, and then it couldn't be recognized to take it out."""
        from src import install
        short = mock.Mock(short=lambda path: "/".join(part.replace(" ", "")[:6].upper() + "~1" if " " in part or len(part) > 12 else part for part in path.replace("\\", "/").split("/")))
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(install, "WINDOWS", True), mock.patch.dict(sys.modules, {"src.windows": short}):
            made = Path(folder).resolve() / "Hong Gil" / "bowltop" / "bowltop-line.exe"
            for who in ("qwen", "claude"):
                said = install.calling(who, made)
                self.assertTrue(said.endswith("bowltop-line.exe") and " " not in said and install.ours(said + " en"), said)
        self.assertTrue(install.ours(r"C:\Users\HONGGI~1\AppData\Local\bowltop\BOWLTO~1.EXE en"))             # As it was written before

    def test_line_ends_in_settings_stay(self):
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": home}), mock.patch.object(install, "build", return_value=True), mock.patch("builtins.print"):
            page = Path(home) / "settings.json"
            for text in (b'{\n  "model": "x"\n}\n', b'{\r\n  "model": "x"\r\n}\r\n', b'\xef\xbb\xbf{\r\n  "model": "x"\r\n}\r\n'):
                page.write_bytes(text)
                self.assertEqual((install.line("claude", "on"), install.line("claude", "off"), page.read_bytes()), (0, 0, text))
            page.write_bytes(b"")                       # Empty is as good as none
            self.assertEqual(install.line("claude", "on"), 0)
            self.assertIn("statusLine", json.loads(page.read_text("utf-8")))

    def test_settings_written_meanwhile_stay(self):
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": home}), mock.patch("builtins.print"):
            page = Path(home) / "settings.json"
            for times, done in ((1, 0), (9, 1)):                 # Changed once while building, and over and over
                page.write_text('{"n": 0}')
                left = iter(range(1, times + 1))

                def build(*_, **__):
                    if n := next(left, 0):
                        page.write_text(json.dumps({"n": n}))
                    return True
                with mock.patch.object(install, "build", build):
                    self.assertEqual(install.line("claude", "on"), done)
                said = json.loads(page.read_text())
                self.assertEqual((said["n"], "statusLine" in said), (2, False) if done else (1, True))

    def test_settings_written_at_the_last_moment_stay(self):
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": home}), mock.patch.object(install, "build", return_value=True), mock.patch("builtins.print"):
            page, copy = Path(home) / "settings.json", shutil.copymode
            for how in ("on", "off"):
                for times, done in ((1, 0), (9, 1)):
                    page.write_text('{"n": 0}')
                    if how == "off":
                        install.line("claude", "on")
                    left = iter(range(1, times + 1))

                    def meanwhile(*a):
                        if n := next(left, 0):
                            page.write_text(json.dumps({**json.loads(page.read_text()), "n": n}))
                        return copy(*a)
                    with mock.patch.object(install.shutil, "copymode", meanwhile):
                        self.assertEqual(install.line("claude", how), done)
                    said = json.loads(page.read_text())
                    self.assertEqual((said["n"], "statusLine" in said), (2 if done else 1, (how == "on") != bool(done)), how)
                    self.assertEqual([p.name for p in Path(home).iterdir()], ["settings.json"])

    @unittest.skipIf(WINDOWS, "링크를 만들려면 관리자 권한이 있어야 한다")
    def test_settings(self):
        from src import install
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": home}), mock.patch.object(install, "build", return_value=True), mock.patch("builtins.print"):
            page, real = Path(home) / "settings.json", Path(home) / "진짜.json"
            self.assertEqual((install.line("claude", "off"), page.exists()), (0, False))
            self.assertEqual(install.line("claude", "on"), 0)
            self.assertIn("bowltop-line", json.loads(page.read_text())["statusLine"]["command"])
            old = {"model": "x", "hooks": {"가": [1]}, "theme": "dark"}
            page.unlink()
            real.write_text(json.dumps(old))
            real.chmod(0o600)
            page.symlink_to(real)
            self.assertEqual((install.line("claude", "on"), install.line("claude", "on")), (0, 0))
            self.assertEqual((page.is_symlink(), real.stat().st_mode & 0o777), (True, 0o600))
            self.assertEqual({k: v for k, v in json.loads(real.read_text()).items() if k != "statusLine"}, old)
            self.assertEqual((install.line("claude", "off"), json.loads(real.read_text())), (0, old))
            for command in ("~/my-bowltop-line-wrapper.sh", "sh status.sh; '/x y/bowltop-line' en", "/x/bowltop-line en | head -1", "cat ~/bowltop-line.txt"):       # One of their own that only uses ours isn't ours to change
                real.write_text(text := json.dumps({"statusLine": {"type": "command", "command": command}}))
                self.assertEqual((install.line("claude", "on"), install.line("claude", "off"), real.read_text()), (1, 0, text))
            for command in ("'/x y/bowltop-line' en", "/x/bowltop-line", "~/AppData/Local/bowltop/bowltop-line.exe ko", '"C:\\\\x y\\\\bowltop-line.exe" en', "'/it'\"'\"'s/bowltop-line'"):
                real.write_text(json.dumps({"statusLine": {"type": "command", "command": command}}))
                self.assertEqual((install.line("claude", "off"), json.loads(real.read_text())), (0, {}), command)
            real.write_text(text := '{"a": "\\ud800"}')             # Half a letter, which can't be written back
            self.assertEqual((install.line("claude", "on"), real.read_text(), sorted(p.name for p in Path(home).iterdir())), (1, text, sorted([page.name, real.name])))
            for text in ('{"statusLine": {"type": "command", "command": "내것.sh"}}', "{망가짐", "[]"):       # Someone else's, and unreadable ones, stay as they are
                real.write_text(text)
                self.assertEqual((install.line("claude", "on"), real.read_text()), (1, text))
