<p align="center"><img src="pictures/banner.gif" alt="bowltop" width="880"></p>

<p align="center"><b>Your running programs, swimming as fish in the terminal.</b><br>
Find the ones that were left behind or are eating your CPU, and close them.</p>

<p align="center"><b>English</b> · <a href="README.ko.md">한국어</a></p>

<p align="center"><a href="#install">Install</a> · <a href="#who-lives-in-the-tank">Who lives in the tank</a> · <a href="#keys">Keys</a> · <a href="#little-ones-for-the-status-line-menu-bar-and-tray">Status line and tray</a> · <a href="#what-works-where">What works where</a> · <a href="#questions">Questions</a></p>

<p align="center">
<a href="https://github.com/studysnack/bowltop/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/studysnack/bowltop/test.yml?branch=main&style=flat-square&label=tests&labelColor=282c34" alt="Tests"></a>
<a href="https://github.com/studysnack/bowltop/releases/latest"><img src="https://img.shields.io/github/v/release/studysnack/bowltop?style=flat-square&color=8799ab&labelColor=282c34" alt="Latest release"></a>
<img src="https://img.shields.io/badge/python-3.9%2B-8799ab?style=flat-square&labelColor=282c34" alt="Python 3.9 or newer">
<img src="https://img.shields.io/badge/macOS%20·%20Linux%20·%20Windows-8799ab?style=flat-square" alt="macOS, Linux and Windows">
<img src="https://img.shields.io/badge/license-MIT-8799ab?style=flat-square&labelColor=282c34" alt="MIT license">
</p>

![Finding a forgotten dev server and closing it](pictures/en/demo.gif)

## Install

```bash
brew install studysnack/tap/bowltop    # macOS
uv tool install bowltop                # macOS, Linux and Windows. pipx works too
```

Then start it. `bowl` is the same command, only shorter.

```bash
bowltop --demo    # fake programs, nothing real is touched
bowltop           # your real programs
```

<details>
<summary><b>Ubuntu, Debian, Fedora, Rocky</b></summary>

Ubuntu:

```bash
sudo add-apt-repository ppa:studysnack/bowltop
sudo apt install bowltop
```

Debian:

```bash
curl -fLO https://github.com/studysnack/bowltop/releases/latest/download/bowltop.deb
sudo apt install ./bowltop.deb
```

Fedora and Rocky. If `copr` is an unknown command, run `sudo dnf install 'dnf-command(copr)'` first.

```bash
sudo dnf copr enable studysnack/bowltop
sudo dnf install bowltop
```

</details>

<details>
<summary><b>Windows, without Python</b></summary>

