"""The hub against HopCell's own program. Run: python try_hopcell.py <hopcell_lines program>"""
import subprocess
import sys

from pretend import World
from winternet_hub import meshcore

program = subprocess.Popen([sys.argv.pop(1)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)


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

    def __init__(self, world, i):
        self.link, self.world, self.extra = world.links[i], world, []
        self.link.write = lambda data: (program.stdin.write(bytes(data)))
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


w = World("ham", "hopcell")
tnc = w.radios[0]
r = Radio(w, 1)
r.run(5)
assert w.links[1].up, w.log

# Ham to HopCell, with 133 bytes, accents and a message that has to be cut.
tnc.says("VE7BBB", "ça va? " + "long " * 40)
r.run(60)
tell("@ana?")
r.run(1)
got = [x for x in r.extra if "[Public - not private] City hub: VE7BBB @ ham: " in x]
assert len(got) == 3 and got[0].endswith("(1/3)") and "ça va?" in got[0], r.extra

# HopCell to ham, and a private text that must stay behind.
tell("@ana public hello, ham: people")
tell("@ana text City hub: secret")
r.run(30)
assert tnc.texts() == ["Ana @ hopcell: hello, ham: people"], tnc.texts()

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
assert tnc.texts()[-1] == "Ana @ hopcell: EMERGENCY. Ana needs help.", tnc.texts()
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
packet = bytes([0x15, 0]) + meshcore.lock(meshcore.PUBLIC_KEY, "Zoë @ ham: hi 🙂", 1800000000)
tell("@hear " + packet.hex())
tell("@say hello from C++")
r.run(1)
assert r.extra[0] == "@heard 1800000000 Zoë @ ham: hi 🙂", r.extra
theirs = bytes.fromhex(r.extra[1].split()[1])
flood, version, kind, payload = meshcore.parse(theirs)
assert (flood, version, kind) == (True, 0, 5)
assert meshcore.unlock(meshcore.PUBLIC_KEY, payload)[1] == "Ana: hello from C++"
program.stdin.close()
program.wait(10)
print("Good: the hub works with HopCell's own radio program and MeshCore code.")
