"""The aquarium: your running programs swim as fish."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from . import VERSION, dots
from . import fish as art
from .draw import ACCENT, FAINT, GRAY, LAMP, Canvas, Painter, bright, fit, heat, still, width
from .diary import CAUGHT, LONG, WORTH, Diary
from .guide import Guide
from .lang import KOREAN, LANG, LANGS, MAC, WINDOWS, tr
from .only import Offer, Only, Run, Tree, Want, homely, number, offers, parse, tidy
from .procs import (AWAKE, LONG_ARGS, MIC, NAP, ORPHAN, SHELLS, SOUND, STATES, STOPPED, ZOMBIE, DemoSource, Proc, RealSource, Sampler,
                   clean, descendants, kept, leader_of, says)
from .tape import Past, Tape, busiest
from .term import Console, Terminal, browse, copy, guard, notifies, notify, prepare, window
from .why import BAD, NOTE, Reason, chore, reasons
from .world import SIGNS, TOIL, Creature, World, always, digging, lasting, size, speed, traffic

INK, BOLD, HOT = "", "1", "1;" + ACCENT
JAMO = dict(zip("ㅂㅌㅛㅜㅗㅓㅏㅣㄹㅔㅇㄴㅎㅠㅡㅊㅍㅈㄱㅐㅅ", "qxynhjklfpdsgbmcvwrot"))        # So keys work with the Korean keyboard on
PRESS = {"Tab": "tab", "Enter": "enter", "Esc": "esc", "스페이스": " ", "Space": " "}        # Key names as written in the hints. Single characters stay as they are
MIN_COLS, MIN_ROWS = 40, 12        # Any smaller than this, and the text goes away and only fish are shown
REST = 20            # An AI quiet for this long (seconds) is taken to have finished its work
AWAY_FPS = 8         # While another window is in front. Processes are read half as often too
CROWDS = 0.25, 0.4, 0.65, 1.0, 1.4, 2.0      # How many fish + and - choose. 1 is what suits the window size
RECENT = tr("최근 CPU", "recent CPU")
ANYWHERE = frozenset("/owtrdgx?vsfbcpnm+=-_ ")        # Keys that work in every panel
GRAPH = 20           # Width of the selected fish's CPU graph
# Four groups: picking, looking, acting, and the rest
HELP = [(tr("고르기", "Pick"), [(tr("방향키 Tab", "Arrows Tab"), tr("고르기", "pick")), (tr("클릭", "Click"), tr("고르기", "pick")), ("/", tr("찾기", "find")), ("p", tr("부모에게 가기", "go to parent"))]),
        (tr("살펴보기", "Look"), [("w", tr("왜 느릴까", "why is it slow?")), ("o", tr("이것만 보기", "show only this")), ("t", tr("프로세스 트리", "family tree")), ("r", tr("지난 시간 보기", "look back")), ("d", tr("끝난 프로그램", "ended programs"))]),
        (tr("다루기", "Act"), [("x", tr("끄기", "kill")), ("s", tr("느리게", "slow down")), ("f", tr("잠깐 멈추기", "pause it")), ("b", tr("끝나면 알림", "notify at end")), ("c", tr("명령 복사", "copy command"))]),
        (tr("화면", "Screen"), [("+ -", tr("물고기 수", "more, fewer")), ("n", tr("이름 숨기기", "hide names")), ("v", tr("글자 숨기기", "hide all text")), (tr("스페이스", "Space"), tr("화면 정지", "hold still")), ("q", tr("나가기", "quit"))])]
LEGEND = [(tr("몸집", "Size"), tr("메모리", "memory")), (tr("색", "Color"), "CPU"), (tr("깊이", "Depth"), tr("나이", "age")), (tr("떼", "School"), tr("같은 앱", "same app")),
          (tr("해파리", "Jellyfish"), tr("시스템", "system")), (tr("달팽이", "Snail"), tr("셸", "shell")), (tr("게", "Crab"), tr("서버", "server")), (tr("고래", "Whale"), "Docker"), (tr("문어", "Octopus"), "AI"), (tr("해마", "Seahorse"), tr("데이터베이스", "database")),
          (tr("거북이", "Turtle"), tr("느려진 것", "slowed")), (tr("등불", "Lantern"), tr("고아", "orphan")), (tr("얼음", "Ice"), tr("멈춤", "stopped")), (tr("복어", "Puffer"), tr("디스크 대기", "disk wait")),
          (tr("뼈", "Bones"), tr("좀비", "zombie")), (tr("알갱이", "Specks"), tr("인터넷", "network")), (tr("음표", "Note"), tr("소리 냄", "sound")), (tr("커피", "Coffee"), tr("절전 막음", "no sleep")), (tr("수면", "Surface"), tr("최근 CPU", "past CPU")), (tr("모래", "Sand"), tr("디스크", "disk")), (tr("민달팽이", "Slug"), tr("고아 셸", "lost shell")), (tr("이끼", "Moss"), tr("하루 넘음", "over a day"))]

ALL = tr("모두 보기", "show all")            # The way back from "show only this"
ABSENT = {tr("커피", "Coffee"), tr("복어", "Puffer"), tr("뼈", "Bones")} if WINDOWS else set()        # What this system can never show

TOPICS = [tr("바쁨", "busy"), tr("서버", "server"), tr("DB", "DB"), tr("고아", "orphan"), tr("멈춤", "stopped"), tr("좀비", "zombie"), tr("메모리", "memory"), tr("인터넷", "network"), tr("디스크", "disk"), tr("GPU", "GPU"), tr("배터리", "battery"), tr("마이크", "mic"), tr("소리", "sound"), tr("잠", "awake"), tr("AI", "AI")]
MEANT = dict(zip(map(str.casefold, TOPICS), "busy server db orphan stopped zombie memory network disk gpu battery mic sound awake ai".split())) if LANG not in ("ko", "en") else {}        # Finding knows only Korean and English, so other languages are turned into English first
HOLDS = {MIC: (tr("마이크 쓰는 중", "using the mic"), tuple("마이크 mic microphone".split())), SOUND: (tr("소리 내는 중", "playing sound"), tuple("소리 스피커 sound speaker".split())), AWAKE: (tr("절전을 막는 중", "prevents sleep"), tuple("잠 커피 awake sleep coffee".split()))}      # Description and search words


def typed(text: str) -> str:
    """What to look for."""
    q = text.strip().casefold()
    return MEANT.get(q, q)


def plain(event):
    """The character to read as a command key. The same key even with the Korean keyboard or Caps Lock on."""
    return JAMO.get(event, event.lower() if isinstance(event, str) and len(event) == 1 else event)


def ago(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return tr("{s}초", "{s}s", s=s)
    if s < 3600:
        return tr("{minutes}분", "{minutes}m", minutes=s // 60)
    if s < 86400:
        return tr("{hours}시간 {minutes}분", "{hours}h {minutes}m", hours=s // 3600, minutes=s % 3600 // 60)
    return tr("{days}일 {hours}시간", "{days}d {hours}h", days=s // 86400, hours=s % 86400 // 3600)


def took(seconds: float) -> str:
    """Time taken. Down to the second within an hour, so runs are easy to compare."""
    s = max(0, round(seconds))
    return tr("{minutes}분 {seconds}초", "{minutes}m {seconds}s", minutes=s // 60, seconds=s % 60) if 60 <= s < 3600 else ago(s)


PAGES = {"5": "pageup", "6": "pagedown"}
KEYS = {"A": "up", "B": "down", "C": "right", "D": "left", "Z": "backtab", "I": "here", "O": "away"}
SEQUENCE = re.compile(r"\x1b(?:\[(<?[\d;]*)([A-Za-z~])|O([A-Z]))")
ASK = "\x1b]11;?\a"                                          # What color is the background?
TOLD = re.compile(r"\x1b\](?:11;rgba?:([\da-fA-F]+)/([\da-fA-F]+)/([\da-fA-F]+)[/\da-fA-F]*|1\d*;[^\x07\x1b]*)(?:\x07|\x1b\\)")
TELLING = re.compile(r"\x1b\](1(1(;([rgba]{0,4}(:[\da-fA-F/]{0,30}\x1b?)?)?)?)?)?")           # The answer, cut off halfway. Its letters must never count as keys


def parse_keys(data: str, final: bool = False) -> tuple[list, str]:
    """Turns incoming characters into a list of keys. An unfinished control sequence is left as the second value."""
    events: list = []
    while data:
        if data.startswith("\x1b[200~"):                    # Pasted text is thrown away whole
            end = data.find("\x1b[201~")
            if end < 0:
                return events, "" if final else data
            data = data[end + 6:]
            continue
        if data[0] == "\x1b":
            if m := TOLD.match(data):
                data = data[m.end():]
                if m[1]:
                    events.append("light" if bright([int(v, 16) * 255 / (16 ** len(v) - 1) for v in m.groups()]) > 0.3 else "dark")
                continue
            if len(data) > 1 and TELLING.fullmatch(data):
                return events, "" if final else data
            m = SEQUENCE.match(data)
            if m:
                data = data[m.end():]
                args, last, ss3 = m.groups()
                if args and args.startswith("<"):
                    nums = args[1:].split(";")
                    if last == "M" and len(nums) == 3 and nums[0] == "0":
                        events.append(("click", int(nums[1]) - 1, int(nums[2]) - 1))
                    elif last == "M" and nums[0] in ("64", "65"):
                        events.append("wheelup" if nums[0] == "64" else "wheeldown")
                elif last == "~" and args in PAGES:
                    events.append(PAGES[args])
                elif (last or ss3) in KEYS:
                    events.append(KEYS[last or ss3])
                continue
            if len(data) == 1 or re.fullmatch(r"\x1b(\[<?[\d;]*|O)", data):
                if not final:
                    return events, data
                events.append("esc")
                return events, ""
            events.append("esc")
            data = data[1:]
            continue
        c, data = data[0], data[1:]
        events.append({"\t": "tab", "\r": "enter", "\n": "enter", "\x7f": "back", "\b": "back"}.get(c, c))
    return events, ""


def per_sample(ask):
    """Asking the same thing about the same sample returns the last answer. The screen is drawn fifteen times a second, but a sample comes every 2 seconds."""
    def answer(self, *args):
        sample, known = self.answers
        if sample is not self.world.sample:
            self.answers = self.world.sample, known = self.world.sample, {}
        at = ask.__name__, *args
        if at not in known:
            known[at] = ask(self, *args)
        return known[at]
    return answer


class App:
    def __init__(self, source, cols: int, rows: int, demo: bool = False, seed: int | None = None) -> None:
        self.source, self.demo = source, demo
        self.cols, self.rows = cols, rows
        self.bare = False                   # All text is cleared away and only fish are shown
        self.world = World(cols, self.tank(), source.uid, seed)
        self.selected: tuple | None = None
        self.mode = "watch"                 # watch, confirm, search, only, tree, help, diary, net
        self.target: Proc | None = None
        self.force = False
        self.action = "kill"                # What the confirm panel is asking about: kill, freeze, net
        self.basket: set = set()            # The groups put in the net
        self.rank: dict = {}                # The order each group was first seen in since the net was opened
        self.point: tuple | None = None     # The group the net points at
        self.haul: tuple | None = None      # (what was caught with the net, when)
        self.slowed: dict = {}              # What was slowed down here
        self.easing: tuple | None = None    # What was just slowed down (name, family, power it was using, when)
        self.alarms: list = []              # Notifications waiting to go out
        self.clipboard = ""                 # Text to send to the clipboard
        self.address = ""                   # What to open in the browser
        self.caged: list = []               # What was in the net at the moment the confirm panel opened
        self.folders: dict = {}
        self.cut = False                    # Whether it ended without the user pressing quit
        self.iced: dict = {}                # What was frozen here
        self.thawed: dict = {}              # What was just thawed, and when
        self.asked_at = 0.0
        self.answer = 0                     # The line picked in the confirm panel. 0 is to leave it alone
        self.query, self.cursor = "", 0
        self.diary = Diary(source.uid)
        self.labels, self.paused = True, False
        self.spelled = False                # Arrow keys as a word, where the console can't draw arrows in one cell
        self.drawn = float("-inf")          # when the last frame was drawn
        self.message, self.message_until = "", 0.0
        self.escaped: set = set()           # Fish that resisted once
        self.quit = False
        self.saver = False                  # Screen saver. Any key ends it
        self.away = False                   # Another window is in front. The terminal tells us
        self.answers: tuple = None, {}      # (sample, answers already given for it). See per_sample
        self.guide: Guide | None = None     # Made when help is opened
        self.tape = Tape(source.uid)
        self.past: Past | None = None       # An aquarium that exists only while looking back
        self.working: dict = {}             # Working AIs: (since when, when last busy)
        self.lately: tuple | None = None    # The busy time that just passed (when, in one line)
        self.only: Only | None = None       # Show only this
        self.recipes: dict = {}             # What was ended or may end: (its command, one line that starts it again)
        self.tipped = False                 # Whether the way to start something again was told
        self.sought = ""                    # What was asked for on the command line, until it is found
        self.recent: list[list[Want]] = []  # Scopes seen before, newest first
        self.root: tuple | None = None      # Whom the family tree is about
        self.edge = rows                    # The row the bottom panel starts at. Clicking empty space below it does nothing
        self.zones: list = []               # Clickable places on the screen (row, left, right, what a click does). Written afresh on every draw
        self.resample = lambda: None

    # ------------------------------------------------------------ State

    @property
    def top(self) -> int:
        """The row the aquarium starts at. With enough room, one row above the title is left empty."""
        return 0 if self.bare or self.strip else 2 if self.rows >= 20 else 1

    @property
    def strip(self) -> bool:
        """A small window with no room for text."""
        return self.cols < MIN_COLS or self.rows < MIN_ROWS

    def tank(self) -> int:
        return max(1, self.rows) if self.strip else max(1, self.rows - 1) if self.bare else max(1, self.rows - self.top - (4 if self.roomy else 3))

    @property
    def roomy(self) -> bool:
        return self.rows >= 24

    @property
    def airy(self) -> int:
        """How many rows to leave empty between a list and the hints."""
        return int(self.rows >= 28)

    def resize(self, cols: int, rows: int) -> None:
        if (cols, rows) != (self.cols, self.rows):
            self.cols, self.rows = cols, rows
            if self.strip:
                self.mode, self.selected, self.bare, self.past = "watch", None, self.saver, None
            self.world.resize(cols, self.tank())
            if self.past:
                self.past.resize(cols, max(1, rows - self.top - 6 - self.airy))

    def view(self, bare: bool) -> None:
        self.bare = bare
        self.world.resize(self.cols, self.tank())

    def say(self, text: str, seconds: float = 4.5) -> None:
        self.message, self.message_until = text, time.monotonic() + seconds

    def everyone(self) -> list[Proc]:
        return self.world.sample.procs if self.world.sample else []

    def receive(self, sample) -> None:
        hooked = {k for k, c in self.world.creatures.items() if c.state == "hooked"}
        pinned = hooked | ({self.selected} if self.selected else set())
        aim = self.pointed()
        closed = False
        if self.only:
            self.sift(sample.procs)
            closed = not self.only                               # The shell being watched has closed. Say that first
        now = {p.key for p in sample.procs}                      # A closed shell never comes back, so don't offer to show it again
        self.recent = [r for r in ([w for w in r if not w.key or w.word not in SHELLS or w.key in now] for r in self.recent) if r]
        self.world.turn_day()
        self.world.update(sample, pinned)
        if self.demo and not self.tape.frames:
            self.tape.rehearse(sample, time.time())
            self.world.gift(True, sunk=True)
            self.world.gift(False, sunk=True)
        self.tape.add(sample, time.time(), self.world.only or set())
        busy = self.tape.lately(time.time())
        if busy is None:
            self.lately = None
        elif self.lately is None or self.lately[0] != self.tape.frames[busy][0]:
            then = self.tape.show(busy)
            _, name, ps = busiest(then.procs)[0]
            self.lately = then.at, f"CPU {then.cpu:.0f}%, {fit(name, 24)}" + (tr(" {count}마리", " ×{count}", count=len(ps)) if len(ps) > 1 else "")
        if self.past:
            self.past.where = self.tape.find(self.past.sample.at)
        for e in self.diary.update(sample.procs, time.time(), hooked | (self.haul[0] if self.haul else set())):
            if e.busy >= LONG and e.how != CAUGHT and self.near(e.proc.key):
                self.world.gift(e.lived >= 600)
                self.say(tr("{title}: {ago} 만에 끝났어요", "{title}: finished after {ago}", title=e.proc.title, ago=ago(e.lived)), 12)
        self.remember()
        here = {p.key: p for p in sample.procs if not p.zombie}
        for key in self.world.bells - here.keys():
            e = self.diary.entries.get(key)
            text = tr("{title}: {ago} 만에 끝났어요", "{title}: finished after {ago}", title=e.proc.title, ago=ago(e.lived)) if e else tr("기다리던 프로그램이 끝났어요", "The program you were waiting for has finished")
            self.alarms.append(text)
            self.say(text, 30)
        run = self.only.done if self.only else None
        if run:
            quick = self.only.quicker() if run.whole else 0
            self.tell(tr("{title}: {took} 만에 끝났어요", "{title}: finished in {took}", title=self.only.title, took=took(run.took)) + ("" if not quick else tr(". 지난번보다 {took} 빨라요", ", {took} faster than last time", took=took(quick)) if quick > 0 else tr(". 지난번보다 {took} 느려요", ", {took} slower than last time", took=took(-quick))), self.only.bell)
        self.world.bells &= here.keys()
        self.rested(here, time.time())
        self.folders = {}                                        # Asked again for each sample, because a shell can move to another folder
        self.slowed = {k: p for k, p in self.slowed.items() if k in here}
        now, still = time.monotonic(), {p.key: p for p in sample.procs if p.stopped}
        if self.easing and now - self.easing[3] > 5:             # How much was saved. It takes a couple of samples to know
            name, keys, before, _ = self.easing
            after, self.easing = sum(p.watts for p in sample.procs if p.key in keys), None
            if before >= 0.5 and after < before * 0.7 and keys & here.keys():
                self.say(tr("{name}: 쓰는 전력이 {before:.1f}W에서 {after:.1f}W로 줄었어요", "{name}: power went down from {before:.1f}W to {after:.1f}W", name=name, before=before, after=after), 8)
        self.iced = {k: p for k, p in self.iced.items() if k in still or now - p[1] < 5}
        for key, when in list(self.thawed.items()):
            if now - when > 1:
                del self.thawed[key]
                if key in still:                                 # Programs that use the screen can't wake up by themselves in the background
                    self.say(tr("{title}: 다시 멈췄어요. 띄운 터미널에서 fg를 입력하세요", "{title}: stopped again. Type fg in the terminal it came from", title=still[key].title), 8)
        c = self.world.creatures.get(self.selected)
        if self.selected and (c is None or not c.alive):
            if c and c.state == "dead" and not closed:
                self.say(tr("{title}: 스스로 끝났어요", "{title}: ended by itself", title=c.proc.title))
            self.selected = None
        if self.mode == "tree" and self.root and self.root not in {p.key for p in sample.procs}:
            self.mode = "watch"                                  # The one the family tree was about has ended, so there is nothing left to show
        if aim is not None:                                      # Rows trade places as the numbers change. Stay on the same one
            self.cursor = next((i for i, row in enumerate(self.listed()) if row == aim), self.cursor)
        if self.sought:
            self.found()
        if self.mode == "confirm" and self.target and self.target.key not in {p.key for p in sample.procs}:
            self.mode = "watch"

    def listed(self) -> list:
        """What each row of the open list stands for. The net keeps its own order, so it isn't here."""
        return ([ps[0].key for _, ps in self.lineage()] if self.mode == "tree" else [p.key for p in self.matches()] if self.mode == "search"
                else [o.want for o in self.offers(self.query)] if self.mode == "only" else [e.proc.key for e in self.diary.rows()] if self.mode == "diary" else [])

    def pointed(self):
        """The row the user moved to. None at the top, where the best match belongs."""
        rows = self.listed() if self.cursor else []
        return rows[self.cursor] if self.cursor < len(rows) else None

    @per_sample
    def at_work(self, pid: int) -> bool:
        """Whether an AI is working. It is near 0% at rest, and always over 1% at work, because it keeps drawing text."""
        return sum(p.cpu for p in self.everyone() if p.pid == pid) + sum(p.cpu for p in descendants(self.everyone(), pid)) >= 0.8

    def rested(self, here: dict, now: float) -> None:
        """An AI doesn't exit when its work is done, so going quiet after working counts as one job finished."""
        self.working = {k: v for k, v in self.working.items() if k in here}
        for key, p in here.items():
            if not p.agent:
                continue
            since, last = self.working.get(key, (now, 0.0))
            if last:
                since, last = since + self.diary.slept, last + self.diary.slept      # A night with the lid closed is neither work nor rest
            if self.at_work(p.pid):
                self.working[key] = since, now
            elif last and now - last >= REST:
                del self.working[key]
                text = tr("{title}: {ago} 일하고 쉬고 있어요", "{title}: worked for {ago}, resting now", title=p.title, ago=ago(last - since))
                if last - since >= LONG and self.near(key):
                    self.world.gift(last - since >= 600)
                    self.say(text, 12)
                if key in self.world.bells:
                    self.world.bells.discard(key)
                    self.alarms.append(text)
                    self.say(text, 30)

    def near(self, key: tuple) -> bool:
        """Whether it is inside the scope being shown."""
        return self.world.only is None or key in self.world.only

    def sift(self, procs: list[Proc], fresh: bool = False) -> None:
        """Sets the scope of "show only this" again. What just ended stays once more, so that news of it can be told."""
        old = self.only.keys
        places = self.source.places(procs) if self.only.folders else {}
        for want, p in self.only.sift(procs, self.source.owners(procs), time.time(), places):
            if want.word in self.world.bobs:
                self.world.hail[p.key] = self.world.bobs[want.word]
            self.tell(tr("{title}: 켜졌어요", "{title}: started", title=p.title), self.only.bell)
        if self.only.over:
            self.say(tr("{name}: 닫혀서 다시 모두 보여 줄게요", "{name}: closed, so everything is back", name=self.only.name), 8)
            self.only = self.tape.only = None
            return self.world.focus(None, fresh=True)
        self.world.focus(self.only.keys | old, [w.word for w in self.only.waiting], fresh, self.only.up)
        self.world.awaited = self.only.bell

    def tell(self, text: str, ring: bool) -> None:
        self.say(text, 30 if ring else 8)
        if ring:
            self.alarms.append(text)

    def record(self, run: Run) -> str:
        """2m 13s · peak CPU 640% · 3.1GB · 14 fish · 41s faster than the last"""
        gap, power = self.only.quicker(), run.joules / 3600
        return self.facts(took(run.took), tr("최대 CPU {cpu:.0f}%", "peak CPU {cpu:.0f}%", cpu=run.cpu), size(run.mb), tr("{many}마리", "{many} fish", many=run.many), *[f"{power:.1f}Wh"] * (power >= 0.05),
                          *[tr("그 전보다 {took} 빠름", "{took} faster than before", took=took(gap)) if gap > 0 else tr("그 전보다 {took} 느림", "{took} slower than before", took=took(-gap))] * bool(gap))

    def narrow(self, wants: list[Want]) -> None:
        """Shows only this. An empty list shows everything again."""
        if self.only:
            self.recent = [r for r in [self.only.wants, *self.recent] if r][:3]
        self.only = self.tape.only = Only(wants, time.time()) if wants else None
        self.recent = [r for r in self.recent if r != wants]
        self.answers = None, {}                                  # Answers such as what to catch with the net change now
        sample = self.world.sample
        if self.only and sample:
            self.sift(sample.procs, fresh=True)
        else:                                                    # If nothing has been read yet, wait in an empty aquarium
            self.world.focus(set() if self.only else None, fresh=True)
        if self.selected and not self.near(self.selected):
            self.selected = None
        if sample:
            self.world.update(sample, {self.selected} if self.selected else set())

    def alone(self) -> None:
        """Only the selected fish and what is under it. If that is already all that's shown, everything again."""
        c = self.world.creatures.get(self.selected)
        if c is None:
            self.mode, self.query, self.cursor = "only", "", 0
            return
        if self.topmost(c):
            self.narrow([])
            return self.say(tr("다시 모두 보여 줄게요", "Showing everything again"))
        p = c.proc
        flock = c.boss is None and c.mates > 1 and not c.apart and c.kind in ("fish", "crab")      # The whole school, if it is the leader
        want = Want(p.app, exact=True) if flock else Want(p.title, key=p.key)
        self.narrow([want])
        self.say(tr("{word}만 볼게요. 한 번 더 o를 누르면 다시 모두 보여요", "Showing only {word}. Press o again to see everything", word=want.word), 8)

    def topmost(self, c: Creature) -> bool:
        """Whether it is the only top of the current scope. With several, the scope can still narrow to one of them."""
        return bool(self.only) and self.only.tops == {c.key}

    @per_sample
    def offers(self, text: str) -> list[Offer]:
        everyone = self.everyone()
        return offers(text, everyone, self.owners(), self.source.uid, self.places(), self.recent)

    @per_sample
    def owners(self) -> dict[int, int]:
        return self.source.owners(self.everyone())

    @per_sample
    def places(self) -> dict[int, str]:
        return self.source.places(self.everyone())

    @per_sample
    def lineage(self) -> list[tuple[int, list[Proc]]]:
        """The family tree: ancestors and descendants of the selection, or the whole current scope if nothing is selected."""
        everyone = self.everyone()
        tree, me = Tree(everyone, self.owners()), next((p for p in everyone if p.key == self.root), None)
        if me is None:
            return tree.rows([p for p in everyone if self.only and p.key in self.only.tops])
        up = tree.above(me, everyone)
        return [(i, [p]) for i, p in enumerate(up)] + tree.rows([me], len(up))

    def key_tree(self, event: str) -> None:
        rows = self.lineage()
        self.cursor = max(0, min(self.cursor, len(rows) - 1))
        if event in ("esc", "q", "t"):
            self.mode = "watch"
        elif event in ("up", "k", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "j", "tab"):
            self.cursor = min(max(0, len(rows) - 1), self.cursor + 1)
        elif event in ("enter", "o", "x") and rows:
            self.mode = "watch"
            self.show(max(rows[self.cursor][1], key=lambda p: p.cpu))
            if event == "o":
                self.alone()
            elif event == "x":
                self.ask("kill")
        else:
            self.pass_on(event, max(rows[self.cursor][1], key=lambda p: p.cpu) if rows else None)

    def key_only(self, event: str) -> None:
        found = self.offers(self.query)
        if event == "esc":
            self.mode = "watch"
        elif event == "back":
            self.query, self.cursor = self.query[:-1], 0
        elif event in ("up", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "tab"):
            self.cursor = min(max(0, len(found) - 1), self.cursor + 1)
        elif event == "enter":
            self.mode = "watch"
            if found:                                            # Keeps what was typed before the comma and picks only the last one
                before, o = parse(self.query.rpartition(",")[0]), found[min(self.cursor, len(found) - 1)]
                self.selected = None
                self.narrow([*before, *(w for w in (o.want, *o.more) if w not in before)])
                if len(self.only.tops) == 1:                     # If there is only one, select it, so it can be killed or slowed right away
                    self.selected = next(iter(self.only.tops))
                    self.world.update(self.world.sample, {self.selected})
        elif len(event) == 1 and event.isprintable() and len(self.query) < 60:
            self.query, self.cursor = self.query + event, 0

    def tick(self, dt: float) -> None:
        self.world.step(dt, self.paused)
        if self.guide and self.mode == "help":
            self.guide.step(dt)
        if self.past:
            self.past.step(dt)
        if self.haul and time.monotonic() - self.haul[1] > 6:
            keys, _ = self.haul
            left = {p.key: p for p in self.everyone() if p.key in keys and not p.zombie}
            self.haul = None
            self.escaped |= left.keys()
            self.world.caught += len(keys) - len(left)
            self.say(tr("{count}개를 껐어요", "Killed {count}", count=len(keys) - len(left)) + (tr(". {fit} 등 {count}개는 안 꺼졌어요", ". {count} didn't quit, like {fit}", fit=fit(next(iter(left.values())).title, 16), count=len(left)) if left else ""), 8)
        for c in self.world.creatures.values():
            if c.state == "hooked" and c.since > 6:
                self.world._set(c, "swim")
                self.escaped.add(c.key)
                self.say(tr("{title}: 안 꺼졌어요. 다시 x를 누르면 강제로 꺼요", "{title}: didn't quit. Press x again to force it", title=c.proc.title), 8)

    def due(self, now: float, news: bool) -> bool:
        """Whether to draw this frame. Little moves while the view is held still, so once a second is enough for clocks and messages."""
        held = self.paused and not (self.past or self.haul or self.mode == "help" or self.world.moving)
        if held and not news and now < self.drawn + 1:
            return False
        self.drawn = now
        return True

    def select(self, c: Creature | None) -> None:
        self.selected = c.key if c else None

    # ------------------------------------------------------------ Controls

    def key(self, event) -> None:
        if event in ("here", "away"):
            self.away = event == "away"
            return
        if self.saver:
            self.quit = True
            return
        if event in ("wheelup", "wheeldown", "pageup", "pagedown"):        # Only in lists. Brushing past the aquarium does nothing
            if self.strip or self.bare or self.mode not in ("net", "why", "tree", "search", "only", "diary"):
                return
            for _ in range(7 if event.startswith("page") else 0):
                self.key("up" if event == "pageup" else "down")
            event = event[5:] if event.startswith("wheel") else event[4:]
        self.sought = ""
        zones, self.zones = self.zones, []                       # Used only once, so an old spot isn't clicked after the screen has changed
        if isinstance(event, tuple):
            hit = next((do for y, left, right, do in reversed(zones) if y == event[2] and left <= event[1] < right), None)
            if hit is not None:
                return self.press(hit)
        if self.strip:                                           # Nothing should be caught while it can't be seen
            if plain(event) == "q":
                self.quit = True
            elif plain(event) == "m":
                self.world.feed()
            elif isinstance(event, tuple):
                self.world.feed(event[1])
            return
        if self.bare:                                            # Any key comes back. A click only drops food there
            if not isinstance(event, tuple):
                return self.view(False)
            return None if self.world.chest(event[1], event[2] - self.top) else self.world.feed(event[1])
        if self.mode == "back":
            return self.key_back(event)
        if isinstance(event, tuple):
            if not self.top <= event[2] < self.edge:             # Empty parts of the message or the header. Don't lose the selection
                return
            if self.mode == "help":                              # Don't select a fish hidden behind the guide
                self.mode = "watch"
            elif self.mode in ("watch", "diary"):
                watching, self.mode = self.mode == "watch", "watch"
                x, y = event[1], event[2] - self.top
                found = self.world.at(x, y)
                if self.world.chest(x, y) and found is None:     # The treasure chest opens even behind a crab. The selection stays
                    return
                if found is None and self.world.souvenir(x, y):
                    return self.say(tr("오래 걸린 작업이 끝날 때마다 하나씩 놓여요. 큰 것은 10분 넘게 걸린 작업이에요", "One is left here each time a long job finishes. A big one took over 10 minutes"), 8)
                if watching and found is None and 0 <= y < self.world.h and not self.selected:
                    self.world.feed(x)                           # Clicking empty water drops food
                self.select(found)
            return
        if self.mode == "search":
            return self.key_search(event)
        if self.mode == "only":
            return self.key_only(event)
        event = plain(event)
        if self.mode == "net":
            return self.key_net(event)
        if self.mode == "why":
            return self.key_why(event)
        if self.mode == "tree":
            return self.key_tree(event)
        if self.mode == "confirm":
            if event in ("y", "Y", "enter"):
                if time.monotonic() - self.asked_at < 0.35:    # Ignore accidental repeated presses
                    return
                if event != "enter" or self.answer == 1:
                    self.cast()
                else:
                    self.mode = "watch"
            elif event in ("up", "down", "j", "k", "tab"):
                self.answer = 1 - self.answer
            elif event in ("n", "N", "esc", "q", "x"):
                self.mode = "watch"
            return
        if self.mode == "diary":
            return self.key_diary(event)
        if self.mode == "help":                                  # Close, and if the key belongs to another feature, do that as well
            self.mode = "watch"
            if event != "q" and (event == "?" or event not in ANYWHERE):
                return
        if event == "q":
            self.quit = True
        elif event == "esc":
            if self.only and not self.selected:
                self.narrow([])
            self.selected = None
        elif event == "enter":
            self.visit()
        elif event == "o":
            self.alone()
        elif event == "t":
            if not (self.selected or self.only and self.only.tops):
                return self.say(tr("먼저 방향키나 마우스로 물고기를 고르세요", "Pick a fish first, with the arrow keys or the mouse"))
            self.mode, self.root, self.answers = "tree", self.selected, (None, {})
            self.cursor = next((i for i, (_, ps) in enumerate(self.lineage()) if ps[0].key == self.selected), 0)
        elif event == "?":
            self.mode = "help"
        elif event == "d":
            self.mode, self.cursor = "diary", 0
        elif event == "/":
            self.mode, self.query, self.cursor = "search", "", 0
        elif event == "v":
            self.selected = None
            self.view(True)
        elif event == "n":
            self.labels = not self.labels
            self.say(tr("이름을 다시 보여 줄게요", "Names are back") if self.labels else tr("이름을 숨겼어요. n을 누르면 다시 나와요", "Names are hidden. Press n to bring them back"))
        elif event == " ":
            self.paused = not self.paused
        elif event in ("+", "=", "-", "_"):
            self.crowd(1 if event in "+=" else -1)
        elif event == "x":
            self.ask("kill") if self.selected in self.world.creatures else self.cast_about()        # From the list, if nothing is selected
        elif event == "f":
            self.ask("freeze")
        elif event == "s":
            self.slow()
        elif event == "b":
            self.bell()
        elif event == "c":
            self.copy()
        elif event == "g":
            self.cast_about()
        elif event == "w":
            self.mode, self.cursor = "why", 0
        elif event == "m":
            self.world.feed()
        elif event == "r":
            self.rewind()
        elif event == "p":
            self.parent()
        elif event in ("tab", "backtab"):
            self.cycle(1 if event == "tab" else -1)
        elif event in ("left", "h", "down", "j", "up", "k", "right", "l"):
            dx, dy = {"left": (-1, 0), "h": (-1, 0), "right": (1, 0), "l": (1, 0),
                      "up": (0, -1), "k": (0, -1), "down": (0, 1), "j": (0, 1)}[event]
            now = self.world.creatures.get(self.selected)
            if now is None:
                self.cycle(1)
            else:
                self.select(self.world.toward(now, dx, dy) or now)

    def pass_on(self, event: str, on: Proc | None = None) -> None:
        """A key the open panel doesn't use. Other features work without closing the panel first. on is what the panel points at."""
        if event not in ANYWHERE:
            return
        mode, self.mode = self.mode, "watch"
        if on and event in "sfbcpot":
            self.show(on)
        self.key(event)
        if event in "nm+=-_ " and self.mode == "watch":          # Keys that only change the view leave the panel open
            self.mode = mode

    def press(self, do) -> None:
        """A mouse click on a hint, a list row or a state in the header."""
        if isinstance(do, str):
            return self.key(do)
        what, which = do
        if what == "find":
            self.mode, self.query, self.cursor = "search", which, 0
        elif self.mode == "confirm":                             # Only picks. Killing takes the confirm as well
            self.answer = which
        elif which == self.cursor:                               # Clicking the pointed row again picks it
            self.key(" " if self.mode == "net" else "enter")
        else:
            if self.mode == "net" and which < len(groups := self.catch()):
                self.point = groups[which][:2]
            self.cursor = which

    def crowd(self, step: int) -> None:
        """More fish, or fewer with only the big ones left."""
        at = CROWDS.index(self.world.many) + step
        if not 0 <= at < len(CROWDS):
            return self.say(tr("더 줄일 수 없어요", "That's as few as it gets") if step < 0 else tr("더 늘릴 수 없어요", "That's as many as it gets"))
        was, self.world.many = self.world.cap, CROWDS[at]
        self.world.resize(self.cols, self.world.h)
        if self.world.cap == was:                                # A small or large window won't change any further
            self.world.many = CROWDS[at - step]
            return self.say(tr("이 창에서는 더 줄일 수 없어요", "That's as few as this window gets") if step < 0 else tr("이 창에서는 더 늘릴 수 없어요", "That's as many as this window holds"))
        if self.world.sample:
            self.world.update(self.world.sample, {self.selected} if self.selected else set())
        self.say(tr("{cap}마리까지 보여 줄게요", "Showing up to {cap} fish", cap=self.world.cap) + (tr(". 창에 알맞은 만큼이에요", ", a good fit for this window") if self.world.many == 1 else tr(". 많이 쓰는 것부터 남겨요", ", keeping the heaviest") if step < 0 else ""))

    def cycle(self, step: int) -> None:
        order = sorted(self.world.pickable(), key=lambda c: (-c.proc.rss, c.proc.pid))
        if not order:
            return
        keys = [c.key for c in order]
        at = keys.index(self.selected) + step if self.selected in keys else (0 if step > 0 else -1)
        self.selected = keys[at % len(keys)]

    def show(self, proc: Proc) -> None:
        """Selects. Brings in something that wasn't in the aquarium."""
        if not self.near(proc.key):
            bell = self.only.bell                                # Adds one instead of dropping what is being shown
            self.narrow([*self.only.wants, Want(proc.title, key=proc.key)])
            self.only.bell = bell
            self.say(tr("{title}도 함께 보여 줄게요", "Showing {title} too", title=proc.title), 8)
        self.selected = proc.key
        self.world.update(self.world.sample, {proc.key})

    def parent(self) -> None:
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("먼저 방향키나 마우스로 물고기를 고르세요", "Pick a fish first, with the arrow keys or the mouse"))
        up = next((p for p in self.everyone() if p.pid == c.proc.ppid and p.pid > 1), None)
        if up is not None and not self.near(up.key):
            return self.say(tr("{title}: 여기가 맨 위예요. 그 위는 다시 모두 볼 때 나와요", "{title}: this is the top here. Show everything to go higher", title=c.proc.title))
        if up is None:
            return self.say(tr("{title}: 부모가 없어요", "{title}: has no parent", title=c.proc.title) if c.proc.orphan else tr("{title}: 부모가 시스템이에요", "{title}: its parent is the system", title=c.proc.title))
        self.show(up)

    def slow(self) -> None:
        """Moves it to low priority or back. Asks first only where it can't be undone (Linux)."""
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("먼저 방향키나 마우스로 물고기를 고르세요", "Pick a fish first, with the arrow keys or the mouse"))
        on = not c.proc.slow
        if on and self.source.sticky(c.proc):
            return self.ask("slow")
        self.ease(c, on)

    def ease(self, c: Creature, on: bool) -> None:
        name = c.proc.title
        problem = self.source.protected(c.proc, self.everyone()) or self.source.slow(c.proc, on)
        self.say(problem or (tr("{name}: 다른 일에 자리를 비켜 주며 느리게 돌아요. s를 누르면 원래 속도로", "{name}: now runs slowly and makes way for others. Press s for full speed", name=name) if on else tr("{name}: 원래 속도로 돌아왔어요", "{name}: back to full speed", name=name)), 7)
        if not problem:
            self.slowed.pop(c.key, None)
            family = [c.proc, *self.family(c.key)]
            self.easing = (name, {p.key for p in family}, sum(p.watts for p in family), time.monotonic()) if on else None
            if on:
                self.slowed[c.key] = c.proc
            self.resample()

    def bell(self) -> None:
        c = self.world.creatures.get(self.selected)
        if c is None and self.only:                              # The whole current scope, if nothing is selected
            self.only.bell = self.world.awaited = not self.only.bell
            return self.say(f"{self.only.title}: " + ((tr("켜지거나 다 끝나면 소리와 알림으로 알려 줄게요", "you'll get a sound and a notification when it starts and when it's done") if self.demo or notifies() else tr("켜지거나 다 끝나면 소리로 알려 줄게요", "you'll hear a sound when it starts and when it's done")) if self.only.bell else tr("알림을 껐어요", "won't notify you anymore")))
        if c is None:
            return self.say(tr("먼저 방향키나 마우스로 물고기를 고르세요", "Pick a fish first, with the arrow keys or the mouse"))
        if c.proc.zombie:
            return self.say(tr("이미 끝난 프로세스예요", "This process has already ended"))
        self.world.bells ^= {c.key}
        self.say(f"{c.proc.title}: " + (tr("알림을 껐어요", "won't notify you anymore") if c.key not in self.world.bells else (tr("일을 마치면", "when it finishes working,") if c.proc.agent else tr("끝나면", "when it ends,")) + (tr(" 소리와 알림으로 알려 줄게요", " you'll get a sound and a notification") if self.demo or notifies() else tr(" 소리로 알려 줄게요", " you'll hear a sound"))))

    def copy(self) -> None:
        """Copies the folder and command, so something killed can be started again later."""
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("먼저 방향키나 마우스로 물고기를 고르세요", "Pick a fish first, with the arrow keys or the mouse"))
        self.hand(c.proc, self.recipe(c.proc))

    def recipe(self, proc: Proc) -> str:
        """One line that starts it again. Empty if it can't be kept exact. Only while it is alive."""
        command = self.source.command(proc) if len(proc.args) < LONG_ARGS else ""       # Running a cut-off command could do something unintended
        place = self.source.folder(proc) if command and not proc.bundled else ""
        return self.source.recipe(place if place != "/" else "", command) if command else ""

    def site(self) -> str:
        """The address of the server picked. Empty if a browser has nothing to show for it."""
        c = self.world.creatures.get(self.selected)
        p = c.proc if c else None
        return f"http://localhost:{p.ports[0]}" if p and p.server and p.uid == self.source.uid and not (p.system or p.database or p.zombie) else ""

    def visit(self) -> None:
        url = self.site()
        if url and self.demo:
            self.say(tr("연습이라 진짜로 열지는 않아요: {url}", "Just practice, so it isn't really opened: {url}", url=url))
        elif url:
            self.address = url

    def hand(self, proc: Proc, recipe: str) -> None:
        if not recipe:
            return self.say(tr("명령이 너무 길어서 복사하지 않았어요", "The command is too long, so it wasn't copied") if len(proc.args) >= LONG_ARGS else tr("그대로 옮길 수 없는 명령이라 복사하지 않았어요", "This command can't be copied exactly, so it wasn't copied"))
        self.clipboard = recipe
        self.say(tr("복사했어요: {recipe}", "Copied: {recipe}", recipe=recipe))

    def remember(self) -> None:
        """How to start each program again, noted while it is alive. Once it has ended, nobody can tell."""
        known, self.recipes = self.recipes, {}
        for key, e in self.diary.entries.items():
            args, recipe = known.get(key, (None, ""))
            self.recipes[key] = (args, recipe) if e.end or args == e.proc.args else (e.proc.args, self.recipe(e.proc) or recipe)      # One that is just ending has lost its command, and some write a title over it

    def key_diary(self, event: str) -> None:
        found = self.diary.rows()
        e = found[min(self.cursor, len(found) - 1)] if found else None
        if event in ("up", "k", "backtab", "down", "j", "tab"):
            self.cursor = max(0, min(len(found) - 1, self.cursor + (1 if event in ("down", "j", "tab") else -1)))
        elif event == "c" and e:                                 # To start again what has ended, or was killed by mistake
            self.mode = "watch"
            self.hand(e.proc, self.recipes.get(e.proc.key, (None, ""))[1])
        elif event == "enter" and e and not e.end:
            self.mode = "watch"
            self.show(e.proc)
        elif event not in ANYWHERE or event == "d":              # Any other key closes it
            self.mode = "watch"
        else:
            self.pass_on(event, e.proc if e and not e.end else None)

    @per_sample
    def suspects(self) -> list[tuple[str, str, list[Proc]]]:
        """What is worth catching with the net: (name, reason, processes). Nothing is picked automatically."""
        found: dict[tuple, list[Proc]] = {}
        everyone, now = self.everyone(), time.time()
        apps = {p.pid for p in everyone if p.bundled}                  # Servers run by an app are the app's own business
        for p in everyone:
            if p.uid != self.source.uid or p.system or p.zombie or p.database or not self.near(p.key):        # A database is quiet for days and still needed
                continue
            e = self.diary.entries.get(p.key)
            why = (p.trouble if p.orphan or p.stopped
                   else tr("포트 {port} 연 채 쉬는 중", "idle on port {port}", port=p.ports[0]) if p.server and p.cpu < 1 and p.ppid not in apps and now - p.start > 86400
                   else tr("계속 바쁨", "busy nonstop") if p.key in self.world.toiled else "")
            if why and not self.source.protected(p, everyone):
                found.setdefault((p.title, why), []).append(p)
        rank = {ORPHAN: 0, STOPPED: 1}
        return sorted(((name, why, ps) for (name, why), ps in found.items()),
                      key=lambda g: (rank.get(g[1], 2), -len(g[2]), -sum(p.rss for p in g[2]), g[0]))

    @per_sample
    def others(self) -> list[tuple[str, str, list[Proc]]]:
        """Everything else that can be killed. Only the main process of an app, and only the topmost of the rest. Helpers go along with them."""
        found: dict[str, list[Proc]] = {}
        everyone, odd = self.everyone(), {p.key for _, _, ps in self.suspects() for p in ps}
        for p in everyone:
            if p.uid == self.source.uid and not (p.system or p.zombie) and p.key not in odd and self.near(p.key):
                found.setdefault(p.app if p.bundled else p.title, []).append(p)
        out = []
        for name, ps in found.items():
            pids = {p.pid for p in ps}
            tops = [leader_of(ps)] if ps[0].bundled else [p for p in ps if p.ppid not in pids]
            tops = [p for p in tops if not self.source.protected(p, everyone)]
            if tops:
                out.append((name, "", tops))
        return sorted(out, key=lambda g: (-self.weigh(g[2])[0] - 3 * self.weigh(g[2])[1], g[0]))

    def weigh(self, procs: list[Proc]) -> tuple[float, float]:
        """Memory (MB) and CPU, descendants included."""
        every = {q.key: q for p in procs for q in [p, *self.family(p.key)]}.values()
        return sum(q.mb for q in every), sum(q.cpu for q in every)

    def catch(self) -> list[tuple[str, str, list[Proc]]]:
        """Everything the net can hold, likely ones first. Keeps the first-seen order, so rows don't swap while the user is choosing."""
        groups = [*self.suspects(), *self.others()]
        for g in groups:
            self.rank.setdefault(g[:2], len(self.rank))
        groups.sort(key=lambda g: self.rank[g[:2]])
        self.cursor = next((i for i, g in enumerate(groups) if g[:2] == self.point), max(0, min(self.cursor, len(groups) - 1)))
        self.point = groups[self.cursor][:2] if groups else None
        return groups

    def cast_about(self) -> None:
        """Opens the net."""
        self.mode, self.cursor, self.basket, self.rank, self.point = "net", 0, set(), {}, None

    @per_sample
    def family(self, key: tuple) -> list[Proc]:
        """All descendants of this process."""
        return descendants(self.everyone(), key[0])

    def work(self, procs: list[Proc]) -> str:
        """What these processes and their descendants are doing now. Empty if idle."""
        family = [q for p in procs for q in [p, *self.family(p.key)] if q.cpu >= 1 or MIC in q.holds or SOUND in q.holds]
        return max(family, key=lambda q: q.cpu).title if family else ""

    def warning(self, procs: list[Proc]) -> str:
        """What would be noticed right after killing: a call or music cuts off, or the computer can sleep again."""
        family = [q for p in procs for q in [p, *self.family(p.key)]]
        holds, bases = {hold for q in family for hold in q.holds}, list(dict.fromkeys(q.title for q in family if q.database))
        return (tr("{fit}: 데이터베이스예요. 쓰던 프로그램에 오류가 날 수 있어요", "{fit} is a database. Programs using it may fail", fit=fit(', '.join(bases), 24)) if bases else
                tr("지금 마이크를 쓰는 중이에요. 통화나 녹음이 끊겨요", "It's using the mic. A call or recording would be cut off") if MIC in holds else tr("지금 소리를 내는 중이에요", "It's playing sound right now") if SOUND in holds
                else tr("컴퓨터의 절전을 막는 중이에요. 끄면 잠들 수 있어요", "It's keeping the computer awake. Without it the computer may sleep") if AWAKE in holds else "")

    def basketful(self) -> list[Proc]:
        return [p for name, why, ps in self.catch() if (name, why) in self.basket for p in ps]

    def key_net(self, event: str) -> None:
        groups = self.catch()
        step = {"up": -1, "k": -1, "down": 1, "j": 1, "tab": 1, "left": -8, "right": 8}.get(event, 0)
        if event in ("esc", "q", "g", "x"):
            self.mode = "watch"
        elif step and groups:
            self.cursor = max(0, min(len(groups) - 1, self.cursor + step))
            self.point = groups[self.cursor][:2]
        elif event == "/":
            self.mode, self.query, self.cursor = "search", "", 0
        elif event == " " and groups:
            self.basket ^= {groups[self.cursor][:2]}
        elif event == "a":
            every = {g[:2] for g in groups if g[1] and not self.work(g[2])}      # Only the likely ones. Those at work and all the others can only be added one at a time
            self.basket = set() if self.basket >= every else every
        elif event == "enter" and groups:
            if not self.basket:                                  # The one pointed at, if none were added
                self.basket = {groups[self.cursor][:2]}
            self.action, self.mode, self.target, self.force = "net", "confirm", None, False
            self.caged = self.basketful()                        # Leave alone what appeared while we were asking
            self.asked_at, self.answer = time.monotonic(), 0
        elif event != " ":
            self.pass_on(event, max(groups[self.cursor][2], key=lambda p: p.cpu) if groups else None)

    def reasons(self) -> list[Reason]:
        """Why it is slow, or why it was at the time being shown."""
        if self.past:
            return reasons(self.past.sample, self.past.gains, toiled=self.past.toiled)
        return self.now_slow()

    @per_sample
    def now_slow(self) -> list[Reason]:
        return reasons(self.world.sample, self.world.gains, toiled=self.world.toiled) if self.world.sample else []

    def key_why(self, event: str) -> None:
        found = self.reasons()
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        if self.past and event not in ("up", "k", "backtab", "down", "j", "tab"):       # What is past can only be looked at. Its programs may be gone
            if event == "enter" and found:
                alive = {p.key: p for p in self.everyone()}
                mine = next((alive[p.key] for _, _, ps in found[self.cursor].who for p in ps if p.key in alive), None)
                if mine is None:
                    return
                self.mode, self.past = "watch", None
                return self.show(mine)
            if event in ("esc", "q", "w", "r", "left", "right", "h", "l"):
                self.mode = "back"
                return self.key_back(event) if event in ("left", "right", "h", "l") else None
            if event in ANYWHERE and event not in "sfbcpxg":
                self.key_back(event)
            return
        if event in ("esc", "q", "w"):
            self.mode = "watch"
        elif event in ("up", "k", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "j", "tab"):
            self.cursor = min(max(0, len(found) - 1), self.cursor + 1)
        elif event in ("enter", "s", "x"):
            mine = [p for _, _, ps in (found[self.cursor].who if found else []) for p in ps[:1]]
            if mine or event == "enter":
                self.mode = "watch"
            if mine:                                             # The ones we can act on first
                everyone = self.everyone()
                self.show(next((p for p in mine if not self.source.protected(p, everyone)), mine[0]))
                if event != "enter":                             # Slows or kills right from here. Killing still asks
                    self.key(event)
        else:
            mine = [p for _, _, ps in (found[self.cursor].who if found else []) for p in ps[:1]]
            self.pass_on(event, mine[0] if mine else None)

    def rewind(self) -> None:
        """Back in time. Starts from the busy time that just passed, or else from now."""
        if len(self.tape.frames) < 6:
            self.say(tr("아직 지난 기록이 없어요. 켠 뒤로 5초마다 적고 있어요", "No history yet. It takes a note every 5 seconds"))
            return
        self.mode, self.selected = "back", None
        self.past = Past(self.cols, max(1, self.rows - self.top - 6 - self.airy), self.source.uid, self.tape)
        peaks = self.tape.peaks() if self.only and not self.only.run else []             # If what was being shown has already ended, go to when it was busy
        self.past.visit(peaks[0] if peaks else self.tape.find(self.lately[0]) if self.lately and not self.only else len(self.tape.frames) - 1)

    def key_back(self, event) -> None:
        past, last = self.past, len(self.tape.frames) - 1
        event = event if isinstance(event, tuple) else plain(event)
        step = max(1, round(last / (self.cols * 2)))             # One dot at a time; up and down jump further
        to = past.where
        if event in ("esc", "q", "r", "enter"):
            self.mode, self.past = "watch", None
            return
        if event == "n":
            self.labels = not self.labels
            return
        if event == "w":                                         # Why it was slow then
            self.mode, self.cursor = "why", 0
            return
        if event in ("/", "o", "t", "d", "?", "v"):              # Comes back to now and does that. Keys that kill or slow aren't taken from an old screen
            self.mode, self.past = "watch", None
            return self.key(event)
        if isinstance(event, tuple):                             # Clicking the wave sends the boat there
            if self.top <= event[2] < self.top + past.surface:
                to = round(event[1] / max(1, self.cols - 1) * last)
        elif event in ("tab", "backtab"):
            peaks, near = self.tape.peaks(), max(2, last // 40)
            before = [i for i in peaks if i < past.where - near] if event == "tab" else [i for i in reversed(peaks) if i > past.where + near]
            if peaks and (before or event == "tab"):
                to = before[0] if before else peaks[0]
        else:
            to += {"left": -step, "h": -step, "right": step, "l": step, "up": -12 * step, "k": -12 * step, "down": 12 * step, "j": 12 * step}.get(event, 0)
        to = max(0, min(last, to))
        if to != past.where:
            past.visit(to)

    def ask(self, action: str) -> None:
        c = self.world.creatures.get(self.selected)
        if c is None:
            return self.say(tr("먼저 방향키나 마우스로 물고기를 고르세요", "Pick a fish first, with the arrow keys or the mouse"))
        if c.state == "hooked":
            return
        reason = self.source.protected(c.proc, self.everyone())
        if reason:
            return self.say(reason)
        if action == "freeze" and c.proc.stopped:                # Thawing needs no permission
            problem = self.source.freeze(c.proc, False)
            self.say(problem or tr("{title}: 다시 돌아가요", "{title}: running again", title=c.proc.title))
            if not problem:
                self.thawed[c.key] = time.monotonic()
                self.iced.pop(c.key, None)
                self.resample()
            return
        self.target, self.action, self.mode = c.proc, action, "confirm"
        self.force = action == "kill" and c.key in self.escaped
        self.asked_at, self.answer = time.monotonic(), 0

    def restore(self) -> None:
        """Puts back what was paused or slowed here. Only what couldn't be restored remains."""
        self.iced = {k: v for k, v in self.iced.items() if self.source.freeze(v[0], False)}
        self.slowed = {k: p for k, p in self.slowed.items() if self.source.slow(p, False)}

    def cast(self) -> None:
        self.mode, proc = "watch", self.target
        if self.action == "net":
            result = self.source.kill_all(self.caged)
            keys = {k for k, problem in result.items() if not problem}
            if not keys:
                return self.say(next((v for v in result.values() if v), tr("끌 것이 없어요", "There's nothing to kill")))
            self.world.cast_net(keys)
            self.haul = (keys, time.monotonic())
            self.say(tr("{count}개를 끄는 중…", "Killing {count}…", count=len(keys)), 6)
            return self.resample()
        c = self.world.creatures.get(proc.key) if proc else None
        if c is None or not c.alive:
            return self.say(tr("이미 사라졌어요", "It's already gone"))
        if self.action == "freeze":
            problem = self.source.freeze(proc, True)
            self.say(problem or tr("{title}: 잠깐 멈췄어요. f를 누르면 이어서 해요", "{title}: paused. Press f to go on", title=proc.title))
            if not problem:
                self.iced[proc.key] = (proc, time.monotonic())
                self.resample()
            return
        if self.action == "slow":
            return self.ease(c, True)
        problem = self.source.kill(proc, self.force)
        if problem:
            return self.say(problem)
        self.world._set(c, "hooked")
        tip = "" if self.tipped or not self.recipes.get(proc.key, (None, ""))[1] else tr(" 다시 켤 명령은 d에서 복사할 수 있어요", " To start it again, copy its command from d")        # Said only once
        self.tipped = self.tipped or bool(tip)
        self.say(tr("{title}: 끄는 중…", "{title}: killing…", title=proc.title) + tip, 8 if tip else 4.5)
        self.resample()

    def seek(self, text: str) -> None:
        """Starts with something to find, as in bowltop 3000."""
        self.mode, self.query, self.cursor, self.sought = "search", text[:40], 0, text[:40]

    def found(self) -> None:
        """Goes straight to it if there is only one it can be. Otherwise the list stays open to pick from."""
        hits = exact(self.sought, self.matches(), self.everyone())
        if hits:
            self.sought = ""
        if len(hits) == 1 and not self.strip:
            self.mode = "watch"
            self.show(hits[0])

    def matches(self) -> list[Proc]:
        return self.search(typed(self.query))

    @per_sample
    def topics(self) -> list[tuple[str, list[Proc]]]:
        """Words to show before anything is typed. Only the ones that match something now."""
        return [(word, found) for word in TOPICS if (found := [p for p in self.search(typed(word)) if self.means(p, typed(word))])]

    def means(self, p: Proc, q: str) -> bool:
        """Whether the word says what this one is or does, rather than being somewhere in its name."""
        return bool(p.agent if q == "ai" else p.trouble and says(q, *(word for word, state in STATES.items() if state == p.trouble)) or self.measure(p, q)[0] or any(q in HOLDS[hold][1] for hold in p.holds))

    @per_sample
    def search(self, q: str) -> list[Proc]:
        if not q:
            return []
        port = number(q)
        found, porter = [], None
        places = {pid: tidy(place).casefold() for pid, place in self.places().items()} if len(q) > 1 else {}
        if len(q) > 1 and any(q in name.casefold() for name, _ in self.world.boxes):       # A whale can also be found by container name, even if a small window has no room for one now
            porter = self.world.porter() or next((p.key for p in sorted(self.everyone(), key=lambda p: -p.rss) if p.virtual), None)
        for p in self.everyone():
            name, app = p.title.casefold(), p.app.casefold()
            rank = (0 if port in p.ports else 1 if q == str(p.pid) else 2 if name.startswith(q)
                    else 3 if q in name or q in app or q in p.name.casefold() else 4 if len(q) > 1 and (q in p.args.casefold() or q in places.get(p.pid, "")) else None)
            much = self.measure(p, q)[1]
            if self.means(p, q):
                if q in ("ai", "db"):                            # So short that many names have it in the middle. AIs go busiest first
                    found.append((-1, -p.cpu if q == "ai" else -much, -p.rss, p.pid, p))
                    continue
                rank = 2
            if p.key == porter and rank is None:
                rank = 2
            if rank is not None:
                found.append((rank, -much if rank == 2 else 0, -p.rss, p.pid, p))
        if found and min(f[0] for f in found) < 0:               # Names containing "ai" or "db" only when there is no AI or database at all
            found = [f for f in found if f[0] < 0]
        return [p for *_, p in sorted(found, key=lambda f: (not self.near(f[4].key), f[:4]))]        # Inside the current scope first

    def measure(self, p: Proc, q: str) -> tuple[str, float]:
        """When searching by network, disk, gpu, battery, memory or busy: (text, amount) this one uses. Empty if it is another word or nothing is used."""
        gain, toil = self.world.gains.get(p.school), self.world.toiled.get(p.key)
        return ((ago(time.time() - p.start) + tr("째", ""), -p.ports[0]) if p.server and says(q, "서버", "server") or p.ports and says(q, "포트", "port") else
                (tr("데이터베이스", "database"), p.mb) if p.database and says(q, "db", "데이터베이스", "database") else
                (traffic(p.net), sum(p.net)) if p.online and says(q, "인터넷", "internet", "network") else
                (digging(p.disk), sum(p.disk)) if max(p.disk) >= 5e5 and says(q, "디스크", "disk") else
                (f"{p.gpu:.0f}%", p.gpu) if p.gpu >= 3 and says(q, "그래픽", "gpu", "graphics") else
                (f"{p.watts:.2f}W", p.watts) if p.watts >= 0.02 and says(q, "전력", "배터리", "power", "battery") else
                (f"+{size(gain)}", gain) if gain and says(q, "메모리", "memory") else
                (lasting(toil), toil) if toil and q in ("땀", "바쁨", "busy", "sweat") else ("", 0.0))

    def key_search(self, event: str) -> None:
        found = self.matches() if self.query.strip() else self.topics()
        if event == "esc":
            self.mode = "watch"
        elif event == "back":
            self.query, self.cursor = self.query[:-1], 0
        elif event in ("up", "backtab"):
            self.cursor = max(0, self.cursor - 1)
        elif event in ("down", "tab"):
            self.cursor = min(max(0, len(found) - 1), self.cursor + 1)
        elif event == "enter" and not self.query.strip():       # Picking a word is the same as typing it
            if found:
                self.query, self.cursor = found[min(self.cursor, len(found) - 1)][0], 0
        elif event == "enter":
            if found:                                            # With nothing found it stays open, so what was typed can be fixed
                self.mode = "watch"
                self.show(found[min(self.cursor, len(found) - 1)])
        elif len(event) == 1 and event.isprintable() and len(self.query) < 40:
            self.query, self.cursor = self.query + event, 0

    # ------------------------------------------------------------ Screen

    def draw(self) -> Canvas:
        canvas, self.zones = Canvas(self.cols, self.rows), []
        if self.cols < 16 or self.rows < 4:
            canvas.write(0, self.rows // 2, fit(tr(" 창이 너무 작아요", " Window too small"), self.cols), GRAY)
            return canvas
        if self.strip:
            self.world.draw(canvas, None, None)
            return canvas
        if self.bare:
            self.world.draw(canvas, None, False)
            return canvas
        foot = {"help": self.foot_help, "diary": self.foot_diary, "net": self.foot_net, "why": self.foot_why, "search": self.foot_search, "only": self.foot_only, "tree": self.foot_tree, "confirm": self.foot_confirm, "back": self.foot_back}.get(
            self.mode, self.foot_watch)
        c, top = self.world.creatures.get(self.selected), self.top
        if c and self.mode == "confirm" and self.target:                        # Push the aquarium up so what is being caught can be seen
            top -= max(0, c.bounds()[3] + self.top + 2 - foot(canvas))
        lit = set()
        if self.mode == "net":                                   # Moving between rows lights up the matching fish
            groups = self.catch()
            lit = {p.key for p in groups[self.cursor][2]} if groups else set()
        if self.mode == "search":
            found = self.matches()
            lit = {found[min(self.cursor, len(found) - 1)].key} if found else set()
        if self.mode == "why":
            found = self.reasons()
            lit = {p.key for _, _, ps in found[min(self.cursor, len(found) - 1)].who for p in ps} if found else set()
        if self.mode == "only":
            found = self.offers(self.query)
            lit = {p.key for p in found[min(self.cursor, len(found) - 1)].tops} if found else set()
        if self.mode == "tree":
            rows = self.lineage()
            lit = {p.key for p in rows[min(self.cursor, len(rows) - 1)][1]} if rows else set()
        there = (self.past or self.world).creatures
        low = [(b := there[k]).bounds()[3] + (not b.floor) for k in lit if k in there]
        if low:                                                  # If the pointed fish is hidden by the bottom panel, push the aquarium up until even its name tag shows
            top -= max(0, max(low) + self.top + 1 - foot(canvas))
        if self.past:
            self.past.draw(canvas, None, self.labels, top, lit)
        elif self.mode != "help" or not self.pictures:
            self.world.draw(canvas, self.selected, self.labels, top, lit)
        self.header(canvas)
        foot(canvas)
        return canvas

    def line(self, canvas: Canvas, y: int, parts: list, x: int = 2) -> int:
        """[(text, style), ...] on one row, shortened if it overflows. With a third item it is clickable, and list rows can be clicked anywhere."""
        for text, style, *do in parts:
            text = fit(text, self.cols - 2 - x)
            canvas.write(x, y, text, style)
            if do and text:
                self.zones.append((y, 0, self.cols, do[0]) if do[0][0] == "row" else (y, x, x + width(text), do[0]))
            x += width(text)
        return x

    def foot(self, canvas: Canvas, lines: list, accent: bool = False) -> int:
        """Draws the bottom area and returns its first row, which is a horizontal line."""
        lines = lines[-(self.rows - 2):]
        y = self.edge = self.rows - len(lines) - 1
        for row in range(y, self.rows):
            canvas.clear(row)
        canvas.write(0, y, "─" * self.cols, ACCENT if accent else FAINT)
        for i, parts in enumerate(lines, y + 1):
            self.line(canvas, i, parts)
        return y

    def hints(self, *keys: tuple[str, str], lead: str = "", indent: int = 2) -> list:
        """The hints on the last row. Keys bright, actions dim, and clickable. When short of room, the longest goes first, but the first, the last, help and the way back always stay."""
        keys = [(tr("방향키", "Arrows") if self.spelled and key in ("↑↓", "←→") else key, word) for key, word in keys]
        room = self.cols - 4 - indent - (width(lead) + 3 if lead else 0)
        while keys and sum(width(k + w) + 4 for k, w in keys) - 3 > room:
            spare = [i for i, (key, word) in enumerate(keys) if 0 < i < len(keys) - 1 and key != "?" and word != ALL]
            keys.pop(max(spare, key=lambda i: (width("".join(keys[i])), i)) if spare else max(0, len(keys) - 2))
        parts = [(" " * indent + (lead + "   " if lead else ""), GRAY)]
        for i, (key, word) in enumerate(keys):
            do = [PRESS.get(key, key)] if key in PRESS or len(key) == 1 else []
            parts += [("   " * (i > 0), INK), (key, INK, *do), (f" {word}", GRAY, *do)]
        return parts

    def pointer(self, on: bool, i: int) -> tuple:
        """The start of a list row. The same in every list."""
        return "❯ " if on else "  ", ACCENT, ("row", i)

    @staticmethod
    def facts(*items: str) -> str:
        return " · ".join(items)

    @per_sample
    def troubles(self) -> list[str]:
        counts = {ORPHAN: 0, STOPPED: 0, ZOMBIE: 0}
        for p in self.world.inside(self.everyone()):
            if p.trouble:
                counts[p.trouble] += 1
        return [f"{word} {n}" for word, n in counts.items() if n]

    def header(self, canvas: Canvas) -> None:
        world = self.past or self.world
        sample = world.sample
        for row in range(self.top):
            canvas.clear(row)
        back = time.time() - sample.at if self.past else 0
        only = self.only
        x = self.line(canvas, self.top - 1, [("bowltop", BOLD), (tr("  연습", "  demo") if self.demo else "", GRAY), (tr("  {ago} 전", "  {ago} ago", ago=ago(back)) if back >= 10 else "", ACCENT),
                                             ("  " + fit(only.title, max(8, self.cols // 3)) if only else "", ACCENT), (tr("만", " only") if only else "", GRAY)])
        if not sample:
            return
        fish = lambda shown, every: [(tr("{every}마리 중 {shown}", "{shown} of {every} fish", every=every, shown=shown) if shown < every else tr("{every}마리", "{every} fish", every=every), GRAY)]
        if only:                                                 # What all of these use together. One core is 100, as on the fish's name tags
            mine, shown = world.inside(sample.procs), sum(c.alive and c.state != "leave" for c in world.creatures.values())
            cpu = sum(p.cpu for p in mine)
            items = [[("CPU ", GRAY), (f"{cpu:.0f}%", heat(cpu))], [(tr("메모리 ", "RAM "), GRAY), (size(sum(p.mb for p in mine)), INK)], fish(shown, len(mine))] if mine else []
        else:
            items = [[("CPU ", GRAY), (f"{sample.cpu:.0f}%", heat(sample.cpu))]]
            if sample.mem_total:
                tight = ("", tr(" 빠듯함", " tight"), tr(" 모자람", " short"))[sample.tight]
                items.append([(tr("메모리 ", "RAM "), ("", LAMP, ACCENT)[sample.tight] or GRAY), (f"{sample.mem_used / 2**30:.0f}/{sample.mem_total / 2**30:.0f}GB{tight}", ("", LAMP, ACCENT)[sample.tight])])
            items.append(fish(sum(c.alive for c in world.creatures.values()), sample.count if self.past else len(sample.procs)))
        if not self.past:                                        # Clicking a state finds only those
            items += [[(text, GRAY, ("find", text.split()[0]))] for text in self.troubles()]
            if self.world.caught:
                items.append([(tr("{caught}개 껐음", "{caught} killed", caught=self.world.caught), GRAY)])
        long = lambda: sum(width(text) for item in items for text, *_ in item) + 3 * (len(items) - 1)
        while items and long() > self.cols - x - 4:
            items.pop()
        if items:
            self.line(canvas, self.top - 1, [part for i, item in enumerate(items) for part in [(" · " * (i > 0), FAINT), *item]], self.cols - 2 - long())

    def state(self, c: Creature) -> str:
        """An unusual state, in a word or two."""
        p = c.proc
        if p.zombie:
            parent = next((q.name for q in self.everyone() if q.pid == p.ppid), tr("부모", "its parent"))
            return tr("좀비, {fit} 쪽에서 안 거둬 감", "zombie, {fit} never collected it", fit=fit(parent, 16))
        return ((tr("잠깐 멈춤", "paused") if WINDOWS else tr("Ctrl+Z로 멈춤", "stopped, as with Ctrl+Z")) if p.stopped else tr("고아, 부모가 먼저 꺼짐", "orphan, its parent died first") if p.orphan
                else tr("디스크 같은 것을 기다리는 중", "waiting, likely on the disk") if c.look[0] == "puff" else "")

    @per_sample
    def around(self, key: tuple) -> tuple[Proc | None, bool]:
        """The parent of a fish, and whether it may be killed. For display only: killing always asks the source again."""
        p, everyone = self.world.creatures[key].proc, self.everyone()
        return next((q for q in everyone if q.pid == p.ppid and q.pid > 1), None), not self.source.protected(p, everyone)

    def foot_watch(self, canvas: Canvas) -> int:
        c = self.world.creatures.get(self.selected)
        keys = [("/", tr("찾기", "find")), ("o", tr("이것만 보기", "show only this")), ("w", tr("왜 느릴까", "why is it slow?")), ("x", tr("끄기", "kill")), ("?", tr("도움말", "help")), ("q", tr("나가기", "quit"))]
        if self.only:
            keys[:2] = [("Esc", ALL), ("o", tr("다른 것만 보기", "show only another")), ("b", tr("알림 끄기", "don't notify") if self.only.bell else tr("끝나면 알림", "notify me") if self.only.run else tr("켜지면 알림", "notify on start")), ("/", tr("찾기", "find"))]
            if not self.only.keys:                               # Nothing here to kill yet
                keys.remove(("x", tr("끄기", "kill")))
        if c:
            p = c.proc
            facts = [size(p.mb), f"CPU {p.cpu:.0f}%" + (f" {p.watts:.1f}W" if p.watts >= 0.05 else "") + (f" {lasting(self.world.toiled[p.key])}" if p.key in self.world.toiled else ""), ago(time.time() - p.start), f"PID {p.pid}"]
            state = self.state(c)
            if state:
                facts.insert(0, state)
            up, safe = self.around(c.key)
            if up and up.app != p.app:
                facts.insert(-2, tr("부모 {fit}", "parent {fit}", fit=fit(up.title, 16)))
            if p.slow and c.look[0] != "jelly":
                facts.insert(0, tr("느리게 해 둠", "slowed by you") if p.key in self.slowed else (tr("macOS가 늦춰 둠", "slowed by macOS") if MAC else tr("우선순위 낮음", "low priority")))
            if p.key in self.world.bells:
                facts.insert(0, tr("일 마치면 알림", "notify me") if p.agent else tr("끝나면 알림", "notify me"))
            if c.gain:
                facts.insert(0, tr("1분 사이 메모리 +{size}", "memory +{size} in a minute", size=size(c.gain)))
            facts[0:0] = [HOLDS[hold][0] for hold in c.holds] + [tr("데이터베이스", "database")] * p.database
            if c.key == self.world.porter():
                facts.insert(0, tr("컨테이너 ", "containers ") + ", ".join(fit(name, 14) + (f"({how})" if how else "") for name, how in self.world.boxes[:4])
                             + (tr(" 외 {count}개", " and {count} more", count=len(self.world.boxes) - 4) if len(self.world.boxes) > 4 else ""))
            if p.agent:
                facts[0:0] = self.thoughts(c)
            if p.online:
                facts.insert(bool(state), tr("인터넷 ", "network ") + " ".join(sign + speed(rate) for sign, rate in zip(SIGNS, p.net) if rate >= 1000))
            if max(p.disk) >= 1e6:
                facts.insert(bool(state), tr("디스크 ", "disk ") + ", ".join(f"{speed(rate)} {what}" for what, rate in zip((tr("읽기", "read"), tr("쓰기", "write")), p.disk) if rate >= 1e6))
            if p.gpu >= 3:
                facts.insert(bool(state), f"GPU {p.gpu:.0f}%")
            if p.ports:
                facts.insert(bool(state), tr("포트 ", "port ") + ", ".join(map(str, p.ports[:3])) + ("…" if len(p.ports) > 3 else ""))
            if c.mates > 1:
                facts.append(tr("한 떼 {mates}마리 {size}", "school of {mates}, {size}", mates=c.mates, size=size(c.app_mb)))
            name = fit(p.title, max(10, self.cols // 3))
            graph = (GRAPH if self.cols >= 100 else GRAPH // 2) if self.roomy and self.cols >= 72 else 0
            aside = graph + width(RECENT) + 4 if graph else 0
            room = self.cols - 6 - aside
            while len(facts) > 1 and width(self.facts(*facts)) > self.cols - width(name) - 10 - (graph + 3 if graph else 0):
                facts.pop()
            prompt = [("❯ ", ACCENT), (name, BOLD), ("  " + self.facts(*facts), GRAY)]
            keys = [("?", tr("더 보기", "more")), ("q", tr("나가기", "quit"))]
            if safe:
                keys[:0] = [("x", tr("강제로 끄기", "force kill") if c.key in self.escaped else tr("끄기", "kill")), ("s", tr("원래 속도로", "full speed") if p.slow else tr("느리게", "slow down")),
                            *[("f", tr("이어서 하기", "go on"))] * p.stopped, *[("Enter", tr("열기", "open"))] * bool(self.site()),
                            ("b", tr("알림 끄기", "don't notify") if p.key in self.world.bells else tr("일 마치면 알림", "notify me") if p.agent else tr("끝나면 알림", "notify me"))]
            keys.insert(-2, ("o", ALL if self.topmost(c) else tr("이것만 보기", "show only this")))
        else:
            prompt = [("❯ ", GRAY), (tr("방향키나 마우스로 물고기를 골라 보세요", "Pick a fish with the arrow keys or the mouse"), FAINT)]
            if self.only and self.only.waiting:
                prompt[1:] = [(fit(", ".join(w.word for w in self.only.waiting), self.cols // 2), LAMP if self.only.bell else INK), (tr("  켜지기를 기다리는 중", "  waiting for it to start"), GRAY)]
            elif self.only and self.only.run and self.only.run.whole:
                prompt[1:] = [(fit(self.only.title, self.cols // 2), LAMP if self.only.bell else INK), (tr("  {took}째 도는 중", "  running for {took}", took=took(self.only.run.took)), GRAY)]
            elif self.lately and not self.only:
                prompt[1:] = [(tr("{ago} 전 {lately}", "{ago} ago: {lately}", ago=ago(time.time() - self.lately[0]), lately=self.lately[1]), LAMP), ("   ", INK), ("r", INK, "r"), (tr(" 그때로", " go there"), GRAY, "r")]
            elif not self.only and self.world.time > 15 and (odd := self.suspects()):       # First of all, how to pick
                prompt[1:] = [(tr("꺼도 될 만한 것이 {count}개 있어요", "{count} programs you may want to kill", count=len(odd)) if len(odd) > 1 else tr("꺼도 될 만한 것이 1개 있어요", "1 program you may want to kill"), GRAY), ("   ", INK), ("x", INK, "x"), (tr(" 보기", " see"), GRAY, "x")]
            graph = 0
        if self.world.sample is None:
            hint = [(tr("  물을 채우는 중…", "  Filling the tank…"), GRAY)]
        else:
            hint = self.hints(*keys)
        command: list = [(tr("  지난번 ", "  Last run ") + self.record(self.only.runs[-1]), GRAY)] if not c and self.only and self.only.runs else []
        if c and self.roomy:                                     # The command it is running, as is
            if c.key not in self.folders:
                self.folders[c.key] = self.source.folder(p)
            text, place = homely(p.args or p.path), tidy(self.folders[c.key])
            if place and place != "/" and not p.bundled:         # The folder it is running in
                place = fit(place, room // 2)
                command = [("  " + place + "  ", GRAY), (fit(text, room - width(place) - 2), FAINT)]
            elif text != p.title:
                command = [("  " + fit(text, room), FAINT)]
        told = [("  " + self.message, ACCENT)] if time.monotonic() < self.message_until else [(tr("  멈춤 · 스페이스를 누르면 다시 움직여요", "  Paused · press Space to go on"), GRAY)] if self.paused else []
        if told and graph and width(told[0][0]) > room + 2:      # The graph makes way while a long message is up
            graph = 0
        y = self.foot(canvas, ([prompt, told or command, hint] if c else [told or prompt, command, hint]) if self.roomy else [told or prompt, hint])       # The buttons below stay even while a message is up
        if graph:
            self.graph(canvas, c, self.cols - 2 - graph, y + 1, graph)
        return y

    def graph(self, canvas: Canvas, c: Creature, x: int, y: int, wide: int) -> None:
        """Recent CPU of the selection. Two rows high, with now at the right end. The scale grows past 100%."""
        past = list(self.world.trails.get(c.key, ()))[-wide * 2:]
        if len(past) < 3:                                   # One or two dots look like a stain
            return
        canvas.write(x - width(RECENT) - 1, y + 1, RECENT, FAINT)
        canvas.write(x, y + 1, "▁" * wide, FAINT)                # The part not filled yet, to show how far the graph goes
        top = max(100.0, *past)
        high = 2 * dots.TALL
        spots = [(wide * 2 - len(past) + i, high - 1 - k) for i, cpu in enumerate(past) for k in range(max(1, round(cpu / top * high)))]
        for i, j, bits in art.grid(spots):
            now = past[max(0, min(len(past) - 1, i * 2 + 1 - (wide * 2 - len(past))))]
            canvas.write(x + i, y + j, dots.GLYPHS[bits], heat(now))

    def foot_back(self, canvas: Canvas) -> int:
        """What was busy at the time the boat is over."""
        then, here = self.past.sample, {p.key for p in self.everyone()}
        lines: list = [[(tr("지난 시간", "Look back"), HOT), (time.strftime("  %H:%M:%S", time.localtime(then.at)), INK), (tr("   {clock}부터 볼 수 있어요", "   goes back to {clock}", clock=time.strftime('%H:%M', time.localtime(self.tape.frames[0][0]))), GRAY)]]
        wide = min(28, self.cols - 34)
        for load, name, ps in busiest(self.past.inside(then.procs))[:3]:
            if load < 5:
                break
            many = tr(" {count}마리", " ×{count}", count=len(ps)) if len(ps) > 1 else ""
            text = fit(name, wide - width(many)) + many
            left = sum(p.key in here for p in ps)
            power = sum(p.watts for p in ps)
            lines.append([("  " + text + " " * (wide - width(text) + 2), INK), (f"CPU {load:>4.0f}%", heat(load)), (f"  {size(sum(p.mb for p in ps)):>7}", GRAY), (f"  {power:>5.1f}W" if power >= 0.05 else " " * 8, GRAY),
                          ("" if left else tr("   지금은 없음", "   gone now"), FAINT)])
        if len(lines) == 1:
            lines.append([(tr("  조용한 때였어요", "  It was quiet then") if self.past.inside(then.procs) else tr("  켜져 있지 않던 때예요", "  It wasn't running then"), GRAY)])
        lines += [[]] * (4 - len(lines))
        hot = (tr("뜨거워서 느려져 있었음", "it was hot and slowed down"),) if then.heat else ()
        lines += [[]] * self.airy
        lines.append(self.hints(("←→", tr("앞뒤로", "earlier, later")), ("Tab", tr("바빴던 때로", "busy times")), ("w", tr("왜 느렸나", "why slow?")), ("Esc", tr("지금으로", "back to now")), lead="".join(hot)))
        return self.foot(canvas, lines)

    def foot_net(self, canvas: Canvas) -> int:
        """Choose what to kill. The likely ones come first."""
        groups = self.catch()
        show = max(3, min(9, self.rows - 10, len(groups)))
        first = max(0, min(self.cursor - show + 1, len(groups) - show))
        odd = sum(1 for g in groups if g[1])
        lines: list = [[(tr("끄기", "Kill"), HOT), (tr("  무엇을 끌까요?", "  Which ones?"), GRAY), (f"  {self.cursor + 1}/{len(groups)}" if len(groups) > show else "", FAINT),
                        (tr("  꺼도 될 만한 것 {odd}개가 맨 위에 있어요", "  {odd} likely ones are at the top", odd=odd) if odd and self.cols >= 66 else "", FAINT)]]
        wide = max(12, min(30, self.cols - 46))
        for i, (name, why, ps) in enumerate(groups[first:first + show], first):
            on, full = i == self.cursor, (name, why) in self.basket
            many = tr(" {count}마리", " ×{count}", count=len(ps)) if len(ps) > 1 else ""
            text = fit(name, wide - width(many)) + many
            busy, (heavy, cpu) = self.work(ps), self.weigh(ps)
            facts, age = why or (f"CPU {cpu:.0f}%" if cpu >= 1 else tr("쉬는 중", "idle")), ago(time.time() - min(p.start for p in ps)) + tr("째", "")
            doing = " · " + (tr("일하는 중", "working") if busy == name else tr("{fit} 돌리는 중", "running {fit}", fit=fit(busy, 16))) if busy and why else ""
            if not doing or width(self.facts(facts, age) + doing) <= self.cols - wide - 19:      # When narrow, being at work matters more than age
                facts = self.facts(facts, age)
            lines.append([self.pointer(on, i), ("● " if full else "○ ", ACCENT if full else FAINT),
                          (text + " " * (wide - width(text) + 2), ACCENT if on else INK),
                          (f"{size(heavy):>7}  ", GRAY),
                          (facts, GRAY), (doing, LAMP)])
        if not groups:
            lines.append([(tr("  끌 수 있는 것이 없어요", "  Nothing here can be killed"), GRAY)])
        lines += [[]] * (show + 3 - len(lines))
        if groups:                                               # A name alone isn't enough, so show the command too
            ps = groups[self.cursor][2]
            kids = {q.key: q.title for p in ps for q in self.family(p.key) if q not in ps}
            names = [name for name, _ in Counter(kids.values()).most_common() if name not in {p.title for p in ps}]
            along = tr("같이 꺼질 수 있는 것 {count}마리: {names}", "{count} may go with it: {names}", count=len(kids), names=', '.join(names)) if names else ""
            command = fit(homely(ps[0].args or ps[0].path), max((self.cols - 6) // 3, self.cols - 9 - width(along)) if along else self.cols - 6)        # The names matter more than the end of a long command
            lines[-1] = [("  " + command, FAINT), (fit("   " + along, self.cols - 6 - width(command)) if along else "", GRAY)]
        chosen = self.basketful()
        keys = [("Enter", tr("끄기", "kill")), (tr("스페이스", "Space"), tr("여럿 고르기", "pick several"))] * bool(groups) + [("/", tr("찾기", "find"))] + [("a", tr("꺼도 될 만한 것 모두", "all likely ones"))] * bool(odd) + [("Esc", tr("닫기", "close"))]
        lines.append(self.hints(*keys, lead=(tr("프로세스 {count}개", "{count} processes", count=len(chosen)) if len(chosen) != 1 else tr("프로세스 1개", "1 process")) if chosen else ""))
        return self.foot(canvas, lines)

    def foot_why(self, canvas: Canvas) -> int:
        """Reasons for being slow, and the culprits."""
        found, sample = self.reasons(), (self.past or self.world).sample
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        lines: list = [[(tr("왜 느렸나", "Why was it slow?"), HOT), (time.strftime("  %H:%M:%S", time.localtime(sample.at)), INK)] if self.past else [(tr("왜 느릴까", "Why slow?"), HOT)]]
        if sample and not any(r.level > NOTE for r in found):
            room = tr(", 메모리 {mem_used:.0%}", ", memory {mem_used:.0%}", mem_used=sample.mem_used / sample.mem_total) if sample.mem_total else ""
            lines[0].append(("  " + (tr("느릴 이유가 안 보이던 때예요.", "Nothing looked slow.") if self.past else tr("느릴 이유가 안 보여요.", "Nothing looks slow.")) + tr(" CPU {cpu:.0f}%{room}, 디스크 {disk:.0%} 참", " CPU {cpu:.0f}%{room}, disk {disk:.0%} full", cpu=sample.cpu, room=room, disk=sample.disk), GRAY))
        wide = max([width(r.what) for r in found] + [0])
        for i, r in enumerate(found[:7]):
            on = i == self.cursor
            room, who = self.cols - wide - 11, ""
            for name, much, _ in r.who:                          # Only as many as fit whole. A number cut short reads as another number
                gap = "   " * bool(who)
                name = fit(name, max(0, min(18, room - width(who + gap + much) - 1)))
                if width(name) < 4 and name.endswith("…") or not name:
                    break
                who += f"{gap}{name} {much}"
            lines.append([self.pointer(on, i), ("● " if r.level else "○ ", ACCENT if r.level == BAD else LAMP if r.level else FAINT), (r.what + " " * (wide - width(r.what) + 3) * bool(who), ACCENT if on else INK), (who, GRAY)])
        has = bool(found and found[self.cursor].who)
        if found:
            r = found[self.cursor]
            busy = next(((name, chore(p)) for name, _, ps in r.who for p in ps[:1] if chore(p)), None)
            if self.past:
                here = {p.key for p in self.everyone()}
                left = [name for name, _, ps in r.who if any(p.key in here for p in ps)]
                has = bool(left)                                 # Nothing to go to if they are gone
                tip = tr("{name}: {doing}이었어요", "{name}: {doing}", name=busy[0], doing=busy[1]) if busy else tr("지금도 도는 것: {names}", "Still running: {names}", names=', '.join(left)) if left else tr("지금은 모두 꺼졌어요", "All of them are gone now") if r.who else ""
            else:
                tip = tr("{name}: {doing}이에요. 끝나면 조용해져요", "{name}: {doing}. It quiets down when it's done", name=busy[0], doing=busy[1]) if busy else r.tip
            lines += [[], [("  " + tip, GRAY)]]
        elif not self.past:
            lines += [[], [(tr("  한 앱만 답답하면 그 앱이 멈춘 걸 수 있어요. /로 찾아서 껐다 켜 보세요", "  If just one app feels stuck, it may have hung. Find it with / and restart it"), GRAY)]]
        lines += [[]] * self.airy
        acts = [("Enter", tr("그 프로그램으로", "go to it")), *[("s", tr("느리게", "slow down")), ("x", tr("끄기", "kill"))] * (not self.past)]
        lines.append(self.hints(*[("↑↓", tr("이유 고르기", "pick a reason"))] * (len(found) > 1), *acts * has, ("Esc", tr("돌아가기", "back") if self.past else tr("닫기", "close"))))
        return self.foot(canvas, lines)

    def foot_confirm(self, canvas: Canvas) -> int:
        p = self.target
        if self.action == "net":
            return self.foot_confirm_net(canvas)
        cold, late = self.action == "freeze", self.action == "slow"
        kids = not cold and not late and sum(q.ppid == p.pid for q in self.everyone())
        lines = [[(tr("이 프로그램을 잠깐 멈출까요?", "Pause this program?") if cold else tr("느리게 돌릴까요?", "Slow it down?") if late else tr("강제로 끌까요?", "Force kill this program?") if self.force else tr("이 프로그램을 끌까요?", "Kill this program?"), HOT)], [],
                 [("  ", INK), (fit(p.title, self.cols // 2), BOLD), ("  " + self.facts(size(p.mb), f"PID {p.pid}"), GRAY)], []]
        if self.demo:
            lines.append([(tr("연습용 가짜라 아무 일도 없어요", "It's only practice, so nothing real happens"), GRAY)])
        elif cold:
            lines.append([(tr("프로그램이 진짜로 멈춰요. f를 다시 누르면 이어서 해요", "The program really stops. Press f again and it goes on"), INK)])
        elif late:
            lines.append([(tr("다시 빠르게 하려면 관리자 권한이 필요해요", "Bringing it back to full speed needs admin rights"), INK)])
        else:
            lines.append([(tr("프로그램이 진짜로 꺼져요. 저장 안 한 내용은 사라질 수 있어요", "It really will be killed. Unsaved work may be lost"), INK)]
                         if self.cols >= 66 else [(tr("진짜로 꺼져요. 저장 안 한 건 사라져요", "Really kills it. Unsaved work is lost"), INK)])
        if not late and self.warning([p]):
            lines.append([(self.warning([p]), LAMP)])
        if kids:
            lines.append([(tr("딸린 {kids}마리도 같이 사라질 수 있어요", "{kids} of its children may go with it", kids=kids), GRAY)])
        lines.append([])
        keep = tr("멈추지 않기", "Don't pause") if cold else tr("그대로 두기", "Leave it") if late else tr("끄지 않기", "Don't kill")
        for i, text in enumerate((keep, tr("잠깐 멈추기", "Pause it") if cold else tr("느리게 돌리기", "Slow it down") if late else tr("끄기", "Kill it"))):
            on = self.answer == i
            lines.append([self.pointer(on, i), (text, ACCENT if on else INK)])
        lines += [[], self.hints(("↑↓", tr("고르기", "pick")), ("Enter", tr("확인", "confirm")), ("Esc", tr("취소", "cancel")), indent=0)]
        if len(lines) > self.rows - 6:                           # Drop the empty rows in a short window
            lines = [line for line in lines if line]
        return self.foot(canvas, lines, accent=True)

    def foot_confirm_net(self, canvas: Canvas) -> int:
        chosen = self.caged
        counts: dict[str, int] = {}
        for p in chosen:
            counts[p.title] = counts.get(p.title, 0) + 1
        what = ", ".join(name + (tr(" {n}마리", " ×{n}", n=n) if n > 1 else "") for name, n in counts.items())
        busy, keys = self.work(chosen), {p.key for p in chosen}
        kids = {q.key for p in chosen for q in self.family(p.key)} - keys
        lines = [[(tr("프로세스 {count}개를 끌까요?", "Kill these {count} processes?", count=len(chosen)) if len(chosen) > 1 else tr("이 프로그램을 끌까요?", "Kill this program?"), HOT)], [], [("  " + fit(what, self.cols - 16), BOLD), ("  " + size(self.weigh(chosen)[0]), GRAY)], [],
                 [(tr("연습용 가짜라 아무 일도 없어요", "It's only practice, so nothing real happens"), GRAY) if self.demo else
                  (tr("모두 진짜로 꺼져요. 저장 안 한 내용은 사라질 수 있어요", "They really will be killed. Unsaved work may be lost") if self.cols >= 66 else tr("모두 진짜로 꺼져요", "They really will be killed"), INK)]]
        if busy:
            lines.append([(tr("지금 {fit} 일을 하고 있어요", "It's busy running {fit}", fit=fit(busy, 20)), LAMP)])
        if self.warning(chosen):
            lines.append([(self.warning(chosen), LAMP)])
        if kids:
            lines.append([(tr("딸린 {count}마리는 같이 사라지거나 고아로 남아요", "{count} of their children will go too, or stay as orphans", count=len(kids)), GRAY)])
        lines.append([])
        for i, text in enumerate((tr("끄지 않기", "Don't kill"), tr("끄기", "Kill"))):
            on = self.answer == i
            lines.append([self.pointer(on, i), (text, ACCENT if on else INK)])
        lines += [[], self.hints(("↑↓", tr("고르기", "pick")), ("Enter", tr("확인", "confirm")), ("Esc", tr("취소", "cancel")), indent=0)]
        if len(lines) > self.rows - 6:
            lines = [line for line in lines if line]
        return self.foot(canvas, lines, accent=True)

    @property
    def pictures(self) -> bool:
        """Whether the window can fit the picture guide."""
        return self.cols >= 80 and self.rows >= 24

    def foot_help(self, canvas: Canvas) -> int:
        def table(rows: list) -> list:
            columns = 4 if self.cols >= 80 else 3 if self.cols >= 60 else 2
            wide, lines = (self.cols - 4) // columns, []
            for i in range(0, len(rows), columns):
                lines.append([part for k, w in rows[i:i + columns]
                              for part in ((k, INK), (" " + w + " " * (wide - width(k + w) - 1), GRAY))])
            return lines

        if self.cols >= 80:                                      # With enough room, one group per column
            wide = (self.cols - 4) // len(HELP)
            keys = [[(name + " " * (wide - width(name)), FAINT) for name, _ in HELP], *table([(rows[i] if i < len(rows) else ("", "")) for i in range(5) for _, rows in HELP])]
        else:
            keys = table([k for _, rows in HELP for k in rows])
        if self.pictures:
            y = self.foot(canvas, [*keys, *[[], [(tr("깊이 있을수록 켠 지 오래됐어요 · 이끼는 하루 넘은 것 · 수면은 최근 CPU · 모래 높이는 디스크가 찬 정도", "Deeper has run longer · moss means over a day · the surface is recent CPU · the sand is how full the disk is") if self.cols >= 112 else tr("깊을수록 오래됨 · 이끼는 하루 넘음 · 수면은 최근 CPU · 모래는 디스크", "Deeper = older · moss = over a day · surface = recent CPU · sand = disk"), FAINT)]] * self.airy])
            if self.guide is None or (self.guide.w, self.guide.h) != (self.cols, y - self.top):
                self.guide = Guide(self.cols, y - self.top, self.demo)
            self.guide.show(canvas, self.top)
            return y
        lines, legend = keys, table([row for row in LEGEND if self.demo or row[0] not in ABSENT])
        return self.foot(canvas, lines + ([[], *legend] if len(lines) + len(legend) + 6 <= self.rows else []))

    def foot_diary(self, canvas: Canvas) -> int:
        """Programs that came and went, newest first."""
        found = self.diary.rows()
        show = max(3, min(10, self.rows - 10)) if found else 1
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        first = max(0, min(self.cursor - show + 1, len(found) - show))
        lines: list = [[(tr("끝난 프로그램", "Ended programs"), HOT), (tr("  어항을 켠 뒤로", "  Since you opened the aquarium"), GRAY)]]
        whole, eaters = self.diary.eaters()
        if eaters:                                          # If they don't all fit, drop the smallest first
            total = tr(" (모두 {whole:.1f}Wh)", " ({whole:.1f}Wh in all)", whole=whole) if whole >= 0.1 else ""
            while len(eaters) > 1 and width(self.facts(*(f"{fit(a, 18)} {n}%" for a, n in eaters)) + total) > self.cols - 16:
                eaters.pop()
            lines.append([(tr("  쓴 전기  ", "  Energy  "), GRAY), (self.facts(*(f"{fit(a, 18)} {n}%" for a, n in eaters)), INK), (total, FAINT)])
        head = len(lines)
        wide = min(26, self.cols - (61 if self.cols >= 80 else 24))
        for i, e in enumerate(found[first:first + show], first):
            name = fit(e.proc.title, wide)
            clock = time.strftime("%H:%M", time.localtime(e.end or e.proc.start))
            peak = self.facts(tr("최대 {size}", "peak {size}", size=size(e.mb)), f"CPU {e.cpu:.0f}%") if self.cols >= 80 else ""
            took = ago(e.lived)
            lines.append([self.pointer(i == self.cursor, i), (f"{clock}  ", GRAY), (name + " " * (wide - width(name) + 2), ACCENT if i == self.cursor else INK if e.end else GRAY),
                          (took + " " * max(1, 13 - width(took)) if peak else took + " ", GRAY), (peak + " " * (26 - width(peak)) if peak else "", FAINT),
                          (e.how or tr("도는 중", "running"), ACCENT if e.how == CAUGHT else FAINT)])
        if not found:
            lines.append([(tr("  아직 없어요. {worth}초 넘게 돈 것부터 적어요", "  Nothing yet. It lists what ran for over {worth} seconds", worth=WORTH), GRAY)])
        lines += [[]] * (show + head + self.airy - len(lines))
        e = found[self.cursor] if found else None
        lines.append(self.hints(*[("↑↓", tr("고르기", "pick"))] * (len(found) > 1), *[("c", tr("다시 켤 명령 복사", "copy its command"))] * bool(e and self.recipes.get(e.proc.key, (None, ""))[1]),
                                *[("Enter", tr("보기", "show"))] * bool(e and not e.end), ("Esc", tr("닫기", "close")), lead=f"{self.cursor + 1}/{len(found)}" if len(found) > show else ""))
        return self.foot(canvas, lines)

    def why(self, p: Proc) -> str:
        """The amount, if found by network, disk, gpu or memory. Only when there is one, so it isn't confused with a name that is the same word."""
        q = typed(self.query)
        if q == "ai":
            if not p.agent:
                return ""
            mind = self.minds().get(p.pid)
            return (tr("일하는 중", "working") if self.at_work(p.pid) else tr("쉬는 중", "idle")) + (tr(" · context {left:.0f}%", " · {left:.0f}% context", left=mind.left) if mind and mind.left is not None and self.cols >= 80 else "")
        return self.measure(p, q)[0]

    def thoughts(self, c) -> list[str]:
        """An AI's context left and limits. A leader stands for its school, so it gives the context of each one, oldest first."""
        minds, school = self.minds(), self.world.school(c.proc)
        family = [c.proc] if c.boss is not None or c.mates < 2 else sorted((p for p in self.world.sample.procs if p.agent and self.world.school(p) == school), key=lambda p: p.start)
        known = [minds[p.pid] for p in family if p.pid in minds]
        if len(known) < 2:
            return known[0].facts() if known else []
        lefts, newest = [f"{m.left:.0f}%" for m in known if m.left is not None], max(known, key=lambda m: m.limits)       # They share one limit, and it only goes up until it resets
        return ([tr("context {names} 남음", "{names} context left", names=', '.join(lefts))] if lefts else []) + newest.facts()[newest.left is not None:]

    def minds(self) -> dict:
        """Context left and limits for each AI. Not recorded for past times."""
        return self.world.sample.usage if self.world.sample and not self.past else {}

    def foot_search(self, canvas: Canvas) -> int:
        show = max(3, min(8, self.rows - 9))
        typed = bool(self.query.strip())
        found = self.matches() if typed else self.topics()
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        first = max(0, min(self.cursor - show + 1, len(found) - show))
        lines: list = [[(tr("찾기 ", "Find "), HOT), (self.query, INK), ("▏", ACCENT)] + ([] if self.query else [(tr("이름, 포트, PID를 치거나 아래에서 고르세요", "Type a name, port or PID, or pick one below"), FAINT)])]
        room = min(72, self.cols - 6)
        for i, (word, ps) in enumerate(found[first:first + show] if not typed else [], first):
            on, seen = i == self.cursor, ", ".join(dict.fromkeys(p.title for p in ps))
            lines.append([self.pointer(on, i), (word + " " * (10 - width(word)), ACCENT if on else INK), (tr("{count:>3}마리  ", "{count:>3} fish  ", count=len(ps)) + fit(seen, room - 22), GRAY)])
        for i, p in enumerate(found[first:first + show] if typed else [], first):
            why = self.why(p)
            right = " " * max(0, 13 - width(why)) + why + (f"  CPU {p.cpu:>3.0f}%" if room >= 60 else "") + f"  {size(p.mb):>7}  {p.pid:>6}"
            left = p.title if p.app in p.title else f"{p.title} ({p.app})"
            left = fit(left + "".join(f" :{port}" for port in p.ports[:2]), room - width(right) - 1)
            on = i == self.cursor
            lines.append([self.pointer(on, i), (left + " " * (room - width(right) - width(left)), ACCENT if on else INK), (right, ACCENT if on else GRAY)])
        if typed and not found:
            lines.append([(tr("  그런 물고기가 없어요", "  No such fish"), GRAY)])
        lines += [[]] * (show + 1 + self.airy - len(lines))
        at = f"{min(self.cursor, len(found) - 1) + 1}/" if len(found) > show else ""
        lines.append(self.hints(*[("↑↓", tr("고르기", "pick")), ("Enter", tr("보기", "show"))] * bool(found), ("Esc", tr("닫기", "close")), lead=tr("{at}{count}마리", "{at}{count} fish", at=at, count=len(found)) if found and typed else ""))
        return self.foot(canvas, lines)

    def foot_tree(self, canvas: Canvas) -> int:
        """Who started whom. The indented ones are children."""
        rows = self.lineage()
        show = max(3, min(len(rows), self.rows // 2 - 3))
        self.cursor = max(0, min(self.cursor, len(rows) - 1))
        first = max(0, min(self.cursor - show // 2, len(rows) - show))
        wide = self.cols >= 72
        room, now = min(self.cols - 6, 92), time.time()
        heads = tr(" CPU   메모리", " CPU   memory") + (tr("       켠 지     PID", "         age     PID") if wide else "")
        title, note = tr("  {sum}마리", "  {sum} fish", sum=sum(len(ps) for _, ps in rows)), tr(". 안쪽이 자식이에요", ". Children are indented")
        title += note if width(tr("프로세스 트리", "Family tree") + title + note + heads) <= room else ""
        lines: list = [[(tr("프로세스 트리", "Family tree"), HOT), (title + " " * (room + 2 - width(tr("프로세스 트리", "Family tree") + title + heads)), GRAY), (heads, FAINT)]]
        for i, (depth, ps) in enumerate(rows[first:first + show], first):
            on, p, cpu = i == self.cursor, ps[0], sum(p.cpu for p in ps)
            right = f"{cpu:>4.0f}%  {size(sum(p.mb for p in ps)):>7}"
            if wide:
                age = ago(now - min(p.start for p in ps))
                right += "  " + " " * (11 - width(age)) + age + (f"  {p.pid:>6}" if len(ps) == 1 else " " * 8)
            left = "  " * min(depth, 12) + p.title + (tr(" {count}마리", " ×{count}", count=len(ps)) if len(ps) > 1 else "") + "".join(f" :{port}" for port in p.ports[:2])
            state = f"  {p.trouble}" if p.trouble else ""
            left = fit(left, room - width(right + state) - 2)
            asleep = cpu < 0.1 and not on
            lines.append([self.pointer(on, i), (left, ACCENT if on else GRAY if asleep else INK), (state + " " * (room - width(left + state + right)), LAMP), (right, ACCENT if on else FAINT if asleep else GRAY)])
        lines += [[]] * self.airy
        lines.append(self.hints(("↑↓", tr("옮기기", "move")), ("Enter", tr("고르기", "pick")), ("o", tr("이것만 보기", "show only this")), ("x", tr("끄기", "kill")), ("Esc", tr("닫기", "close"))))
        return self.foot(canvas, lines)

    def foot_only(self, canvas: Canvas) -> int:
        """Choose what to show alone. Something not running yet can be given by name."""
        show = max(3, min(8, self.rows - 9))
        found = self.offers(self.query)
        self.cursor = max(0, min(self.cursor, len(found) - 1))
        first = max(0, min(self.cursor - show + 1, len(found) - show))
        lines: list = [[(tr("이것만 ", "Only "), HOT), (self.query, INK), ("▏", ACCENT)] + ([] if self.query else [(tr("이름, 폴더, 포트, PID, AI. 아직 안 켠 것도 돼요. 여럿이면 쉼표로", "name, folder, port, PID. Not running yet is fine. Commas for several"), FAINT)])]
        room = min(64, self.cols - 6)
        typed = bool(self.query.rpartition(",")[2].strip())
        for i, o in enumerate(found[first:first + show], first):
            on, cold = i == self.cursor, not o.procs
            right = "" if cold else tr("  CPU {cpu:>4.0f}%  {size:>7}  {count:>3}마리", "  CPU {cpu:>4.0f}%  {size:>7}  {count:>3} fish", cpu=o.cpu, size=size(o.mb), count=len(o.procs))
            note = (tr("  아까 본 것", "  seen before") if not typed and i < len(self.recent) else tr("  아직 안 켜짐. 켜지면 보여 줄게요", "  not running yet. It'll show up when it starts") if cold else tr("  폴더", "  folder") if o.want.folder
                    else tr("  모두", "  all") if typed and not i and len(found) > 1 else "")
            left = o.name if not o.want.folder or o.more else "…/" + os.path.basename(o.name) if width(o.name) > room - width(right + note) - 1 else o.name
            left = fit(left, room - width(right) - width(note) - 1)
            lines.append([self.pointer(on, i), (left, ACCENT if on else INK), (note + " " * (room - width(left + note + right)), FAINT), (right, ACCENT if on else GRAY)])
        lines += [[]] * (show + 1 + self.airy - len(lines))
        lines.append(self.hints(("↑↓", tr("고르기", "pick")), ("Enter", tr("이것만 보기", "show only this")), ("Esc", tr("닫기", "close"))))
        return self.foot(canvas, lines)


def lit(theme: str) -> bool:
    """Whether the background is light, as far as can be known without asking. Some terminals leave a note such as 0;15 (text;background)."""
    back = os.environ.get("COLORFGBG", "").rpartition(";")[2]
    return theme == "light" or theme == "auto" and back in ("7", "15")


def clip(term, app: App, text: str) -> None:
    """Copies, and says so only when it is known to have worked."""
    if copy(text):
        return
    term.write(f"\x1b]52;c;{base64.b64encode(text.encode('utf-8', 'replace')).decode()}\a")       # The terminal can do it even over ssh, if it wants to
    app.say(tr("터미널에 복사를 맡겼어요. 안 붙으면 이걸 쓰세요: {text}", "Asked the terminal to copy this. If it won't paste, type it: {text}", text=text), 8)


def run(app: App, sampler: Sampler, fps: float, mouse: bool = True, theme: str = "dark") -> None:
    def stop(*_args) -> None:
        app.cut = True
        raise KeyboardInterrupt

    guard(stop, lambda: None if app.demo else app.restore())
    painter = Painter(lit(theme))
    asks = theme == "auto" and not WINDOWS and os.environ.get("TERM") not in ("linux", "dumb")
    app.resample = sampler.wake.set
    sampler.start()
    with (Console if WINDOWS else Terminal)(mouse) as term:
        waiting, last, news, lost = "", time.monotonic(), True, []        # lost: addresses no browser opened
        painter.wide, app.spelled = term.wide, "↑" in term.wide
        if app.spelled:                                          # v3.4MB/s would read as a version
            SIGNS[:] = tr("받기 ", "in "), tr("보내기 ", "out ")

        def ask() -> None:                                       # The answer comes among the keys, so nothing waits for it. A terminal that never answered isn't asked again
            if asks and not term.due:
                term.due = time.monotonic() + 1
                term.write(ASK)

        def take(events: list) -> None:
            for event in events:
                if event in ("light", "dark"):
                    term.due = 0.0
                    painter.tint(event == "light")
                    continue
                if event == "here":                              # The theme may have changed while another window was in front
                    ask()
                app.key(event)

        ask()
        while not app.quit:
            size = window()
            news = news or size != (app.cols, app.rows)          # something to show even while held still
            app.resize(*size)
            sample = sampler.take()
            news = news or bool(sample)
            if sample:
                app.receive(sample)
            elif sampler.error and time.monotonic() > app.message_until:
                app.say(sampler.error)
            while app.alarms:
                term.write("\a")
                text = app.alarms.pop()
                if not app.demo:
                    notify(text)
            if app.clipboard:
                clip(term, app, app.clipboard)
                app.clipboard = ""
            if app.address:
                if browse(app.address, lost):
                    app.say(tr("브라우저로 열었어요: {address}", "Opened in the browser: {address}", address=app.address))
                else:                                            # Over ssh the browser is on another computer
                    lost.append(app.address)
                app.address = ""
            if lost:
                address = lost.pop()
                app.say(tr("여기서는 브라우저를 열 수 없어서 주소를 복사했어요: {address}", "No browser to open here, so the address was copied: {address}", address=address))
                clip(term, app, address)
            now = time.monotonic()
            app.tick(min(0.2, now - last))
            last = now
            if app.due(now, news):
                term.write(painter.frame(app.draw()))
            news = False
            deadline = now + 1 / (min(fps, AWAY_FPS) if app.away else fps)
            if app.away != (sampler.rest > 1):
                sampler.rest = 1 + app.away
                if not app.away:                                 # A new sample as soon as the user comes back
                    sampler.wake.set()
            while not app.quit:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                if term.wait(left):
                    data = term.read()
                    if data is None:
                        app.cut = True
                        return                                   # The terminal has closed
                    events, waiting = parse_keys(waiting + data)
                    news = news or bool(events)
                    take(events)
                elif waiting:
                    events, waiting = parse_keys(waiting, final=not waiting.startswith(("\x1b[200~", "\x1b]1")) and time.monotonic() > term.due)      # A lone Esc may be where the answer was cut
                    news = news or bool(events)
                    take(events)


def exact(q: str, found: list[Proc], everyone: list[Proc]) -> list[Proc]:
    """What was meant by the words given at the start. A number is a port or a PID, not part of some command. Those words are in our own command too, and in what started us."""
    q, port = q.strip().casefold(), number(q.strip())
    if port is not None:
        return [p for p in found if port in p.ports] or [p for p in found if p.pid == port]
    parents, mine, pid = {p.pid: p.ppid for p in everyone}, set(), os.getpid()
    while pid > 0 and pid not in mine:                           # In a container number 1 may be what started us
        mine.add(pid)
        pid = parents.get(pid, 0)
    return [p for p in found if p.pid not in mine or p.pid != os.getpid() and any(q in name.casefold() for name in (p.title, p.app, p.name))]


def listing(source, q: str) -> str:
    """What was found, in words only, for a pipe or a script."""
    app = App(source, 80, 24)
    app.receive(source.sample())
    now, out = time.time(), []
    for p in exact(q, app.search(typed(q)), app.everyone()):
        name = p.title if p.app in p.title else f"{p.title} ({p.app})"
        facts = name + "".join(f" :{port}" for port in p.ports), size(p.mb), ago(now - p.start), tidy(source.folder(p)) if not p.bundled else ""
        out.append(f"{p.pid:>7}  " + clean("  ".join(filter(None, facts))))
    return "\n".join(out)


def photo(source, cols: int, rows: int, demo: bool, only: list = [], light: bool = False) -> str:
    """One picture of the aquarium now. Text only, so it makes a nice greeting when a terminal opens."""
    app = App(source, cols, rows + 3, demo=demo)
    app.narrow(only)
    sample = source.sample()
    app.receive(sample)
    for _ in range(20):                                          # Time for fish to turn and bubbles to rise
        app.tick(0.1)
    return still(app.draw(), app.top - 1, app.top + app.world.h, light)


def spell(source, demo: bool) -> str:
    """Why things are slow, in words only. Measures twice and looks at what was used in between."""
    source.sample()
    if not demo:
        if sys.stderr.isatty():
            print(tr("5초쯤 살펴볼게요…", "Watching for about 5 seconds…"), file=sys.stderr)
        time.sleep(5.2)                                          # The graphics chip is measured every 5 seconds
    sample, now = source.sample(), time.time()
    found = reasons(sample, {}, toiled={p.key: now - p.start for p in sample.procs if always(p, now) and now - p.start >= TOIL})
    lines = [f"{'●' if r.level else '○'} {r.what}" + "".join(f"\n    {name} {much}  (PID {ps[0].pid})" + (f"  {chore(ps[0])}" if chore(ps[0]) else "") for name, much, ps in r.who) for r in found]
    if not any(r.level for r in found):
        lines.insert(0, tr("느릴 이유가 안 보여요. CPU {cpu:.0f}%, 메모리 {mem_used:.0%}, 디스크 {disk:.0%} 참", "Nothing looks slow. CPU {cpu:.0f}%, memory {mem_used:.0%}, disk {disk:.0%} full", cpu=sample.cpu, mem_used=sample.mem_used / max(1, sample.mem_total), disk=sample.disk))
    return "\n".join(lines)


def tell(make) -> int:
    """Prints text and exits. Ctrl+C halfway or a pipe that closes early (| head) doesn't spill a Python error."""
    try:
        print(make(), flush=True)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


def stamp(source: Path) -> str:
    """Tells one version of the source from another. The times of installed files can't be trusted, so the contents are read."""
    if source.suffix == ".exe":                                  # Made beforehand
        return hashlib.sha256(source.read_bytes()).hexdigest()
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted(source.parent.iterdir()) if p.suffix in (".c", ".h", ".swift"))).hexdigest()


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


def renew() -> None:
    """After an upgrade, builds the status line aquarium again, or the old one would stay for good. Only if it was built before. Quiet: if it fails, the old one keeps working."""
    try:
        source, made = liner()
        if not made.exists() or current(source, made):
            return
        if MAC and subprocess.run(["xcode-select", "-p"], capture_output=True).returncode:       # Without the tools, clang is only a window asking to install them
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
    if not ready and not shutil.which(tool[0]):
        say(tr("이 설치에는 상태 줄 어항이 들어 있지 않아요. uv tool install bowltop으로 설치하거나, Releases의 zip을 받아 주세요", "This install doesn't include the status line aquarium. Install with uv tool install bowltop, or get the zip from Releases") if WINDOWS else
            tr("만들 도구가 없어요. xcode-select --install 뒤에 다시 해 주세요", "The build tools are missing. Run xcode-select --install and try again") if MAC else
            tr("C 컴파일러가 없어요. gcc를 설치하고 다시 해 주세요 (우분투는 sudo apt install gcc, 페도라는 sudo dnf install gcc)", "There's no C compiler. Install gcc and try again (sudo apt install gcc on Ubuntu, sudo dnf install gcc on Fedora)"), file=sys.stderr)
        return False
    if not ready:
        say(tr("작은 어항을 만드는 중…", "Building the little aquarium…") if source.stem != "udp" else tr("도우미를 만드는 중…", "Building the helper…"))
    made.parent.mkdir(parents=True, exist_ok=True)
    rough = made.with_name(f"{made.name}.{os.getpid()}.new")     # Swapped in only once it is finished, so a running one isn't overwritten
    now = stamp(source)
    if ready:
        shutil.copyfile(source, rough)
    elif (done := subprocess.run([*tool, str(source), "-o", str(rough), *(["-lm"] if source.suffix == ".c" else [])], capture_output=True, text=True, stdin=subprocess.DEVNULL)).returncode:
        rough.unlink(missing_ok=True)
        say(tr("만들지 못했어요\n", "The build failed\n") + done.stderr[-600:], file=sys.stderr)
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
            rough.unlink(missing_ok=True)
            say(tr("새것으로 바꾸지 못해서 쓰던 것을 그대로 두었어요. 잠시 뒤에 다시 해 주세요", "Couldn't put the new one in place, so the old one stays. Try again in a moment"), file=sys.stderr)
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
        return path if plain(path) or home not in made.parents else "~/" + made.relative_to(home).as_posix()
    path = str(made)                                             # The others use cmd, which takes / for an option
    if not plain(path):
        from .windows import short
        path = short(path)
    return path if plain(path) else f'"{path}"'


def line(who: str, how: str) -> int:
    """Puts a two-line aquarium in an AI's status line (on) or takes it out (off). Another status line already there is left alone."""
    if os.path.expanduser("~") == "~":
        print(tr("홈 폴더를 알 수 없어요. HOME을 정하고 다시 해 주세요", "Can't tell where your home folder is. Set HOME and try again"), file=sys.stderr)
        return 1
    name, page, more = homes()[who]
    source, made = liner()
    if who != "claude" and not page.parent.is_dir():
        print(tr("{name} 쓴 흔적이 없어요: {parent}", "{name} doesn't seem to be set up: {parent}", name=name, parent=page.parent), file=sys.stderr)
        return 1
    try:
        old = page.read_bytes() if page.exists() else b"{}"
        mark = "utf-8-sig" if old.startswith(b"\xef\xbb\xbf") else "utf-8"        # Notepad and PowerShell on Windows may put a mark in front
        settings = json.loads(old.decode(mark).strip() or "{}")
        place = settings.setdefault("ui", {}) if who == "qwen" else settings
        now = place.get("statusLine")
    except (OSError, ValueError, AttributeError):
        print(tr("설정 파일을 읽을 수 없어서 그대로 두었어요: {page}", "Couldn't read the settings file, so it was left alone: {page}", page=page), file=sys.stderr)
        return 1
    ours = isinstance(now, dict) and "bowltop-line" in str(now.get("command"))
    if how == "off" and not ours:
        print(tr("상태 줄에 어항이 없어요", "There's no aquarium in the status line"))
        return 0
    if now and not ours:
        print(tr("이미 다른 상태 줄이 있어서 그대로 두었어요: {page}의 statusLine을 지우고 다시 해 주세요", "You already have another status line, so it was left alone. Remove statusLine from {page} and try again", page=page), file=sys.stderr)
        return 1
    if how == "off":
        del place["statusLine"]
        if not place and place is not settings:
            del settings["ui"]
    else:
        if not build(source, made, compiler(), "-O2"):
            return 1
        place["statusLine"] = {"type": "command", "command": calling(who, made) + ("" if KOREAN else " en"), **more}
    page = page.resolve()                                   # Even if the settings file is a link to somewhere else, the link stays
    rough = page.with_name(page.name + ".bowltop")
    try:
        page.parent.mkdir(parents=True, exist_ok=True)
        rough.unlink(missing_ok=True)                           # Don't write into a leftover, or a link someone else put there
        with open(os.open(rough, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding=mark, newline="\r\n" if b"\r\n" in old else "\n") as f:        # Settings can hold secrets. Nobody else can read them, not even during the swap
            f.write(json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
        if page.exists():
            shutil.copymode(page, rough)
        rough.replace(page)
    except OSError:                                             # Such as settings kept in a read-only folder by Nix
        print(tr("설정 파일에 쓸 수 없어서 그대로 두었어요: {page}", "Couldn't write to the settings file, so it was left alone: {page}", page=page), file=sys.stderr)
        return 1
    print(tr("{name} 상태 줄에서 어항을 뺐어요", "Took the aquarium out of the {name} status line", name=name) if how == "off" else
          tr("{name} 상태 줄에 어항을 넣었어요. 빼려면 --line {who} off", "Put the aquarium in the {name} status line. To remove it: --line {who} off", name=name, who=who))
    if how == "on" and who == "claude":                         # The aquarium doesn't show up here, so say where to look
        print(tr("이 창이 아니라 Claude Code의 입력칸 아래에 나와요. 열려 있던 창에도 나와요", "Look below the input box in Claude Code, not here. It shows up in windows already open too"))
    return 0


def udp(how: str) -> int:
    """Lets a small helper count UDP on Linux. The kernel tells anyone how much TCP a program uses, but for UDP somebody has to watch the packets, and that takes a permission."""
    if MAC or WINDOWS:
        print(tr("리눅스에서만 필요해요. 여기서는 UDP도 이미 세고 있어요", "Only Linux needs this. Here UDP is already counted"), file=sys.stderr)
        return 1
    try:
        made = kept("bowltop-udp")
    except RuntimeError:
        print(tr("홈 폴더를 알 수 없어요. HOME을 정하고 다시 해 주세요", "Can't tell where your home folder is. Set HOME and try again"), file=sys.stderr)
        return 1
    if how == "off":
        for path in (made, made.with_name(made.name + ".sum")):
            path.unlink(missing_ok=True)
        print(tr("UDP를 세는 도우미와 그 권한을 지웠어요", "Removed the helper that counts UDP, and its permission with it"))
        return 0
    if not build(Path(__file__).resolve().parent / "line" / "udp.c", made, compiler(), "-O2"):
        return 1
    made.chmod(0o700)
    try:
        able = subprocess.run([str(made)], stdin=subprocess.DEVNULL, capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        able = False
    if able:
        print(tr("UDP도 세요. bowltop을 켜면 영상 통화와 게임도 인터넷 사용에 나와요. 끄려면 --udp off", "UDP is counted too. Open bowltop and video calls and games show up under network use. To turn it off: --udp off"))
        return 0
    print(tr("도우미를 만들었어요. 이제 권한을 주세요. 이 줄을 직접 치면 돼요:\n\n  sudo setcap cap_net_raw=ep {quote}\n\n그다음 --udp를 한 번 더 치면 되는지 알려 드려요.\n이 권한은 bowltop이 아니라 이 작은 도우미만 받아요. 패킷의 주소, 포트, 길이만 보고 포트마다 몇 바이트인지 세요. 내용은 읽지도 저장하지도 않아요.", "The helper is built. Now give it the permission by running this yourself:\n\n  sudo setcap cap_net_raw=ep {quote}\n\nThen run --udp again to see whether it works.\nOnly this small helper gets the permission, not bowltop. It looks at the address, port and length of packets and counts bytes for each port. It never reads or stores what is in them.", quote=shlex.quote(str(made))))
    return 0


def bar() -> int:
    """Puts a small aquarium in the menu bar. Builds it the first time."""
    folder = Path(__file__).resolve().parent / "bar"
    source, made = folder / "bar.swift", kept("bowltop-bar")
    if not MAC:
        print(tr("메뉴 막대 어항은 macOS에서만 돼요", "The menu bar aquarium only works on macOS"), file=sys.stderr)
        return 1
    if subprocess.run(["pgrep", "-U", str(os.getuid()), "-f", f"^{re.escape(str(made))}"], capture_output=True).returncode == 0:
        print(tr("이미 메뉴 막대에 있어요. 치우려면 눌러서 '메뉴 막대에서 치우기'", "It's already in the menu bar. To remove it, click it and choose 'Remove from menu bar'") if current(source, made) else
              tr("메뉴 막대에 있는 것은 옛 버전이에요. 눌러서 '메뉴 막대에서 치우기'를 고른 뒤 --bar를 다시 실행하세요", "The one in the menu bar is an older version. Click it, choose 'Remove from menu bar', then run --bar again"))
        return 0
    if not build(source, made, "swiftc", "-O"):
        return 1
    start = kept("bowltop.command")                              # The file the menu's "Open the big aquarium" runs. Keeps the path with links unresolved, so it stays right after an upgrade
    start.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(os.path.abspath(sys.argv[0]))}\n", "utf-8")
    start.chmod(0o755)
    subprocess.Popen([str(made)], env={**os.environ, "BOWLTOP_LANG": "ko" if KOREAN else "en", "BOWLTOP_OPEN": str(start)}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd="/")
    print(tr("메뉴 막대에 띄웠어요. 터미널을 닫아도 남아 있어요", "It's in the menu bar now, and stays when you close the terminal"))
    return 0


def main() -> int:
    prepare()
    ap = argparse.ArgumentParser(prog="bowltop", description=tr("지금 돌아가는 프로그램이 물고기로 헤엄치는 터미널 어항", "A terminal aquarium where your running programs swim as fish"))
    ap.add_argument("find", nargs="*", metavar=tr("찾을것", "FIND"), help=tr("켜자마자 이것을 찾는다. 이름, 포트, PID, 폴더 (예: bowltop 3000)", "find this right away: a name, port, PID or folder (e.g. bowltop 3000)"))
    ap.add_argument("--demo", action="store_true", help=tr("가짜 프로세스로 연습 (꺼도 아무 일 없음)", "practice with fake processes (killing them does nothing)"))
    ap.add_argument("--only", metavar=tr("이름", "NAME"), help=tr("이 프로그램과 그 아래에서 도는 것만 본다. 아직 안 켜졌으면 기다린다. 쉼표로 여럿 (예: --only claude,node)", "show only this program and what runs under it. Waits if it isn't running yet. Commas for several (e.g. --only claude,node)"))
    ap.add_argument("--fps", type=float, default=15, help=tr("초당 프레임 수 (기본 15)", "frames per second (default 15)"))
    ap.add_argument("--dots", choices=("auto", "solid", "sixth", "quarter", "braille"), default="auto",
                    help=tr("점을 그리는 방법. Ghostty는 solid, iTerm은 sixth, 다른 터미널은 quarter가 맞고, 물고기가 깨져 보이면 braille", "how to draw dots. solid suits Ghostty, sixth iTerm, quarter any other terminal. Use braille if the fish look broken"))
    ap.add_argument("--theme", choices=("auto", "light", "dark"), default="auto", help=tr("터미널 배경. 글자가 흐려서 안 보이면 light나 dark로 정한다", "the terminal's background. Set light or dark if the text is hard to read"))
    ap.add_argument("--every", type=float, default=2, help=tr("프로세스를 다시 읽는 간격, 초 (기본 2)", "seconds between readings (default 2)"))
    ap.add_argument("--saver", action="store_true", help=tr("화면 보호기. 글자 없이 물고기만 보이고, 무엇이든 누르면 끝난다", "screen saver. Fish only, no text. Any key ends it"))
    ap.add_argument("--no-mouse", action="store_true", help=tr("마우스를 쓰지 않는다. 터미널의 글자를 드래그해서 선택할 때", "leave the mouse alone, so you can select text in the terminal"))
    ap.add_argument("--bar", action="store_true", help=tr("메뉴 막대에 작은 어항을 띄운다 (macOS)", "put a little aquarium in the menu bar (macOS)"))
    ap.add_argument("--line", nargs="+", metavar="AI", help=tr("AI의 상태 줄에 두 줄짜리 어항을 넣는다. claude, agy, copilot, qwen 가운데 하나. 뒤에 off를 붙이면 뺀다", "put a two-line aquarium in the status line of claude, agy, copilot or qwen. Add off to take it out"))
    ap.add_argument("--udp", nargs="?", const="on", choices=("on", "off"), help=tr("인터넷 사용에 UDP도 센다. 관리자 권한으로 한 번 허락해야 한다. off를 붙이면 끈다 (리눅스)", "count UDP in network use too. Needs admin rights once to allow it. Add off to turn it off (Linux)"))
    ap.add_argument("--claude", nargs="?", const="on", choices=("on", "off"), help=argparse.SUPPRESS)        # The old name. The same as --line claude
    ap.add_argument("--why", action="store_true", help=tr("왜 느린지 글로만 알려 주고 끝낸다", "just say in words why things are slow, then exit"))
    ap.add_argument("--photo", action="store_true", help=tr("헤엄치는 대신 지금 모습 한 장만 찍고 끝낸다", "print one still picture and exit"))
    ap.add_argument("--version", action="version", version=f"bowltop {VERSION}", help=tr("버전을 알려 주고 끝낸다", "print the version and exit"))
    ap.add_argument("--lang", choices=LANGS, help=tr("화면 언어. 안 적으면 시스템 언어를 따른다", "language of the screen. Follows the system language by default"))
    args = ap.parse_args()
    if args.dots != "auto":
        dots.use({"solid": dots.SOLID, "sixth": dots.SIXTH, "quarter": dots.QUARTER, "braille": dots.BRAILLE}[args.dots])
    if args.bar:
        return bar()
    if args.claude:
        args.line = ["claude", args.claude]
    if args.udp:
        return udp(args.udp)
    if args.line:
        who, how = args.line[0], args.line[1:] or ["on"]
        if who not in ("claude", "agy", "copilot", "qwen") or how not in (["on"], ["off"]):
            ap.error(tr("--line 뒤에는 claude, agy, copilot, qwen 가운데 하나를 적으세요. 빼려면 그 뒤에 off", "--line takes claude, agy, copilot or qwen, then off to take it out"))
        return line(who, how[0])
    source = DemoSource() if args.demo else RealSource()
    if args.why:
        return tell(lambda: spell(source, args.demo))
    if args.photo:
        cols, rows = window()
        return tell(lambda: photo(source, max(MIN_COLS, cols), max(MIN_ROWS, min(rows - 2, 22)), args.demo, parse(args.only or ""), lit(args.theme)))
    sought = " ".join(args.find).strip()
    if sought and not sys.stdout.isatty():
        told = listing(source, sought)
        if told:
            return tell(lambda: told)
        print(tr("bowltop: 그런 프로그램이 없어요", "bowltop: no such program"), file=sys.stderr)
        return 1                                                 # As grep does
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        where = tr("터미널에서 직접 실행하세요", "run this in a terminal") + (tr(". Git Bash에서는 앞에 winpty를 붙이세요", ". In Git Bash, put winpty in front") if WINDOWS else "")
        if len(sys.argv) > 1:
            ap.error(where)
        ap.print_help()                                         # winget checks an app by starting it with no terminal and no options, and takes any code but 0 for a broken one
        print(f"\nbowltop: {where}")
        return 0
    app = App(source, *window(), demo=args.demo)
    app.narrow(parse(args.only or ""))
    if sought:
        app.seek(sought)
    if args.saver:
        app.saver = True
        app.view(True)
    if not args.demo:
        source.watch_net()
        if not (Path(__file__).resolve().parent.parent / ".git").exists():       # A copy being worked on must not replace the one in use
            threading.Thread(target=renew, daemon=True).start()
    try:
        every = max(0.5, min(args.every, 3600))
        app.diary.nap = app.world.nap = max(NAP, 3 * every)
        run(app, Sampler(source, every), max(1, min(60, args.fps)), not args.no_mouse, args.theme)
    except KeyboardInterrupt:
        pass
    except BaseException:                                        # Even if the aquarium crashes, don't leave other programs paused
        if not args.demo:
            app.restore()
        raise
    finally:
        if not args.demo:
            source.close()
    if app.cut and not args.demo:                                # If the window was closed, nobody will read the text below, so put things back ourselves
        app.restore()
    if app.iced and not args.demo:                               # It's easy to forget something left frozen
        print(tr("아직 멈춰 있는 프로그램이 있어요. 다시 돌리려면:", "Some programs are still paused. To let them go on:"))
        for proc, _ in app.iced.values():
            print(f"  {source.undo(proc, 'freeze')}    # {clean(proc.title)}")
    if app.slowed and not args.demo:
        print(tr("아직 느리게 도는 프로그램이 있어요. 되돌리려면:", "Some programs are still slowed down. To bring them back:"))
        for proc in app.slowed.values():
            print(f"  {source.undo(proc, 'slow')}    # {clean(proc.title)}")
    return 0
