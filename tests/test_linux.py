"""Reading and killing on Linux"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from tests.common import CC, HERE, proc
from src.procs import RealSource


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

    def test_empty_words_stay(self):
        src = RealSource()
        for raw, words, text in ((b"prog\0file\0\0", ["prog", "file", ""], "prog file ''"), (b"a\0b\0", ["a", "b"], "a b"), (b"title: x\0\0\0", ["title: x", "", ""], "")):
            with mock.patch("src.linux.slurp", return_value=raw):
                self.assertEqual((src.argv(5), src.command(replace(proc(5, "prog"), uid=src.uid))), (words, text))
                self.assertEqual(src.spoken({5: ()}), {5: {"a": "a b", "prog": "prog file"}.get(words[0], words[0])})

    def test_each_thread_goes_back_to_its_own_nice(self):
        src, nices = RealSource(), {400: 0, 401: 12}
        one = replace(proc(400, "player"), uid=src.uid)
        with mock.patch.object(src, "again", lambda: [one]), mock.patch("src.linux.os.listdir", lambda _: ["400", "401", "402"][:len(nices)]), \
                mock.patch("src.linux.os.getpriority", lambda _, tid: nices[tid]), mock.patch("src.linux.os.setpriority", lambda _, tid, to: nices.update({tid: to})):
            self.assertIsNone(src.slow(one, True))
            self.assertEqual(nices, {400: 19, 401: 19})
            nices[402] = 19                                      # Started while it was slow
            self.assertIsNone(src.slow(one, False))
        self.assertEqual((nices, src.nices, src.strands), ({400: 0, 401: 12, 402: 0}, {}, {}))

    def test_how_to_undo_names_such_threads_too(self):
        src, nices = RealSource(), {400: 0, 401: 12}
        one = replace(proc(400, "player"), uid=src.uid)
        with mock.patch.object(src, "again", lambda: [one]), mock.patch("src.linux.os.listdir", lambda _: ["400", "401"]), \
                mock.patch("src.linux.os.getpriority", lambda _, tid: nices[tid]), mock.patch("src.linux.os.setpriority", lambda _, tid, to: nices.update({tid: to})):
            src.slow(one, True)
            self.assertEqual(src.undo(one, "slow"), "sudo renice -n 0 -p $(ls /proc/400/task); sudo renice -n 12 -p 401")

    def test_network_that_was_only_busy(self):
        src = RealSource()
        src.metered = True
        with mock.patch("src.linux.flows", return_value={}):
            src._read_net([])
        with mock.patch("src.linux.flows", side_effect=OSError), mock.patch("src.linux.time.monotonic", return_value=time.monotonic() + 5):
            src._read_net([])
        self.assertTrue(src.metered)
        src = RealSource()                                       # It never worked here
        src.metered = True
        with mock.patch("src.linux.flows", side_effect=OSError):
            src._read_net([])
        self.assertFalse(src.metered)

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
