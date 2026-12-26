"""Makes or updates the file of one language, and checks all of them: python3 tools/words.py [code]

    python3 tools/words.py ja       makes src/lang_ja.py, or adds what is new to it and drops what is gone
    python3 tools/words.py          only checks

The code holds the English. For a new language, also add the code to LANGS in src/lang.py, and see it with: python3 bowltop.py --demo --lang ja"""
from __future__ import annotations

import ast
import json
import re
import string
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
EXTRA = "port", "graphics", "power", "sweat", "speaker", "coffee"          # Words to search by that aren't on the screen by themselves


def slots(text: str) -> set[str]:
    """The names of the values in a text: {port} gives port."""
    return {re.split(r"[.\[]", name)[0] for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def collect(folder: Path = SRC) -> dict[str, str]:
    """Every text in the code, as it is looked up -> the file it is in first. Stops at one that couldn't be looked up."""
    found: dict[str, str] = {}
    for path in sorted(p for p in folder.glob("*.py") if not p.name.startswith("lang")):
        calls = [c for c in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "tr"]
        for call in sorted(calls, key=lambda c: (c.lineno, c.col_offset)):
            where = f"{path.name}:{call.lineno}"
            if len(call.args) not in (1, 2) or not all(isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.strip() for a in call.args) or any(k.arg is None for k in call.keywords):
                raise SystemExit(f'{where}: write it as tr("English {{x}}", x=...), without f"..."')
            en, given = call.args[0].value, {k.arg for k in call.keywords}
            if given != slots(en) and given:
                raise SystemExit(f"{where}: what is given and what the text has differ: {sorted(given ^ slots(en))}")
            found.setdefault(" ".join([en, *(f"[{a.value}]" for a in call.args[1:])]), path.name)
    return found


def plain(key: str) -> str:
    """The English alone, without the [note] that tells two apart."""
    return re.sub(r" \[[^\[\]]+\]$", "", key)


def read(path: Path, part: str = "WORDS") -> dict[str, str]:
    """The words in a language file. Read as data, so nothing in it runs."""
    for node in ast.parse(path.read_text("utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == part:
            return ast.literal_eval(node.value)
    if part == "WORDS":
        raise SystemExit(f"{path.name}: there is no WORDS")
    return {}


def wrong(words: dict[str, str], texts: dict) -> list[str]:
    """What would break the screen or never be shown."""
    out = []
    for key, said in words.items():
        en = plain(key)
        if key not in texts:
            out.append(f"no longer in the code: {key!r}")
        elif said:
            try:
                extra = slots(said) - slots(en)
            except ValueError as e:
                out.append(f"{e}: {said!r}")
                continue
            if extra:
                out.append(f"no such value {sorted(extra)}: {said!r}")
            if (said[-1:] == " ") != (en[-1:] == " ") or said[:1] == " " != en[:1]:              # One in front may go: Korean writes some words onto the one before
                out.append(f"spaces at the ends differ: {said!r}")
            if "\n" in said and "\n" not in en:
                out.append(f"has to stay on one line: {said!r}")
    return out


def write(path: Path, words: dict[str, str], texts: dict, search: dict[str, str]) -> None:
    code, lines, last = path.stem[5:], [], ""
    text = lambda s: json.dumps(s, ensure_ascii=False)
    for key, file in texts.items():
        if file != last:
            lines += ["", f"    # {file}"]
            last = file
        lines.append(f"    {text(key)}: {text(words.get(key, ''))},")
    more = "".join(f"    {text(en)}: {text(search.get(en, ''))},\n" for en in dict.fromkeys([*EXTRA, *search]))
    path.write_bytes((f'"""The words of the screen in {code}. An empty one is shown in English. Leave names in braces such as {{port}} as they are, and don\'t translate a [note] at the end:\n'
                      f'it only says where the text is used. After the code changes, run: python3 tools/words.py {code}"""\nWORDS = {{' + "\n".join(lines) +
                      "\n}\n\n# More words to find things by, with spaces between. The ones above, such as \"server\", work already\nSEARCH = {\n" + more + "}\n").encode())


def main() -> int:
    texts, bad = collect(), 0
    if len(sys.argv) > 1:
        code = sys.argv[1].replace("-", "_").lower()
        if not re.fullmatch(r"[a-z]{2,3}(_[a-z0-9]+)*", code) or code == "en":
            raise SystemExit("Give the code of a language, such as ja or pt_br")
        path = SRC / f"lang_{code}.py"
        old, search = (read(path), read(path, "SEARCH")) if path.exists() else ({}, {})
        write(path, old, texts, search)
        gone = [en for en, said in old.items() if said and en not in texts]
        print(f"{path.relative_to(SRC.parent)}: {len(texts)} texts" + "".join(f"\n  dropped {en!r}: {old[en]!r}" for en in gone))
    for path in sorted(SRC.glob("lang_*.py")):
        words = read(path)
        broken = wrong(words, texts)
        bad += len(broken)
        print(f"{path.stem[5:]}: {sum(bool(words.get(en)) for en in texts)} of {len(texts)} translated" + "".join(f"\n  {line}" for line in broken))
    if len(sys.argv) == 1:
        print(f"en: {len(texts)} texts in the code")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
