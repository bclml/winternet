"""Relays public text between links, as in RELAY.md. Knows nothing about any particular radio."""
import random
import re
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field

from .link import Result

KEEP = 600           # how long messages are remembered, so repeats and loops die out
REPEAT = 60          # the same words from the same person within this time are one message
LONGEST_NAME = 32
MOST_WAITING = 100   # for each link
PER_PERSON = 6       # messages a minute from one person
AGE = " (1440 min ago)"
COPY = re.compile(r"(.+?)(?: \((\d+) min ago\))?: (.+)")


def clean(text):
    """One line, with nothing in it that could act as a command to a radio."""
    return "".join(" " if unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c for c in text).strip()


def endings(said):
    """What is left of "a: b: c" without the names in front: "b: c"."""
    while ": " in said:
        said = said.split(": ", 1)[1]
        copy = COPY.fullmatch(said)
        if copy:
            yield f"{copy[1]}: {copy[3]}"


def shorten(text, room):
    return text.encode()[:room].decode("utf-8", "ignore").strip()


def cut(text, room):
    """Whole if it fits, otherwise in numbered parts, at spaces where possible."""
    if len(text.encode()) <= room:
        return [text]
    room, parts = room - len(" (99/99)"), []
    while text:
        piece = text.encode()[:room].decode("utf-8", "ignore")
        if len(piece) < len(text):
            space = piece.rfind(" ")
            if space > len(piece) // 2:
                piece = piece[:space]
        parts.append(piece.strip())
        text = text[len(piece):].strip()
    return [f"{p} ({i}/{len(parts)})" for i, p in enumerate(parts, 1)]


@dataclass(eq=False)
class Text:
    sender: str
    source: object  # the link it came from
    text: str
    written: float  # seconds since 1970
    heard: float
    urgent: bool = False


@dataclass(eq=False)
class Waiting:
    message: Text
    parts: list
    ready: float     # not before this
    next: int = 0    # the part to send now
    tries: int = 0


@dataclass
class Outbox:
    waiting: deque = field(default_factory=deque)
    flying: Waiting = None  # the link has it, and hasn't said yet whether it went
    free_at: float = 0


