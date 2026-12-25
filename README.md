<p align="center"><img src="pictures/banner.gif" alt="bowltop" width="880"></p>

<p align="center"><b>Your running programs, swimming as fish in the terminal.</b><br>
Find the ones that were left behind or are eating your CPU, and close them.</p>

<p align="center"><b>English</b> · <a href="README.ko.md">한국어</a></p>

<p align="center">
<a href="https://github.com/studysnack/bowltop/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/studysnack/bowltop/test.yml?branch=main&style=flat-square&label=tests&labelColor=282c34" alt="Tests"></a>
<img src="https://img.shields.io/badge/python-3.9%2B-8799ab?style=flat-square&labelColor=282c34" alt="Python 3.9 or newer">
<img src="https://img.shields.io/badge/macOS%20·%20Linux%20·%20Windows-8799ab?style=flat-square" alt="macOS, Linux and Windows">
<img src="https://img.shields.io/badge/license-MIT-8799ab?style=flat-square&labelColor=282c34" alt="MIT license">
</p>

![Finding a forgotten dev server and closing it](pictures/en/demo.gif)

## Install

**macOS**

```bash
brew install studysnack/tap/bowltop
```

**Ubuntu**

```bash
sudo add-apt-repository ppa:studysnack/bowltop
sudo apt install bowltop
```

**Debian**

```bash
curl -fLO https://github.com/studysnack/bowltop/releases/download/v0.1.2/bowltop_0.1.2_all.deb
sudo apt install ./bowltop_0.1.2_all.deb
```

**Fedora, Rocky**

```bash
sudo dnf copr enable studysnack/bowltop
sudo dnf install bowltop
```

If `copr` is an unknown command, run `sudo dnf install 'dnf-command(copr)'` first.

