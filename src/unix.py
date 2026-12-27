"""Shared by macOS and Linux. Kills and freezes by sending signals."""
from __future__ import annotations

import errno
import os
import signal
import socket

from .procs import SHELLS, Proc, RealSource


class UnixSource(RealSource):
    def __init__(self) -> None:
        super().__init__()
        self.uid = os.getuid()

    def end(self, now: Proc, force: bool) -> None:
        if force:
            return os.kill(now.pid, signal.SIGKILL)
        hang = [signal.SIGHUP] * (now.name in SHELLS)      # Shells pretend not to hear the quit signal. They leave when you hang up
        wake = [signal.SIGCONT] * now.stopped              # Something stopped must be woken up to hear the request
        for i, sign in enumerate([*hang, signal.SIGTERM, *wake]):
            try:
                os.kill(now.pid, sign)
            except ProcessLookupError:                     # If the earlier signal already made it leave, all the better
                if not i:
                    raise

    def vacant(self, port: int) -> bool | None:
        """Ports of other users can't be read, but taking one for a moment tells whether it is in use. Nobody can connect to it meanwhile."""
        sure = False
        for family, host in ((socket.AF_INET, ""), (socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::"), (socket.AF_INET6, "::1")):
            try:
                with socket.socket(family, socket.SOCK_STREAM) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)       # Or connections that ended a moment ago count
                    if family == socket.AF_INET6:
                        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                    s.bind((host, port))
                    sure = True
            except OSError as e:                           # Low ports may not be ours to take, and there may be no IPv6
                if e.errno == errno.EADDRINUSE:
                    return False
        return sure or None

    def hold(self, now: Proc, on: bool) -> None:
        os.kill(now.pid, signal.SIGSTOP if on else signal.SIGCONT)
