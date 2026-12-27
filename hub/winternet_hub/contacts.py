"""Makes each ham a MeshCore contact, so that anyone can message them directly, and they can answer.

Ham radio may not carry locked messages, so the hub unlocks these. The person is told so before
their first one goes out. A ham's key is made from the call sign alone, so every hub shows the same
contact. It protects nothing, and isn't meant to: anyone can hear ham radio.
"""
import hashlib
import json
import os
import re
import struct
from dataclasses import dataclass, field

from . import curve
from .hub import COPY, KEEP, REPEAT, Text, clean, cut, shorten
from .meshcore import ACK, ADVERT, PATH, PRIVATE_TEXT, build, parse, seal, unseal

WARNING = "Not sent yet. Ham radio is public, so anyone can hear what you write to me. If that's OK, send it again."
AGAIN = 12 * 3600      # how often each ham is announced, if heard
EARLIEST = 1767225600  # before 2026 the Pi's clock is wrong
MOST_PEOPLE, MOST_HAMS = 500, 200
CALL = r"[A-Z0-9]{3,6}(?:-\d{1,2})?"
TO_A_HAM = re.compile(rf"(?:.+?: )?@(?=\S*\d)(?=\S*[A-Z]){CALL}(?: .*)?")


@dataclass(eq=False)
class Letter:
    """A private text from a ham to a person, until they confirm it."""
    call: str
    to: bytes
    text: str
    due: float
    warning: bool = False
    stamp: int = 0
    tries: int = 0
    acks: set = field(default_factory=set)
    watching: bool = False  # another hub sent the same one


