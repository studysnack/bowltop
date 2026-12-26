# Contributing

Bug reports, ideas and pull requests are welcome, in English or Korean. 한국어로 쓰셔도 됩니다.

The most useful thing right now is a report from a **Linux desktop with real speakers and a graphics card**. Sound and GPU use were only tried there with stand-ins.

## Reporting a problem

[Open an issue](https://github.com/studysnack/bowltop/issues/new/choose) and say which system and terminal you use. If the fish look wrong, the terminal is usually the reason. Your screen shows the names of your running programs, so hide what you don't want others to see.

For a security problem, see [`SECURITY.md`](SECURITY.md).

## Changing the code

The code is in `src/` and the tests are in `tests/`. `bowltop.py` at the top only starts it. There is nothing to install. bowltop uses only the Python standard library and has to run on Python 3.9. On Windows, type `python` instead of `python3`.

```bash
python3 bowltop.py --demo                              # fake programs, safe to kill
python3 -m unittest -k every_screen                    # only the tests with this in their name
python3 -m unittest                                    # all of them, a minute or two
uv run tools/shot.py out.png 80x24 --quarter --keys "x" # draw the screen into a picture
python3 tools/shake.py 30 1                            # press random keys in the demo (macOS and Linux)
```

Tests that don't fit your system are skipped, and GitHub runs all of them on macOS, Linux and Windows once you open a pull request. Only the picture tool needs something extra, [uv](https://docs.astral.sh/uv/), which fetches Pillow for it.

Set `BOWLTOP_LANG=en` or `BOWLTOP_LANG=ko` to see the screen in either language.

A few rules keep it safe and calm:

- **Try killing things only in `--demo`,** or on a process you started yourself.
- Killing always asks first, and the default answer stays "Don't kill".
- No new dependencies.
- Text on the screen is written in English in the code, as in `tr("port {port}", port=80)`, never as `f"..."`. Then run `python3 tools/words.py ko` and fill in the Korean in `src/lang_ko.py`. If you don't know Korean, leave it empty and say so in the pull request.
- A new fish needs two drawings, one in `fish.py` and one in `quad.py`, because terminals differ in how fine they can draw.
- Look at the screen at 80×24 too. English text is longer and runs out of room first.
- Keep movement and color low. Color always means something: orange is busy, blue is network.

## Adding a language

Each language besides English is one file, such as `src/lang_ko.py` for Korean. For Japanese:

1. `python3 tools/words.py ja` makes `src/lang_ja.py` with every English text in it. Codes look like `ja` or `pt_br`.
2. Fill in as many as you like. The empty ones show in English. Leave names in braces such as `{port}` as they are, and keep spaces at the ends. A `[note]` after the English only says where the text is used, so don't translate it. `SEARCH` at the bottom holds more words to find things by.
3. Add `"ja"` to `LANGS` in `src/lang.py`.
4. See it with `python3 bowltop.py --demo --lang ja`. Look at `?`, `w` and `x` in an 80×24 window, where room runs out first. A Korean or Chinese character takes two cells.
5. `python3 tools/words.py` says what is missing or would break the screen.

When the code changes later, run the first command again. It keeps your words, adds the new texts and drops those that are gone.

If you are planning something big, open an issue first so we can talk about it.

[`AGENTS.md`](AGENTS.md) has the details: how the drawing works, what differs between systems, and mistakes already made once.
