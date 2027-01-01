"""The tray on Linux. Desktops take icons (StatusNotifierItem) and menus (dbusmenu) over D-Bus, and Python has no D-Bus of its own, so the little that is needed is spoken here."""
from __future__ import annotations

import os
import select
import shlex
import shutil
import signal
import socket
import struct
import time
from urllib.parse import unquote

from . import VERSION
from .lang import tr

WATCHER, ITEM, MENU, ME = "org.kde.StatusNotifierWatcher", "org.kde.StatusNotifierItem", "com.canonical.dbusmenu", "io.github.studysnack.bowltop"
AT, BOARD = "/StatusNotifierItem", "/MenuBar"                  # Where the icon and the menu are found
BUS, PROPS = "org.freedesktop.DBus", "org.freedesktop.DBus.Properties"
CALL, REPLY, ERROR, SIGNAL = 1, 2, 3, 4
WIDTHS = (22, 24, 32, 44, 48)                                  # The panel takes the size that fits it best
NUMBERS = {"y": "B", "b": "I", "n": "h", "q": "H", "i": "i", "u": "I", "x": "q", "t": "Q", "d": "d"}


def split(kinds: str) -> list[str]:
    """Each complete type in a signature: "a{sv}u" to ["a{sv}", "u"]."""
    out, at = [], 0
    while at < len(kinds):
        end = at
        while kinds[end] == "a":
            end += 1
        depth = 0
        while True:
            depth += (kinds[end] in "({") - (kinds[end] in ")}")
            end += 1
            if not depth:
                break
        out.append(kinds[at:end])
        at = end
    return out


def room(kind: str) -> int:
    """What the start of this type has to be a multiple of."""
    return 8 if kind[0] in "({" else 1 if kind[0] in "gv" else 4 if kind[0] in "soa" else struct.calcsize(NUMBERS[kind[0]])


def pack(kind: str, value, out: bytearray) -> None:
    """Adds one value. A variant is given as (type, value)."""
    out += bytes(-len(out) % room(kind))
    if kind in NUMBERS:
        out += struct.pack("<" + NUMBERS[kind], value)
    elif kind in "sog":
        text = value.encode("utf-8", "replace")
        out += struct.pack("<I" if kind != "g" else "B", len(text)) + text + b"\0"
    elif kind == "v":
        pack("g", value[0], out)
        pack(value[0], value[1], out)
    elif kind == "ay":
        out += struct.pack("<I", len(value)) + bytes(value)
    elif kind[0] == "a":
        at = len(out)
        out += bytes(4)
        out += bytes(-len(out) % room(kind[1:]))
        start = len(out)
        for one in value.items() if isinstance(value, dict) else value:
            pack(kind[1:], one, out)
        out[at:at + 4] = struct.pack("<I", len(out) - start)
    else:
        for one, part in zip(split(kind[1:-1]), value):
            pack(one, part, out)


def unpack(kind: str, data: bytes, at: int, order: str = "<"):
    """(value, where the next one starts). A variant gives only what is in it."""
    at += -at % room(kind)
    if kind in NUMBERS:
        return struct.unpack_from(order + NUMBERS[kind], data, at)[0], at + struct.calcsize(NUMBERS[kind])
    if kind in "sog":
        many, at = (data[at], at + 1) if kind == "g" else (struct.unpack_from(order + "I", data, at)[0], at + 4)
        return data[at:at + many].decode("utf-8", "replace"), at + many + 1
    if kind == "v":
        inner, at = unpack("g", data, at)
        return unpack(inner, data, at, order)
    if kind[0] == "a":
        many = struct.unpack_from(order + "I", data, at)[0]
        at += 4
        at += -at % room(kind[1:])
        out, end = [], at + many
        while at < end:
            one, at = unpack(kind[1:], data, at, order)
            out.append(one)
        return dict(out) if kind[1] == "{" else out, at
    out = []
    for one in split(kind[1:-1]):
        value, at = unpack(one, data, at, order)
        out.append(value)
    return tuple(out), at


