"""Everything put outside the main screen: the aquariums in the menu bar and in an AI's status line, the helper that counts UDP, and the task that asks who keeps Windows awake. Builds them and puts them in place."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .lang import LANG, LOCALES, MAC, WINDOWS, tr
from .procs import TASK, kept, vigil


def stamp(source: Path) -> str:
    """Tells one version of the source from another. The times of installed files can't be trusted, so the contents are read."""
    if source.suffix == ".exe" or source.name == "udp.c":        # Made beforehand, or made of this one file. Building the helper again loses its permission
        return hashlib.sha256(source.read_bytes()).hexdigest()
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted(source.parent.iterdir()) if p.suffix in (".c", ".h", ".swift") and p.name != "udp.c")).hexdigest()


def current(source: Path, made: Path) -> bool:
    """Whether what was built came from this very source."""
    mark = made.with_name(made.name + ".sum")
    return made.exists() and mark.exists() and mark.read_text("utf-8") == stamp(source)


def compiler() -> str:
    return "clang" if MAC else next(filter(shutil.which, ("cc", "gcc", "clang")), "cc")


def liner() -> tuple[Path, Path]:
    """What the status line aquarium is made from, and where it goes. Few Windows computers can build it, so packages for Windows bring it ready-made."""
    folder = Path(__file__).resolve().parent / "line"
    ready = folder / "bowltop-line.exe"
    return ready if WINDOWS and ready.exists() else folder / "line.c", kept("bowltop-line" + ".exe" * WINDOWS)


def equipped(tool: str) -> bool:
    """Whether the compiler is really there. On a Mac without the tools, clang and swiftc only open a window asking to install them."""
    return bool(shutil.which(tool)) and not (MAC and subprocess.run(["xcode-select", "-p"], capture_output=True).returncode)


def renew() -> None:
    """After an upgrade, builds the status line aquarium again, or the old one would stay for good. Only if it was built before. Quiet: if it fails, the old one keeps working."""
    try:
        source, made = liner()
        if not made.exists() or current(source, made):
            return
        if not equipped(compiler()):
            return
        build(source, made, compiler(), "-O2", quiet=True)
    except (OSError, RuntimeError, ValueError):                  # RuntimeError: no home folder
        pass


def build(source: Path, made: Path, *tool: str, quiet: bool = False) -> bool:
    """Builds again if the source changed."""
    say = (lambda *_, **__: None) if quiet else print
    if current(source, made):
        return True
    ready = source.suffix == ".exe"
    if not ready and not equipped(tool[0]):
        say(tr("This install doesn't include the status line aquarium. Install with uv tool install bowltop, or get the zip from Releases") if WINDOWS else
            tr("The build tools are missing. Run xcode-select --install and try again") if MAC else
            tr("There's no C compiler. Install gcc and try again (sudo apt install gcc on Ubuntu, sudo dnf install gcc on Fedora)"), file=sys.stderr)
        return False
    if not ready:
        say(tr("Building the little aquarium…") if source.stem != "udp" else tr("Building the helper…"))
    made.parent.mkdir(parents=True, exist_ok=True)
    rough = made.with_name(f"{made.name}.{os.getpid()}.new")     # Swapped in only once it is finished, so a running one isn't overwritten
    now = stamp(source)
    if ready:
        shutil.copyfile(source, rough)
    elif (done := subprocess.run([*tool, str(source), "-o", str(rough), *(["-lm"] if source.suffix == ".c" else [])], capture_output=True, text=True, stdin=subprocess.DEVNULL)).returncode:
        rough.unlink(missing_ok=True)
        say(tr("The build failed\n") + done.stderr[-600:], file=sys.stderr)
        return False
    if WINDOWS and made.exists():                                # One that is running can't be replaced there, but it can be moved out of the way
        for old in made.parent.glob(made.name + ".*.old"):
            try:
                old.unlink()
            except OSError:                                      # Still running
                pass
        old = made.replace(made.with_name(f"{made.name}.{os.getpid()}.old"))
        try:
            rough.replace(made)
        except OSError:                                          # Such as a virus scanner still looking at the new one. The old one goes back, or the status line would be empty
            old.replace(made)
            try:
                rough.unlink(missing_ok=True)
            except OSError:                                      # The scanner still has it
                pass
            say(tr("Couldn't put the new one in place, so the old one stays. Try again in a moment"), file=sys.stderr)
            return False
    else:
        rough.replace(made)
    made.with_name(made.name + ".sum").write_text(now, "utf-8")
    return True


