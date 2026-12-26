"""Every screen in English, and the language files"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.common import CODE, HERE
from src.app import App
from src.procs import DemoSource


class English(unittest.TestCase):
    def test_slip_in_a_translation(self):
        from src import lang
        with mock.patch.dict(lang.WORDS, {"port {port}": "포트 {prot}"}):
            self.assertEqual(lang.tr("port {port}", port=80), "port 80")

    """Started in English, no Korean remains anywhere."""

    def run_in(self, code: str, *args, **env) -> str:
        done = subprocess.run([sys.executable, *(("-c", code) if code else ()), *args], capture_output=True, env={**{k: v for k, v in os.environ.items() if not k.startswith(("LC_", "LANG", "BOWLTOP"))}, "PYTHONIOENCODING": "utf-8", **env}, cwd=HERE, timeout=300)
        self.assertNotIn(b"Traceback", done.stderr, done.stderr.decode("utf-8", "replace"))
        return (done.stdout + done.stderr).decode("utf-8", "replace")

    def words(self):
        spec = importlib.util.spec_from_file_location("words", HERE / "tools" / "words.py")
        words = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(words)
        return words

    def test_language_files(self):
        """Every text can be looked up, and every language file fits the code."""
        from src.lang import LANGS
        words = self.words()
        texts = words.collect()
        self.assertGreater(len(texts["screen"]), 400)
        self.assertEqual(LANGS, tuple(sorted(p.stem for p in (CODE / "locales").iterdir())))
        for path in (CODE / "locales").iterdir():
            self.assertEqual(words.wrong(words.read(path), texts), [], path.name)
        self.assertEqual((CODE / "line" / "words.h").read_text("utf-8"), words.table(), "run python3 tools/words.py")
        en, spent = "{caught} killed", "%s done, %s"
        self.assertEqual(words.wrong({"screen": {en: "«{caught}»", "Pick": ""}, "status line": {spent: "«%s» %s"}}, texts), [])
        for bad in ({en: "{cought}"}, {en: "{caught"}, {en: " {caught}"}, {en: "{caught} "}, {en: "{caught}\n"}, {"gone": "x"}):
            self.assertEqual(len(words.wrong({"screen": bad}, texts)), 1, bad)
        for bad in ({"status line": {spent: "%s"}}, {"menu bar": {"Quit": "%s"}}, {"scren": {}}):
            self.assertEqual(len(words.wrong(bad, texts)), 1, bad)

    def test_another_language(self):
        """A made-up one goes through every screen. What isn't translated yet is in English."""
        words = self.words()
        with tempfile.TemporaryDirectory() as home:
            shutil.copytree(CODE, Path(home, "src"), ignore=shutil.ignore_patterns("__pycache__"))
            texts, path = words.collect(Path(home, "src")), Path(home, "src", "locales", "xx.json")
            made = {en: re.sub(r"\S(?:.*\S)?", lambda m: f"«{m[0]}»", en) for en in texts["screen"]}
            made["orphan"], made["why is it slow?"] = "verwaist", ""
            words.write(path, {"screen": made, "search": {"port": "hafen"}}, texts)
            book = words.read(path)
            self.assertEqual((book["screen"], book["search"]["port"], words.wrong(book, texts)), (made, "hafen", []))
            with mock.patch.dict(globals(), HERE=Path(home)):
                text = self.run_in(self.SCREENS.replace("(44, 14)", "(60, 16)"), BOWLTOP_LANG="xx-YY.UTF-8")
                found = self.run_in("from src.app import App, DemoSource\napp = App(DemoSource(), 110, 32, demo=True, seed=3)\napp.receive(app.source.sample())\nfor q in ('verwaist', '«server»', 'orphan'):\n app.query = q\n print(len(app.matches()))", BOWLTOP_LANG="xx")
        self.assertIn("«Don't kill»", text)
        self.assertIn("why is it slow?", text)
        self.assertNotIn("«why is it slow?»", text)
        self.assertEqual([line for line in text.splitlines() if re.search("[가-힣ㄱ-ㅎ]", line)], [])
        orphans, servers, same = map(int, found.split())
        self.assertTrue(orphans and servers and orphans == same, found)

    def test_a_broken_language_file(self):
        """English is shown instead, and one saved by Notepad works."""
        from src import lang
        with tempfile.TemporaryDirectory() as home, mock.patch("src.lang.LOCALES", Path(home)):
            for text, want in (("", {}), ('{"screen": {"a', {}), ("[]", {}), ('{"screen": []}', {}), ('\ufeff{"screen": {"a": "b"}}', {"screen": {"a": "b"}}), (None, {})):
                Path(home, "xx.json").write_text(text, "utf-8") if text is not None else Path(home, "xx.json").unlink()
                self.assertEqual(lang.book.__wrapped__("xx"), want, text)

    def test_english_is_read_from_its_file(self):
        """What the file says is shown, not what the code calls it. It also stands in for what another language lacks."""
        with tempfile.TemporaryDirectory() as home:
            shutil.copytree(CODE, Path(home, "src"), ignore=shutil.ignore_patterns("__pycache__"))
            page = Path(home, "src", "locales", "en.json")
            page.write_text(page.read_text("utf-8").replace('"orphan": "orphan"', '"orphan": "left behind"'), "utf-8")
            Path(home, "src", "locales", "xx.json").write_text('{"screen": {"orphan": ""}}', "utf-8")
            with mock.patch.dict(globals(), HERE=Path(home)):
                for code in ("en", "xx"):
                    self.assertIn("left behind", self.run_in("from src.procs import ORPHAN; print(ORPHAN)", BOWLTOP_LANG=code), code)

    def test_which_language(self):
        from src.lang import asked, choose, system
        with mock.patch("src.lang.LANGS", ("ko", "en", "pt", "pt_br", "zh_tw")):
            self.assertEqual([choose(x) for x in ("ko_KR.UTF-8", "ko", "kok-IN", "pt-BR", "pt_PT@euro", "zh_TW.Big5", "zh-CN", "C", "", "fr")], ["ko", "ko", "en", "pt_br", "pt", "zh_tw", "en", "en", "en", "en"])
        self.assertEqual([asked(a.split(), e) for a, e in (("--lang en", {}), ("--demo --lang=ko", {"BOWLTOP_LANG": "en"}), ("--demo", {"BOWLTOP_LANG": "en"}), ("--lang", {}))], ["en", "ko", "en", ""])
        self.assertEqual(system({"LC_ALL": "ko_KR.UTF-8", "LANG": "en_US.UTF-8"}), "ko_KR.UTF-8")
        with mock.patch("src.lang.MAC", False), mock.patch("src.lang.WINDOWS", False):
            self.assertEqual([system(e) for e in ({"LANG": "ko_KR.UTF-8"}, {"LC_MESSAGES": "en_US.UTF-8", "LANG": "ko_KR.UTF-8"}, {"LC_ALL": "C", "LANG": "ko_KR"}, {})], ["ko_KR.UTF-8", "en_US.UTF-8", "ko_KR", "en"])
        with mock.patch("src.lang.MAC", True), mock.patch("src.lang.WINDOWS", False), mock.patch("src.lang.subprocess.run") as run:       # Korean if the system is Korean, even when LANG is en_US
            for said, want in (('(\n    "ko-KR",\n    "en-KR"\n)\n', "ko-KR"), ('(\n    en\n)\n', "en"), ("", "en_US.UTF-8")):
                run.return_value.stdout = said
                self.assertEqual(system({"LANG": "en_US.UTF-8"}), want)

    def test_finds_while_typing(self):
        app = App(DemoSource(), 110, 32, demo=True, seed=3)
        app.receive(app.source.sample())
        app.key("/")
        for typed in ("orph", "orphan", "고아"):
            self.assertEqual({p.trouble for p in app.search(typed)}, {"고아"}, typed)

    SCREENS = """
import sys, time
from src import procs
from dataclasses import replace
from src.app import App
from src.procs import DemoSource
from src.only import parse
from src.tape import Tape
def look(app, what):
    text = "\\n".join("".join(c for c, _ in row) for row in app.draw().cells)
    print("##", what, "\\n" + text)
past = Tape.rehearse                                             # Making up the past is slow, and most screens don't show it
Tape.rehearse = lambda *a: None
for cols, rows in ((80, 24), (130, 40), (44, 14)):
    for demo in (True, False):
        for keys in ("", "tab", "tab x", "tab f", "tab t", "tab b", "tab s", "tab c", "tab p", "tab o", "x", "x space enter", "x a enter", "x a enter y", "w", "?", "d", "/", "/ b u s y", "/ d i s k", "/ m e m o r y", "/ z q z q", "o", "o z q z", "o z q z enter", "r", "r left left", "-", "- - - -", "+ + + + +", "space", "g"):
            app = App(DemoSource(), cols, rows, demo=demo, seed=3)
            app.receive(app.source.sample())
            if keys[:1] in ("", "r"):
                past(app.tape, app.world.sample, time.time())
            for _ in range(12):
                app.tick(0.1)
            app.receive(app.source.sample())
            for key in keys.split():
                app.key({"space": " "}.get(key, key))
                app.asked_at -= 1
                look(app, keys)
                app.message_until = 0
            look(app, keys)
app = App(DemoSource(), 160, 40, demo=True, seed=3)
app.receive(app.source.sample())
for p in app.everyone():
    app.show(p)
    look(app, p.name)
    print(app.source.protected(p, app.everyone()), app.warning([p]))
"""

    def test_every_screen(self):
        text = self.run_in(self.SCREENS, BOWLTOP_LANG="en")
        self.assertIn("Don't kill", text)
        self.assertIn("Family tree", text)
        self.assertEqual([line for line in text.splitlines() if re.search("[가-힣ㄱ-ㅎ]", line)], [])

    def test_words_only(self):
        for args in (["--help"], ["--why", "--demo"], ["--photo", "--demo"], []):
            self.assertNotRegex(self.run_in("", str(HERE / "bowltop.py"), "--lang", "en", *args), "[가-힣]", args)
        code = """
from dataclasses import replace
from src.procs import LOOPING, DemoSource, Sample
from src import why
s = DemoSource().sample()
ps = [replace(p, net=(3e6, 0), disk=(9e8, 9e8), gpu=50.0) for p in s.procs]
for cores in (1, 400):
    for tight in (0, 1, 2):
        for r in why.reasons(Sample(ps, 1, 2, 0.97, tight, 2, True, (("web", LOOPING),)), {ps[0].school: 900}, cores, {p.key: 900 for p in ps}):
            print(r.what, r.tip)
print(*why.CHORES.values())
"""
        text = self.run_in(code, BOWLTOP_LANG="en")
        self.assertIn("docker logs web", text)
        self.assertNotRegex(text, "[가-힣]")

    def test_korean_lives_in_its_file(self):
        """The code holds no Korean to show, and nothing is missing from the file that does."""
        import ast
        words = self.words()
        for code in ("en", "ko"):
            book = words.read(CODE / "locales" / f"{code}.json")
            self.assertEqual([key for part, keys in words.collect().items() for key in keys if not book[part].get(key)], [], code)
        hangul = "[\uac00-\ud7a3]"                              # Whole letters. Single ones are the keys of the Korean keyboard
        for path in sorted(CODE.glob("*.py")):
            self.assertEqual([n.value for n in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(n, ast.Constant) and re.search(hangul, str(n.value))], [], path.name)
        for name in words.NATIVE.values():
            self.assertEqual(re.findall(hangul, (CODE / name).read_text("utf-8")), [], name)
