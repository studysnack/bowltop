"""The whole program in a real terminal"""
import os
import select
import shlex
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.common import WINDOWS, HERE, unix
from src.procs import DemoSource, RealSource

if not WINDOWS:
    import fcntl
    import pty
    import termios
    import tty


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
        from src import install
        with tempfile.TemporaryDirectory() as home:
            old, link = Path(home) / "0.1.0", Path(home) / "opt it's"
            old.mkdir()
            link.symlink_to(old)
            (old / "bowltop.py").write_text("print('열렸다')", "utf-8")
            with mock.patch.object(install, "kept", lambda name: Path(home) / name), mock.patch.object(install, "build", return_value=True), mock.patch.object(sys, "argv", [str(link / "bowltop.py")]), \
                    mock.patch.object(install.subprocess, "run", return_value=mock.Mock(returncode=1)), mock.patch.object(install.subprocess, "Popen") as opened, mock.patch("builtins.print"):
                self.assertEqual(install.bar(), 0)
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

    def test_screen_is_given_back_when_it_fails_to_open(self):
        from src.term import Terminal
        for broken in (KeyboardInterrupt, OSError):
            pid, fd = os.openpty()
            try:
                before = termios.tcgetattr(fd)
                term = Terminal()
                with mock.patch("sys.stdin") as keys, mock.patch.object(Terminal, "write", side_effect=[broken, None]):
                    keys.fileno.return_value = fd
                    with self.assertRaises(broken):
                        term.__enter__()
                flags = termios.ICANON | termios.ECHO | termios.IEXTEN
                self.assertEqual(termios.tcgetattr(fd)[3] & flags, before[3] & flags)
            finally:
                os.close(pid)
                os.close(fd)

    def test_reading_from_a_lost_terminal(self):
        from src.term import Terminal
        term = Terminal()
        term.fd = 0
        for problem, want in ((BlockingIOError(), ""), (OSError(5, "EIO"), None)):
            with mock.patch("os.read", side_effect=problem):
                self.assertEqual(term.read(), want)

    def test_what_reads_a_pipe_on_windows_gets_what_it_expects(self):
        """more and PowerShell take it for the encoding of the console."""
        from src.term import spoken
        env = {k: v for k, v in os.environ.items() if k not in ("MSYSTEM", "PYTHONIOENCODING", "PYTHONUTF8")}
        out, into = os.pipe()
        with os.fdopen(out), os.fdopen(into, "w") as pipe, tempfile.TemporaryFile("w") as file, mock.patch("ctypes.WinDLL", create=True) as system:
            for page, asked, want in ((949, {}, "cp949"), (437, {}, "cp437"), (65001, {}, "utf-8"), (0, {}, "utf-8"), (949, {"MSYSTEM": "MINGW64"}, "utf-8"), (949, {"PYTHONIOENCODING": "utf-8"}, "utf-8")):
                system.return_value.GetConsoleOutputCP.return_value = page
                with mock.patch.dict(os.environ, {**env, **asked}, clear=True):
                    self.assertEqual((spoken(pipe), spoken(file)), (want, "utf-8"), (page, asked))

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

    def test_keys_work_after_a_program_changes_the_terminal(self):
        """Node puts the terminal back the way it found it when it ends. Then keys would wait for Enter."""
        import termios
        pid, fd = self.start("--demo")
        self.until(fd, "\x1b[?1049h")
        before = termios.tcgetattr(fd)
        before[3] |= termios.ICANON | termios.ECHO
        termios.tcsetattr(fd, termios.TCSANOW, before)
        os.write(fd, b"q")
        self.until(fd, "\x1b[?1049l")
        self.assertEqual(self.finish(pid), 0)
        os.close(fd)

    def test_screen_is_drawn_again_when_asked(self):
        """A server started in the same terminal may write over the aquarium, and only changed cells are sent."""
        pid, fd = self.start("--demo")
        self.until(fd, "\x1b[2J")
        self.read(fd, 1)
        for key in (b"\x0c", b"\x1b[I"):
            self.assertNotIn("bowltop", self.read(fd, 0.5))
            os.write(fd, key)
            text = self.read(fd, 1)
            self.assertIn("bowltop", text)
            self.assertNotIn("\x1b[2J", text)               # Clearing first would flash
        os.write(fd, b"q")
        self.until(fd, "\x1b[?1049l")
        self.assertEqual(self.finish(pid), 0)
        os.close(fd)

    def test_any_key_ends_the_screen_saver(self):
        for key in (b"\x0c", b"a"):
            pid, fd = self.start("--demo", "--saver")
            self.until(fd, "\x1b[2J")
            os.write(fd, key)
            self.until(fd, "\x1b[?1049l")
            self.assertEqual(self.finish(pid), 0)
            os.close(fd)

    def test_no_control_key_breaks_the_screen(self):
        """The terminal keeps some keys for itself: Ctrl+S holds the screen still, and Ctrl+Y on a Mac stops the program."""
        pid, fd = self.start("--demo")
        self.until(fd, "\x1b[?1049h")
        self.read(fd, 0.5)
        for key in (b"\x0f", b"\x13", b"\x14", b"\x16", b"\x19", b"\x1a", b"\x00", b"\xff\xfe\xec"):
            os.write(fd, key)
            self.read(fd, 0.2)
            os.write(fd, b"\x0c")
            self.until(fd, "bowltop")
        os.write(fd, b"\x1c")                                   # Ctrl+\\ asks to quit, but the screen has to be given back
        self.until(fd, "\x1b[?1049l")
        self.assertEqual(self.finish(pid), 0)
        os.close(fd)

    def test_a_paste_without_an_end_lets_go_of_the_keys(self):
        pid, fd = self.start("--demo")
        self.until(fd, "\x1b[?1049h")
        os.write(fd, b"\x1b[200~abc")
        self.read(fd, 4)
        os.write(fd, b"q")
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

    def test_wrong_options_are_explained_in_the_language_of_the_screen(self):
        for options, want in ((("--hlep",), "모르는 옵션이에요: --hlep"), (("--only",), "--only 뒤에 값을"), (("--dots", "nope"), "하나를 적으세요: auto, solid"), (("--fps", "fast"), "숫자를 적으세요")):
            done = subprocess.run([sys.executable, str(HERE / "bowltop.py"), *options], stdin=subprocess.DEVNULL, capture_output=True, env={**os.environ, "BOWLTOP_LANG": "ko", "PYTHONIOENCODING": "utf-8"}, timeout=60)
            self.assertEqual(done.returncode, 2)
            self.assertIn(want, done.stderr.decode("utf-8"))

    def test_not_a_terminal(self):
        """winget starts an app this way to see whether it works. Any code but 0 looks broken to it."""
        for options, code in (((), 0), (("--demo",), 2)):
            done = subprocess.run([sys.executable, str(HERE / "bowltop.py"), *options], stdin=subprocess.DEVNULL, capture_output=True, env={**os.environ, "BOWLTOP_LANG": "en", "PYTHONIOENCODING": "utf-8"}, timeout=60)
            self.assertEqual(done.returncode, code, done.stderr)
            self.assertIn(b"run this in a terminal", done.stderr if code else done.stdout)
