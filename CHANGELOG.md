# Changelog

## 0.1.1

- `--line qwen` puts the small aquarium in the status line of Qwen Code
- Qwen Code, Grok, Droid, Kimi and the Cursor CLI are recognized as AI tools
- Packaged for PyPI
- Fixed a crash when picking a closed shell again from the ones seen before
- Programs closed together are listed as killed, not as ended by themselves
- Full speed puts back the priority a program had before it was slowed (Linux)
- The family tree closes when its program ends, and lists stay on the row you chose when the order changes
- The folder of the selected program follows it when it moves
- The screen saver no longer shows text after the window was very small
- Commands with options, such as `python3 -W ignore job.py`, get the right name

## 0.1.0

The first release.

- Your running programs swim as fish. Size is memory, color is CPU, and trouble shows on the fish itself: orphans, stopped programs, zombies, nonstop work and growing memory
- `x` lists what you may want to close, and always asks before closing it
- `w` says why the computer is slow and which program is behind it
- `o` shows one program and what runs under it, waits for it to start, and times it
- `r` goes back in time, up to six hours
- `/` finds programs by name, port, PID, folder or state
- Slow down, pause, notify when done, family tree, and a list of programs that ended
- A small aquarium for the macOS menu bar and one for the status line of Claude Code, Antigravity CLI and Copilot CLI
- How much context and usage limit is left for AI tools, Codex included
- macOS, Linux and Windows, in English and Korean
