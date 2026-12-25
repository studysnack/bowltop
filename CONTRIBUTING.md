# Contributing

Bug reports, ideas and pull requests are welcome, in English or Korean. 한국어로 쓰셔도 됩니다.

The most useful thing right now is a report from a **real Windows PC** or a **Linux desktop**. The tests pass on both, but nobody has seen the real screen there yet, only in Wine and in containers.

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
- Text on the screen is written in both languages: `tr("한국어", "English")`. If you only know one, write that one and say so in the pull request.
- A new fish needs two drawings, one in `fish.py` and one in `quad.py`, because terminals differ in how fine they can draw.
- Look at the screen at 80×24 too. English text is longer and runs out of room first.
- Keep movement and color low. Color always means something: orange is busy, blue is network.

If you are planning something big, open an issue first so we can talk about it.

[`AGENTS.md`](AGENTS.md) has the details: how the drawing works, what differs between systems, and mistakes already made once.
