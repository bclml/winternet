"""Pretend radios, and a pretend clock, so that hours pass in moments."""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from winternet_hub import ham, hopcell, kiss, meshcore  # noqa: E402
from winternet_hub.hub import Hub  # noqa: E402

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


class Tnc:
    """Behaves like Direwolf's KISS port."""

    def __init__(self, to_hub):
        self.to_hub, self.reader, self.sent = to_hub, kiss.Reader(), []

    def feed(self, data):
        for f in self.reader.feed(data):
            if f[0] & 0x0F:
                continue  # not something to transmit
            self.sent.append(ham.parse(f[1:]))

    def says(self, call, text, to="WNET"):
        frame = ham.build(call, text)
        self.to_hub(kiss.frame(0, ham.address(to, 0) + frame[7:]))

    def texts(self):
        return [s[2] for s in self.sent]


KINDS = {"meshcore": (meshcore.MeshCoreLink, Modem, {"port": "x"}),
         "hopcell": (hopcell.HopCellLink, HopCell, {"port": "x"}),
         "ham": (ham.HamLink, Tnc, {"callsign": "VE7AAA"})}


class World:
    """A hub with pretend radios. World("meshcore", ("ham", {...})) makes one radio for each."""

    def __init__(self, *kinds, clock=None, **options):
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
