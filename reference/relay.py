"""How a Winternet relay chooses a path. Sections 1 to 3 of RELAY.md, written for reading."""
import heapq
from dataclasses import dataclass, field

TEXT, VOICE = "text", "voice"


@dataclass(frozen=True)
class Connection:
    """One link between two places. It works in both directions."""
    a: str
    b: str
    kind: str
    bytes_per_second: float
    voice: bool = False
    private: bool = True
    translates: bool = False   # a gateway must read the message to pass it on
    success: float = 1.0       # share of packets that arrive

    def carries(self, m):
        if m.kind == VOICE and not self.voice:
            return False
        if m.private and not self.private and not m.may_be_readable:
            return False
        if m.private and self.translates and not m.may_be_readable:
            return False
        return self.success > 0

    def cost(self, size):
        """Airtime in seconds, counting expected repeats."""
        return size / self.bytes_per_second / self.success


@dataclass
class Message:
    id: str
    to: str
    kind: str = TEXT
    size: int = 100
    private: bool = True
    may_be_readable: bool = False
    expires: float = 24 * 3600
    relays_left: int = 12


def best_path(connections, start, m):
    """The cheapest list of connections from start to m.to that may carry m, or None."""
    near = {}
    for c in connections:
        if c.carries(m):
            near.setdefault(c.a, []).append((c.b, c))
            near.setdefault(c.b, []).append((c.a, c))
    queue, count, done = [(0.0, 0, 0, start, [])], 0, {}
    while queue:
        cost, hops, _, place, path = heapq.heappop(queue)
        if place == m.to:
            return path
        # A dearer way that uses fewer relays may still be needed to stay within the limit.
        if hops >= m.relays_left or done.get(place, hops + 1) <= hops:
            continue
        done[place] = hops
        for other, c in near.get(place, []):
            count += 1
            heapq.heappush(queue, (cost + c.cost(m.size), hops + 1, count, other, path + [c]))
    return None


def options(connections, start, m):
    """What to tell the sender before sending: 'as is', or what would work instead."""
    def works(**change):
        return best_path(connections, start, Message(**{**m.__dict__, **change})) is not None
    if works():
        return ["as is"]
    out = []
    if m.kind == VOICE and works(kind=TEXT, size=100):
        out.append("send text")
    if m.private and works(may_be_readable=True):
        out.append("send readable")
    if m.private and m.kind == VOICE and not out and works(kind=TEXT, size=100, may_be_readable=True):
        out.append("send readable text")
    return out + ["hold"]


@dataclass
class Relay:
    """One tower or gateway. `connections` is what it knows about the whole network."""
    name: str
    connections: list
    seen: set = field(default_factory=set)
    held: list = field(default_factory=list)

    def handle(self, m, now, came_from=None):
        """Returns ('drop' | 'hold' | 'deliver', None) or ('send', connection)."""
        if m.id in self.seen or now >= m.expires:
            return "drop", None
        self.seen.add(m.id)
        return self._choose(m, came_from)

    def _choose(self, m, came_from=None):
        if m.to == self.name:
            return "deliver", None
        if m.relays_left <= 0:
            return "drop", None
        usable = [c for c in self.connections if c is not came_from]
        path = best_path(usable, self.name, m)
        if path:
            return "send", path[0]
        self.held.append(m)
        return "hold", None

    def try_held(self, now):
        """Call when a connection or person comes back."""
        waiting, self.held = self.held, []
        results = [(m, self._choose(m)) for m in waiting if now < m.expires]
        return [(m, r[1]) for m, r in results if r[0] == "send"]
