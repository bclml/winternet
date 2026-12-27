"""A HopCell radio over USB, driven by the same typed lines a person would use."""
import math
import os
import re

from .link import Link, Result

HEARD = re.compile(r"(\*\*\* )?\[Public - not private\] (.+?): (.*?)(?:  \(sent (\d+) minutes ago\))?$")
VOICE = re.compile(r"voice message, \d+ seconds$")
STATUS = re.compile(r"(radio|time|network key|tower) {2,}(.*)$")
CLOCK_IS_SET = "/run/systemd/timesync/synchronized"  # there once the Pi has got the right time
EARLIEST = 1767225600  # 2026-01-01. HopCell refuses earlier dates.
# A group with this name would look the same as Public on the radio's screen.
FALSE_PUBLIC = "group leave Public - not private\n"


class HopCellLink(Link):
    network = "hopcell"
    max_bytes = 133
    settings = {**Link.settings, "messages_per_minute": 10, "give_time": False, "other_hubs": []}

    def __init__(self, name, settings):
        super().__init__(name, settings)
        self._reset()

    def _reset(self):
        self.up = self.ready = False
        self.line = b""
        self.asked = self.answered = -math.inf
        self.started = False
        self.wrong = ""
        self.sending = None  # give up at

    def opened(self):
        self._reset()
        self.problem("waiting for the radio to answer")

    def closed(self):
        self._reset()

    def send(self, text, stamp):
        self.sending = self.hub.now + 60
        self.write(b"public " + text.encode() + b"\n")

    def _done(self, result):
        if self.sending:
            self.sending = None
            self.hub.done(self, result)

    def _down(self, why):
        self.up = False
        self.problem(why)
        self._done(Result.RETRY)

    def tick(self):
        now = self.hub.now
        if self.up and now - self.answered > 95:
            self.ready = self.started = False
            self._down("the radio stopped answering")
        if self.sending and now > self.sending:
            self._done(Result.SENT)  # the radio took it, and keeps trying by itself
        if now - self.asked >= (30 if self.up else 5):
            self.asked = now
            self.write(b"\n" + (b"" if self.started else FALSE_PUBLIC.encode()) + b"status\n")
            self.started = True

    def read(self, data):
        *lines, self.line = (self.line + data).split(b"\n")
        self.line = self.line[-4096:]
        for line in lines:
            self._line(line.rstrip(b"\r").decode("utf-8", "replace"))

    def _line(self, line):
        heard = HEARD.match(line)
        if heard:
            urgent, sender, text, minutes = heard.groups()
            # A voice message can't be turned into text. Before the first status, a group could pose as Public.
            if self.ready and not VOICE.match(text):
                self.hub.heard_text(self, sender, text, minutes_old=int(minutes or 0), urgent=bool(urgent))
            return
        status = STATUS.match(line)
        if status:
            self._status(*status.groups())
        elif line.startswith("HopCell radio, firmware"):  # it restarted
            self.started = self.ready = False
            self.asked = self.hub.now - 3
            self._down("the radio restarted")
        elif line.endswith(" added you to the group Public - not private."):
            self.write(FALSE_PUBLIC.encode())
        elif line.startswith("Tower lost") or line.startswith("NO TOWER"):
            self._down("no HopCell tower in range")
        elif line in ("Set the time first.", "You need a network key first.") or line.startswith("Not sent. Too many"):
            self._down(line)
        elif line == "Sent to everyone.":
            self._done(Result.SENT)
        elif line.startswith("The tower is busy.") and self.sending:
            self.sending = self.hub.now + 60
        elif line.startswith("Not sent.") or line.startswith("A message is 1 to"):
            if self.sending:
                self.hub.log(f"{self.name}: the radio said: {line}")
            self._done(Result.REFUSED)

    def _status(self, what, value):
        """The lines come in this order: radio, time, network key, tower."""
        if what == "radio":
            self.wrong = "type its label number into the radio first" if "label not confirmed" in value else ""
        elif what == "time" and value == "not set":
            if (self.set["give_time"] or os.path.exists(CLOCK_IS_SET)) and self.hub.clock() >= EARLIEST:
                self.write(f"time {int(self.hub.clock())}\n".encode())
                self.wrong = self.wrong or "giving the radio the time"
            else:
                self.wrong = self.wrong or "the radio doesn't know the time, and this Pi isn't sure of it. See MORE.md"
        elif what == "network key" and value != "saved":
            self.wrong = self.wrong or "the radio has no network key yet. Ask an admin"
        elif what == "tower":
            self.answered = self.hub.now
            self.ready = True
            if value == "NO TOWER":
                self.wrong = self.wrong or "no HopCell tower in range"
            if self.wrong:
                self._down(self.wrong)
            else:
                self.up = True
                self.problem("")