def homes() -> dict[str, tuple[str, Path, dict]]:
    """AIs that show another program in their status line. Name, settings file, extra settings to write. Qwen keeps it one level down, in ui."""
    home = Path.home()
    return {"claude": ("Claude Code", Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "settings.json", {"refreshInterval": 2}),
            "agy": ("Antigravity CLI", home / ".gemini" / "antigravity-cli" / "settings.json", {"stack_with_default": True}),        # Added below its own status line
            "copilot": ("Copilot CLI", Path(os.environ.get("COPILOT_HOME") or home / ".copilot") / "settings.json", {"refreshInterval": 2}),
            "qwen": ("Qwen Code", Path(os.environ.get("QWEN_HOME") or home / ".qwen") / "settings.json", {"refreshInterval": 2, "respectUserColors": True, "hideContextIndicator": True})}        # Without the second one it loses its colors


def calling(who: str, made: Path) -> str:
    """The command to write in the settings. On Windows each AI hands it to another shell, and no way of quoting works in all of them, so it is written so that none is needed."""
    if not WINDOWS:
        return shlex.quote(str(made))
    made = made.resolve()                                        # Python from the Microsoft Store writes to a folder of its own, and others have to be told the real one
    plain = lambda path: re.fullmatch(r"[\w:/\\.~-]+", str(path))
    if who == "claude":                                          # Git Bash, or PowerShell without it. Git Bash eats \, and both know ~
        path, home = made.as_posix(), Path.home().resolve()
        if plain(path):
            return path
        if home in made.parents and plain(rest := made.relative_to(home).as_posix()):
            return "~/" + rest
        path = shortened(made).as_posix()
        return path if plain(path) else f'"{path}"'             # The disk keeps no short names. At least Git Bash takes it
    path = str(made)                                             # The others use cmd, which takes / for an option
    if not plain(path):
        path = str(shortened(made))
    return path if plain(path) else f'"{path}"'


def shortened(made: Path) -> Path:
    """The path without spaces. Only the folders are shortened, so that the name still tells what it is."""
    from .windows import short
    return Path(short(str(made.parent))) / made.name


def ours(command: str) -> bool:
    """Whether this is what calling wrote: the aquarium alone, maybe with a language. Up to 0.1.8 Windows could shorten its name too. A script of the user's own that only uses it isn't."""
    one = re.fullmatch(r"""(?!\w+=)((?:'[^']*'|"[^"]*"|[^\s;&|<>'"])+)(?: [a-z]{2,3})?""", command)
    return bool(one and re.search(r"[/\\](?:bowltop-line(?:\.exe)?|bowltop[/\\]BOWLTO~\d\.EXE)$", re.sub("['\"]", "", one[1])))


