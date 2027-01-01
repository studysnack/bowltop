# bowltop development notes

A terminal aquarium where running processes swim as fish. How to use it and what it does are in [`README.md`](README.md) (Korean: [`README.ko.md`](README.ko.md)). This file holds only what you need to know to change the code.

- Runs on macOS, Linux and Windows. Python 3.9 or later, standard library only. The menu bar aquarium of the Mac is Swift, the tray one of Linux and Windows is Python, and the status line aquarium is C.
- The name is **bowltop**, and both `bowltop` and `bowl` are commands. The top left of the screen and notifications say `bowltop` too. When Korean text refers to the thing itself, it says "어항" (aquarium).
- **Write comments, docstrings and this file in English.** Text on screen is written in both Korean and English (see "Languages").
- The README is in English by default (`README.md`), with a link to Korean at the top. Change both when you change one. Don't claim that something works if it hasn't been run.
- Instructions live only in this file. `CLAUDE.md` just loads it. If `CLAUDE.local.md` exists (notes kept only on this computer), read it as well before starting.
- The only `.md` files committed are the exceptions listed in `.gitignore`. To commit a new one, add it there.

## Design principles

- **Restraint.** Small fish, eyes of a single dot. Big eyes look scary, and even a round pearl looks like an eye when drawn large.
- **Spare the movement.** Shimmering braille and lots of movement hurt the eyes. That is why the art uses solid blocks, and new movement is added only when it is really needed.
- **Show state through looks.** Orphans carry a lantern, stopped ones are in ice, and those busy for long sweat.
- **Use color only when it means something.** Orange is busy or selected, blue is network, sand is disk, purple is GPU, yellow is caution.
- **It must be possible to cut down when things get complicated.** `o` (show only this) does that.
- No gradients, no line drawings made of letters (ASCII art), no blobs of pastel.
- Korean on screen is short and easy, in the polite 해요 style. **Say plainly what happens, without metaphors.** Use "끄기" and "꺼도 될 만한 것" instead of "낚기", "그물", "건질 것"; "잠깐 멈추기" instead of "얼리기"; "끄지 않기" instead of "놓아주기"; "끝난 프로그램" instead of "일지"; "지난 시간" instead of "되감기". Names inside the code (`net`, `iced`, `diary`) keep the old words. Keep words developers already use as they are (context, GPU, Spotlight, 프로세스 트리); don't translate them by force.
- **Many features, but never cluttered.** The hints at the bottom hold only about six common keys, and the rest go into `?` by group. To add a new key to the hints, take one out.

## Terminals and dots

Terminals differ in which dots they can draw. When fixing something on screen, first find out which terminal it is. `pick()` in `dots.py` looks at the terminal and chooses the kind of dot.

| `--dots` | Terminal | One cell | Screenshot option | Art |
|---|---|---|---|---|
| `solid` | Ghostty 1.2 and later | 2 wide × 4 high | (default) | `fish.py` |
| `sixth` | iTerm 3.7 and later | 2 × 3 | `--iterm` | `fish.py` |
| `quarter` | The Mac's own Terminal and everything else | 2 × 2 | `--quarter` | drawn separately in `quad.py` |
| `braille` | Only when chosen by hand | 2 × 4 fine dots | `--braille` | `fish.py` |

