"""A LoRa radio running MeshCore's own "KISS modem" firmware, over USB.

https://docs.meshcore.io/kiss_modem_protocol/ and https://docs.meshcore.io/packet_format/
"""
import hashlib
import hmac
import math
import struct
from collections import deque, namedtuple

from . import aes, kiss
from .link import Link, Result, SettingsError

DATA, HARDWARE = 0x00, 0x06
SET_RADIO, SET_POWER, GET_RADIO, GET_POWER = 0x09, 0x0A, 0x0B, 0x0C
RADIO, POWER, ERROR, TX_DONE, TX_BUSY = 0x8B, 0x8C, 0xF1, 0xF8, 0x07
PRIVATE_TEXT, ACK, ADVERT, CHANNEL_TEXT, PATH = 2, 3, 4, 5, 8  # kinds of packet
PERSON, ROOM = 1, 3                                            # kinds of contact
PUBLIC_KEY = bytes.fromhex("8b3387e9c5cdea6ac9e5edbaa115cd72")  # printed in MeshCore's own documents


def channel_key(name):
    """Only channels that anyone can read: "Public", or a # channel, whose key is made from its name."""
    if name == "Public":
        return PUBLIC_KEY
    if len(name) > 1 and name.startswith("#"):
        return hashlib.sha256(name.encode()).digest()[:16]
    raise SettingsError('channel must be "Public" or start with #, such as "#winternet". A private channel can\'t be relayed.')


# `route` is the length byte and the repeaters: those passed so far, or those still to pass if not flooded.
Packet = namedtuple("Packet", "flood version kind payload route")


def parse(packet):
    """A Packet, or None if it isn't a MeshCore packet."""
    if not 3 <= len(packet) <= 255:
        return None
    route, at = packet[0] & 3, 1
    if route in (0, 3):
        at += 4  # region codes
    if at >= len(packet):
        return None
    size, hops = (packet[at] >> 6) + 1, packet[at] & 63
    start, at = at, at + 1 + size * hops
    if size == 4 or size * hops > 64 or not 0 < len(packet) - at <= 184:
        return None
    return Packet(route < 2, packet[0] >> 6, packet[0] >> 2 & 15, packet[at:], packet[start:at])


def build(kind, route, payload):
    """`route` is None for a packet to the whole network."""
    return bytes([kind << 2 | (1 if route is None else 2)]) + (route or b"\0") + payload


def seal(secret, plain):
    sealed = aes.encrypt(secret[:16], plain + bytes(-len(plain) % 16))
    return hmac.new(secret, sealed, hashlib.sha256).digest()[:2] + sealed


def unseal(secret, sealed):
    if len(sealed) < 18 or (len(sealed) - 2) % 16:
        return None
    if not hmac.compare_digest(sealed[:2], hmac.new(secret, sealed[2:], hashlib.sha256).digest()[:2]):
        return None
    return aes.decrypt(secret[:16], sealed[2:])


def lock(key, text, stamp):
    """The payload of a channel text."""
    plain = struct.pack("<IB", int(stamp) & 0xFFFFFFFF, 0) + text.encode()
    return hashlib.sha256(key).digest()[:1] + seal(key + bytes(16), plain)


def unlock(key, payload):
    """(stamp, text), or None if it isn't a text on this channel."""
    plain = unseal(key + bytes(16), payload[1:]) if payload[0] == hashlib.sha256(key).digest()[0] else None
    if not plain or plain[4] >> 2:  # not an ordinary text
        return None
    return struct.unpack("<I", plain[:4])[0], plain[5:].split(b"\0")[0].decode("utf-8", "replace")


def channel_packet(key, text, stamp):
    return build(CHANNEL_TEXT, None, lock(key, text, stamp))


def hear(link, packet):
    """A whole packet came in on this link. It goes on unchanged, still locked if it is private."""
    p = parse(packet)
    if not p or p.version:
        return
    opened = unlock(link.key, p.payload) if p.kind == CHANNEL_TEXT else None
    sender, text = "", ""
    if opened:
        sender, colon, text = opened[1].partition(": ")
        if not colon or len(sender.encode()) > 48:
            sender, text = "unknown", opened[1]
    passed = link.hub.heard_packet(link, packet, p, f"{sender}: {text}")
    if passed is not None and opened:
        link.hub.heard_text(link, sender, text, stamp=opened[0], passed=passed)


def airtime(size, s):
    """Seconds on the air for a packet of `size` bytes. From Semtech's formula."""
    sf, symbol = s["spreading"], 2 ** s["spreading"] / s["bandwidth_hz"]
    slow = 2 if symbol > 0.016 else 0
    n = math.ceil(max(8 * size - 4 * sf + 44, 0) / (4 * (sf - slow))) * s["coding"]
    return (16 + 4.25 + 8 + n) * symbol


