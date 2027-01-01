"""The language of the screen. The system language if there are words for it, English otherwise. Decided once at startup and never changed while running.

Every language is one file in locales, such as en.json and ko.json. The code names a text by its English, as in tr("English"), and looks it up there. tools/words.py makes the files and brings them up to date."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
LOCALES = Path(__file__).resolve().parent / "locales"
LANGS = tuple(sorted({"en", *(p.stem for p in LOCALES.glob("*.json"))}))          # Putting a file there is all it takes


def asked(args: list[str], env) -> str:
    """The language the user picked: --lang en, --lang=en, BOWLTOP_LANG=en. Constants need it already, so this looks before argparse does."""
    found = ""
    for i, arg in enumerate(args):
        if arg == "--":
            break
        if arg == "--lang" and i + 1 < len(args):                # The last one counts, as it does for argparse: the first may come from an alias
            found = args[i + 1]
        elif arg.startswith("--lang="):
            found = arg[7:]
    return found or env.get("BOWLTOP_LANG", "")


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


@lru_cache(maxsize=None)
def book(code: str) -> dict[str, dict[str, str]]:
    """What is in a language file. A broken one counts as empty: better in English than not at all."""
    try:
        found = json.loads((LOCALES / f"{code}.json").read_text("utf-8-sig"))        # Notepad may put a mark in front
        return {part: words for part, words in found.items() if isinstance(words, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


WORDS = {**book("en").get("screen", {}), **{key: said for key, said in book(LANG).get("screen", {}).items() if said}}        # Not translated yet, so English


def tr(en: str, about: str = "", /, **at) -> str:
    """What to show. Values go in by name, as in tr("port {port}", port=80), never as f"...": then nobody could look the words up.
    When one English text needs different words elsewhere, about tells them apart: tr("paused", "container") is "paused [container]" in the files."""
    said = WORDS.get(f"{en} [{about}]" if about else en) or en
    try:
        return said.format(**at) if at else said
    except (LookupError, ValueError, AttributeError):            # A slip in a translation, such as {prot} for {port}
        return en.format(**at)


@lru_cache(maxsize=None)
def also(*words: str) -> tuple[str, ...]:
    """These English words to search by, and the same in every language there is. The files are read only once somebody searches."""
    out = list(words)
    for code in LANGS:
        shown, more = (book(code).get(part, {}) for part in ("screen", "search"))
        for word in words:
            out += filter(None, (shown.get(word, "").casefold(), shown.get(word.upper(), "").casefold(), *more.get(word, "").casefold().split()))
    return tuple(dict.fromkeys(out))
