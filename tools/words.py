"""Makes or updates the file of one language, and checks all of them: python3 tools/words.py [code]

    python3 tools/words.py ja       makes src/lang_ja.py, or adds what is new to it and drops what is gone
    python3 tools/words.py          only checks

Korean and English stay in the code itself. Then add the code to LANGS in src/lang.py, and see it with: python3 bowltop.py --demo --lang ja"""
from __future__ import annotations

import ast
import json
import re
import string
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"


def slots(text: str) -> set[str]:
    """The names of the values in a text: {port} gives port."""
    return {re.split(r"[.\[]", name)[0] for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def collect(folder: Path = SRC) -> dict[str, tuple[str, list[str]]]:
    """Every text in the code: English -> (file it is in first, the Korean ones). Stops at one that couldn't be looked up."""
    found: dict[str, tuple[str, list[str]]] = {}
    for path in sorted(folder.glob("*.py")):
        calls = [c for c in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "tr"]
        for call in sorted(calls, key=lambda c: (c.lineno, c.col_offset)):
            where = f"{path.name}:{call.lineno}"
            if len(call.args) != 2 or not all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in call.args) or any(k.arg is None for k in call.keywords):
                raise SystemExit(f'{where}: write it as tr("한국어 {{x}}", "English {{x}}", x=...), without f"..."')
            ko, en = (a.value for a in call.args)
            given = {k.arg for k in call.keywords}
            if given and (slots(ko) | slots(en)) - given:
                raise SystemExit(f"{where}: nothing is given for {sorted((slots(ko) | slots(en)) - given)}")
            if en.strip():
                known = found.setdefault(en, (path.name, []))[1]
                if ko not in known:
                    known.append(ko)
    return found


def read(path: Path) -> dict[str, str]:
    """The words in a language file. Read as data, so nothing in it runs."""
    for node in ast.parse(path.read_text("utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "WORDS":
            return ast.literal_eval(node.value)
    raise SystemExit(f"{path.name}: there is no WORDS")


def wrong(words: dict[str, str], texts: dict) -> list[str]:
    """What would break the screen or never be shown."""
    out = []
    for en, said in words.items():
        if en not in texts:
            out.append(f"no longer in the code: {en!r}")
        elif said:
            try:
                extra = slots(said) - slots(en) - set().union(*map(slots, texts[en][1]))
            except ValueError as e:
                out.append(f"{e}: {said!r}")
                continue
            if extra:
                out.append(f"no such value {sorted(extra)}: {said!r}")
            if (said[:1] == " ", said[-1:] == " ") != (en[:1] == " ", en[-1:] == " "):
                out.append(f"spaces at the ends differ: {said!r}")
            if "\n" in said and "\n" not in en:
                out.append(f"has to stay on one line: {said!r}")
    return out


def write(path: Path, words: dict[str, str], texts: dict) -> None:
    code, lines, last = path.stem[5:], [], ""
    for en, (file, korean) in texts.items():
        if file != last:
            lines += ["", f"    # {file}"]
            last = file
        lines += [f"    # {json.dumps(ko, ensure_ascii=False)}" for ko in korean]
        lines.append(f"    {json.dumps(en, ensure_ascii=False)}: {json.dumps(words.get(en, ''), ensure_ascii=False)},")
    path.write_bytes((f'"""The words of the screen in {code}. Fill in the empty ones: until then English is shown. Leave names in braces such as {{port}} as they are.\n'
                      f'The line above each one is the Korean. After the code changes, run: python3 tools/words.py {code}"""\nWORDS = {{' + "\n".join(lines) + "\n}\n").encode())


def main() -> int:
    texts, bad = collect(), 0
    if len(sys.argv) > 1:
        code = sys.argv[1].replace("-", "_").lower()
        if not re.fullmatch(r"[a-z]{2,3}(_[a-z0-9]+)*", code) or code in ("ko", "en"):
            raise SystemExit("Give the code of a language, such as ja or pt_br")
        path = SRC / f"lang_{code}.py"
        old = read(path) if path.exists() else {}
        write(path, old, texts)
        gone = [en for en, said in old.items() if said and en not in texts]
        print(f"{path.relative_to(SRC.parent)}: {len(texts)} texts" + "".join(f"\n  dropped {en!r}: {old[en]!r}" for en in gone))
    for path in sorted(SRC.glob("lang_*.py")):
        words = read(path)
        broken = wrong(words, texts)
        bad += len(broken)
        print(f"{path.stem[5:]}: {sum(bool(words.get(en)) for en in texts)} of {len(texts)} translated" + "".join(f"\n  {line}" for line in broken))
    if len(sys.argv) == 1:
        print(f"ko, en: {len(texts)} texts in the code")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