class MeshCoreLink(Link):
    network = "meshcore"
    max_bytes = 160
    shows_time = True
    carries_packets = True
    settings = {**Link.settings, "channel": "Public", "airtime_percent": 10,
                "khz": 910525, "bandwidth_hz": 62500, "spreading": 7, "coding": 5, "power_dbm": 22}

    def __init__(self, name, settings):
        super().__init__(name, settings)
        s, half = settings, settings["bandwidth_hz"] / 2000
        if not (s["khz"] - half >= 902000 and s["khz"] + half <= 928000):
            raise SettingsError("khz must keep the radio inside 902000 to 928000. Nothing else is allowed in Canada.")
        for what, low, high in (("bandwidth_hz", 7800, 500000), ("spreading", 5, 12), ("coding", 5, 8), ("power_dbm", 0, 22),
                                ("airtime_percent", 1, 50)):
            if not low <= s[what] <= high:
                raise SettingsError(f"{what} must be {low} to {high}.")
        self.key = channel_key(s["channel"])
        self.radio = struct.pack("<IIBB", s["khz"] * 1000, s["bandwidth_hz"], s["spreading"], s["coding"])
        self.reader = kiss.Reader()
        self.most_air = max(60 * s["airtime_percent"] / 100, airtime(255, s))
        self.air, self.air_at = self.most_air, None
        self.text, self.packets = None, deque(maxlen=8)
        self._reset()

    def _reset(self):
        self.up = False
        self.reader.clear()
        self.good_radio = self.good_power = False
        self.asked = self.told = self.answered = -math.inf
        self.asking = False    # waiting to hear the radio's settings before sending
        self.on_air = None     # (packet, is a text, give up at)
        self.fine = self.hub.now if self.hub else 0  # when it last had the right settings

    def opened(self):
        self._reset()
        self.problem("waiting for the radio to answer")

    def closed(self):
        self._reset()
        self.text = None  # the hub still has it
        self.packets.clear()

    # Out

    def send(self, text, stamp):
        self.text = channel_packet(self.key, text, stamp)
        self.hub.sent_packet(self.text)
        self._next()

    def send_packet(self, packet):
        self.packets.append((self.hub.now, packet))
        self._next()
        return True

    def _next(self):
        """Before every packet the radio is asked for its settings. After a restart it is on a
        frequency that isn't allowed in Canada until it is told otherwise."""
        now = self.hub.now
        while self.packets and now - self.packets[0][0] > 10:
            self.packets.popleft()  # too late to be of use
        packet = self.text or (self.packets[0][1] if self.packets else None)
        if not packet or not self.up or self.on_air or self.asking:
            return
        if self.air >= airtime(len(packet), self.set):
            self.asking = True
            self._ask()

    def _ask(self):
        self.asked = self.hub.now
        self.good_radio = self.good_power = False
        self.write(kiss.frame(HARDWARE, [GET_RADIO]) + kiss.frame(HARDWARE, [GET_POWER]))

    def _tell(self):
        self.up = False
        if self.hub.now - self.told < 3:
            return
        self.told = self.hub.now
        self.write(kiss.frame(HARDWARE, bytes([SET_RADIO]) + self.radio) + kiss.frame(HARDWARE, [SET_POWER, self.set["power_dbm"]]))
        self._ask()

    def _transmit(self):
        self.asking = False
        is_text = self.text is not None
        packet = self.text if is_text else self.packets.popleft()[1] if self.packets else None
        if not packet:
            return
        self.text = None
        seconds = airtime(len(packet), self.set)
        self.air -= seconds
        self.on_air = packet, is_text, self.hub.now + 15 + 2 * seconds
        self.write(kiss.frame(DATA, packet))

    def _finish(self, result):
        is_text = self.on_air[1]
        self.on_air = None
        if is_text:
            self.hub.done(self, result)
        self._next()

    def tick(self):
        now = self.hub.now
        self.air = min(self.most_air, self.air + (now - (self.air_at or now)) * self.set["airtime_percent"] / 100)
        self.air_at = now
        if self.on_air and now > self.on_air[2]:
            self._finish(Result.RETRY)
        if self.up and (now - self.answered > 95 or self.asking and now - self.asked > 10):
            self.up, self.fine = False, -math.inf
        if self.up:
            self.fine = now
        elif now - self.fine > 10:
            self.asking = False
            self.problem("the radio isn't answering, or won't take its settings")
            if self.text:
                self.text = None
                self.hub.done(self, Result.RETRY)
        if now - self.asked >= (30 if self.up else 3):
            self._ask()
        self._next()

    # In

    def read(self, data):
        for f in self.reader.feed(data):
            if f[0] == DATA:
                hear(self, f[1:])
            elif f[0] == HARDWARE and len(f) > 1:
                self._answer(f[1], f[2:])

    def _answer(self, what, body):
        if what == RADIO and len(body) >= 10:
            hz = struct.unpack("<I", body[:4])[0]
            # MeshCore works with decimal numbers, so the frequency can come back a few Hz off.
            self.good_radio = abs(hz - self.set["khz"] * 1000) <= 200 and body[4:10] == self.radio[4:]
            if not self.good_radio:
                self._tell()
        elif what == POWER and body:
            self.good_power = body[0] == self.set["power_dbm"]
            if not self.good_power:
                self._tell()
            elif self.good_radio:
                self.answered = self.hub.now
                self.up = True
                self.problem("")
                if self.asking:
                    self._transmit()
        elif what == TX_DONE and self.on_air:
            self._finish(Result.SENT if body[:1] == b"\x01" else Result.RETRY)
        elif what == ERROR and body[:1] == bytes([TX_BUSY]) and self.on_air:
            self._finish(Result.RETRY)
