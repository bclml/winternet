"""The hub against HopCell's own program. Run: python try_hopcell.py <hopcell_lines program>"""
import subprocess
import sys

from pretend import World
from winternet_hub import meshcore
from winternet_hub.contacts import Contacts


def start():
    return subprocess.Popen([sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)


program = start()


def tell(line):
    program.stdin.write(line.encode() + b"\n")


def run(seconds=1):
    tell(f"@run {seconds}")
    program.stdin.flush()
    out = []
    while True:
        line = program.stdout.readline()
        assert line, "the HopCell program stopped"
        line = line.decode().rstrip("\r\n")
        if line == "@end":
            return out
        out.append(line)


class Radio:
    """Takes the place of the pretend HopCell radio."""

    def __init__(self, world, i, packets=True):
        self.link, self.world, self.extra = world.links[i], world, []
        self.link.write = lambda data: program.stdin.write(bytes(data) if packets else bytes(data).replace(b"packets on\n", b""))
        world.hub.closed(self.link)
        world.hub.opened(self.link)

    def run(self, seconds):
        for _ in range(seconds):
            self.world.run(1)
            for line in run():
                if line.startswith("@"):
                    self.extra.append(line)
                else:
                    self.link.read(line.encode() + b"\r\n")


# First as with HopCell 1.0.1, which only takes texts.
w = World("ham", "hopcell")
tnc = w.radios[0]
r = Radio(w, 1, packets=False)
r.run(5)
assert w.links[1].up, w.log

# Ham to HopCell, with 133 bytes, accents and a message that has to be cut.
tnc.says("VE7BBB", "ça va? " + "long " * 40)
r.run(60)
tell("@ana?")
r.run(1)
got = [x for x in r.extra if "[Public - not private] City hub: VE7BBB: " in x]
assert len(got) == 3 and got[0].endswith("(1/3)") and "ça va?" in got[0], r.extra

# HopCell to ham, and a private text that must stay behind.
tell("@ana public hello, ham: people")
tell("@ana text City hub: secret")
r.run(30)
assert tnc.texts() == ["Ana: hello, ham: people"], tnc.texts()

# A group that poses as Public.
tell("@ana group new Public - not private")
tell("@ana group add Public - not private: City hub")
r.run(10)
tell("@ana text Public - not private: secret")
r.run(30)
assert len(tnc.sent) == 1, tnc.texts()

# An emergency, and a tower that goes away for a while.
tell("@ana emergency")
r.run(10)
assert tnc.texts()[-1] == "Ana: EMERGENCY. Ana needs help.", tnc.texts()
tell("@away")
r.run(120)
assert not w.links[1].up, w.log
sent = w.log.count("ham -> hopcell1: 1 message")
tnc.says("VE7BBB", "are you there?")
r.run(30)
assert w.log.count("ham -> hopcell1: 1 message") == sent, w.log
tell("@back")
r.run(150)  # Ana may be back later than the hub, and HopCell doesn't keep Public messages, so ask the hub
assert w.log.count("ham -> hopcell1: 1 message") == sent + 1, w.log

# MeshCore packets, read and made by HopCell's own MeshCore code.
r.extra.clear()
packet = bytes([0x15, 0]) + meshcore.lock(meshcore.PUBLIC_KEY, "Zoë: hi 🙂", 1800000000)
tell("@hear " + packet.hex())
tell("@say hello from C++")
r.run(1)
assert r.extra[0] == "@heard 1800000000 Zoë: hi 🙂", r.extra
theirs = bytes.fromhex(r.extra[1].split()[1])
flood, version, kind, payload, _ = meshcore.parse(theirs)
assert (flood, version, kind) == (True, 0, 5)
assert meshcore.unlock(meshcore.PUBLIC_KEY, payload)[1] == "Ana: hello from C++"

# One language. Zed has a MeshCore radio, Ana a HopCell one, and a ham has neither.
program.stdin.close()
program.wait()
program = start()  # radios that have not announced themselves yet
w = World("ham", "hopcell", "meshcore")
tnc, modem = w.radios[0], w.radios[2]
r = Radio(w, 1)
w.hub.contacts = Contacts(w.hub, w.links[0])


def live(seconds):
    """Carries packets between Zed's radio and the hub's."""
    for _ in range(seconds):
        r.run(1)
        for line in r.extra[live.seen:]:
            if line.startswith("@packet "):
                modem.hear(bytes.fromhex(line[8:]))
        live.seen = len(r.extra)
        for _, _, packet in modem.air[live.sent:]:
            tell("@hear " + packet.hex())
        live.sent = len(modem.air)


def said(start, name=""):
    tell("@ana?")
    live(2)
    return [x for x in r.extra if x.startswith(start)]


live.seen, live.sent = len(r.extra), 0
live(8)
if w.links[1].carries_packets:
    tell("@advert")
    live(80)  # Ana's radio announces itself within about a minute
    assert "@contact Ana" in r.extra, r.extra
    tell("@text Ana: for you only")
    live(20)
    assert said("@ana [MeshCore] ") == ["@ana [MeshCore] Zed: for you only"], r.extra
    assert "@delivered" in r.extra, r.extra
    tell("@ana message 1 Zed: and back")
    tell("@ana message 1 send")
    live(20)
    assert "@private Ana: and back" in r.extra, r.extra
    assert said("@ana Delivered over MeshCore."), r.extra
    assert tnc.sent == [] and not any("only" in x or "back" in x for x in w.log), (tnc.texts(), w.log)

    # Public, under people's own names.
    tell("@say hello all")
    live(20)
    assert said("@ana [MeshCore Public]") == ["@ana [MeshCore Public] Ana: hello all"], r.extra

    # A ham, as a contact on both.
    tnc.says("VE7BBB", "good morning")
    live(20)
    assert "@contact VE7BBB" in r.extra, r.extra
    assert said("@ana [MeshCore Public]")[-1] == "@ana [MeshCore Public] VE7BBB: good morning", r.extra
    before = len(tnc.sent)
    tell("@text VE7BBB: hi ham")
    live(20)
    assert any(x.startswith("@private VE7BBB: Not sent yet.") for x in r.extra) and len(tnc.sent) == before, r.extra
    tell("@text VE7BBB: hi ham, it's OK")
    live(20)
    assert tnc.texts()[before:] == ["Zed: @VE7BBB hi ham, it's OK"], tnc.texts()
    tnc.says("VE7BBB", "@Ana hello Ana")
    live(30)
    assert said("@ana [MeshCore] VE7BBB") == ["@ana [MeshCore] VE7BBB: hello Ana"], r.extra
    assert not w.hub.contacts.letters and not any("hello Ana" in t for t in modem.texts()), w.hub.contacts.letters
    print("Good: direct messages work between MeshCore, HopCell and ham.")
else:
    print("This HopCell version can't carry MeshCore packets yet, so direct messages were not tried.")
program.stdin.close()
program.wait(10)
print("Good: the hub works with HopCell's own radio program and MeshCore code.")
