# Changelog

## 0.1.9

- Windows shows the power of each program, as in `~40W`. It is a guess: Windows 11 tells what the whole processor draws, and bowltop splits it by CPU use. Nothing is shown where the processor doesn't tell, as in a virtual machine
- On Windows, `bowltop --awake` shows what keeps the computer awake, with a cup of coffee. Windows tells only administrators, so it asks once and adds a scheduled task that runs `powercfg /requests` and nothing else. bowltop itself gets no rights. `bowltop --awake off` takes it out
- The AI status line shows the lowest port of a server, as the big aquarium does. It used to show whichever came first, often a temporary one, and a program with only a temporary port was drawn as a server
- The AI status line no longer cuts off when a limit ends or the time behind a long Korean name, and names scripts that a shell runs with `exec`
- `--line` no longer loses a setting that the AI wrote while the small aquarium was being built, and leaves a status line of your own alone even if it uses `bowltop-line`
- The context of a Codex session that has ended is no longer shown as that of another in the same folder
- A question is answered with a single key only. Several keys arriving at once, as from a Korean keyboard, could answer it by accident
- Keys in `w` and `x` act only on what the list points at. With nothing there, they used to go to the fish picked before
- A key cut in two on a slow connection is put together again, and no longer counts as several keys
- What you slowed down goes back to full speed even if the program above it has ended, and each goes back to exactly the speed it had. The same goes for the menu bar and the tray
- Force kill is offered only for what was asked to quit before, and the menu bar and the tray close only the server that the menu showed
- On Windows, a paused program with a window is asked to close. It used to be killed at once
- On a Mac, a script in a folder with spaces in its name is called by its own name
- `c` refuses to copy a command that had to be changed to fit the screen
- Killing more from `x` while the first ones are still closing no longer forgets the first ones
- On a Mac, a slow or failed answer from the system no longer looks as if everything had ended
- Narrow windows keep names readable in `w` and `r`, and when you pick a fish

## 0.1.8