def addresses() -> list[str]:
    """Where the bus of this login may be. An abstract name starts with a zero byte."""
    out = []
    for way in os.environ.get("DBUS_SESSION_BUS_ADDRESS", "").split(";"):
        kind, _, rest = way.partition(":")
        for part in rest.split(",") if kind == "unix" else ():
            key, _, value = part.partition("=")
            if key in ("path", "abstract"):
                out.append("\0" * (key == "abstract") + unquote(value))
    home = os.environ.get("XDG_RUNTIME_DIR")                    # Missing over some ssh and from cron
    return out or ([home + "/bus"] if home else [])


class Refused(OSError):
    """The other side answered with an error."""


class Bus:
    """A connection to the session bus. answer is asked about each call that comes in, as (path, interface, name, values), and gives (types, values) or None."""

    def __init__(self) -> None:
        self.answer, self.heard = (lambda *_: None), (lambda *_: None)
        self.serial, self.data, self.replies = 0, b"", {}
        for place in addresses():
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(5)
            try:
                self.sock.connect(place)
                self.sock.sendall(b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
                said = b""
                while not said.endswith(b"\r\n"):
                    got = self.sock.recv(512)
                    if not got:
                        break
                    said += got
                if said.startswith(b"OK"):
                    self.sock.sendall(b"BEGIN\r\n")
                    self.name = self.call(BUS, "/org/freedesktop/DBus", BUS, "Hello")[0]
                    return
            except OSError:
                pass
            self.sock.close()
        raise OSError("no session bus")

    def send(self, kind: int, fields: list, types: str = "", values: tuple = (), quiet: bool = False) -> int:
        self.serial += 1
        body, head = bytearray(), bytearray()
        for one, value in zip(split(types), values):
            pack(one, value, body)
        pack("(yyyyuua(yv))", (ord("l"), kind, int(quiet), 1, len(body), self.serial, fields + [(8, ("g", types))] * bool(types)), head)
        self.sock.sendall(bytes(head + bytes(-len(head) % 8) + body))
        return self.serial

    def call(self, to: str, path: str, face: str, name: str, types: str = "", *values) -> tuple:
        """Asks and waits for the answer. Meanwhile it answers others, or two that ask each other would both wait."""
        mine = self.send(CALL, [(1, ("o", path)), (2, ("s", face)), (3, ("s", name)), (6, ("s", to))], types, values)
        until = time.monotonic() + 5
        while mine not in self.replies:
            left = until - time.monotonic()
            if left <= 0:
                raise OSError("no answer")
            self.wait(left)
        kind, said = self.replies.pop(mine)
        if kind == ERROR:
            raise Refused(str(said[0]) if said else "refused")
        return said

    def signal(self, path: str, face: str, name: str, types: str = "", *values) -> None:
        self.send(SIGNAL, [(1, ("o", path)), (2, ("s", face)), (3, ("s", name))], types, values, quiet=True)

    def wait(self, seconds: float) -> None:
        """Deals with what comes in. Returns after the first batch, or when the time is up."""
        if not select.select([self.sock], [], [], max(0.0, seconds))[0]:
            return
        got = self.sock.recv(65536)
        if not got:
            raise ConnectionError("the bus has closed")
        self.data += got
        while len(self.data) >= 16:
            order = "<" if self.data[:1] == b"l" else ">"
            body, _, fields = struct.unpack_from(order + "III", self.data, 4)
            start = 16 + fields + -(16 + fields) % 8
            if len(self.data) < start + body:
                return
            whole, self.data = self.data[:start + body], self.data[start + body:]
            self.take(whole, start, order)

    def take(self, whole: bytes, start: int, order: str) -> None:
        (_, kind, flags, _, _, serial, fields), _ = unpack("(yyyyuua(yv))", whole, 0, order)
        said, values, at, body = dict(fields), [], 0, whole[start:]
        for one in split(said.get(8, "")):
            value, at = unpack(one, body, at, order)
            values.append(value)
        if kind in (REPLY, ERROR):
            self.replies[said.get(5)] = kind, tuple(values)
        elif kind == SIGNAL:
            self.heard(said.get(3, ""), values)
        elif kind == CALL:
            back = [(5, ("u", serial)), (6, ("s", said.get(7, "")))]
            try:
                told = self.answer(said.get(1, ""), said.get(2, ""), said.get(3, ""), values)
            except (LookupError, TypeError, ValueError, AttributeError):         # Whatever a stranger asks must not end the tray
                told = None
            if flags & 1:                                        # It wants no answer
                return
            if told is None:
                self.send(ERROR, [(4, ("s", BUS + ".Error.UnknownMethod")), *back], "s", ("There is no such thing here",))
            else:
                self.send(REPLY, back, *told)

    def close(self) -> None:
        self.sock.close()


def owned(bus: Bus, name: str) -> bool:
    return bool(bus.call(BUS, "/org/freedesktop/DBus", BUS, "NameHasOwner", "s", name)[0])


def asked(question):
    """What question finds out from the bus. False if there is no bus or no answer."""
    try:
        bus = Bus()
    except OSError:
        return False
    try:
        return question(bus)
    except OSError:
        return False
    finally:
        bus.close()


def missing() -> str:
    """Why there is no tray to put it in. Empty if there is one."""
    if asked(lambda bus: owned(bus, WATCHER)):
        return ""
    return tr("This desktop has no place for tray icons. On GNOME, install the AppIndicator extension and try again") if any(map(os.environ.get, ("DISPLAY", "WAYLAND_DISPLAY"))) else tr("There's no desktop here to put it in")


def running() -> str:
    """The version of the one that is there."""
    return asked(lambda bus: owned(bus, ME) and bus.call(ME, AT, ME, "Version")[0]) or ""


def leave() -> bool:
    def out(bus: Bus) -> bool:
        if not owned(bus, ME):
            return False
        bus.call(ME, AT, ME, "Quit")
        until = time.monotonic() + 5                             # What was slowed is put back first
        while owned(bus, ME) and time.monotonic() < until:
            time.sleep(0.1)
        return not owned(bus, ME)
    return asked(out)


def spawn(command: list[str]) -> None:
    from .tray import quiet
    quiet(command, start_new_session=True, cwd="/")


def hint() -> str:
    return ""


# Each one's way of being told what to run
TERMINALS = (("xdg-terminal-exec", ()), ("ghostty", ("-e",)), ("kitty", ()), ("alacritty", ("-e",)), ("wezterm", ("start", "--")), ("foot", ()), ("ptyxis", ("--",)), ("kgx", ("--",)), ("gnome-terminal", ("--",)),
             ("konsole", ("-e",)), ("xfce4-terminal", ("-x",)), ("mate-terminal", ("-x",)), ("tilix", ("-e",)), ("x-terminal-emulator", ("-e",)), ("xterm", ("-e",)))


def launch(command: list[str]) -> None:
    """Opens a terminal with the big aquarium in it."""
    from .term import notify
    from .tray import quiet
    for name, how in TERMINALS:
        if shutil.which(name):
            quiet([name, *how, *([shlex.join(command)] if name == "tilix" else command)], start_new_session=True, cwd=os.path.expanduser("~"))
            return
    notify(tr("No terminal was found. Run bowltop in the one you use"))


class Shown:
    """The icon and menu as the desktop sees them."""

    def __init__(self, tray) -> None:
        self.tray, self.bus = tray, Bus()
        self.bus.answer, self.bus.heard = self.answer, self.heard
        self.ids, self.last = {}, 0                             # Each row keeps its number, so a click means the row that was seen even if the menu has changed since
        self.keys: dict[int, tuple] = {}
        self.layout, self.text, self.turn, self.icons = None, None, 1, ()
        self.opened, self.done = 0.0, False
        self.hello, self.again = 0, float("inf")                # The number of the last registration, and when to try once more
        self.refresh()

    # Rows ----------------------------------------------------------------------
    def number(self, mark: tuple, key: tuple) -> int:
        if (mark, key) not in self.ids:
            self.last += 1                                      # Never used twice, or a click on an old menu could mean another row
            self.ids[mark, key] = self.last
        at = self.ids[mark, key]
        self.keys[at] = key
        return at

    def branch(self, rows: list, mark: tuple) -> list:
        out = []
        for i, row in enumerate(rows):
            here = (*mark, row.key or row.mark or (i if not row.text or not row.kids else row.text.partition("   ")[0]))
            look = {"label": ("s", row.text.replace("_", "__"))} if row.text else {"type": ("s", "separator")}       # One _ would underline the next letter
            if row.kids:
                look["children-display"] = "s", "submenu"
            elif row.text and not row.key:
                look["enabled"] = "b", False
            out.append((self.number(here, row.key), look, self.branch(row.kids, here)))
        return out

    def refresh(self) -> bool:
        """Makes the menu anew. True if it changed."""
        rows = self.tray.rows()
        text = repr(rows)
        if text == self.text:
            return False
        if len(self.ids) > 5000:                                # After days of programs coming and going
            self.ids, self.keys = {}, {}
        self.text, self.layout, self.turn = text, (0, {"children-display": ("s", "submenu")}, self.branch(rows, ())), self.turn + 1
        return True

    def find(self, at: int, node=None):
        node = node or self.layout
        return node if node[0] == at else next((hit for kid in node[2] if (hit := self.find(at, kid))), None)

    def told(self, node, depth: int) -> tuple:
        return node[0], node[1], [("(ia{sv}av)", self.told(kid, depth - 1)) for kid in node[2]] if depth else []

    # Answers -------------------------------------------------------------------
    def item(self) -> dict:
        tip = self.tray.tip()
        return {"Category": ("s", "SystemServices"), "Id": ("s", "bowltop"), "Title": ("s", "bowltop"), "Status": ("s", "Active"), "WindowId": ("i", 0), "IconName": ("s", ""), "IconThemePath": ("s", ""),
                "IconPixmap": ("a(iiay)", self.icons), "OverlayIconName": ("s", ""), "OverlayIconPixmap": ("a(iiay)", []), "AttentionIconName": ("s", ""), "AttentionIconPixmap": ("a(iiay)", []), "AttentionMovieName": ("s", ""),
                "ToolTip": ("(sa(iiay)ss)", ("", [], tip, "")), "ItemIsMenu": ("b", True), "Menu": ("o", BOARD)}

    def answer(self, path: str, face: str, name: str, values: list):
        if face == PROPS and name in ("Get", "GetAll"):
            has = self.item() if values[0] == ITEM else {"Version": ("u", 3), "TextDirection": ("s", "ltr"), "Status": ("s", "normal"), "IconThemePath": ("as", [])} if values[0] == MENU else {}
            return ("a{sv}", (has,)) if name == "GetAll" else ("v", (has[values[1]],))
        if face == ME and name == "Quit":
            self.done = True
            return "", ()
        if face == ME and name == "Version":
            return "s", (VERSION,)
        if path == AT and name in ("Activate", "SecondaryActivate", "ContextMenu", "Scroll", "ProvideXdgActivationToken"):
            if name == "Activate":                              # Desktops that don't open the menu by themselves
                self.tray.do(("big",))
            return "", ()
        if path == BOARD:
            return self.menu(name, values)
        return None

    def menu(self, name: str, values: list):
        if name == "GetLayout":
            node = self.find(values[0])
            return None if node is None else ("u(ia{sv}av)", (self.turn, self.told(node, values[1])))
        if name == "GetGroupProperties":
            return "a(ia{sv})", ([(node[0], node[1]) for at in values[0] if (node := self.find(at))],)
        if name == "GetProperty":
            return "v", (self.find(values[0])[1][values[1]],)
        if name in ("Event", "EventGroup"):
            for at, what, *_ in [values] if name == "Event" else values[0]:
                self.event(at, what)
            return ("", ()) if name == "Event" else ("ai", ([],))
        if name == "AboutToShow":
            return "b", (values[0] == 0 and self.refresh(),)
        if name == "AboutToShowGroup":
            return "aiai", ([0] if 0 in values[0] and self.refresh() else [], [])
        return None

    def event(self, at: int, what: str) -> None:
        if what == "opened" and at == 0:
            self.opened, self.tray.open = time.monotonic(), True
            self.tray.look()
        elif what == "closed" and at == 0:
            self.opened, self.tray.open = 0.0, False
        elif what == "clicked":
            key = self.keys.get(at, ())
            if key == ("bye",):
                self.done = True
            elif key:
                self.tray.do(key)

    def heard(self, name: str, values: list) -> None:
        if name == "NameOwnerChanged" and values[0] == WATCHER and values[2]:       # The panel has started again
            self.register()

    # Life ----------------------------------------------------------------------
    def register(self) -> None:
        """Doesn't wait for the answer, because the panel asks about the icon before it gives one."""
        self.hello, self.again = self.bus.send(CALL, [(1, ("o", "/StatusNotifierWatcher")), (2, ("s", WATCHER)), (3, ("s", "RegisterStatusNotifierItem")), (6, ("s", WATCHER))], "s", (self.bus.name,)), float("inf")

    def paint(self) -> None:
        """RGBA to what D-Bus wants: ARGB."""
        out = []
        for wide in WIDTHS:
            dots = bytearray(self.tray.tank.picture(wide))
            dots[0::4], dots[1::4], dots[2::4], dots[3::4] = dots[3::4], dots[0::4], dots[1::4], dots[2::4]
            out.append((wide, wide, bytes(dots)))
        self.icons = out

    def run(self) -> int:
        bus, hub = self.bus, "/org/freedesktop/DBus"
        if bus.call(BUS, hub, BUS, "RequestName", "su", ME, 4)[0] != 1:        # 4: don't wait in line. Another one is already there
            return 1
        bus.call(BUS, hub, BUS, "AddMatch", "s", f"type='signal',sender='{BUS}',member='NameOwnerChanged',arg0='{WATCHER}'")
        self.paint()
        self.register()
        self.tray.start()
        seen, tip, at = None, "", time.monotonic()
        while not self.done:
            bus.wait(0.5)
            now = time.monotonic()
            if self.hello in bus.replies and bus.replies.pop(self.hello)[0] == ERROR:       # Just after login the panel may not be ready yet
                self.again = now + 5
            if now > self.again:
                self.register()
            if now - at < 0.5:
                continue
            self.tray.tank.step(min(2.0, now - at))
            at, look = now, self.tray.tank.look(WIDTHS[0])
            if look != seen:
                seen = look
                self.paint()
                bus.signal(AT, ITEM, "NewIcon")
            if self.tray.tip() != tip:
                tip = self.tray.tip()
                bus.signal(AT, ITEM, "NewToolTip")
            if now - self.opened > 60 and self.refresh():      # An open menu would close its branches if it changed. Some desktops never say it has closed
                self.tray.open = False
                bus.signal(BOARD, MENU, "LayoutUpdated", "ui", self.turn, 0)
        return 0


def run(tray) -> int:
    shown = Shown(tray)

    def stop(*_) -> None:
        shown.done = True
    for one in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(one, stop)
    try:
        return shown.run()
    except OSError:                                             # The login is over, and the bus went with it
        return 0
    finally:
        tray.close()
        shown.bus.close()
