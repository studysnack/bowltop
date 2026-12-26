"""The language of the screen. The system language if there are words for it, English otherwise. Decided once at startup and never changed while running.

The code holds only the English, as in tr("English"), which is also what a text is looked up by. Every other language is one file, lang_<code>.py: Korean is lang_ko.py. tools/words.py makes them and brings them up to date."""
from __future__ import annotations

import importlib
import os
import re
import subprocess
import sys
from functools import lru_cache

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
LANGS = ("ko", "en")            # To add one, put its code here, such as "ja" or "pt_br"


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
        import locale
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "en")
    return env.get("LC_MESSAGES") or env.get("LANG") or "en"


def choose(said: str) -> str:
    """The closest one we have: pt-BR gives pt_br, or else pt. English if there is none."""
    code = re.split(r"[.@]", said)[0].replace("-", "_").lower()
    while code and code not in LANGS:
        code = code.rpartition("_")[0]
    return code or "en"


LANG = choose(asked(sys.argv[1:], os.environ) or system(os.environ))
KOREAN = LANG == "ko"             # The status line and menu bar aquariums know only this and English


def book(code: str, part: str = "WORDS") -> dict[str, str]:
    """One part of a language file. English has none."""
    return {} if code == "en" else getattr(importlib.import_module(f"{__package__}.lang_{code}"), part, {})


WORDS = book(LANG)


def tr(en: str, about: str = "", /, **at) -> str:
    """What to show. Values go in by name, as in tr("port {port}", port=80), never as f"...": then nobody could look the words up.
    When one English text needs different words elsewhere, about tells them apart: tr("paused", "container") is "paused [container]" in the files."""
    said = WORDS.get(f"{en} [{about}]" if about else en) or en                # Not translated yet, so English
    return said.format(**at) if at else said


@lru_cache(maxsize=None)
def also(*words: str) -> tuple[str, ...]:
    """These English words to search by, and the same in every language there is. The files are read only once somebody searches."""
    out = list(words)
    for code in LANGS:
        shown, more = book(code), book(code, "SEARCH")
        for word in words:
            out += filter(None, (shown.get(word, "").casefold(), shown.get(word.upper(), "").casefold(), *more.get(word, "").casefold().split()))
    return tuple(dict.fromkeys(out))
