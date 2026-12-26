"""Makes or updates the file of one language, and checks all of them: python3 tools/words.py [code]

    python3 tools/words.py ja       makes src/locales/ja.json, or adds what is new to it and drops what is gone
    python3 tools/words.py          only checks

English is a file too, en.json, and is always brought up to date: a new text starts as it is in the code. See a new language with: python3 bowltop.py --demo --lang ja"""
from __future__ import annotations

import ast
import json
import re
import string
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
EXTRA = "port", "graphics", "power", "sweat", "speaker", "coffee"          # Words to search by that aren't on the screen by themselves
NATIVE = {"menu bar": "bar/bar.swift", "status line": "line/line.c"}
ENTRY = r'"((?:[^"\\]|\\.)*)"'


def slots(text: str) -> set[str]:
    """The names of the values in a text: {port} gives port."""
    return {re.split(r"[.\[]", name)[0] for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def collect(folder: Path = SRC) -> dict[str, list[str]]:
    """Every text in the code, as it is looked up, by the part of the language file it goes into. Stops at one that couldn't be looked up."""
    found: dict[str, None] = {}
    for path in sorted(folder.glob("*.py")):
        calls = [c for c in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "tr"]
        for call in sorted(calls, key=lambda c: (c.lineno, c.col_offset)):
            where = f"{path.name}:{call.lineno}"
            if len(call.args) not in (1, 2) or not all(isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.strip() for a in call.args) or any(k.arg is None for k in call.keywords):
                raise SystemExit(f'{where}: write it as tr("English {{x}}", x=...), without f"..."')
            en, given = call.args[0].value, {k.arg for k in call.keywords}
            if given and given != slots(en):
                raise SystemExit(f"{where}: what is given and what the text has differ: {sorted(given ^ slots(en))}")
            found[" ".join([en, *(f"[{a.value}]" for a in call.args[1:])])] = None
    native = {part: list(dict.fromkeys(re.findall(r"\btr\(" + ENTRY, (folder / name).read_text("utf-8")))) for part, name in NATIVE.items()}
    return {"screen": list(found), "search": list(EXTRA), **native}


def read(path: Path) -> dict[str, dict[str, str]]:
    def once(pairs: list) -> dict:
        names = [name for name, _ in pairs]
        if twice := {name for name in names if names.count(name) > 1}:
            raise SystemExit(f"{path.name}: there twice: {sorted(twice)}")
        return dict(pairs)
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=once)


def wrong(book: dict, texts: dict) -> list[str]:
    """What would break the screen or never be shown."""
    out = [f"no such part: {part!r}" for part in book if part not in texts]
    for part, keys in texts.items():
        for key, said in book.get(part, {}).items():
            en = plain(key)
            if key not in keys and part != "search":
                out.append(f"no longer in the code: {key!r}")
            if not said or part == "search":
                continue
            if part in NATIVE:                                       # Values go in by order here, so the order has to be the same
                if (a := re.findall(r"%[.\d]*l?[a-z@]", said)) != (b := re.findall(r"%[.\d]*l?[a-z@]", en)):
                    out.append(f"has {a}, not {b}: {said!r}")
            else:
                try:
                    if extra := slots(said) - slots(en):
                        out.append(f"no such value {sorted(extra)}: {said!r}")
                except ValueError as e:
                    out.append(f"{e}: {said!r}")
            if (said[-1:] == " ") != (en[-1:] == " ") or said[:1] == " " != en[:1]:              # One in front may go: Korean writes some words onto the one before
                out.append(f"spaces at the ends differ: {said!r}")
            if "\n" in said and "\n" not in en:
                out.append(f"has to stay on one line: {said!r}")
    return out


def plain(key: str) -> str:
    """The English alone, without the [note] that tells two apart."""
    return re.sub(r" \[[^\[\]]+\]$", "", key)


def write(path: Path, book: dict, texts: dict) -> None:
    """Keeps the order of the code. What isn't translated yet is left empty, and in English it is as in the code."""
    new = plain if path.stem == "en" else lambda key: ""
    full = {part: {key: book.get(part, {}).get(key) or new(key) for key in dict.fromkeys([*keys, *(book.get(part, {}) if part == "search" else ())])} for part, keys in texts.items()}
    path.parent.mkdir(exist_ok=True)
    path.write_bytes((json.dumps(full, ensure_ascii=False, indent=2) + "\n").encode())


def table(folder: Path = SRC) -> str:
    """The words of the status line aquarium as C. It is compiled, so it can't read the files while running."""
    rows = [(path.stem, en, said) for path in sorted((folder / "locales").glob("*.json")) for en, said in read(path).get("status line", {}).items() if said]
    quoted = lambda row: ", ".join(json.dumps(x, ensure_ascii=False) for x in row)
    return ("// Made by tools/words.py from src/locales. Don't change it here\nstatic const char *const WORDS[][3] = {\n" +
            "".join(f"    {{{quoted(row)}}},\n" for row in rows) + "};\n")


def main() -> int:
    texts, bad, home = collect(), 0, SRC / "locales"
    every = sum(map(len, texts.values()))
    for code in dict.fromkeys(["en", *(arg.replace("-", "_").lower() for arg in sys.argv[1:])]):
        if not re.fullmatch(r"[a-z]{2,3}(_[a-z0-9]+)*", code):
            raise SystemExit("Give the code of a language, such as ja or pt_br")
        path = home / f"{code}.json"
        old = read(path) if path.exists() else {}
        before = path.read_bytes() if path.exists() else b""
        write(path, old, texts)
        if path.read_bytes() == before:
            continue
        gone = [(en, said) for part, words in old.items() if part != "search" for en, said in words.items() if said and en not in texts.get(part, ())]
        print(f"{path.relative_to(SRC.parent)}: {every} texts" + "".join(f"\n  dropped {en!r}: {said!r}" for en, said in gone))
    for path in sorted(home.glob("*.json")):
        book = read(path)
        broken = wrong(book, texts)
        bad += len(broken)
        done = sum(bool(book.get(part, {}).get(key)) for part, keys in texts.items() for key in keys)
        print(f"{path.stem}: {done} of {every} translated" + "".join(f"\n  {line}" for line in broken))
    words = SRC / "line" / "words.h"
    if words.read_text("utf-8") != table():
        words.write_bytes(table().encode())
        print(f"{words.relative_to(SRC.parent)}: made again")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