- Typing with the Korean keyboard on no longer breaks the screen. The letter being put together used to be drawn over the fish, wherever the hidden cursor was. Now it shows in an empty place at the bottom, or where you type
- Keys work when Korean letters join up too: `토` counts as `x` and `h`. Letters missing before, such as `ㅁ` for `a`, work as well
- A name typed with the Korean keyboard still on is found too: `ㅜㅐㅇㄷ` finds `node`, in `/`, in `o` and as `bowl ㅜㅐㅇㄷ`
- `Ctrl+S` no longer holds the screen still, `Ctrl+Y` no longer ends it with an error on a Mac, and `Ctrl+\` gives the terminal back when it quits
- Emoji and rare letters in names or in what you type no longer shift the rest of the row
- Korean copied from the Finder is found when pasted, and a paste cut off halfway no longer blocks the keys
- When you pick from the list of `x`, what is about to be killed stays in sight, in white. The question used to cover it. With several picked, it says which one is working right now
- What didn't quit when killed from the list of `x` is marked there, and is force killed when picked again. It used to be asked politely every time
- A program that was killed but never collected by its parent is no longer said to have not quit
- What ends by itself while you are asked about several leaves the question
- Two projects that both run `npm run dev` are two rows in the list of `x`, with their ports. They used to be one row, and closing it closed both. The port shows when it is picked as well, and `Enter` opens it
- The list of ended programs (`d`) shows which port `npm run dev` was on, and no longer lists the aquarium itself
- What you paused with `f` says so, not that `Ctrl+Z` stopped it, and `Enter` explains why a paused server can't be opened
- Showing only a folder with a long path calls it by its own name, as in `…/website`. It used to be cut before that
- `d` covers no more of the aquarium than its list needs
- In small windows the list of `x` keeps names whole where there is room, and messages take two rows rather than losing their end
- In the menu bar of a Mac, an app you slowed down, closed and opened again is no longer shown as still slow. Slowing it again took two clicks
- `2d 0h` is now `2d`, and mistyped options are explained in Korean too

## 0.1.7

- `--bar` works on Linux and Windows too. It puts a small aquarium in the tray next to the clock: the water is memory, the fish is the busiest program, and a yellow light means a server was left behind. Its menu lists those servers with their ports and folders, and can open or close them. `--bar off` takes it out. GNOME needs the AppIndicator extension, which Ubuntu comes with
- The menu bar aquarium on a Mac shows servers left behind as well: a yellow light, and rows in its menu that open or close them
- `x` lists servers of the same name one by one with their ports, as in `node :3000` and `node :3001`, and puts forgotten servers first. They used to be one row, so closing one closed them all. The folder it runs in is shown too
- Finding `memory` or `cpu` lists what uses the most, as in `bowl memory`. It used to say there was nothing unless something was growing, or list what had the word in its name
- In narrow windows the list of what was found keeps names and ports. Advice and warnings take two rows there in place of losing their end, and what you type stays in sight
- The list of ended programs (`d`) shows which port a server had
- After closing several programs at once, you are told as soon as they are all gone, not 6 seconds later
- What a server prints into the same terminal no longer stays on the aquarium. The screen is drawn again every 3 seconds while something else runs there
- When a terminal is closed and a server started there goes on without it, the aquarium says so at once, with its port
- `bowl server` lists only servers, not every shell with the word in its command
- On Linux, a program that only has a temporary port from the system (32768 and up) is no longer taken for a server
- `npm run dev` is called that, not only `run`. The same goes for pnpm, yarn and bun
- When a server is closed and something starts it again, you are told so
- When a server is closed but its workers still hold the port, you are told who they are. That goes for a server under `npm` too, which has no port of its own
- Killing `npm run dev` closes what it started too, if that is still there a moment later. On Windows only npm itself used to end, and the server kept the port
- On Windows, Korean is no longer garbled in a pipe, as in `bowl 3000 | more`
- When nothing is found on a port, as in `bowl 3000`, you are told whether the port is free or taken by something that can't be seen, such as another user's program
- A mistyped option gets a line or two that name it and suggest the right one, not the list of all options
- Searching for a port no longer lists programs that only have the number in their command
- Paste an address such as `localhost:3000` or `http://127.0.0.1:5173/` to find the server behind it
- Pasting works in `/` and `o`, and on the aquarium itself, where it opens `/`. It used to be thrown away without a word. A whole row that a server printed will do: the address is picked out of it
- `Ctrl+U` empties what was typed, and `Ctrl+W` or Option+Backspace takes away the last word. Option with an arrow key no longer counts as `Esc` in the Mac's Terminal
- In the list of ended programs, `x`, `s`, `f` and `b` are about the row pointed at. They used to go to the fish picked before the list was opened
- `bowl 3000` finds the container that has the port in a pipe too, as in `bowl 3000 | cat`, when Docker belongs to root
- The question before closing a server shows its port, and "killing…" turns into "killed" once the program is gone
- Searching for a container by its name or port says which one was found, as in `Docker · web`
- Before Docker itself is closed, you are told that every container stops with it
- A long message continues on the next row in place of losing its end
- When something you slowed down ends before its children, quitting still tells you how to bring them back to full speed

## 0.1.6

- Every language is now one JSON file in `src/locales`, such as `en.json` and `ko.json`, which the menu bar and status line aquariums use too. To add a language, see CONTRIBUTING.md
- On Linux, `xclip` and other programs that hold what you copied are no longer taken for orphans. Killing one lost the copied text
- Keys still work after killing a Node server that was started in the same terminal
- `Ctrl+L` draws the screen again, for when another program has written over it. Coming back from another window does too
- `o` no longer hangs where the home folder is `/`, as in some containers
- `bowltop ~/some/folder` finds what runs there. The shell turns `~` into the whole path, and that wasn't found
- On Windows, `c` no longer copies commands that PowerShell would read differently, such as ones with a comma outside quotes
- Many small fixes from a code review, most of them for rare moments: a clock set back, a process number used again, settings changed while `--line` was building
- The release has a `bowltop.deb` whose name never changes, so the latest one is always at the same address

## 0.1.5

- `bowl 3000` starts with what is using port 3000 already picked. A name, PID or folder works too, and in a pipe it prints plain text
- Pick a server and press `Enter` to open it in the browser. Over ssh, or if there is no browser, the address is copied
- `--line` works on Windows too. The small aquarium comes ready-made with `uv tool install bowltop` and the zip. Tried there with Claude Code, not yet with the other AIs
- While looking back in time, `w` tells why it was slow at that moment
- Killed the wrong one? Pick it in the list of ended programs (`d`) and press `c` to copy the folder and command that start it again. It works for programs that ended by themselves too
- Find (`/`) also finds programs by the folder they run in
- `bowltop --why` also says what a busy system program is doing, such as Spotlight indexing files
- Copying (`c`) now uses the clipboard of the computer itself, so it works in terminals and tmux settings that ignored it before. When it can't be sure, it says so instead of "Copied"
- `b` promises a notification only where one can be shown. Elsewhere, such as over ssh, it says you'll hear a sound
- Inside GNU screen, `Esc` works right away. The mouse is left off there
- `DB` in find no longer counts programs that only have "db" in the middle of their name, such as "sandboxed"
- On Linux with a Korean or Japanese font, arrows and dots no longer cover the text after them
- A laptop that slept overnight no longer makes a program look busy, or an AI look at work, for all those hours
- On Windows, `npm run dev` and other scripts started in Git Bash are no longer taken for orphans
- The status line aquarium no longer misses commands that Claude Code hands to a shell it opened ahead of time, and names a server by the program that holds the port
- `--line` keeps the line ends of the settings file as they were, and works when the file is empty or was saved by Notepad
- In the guide (`?`), each animal has its own name where two are shown, such as an orphan and an orphan shell