- `quarter` is still computed with 4 dots of height, then set in vertical pairs (`dots.COARSE`, `dots.even`). `z`, `♪` and sparkles would turn to mush, so they are real characters.
- Bubbles, specks and sweat in `quarter` are characters (`°•'`). As blocks they looked like crumbs.
- The sand and the surface are single lines of dots. Filling the sand in and turning the surface into thin line characters was tried and undone. Don't change it again.
- Moss (`fish.moss`) grows only along the top edge of the back. Dots in the middle of the body look like eyes.
- Don't use SGR 7, which swaps colors. On terminals with a see-through background, only the swapped cells may look stained (a guess, not verified).
- In `quad.py`, `+` marks the light parts (belly, stripes). Patterns made of holes make the body look broken. Put the eye where the rows right above and below are filled.
- A new character or shape has to be drawn in both `fish.py` and `quad.py`. `test_quarter_art` compares their sizes.
- The status line aquarium has only two kinds: Ghostty's dots, and quarter blocks everywhere else (`BIG4`, `SMALL4`, `CRAB4` in `line.c`). Its water uses `▂▄▆`.
- Never write the number 4 for the dots in a cell's height; use `dots.TALL`. If `lru_cache` keeps a picture that depends on the kind of dot, add `@dots.redraw` too.
- Some signs (`↓`, `↑`, `●`) come from the Korean or Japanese font on Linux and are drawn over the next cell, though they count as one. Leave a space after them.
- GNU screen holds `Esc` back until the next key while the mouse is on, so the mouse stays off in there (`STY`). In tmux everything works.
- An input method (Korean, Japanese, Chinese) draws the letter being put together at the cursor, even a hidden one, and the terminal sends nothing until it is done. So every frame ends by leaving the cursor in an empty place, or where one types (`Canvas.rest`). A letter that arrives this way has everything sent again.
- Terminals disagree on how wide emoji and rare letters are. After one of those (`steady` in `draw.py` says which are safe) the cursor is placed again, so nothing behind it shifts.
- Ctrl+S, Ctrl+Y and the like belong to the terminal itself, so `borrow` in `term.py` turns that off. Ctrl+\ quits and gives the screen back.
- `parse_keys` has to swallow every control sequence whole, known or not. What is left over would count as keys.
- One cell holds at most two colors, text and background.
- Colors are chosen for a dark background. For a light one, `sunlit` in `draw.py` changes them just before sending, so drawing code never asks which it is. The terminal is asked for its background (`ASK`), and the answer arrives among the keys: `parse_keys` must swallow all of it, because it holds letters such as `f`. Not asked on Windows. Seen working in a white GNOME Terminal.

## Languages

- Every language is one file, `src/locales/en.json` and `ko.json` for now. The code names a text by its English, as in `tr("English")` (`lang.py`), and shows what the file says. A test fails if Korean is written into the code again. It is decided once at startup and doesn't change while running. The order is `--lang`, `BOWLTOP_LANG`, then the system language. On a Mac the system settings win even when `LANG` is English.
- To change only how the English reads, change `en.json`. The name in the code may stay. What a language lacks shows in English. Where one English text needs two translations, `tr("paused", "container")` looks up `paused [container]`. After adding a text or changing its name, run `python3 tools/words.py ko` and fill in what is empty: `en.json` fills itself. A changed name counts as a new text, and its old Korean is dropped and printed. `python3 tools/words.py ja` makes a new language. Nothing else has to change, packages included.
- Why JSON: it is data, so a translation from a stranger runs nothing, translation tools read it, and Python 3.9 does too without compiling it first as gettext needs.
- So values go in by name: `tr("port {port}", port=80)`, never `f"..."`. Words that change with a condition get a `tr` each, because other languages put them elsewhere. A test sends a made-up language through every screen.
- State names (`ORPHAN` and so on) are constants in the current language, so compare with the constants. Never compare with the words written out. Search understands every language there is (`also`): it takes the words on screen and `search` in the language files.
- `src/bar/bar.swift` and `src/line/line.c` have a `tr` too, and their words are in the same files. The menu bar one reads the file that `BOWLTOP_WORDS` names. The status line one has them compiled in from `src/line/words.h`, which `tools/words.py` makes: never change that one by hand.
- English is longer. Always look at 80×24 with `BOWLTOP_LANG=en`. In the guide, two different animals in one picture each get their own name, and the second line tells about both. Captions there fit up to 15 cells, the second line shown in roomy windows up to 22, and help up to 18. At 60 columns a help entry of 18 cells touches the next one, so keep it to 17; a test checks both languages.
- The `English` tests open every screen in English and check that no Korean is left.

## Operating systems

Calling `RealSource()` gives the right one of `mac.py`, `linux.py` and `windows.py`. Screen code doesn't mention `sys.platform`; whatever differs goes into those three. `term.py` takes care of the terminal.

