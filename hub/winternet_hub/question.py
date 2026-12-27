"""Asks an unknown USB port what kind of radio it is."""
import math

from . import kiss
from .hopcell import STATUS
from .link import Link
from .meshcore import GET_RADIO, HARDWARE, RADIO


class Question(Link):
    kind = None  # "meshcore" or "hopcell", once it has answered

    def __init__(self, port):
        super().__init__("new radio", {"port": port})
        self.reader, self.text, self.asked = kiss.Reader(), b"", -math.inf

    def tick(self):
        if self.hub.now - self.asked >= 3:
            self.asked = self.hub.now
            # Neither question makes any radio transmit.
            self.write(b"\nstatus\n" + kiss.frame(HARDWARE, [GET_RADIO]) + b"\n")

    def read(self, data):
        if any(f[:2] == bytes([HARDWARE, RADIO]) for f in self.reader.feed(data)):
            self.kind = "meshcore"
        self.text = (self.text + data)[-4096:]
        for line in self.text.decode("utf-8", "replace").splitlines():
            found = STATUS.match(line)
            if found and found[1] == "radio" and "IC:" in line:
                self.kind = "hopcell"

    def problem(self, text):
        pass