class Contacts:
    def __init__(self, hub, ham, path=None):
        self.hub, self.ham, self.path = hub, ham, path
        self.people = {}    # public key: {"name", "stamp", "route", "agreed"}
        self.hams = {}      # call sign: when it was last announced
        self.keys, self.secrets = {}, {}
        self.letters, self.last_stamp = [], 0
        self.changed, self.saved = False, 0
        self._load()

    # Kept through a restart: who is who, so that messages can still be unlocked

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.people = {bytes.fromhex(k): {"name": str(p["name"]), "stamp": int(p["stamp"]), "agreed": bool(p["agreed"]),
                                              "route": bytes.fromhex(p["route"]) if p["route"] else None}
                           for k, p in data["people"].items()}
            self.hams = {str(k): float(v) for k, v in data["hams"].items()}
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            self.people, self.hams = {}, {}

    def save(self):
        if not self.path or not self.changed:
            return
        self.changed, self.saved = False, self.hub.now
        people = {k.hex(): {**p, "route": p["route"].hex() if p["route"] else ""} for k, p in self.people.items()}
        try:
            with open(self.path + ".new", "w", encoding="utf-8") as f:
                json.dump({"people": people, "hams": self.hams}, f)
            os.replace(self.path + ".new", self.path)
        except OSError as e:
            self.hub.log(f"contacts can't be saved: {e.strerror}")

    # From ham radio

    def from_ham(self, call, text):
        """True if this text was for one person, so it must not be relayed to everyone."""
        if TO_A_HAM.fullmatch(text):
            return True  # from another hub, or between hams
        if call in self.ham.other_hubs or not text.startswith("@") and COPY.fullmatch(text):
            return False
        if call not in self.hams and len(self.hams) < MOST_HAMS:
            self.hams[call] = 0
            self.changed = True
        to = self._person(text)
        if not to or call not in self.hams:
            return False
        key, words = to
        if words and self.hub._new(("ham", call, text), REPEAT) and not self.hub._too_many(("ham", call)):
            for part in cut(words, 150):
                self._write(call, key, part)
        return True

    def _person(self, text):
        """(key, the rest) for "@Ana hello" or "@[Ana] hello", if there is exactly one Ana."""
        if not text.startswith("@"):
            return None
        found = []
        for key, p in self.people.items():
            for start in (f"@[{p['name']}]", f"@{p['name']}"):
                rest = text[len(start):]
                if text[:len(start)].casefold() == start.casefold() and (not rest or rest[0] in " :,"):
                    found.append((len(p["name"]), key, rest.lstrip(" :,")))
                    break
        longest = [f for f in found if f[0] == max(found)[0]]
        return longest[0][1:] if len(longest) == 1 else None

    def _write(self, call, to, text, warning=False):
        # Another hub may be about to send the same one. Whichever is first, the other then only watches.
        self.letters.append(Letter(call, to, text, self.hub.now + 1 + 4 * self.hub.chance(), warning))

    # Out

    def tick(self):
        now = self.hub.now
        if self.changed and now - self.saved > 60:
            self.save()
        if not self.hub.packet_links():
            return
        today = self.hub.clock()
        for call, last in self.hams.items():
            if today >= EARLIEST and self.ham.up and not 0 <= today - last < AGAIN:
                self.hams[call], self.changed = today, True
                self._announce(call, int(today))
                break  # one at a time
        for letter in list(self.letters):
            if now < letter.due:
                continue
            if letter.watching or letter.tries == 4:
                self.letters.remove(letter)
                if not letter.watching and not letter.warning:
                    name = self.people.get(letter.to, {"name": "they"})["name"]
                    self._to_ham("Hub", letter.call, f"{name} didn't confirm: {letter.text}")
                continue
            self._post(letter)

    def _announce(self, call, stamp):
        key = self._key(call)
        about = b"\x81" + call.encode()  # a person, with a name
        start = key.public + struct.pack("<I", stamp)
        self.hub.send_packet(build(ADVERT, None, start + key.sign(start + about) + about))

    def _post(self, letter):
        person = self.people.get(letter.to)
        secret = person and self._secret(letter.call, letter.to)
        if not secret:
            self.letters.remove(letter)
            return
        if not letter.stamp:
            letter.stamp = self.last_stamp = max(int(self.hub.clock()), self.last_stamp + 1)
        if letter.tries == 2:
            person["route"] = None  # it may have changed, so ask the whole network
        plain = struct.pack("<IB", letter.stamp, letter.tries) + letter.text.encode()
        mine = self._key(letter.call).public
        letter.acks.add(hashlib.sha256(plain + mine).digest()[:4])
        letter.tries += 1
        letter.due = self.hub.now + 15
        self._send(PRIVATE_TEXT, letter.call, letter.to, seal(secret, plain), person["route"])

    def _send(self, kind, call, to, sealed, route):
        self.hub.send_packet(build(kind, route, to[:1] + self._key(call).public[:1] + sealed))

    def _to_ham(self, sender, call, text, link=None):
        self.hub.queue(self.ham, Text(sender, link or self.ham, f"@{call} {text}", self.hub.clock(), self.hub.now))

    # From MeshCore

    def heard(self, link, packet):
        """A packet that is new to this hub."""
        p = parse(packet)
        if p.kind == ADVERT:
            self._met(p.payload)
        elif p.kind == ACK:
            self._confirmed(p.payload[:4])
        elif p.kind in (PRIVATE_TEXT, PATH) and len(p.payload) >= 20:
            for call in list(self.hams):
                mine, to, by = self._key(call).public, p.payload[0], p.payload[1]
                for key in [k for k in self.people if k[0] == (to if by == mine[0] else by)]:
                    if mine[0] not in (to, by):
                        continue
                    secret = self._secret(call, key)
                    plain = secret and unseal(secret, p.payload[2:])
                    if not plain:
                        continue
                    if to == mine[0] and not self._is_ours(call, key, plain, p.kind):
                        self._private(link, p, call, key, secret, plain)
                    elif p.kind == PRIVATE_TEXT:
                        self._other_hub(call, key, plain)
                    return

    def _is_ours(self, call, key, plain, kind):
        """Both keys can start with the same byte. Then only the hub's own letters tell who wrote it."""
        text = plain[5:].split(b"\0")[0].decode("utf-8", "replace")
        return kind == PRIVATE_TEXT and key[0] == self._key(call).public[0] and any(
            x.call == call and x.to == key and x.text == text for x in self.letters)

    def _met(self, body):
        if len(body) < 102:
            return
        key, about = body[:32], body[100:132]
        stamp, at = struct.unpack("<I", body[32:36])[0], 1
        for flag, size in ((0x10, 8), (0x20, 2), (0x40, 2)):
            at += size if about[0] & flag else 0
        name = shorten(clean(about[at:].split(b"\0")[0].decode("utf-8", "ignore")), 31)
        old = self.people.get(key)
        if about[0] & 0x8F != 0x81 or not name or old and stamp <= old["stamp"]:
            return
        if any(key == self._key(call).public for call in self.hams) or not curve.signed_by(key, body[:36] + about, body[36:100]):
            return
        self.people.pop(key, None)  # so that the last heard is last
        self.people[key] = {"name": name, "stamp": stamp, "route": old and old["route"], "agreed": bool(old and old["agreed"])}
        self.changed = True
        while len(self.people) > MOST_PEOPLE:
            gone = next(iter(self.people))
            del self.people[gone]
            self.secrets = {k: v for k, v in self.secrets.items() if k[1] != gone}

    def _private(self, link, p, call, key, secret, plain):
        person = self.people[key]
        if p.kind == PATH:
            size = 1 + ((plain[0] >> 6) + 1) * (plain[0] & 63)
            if plain[0] >> 6 == 3 or size > 65 or size + 1 > len(plain):
                return
            person["route"], self.changed = plain[:size], True
            if plain[size] & 15 == ACK:
                self._confirmed(plain[size + 1:size + 5])
            if p.flood:
                self._send(PATH, call, key, seal(secret, p.route + b"\xff" + os.urandom(4)), person["route"])
            return
        words = plain[5:].split(b"\0")[0]
        text = clean(words.decode("utf-8", "replace"))
        if plain[4] >> 2 or not text or not self.ham.up:
            return  # not confirmed, so their radio says that it wasn't delivered
        seen = "private", key, call, plain[:4], words
        if self.hub.known.get(seen, 0) <= self.hub.now:
            if self.hub._too_many(key):
                return
            self.hub._new(seen, KEEP)
            if person["agreed"]:
                self._to_ham(person["name"], call, text, link)
            elif not any(x.warning and x.to == key and x.call == call for x in self.letters):
                self._write(call, key, WARNING, warning=True)
        tail = plain[6 + len(words):7 + len(words)] or b"\0"
        ack = hashlib.sha256(plain[:5 + len(words)] + key).digest()[:4] + tail + os.urandom(1)
        if p.flood:
            self._send(PATH, call, key, seal(secret, p.route + bytes([ACK]) + ack), None)
        else:
            self.hub.send_packet(build(ACK, person["route"], ack))

    def _other_hub(self, call, key, plain):
        text = plain[5:].split(b"\0")[0]
        for letter in self.letters:
            if letter.call == call and letter.to == key and letter.text.encode() == text and not letter.tries:
                letter.watching, letter.due = True, self.hub.now + 90
            if letter.watching and letter.text.encode() == text:
                letter.acks.add(hashlib.sha256(plain[:5 + len(text)] + self._key(call).public).digest()[:4])

    def _confirmed(self, ack):
        for letter in list(self.letters):
            if ack in letter.acks:
                self.letters.remove(letter)
                if letter.warning and letter.to in self.people:
                    self.people[letter.to]["agreed"] = self.changed = True

    # Keys

    def _key(self, call):
        if call not in self.keys:
            self.keys[call] = curve.Key(hashlib.sha256(b"winternet ham contact: " + call.encode()).digest())
        return self.keys[call]

    def _secret(self, call, key):
        if (call, key) not in self.secrets:
            self.secrets[call, key] = self._key(call).shared(key)
        return self.secrets[call, key]