- **Linux**: reads `/proc`, and runs other programs only for sound (`pactl`), sleep (`busctl`, only when the list of locks changes) and NVIDIA chips (`nvidia-smi`, only while something has the chip open, because asking wakes a sleeping one). AMD and Intel chips tell through `fdinfo`. When a browser plays a video, the desktop may hold the lock without naming it, so nothing is shown. Network use comes from asking the kernel about each TCP connection (`flows`); UDP has no such count. With `--udp` the user lets a helper (`src/line/udp.c`) watch packet headers and count bytes for each port. Only the helper gets `CAP_NET_RAW`, and it gives it up once its socket is open. Building it again loses the permission, so it isn't built again by itself after an upgrade: keep what it says to bowltop the same. What a Flatpak app says its PID is holds only inside its sandbox, so `speaker` checks the name too. Orphans may be adopted by `systemd --user` rather than PID 1, and healthy apps live under it too, so they are told apart by cgroup name (`cared`). Slowing down (nice) can't be undone without admin rights, so it asks first (`sticky`).
- The old Windows console draws `·`, `…`, `●` and the like two cells wide when its font is Korean, Japanese or Chinese. `Console.too_wide` tries each one at startup, and `Painter` sends a one-cell stand-in instead (`STAND_IN` in `draw.py`). A new character of that sort needs one there; a test checks. Wine counts even Korean as one cell, so it can't show this.
- **Windows**: asks system functions through `ctypes`. The graphics chip and sound are in `senses.py` (PDH and COM); the network is `carried`, a function that isn't in the documents and that older Windows may lack. It counts what stays inside the computer too. Docker is asked through a named pipe (`Pipe`) with a time limit, because one that is only starting takes the call and never answers. All of it works without admin rights and hides itself when it fails, to be asked again a minute later. Wine lists no sounds of programs, so only real Windows can show that. When a parent ends, its number stays on the child and another process may take that number, so birth times are compared. There is no signal that asks a program to quit, so it sends `WM_CLOSE` if there is a window and otherwise kills at once. Power per program is a guess (`guessed`, shown as `~40W`): `Meter` reads what the whole processor draws from the `Energy Meter` counters, and `Bill` splits it by CPU use after learning what it draws at rest. Measured on an i9-10900K, one core drew 11 to 16W with four busy, depending on the work, and less each with ten busy. Who keeps the computer awake is told only to administrators: `SetThreadExecutionState` leaves no trace of who called it, and an unused power request looks the same as a used one. So `--awake` adds a task of the system that runs `powercfg /requests` and may be started by any user of the computer (`allowing` in `install.py`). What is run with admin rights asks Windows where its folders are and believes nothing in the environment, because any program of the user can change that. The answer holds only paths, so `awake` names nobody when several programs share one. All of it was seen on Windows 11 on 2027-01-02, and an ordinary user could neither change the task nor write to its folder. Nothing of ours may ever run in it, and its folder must stay one that only administrators can write to. Healthy apps often have no parent, so only shells and scripts without a window count as orphans. When its window closes, Windows ends the process as soon as the handler returns, so `guard` in `term.py` puts things back inside the handler. Windows freezes Store apps by itself, but only those in an app container (`boxed`).
- What reads a pipe on Windows takes it for the console's code page, so `spoken` in `term.py` prints in that. Files and Git Bash get UTF-8.
- **The status line on Windows** (`os_windows.h`). Few Windows computers have a compiler, so `packaging/line.py` makes the exe with Zig for the zip and the PyPI package, and `line` copies it out (`liner`). A git checkout has none. Each AI hands the command to another shell: Claude Code to Git Bash, or PowerShell without it; Antigravity and Qwen Code to `cmd`, says their documentation. No quoting works in all of them, so `calling` writes a path that needs none. In Git Bash a shell that turns into another program starts anew without a parent, as in `npm run dev`. Its family is found through the console they share (`adopt`), and `mark` in `windows.py` doesn't call it an orphan. Commands Claude Code runs come in three shapes, seen in 2.1.358 on Windows 11 (`command` in `line.c`): a shell that reads a snapshot, a shell opened ahead of time (`__CLAUDE_MARK_PATH`), which counts only once a script or something other than a shell runs under it, and a PowerShell with `__claudeCodeScript`, with a `cmd` in between. That `cmd` has `/q` only when it was opened ahead of time, and then the same holds, so `Start-Sleep` alone doesn't show in one. Its own helper is a PowerShell with `-EncodedCommand` and is left out.
- If the window closes, a signal ends it, or it dies from an error, there is nowhere to explain how to undo things. So it puts back what it paused or slowed by itself (`App.restore`).
- What `--bar` and `--line` build goes into `~/Library/Application Support/bowltop`, on Linux `~/.local/share/bowltop`, on Windows `%LOCALAPPDATA%\bowltop`. Nothing is written to the install folder. With brew, that folder disappears on upgrade. After an upgrade bowltop builds the status line aquarium again by itself (`renew`), but not when run from a git checkout, so testing never replaces the one in use.

