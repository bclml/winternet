"""Ham radio, through a KISS modem such as Direwolf. AX.25 "UI" frames, readable by anyone."""
import ipaddress
import re

from . import kiss
from .link import Link, Result, SettingsError

TO = "WNET"  # who the packets are addressed to. Other packets on the channel are not for the hub.


def address(callsign, last):
    name, _, number = callsign.partition("-")
    return bytes(ord(c) << 1 for c in name.ljust(6)) + bytes([0x60 | int(number or 0) << 1 | last])


def build(sender, text):
    return address(TO, 0)[:6] + b"\xe0" + address(sender, 1) + b"\x03\xf0" + text.encode()


def parse(packet):
    """(from, to, text), or None if it isn't a readable text packet."""
    names, at = [], 0
    while True:
        a = packet[at:at + 7]
        if len(a) < 7 or len(names) == 10:
            return None
        number = a[6] >> 1 & 15
        names.append("".join(chr(c >> 1) for c in a[:6]).rstrip() + (f"-{number}" if number else ""))
        at += 7
        if a[6] & 1:
            break
    if len(names) < 2 or len(packet) < at + 2 or packet[at] & 0xEF != 0x03 or packet[at + 1] != 0xF0:
        return None
    if not re.fullmatch(r"[A-Z0-9]{3,6}(-\d+)?", names[1]):
        return None
    return names[1], names[0], packet[at + 2:].decode("utf-8", "replace")


class HamLink(Link):
    network = "ham"
    max_bytes = 256
    joins_hubs = True
    settings = {**Link.settings, "messages_per_minute": 4, "callsign": "", "speed": 9600,
                "address": "127.0.0.1", "tcp_port": 8001, "other_hubs": []}

    def __init__(self, name, settings):
        super().__init__(name, settings)
        call = self.callsign = settings["callsign"].strip().upper()
        good = re.fullmatch(r"(?=.*\d)(?=.*[A-Z])[A-Z0-9]{3,6}(-(\d|1[0-5]))?", call)
        if call and (not good or call.startswith(("N0CALL", "NOCALL"))):
            raise SettingsError(f'"{call}" is not a call sign. Use your own, such as VE7 and your letters, with -0 to -15 after it if you like.')
        self.callsign = call.removesuffix("-0")
        self.other_hubs = tuple(c.strip().upper().removesuffix("-0") for c in self.other_hubs)
        try:
            near = ipaddress.ip_address(settings["address"]).is_private
        except ValueError:
            near = False
        if not near:
            raise SettingsError("address must be this Pi (127.0.0.1) or a number on your own network. The hub never uses the internet.")
        if not 1 <= settings["tcp_port"] <= 65535:
            raise SettingsError("tcp_port must be 1 to 65535.")
        self.reader = kiss.Reader()

    def off(self):
        return "" if self.callsign else "no callsign is set"

    def address(self):
        if self.set["port"]:
            return "serial", self.set["port"], self.set["speed"]
        return "tcp", self.set["address"], self.set["tcp_port"]

    def opened(self):
        self.reader.clear()
        self.up = True
        self.problem("")

    def read(self, data):
        for f in self.reader.feed(data):
            p = parse(f[1:]) if f[0] & 0x0F == 0 else None
            if p and p[1] == TO and p[0] != self.callsign:
                self.hub.heard_text(self, p[0], p[2])

    def send(self, text, stamp):
        self.write(kiss.frame(0, build(self.callsign, text)))
        self.hub.done(self, Result.SENT)  # a KISS modem doesn't say when it has sent something
