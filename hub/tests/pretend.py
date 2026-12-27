"""Pretend radios, and a pretend clock, so that hours pass in moments."""
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from winternet_hub import curve, ham, hopcell, kiss, meshcore  # noqa: E402
from winternet_hub.contacts import Contacts  # noqa: E402
from winternet_hub.hub import Hub  # noqa: E402
from winternet_hub.station import App, Station  # noqa: E402

START = 1800000000


class Clock:
    def __init__(self):
        self.t = 0.0


class Modem:
    """Behaves like MeshCore's KISS modem firmware, from its source code. `air` is what it transmitted."""

    def __init__(self, to_hub):
        self.to_hub, self.reader = to_hub, kiss.Reader()
        self.air, self.deaf, self.fail, self.auto = [], False, 0, True
        self.nearby = []  # other modems that hear this one
        self.restart()

    def restart(self):
        self.radio, self.power = struct.pack("<IIBB", 869618000, 62500, 8, 8), 22  # MeshCore's own default

    def hw(self, *body):
        self.to_hub(kiss.frame(6, bytes(body)))

    def feed(self, data):
        for f in self.reader.feed(data):
            if self.deaf:
                continue
            if f[0] == 0:
                assert len(f) <= 256
                self.air.append((self.radio, self.power, f[1:]))
                if self.fail:
                    self.fail -= 1
                    self.hw(0xF8, 0)
                    continue
                if self.auto:
                    self.hw(0xF8, 1)
                for other in self.nearby:
                    other.hear(f[1:])
            elif f[0] != 6 or len(f) < 2:
                continue  # the real one ignores these too
            elif f[1] == 0x09:
                self.radio = f[2:12]
                self.hw(0xF0)
            elif f[1] == 0x0A:
                self.power = f[2]
                self.hw(0xF0)
            elif f[1] == 0x0B:
                self.hw(0x8B, *self.radio)
            elif f[1] == 0x0C:
                self.hw(0x8C, self.power)

    def hear(self, packet):
        self.to_hub(kiss.frame(0, packet))
        self.hw(0xF9, 40, 0xA6)

    def says(self, text, stamp=START, channel="Public"):
        self.hear(bytes([0x15, 0]) + meshcore.lock(meshcore.channel_key(channel), text, stamp))

    def texts(self, channel="Public"):
        out = []
        for _, _, p in self.air:
            got = meshcore.unlock(meshcore.channel_key(channel), meshcore.parse(p)[3])
            out += [got[1]] if got else []
        return out


class HopCell:
    """Prints what a HopCell radio prints. Checked against the real program in try_hopcell.py."""

    def __init__(self, to_hub):
        self.to_hub, self.buffer = to_hub, b""
        self.sent, self.commands = [], []
        self.packets = None  # what it was given, if this version carries packets
        self.label = self.time = self.key = self.tower = self.answers = True

    def print(self, line):
        self.to_hub(line.encode() + b"\r\n")

    def feed(self, data):
        *lines, self.buffer = (self.buffer + data).split(b"\n")
        for line in lines:
            if line.strip():
                self.command(line.decode("utf-8", "replace").strip())

    def command(self, line):
        self.commands.append(line)
        word, _, rest = line.partition(" ")
        if word == "status":
            self.print("radio        FGH100M-H, IC: 10224A-026FGH100MH" + ("" if self.label else " (label not confirmed, radio off)"))
            self.print("time         " + (str(START) if self.time else "not set"))
            self.print("name         City hub")
            self.print("network      00112233445566778899aabbccddeeff")
            self.print("network key  " + ("saved" if self.key else "none yet"))
            self.print("unconfirmed  0 messages")
            self.print("tower        " + ("Hill" if self.tower else "NO TOWER"))
        elif word == "time":
            self.time = True
            self.print("Time set.")
        elif word == "group":
            self.print("Nobody by that name. Type: people")
        elif word == "packets" and self.packets is not None:
            self.print("Packets are on.")
        elif word == "packet" and self.packets is not None:
            if self.tower:
                self.packets.append(bytes.fromhex(rest))
            self.print("Packet sent." if self.tower else "Packet not sent.")
        elif word == "public":
            assert 1 <= len(rest.encode()) <= 133, rest
            if not self.tower:
                self.print("NO TOWER. Public messages are not kept, so it was not sent.")
                return
            self.sent.append(rest)
            if self.answers:
                self.print("Sent to everyone.")
        else:
            self.print(f"Unknown command: {word}. Try: id, status, time, label")

    def says(self, name, text):
        self.print(f"[Public - not private] {name}: {text}")