- **The tray** (`--bar` on Linux and Windows). `Tray` in `tray.py` measures in a thread and makes the rows, and each system's part only draws and tells which row was clicked. An icon is 16 to 48 pixels, so it holds the water and one fish, and it changes at most a few times a second because every new picture costs the panel work. Killing takes a second row in a branch, after "don't kill". Python has no D-Bus, so `tray_linux.py` speaks the little that is needed (`StatusNotifierItem` and `com.canonical.dbusmenu`). Each row keeps its number for good: a menu may be open while the list changes, and a click must mean the row that was seen. The panel asks about the icon before it answers the registration, so never wait for that answer. Its version is asked as well, so `--bar` after an upgrade replaces the old one. A row for a server closes what started it, and then the server too if that is still there (`follow`, also in `bar.swift`): a shell may end without telling it. On Windows the window is hidden but not message-only, or it wouldn't hear that Explorer has started again. Adding an icon that is already there fails, so `paint` always tries to change it first.

## Must keep

- **Never kill a real program while testing.** When mashing keys or testing kill, always start with `--demo`. Tests that really kill something only touch processes they started themselves.
- Don't commit or push until the user asks for it.
- Closing `npm run dev` or something left behind asks what is under it to quit as well, if it is still there 1.5 seconds later (`App.follow`). Nothing else takes others along by force.
- Always ask before killing, with "don't kill" as the default. System processes, other users' processes and the terminal the aquarium runs in can't be killed (`RealSource.protected`). The PID and start time are checked again right before sending.
- What counts as a server left behind is in two places as well: `mark_orphans` and `forgotten` in Python, `Meter.forgotten` in `bar.swift`. Change both. Databases are left out, because they may be left running on purpose.
- The Mac's protected list is in two places, `procs.py` and `bar/bar.swift`. On Linux and Windows it is `DESKTOP` and `CORE`. A test checks that they match.
- While testing, don't open terminal windows, capture the screen or make sounds. To see the screen, draw it with `tools/shot.py`.
- `--line` changes the settings of an AI, such as `~/.claude/settings.json`. Users turn it on themselves, so don't turn it on for testing. `--claude` is the old name of `--line claude`.
- How to start a program again is noted while it is alive (`App.remember`), because nobody can tell once it has ended.
- Copying a command (`c`) must never give one that means something else when pasted. If it can't be kept exact, refuse (`command` in `procs.py` and `windows.py`).
- Say "copied" only when a tool on this computer did it (`copy` in `term.py`). Asking the terminal (OSC 52) is the fallback for ssh. GNOME Terminal, iTerm by default and tmux ignore that without a word.
- Keep `--demo`. First-time users, the README pictures and kill tests all use it. The drawing code is the real one and only the processes are fake. Most of them stay idle, as on a real computer.
- README pictures are taken only with fake processes. `shot.py --real` would show the programs in use right now.

## Adding a bottom panel

- Make hints with `App.hints` and the start of list rows with `App.pointer`. That also creates the places to click (`zones`).
- Pass keys the panel doesn't use to `App.pass_on`. Keys in `ANYWHERE` must work right away in every panel. The exceptions are panels where you type (`/`, `o`) and the confirm panel, and when looking back only the keys for looking work.
- Messages (`say`) don't cover the buttons at the bottom. Clicking an empty part of a panel or a message doesn't lose the selection (`edge`).
- Never leave "show only this" without asking. If something outside is picked, show it as well.
- In the confirm panel, clicking a row only picks it. Never make a single click kill.
- Fish put in `lit` in `draw` turn white, and the aquarium moves up by itself if the panel hides them.

## Map of the code

The code is in `src/` and the tests are in `tests/`. `bowltop.py` at the root is only a few lines that start it. In the table below, every `.py` without a folder is in `src/`.

