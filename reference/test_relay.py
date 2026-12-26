"""Ana and Cy use HaLow, Mo uses a MeshCore radio, and Ben is far away, past a ham link."""
import itertools
import random
import unittest
from dataclasses import replace

from relay import *

HALOW = dict(kind="halow", bytes_per_second=30000, voice=True)
LORA = dict(kind="lora", bytes_per_second=100)
HAM = dict(kind="ham", bytes_per_second=30, private=False)

ana = Connection("ana", "tower1", **HALOW)
link = Connection("tower1", "tower2", **HALOW)
lora = Connection("tower1", "tower2", **LORA)
cy = Connection("cy", "tower2", **HALOW)
mo = Connection("mo", "tower2", **LORA)
up = Connection("tower2", "ham1", kind="cable", bytes_per_second=1e6, voice=True)
ham = Connection("ham1", "ham2", **HAM)
down = Connection("ham2", "tower3", kind="cable", bytes_per_second=1e6, voice=True)
ben = Connection("ben", "tower3", **HALOW)
ALL = [ana, link, lora, cy, mo, up, ham, down, ben]


def kinds(path):
    return [c.kind for c in path] if path is not None else None


class Paths(unittest.TestCase):
    def test_uses_the_fast_connection_when_there_is_one(self):
        self.assertEqual(kinds(best_path(ALL, "ana", Message("1", "cy"))), ["halow"] * 3)

    def test_falls_back_to_lora_for_text(self):
        now = [c for c in ALL if c is not link]
        self.assertEqual(kinds(best_path(now, "ana", Message("1", "cy"))), ["halow", "lora", "halow"])
        self.assertIsNone(best_path(now, "ana", Message("1", "cy", VOICE, 10000)))
        self.assertEqual(options(now, "ana", Message("1", "cy", VOICE, 10000)), ["send text", "hold"])

    def test_reaches_a_lora_user_from_halow(self):
        self.assertEqual(kinds(best_path(ALL, "ana", Message("1", "mo"))), ["halow", "halow", "lora"])

    def test_private_never_crosses_ham_without_agreement(self):
        m = Message("1", "ben")
        self.assertIsNone(best_path(ALL, "ana", m))
        self.assertEqual(options(ALL, "ana", m), ["send readable", "hold"])
        self.assertIn("ham", kinds(best_path(ALL, "ana", replace(m, may_be_readable=True))))
        self.assertIn("ham", kinds(best_path(ALL, "ana", replace(m, private=False))))
        self.assertEqual(options(ALL, "ana", replace(m, kind=VOICE)), ["send readable text", "hold"])

    def test_translating_gateway_needs_agreement(self):
        t = Connection("tower1", "rosa", kind="meshtastic", bytes_per_second=100, translates=True)
        self.assertIsNone(best_path([t], "tower1", Message("1", "rosa")))
        self.assertEqual(options([t], "tower1", Message("1", "rosa")), ["send readable", "hold"])
        self.assertIsNotNone(best_path([t], "tower1", Message("1", "rosa", private=False)))

    def test_bad_connection_costs_more(self):
        good = Connection("x", "y", "a", 100, success=0.9)
        bad = Connection("x", "y", "b", 150, success=0.3)
        self.assertEqual(kinds(best_path([bad, good], "x", Message("1", "y"))), ["a"])

    def test_takes_a_dearer_way_to_stay_within_the_relay_limit(self):
        net = [Connection("a", "p", "cheap", 1000), Connection("p", "x", "cheap", 1000),
               Connection("a", "x", "dear", 10), Connection("x", "y", "cheap", 1000),
               Connection("y", "f", "cheap", 1000)]
        self.assertEqual(kinds(best_path(net, "a", Message("1", "f"))), ["cheap"] * 4)
        self.assertEqual(kinds(best_path(net, "a", Message("1", "f", relays_left=3))), ["dear", "cheap", "cheap"])

    def test_nobody_there(self):
        self.assertEqual(options(ALL, "ana", Message("1", "nobody")), ["hold"])

    def test_matches_trying_every_path(self):
        rng = random.Random(7)
        for _ in range(300):
            places = "abcdef"
            net = [Connection(*rng.sample(places, 2), "k%d" % i, rng.choice([30, 100, 30000]), rng.random() < .5,
                              rng.random() < .7, rng.random() < .2, rng.choice([.5, 1])) for i in range(8)]
            m = Message("1", "f", rng.choice([TEXT, VOICE]), private=rng.random() < .5, relays_left=rng.choice([2, 3, 12]))
            best = None
            for n in range(1, min(m.relays_left, 5) + 1):
                for path in itertools.permutations([c for c in net if c.carries(m)], n):
                    at = "a"
                    for c in path:
                        at = c.b if c.a == at else c.a if c.b == at else None
                        if at is None:
                            break
                    if at == "f":
                        cost = sum(c.cost(m.size) for c in path)
                        best = cost if best is None else min(best, cost)
            got = best_path(net, "a", m)
            self.assertEqual(got is None, best is None)
            if got:
                self.assertAlmostEqual(sum(c.cost(m.size) for c in got), best)
                self.assertLessEqual(len(got), m.relays_left)


class Relays(unittest.TestCase):
    def walk(self, net, m, start):
        """Pass a message from relay to relay until it stops."""
        relays, at, came, seen = {}, start, None, [start]
        while True:
            r = relays.setdefault(at, Relay(at, net))
            what, c = r.handle(m, 0, came)
            if what != "send":
                return what, seen
            at, came = (c.b if c.a == at else c.a), c
            m = replace(m, relays_left=m.relays_left - 1)
            seen.append(at)

    def test_crosses_three_kinds_of_connection(self):
        what, seen = self.walk(ALL, Message("1", "ben", private=False), "ana")
        self.assertEqual((what, seen), ("deliver", ["ana", "tower1", "tower2", "ham1", "ham2", "tower3", "ben"]))

    def test_repeat_is_dropped(self):
        r = Relay("tower1", ALL)
        self.assertEqual(r.handle(Message("1", "cy"), 0)[0], "send")
        self.assertEqual(r.handle(Message("1", "cy"), 0)[0], "drop")

    def test_expired_and_worn_out_are_dropped(self):
        r = Relay("tower1", ALL)
        self.assertEqual(r.handle(Message("1", "cy", expires=5), 5)[0], "drop")
        self.assertEqual(r.handle(Message("2", "cy", relays_left=0), 0)[0], "drop")

    def test_never_sent_back_the_way_it_came(self):
        self.assertEqual(Relay("tower1", [ana]).handle(Message("1", "ana"), 0, ana)[0], "hold")

    def test_held_until_a_connection_returns(self):
        r = Relay("tower1", [ana])
        self.assertEqual(r.handle(Message("1", "cy"), 0)[0], "hold")
        self.assertEqual(r.handle(Message("2", "cy", expires=50), 0)[0], "hold")
        self.assertEqual(r.try_held(10), [])
        self.assertEqual(len(r.held), 2)
        r.connections = ALL
        self.assertEqual([(m.id, c.kind) for m, c in r.try_held(100)], [("1", "halow")])
        self.assertEqual(r.held, [])


if __name__ == "__main__":
    unittest.main()