class NewHopCell(HopCell):
    """A version that carries whole MeshCore packets."""

    def __init__(self, to_hub):
        super().__init__(to_hub)
        self.packets = []

    def hear(self, packet):
        self.print("packet " + packet.hex())


class Person:
    """Someone with an ordinary MeshCore radio. `hear` hands a packet to the hub's radio."""

    def __init__(self, name, hear, seed=None):
        self.name, self.hear, self.key, self.stamp = name, hear, curve.Key((seed or name.encode()).ljust(32, b"-")), START

    def announce(self, name=None, spoil=False):
        self.stamp += 1
        about = b"\x81" + (name or self.name).encode()
        start = self.key.public + struct.pack("<I", self.stamp)
        sign = self.key.sign(start + about)
        self.hear(meshcore.build(meshcore.ADVERT, None, start + (bytes(64) if spoil else sign) + about))

    def writes(self, to, text, stamp=None, attempt=0, route=None):
        """Returns what confirms it."""
        self.stamp += 1
        plain = struct.pack("<IB", stamp or self.stamp, attempt) + text.encode()
        self.send(meshcore.PRIVATE_TEXT, to, plain, route)
        return hashlib.sha256(plain + self.key.public).digest()[:4]

    def send(self, kind, to, plain, route=None):
        self.hear(meshcore.build(kind, route, to[:1] + self.key.public[:1] + meshcore.seal(self.key.shared(to), plain)))

    def opened(self, packets, by):
        """What this person can unlock from `by`: (kind, contents, route)."""
        out = []
        for p in map(meshcore.parse, packets):
            if p.kind in (meshcore.PRIVATE_TEXT, meshcore.PATH) and p.payload[:2] == self.key.public[:1] + by[:1]:
                plain = meshcore.unseal(self.key.shared(by), p.payload[2:])
                out += [(p.kind, plain, None if p.flood else p.route)] if plain else []
        return out

    def letters(self, packets, by):
        return [plain[5:].rstrip(b"\0").decode() for kind, plain, _ in self.opened(packets, by) if kind == meshcore.PRIVATE_TEXT]

    def confirms(self, plain, by):
        text = plain[5:].split(b"\0")[0]
        self.hear(meshcore.build(meshcore.ACK, None, hashlib.sha256(plain[:5 + len(text)] + by).digest()[:4]))


class Tnc:
    """Behaves like Direwolf's KISS port."""

    def __init__(self, to_hub):
        self.to_hub, self.reader, self.sent = to_hub, kiss.Reader(), []
        self.nearby, self.lose = [], 0  # others who hear this one, and how many packets get lost

    def feed(self, data):
        for f in self.reader.feed(data):
            if f[0] & 0x0F:
                continue  # not something to transmit
            assert len(f) <= 1 + 16 + 256
            self.sent.append(ham.parse(f[1:]))
            if self.lose:
                self.lose -= 1
                continue
            for other in self.nearby:
                other.to_hub(kiss.frame(0, f[1:]))

    def says(self, call, text, to="WNET"):
        frame = ham.build(call, text)
        self.to_hub(kiss.frame(0, ham.address(to, 0) + frame[7:]))

    def texts(self):
        return [s[2] for s in self.sent]