- Inside, import with a dot, as in `from .procs import Proc`. Tests and `tools/` use `from src.procs import Proc`. `mock.patch` also takes `"src.procs.…"`.
- Installed from a package, the layout is the same (`/usr/share/bowltop/bowltop.py` and `src/`).
- For pip and uvx, `pyproject.toml` maps the `src` folder to a package named `bowltop`. Imports inside use dots, so the code stays the same.

| File | What it does |
|---|---|
| `app.py` | Screen, keys, bottom panels (`foot_*`), killing and the net (`suspects`, `others`, `catch`), command line options |
| `install.py` | What goes outside the main screen: building and placing the menu bar and status line aquariums, the UDP helper and the task for sleep (`--bar`, `--line`, `--udp`, `--awake`) |
| `procs.py` | Process reading shared by all systems (`RealSource`), choosing (`choose`, `gather`), checks before killing, fakes for practice (`DemoSource`) |
| `mac.py`, `linux.py`, `windows.py` | How each system reads and kills. `unix.py` holds the signals macOS and Linux share |
| `senses.py` | The graphics chip, sound, the microphone, power and who prevents sleep on Windows |
| `term.py` | Reading keys from the terminal, notifications, receiving signals |
| `lang.py`, `locales/` | The language of the screen, and the words of each one |
| `world.py` | Giving out places (`lanes`, `formation`), movement (`_move`), drawing (`draw`) |
| `draw.py` | Colors, character cells (`Canvas`), sending only changed cells (`Painter`) |
| `fish.py`, `quad.py`, `dots.py` | Character art and dots |
| `usage.py` | An AI's remaining context and limits. Reads only numbers, from the file the status line aquarium writes and from Codex session files |
| `tray.py`, `tray_linux.py`, `tray_windows.py` | The aquarium in the tray (`--bar` on Linux and Windows): what is shared, then each system's part |
| `only.py` | Show only this, the family tree, waiting for something to start |
| `tape.py` | Looking back. Written only to memory, every 5 seconds (about 13 MB for 6 hours) |
| `why.py`, `diary.py`, `guide.py`, `season.py` | Why slow, ended programs, the picture guide, what sits on the floor (a treasure chest that lets out bubbles when clicked, the tree 12/15 to 12/25) |
| `packaging/` | Packages. See "Release" below |
| `tools/` | Language files (`words.py`), screens as pictures (`shot.py`, `render.py`), README pictures (`readme.py`), key mashing (`shake.py`), measuring (`measure.py`) |
| `src/bar/`, `src/line/` | The menu bar aquarium (Swift) and the aquarium for AI status lines (C, `--line claude`, `agy`, `copilot`, `qwen`). Compiled on first use. `udp.c` is the helper of `--udp`. What `line.c` asks the system is in `os_mac.h`, `os_linux.h` and `os_windows.h` |

No history is saved to files. The list of ended programs and the past are gone once it quits.

## Checking a change

Tests are split by subject, one file each in `tests/`. What they share is in `common.py`, which has to be imported before anything from `src`.

```bash
python3 -m unittest tests.test_language          # only one subject
python3 -m unittest                  # 474 tests, two or three minutes. Running two at once makes test_real_children fail, because each counts the other's processes
/usr/bin/python3 -m unittest         # also on the 3.9 that comes with the Mac
uv run tools/shot.py out.png 120x30 --quarter --seconds 9 --keys "x down space"    # as seen in the Mac's own Terminal
uv run tools/sheet.py sheet.png 2 a.png b.gif@0.5                                  # several pictures in one
python3 tools/shake.py 30 1          # mashes random keys, always with --demo
python3 tools/measure.py noise       # how noisy it is to the eye
python3 tools/measure.py crowd --dots solid      # overlapping fish
python3 tools/measure.py cost        # CPU and memory
```