**Windows**: download the zip from [Releases](https://github.com/studysnack/bowltop/releases/latest), unpack it and run `bowltop.exe` in a terminal. It doesn't need Python.

**uv or pipx**, on any of the three systems. It needs Python 3.9 or newer, and uv downloads one if you don't have it.

```bash
uv tool install bowltop    # or: pipx install bowltop
```

Then start it. `bowl` is the same command, only shorter.

```bash
bowltop --demo    # fake programs, nothing real is touched
bowltop           # your real programs
```

<details>
<summary>Run it without installing</summary>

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
| Why is my computer slow? | `w` names the reason and the program |
| What is holding port 3000? | `/`, then type `3000` |
| What did I leave running? | `x` lists orphans, forgotten servers and nonstop programs first |
| What kept the fan on a minute ago? | `r` goes back in time |
| Is my build done? | pick it and press `b` to be notified |
| Too many fish? | `o` shows one program and what runs under it |

## Reading the tank

Bigger fish use more memory, and orange ones are busy with the CPU. Fish of one app swim together. The surface is a graph of recent CPU use, and the height of the sand is how full your disk is.

<table>
<tr>
<td align="center" width="33%"><img src="pictures/fish/fish.gif" width="96" alt="fish"><br><b>Fish</b><br>An ordinary program</td>
<td align="center" width="33%"><img src="pictures/fish/crab.gif" width="96" alt="crab"><br><b>Crab</b><br>A server with an open port</td>
<td align="center" width="33%"><img src="pictures/fish/whale.gif" width="96" alt="whale"><br><b>Whale</b><br>Docker or a virtual machine</td>
</tr>
<tr>
<td align="center" width="33%"><img src="pictures/fish/snail.gif" width="96" alt="snail"><br><b>Snail</b><br>A shell</td>
<td align="center" width="33%"><img src="pictures/fish/jelly.gif" width="96" alt="jellyfish"><br><b>Jellyfish</b><br>Part of the system</td>
<td align="center" width="33%"><img src="pictures/fish/busy.gif" width="96" alt="orange fish"><br><b>Orange</b><br>Using a lot of CPU</td>
</tr>
</table>

Trouble shows on the fish itself.

<table>
<tr>
<td align="center" width="33%"><img src="pictures/fish/orphan.gif" width="96" alt="fish with a lantern"><br><b>Orphan</b><br>Its parent program is gone</td>
<td align="center" width="33%"><img src="pictures/fish/stopped.gif" width="96" alt="fish in ice"><br><b>Stopped</b><br>With <code>f</code> or <code>Ctrl+Z</code></td>
<td align="center" width="33%"><img src="pictures/fish/nonstop.gif" width="96" alt="sweating fish"><br><b>Nonstop</b><br>Busy for over 5 minutes</td>
</tr>
<tr>
<td align="center" width="33%"><img src="pictures/fish/slow.gif" width="96" alt="turtle"><br><b>Slowed down</b><br>Runs in the background</td>
<td align="center" width="33%"><img src="pictures/fish/waiting.gif" width="96" alt="puffer fish"><br><b>Waiting</b><br>Most likely on the disk</td>
<td align="center" width="33%"><img src="pictures/fish/zombie.gif" width="96" alt="fish bones"><br><b>Zombie</b><br>Ended, but not cleaned up</td>
</tr>
</table>

A yellow `+1.2GB` next to a name means its memory grew that much in a minute and is still growing.

## Why is it slow?

Press `w`. bowltop says what is short, who is using it and what you can do about it.

![The reason, and the programs behind it](pictures/en/why.png)

## Show only this

Pick a fish and press `o`, or press `o` first and type a name, a port or a folder. You can also start that way: `bowltop --only claude,node`, or `--only .` for this folder.

A name that isn't running yet is fine. bowltop waits and shows it when it starts. When it's done, you see how long it took and whether that was faster than last time.

![Watching a build](pictures/en/only.gif)

## Look back in time

Leave bowltop open, and `r` shows the tank as it was, up to six hours back. `Tab` jumps to the last busy moment. Nothing is written to disk, so the history is gone when you quit.

![Going back to a busy moment](pictures/en/rewind.gif)

## Killing is real

- It always asks first, and the default answer is **Don't kill**.
- A program first gets a polite request to quit. Only if it stays and you press `x` again is it forced. On Windows a program without a window can't be asked, so it closes right away.
- System programs, other people's programs and the terminal bowltop runs in can't be touched.
- Right before acting, it checks again that the PID still belongs to the same program.
- If the window closes while something is paused or slowed down, bowltop puts it back to normal.

## Privacy

Nothing leaves your computer. bowltop makes no network requests, has no telemetry, and keeps what it sees in memory until you quit. The one thing it asks another program about is your local Docker, for container names. For Codex it reads the token and limit numbers from the end of the session files Codex keeps in `~/.codex/sessions`, and skips the conversation. The status line aquarium also keeps one small file, in your temp folder on a Mac and in `/run/user` or `~/.cache/bowltop` on Linux, with where the fish were and the context and limit numbers it was given.

## Keys

The mouse works too: click a fish, a line in a list, or a hint at the bottom. Press `?` for the full list.

| Key | |
|---|---|
| arrows, `Tab`, click | pick a fish |
| `/` | find by name, port, PID, folder, or words like `orphan`, `network`, `disk`, `battery` |
| `w` `o` `t` | why is it slow, show only this, family tree |
| `r` `d` | look back in time, programs that ended |
| `x` `s` `f` | kill, slow down, pause (press `s` or `f` again to undo) |
| `b` `c` | notify when done, copy its folder and command |
| `+` `-` `n` `v` | more or fewer fish, hide names, hide all text |

<details>
<summary>The help screen</summary>

![Help screen](pictures/en/guide.png)

</details>

<details>
<summary>Command line options</summary>

| Option | |
|---|---|
| `--why` | say in words why things are slow, then exit |
| `--photo` | print one still picture and exit |
| `--saver` | screen saver: fish only, any key ends it |
| `--lang en` | language, `en` or `ko`. Follows your system by default |
| `--dots braille` | if the fish look like broken boxes |
| `--no-mouse` | leave the mouse to the terminal, for selecting text |
| `--every 5`, `--fps 8` | update less often. By default it used about 7% of one core on an Apple M5, not counting system tools it calls such as `ps` |

</details>

## Little ones for Mac

`--line claude` adds a two-line aquarium to the status line of Claude Code. The water level is how much context is left, and commands it runs swim by. Take it out with `--line claude off`. It works on macOS and Linux. It is built on your computer the first time, so Linux needs `gcc`.

`--line agy`, `--line copilot` and `--line qwen` do the same for Antigravity CLI, Copilot CLI and Qwen Code, without the swimming commands. These follow what each tool documents. The picture was seen in a real Qwen Code on Linux, but none of the three has been tried on a Mac yet.

The big aquarium shows the numbers too. Pick an AI, or type `ai` after `/`, to see how much context is left and how much of the limit is used. Codex started in a terminal works right away. The others need the status line above.

![Status line aquarium, five times faster than real](pictures/en/line.gif)

`--bar` puts a tiny one in the menu bar. The water level is memory in use, and the fish are the three apps using the most CPU.

<img src="pictures/bar.png" width="560" alt="Menu bar aquarium, in dark and light">

Both are built on first use and need the Xcode command line tools.

## What works where

| | macOS | Linux | Windows |
|---|:-:|:-:|:-:|
| CPU, memory, ports, folders | ✓ | ✓ | ✓ |
| Kill, slow down, pause, orphans | ✓ | ✓ | ✓ |
| Docker containers | ✓ | ✓ | – |
| Disk use | ✓ | ✓ | not checked yet |
| Network, GPU, power, sound and microphone | ✓ | – | – |
| AI status line | ✓ | ✓ | – |
| Menu bar | ✓ | – | – |

**How far it was tested**

- **macOS**: used every day.
- **Linux**: the tests pass on Ubuntu, and the real screen ran in Debian and Alpine containers, but not yet on a desktop.
- **Windows**: the tests pass on Windows Server 2025, but the real screen was only seen in Wine, **not yet on a real Windows PC**. If you try it, please tell me how it went.

On Linux, undoing "slow down" usually needs admin rights, so bowltop asks before slowing something down.

Ghostty 1.2 or newer draws the finest fish, then iTerm 3.7 or newer. Other terminals get larger pixels, as in the screenshots here.

## Developing

```bash
python3 -m unittest                                    # only touches processes it started itself
uv run tools/shot.py out.png 120x32 --keys "tab x"     # draw the screen into a picture
```

Found a problem or have an idea? [Open an issue](https://github.com/studysnack/bowltop/issues), in English or Korean. To change the code, start with [`CONTRIBUTING.md`](CONTRIBUTING.md). What changed in each version is in [`CHANGELOG.md`](CHANGELOG.md).

[MIT license](LICENSE)
