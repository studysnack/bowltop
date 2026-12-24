"""Shared by macOS and Linux. Kills and freezes by sending signals."""
from __future__ import annotations

import os
import signal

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

    def hold(self, now: Proc, on: bool) -> None:
        os.kill(now.pid, signal.SIGSTOP if on else signal.SIGCONT)