Download the zip from [Releases](https://github.com/studysnack/bowltop/releases/latest), unpack it and run `bowltop.exe` in a terminal.

</details>

<details>
<summary><b>Just try it, without installing</b></summary>

With [uv](https://docs.astral.sh/uv/), one line is enough.

```bash
uvx bowltop --demo
```

Without uv, all you need is Python 3.9 or newer. On Windows, type `py` instead of `python3`.

```bash
git clone https://github.com/studysnack/bowltop && cd bowltop
python3 bowltop.py --demo
```

</details>

## What it's good for

| You want to know | Do this |
|---|---|
| Why is my computer slow? | <kbd>w</kbd> names the reason and the program |
| What is holding port 3000? | `bowl 3000` or `bowl localhost:3000`, or <kbd>/</kbd> and then `3000` |
| What did I leave running? | <kbd>x</kbd> lists orphans, forgotten servers and nonstop programs first |
| Can it tell me without opening it? | `bowltop --bar` stays by the clock, with a yellow light when a server was left behind |
| What kept the fan on a minute ago? | <kbd>r</kbd> goes back in time |
| Is my build done? | pick it and press <kbd>b</kbd> to be notified |
| Too many fish? | <kbd>o</kbd> shows one program and what runs under it |

## Who lives in the tank

<table>
<tr>
<td align="center" width="25%"><img src="pictures/fish/fish.gif" width="130" alt="fish"><br><b>Fish</b><br>An ordinary program</td>
<td align="center" width="25%"><img src="pictures/fish/octopus.gif" width="130" alt="octopus"><br><b>Octopus</b><br>An AI such as Claude Code</td>
<td align="center" width="25%"><img src="pictures/fish/crab.gif" width="130" alt="crab"><br><b>Crab</b><br>A server with an open port</td>
<td align="center" width="25%"><img src="pictures/fish/seahorse.gif" width="130" alt="seahorse"><br><b>Seahorse</b><br>A database</td>
</tr>
<tr>
<td align="center" width="25%"><img src="pictures/fish/whale.gif" width="130" alt="whale"><br><b>Whale</b><br>Docker or a virtual machine</td>
<td align="center" width="25%"><img src="pictures/fish/snail.gif" width="130" alt="snail"><br><b>Snail</b><br>A shell</td>
<td align="center" width="25%"><img src="pictures/fish/jelly.gif" width="130" alt="jellyfish"><br><b>Jellyfish</b><br>Part of the system</td>
<td align="center" width="25%"><img src="pictures/fish/shell.gif" width="130" alt="shell"><br><b>Shell</b><br>Left when a long job ends</td>
</tr>
</table>

**Bigger** means more memory, and **orange** means a busy CPU. Fish of one app swim together. The surface is a graph of recent CPU use, and the height of the sand is how full your disk is.

### How they are doing

<table>
<tr>
<td align="center" width="25%"><img src="pictures/fish/busy.gif" width="130" alt="orange fish"><br><b>Busy</b><br>Using a lot of CPU</td>
<td align="center" width="25%"><img src="pictures/fish/nonstop.gif" width="130" alt="sweating fish"><br><b>Nonstop</b><br>Busy for over 5 minutes</td>
<td align="center" width="25%"><img src="pictures/fish/orphan.gif" width="130" alt="fish with a lantern"><br><b>Orphan</b><br>Its parent program is gone</td>
<td align="center" width="25%"><img src="pictures/fish/stopped.gif" width="130" alt="fish in ice"><br><b>Stopped</b><br>With <kbd>f</kbd> or <kbd>Ctrl+Z</kbd></td>
</tr>
<tr>
<td align="center" width="25%"><img src="pictures/fish/slow.gif" width="130" alt="turtle"><br><b>Slowed down</b><br>Runs in the background</td>
<td align="center" width="25%"><img src="pictures/fish/waiting.gif" width="130" alt="puffer fish"><br><b>Waiting</b><br>Most likely on the disk</td>
<td align="center" width="25%"><img src="pictures/fish/zombie.gif" width="130" alt="fish bones"><br><b>Zombie</b><br>Ended, but not cleaned up</td>
<td align="center" width="25%"><img src="pictures/fish/awake.gif" width="130" alt="fish with a cup of coffee"><br><b>Awake</b><br>Keeps the computer from sleeping</td>
</tr>
</table>

A yellow `+1.2GB` next to a name means its memory grew that much in a minute and is still growing.

## Why is it slow?

Press <kbd>w</kbd>. bowltop says what is short, who is using it and what you can do about it.

![The reason, and the programs behind it](pictures/en/why.png)

## Show only this

Pick a fish and press <kbd>o</kbd>, or press <kbd>o</kbd> first and type a name, a port or a folder. You can also start that way: `bowltop --only claude,node`, or `--only .` for this folder.

A name that isn't running yet is fine. bowltop waits and shows it when it starts. When it's done, you see how long it took and whether that was faster than last time.

![Watching a build](pictures/en/only.gif)

## Look back in time

Leave bowltop open, and <kbd>r</kbd> shows the tank as it was, up to six hours back. <kbd>Tab</kbd> jumps to the last busy moment, and <kbd>w</kbd> says why it was slow then. Nothing is written to disk, so the history is gone when you quit.

![Going back to a busy moment](pictures/en/rewind.gif)

## Killing is real

- It always asks first, and the default answer is **Don't kill**.
- A program first gets a polite request to quit. Only if it stays and you press <kbd>x</kbd> again is it forced. On Windows a program without a window can't be asked, so it closes right away.
- System programs, other people's programs and the terminal bowltop runs in can't be touched.
- Right before acting, it checks again that the PID still belongs to the same program.
- Killed the wrong one? Pick it in <kbd>d</kbd> and press <kbd>c</kbd>. The folder and command that start it again are copied.
- If the window closes while something is paused or slowed down, bowltop puts it back to normal.

## Privacy

**Nothing leaves your computer.** bowltop makes no network requests, has no telemetry, and keeps what it sees in memory until you quit. Five things it does besides reading processes:

- It asks your local Docker for container names.
- For Codex it reads the token and limit numbers from the end of the session files in `~/.codex/sessions`, and skips the conversation.
- The status line aquarium keeps one small file with where the fish were and the context and limit numbers it was given. It is in your temp folder on a Mac, in `/run/user` or `~/.cache/bowltop` on Linux, and in `%LOCALAPPDATA%\bowltop` on Windows.
- Only if you turn on `--udp` on Linux: a small helper looks at the address, port and length of packets to count bytes for each port. It never reads what is in them.
- Only if you turn on `--awake` on Windows: a scheduled task writes the answer of `powercfg /requests` to `C:\Program Files\bowltop awake`.

## Keys

The mouse works too: click a fish, a line in a list, or a hint at the bottom. Press <kbd>?</kbd> for the full list.

| Key | |
|---|---|
| arrows, <kbd>Tab</kbd>, click | pick a fish |
| <kbd>/</kbd> | find by name, port, PID, folder, or words like `orphan`, `server`, `memory`, `network`, `battery` |
| <kbd>w</kbd> <kbd>o</kbd> <kbd>t</kbd> | why is it slow, show only this, family tree |
| <kbd>r</kbd> <kbd>d</kbd> | look back in time, programs that ended |
| <kbd>x</kbd> <kbd>s</kbd> <kbd>f</kbd> | kill, slow down, pause (press <kbd>s</kbd> or <kbd>f</kbd> again to undo) |
| <kbd>b</kbd> <kbd>c</kbd> | notify when done, copy its folder and command |
| <kbd>Enter</kbd> on a server | open it in the browser. Over ssh, copies the address |
| <kbd>+</kbd> <kbd>-</kbd> <kbd>n</kbd> <kbd>v</kbd> | more or fewer fish, hide names, hide all text |
| <kbd>m</kbd>, or click empty water | drop some food. Fish nearby come and eat it |

<details>
<summary>The help screen</summary>

![Help screen](pictures/en/guide.png)

</details>

<details>
<summary>Command line options</summary>

| Option | |
|---|---|
| `bowl 3000` | find something right away: a name, port, address, PID or folder. In a pipe, as in `bowl node \| cat`, it prints plain text |
| `--why` | say in words why things are slow, then exit |
| `--photo` | print one still picture and exit |
| `--saver` | screen saver: fish only, any key ends it |
| `--lang en` | language, `en` or `ko`. Follows your system by default |
| `--dots braille` | if the fish look like broken boxes |
| `--theme light` | if the text is hard to read. `light` or `dark`. By default bowltop asks the terminal |
| `--no-mouse` | leave the mouse to the terminal, for selecting text |
| `--every 5`, `--fps 8` | update less often |

</details>

## Little ones for the status line, menu bar and tray

`--line claude` adds a two-line aquarium to the status line of Claude Code. The big fish is Claude, and it turns orange when busy. The water level is how much context is left. Commands it runs are small fish, and servers with an open port are crabs. Take it out with `--line claude off`. On macOS and Linux it is built on your computer the first time, so Linux needs `gcc`. On Windows it comes ready-made with `uv tool install bowltop` and with the zip. There it has been tried with Claude Code only, not yet with the others below.

`--line agy`, `--line copilot` and `--line qwen` do the same for Antigravity CLI, Copilot CLI and Qwen Code, without the swimming commands. These follow what each tool documents. The picture was seen in a real Qwen Code on Linux, but none of the three has been tried on a Mac yet.

The big aquarium shows the numbers too. Pick an AI, or type `ai` after <kbd>/</kbd>, to see how much context is left and how much of the limit is used. Codex started in a terminal works right away. The others need the status line above.

![Status line aquarium, five times faster than real](pictures/en/line.gif)

`--bar` puts a tiny one in the menu bar on a Mac, and in the tray next to the clock on Linux and Windows. The water level is memory in use, and the fish are the apps using the most CPU: three on a Mac, one in the tray. It stays when you close the terminal.

<img src="pictures/bar.png" width="560" alt="Menu bar aquarium, in dark and light">

**A yellow light means a server was left behind**: it still runs, but what started it is gone. Click the aquarium to see its port, folder and how long it has been running, and to open it in the browser or kill it. The menu also lists the busiest apps.

To take it out, choose "Remove" at the bottom of its menu. On Linux and Windows `--bar off` does it too. On Windows, do that before you upgrade bowltop. GNOME shows tray icons only with the AppIndicator extension, which Ubuntu comes with.

On a Mac both `--line` and `--bar` need the Xcode command line tools the first time.

## What works where

| | macOS | Linux | Windows |
|---|:-:|:-:|:-:|
| CPU, memory, ports, folders | ✓ | ✓ | ✓ |
| Kill, slow down, pause, orphans | ✓ | ✓ | ✓ |
| Docker containers | ✓ | ✓ | ✓ |
| Notifications | ✓ | ✓ | ✓ |
| Disk use | ✓ | ✓ | ✓ |
| Network | ✓ | ✓ (TCP by default, UDP with `--udp`) | ✓ |
| Sound and microphone | ✓ | △ (verified with virtual devices only) | ✓ |
| GPU | ✓ | △ (not verified on real hardware) | ✓ |
| What keeps the computer awake | ✓ | ✓ | ✓ (with `--awake`) |
| Power | ✓ | – (Linux tells only the whole processor, and only to administrators) | ✓ (Windows 11, approximate) |
| AI status line | ✓ | ✓ | ✓ |
| Menu bar or tray | ✓ | △ (verified on virtual desktops only) | ✓ |

✓ supported · △ implemented, verification pending · – not supported

**How far it was tested**

- **macOS**: bowltop is developed here and used every day, on an Apple M5 Mac with macOS 27, in the Mac's own Terminal. The tests pass on macOS 26 too. Not tried on an Intel Mac yet.
- **Linux**: the tests pass on Ubuntu. The real screen was seen on an Xfce desktop, in GNOME Terminal, Konsole and Xfce Terminal, and in Debian and Alpine containers. The tray was tried on GNOME, KDE Plasma and Xfce. All of these desktops ran on a virtual screen, not on a PC.
- **Windows**: tried on a Windows 11 PC, in Windows Terminal and in the old console window, and so was the tray. The tests pass on Windows Server 2025 too.

On Linux, network use counts TCP only, so video calls, games and some browser traffic (HTTP/3) are missing. To count those too, run `bowltop --udp`. It builds a small helper (needs `gcc`) and shows one `sudo setcap` line for you to run. Only the helper gets that permission, not bowltop. `bowltop --udp off` removes it.

Windows tells only administrators what keeps the computer awake. To see it, run `bowltop --awake` and allow it once. That adds a scheduled task that runs Windows' own `powercfg /requests` and nothing else. bowltop itself gets no rights. Windows gives only the program's path, so when several separate scripts run in the same `python.exe`, none of them is marked. `bowltop --awake off` removes the task, so run it before uninstalling.

On Windows the power of a program is a guess, shown as `~40W`. Windows 11 tells how much the whole processor draws, and bowltop splits it by CPU use. It shows up once the load has changed a little, and not at all where the processor doesn't tell, as in a virtual machine.

On Linux, undoing "slow down" usually needs admin rights, so bowltop asks before slowing something down.

Ghostty 1.2 or newer draws the finest fish, then iTerm 3.7 or newer. Other terminals get larger pixels, as in the screenshots here. The banner and the small pictures of each animal show the finest ones.

## Questions

**Does bowltop itself slow things down?** On an Apple M5 it uses about 7% of one core, not counting system tools it calls such as `ps`. `--every 5 --fps 8` makes it lighter.

**The fish look like broken boxes.** Your terminal's font is missing those characters. Start it with `--dots quarter`, or with `--dots braille` if that doesn't help.

**Can I use it instead of a task manager?** For finding what is slow, forgotten or stuck, yes. If you want a table with every number of every process, a process viewer does that better.

**Why isn't everything in the tank?** Only the ones worth seeing swim, as many as fit in your window. <kbd>/</kbd> finds the others too, and <kbd>+</kbd> lets more in.

**How do I remove it?** If you turned on the status line, run `bowltop --line claude off` first. If the small aquarium is in the menu bar or tray, choose "Remove" in its menu. Then `brew uninstall bowltop`, `uv tool uninstall bowltop` or the same with your package manager. What `--line` and `--bar` built is in `~/Library/Application Support/bowltop` on a Mac, `~/.local/share/bowltop` on Linux and `%LOCALAPPDATA%\bowltop` on Windows, and you can delete that folder.

## Developing

```bash
python3 -m unittest                                    # only touches processes it started itself
uv run tools/shot.py out.png 120x32 --keys "tab x"     # draw the screen into a picture
```

Found a problem or have an idea? [Open an issue](https://github.com/studysnack/bowltop/issues), in English or Korean. To change the code, start with [`CONTRIBUTING.md`](CONTRIBUTING.md). What changed in each version is in [`CHANGELOG.md`](CHANGELOG.md).

[MIT license](LICENSE)
