"""A HopCell radio over USB, driven by the same typed lines a person would use."""
import math
import os
import re

from .link import Link, Result
from .meshcore import ADVERT, PERSON, ROOM, channel_key, channel_packet, hear, parse

HEARD = re.compile(r"(\*\*\* )?\[Public - not private\] (.+?): (.*?)(?:  \(sent (\d+) minutes ago\))?$")
VOICE = re.compile(r"voice message, \d+ seconds$")
STATUS = re.compile(r"(radio|time|network key|tower) {2,}(.*)$")
CLOCK_IS_SET = "/run/systemd/timesync/synchronized"  # there once the Pi has got the right time
EARLIEST = 1767225600  # 2026-01-01. HopCell refuses earlier dates.
# A group with this name would look the same as Public on the radio's screen.
PACKETS_A_MINUTE = 18  # a HopCell tower drops more than 20 from one radio
FALSE_PUBLIC = "group leave Public - not private\n"


class HopCellLink(Link):
    network = "hopcell"
    max_bytes = 133
    settings = {**Link.settings, "channel": "Public", "messages_per_minute": 10, "give_time": False, "other_hubs": []}

    def __init__(self, name, settings):
        super().__init__(name, settings)
        self.key = channel_key(settings["channel"])
        self.room, self.room_at = PACKETS_A_MINUTE, 0
        self._reset()

    def _reset(self):
        self.up = self.ready = False
        self.line = b""
        self.asked = self.answered = -math.inf
        self.started = False
        self.wrong = ""
        self.sending = None  # give up at
        # Newer HopCell radios carry whole MeshCore packets. An older one only takes texts, which then
        # have this radio's name in front.
        self.carries_packets = self.shows_time = False

    def opened(self):
        self._reset()
        self.problem("waiting for the radio to answer")

    def closed(self):
        self._reset()

    def send(self, text, stamp):
        self.sending = self.hub.now + 60
        if not self.carries_packets:
            self.write(b"public " + text.encode() + b"\n")
            return
        packet = channel_packet(self.key, text, stamp)
        self.hub.sent_packet(packet)
        if not self._write_packet(packet):
            self._done(Result.RETRY)

    def send_packet(self, packet):
        p = parse(packet)
        if p.kind == ADVERT and len(p.payload) > 100 and p.payload[100] & 15 not in (PERSON, ROOM):
            return False  # repeaters are of no use here
        if not p.flood and p.route[0] & 63:
            return False  # it has further to go on the other side
        return self._write_packet(packet)

    def _write_packet(self, packet):
        self.room = min(PACKETS_A_MINUTE, self.room + (self.hub.now - self.room_at) * PACKETS_A_MINUTE / 60)
        self.room_at = self.hub.now
        if self.room < 1:
            return False
        self.room -= 1
        self.write(b"packet " + packet.hex().encode() + b"\n")
        return True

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
            self.write(b"\n" + (b"" if self.started else FALSE_PUBLIC.encode()) + b"packets on\nstatus\n")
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
        if line.startswith("packet "):
            try:
                hear(self, bytes.fromhex(line[7:]))
            except ValueError:
                pass  # cut short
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
        elif line == "Packets are on.":
            self.carries_packets = self.shows_time = True
        elif line == "Packet not sent.":
            self._down("no HopCell tower in range")
        elif line in ("Sent to everyone.", "Packet sent."):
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
