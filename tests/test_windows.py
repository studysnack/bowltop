"""Reading and killing on Windows"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from dataclasses import replace
from unittest import mock

from tests.common import HERE, proc, WINDOWS
from src import procs
from src.procs import AWAKE, MIC, SOUND, RealSource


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
        time.sleep(0.4)                                          # Right after the last look it isn't measured again, and what it did before would count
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

    def test_a_paused_one_with_a_window_can_still_ask(self):
        """It is asked to close and wakes up to hear it, as elsewhere. Killing it at once would lose what wasn't saved."""
        from src import windows
        busy = self.start("busy.py", "while True: pass\n")
        p = self.find(busy)
        self.assertIsNone(self.src.freeze(p, True))
        with mock.patch.object(windows, "windows_of", return_value={p.pid: [8]}), mock.patch.object(windows.user, "PostMessageW", return_value=1) as told:
            self.assertIsNone(self.src.kill(self.find(busy), False))
        self.assertEqual((told.call_count, busy.poll(), self.find(busy).stopped), (1, None, False))

    def test_goes_back_to_its_own_priority(self):
        from src import windows
        busy = self.start("busy.py", "while True: pass\n")
        p = self.find(busy)
        with windows.Door(p.pid, windows.TUNE, p.start) as handle:
            windows.kernel.SetPriorityClass(handle, windows.IDLE)
        self.assertEqual((self.src.slow(p, True), self.src.slow(p, False)), (None, None))
        with windows.Door(p.pid, windows.TUNE, p.start) as handle:
            self.assertEqual(windows.kernel.GetPriorityClass(handle), windows.IDLE)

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
        self.src.stays = True
        self.src.sample()
        self.assertEqual(set(self.src.senses) | set(self.src.numb), {"chip", "ears", "meter", "vigil"})
        broken = mock.Mock(side_effect=[OSError, mock.Mock(read=lambda: {7: 1.0})])
        self.assertEqual([self.src._sense("x", broken, {}) for _ in range(3)], [{}] * 3)
        self.assertEqual(broken.call_count, 1)
        self.src.numb["x"] = 0
        self.assertEqual(self.src._sense("x", broken, {}), {7: 1.0})
        del self.src.senses["x"]
        self.assertTrue(all(0 <= share <= 100 for share in self.src.gpu.values()))
        self.assertTrue(all(set(holds) <= {MIC, SOUND, AWAKE} for holds in self.src.holds.values()))
        self.src.close()
        self.assertEqual(self.src.senses, {})

    def test_whether_sleep_is_prevented(self):
        """Anyone may ask this much. 0x80000002 keeps the screen on."""
        from src.senses import asleep
        before = asleep()
        child = self.start("awake.py", "import ctypes, time\nctypes.windll.kernel32.SetThreadExecutionState(0x80000002)\nprint(2, flush=True)\ntime.sleep(60)\n")
        child.stdout.readline()
        time.sleep(0.5)
        self.assertEqual(asleep(), before | 2)

    def test_who_keeps_it_awake(self):
        """What the task wrote names only the program, so of several processes the topmost is taken."""
        from src import senses
        uid, path = self.src.uid, "C:/Apps/Zen.exe"
        ps = [replace(proc(10, "Zen", path=path), uid=uid), replace(proc(11, "Zen", path=path, ppid=10), uid=uid), replace(proc(12, "Zen", path="C:/Other/Zen.exe"), uid=uid), replace(proc(13, "Zen", path=path), uid=0)]
        self.assertEqual(self.src.awake(ps, {"/apps/zen.exe"}), {10})
        one, two = (replace(proc(pid, "python", path="C:/Py/python.exe", ppid=ppid), uid=uid) for pid, ppid in ((20, 1), (21, 20)))
        self.assertEqual(self.src.awake([one], {"/py/python.exe"}), {20})
        self.assertEqual(self.src.awake([one, two], {"/py/python.exe"}), set())       # Two scripts, and it can't be told which
        shells = [replace(p, name="powershell") for p in (one, replace(two, ppid=1))]
        self.assertEqual(self.src.awake(shells, {"/py/python.exe"}), set())
        drives = [replace(proc(pid, "Zen", path=f"{drive}:/Apps/Zen.exe"), uid=uid) for pid, drive in ((30, "C"), (31, "D"))]
        self.assertEqual(self.src.awake(drives, {"/apps/zen.exe"}), set())      # The answer doesn't tell the drive
        file = self.place / "requests.txt"
        with mock.patch.object(senses, "vigil", return_value=file), mock.patch.object(senses, "asleep", side_effect=[1, 1, 3, 0]), mock.patch.object(senses.subprocess, "Popen") as run:
            one = senses.Vigil()
            self.assertEqual(one.read(), set())                  # Asked, and not answered yet
            file.write_bytes(b"SYSTEM:\r\n[PROCESS] \\Device\\HarddiskVolume3\\Apps\\Zen.exe\r\n")
            run.return_value.poll.return_value = 0
            self.assertEqual((one.read(), run.call_count), ({"/apps/zen.exe"}, 1))
            self.assertEqual((one.read(), run.call_count), ({"/apps/zen.exe"}, 2))       # Something more is prevented now, so it asks again
            self.assertEqual(one.read(), set())

    def test_an_old_answer_is_about_somebody_else(self):
        from src import senses
        file = self.place / "requests.txt"
        file.write_bytes(b"SYSTEM:\r\n[PROCESS] \\Device\\HarddiskVolume3\\Apps\\Zen.exe\r\n")
        os.utime(file, (time.time() - 5,) * 2)
        with mock.patch.object(senses, "vigil", return_value=file), mock.patch.object(senses, "asleep", side_effect=[1, 3, 3]), mock.patch.object(senses.subprocess, "Popen") as run:
            one, run.return_value.poll.return_value = senses.Vigil(), None
            self.assertEqual((one.read(), one.read(), run.call_count), (set(), set(), 1))
            run.return_value.poll.return_value = 0
            one.read()
            self.assertEqual(run.call_count, 2)                  # It changed while the first one was still running, so it is asked again

    def test_where_windows_is_does_not_come_from_the_environment(self):
        from src import senses
        procs.vigil.cache_clear()
        with mock.patch.dict(os.environ, {"ProgramFiles": "C:\\evil", "SystemRoot": "C:\\evil"}):
            self.assertNotIn("evil", str(procs.vigil()) + senses.system("schtasks.exe"))
        self.assertTrue(os.path.isfile(senses.system("schtasks.exe")))

    def test_nothing_is_asked_unless_allowed(self):
        from src import senses
        with mock.patch.object(senses, "vigil", return_value=self.place / "nowhere" / "requests.txt"), self.assertRaises(OSError):
            senses.Vigil()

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

    def test_windows_that_cannot_be_listed(self):
        """Then nobody is called an orphan, or killed as if it had no window."""
        from src import windows
        with mock.patch.object(windows, "user", mock.Mock(EnumWindows=mock.Mock(return_value=0))), self.assertRaises(OSError):
            windows.windows_of()
        lost = replace(proc(900, "node", ppid=0), uid=self.src.uid)
        self.src.widowed = {lost.key}
        for answer, orphan in ((OSError(), False), ([{}], True), ([{900: [1]}], False)):
            with mock.patch.object(windows, "windows_of", side_effect=answer):
                self.assertEqual(self.src.mark([lost])[0].orphan, orphan)

    def test_a_command_changed_for_the_screen(self):
        src = self.src
        one = replace(proc(900, "node", path="C:/node.exe"), uid=src.uid)
        for said, kept in (("node.exe a\nb", False), ("node.exe ab", True)):
            src.commands.clear()
            src.altered.clear()
            with mock.patch.object(src, "spoken", lambda new: {900: said}):
                src._read_commands([one])
            self.assertEqual(bool(src.command(replace(one, args=src.commands[one.key, one.path]))), kept, said)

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
        self.assertEqual([said(a) for a in ("ffmpeg.exe -vf scale=1,fps=30", 'a.exe "x\\" y \\"z"')], [""] * 2)         # PowerShell splits at the comma
        self.assertEqual(said('ffmpeg.exe -vf "scale=1,fps=30"'), 'ffmpeg.exe -vf "scale=1,fps=30"')
        self.assertEqual(self.src.recipe("C:/app/[id]", "a.exe"), "cd -LiteralPath 'C:\\app\\[id]'; a.exe")
        self.assertEqual(self.src.recipe("C:/a\u2019; calc; #", "a.exe"), "cd 'C:\\a\u2019\u2019; calc; #'; a.exe")
        bare = lambda args: self.src.command(replace(proc(5, "x", path="C:/Program Files (x86)/a.exe"), args=args))
        self.assertEqual([bare(""), bare("C:\\Program Files (x86)\\a.exe -v")], ['"C:\\Program Files (x86)\\a.exe"', '"C:\\Program Files (x86)\\a.exe" -v'])
        self.assertEqual(bare("C:\\Program Files (x86)\\a -v"), '"C:\\Program Files (x86)\\a.exe" -v')