- Look at 80×24, 120×30 and 180×48, and at `?` (guide), `r` (look back), `t` (family tree) and `x` (kill list) as well.
- Reference for `noise` (real processes, 110×32): about 500 cells changing per second, 11 flickering, 28 text cells. Before movement was reduced it was 2239, 78 and 301. Real processes vary from moment to moment, so leave out `--real` when comparing before and after a change.
- `crowd` is 0 pairs in `solid` and `quarter`. In `sixth`, 4 pairs overlap by one row at 80×24.
- `cost` is about 7% of one core and 50 MB at 120×36.
- Check Linux with Docker: `docker run --rm --init -v "$PWD":/app:ro -w /app -e PYTHONDONTWRITEBYTECODE=1 python:3.13-alpine python3 -m unittest`
- Windows was tried on a Windows 11 PC on 2026-12-26, in Windows Terminal and in the old console with a Korean font: real processes, clicks, resizing, pausing, slowing, closing the window, notifications, and disk, network, GPU, sound and microphone use against known amounts, and Docker Desktop being on, off and starting.
- The Windows screen can also be checked with Wine in a container: Wine 12 on `debian:sid-slim`, with Python for Windows ARM (the embed zip from python.org, with `python312._pth` deleted), run with `LANG=C.UTF-8`. For building packages, `pythonarm64` from nuget is easier because it includes pip. Wine 10 in Debian 13 hangs while starting on an M5. Wine has no command line lookup, thread states or disk amounts, so it can differ from real Windows.
- `.github/workflows/test.yml` runs the tests on all three systems for pushes to main and for PRs, with Python 3.9 and 3.15. All of them passed on 2026-12-25. Its computers differ from a real one: Linux runs everything inside a systemd service, macOS is a virtual machine without power readings, and both can be slow, so don't measure time only once. They also have only 3 or 4 cores, and the made-up past of `--demo` has other waves there, so fix `os.cpu_count` in tests that look at it.
- The tray was tried on a Windows 11 PC on 2026-12-28, over remote desktop at 100% scaling with a dark taskbar: its menu, killing, slowing, the pip and zip installs, and an hour at 0.3% of a core and 30 MB. After Explorer started again the icon came back but stood still. That was fixed, and seen to work there after two restarts. Not seen: a light taskbar, other scalings, logging off.
- Real npm is worth trying on each system, because it calls itself something else on each: on a Mac the process is named `npm run dev`, on Windows it is `node`. Tests with made-up processes missed that once.
- Leftover `__pycache__` can mix in old art. If something looks odd, delete it and look again.

The README pictures are in `pictures/`, and all but the menu bar one (`bar.png`) are made again with this command. Run it when the look of the screen changes. It takes a few minutes.

```bash
uv run tools/readme.py               # all of them
uv run tools/readme.py demo why      # only some: banner social fish demo guide why only rewind line
```

- The banner loops every 12 seconds without a seam. If you change its movement, make it divide evenly into `LOOP`.
- GIFs are written by hand (`film`). Dots equal to the previous frame are left clear, which makes them about a sixth of the size ffmpeg gives.
- Leave out seasonal things such as the tree. The pictures are seen all year round.

## Release

The version is written in one place, `VERSION` in `src/__init__.py`, and `CHANGELOG.md` gets a section with the same number (`## 0.1.0`). That section becomes the release notes. Pushing a `v<version>` tag makes `.github/workflows/release.yml` test on three systems, build the packages and upload them as a **draft**. The owner publishes it. How the owner gets it to each place is not in this repository.

| File | What it does |
|---|---|
| `packaging/build.sh` | Source tar.gz, deb and rpm into `dist/`. Works on a Mac too, as long as there is Docker |
| `packaging/nfpm.yaml`, `*.sh` | What goes in the deb and rpm. Installs into `/usr/share/bowltop`, with `/usr/bin/bowltop` and the link `bowl` |
| `packaging/windows.py` | A zip that runs without Python, made with PyInstaller. `bowltop.exe` and `bowl.exe` share `_internal` |
| `packaging/line.py` | The status line aquarium for Windows, ready-made. Called by `windows.py` and `pypi.sh` |
| `packaging/bowltop.rb` | Template for the brew formula. `publish.py` below fills in the address and checksum |
| `packaging/debian/`, `ppa.sh` | Source packages for the Ubuntu PPA |
| `packaging/ppa.py` | Signs those packages (`--sign`, run it in your own terminal) and uploads them (`--send`) |
| `packaging/bowltop.spec`, `.copr/` | What Fedora Copr uses to build the rpm |
| `pyproject.toml`, `packaging/pypi.sh`, `.github/workflows/pypi.yml` | The PyPI package. Built, tried on three systems and uploaded when a release is published. PyPI never takes the same version twice |
| `packaging/publish.py` | The filled-in formula and winget manifest into `dist/publish/` |
| `packaging/winget.py`, `.github/workflows/winget.yml` | Tests the winget manifest on real Windows, then submits it |