def line(who: str, how: str, again: bool = True) -> int:
    """Puts a two-line aquarium in an AI's status line (on) or takes it out (off). Another status line already there is left alone."""
    if os.path.expanduser("~") == "~":
        print(tr("Can't tell where your home folder is. Set HOME and try again"), file=sys.stderr)
        return 1
    name, page, more = homes()[who]
    source, made = liner()
    if who != "claude" and not page.parent.is_dir():
        print(tr("{name} doesn't seem to be set up: {parent}", name=name, parent=page.parent), file=sys.stderr)
        return 1
    try:
        old = page.read_bytes() if page.exists() else b"{}"
        mark = "utf-8-sig" if old.startswith(b"\xef\xbb\xbf") else "utf-8"        # Notepad and PowerShell on Windows may put a mark in front
        settings = json.loads(old.decode(mark).strip() or "{}")
        place = settings.setdefault("ui", {}) if who == "qwen" else settings
        now = place.get("statusLine")
    except (OSError, ValueError, AttributeError):
        print(tr("Couldn't read the settings file, so it was left alone: {page}", page=page), file=sys.stderr)
        return 1
    mine = isinstance(now, dict) and ours(str(now.get("command")))
    if how == "off" and not mine:
        print(tr("There's no aquarium in the status line"))
        return 0
    if now and not mine:
        print(tr("You already have another status line, so it was left alone. Remove statusLine from {page} and try again", page=page), file=sys.stderr)
        return 1
    if how == "off":
        del place["statusLine"]
        if not place and place is not settings:
            del settings["ui"]
    else:
        if not build(source, made, compiler(), "-O2"):
            return 1
        place["statusLine"] = {"type": "command", "command": calling(who, made) + ("" if LANG == "ko" else f" {LANG}"), **more}
    page = page.resolve()                                   # Even if the settings file is a link to somewhere else, the link stays
    rough = page.with_name(page.name + ".bowltop")
    try:
        page.parent.mkdir(parents=True, exist_ok=True)
        rough.unlink(missing_ok=True)                           # Don't write into a leftover, or a link someone else put there
        with open(os.open(rough, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding=mark, newline="\r\n" if b"\r\n" in old else "\n") as f:        # Settings can hold secrets. Nobody else can read them, not even during the swap
            f.write(json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
        if page.exists():
            shutil.copymode(page, rough)
        if (page.read_bytes() if page.exists() else b"{}") != old:        # Building took a while, and the AI wrote its settings meanwhile. Now there is nothing left to build
            if again:
                rough.unlink()
                return line(who, how, False)
            raise OSError                                       # And once more. Rather nothing than losing what it wrote
        rough.replace(page)
    except (OSError, ValueError):                               # Such as settings kept in a read-only folder by Nix, or half a letter in them, which can't be written
        try:
            rough.unlink(missing_ok=True)                       # It may hold secrets
        except OSError:
            pass
        print(tr("Couldn't write to the settings file, so it was left alone: {page}", page=page), file=sys.stderr)
        return 1
    print(tr("Took the aquarium out of the {name} status line", name=name) if how == "off" else
          tr("Put the aquarium in the {name} status line. To remove it: --line {who} off", name=name, who=who))
    if how == "on" and who == "claude":                         # The aquarium doesn't show up here, so say where to look
        print(tr("Look below the input box in Claude Code, not here. It shows up in windows already open too"))
    return 0


def udp(how: str) -> int:
    """Lets a small helper count UDP on Linux. The kernel tells anyone how much TCP a program uses, but for UDP somebody has to watch the packets, and that takes a permission."""
    if MAC or WINDOWS:
        print(tr("Only Linux needs this. Here UDP is already counted"), file=sys.stderr)
        return 1
    try:
        made = kept("bowltop-udp")
    except RuntimeError:
        print(tr("Can't tell where your home folder is. Set HOME and try again"), file=sys.stderr)
        return 1
    if how == "off":
        for path in (made, made.with_name(made.name + ".sum")):
            path.unlink(missing_ok=True)
        print(tr("Removed the helper that counts UDP, and its permission with it"))
        return 0
    if not build(Path(__file__).resolve().parent / "line" / "udp.c", made, compiler(), "-O2"):
        return 1
    made.chmod(0o700)
    try:
        able = subprocess.run([str(made)], stdin=subprocess.DEVNULL, capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        able = False
    if able:
        print(tr("UDP is counted too. Open bowltop and video calls and games show up under network use. To turn it off: --udp off"))
        return 0
    print(tr("The helper is built. Now give it the permission by running this yourself:\n\n  sudo setcap cap_net_raw=ep {quote}\n\nThen run --udp again to see whether it works.\nOnly this small helper gets the permission, not bowltop. It looks at the address, port and length of packets and counts bytes for each port. It never reads or stores what is in them.", quote=shlex.quote(str(made))))
    return 0


SAFE = ("$ErrorActionPreference = 'Stop'", "$env:PSModulePath = $PSHOME + '\\Modules'", "$s = [Environment]::SystemDirectory",
        f"$f = [Environment]::GetFolderPath('ProgramFiles') + '\\{TASK}'")        # Nothing from the environment or from us is believed there, because any program of the user could have changed it


def allowing() -> str:
    """What is run with admin rights to turn --awake on. The task belongs to the system and runs Windows' own powercfg and nothing of ours, and its folder is one only administrators can write to.
    So nobody gains anything by changing what the user can change. Users may only start it."""
    ask = """'/d /c ""' + $s + '\\powercfg.exe" /requests > "' + $f + '\\new.txt" & move /y "' + $f + '\\new.txt" "' + $f + '\\requests.txt""'"""        # In one go, so half an answer is never read
    return "; ".join((*SAFE, f"$a = New-ScheduledTaskAction -Execute ($s + '\\cmd.exe') -Argument ({ask})",
                      "$p = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -RunLevel Highest",
                      "$o = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 1)",
                      f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Principal $p -Settings $o -Force | Out-Null",
                      "$t = New-Object -ComObject Schedule.Service", "$t.Connect()",
                      f"$t.GetFolder('\\').GetTask('{TASK}').SetSecurityDescriptor('O:BAG:SYD:P(A;;FA;;;BA)(A;;FA;;;SY)(A;;GRGX;;;BU)', 0)",
                      "New-Item -ItemType Directory -Force -Path $f | Out-Null"))       # Last, because it tells that all of the above worked


def forbidding() -> str:
    """And off again. The folder goes only once the task is gone."""
    return "; ".join((*SAFE, f"if (Get-ScheduledTask | Where-Object TaskName -eq '{TASK}') {{ Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false }}",
                      "Remove-Item -Recurse -Force -LiteralPath $f"))


def awake(how: str) -> int:
    """Lets Windows tell who keeps the computer awake. It only tells administrators, so the user allows one fixed question once."""
    if not WINDOWS:
        print(tr("Only Windows needs this. Here it is already shown"), file=sys.stderr)
        return 1
    from .windows import elevate
    file = vigil()
    if (how == "off") == (not file.parent.is_dir()):
        print(tr("It's already off") if how == "off" else tr("It's already on. To turn it off: --awake off"))
        return 0
    print(tr("Windows will ask for admin rights to take out what --awake added") if how == "off" else
          tr("Windows will ask for admin rights once. They go to a task that runs 'powercfg /requests' and nothing else, not to bowltop"), flush=True)
    done = elevate(forbidding() if how == "off" else allowing())
    if done is None:
        print(tr("It wasn't allowed, so nothing has changed"), file=sys.stderr)
        return 1
    if done or (how == "off") == file.parent.is_dir():
        print(tr("That didn't work"), file=sys.stderr)
        return 1
    print(tr("Turned off") if how == "off" else tr("Done. Open bowltop, and what keeps the computer awake has a cup of coffee. To turn it off: --awake off"))
    return 0


def bar(what: str = "on") -> int:
    """Puts a small aquarium in the menu bar, or in the tray where there is none. Builds the one for the Mac the first time."""
    if not MAC:
        from .tray import tray
        return tray(what)
    folder = Path(__file__).resolve().parent / "bar"
    source, made = folder / "bar.swift", kept("bowltop-bar")
    if what != "on":                                             # Ending it from outside would leave slow what was slowed there
        print(tr("Click it in the menu bar and choose 'Remove from menu bar'"))
        return 0
    if subprocess.run(["pgrep", "-U", str(os.getuid()), "-f", f"^{re.escape(str(made))}"], capture_output=True).returncode == 0:
        print(tr("It's already in the menu bar. To remove it, click it and choose 'Remove from menu bar'") if current(source, made) else
              tr("The one in the menu bar is an older version. Click it, choose 'Remove from menu bar', then run --bar again"))
        return 0
    if not build(source, made, "swiftc", "-O"):
        return 1
    start = kept("bowltop.command")                              # The file the menu's "Open the big aquarium" runs. Keeps the path with links unresolved, so it stays right after an upgrade
    start.write_text(f"#!/bin/sh\nexport BOWLTOP_LANG={shlex.quote(LANG)}\nexec {shlex.quote(sys.executable)} {shlex.quote(os.path.abspath(sys.argv[0]))}\n", "utf-8")
    start.chmod(0o755)
    subprocess.Popen([str(made)], env={**os.environ, "BOWLTOP_WORDS": str(LOCALES / f"{LANG}.json"), "BOWLTOP_OPEN": str(start)}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd="/")
    print(tr("It's in the menu bar now, and stays when you close the terminal"))
    return 0
