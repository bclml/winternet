"""The ham program. The MeshCore app connects to it as if it were a MeshCore radio, and it sends and
receives over ham radio instead. Use: python3 -m winternet_hub.station <call sign>
"""
import argparse
import hashlib
import ipaddress
import json
import os
import re
import signal
import socket
import struct
import sys
import time
from collections import deque

from . import VERSION, onair, ports
from .contacts import ham_key
from .ham import HamLink
from .hub import COPY, clean, shorten
from .link import Link, SettingsError
from .meshcore import PUBLIC_KEY

MOST_CONTACTS = 200
ASK_AGAIN = 6 * 3600
WAIT = 30  # seconds before sending again
TRIES = 3
OK, ERROR = b"\0", b"\1"
UNSUPPORTED, NOT_FOUND, WRONG = b"\1\1", b"\1\2", b"\1\6"


def is_person(id):
    """The start of a MeshCore key. Anything else is a call sign, which has capital letters."""
    return re.fullmatch("[0-9a-f]{6}", id) is not None


class App(Link):
    """The MeshCore app, over the local network. The messages are those of MeshCore's own companion
    radio: https://docs.meshcore.io/companion_protocol/"""

    def __init__(self, station):
        super().__init__("app", {})
        self.hub, self.data, self.version = station, b"", 0

    def read(self, data):
        self.data += data
        while len(self.data) >= 3:
            size = struct.unpack("<H", self.data[1:3])[0]
            if self.data[:1] != b"<" or size > 512:
                self.data = self.data[1:]
                continue
            if len(self.data) < 3 + size:
                return
            frame, self.data = self.data[3:3 + size], self.data[3 + size:]
            if frame:
                try:
                    self._asked(frame[0], frame[1:])
                except (struct.error, IndexError):
                    self.say(WRONG)  # too short

    def say(self, frame):
        self.write(b">" + struct.pack("<H", len(frame)) + frame)

    def problem(self, text):
        pass

    def contact(self, code, c):
        return (bytes([code]) + c["key"] + bytes([1, c["flags"], 0xFF]) + bytes(64)
                + shorten(c["name"], 31).encode().ljust(32, b"\0") + struct.pack("<IiiI", c["heard"], 0, 0, c["heard"]))

    def message(self, m):
        from_key, stamp, text = m
        start = b"" if self.version < 3 else b"\0\0\0"
        code = (7 if from_key else 8) + (9 if self.version >= 3 else 0)
        return bytes([code]) + start + (from_key[:6] if from_key else b"\0") + b"\xff\0" + struct.pack("<I", stamp) + text.encode()

    def _asked(self, what, body):
        s = self.hub
        if what == 22:  # what are you?
            self.version = body[0]
            self.say(bytes([13, 10, MOST_CONTACTS // 2, 1]) + bytes(4) + b"Winternet".ljust(12, b"\0")
                     + b"Ham radio".ljust(40, b"\0") + VERSION.encode().ljust(20, b"\0") + b"\0\0")
        elif what == 1:  # hello
            self.say(b"\5\1\0\0" + ham_key(s.call).public + bytes(8) + bytes(4) + struct.pack("<IIBB", 910525, 62500, 7, 5) + s.call.encode())
        elif what == 4:
            since = struct.unpack("<I", body[:4])[0] if len(body) >= 4 else 0
            self.say(b"\2" + struct.pack("<I", len(s.contacts)))
            for c in s.contacts.values():
                if c["heard"] > since:
                    self.say(self.contact(3, c))
            self.say(b"\4" + struct.pack("<I", max([c["heard"] for c in s.contacts.values()], default=0)))
        elif what == 30:
            c = s.contact(body[:32])
            self.say(self.contact(3, c) if c else NOT_FOUND)
        elif what == 2:  # a private text
            stamp, c = struct.unpack("<I", body[2:6])[0], s.contact(body[6:12])
            text = clean(body[12:].decode("utf-8", "replace"))
            if body[0] or not c or not text:
                self.say(UNSUPPORTED if c else NOT_FOUND)
            elif len(text.encode()) > 160 or not s.ham.up:
                self.say(WRONG if s.ham.up else b"\1\4")
            else:
                self.say(b"\6\1" + s.write_to(c, text, stamp) + struct.pack("<I", 1000 * WAIT * (TRIES + 1)))
        elif what == 3:  # a text on a channel
            text = clean(body[6:].decode("utf-8", "replace"))
            struct.unpack("<I", body[2:6])
            if body[0] or not text or not s.ham.up:
                self.say(UNSUPPORTED if s.ham.up else b"\1\4")
            elif body[1]:
                self.say(NOT_FOUND)
            elif len(text.encode()) > 200:
                self.say(WRONG)
            else:
                s.ham.send(onair.to_everyone(text), 0)
                self.say(OK)
        elif what == 5:
            self.say(b"\x09" + struct.pack("<I", int(s.clock())))
        elif what == 10:
            self.say(self.message(s.inbox.popleft()) if s.inbox else b"\x0a")
        elif what == 7:  # announce yourself. Asking who is there does that too
            s.ask()
            self.say(OK)
        elif what == 9:  # a favourite, for example
            c = s.contact(body[:32])
            if c:
                c["flags"] = body[33]
                s.changed = True
            self.say(OK if c else NOT_FOUND)
        elif what == 15:
            self.say(OK if s.forget(body[:32]) else NOT_FOUND)
        elif what in (6, 13):  # the time, and a contact's route: nothing to do
            self.say(OK)
        elif what == 20:
            self.say(b"\x0c" + bytes(10))
        elif what == 31:
            self.say(b"\x12\0" + b"Public".ljust(32, b"\0") + PUBLIC_KEY if not body[0] else NOT_FOUND)
        elif what == 40:
            self.say(b"\x15")
        elif what == 59:
            self.say(b"\x19\0\0")
        elif what == 60:
            self.say(b"\x1a")
        elif what == 64:
            self.say(b"\x1c")
        else:  # among others: private channels, which ham radio may not carry
            self.say(UNSUPPORTED)


class Station:
    """Takes the hub's place for the ham link, and keeps the contacts."""

    def __init__(self, ham, log=print, now=time.monotonic, clock=time.time, path=None):
        self.ham, self.links, self.log, self.path = ham, [ham], log, path
        self.call, self._now, self.now, self.clock = ham.callsign, now, now(), clock
        ham.hub = self
        self.app = None
        self.contacts = {}               # id or call sign: {"key", "name", "heard", "flags"}
        self.inbox = deque(maxlen=256)   # (key or None if public, when, text), until the app takes them
        self.hubs = set()
        self.flying = {}                 # number: what was sent and isn't confirmed
        self.seen = {}
        self.next_ask, self.asked, self.changed, self.saved = 0, 0, False, 0
        self._load()

    # Contacts

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                for id, c in json.load(f).items():
                    self._add(id, str(c["name"]), int(c["heard"]), int(c["flags"]) & 255)
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            self.contacts = {}

    def save(self):
        if not self.path or not self.changed:
            return
        self.changed, self.saved = False, self.now
        try:
            with open(self.path + ".new", "w", encoding="utf-8") as f:
                json.dump({id: {k: c[k] for k in ("name", "heard", "flags")} for id, c in self.contacts.items()}, f)
            os.replace(self.path + ".new", self.path)
        except OSError as e:
            self.log(f"contacts can't be saved: {e.strerror}")

    def _add(self, id, name, heard, flags=0):
        if is_person(id):
            key = bytes.fromhex(id) + hashlib.sha256(b"winternet person: " + id.encode()).digest()[:29]
        else:
            key = ham_key(id).public
        self.contacts[id] = {"key": key, "name": name, "heard": heard, "flags": flags, "id": id}
        return self.contacts[id]

    def met(self, id, name):
        if id == self.call or id in self.hubs:
            return None
        old, stamp = self.contacts.get(id), int(self.clock())
        if old and old["name"] == name:
            return old
        if not old and len(self.contacts) >= MOST_CONTACTS:
            gone = min((c for c in self.contacts.values() if not c["flags"] & 1), key=lambda c: c["heard"], default=None)
            if not gone:
                return None
            del self.contacts[gone["id"]]
        c = self._add(id, name, stamp, old["flags"] if old else 0)
        self.changed = True
        if self.app:
            self.app.say(self.app.contact(0x8A, c) if not old else b"\x80" + c["key"])
        return c

    def contact(self, start):
        return next((c for c in self.contacts.values() if len(start) >= 6 and c["key"].startswith(start)), None)

    def forget(self, key):
        c = self.contact(key)
        if c:
            del self.contacts[c["id"]]
            self.changed = True
        return bool(c)

    # Out

    def write_to(self, c, text, stamp):
        """Sends a private text, and returns what the app will be told when it arrives."""
        id = c["id"]
        n = onair.number(self.call, id, stamp, text)
        code = bytes.fromhex(n) * 2
        if n not in self.flying:
            to = f"@[{onair.plain_name(c['name'])} {id}]" if is_person(id) else f"@{id}"
            self.flying[n] = {"frame": f"{to} {text} {{{n}", "tries": 0, "due": self.now, "code": code, "since": self.now}
        self._post()
        return code

    def _post(self):
        for n, f in list(self.flying.items()):
            if self.now < f["due"] or not self.ham.up:
                continue
            if f["tries"] == TRIES:
                del self.flying[n]
                continue
            f["tries"], f["due"] = f["tries"] + 1, self.now + WAIT
            self.ham.send(f["frame"], 0)

    def ask(self):
        self.next_ask, self.asked = self.now, 0

    def tick(self):
        self.now = self._now()
        if self.ham.up and self.now >= self.next_ask:
            self.asked += 1
            self.next_ask = self.now + (90 if self.asked < 3 else ASK_AGAIN)
            self.ham.send(onair.ASK, 0)
        self._post()
        if len(self.seen) > 2000:
            self.seen = {k: t for k, t in self.seen.items() if t > self.now}
        if self.changed and self.now - self.saved > 60:
            self.save()

    def done(self, link, result):
        pass

    # In

    def _new(self, key, seconds):
        new = self.seen.get(key, 0) <= self.now
        self.seen[key] = self.now + seconds
        return new

    def _deliver(self, c, text):
        self.inbox.append((c and c["key"], int(self.clock()), shorten(text, 160 if c else 200)))
        if self.app:
            self.app.say(b"\x83")

    def heard_text(self, link, call, text):
        text = clean(text)
        answer, person, ham = (r.fullmatch(text) for r in (onair.ANSWER, onair.FROM_PERSON, onair.TO_HAM))
        if answer:
            f = self.flying.get(answer["number"]) if answer["call"] == self.call else None
            if f:
                del self.flying[answer["number"]]
                if self.app and answer["what"] == "ack":
                    self.app.say(b"\x82" + f["code"] + struct.pack("<I", int(1000 * (self.now - f["since"]))))
        elif text.startswith(onair.PEOPLE):
            self._is_hub(call)
            self.next_ask, self.asked = self.now + ASK_AGAIN, 3
            for id, name in onair.read_people(text):
                self.met(name if id == "ham" else id, name)
        elif person:
            self._is_hub(call)
            if person["call"] == self.call and person["text"]:
                self._private(call, person["id"], person["name"], person)
        elif ham:
            if ham["call"] == self.call and ham["text"]:
                self._private(call, call, call, ham)
        elif text == onair.ASK:
            self.met(call, call)
        elif text and text[0] not in "!?@[":
            said = text.removeprefix("~")
            copy = call in self.hubs and COPY.fullmatch(said)
            if not copy:
                self.met(call, call)
                said = f"{call}: {said}"
            if self._new(said, 60):
                self._deliver(None, said)

    def _is_hub(self, call):
        self.hubs.add(call)
        if call in self.contacts:
            self.forget(self.contacts[call]["key"])

    def _private(self, call, id, name, m):
        c = self.met(id, name)
        if not c:
            return  # not confirmed, so the sender is told that it failed
        if m["number"]:
            self.ham.send(f"!{call} ack{m['number']}", 0)
        if self._new((id, m["number"], m["text"]), 3600 if m["number"] else 60):
            self._deliver(c, m["text"])

    # Called by whatever opens the ports

    def opened(self, link):
        link.opened()

    def closed(self, link):
        link.closed()
        if link is self.app:
            self.app = None
            self.log("The app has left")


class Door:
    """Lets the app in. Only from this computer or the local network, and one at a time."""

    def __init__(self, address, port):
        self.server = socket.create_server((address, port))
        self.server.setblocking(False)

    def look(self, station, open_ports):
        for p in [p for p in open_ports if p.fd is None and isinstance(p.link, App)]:
            open_ports.remove(p)
        try:
            sock, (address, _) = self.server.accept()
        except OSError:
            return
        if not ipaddress.ip_address(address).is_private:
            sock.close()
            return
        for p in [p for p in open_ports if isinstance(p.link, App)]:
            p.close(station, OSError(0, "another app has connected"))
            open_ports.remove(p)
        sock.setblocking(False)
        port = ports.Port(App(station))
        port.sock, port.fd = sock, sock.fileno()
        open_ports.append(port)
        station.app = port.link
        station.log("The app is connected")


def say(text):
    print(text, flush=True)


def main(args):
    p = argparse.ArgumentParser(prog="ham.py", description="Lets the MeshCore app use your ham radio, through Direwolf.")
    p.add_argument("callsign", help="your own call sign, such as VE7 and your letters")
    p.add_argument("--port", type=int, default=5000, help="where the app connects (normally 5000)")
    p.add_argument("--listen", default="0.0.0.0", help="127.0.0.1 lets in only apps on this computer")
    p.add_argument("--direwolf", type=int, default=8001, help="Direwolf's KISSPORT (normally 8001)")
    p.add_argument("--contacts", help="the file that keeps the contacts")
    a = p.parse_args(args)
    try:
        ham = HamLink("ham radio", {**HamLink.settings, "callsign": a.callsign, "tcp_port": a.direwolf})
        if ham.off():
            raise SettingsError(ham.off())
        door = Door(a.listen, a.port)
    except (SettingsError, OSError, OverflowError) as e:
        say(f"Can't start: {e}")
        return 78 if isinstance(e, SettingsError) else 1
    folder = os.environ.get("STATE_DIRECTORY") or os.path.expanduser("~")
    station = Station(ham, say, path=a.contacts or os.path.join(folder, ".winternet-ham.json"))
    say(f"Winternet ham {VERSION}, for {ham.callsign}. In the MeshCore app, connect to this computer's address, port {a.port}.")
    running = [True]
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: running.clear())
    ports.run(station, lambda: running, door)
    station.save()
    say("Stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