## 0.1.4

- AI tools swim as an octopus and databases as a seahorse
- A treasure chest on the floor, where the tree was. Click it and bubbles rise
- Linux shows which programs use the network (TCP only), play sound and listen to the microphone. Sound needs `pactl`, which most desktops have
- Linux shows which programs keep the computer awake
- `--udp` on Linux counts UDP too, so video calls and games show up under network use. A small helper does it, and only that helper needs a permission
- Linux shows how much each program uses the GPU (AMD, Intel and NVIDIA). Not yet tried on a real chip, so please tell me if the numbers look wrong
- Windows shows how much each program uses the network and the GPU, and which ones play sound and listen to the microphone
- Windows shows Docker containers, and every part of Docker Desktop swims as a whale
- In the old Windows console with a Korean, Japanese or Chinese font, text no longer gets mixed up and numbers no longer show wrong
- On Windows, closing the window puts back what was paused or slowed. Before, those programs stayed that way
- Windows notifications say what ended. Only the title was shown
- On Windows, a program left slowed is brought back whole: the command shown on leaving left efficiency mode on
- On Windows, a paused Notepad or another ordinary app from the Store is seen as paused after bowltop is opened again
- Colors suit a light background too. bowltop asks the terminal, and `--theme light` or `--theme dark` sets it by hand. Warnings in the AI status line can be read on both
- Terminals with only 256 colors, as is usual over ssh, show gray as gray instead of purple
- Databases are no longer among the programs you may want to kill, and killing one warns you first
- Showing only one helper of a browser no longer brings the whole browser back after two seconds
- `--line` works on Linux too. It needs `gcc`, because the small aquarium is built on your computer the first time
- Killing, picking and leaving go on while the view is paused with Space. Before, a kill never finished there
- Find (`/`) finds a container by name even when no whale is in view. It also lists servers by port, and databases. `port` lists everything that listens on one
- The kill list names what may go along with a program
- With two AI sessions in one folder, both swim and the context of each is shown
- Context left by a status line that was taken out is no longer shown
- The status line aquarium names every command it runs, not only the first
- Plainer Korean on screen
- The picture guide (`?`) explains each picture in a roomy window, and leaves out what your system can't show
- The status line aquarium is drawn with solid blocks instead of braille outside Ghostty
- After an upgrade the status line aquarium is brought up to date the next time bowltop runs, and `--bar` says if the one in the menu bar is an older version
- "show all" stays among the hints in narrow windows while showing only one thing
- `--line claude` says where to look for the aquarium
- The name of a crab no longer gets between a fish swimming low and that fish's own name
- Shells look like shells, and clicking one says what it is
- Fish come in from the nearer side, so a wide window fills up again quickly after "show only this"
- A crab with a big school no longer paces back and forth in a narrow place
- In windows of 16 rows, fish no longer cover the crabs on the floor
- No crash for a user without a home folder, as in some containers
- `--photo`, `--why` and `--help` work where the terminal can't show every character, and when input or output is closed
- `--every` with a very large number no longer stops the reading
- In a narrow window the kill list keeps "working" and the family tree keeps its column names

## 0.1.2

- Started with no terminal and no options, it prints the help and exits normally instead of failing
- `PgUp` and `PgDn` move through lists
- Numbers in `w` are no longer cut short in a narrow window
- A search that finds nothing stays open, so what was typed can be fixed
- The command shown for bringing a slowed program back also covers its children, and every thread on Linux
- Programs that keep the Mac awake the older way are marked too
- No crash when the terminal is set not to wait and can't keep up
- `--line` explains itself when a settings folder is read-only
- Removing the menu bar aquarium brings apps it slowed back to full speed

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