- winget starts each program with no terminal and no options, and takes any exit code but 0 for a broken one. That is why bowltop prints its help then.
- A new module in `src/` goes into the packages by itself. If you add another folder inside it, change `nfpm.yaml`, `bowltop.spec` and `debian/rules`. If a file that isn't `.py` is needed at run time, change all of `build.sh`, `nfpm.yaml`, `bowltop.rb`, `windows.py` and `pyproject.toml`.

## Traps already stepped on

- Asking macOS `ps` for the `tty` column doubles its CPU use. Use `tdev`.
- `nettop` spins at 80% CPU if its standard input is `/dev/null`. Give it an open pipe.
- Memory from `ps` can be far below the real amount. Use the footprint from `proc_pid_rusage`, the same as Activity Monitor.
- The words from `KERN_PROCARGS2` are followed by environment variables. Skip only the padding to 8 bytes, or an empty first word shifts everything and secrets leak in.
- Helper processes are started by `launchd`, so their parent isn't the app. The undocumented `responsibility_get_pid_responsible_for_pid` finds the app.
- `gitstatus` from powerlevel10k looks like an orphan but isn't one.
- `bar.swift` is compiled on the user's Mac, and older Swift gives up on a long expression that a newer one takes. Join lists of rows one by one. To find slow ones: `swiftc -typecheck -Xfrontend -warn-long-expression-type-checking=60 src/bar/bar.swift`.
- Shells ignore SIGTERM, so SIGHUP is sent first. Frozen ones get SIGCONT too.
- `tools/shot.py` fakes the passing of time. Features that use the real clock, such as the list of ended programs, have to be checked by really running it.
- The aquarium doesn't count children it started itself. Start test processes through a shell.
- A fish that is outside its zone, overlaps another or has no name tag must not rest. Otherwise fish stay stuck overlapping for a long time.
- Always linking parents and children with dotted lines was tried and removed. With more than a few fish it looked like bubbles.

## Not yet seen with our own eyes

- Power on Windows with an AMD or ARM processor, on a laptop, or on Windows 10.
- `--line` on Windows in anything but Claude Code. There, the tank, context, a server and its port were seen on 2026-12-26. So were commands in a shell opened ahead of time and in its PowerShell tool.
- `--line` in the real Claude Code on Linux. Only the program itself and turning it on and off were tried there.
- `--line` in the real Antigravity CLI and Copilot CLI, and in Qwen Code on a Mac. Recorded output showed both rows and all colors in Qwen Code 0.31.1 on Linux. Left out on purpose: Cursor's CLI, where a status line of your own hides the one that shows what it may do without asking, and Grok, which has room for one row only.
- Korean being put together in a real terminal. Only checked that the cursor rests in an empty place after every frame.
- How `quarter` looks in the Mac's own Terminal. Only checked, under the same conditions, that no braille comes out.
- How `sixth` looks in iTerm.
- The opened menu of the menu bar aquarium. Only seen as an image file.
- The tray on a real Linux computer. On virtual screens in containers it was seen in GNOME Shell (with the AppIndicator extension), KDE Plasma, Xfce and Wine, where killing from the menu, opening the big aquarium and removing it were tried.
- GNOME and KDE themselves. An Xfce desktop on a virtual screen (Xvfb in a container) showed the screen in GNOME Terminal, Konsole and Xfce Terminal, and the notification arrived.
- GPU use on Linux. Only tried with made-up files and a made-up `nvidia-smi`.

## Worth trying next

- The smallest fish in `quarter` (two rows high) is still clumsy.
- Painting a water background. After seeing a sample with a blue background, it was decided to **ship the first release without one**. Don't add it without asking.
- Not done yet: new processes hatching from eggs, recording to a file and replaying, changing colors with a settings file, `NO_COLOR`.
- In big windows, different groups sometimes overlap.