class Shack:
    """A ham with the ham program and the MeshCore app."""

    def __init__(self, call, clock, path=None):
        self.link = ham.HamLink("ham", {**ham.HamLink.settings, "callsign": call})
        self.log, self.frames = [], []
        self.station = Station(self.link, self.log.append, lambda: clock.t, lambda: START + clock.t, path)
        self.tnc = Tnc(self.link.read)
        self.link.write = lambda data: self.tnc.feed(bytes(data))
        self.station.opened(self.link)
        self.station.app = self.app = App(self.station)
        self.app.write = lambda data: self.frames.append(bytes(data)[3:])
        self.ask(b"\x16\x03")

    def ask(self, frame):
        """What the program answers the app."""
        before = len(self.frames)
        self.app.read(b"<" + struct.pack("<H", len(frame)) + frame)
        return self.frames[before:]

    def names(self):
        return sorted(f[100:132].rstrip(b"\0").decode() for f in self.ask(b"\4") if f[0] == 3)

    def key(self, name):
        return next(f[1:33] for f in self.ask(b"\4") if f[0] == 3 and f[100:132].rstrip(b"\0").decode() == name)

    def write(self, name, text, stamp=START, attempt=0):
        """Returns the code that the app waits for."""
        sent = self.ask(b"\2\0" + bytes([attempt]) + struct.pack("<I", stamp) + self.key(name)[:6] + text.encode())[-1]
        assert sent[0] == 6, sent
        return sent[2:6]

    def confirmed(self):
        return [f[1:5] for f in self.frames if f[0] == 0x82]

    def inbox(self):
        """[(who, or "" for the public channel, text)]"""
        who = {f[1:7]: f[100:132].rstrip(b"\0").decode() for f in self.ask(b"\4") if f[0] == 3}
        out = []
        while (f := self.ask(b"\x0a")[-1])[0] != 10:
            out.append((who[f[4:10]], f[16:].decode()) if f[0] == 16 else ("", f[11:].decode()))
        return out


KINDS = {"meshcore": (meshcore.MeshCoreLink, Modem, {"port": "x"}),
         "hopcell": (hopcell.HopCellLink, HopCell, {"port": "x"}),
         "new hopcell": (hopcell.HopCellLink, NewHopCell, {"port": "x"}),
         "ham": (ham.HamLink, Tnc, {"callsign": "VE7AAA"})}


class World:
    """A hub with pretend radios. World("meshcore", ("ham", {...})) makes one radio for each."""

    def __init__(self, *kinds, clock=None, contacts=None, **options):
        self.clock, self.log, self.links, self.radios = clock or Clock(), [], [], []
        self.plugged = {}
        for i, k in enumerate(kinds):
            kind, given = k if isinstance(k, tuple) else (k, {})
            make, radio, base = KINDS[kind]
            link = make(f"{kind}{i}", {**make.settings, **base, **given})
            r = radio(lambda data, link=link: self.plugged[link] and link.read(data))
            self.links.append(link)
            self.radios.append(r)
            self.plugged[link] = False
            link.write = lambda data, link=link, r=r: self.plugged[link] and r.feed(bytes(data))
        self.hub = Hub(self.links, log=self.log.append, now=lambda: self.clock.t, clock=lambda: START + self.clock.t,
                       **{"chance": lambda: 0.5, **options})
        radio = next((link for link in self.links if link.network == "ham"), None)
        self.hub.contacts = Contacts(self.hub, radio, contacts) if radio else None
        for i in range(len(self.links)):
            self.plug(i)
        self.run(6)

    def plug(self, i):
        self.plugged[self.links[i]] = True
        self.hub.opened(self.links[i])

    def unplug(self, i):
        self.plugged[self.links[i]] = False
        self.hub.closed(self.links[i])

    def run(self, seconds, step=0.25):
        end = self.clock.t + seconds
        while self.clock.t < end:
            self.clock.t += step
            self.hub.tick()
