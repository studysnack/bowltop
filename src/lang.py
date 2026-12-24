"""The language of the screen. Korean if the system language is Korean, English otherwise. Decided once at startup and never changed while running."""
from __future__ import annotations

import os
import re
import subprocess
import sys

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"


def asked(args: list[str], env) -> str:
    """The language the user picked: --lang en, --lang=en, BOWLTOP_LANG=en. Constants need it already, so this looks before argparse does."""
    for i, arg in enumerate(args):
        if arg == "--lang" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--lang="):
            return arg[7:]
    return env.get("BOWLTOP_LANG", "")


def system(env) -> str:
    """The system language. Macs used in Korean often have only LANG set to en_US, so ask the system settings first."""
    if env.get("LC_ALL") not in (None, "", "C", "POSIX", "C.UTF-8"):
        return env["LC_ALL"]
    if MAC:
        try:
            said = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=3, stdin=subprocess.DEVNULL).stdout
            first = re.search(r"[A-Za-z]{2,3}(?:-\w+)*", said)
            if first:
                return first[0]
        except (OSError, subprocess.SubprocessError):
            pass
    if WINDOWS:
        import ctypes
        return "ko" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x12 else "en"
    return env.get("LC_MESSAGES") or env.get("LANG") or "en"


KOREAN = (asked(sys.argv[1:], os.environ) or system(os.environ)).lower().startswith("ko")


def tr(ko: str, en: str) -> str:
    return ko if KOREAN else en