class Hub:
    def __init__(self, links, hold_hours=1, log=print, now=time.monotonic, clock=time.time, chance=random.random):
        self.links, self.hold, self.log = links, hold_hours * 3600, log
        self._now, self.clock, self.chance = now, clock, chance
        self.now = now()
        self.out = {link: Outbox() for link in links}
        self.open = set()  # links whose port is open
        self.known = {}    # messages and packets already relayed, and until when to remember them
        self.said = {}     # "name: words", the link they came from, and until when to remember them
        self.people = {}   # when each person's recent messages came
        for link in links:
            link.hub = self

    def add(self, link):
        """A radio was plugged in while the hub was running."""
        link.hub = self
        self.links.append(link)
        self.out[link] = Outbox()

    def _new(self, key, seconds=KEEP):
        """True the first time. Remembers it either way."""
        new = self.known.get(key, 0) <= self.now
        self.known[key] = self.now + seconds
        return new

    def _remember(self, said, link):
        self.said[said] = link, self.now + KEEP

    def _heard_on(self, said):
        link, until = self.said.get(said, (None, 0))
        return link if until > self.now else None

    # In

    def heard_text(self, link, sender, text, stamp=None, minutes_old=0, urgent=False):
        """A public text arrived. `stamp` is the time inside it, if that network puts one there."""
        sender, text = shorten(clean(sender), LONGEST_NAME) or "unknown", clean(text)
        if not text:
            return
        said = f"{sender}: {text}"
        for x in (said, *endings(said)):
            self._cancel(link, x)
        # Another hub's copy has the same words, after that hub's own name on some networks. The
        # same words again on the network they first came from are a new message.
        if self._heard_on(said) not in (None, link) or any(self._heard_on(x) for x in endings(said)):
            return
        copy = COPY.fullmatch(text) if sender in link.other_hubs else None
        if copy:
            sender, age, text = copy.groups()
            sender, minutes_old, stamp = shorten(sender, LONGEST_NAME), int(age or 0), None
            said = f"{sender}: {text}"
        # The same words twice can be two messages, unless they come close together or carry the same time.
        # Close together, the second is probably a copy from a hub that missed the first.
        if not self._new((link.network, said), REPEAT) or stamp and not self._new((link.network, said, stamp)):
            return
        self._remember(said, link)
        for other in self.links:  # another hub may cut it up on any of these, this one included
            for part in self._parts(other, sender, text):
                self._remember(f"{sender}: {part}", link)
        if not urgent and self._too_many((link.network, sender)):
            self.log(f"{link.name}: someone is sending too much, so a message was dropped")
            return
        message = Text(sender, link, text, stamp or self.clock() - minutes_old * 60, self.now - minutes_old * 60, urgent)
        for other in self.links:
            if other is link or other.carries_packets and link.carries_packets and other.network == link.network:
                continue  # the whole packet goes there instead
            self._queue(other, message)

    def _too_many(self, person):
        recent = [t for t in self.people.get(person, []) if t > self.now - 60]
        self.people[person] = recent
        if len(recent) >= PER_PERSON:
            return True
        recent.append(self.now)
        return False

    def _parts(self, link, sender, text):
        head = f"{sender}: " + ("" if link.shows_time else AGE)
        return cut(text, link.max_bytes - len(head.encode()))

    def _queue(self, link, m):
        w = Waiting(m, self._parts(link, m.sender, m.text), self.now)
        box = self.out[link]
        if m.urgent:
            box.waiting.appendleft(w)
        else:
            # Another hub here may have heard the same message. Whichever is first, the other then drops it.
            w.ready += 1 + 4 * self.chance()
            box.waiting.append(w)
        if len(box.waiting) > MOST_WAITING:
            box.waiting.remove(next((x for x in box.waiting if not x.message.urgent and x is not box.flying), box.waiting[-1]))
            self.log(f"{link.name}: too many messages are waiting, so the oldest was dropped")

    def _cancel(self, link, said):
        for w in list(self.out[link].waiting):
            m = w.message
            if w.next == 0 and w is not self.out[link].flying and said in [f"{m.sender}: {t}" for t in [m.text, *w.parts]]:
                self.out[link].waiting.remove(w)

    def heard_packet(self, link, packet, parsed):
        """A whole packet arrived. Passes it on unchanged, and returns True if it is new."""
        if not self._new_packet(packet, parsed):
            return False
        for other in self.links:
            if other is not link and other.carries_packets and other.network == link.network and other.up:
                other.send_packet(packet)
        return True

    def _new_packet(self, packet, parsed):
        flood, _, kind, payload = parsed
        # Repeaters add themselves to a flooded packet, so only its contents are compared. Any other
        # packet has a route in it that shrinks at each step, and every step may have to cross.
        return self._new((kind, payload)) if flood else self._new(packet, 30)

    def sent_packet(self, packet):
        """The hub made this packet itself, so it needn't pass it on when a repeater repeats it."""
        self._new((packet[0] >> 2 & 15, packet[2:]))

    # Out

    def tick(self):
        self.now = self._now()
        for link in self.links:
            if link in self.open:
                link.tick()
            self._send(link)
        if max(len(self.known), len(self.said)) > 5000 or len(self.people) > 1000:
            self.known = {k: t for k, t in self.known.items() if t > self.now}
            self.said = {k: v for k, v in self.said.items() if v[1] > self.now}
            self.people = {p: t for p, t in self.people.items() if t and t[-1] > self.now - 60}

    def _send(self, link):
        box = self.out[link]
        for w in list(box.waiting):
            if w is not box.flying and self.now - w.message.heard > self.hold:
                box.waiting.remove(w)
                self.log(f"{link.name}: a message waited too long and was dropped")
        if box.flying or not link.up or self.now < box.free_at:
            return
        w = next((w for w in box.waiting if w.ready <= self.now), None)
        if not w:
            return
        m = w.message
        minutes = int((self.now - m.heard) / 60)
        age = f" ({min(minutes, 1440)} min ago)" if minutes >= 5 and not link.shows_time else ""
        box.flying = w
        box.free_at = self.now + 60 / link.set["messages_per_minute"]
        for text in (m.text, w.parts[w.next]):
            self._remember(f"{m.sender}: {text}", m.source)
            self._new((m.source.network, f"{m.sender}: {text}"), REPEAT)
        link.send(f"{m.sender}{age}: {w.parts[w.next]}", m.written)

    def done(self, link, result):
        """The link says what became of the text it was given."""
        box = self.out[link]
        w, box.flying = box.flying, None
        if not w:
            return
        if result is Result.SENT:
            w.next, w.tries = w.next + 1, 0
            if w.next == len(w.parts):
                box.waiting.remove(w)
                self.log(f"{w.message.source.network} -> {link.name}: 1 message")
        elif result is Result.RETRY and w.tries < 5:
            w.tries += link.up  # a link that is down doesn't count as a try
            w.ready = self.now + 10
        else:
            box.waiting.remove(w)
            self.log(f"{link.name}: a message could not be sent")

    # Called by whatever opens the ports

    def opened(self, link):
        self.open.add(link)
        link.opened()

    def closed(self, link):
        self.open.discard(link)
        link.closed()
        if link in self.out and self.out[link].flying:
            self.done(link, Result.RETRY)
