"""The hub with pretend radios. Run: python tests/test_hub.py"""
import hashlib
import os
import random
import tempfile
import types
import unittest

from pretend import START, Clock, HopCell, Modem, Tnc, World  # noqa: F401
from winternet_hub import aes, ham, hopcell, kiss, meshcore
from winternet_hub.hub import cut
from winternet_hub.link import Result, SettingsError
from winternet_hub.question import Question
from winternet_hub.settings import load

hopcell.CLOCK_IS_SET = "/nowhere"
HERE = os.path.dirname(os.path.abspath(__file__))


class Formats(unittest.TestCase):
    def test_aes_matches_the_published_example(self):
        key, plain = bytes(range(16)), bytes.fromhex("00112233445566778899aabbccddeeff")
        sealed = aes.encrypt(key, plain)
        self.assertEqual(sealed.hex(), "69c4e0d86a7b0430d8cdb78070b4c55a")
        self.assertEqual(aes.decrypt(key, sealed), plain)

    def test_kiss_survives_any_bytes_in_any_pieces(self):
        body, reader, got = bytes(range(256)) * 2, kiss.Reader(), []
        stream = b"noise" + kiss.frame(0, body) + kiss.frame(6, b"\xc0\xdb")
        for i in range(0, len(stream), 7):
            got += reader.feed(stream[i:i + 7])
        self.assertEqual(got, [b"noise", b"\0" + body, b"\x06\xc0\xdb"])

    def test_channel_text_round_trip(self):
        for text in ("Ana: hi", "Zoë: ça va? 🙂", "x" * 160):
            payload = meshcore.lock(meshcore.PUBLIC_KEY, text, 5)
            self.assertLessEqual(len(payload), 184)
            self.assertEqual(payload[0], 0x11)  # the Public channel's number on every MeshCore radio
            self.assertEqual(meshcore.unlock(meshcore.PUBLIC_KEY, payload), (5, text))
        self.assertIsNone(meshcore.unlock(meshcore.PUBLIC_KEY, payload[:-1] + b"\0"))

    def test_hash_channel_key(self):
        self.assertEqual(meshcore.channel_key("#test"), hashlib.sha256(b"#test").digest()[:16])
        for bad in ("", "public", "Family", "#"):
            self.assertRaises(SettingsError, meshcore.channel_key, bad)

    def test_ax25_bytes(self):
        frame = ham.build("VE7AAA-1", "hi")
        self.assertEqual(frame.hex(), "ae9c8aa84040e0ac8a6e82828263" "03f0" "6869")
        self.assertEqual(ham.parse(frame), ("VE7AAA-1", "WNET", "hi"))
        relayed = frame[:13] + bytes([frame[13] & 0xFE]) + ham.address("VE7RPT-2", 1) + frame[14:]
        self.assertEqual(ham.parse(relayed), ("VE7AAA-1", "WNET", "hi"))
        for n in range(len(frame) - 2):
            self.assertIsNone(ham.parse(frame[:n]))

    def test_airtime(self):
        s = {"spreading": 7, "bandwidth_hz": 125000, "coding": 5}
        # 20 bytes at SF7, 125 kHz: 56.6 ms in Semtech's calculator with a preamble of 8; MeshCore's is 16.
        self.assertAlmostEqual(meshcore.airtime(20, s), 0.0566 + 8 * 0.001024, places=3)

    def test_cut_keeps_every_word_and_whole_letters(self):
        text = "Zoë says ça va 🙂 " * 30
        parts = cut(text.strip(), 60)
        self.assertTrue(all(len(p.encode()) <= 60 for p in parts))
        joined = " ".join(p.rsplit(" (", 1)[0] for p in parts)
        self.assertEqual(joined.split(), text.split())


class Relaying(unittest.TestCase):
    def test_every_network_hears_the_others(self):
        w = World("meshcore", "hopcell", "ham")
        mesh, hop, tnc = w.radios
        mesh.says("Ana: from the hill")
        hop.says("Ben", "from the valley")
        tnc.says("VE7BBB", "from the shack")
        w.run(60)
        self.assertEqual(sorted(mesh.texts()), ["Ben @ hopcell: from the valley", "VE7BBB @ ham: from the shack"])
        self.assertEqual(sorted(hop.sent), ["Ana @ meshcore: from the hill", "VE7BBB @ ham: from the shack"])
        self.assertEqual(sorted(tnc.texts()), ["Ana @ meshcore: from the hill", "Ben @ hopcell: from the valley"])

    def test_repeats_are_dropped_but_a_second_message_is_not(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        payload = meshcore.lock(meshcore.PUBLIC_KEY, "Ana: ok", START)
        for path in (b"", b"\x01", b"\x01\x02"):  # as heard from three repeaters
            mesh.hear(bytes([0x15, len(path)]) + path + payload)
        w.run(30)
        self.assertEqual(hop.sent, ["Ana @ meshcore: ok"])
        mesh.says("Ana: ok", START + 40)
        w.run(30)
        self.assertEqual(len(hop.sent), 2)

    def test_ham_repeater_echo_is_dropped(self):
        w = World("ham", "hopcell")
        for call in ("VE7BBB", "VE7BBB", "VE7AAA"):  # the last is the hub itself
            w.radios[0].says(call, "hi")
        w.run(30)
        self.assertEqual(w.radios[1].sent, ["VE7BBB @ ham: hi"])

    def test_only_packets_for_the_hub_come_from_ham(self):
        w = World("ham", "hopcell")
        w.radios[0].says("VE7BBB", "!4900.00N/12300.00W-", to="APRS")
        w.run(30)
        self.assertEqual(w.radios[1].sent, [])

    def test_private_group_and_voice_are_never_relayed(self):
        w = World("hopcell", "ham", "meshcore")
        hop, tnc, mesh = w.radios
        for line in ("[Private] Ana: secret", "[Family] Ana: secret", "[MeshCore] Ana: secret", "[MeshCore Public] Ana: hi",
                     "[Public - not private] Ana: voice message, 12 seconds", "Connected to Hill."):
            hop.print(line)
        # A private MeshCore text, and one on a channel the hub isn't on.
        mesh.hear(bytes([0x09, 0, 1, 2]) + bytes(18))
        mesh.says("Ana: secret", channel="#other")
        w.run(60)
        self.assertEqual((tnc.sent, mesh.air), ([], []))

    def test_a_group_cant_pose_as_public(self):
        w = World("hopcell", "ham")
        hop = w.radios[0]
        self.assertLess(hop.commands.index("group leave Public - not private"), hop.commands.index("status"))
        hop.commands.clear()
        hop.print("Mal added you to the group Public - not private.")
        self.assertEqual(hop.commands, ["group leave Public - not private"])

    def test_text_cant_give_the_radio_commands(self):
        w = World("meshcore", "hopcell")
        w.radios[0].says("Mal: hi\nowner 00\r\nname Bad\u2028x")
        w.run(30)
        self.assertEqual(w.radios[1].sent, ["Mal @ meshcore: hi owner 00  name Bad x"])
        self.assertFalse([c for c in w.radios[1].commands if c.split()[0] in ("owner", "name")])

    def test_long_text_is_cut_for_hopcell(self):
        w = World("meshcore", "hopcell")
        text = " ".join(f"word{i}" for i in range(25))[:150]
        w.radios[0].says("Ana: " + text)
        w.run(60)
        sent = w.radios[1].sent
        self.assertEqual(len(sent), 2)
        self.assertTrue(sent[0].endswith("(1/2)") and sent[1].endswith("(2/2)"))
        self.assertTrue(all(s.startswith("Ana @ meshcore: ") for s in sent))

    def test_rate_is_limited(self):
        w = World("meshcore", ("hopcell", {"messages_per_minute": 4}))
        for i in range(12):
            w.radios[0].says(f"P{i}: hello", START + i)
        w.run(60)
        self.assertLessEqual(len(w.radios[1].sent), 5)
        w.run(180)
        self.assertEqual(len(w.radios[1].sent), 12)

    def test_one_person_cant_fill_the_link(self):
        w = World("meshcore", "hopcell")
        for i in range(30):
            w.radios[0].says(f"Mal: spam {i}", START + i)
        w.radios[0].says("Ana: hello")
        w.run(120)
        self.assertEqual(len(w.radios[1].sent), 7)
        self.assertIn("Ana @ meshcore: hello", w.radios[1].sent)

    def test_queue_has_an_end(self):
        w = World("meshcore", "hopcell")
        w.unplug(1)
        for i in range(150):
            w.radios[0].says(f"P{i}: hello", START + i)
        w.run(5)
        self.assertEqual(len(w.hub.out[w.links[1]].waiting), 100)
        w.plug(1)
        w.run(900)
        self.assertEqual(w.radios[1].sent[-1].split(" ")[0], "P149")

    def test_emergency_goes_first(self):
        w = World("hopcell", ("ham", {"messages_per_minute": 1}))
        for i in range(5):
            w.radios[0].says(f"P{i}", "chat")
        w.radios[0].print("*** [Public - not private] Ana: EMERGENCY. Ana needs help.")
        w.run(5)
        self.assertEqual(w.radios[1].texts(), ["Ana @ hopcell: EMERGENCY. Ana needs help."])


class Holding(unittest.TestCase):
    def test_holds_while_the_link_is_down_and_says_how_late_it_is(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        w.unplug(1)
        mesh.says("Ana: hello")
        w.run(20 * 60)
        self.assertEqual(hop.sent, [])
        w.plug(1)
        w.run(30)
        self.assertEqual(hop.sent, ["Ana @ meshcore, 20 min ago: hello"])

    def test_an_unplugged_radio_isnt_blamed_for_not_answering(self):
        w = World("meshcore", "hopcell")
        w.unplug(0)
        w.unplug(1)
        w.log.clear()
        w.run(300)
        self.assertEqual(w.log, [])

    def test_drops_what_is_too_old(self):
        w = World("meshcore", "hopcell")
        w.unplug(1)
        w.radios[0].says("Ana: hello")
        w.run(3700)
        w.plug(1)
        w.run(30)
        self.assertEqual(w.radios[1].sent, [])

    def test_waits_for_a_hopcell_tower(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        hop.tower = False
        mesh.says("Ana: hello")
        w.run(30)
        self.assertEqual(hop.sent, [])
        self.assertIn("hopcell1: no HopCell tower in range", w.log)
        hop.tower = True
        w.run(60)
        self.assertEqual(hop.sent, ["Ana @ meshcore: hello"])

    def test_unplugged_in_the_middle_of_a_long_message(self):
        w = World("meshcore", ("hopcell", {"messages_per_minute": 6}))
        mesh, hop = w.radios
        mesh.says("Ana: " + "word " * 30)
        w.run(6)
        self.assertEqual(len(hop.sent), 1)
        w.unplug(1)
        w.run(60)
        w.plug(1)
        w.run(30)
        self.assertEqual([s[-5:] for s in hop.sent], ["(1/2)", "(2/2)"])


class MeshCore(unittest.TestCase):
    def test_never_transmits_on_the_wrong_settings(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        hop.says("Ben", "one")
        w.run(20)
        mesh.restart()  # now on a European frequency
        hop.says("Ben", "two")
        w.run(20)
        self.assertEqual(len(mesh.air), 2)
        for radio, power, _ in mesh.air:
            self.assertEqual(int.from_bytes(radio[:4], "little"), 910525000)
            self.assertEqual((int.from_bytes(radio[4:8], "little"), radio[8], radio[9], power), (62500, 7, 5, 22))

    def test_radio_that_ignores_its_settings_stays_silent(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        mesh.restart()
        feed = mesh.feed
        mesh.feed = lambda data: feed(b"".join(kiss.frame(f[0], f[1:]) for f in kiss.Reader().feed(data) if f[1] not in (9, 10)))
        hop.says("Ben", "one")
        w.run(120)
        self.assertEqual(mesh.air, [])
        self.assertIn("meshcore0: the radio isn't answering, or won't take its settings", w.log)
        mesh.feed = feed
        w.run(60)
        self.assertEqual(mesh.texts(), ["Ben @ hopcell: one"])

    def test_deaf_radio_then_back(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        mesh.deaf = True
        hop.says("Ben", "one")
        w.run(200)
        self.assertFalse(w.links[0].up)
        mesh.deaf = False
        w.run(60)
        self.assertEqual(mesh.texts(), ["Ben @ hopcell: one"])

    def test_failed_transmission_is_tried_again(self):
        w = World("meshcore", "hopcell")
        w.radios[0].fail = 2
        w.radios[1].says("Ben", "one")
        w.run(120)
        packets = [p for _, _, p in w.radios[0].air]
        self.assertEqual(len(packets), 3)
        self.assertEqual(len(set(packets)), 1)  # the same packet, so nobody sees it twice

    def test_gives_up_on_a_text_that_never_goes(self):
        w = World("meshcore", "hopcell")
        w.radios[0].fail = 1000
        w.radios[1].says("Ben", "one")
        w.run(600)
        self.assertEqual(len(w.radios[0].air), 6)
        self.assertIn("meshcore0: a message could not be sent", w.log)

    def test_repeated_copy_of_the_hubs_own_text_doesnt_cross(self):
        w = World("meshcore", "meshcore", "hopcell")
        a, b, hop = w.radios
        hop.says("Ben", "yo")
        w.run(20)
        packet = a.air[0][2]
        a.hear(packet[:1] + b"\x01\x55" + packet[2:])
        w.run(20)
        self.assertEqual((len(a.air), len(b.air)), (1, 1))

    def test_packets_cross_between_two_meshcore_links_unchanged(self):
        w = World("meshcore", "meshcore")
        a, b = w.radios
        private = bytes([0x09, 0x02, 7, 8, 1, 2]) + bytes(range(18))
        a.hear(private)
        a.hear(bytes([0x09, 0x03, 7, 8, 9, 1, 2]) + bytes(range(18)))  # the same, from another repeater
        w.run(5)
        self.assertEqual([p for _, _, p in b.air], [private])
        b.hear(private)  # and it doesn't come back
        w.run(5)
        self.assertEqual(a.air, [])

    def test_each_step_of_a_routed_packet_crosses(self):
        w = World("meshcore", "meshcore")
        steps = [bytes([0x0A, n]) + bytes(range(3 - n, 3)) + bytes(range(20)) for n in (2, 1, 0)]
        for s in steps:
            w.radios[0].hear(s)
            w.run(3)
        self.assertEqual([p for _, _, p in w.radios[1].air], steps)

    def test_text_between_two_meshcore_links_goes_once(self):
        w = World("meshcore", "meshcore", "hopcell")
        a, b, hop = w.radios
        a.says("Ana: hi")
        hop.says("Ben", "yo")
        w.run(60)
        self.assertEqual(hop.sent, ["Ana @ meshcore: hi"])
        self.assertEqual(a.texts(), ["Ben @ hopcell: yo"])
        self.assertEqual(b.texts(), ["Ana: hi", "Ben @ hopcell: yo"])
        self.assertEqual(a.air[0][2], b.air[1][2])

    def test_airtime_is_limited(self):
        w = World("meshcore", "meshcore")
        for i in range(600):
            w.radios[0].hear(bytes([0x15, 0]) + i.to_bytes(4, "big") + bytes(150))
            w.run(1)
        used = sum(meshcore.airtime(len(p), w.links[1].set) for _, _, p in w.radios[1].air)
        self.assertLess(used, 600 * 0.10 + 7)
        self.assertGreater(used, 600 * 0.08)


class Hubs(unittest.TestCase):
    def city(self, *kinds, count=2):
        """Hubs in one city, all hearing each other on every network."""
        clock, r = Clock(), random.Random(4)
        worlds = [World(*kinds, clock=clock, chance=r.random) for _ in range(count)]
        for w in worlds:
            for i, radio in enumerate(w.radios):
                others = [o.radios[i] for o in worlds if o is not w]
                if isinstance(radio, Modem):
                    radio.nearby = others
                elif isinstance(radio, HopCell):
                    name = w.links[i].set["other_hubs"][0]
                    command = radio.command
                    radio.command = lambda line, c=command, o=others, n=name: (
                        c(line), [x.says(n, line[7:]) for x in o if line.startswith("public ")])
                else:
                    feed = radio.feed
                    radio.feed = lambda data, f=feed, o=others: (f(data), [x.to_hub(data) for x in o])
        def run(seconds):
            for _ in range(seconds * 4):
                clock.t += 0.25
                for w in worlds:
                    w.hub.tick()
        run(6)
        return worlds, run

    def test_two_hubs_in_one_city_dont_loop_or_repeat(self):
        for hubs in (["City hub"], ["Someone else"]):  # whether or not they know of each other
            worlds, run = self.city("meshcore", ("hopcell", {"other_hubs": hubs}))
            for w in worlds:
                w.radios[0].says("Ana: hi")
            run(1200)
            self.assertEqual(sum(len(w.radios[1].sent) for w in worlds), 1)
            self.assertEqual(sum(len(w.radios[0].air) for w in worlds), 0)

    def test_three_networks_and_three_hubs_die_down(self):
        worlds, run = self.city("meshcore", ("hopcell", {"other_hubs": ["City hub"]}), ("ham", {"other_hubs": ["VE7AAA"]}), count=3)
        worlds[0].radios[1].says("Ben", "word " * 25)  # only one hub hears it
        run(1200)
        total = lambda: sum(len(w.radios[0].air) + len(w.radios[1].sent) + len(w.radios[2].sent) for w in worlds)  # noqa: E731
        before = total()
        self.assertLess(before, 12)
        run(3600)
        self.assertEqual(total(), before)

    def test_city_to_city_over_ham(self):
        clock = Clock()
        a = World("hopcell", ("ham", {"callsign": "VE7AAA", "other_hubs": ["VE7BBB"]}), clock=clock)
        b = World("hopcell", ("ham", {"callsign": "VE7BBB", "other_hubs": ["ve7aaa"]}), "meshcore", clock=clock)
        for x, y in ((a, b), (b, a)):
            feed = x.radios[1].feed
            x.radios[1].feed = lambda data, f=feed, y=y: (f(data), y.radios[1].to_hub(data))
        a.radios[0].says("Ana", "hello over there")
        for _ in range(400):
            clock.t += 0.25
            a.hub.tick()
            b.hub.tick()
        self.assertEqual(b.radios[0].sent, ["Ana @ hopcell: hello over there"])
        self.assertEqual(b.radios[2].texts(), ["Ana @ hopcell: hello over there"])
        self.assertEqual((a.radios[0].sent, len(a.radios[1].sent), len(b.radios[1].sent)), ([], 1, 0))

    def test_a_marked_message_doesnt_go_back_to_its_network(self):
        w = World(("hopcell", {"other_hubs": ["City hub"]}), "hopcell", "ham")
        w.radios[0].says("City hub", "Ana @ hopcell: hi")
        w.run(30)
        self.assertEqual((w.radios[1].sent, w.radios[2].texts()), ([], ["Ana @ hopcell: hi"]))

    def test_nobody_can_pose_as_another_network(self):
        w = World("meshcore", ("hopcell", {"other_hubs": ["City hub"]}), "ham")
        mesh, hop, tnc = w.radios
        mesh.says("VE7BBB @ ham: false")
        mesh.says("Mal: VE7BBB @ ham: false")
        hop.says("Mal", "VE7BBB @ ham: false")
        tnc.says("VE7CCC", "Ana @ hopcell: false")
        w.run(60)
        self.assertEqual((mesh.air, hop.sent, tnc.sent), ([], [], []))
        hop.says("City hub", "Ana @ reticulum: ordinary text")
        w.run(60)
        self.assertEqual(tnc.texts(), ["City hub @ hopcell: Ana @ reticulum: ordinary text"])


class HopCellRadio(unittest.TestCase):
    def test_time_is_given_only_when_asked_for(self):
        for give in (False, True):
            w = World("ham", ("hopcell", {"give_time": give}))
            hop = w.radios[1]
            hop.print("HopCell radio, firmware 3")
            hop.time = False
            w.run(30)
            self.assertEqual(any(c.startswith("time ") for c in hop.commands), give)
            self.assertEqual(w.links[1].up, give)

    def test_says_what_is_wrong(self):
        w = World("ham", "hopcell")
        hop = w.radios[1]
        hop.label = hop.key = hop.tower = False
        w.run(40)
        self.assertIn("hopcell1: type its label number into the radio first", w.log)
        hop.label = True
        w.run(40)
        self.assertIn("hopcell1: the radio has no network key yet. Ask an admin", w.log)

    def test_notices_when_the_radio_stops_answering(self):
        w = World("ham", "hopcell")
        w.radios[1].command = lambda line: None
        w.run(150)
        self.assertFalse(w.links[1].up)
        self.assertIn("hopcell1: the radio stopped answering", w.log)

    def test_silent_radio_doesnt_get_the_message_twice(self):
        w = World("ham", "hopcell")
        w.radios[1].answers = False
        w.radios[0].says("VE7BBB", "hi")
        w.run(300)
        self.assertEqual(len(w.radios[1].sent), 1)


class Rubbish(unittest.TestCase):
    def test_random_bytes_do_no_harm(self):
        r, w = random.Random(1), World("meshcore", "hopcell", "ham")
        for i in range(3000):
            link = w.links[i % 3]
            data = bytes(r.choice((0xC0, 0xDB, 0, 6, 0x0A, r.randrange(256))) for _ in range(r.randrange(60)))
            link.read(data)
            link.read(kiss.frame(r.choice((0, 6)), bytes([r.randrange(256)]) + data))
            w.run(0.25)
        w.run(120)
        w.radios[0].says("Ana: still here")
        w.run(900)
        self.assertIn("Ana @ meshcore: still here", w.radios[1].sent)

    def test_done_without_a_message(self):
        w = World("ham", "hopcell")
        w.hub.done(w.links[0], Result.SENT)


class Settings(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hub.toml")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return load(path)

    def test_the_file_that_comes_with_it_finds_radios_by_itself(self):
        links, notes, hold, make = load(os.path.join(HERE, "..", "winternet-hub.toml"))
        self.assertEqual((links, notes, hold), ([], [], 1))
        self.assertEqual([make(k, "x").name for k in ("meshcore", "meshcore", "hopcell")], ["meshcore", "meshcore 2", "hopcell"])

    def test_a_call_sign_is_all_that_ham_needs(self):
        links, _, _, make = self.load('callsign = "ve7aaa"\nchannel = "#test"')
        self.assertEqual((links[0].callsign, links[0].address()), ("VE7AAA", ("tcp", "127.0.0.1", 8001)))
        self.assertEqual(make("meshcore", "x").key, meshcore.channel_key("#test"))
        for bad in ('callsign = "HELLO"', 'channel = "Family"'):
            self.assertRaises(SettingsError, self.load, bad)

    def test_a_radio_is_known_by_its_answer(self):
        for radio, kind in ((Modem, "meshcore"), (HopCell, "hopcell"), (Tnc, None)):
            q = Question("x")
            q.hub = types.SimpleNamespace(now=0)
            r = radio(q.read)
            q.write = r.feed
            q.tick()
            self.assertEqual(q.kind, kind)
            self.assertEqual(getattr(r, "sent", []), [])

    def test_good(self):
        links, notes, _, _ = self.load('[[link]]\ntype="meshcore"\nport="/dev/a"\n[[link]]\ntype="meshcore"\nname="north"\nport="/dev/b"\n'
                                    '[[link]]\ntype="ham"\n')
        self.assertEqual([x.name for x in links], ["meshcore", "north"])
        self.assertEqual(notes, ["ham: off, because no callsign is set"])

    def test_bad(self):
        mesh, tnc = '[[link]]\ntype="meshcore"\nport="/dev/a"\n', '[[link]]\ntype="ham"\ncallsign="VE7AAA"\n'
        for text, why in ((mesh + "khz=869618", "902000"), (mesh + "khz=902010", "902000"), (mesh + "khz=927990", "902000"),
                          (mesh + "power_dbm=23", "power_dbm"), (mesh + "spreading=13", "spreading"), (mesh + 'channel="Family"', "private"),
                          (mesh + "kHz=1", "no setting"), (mesh + 'khz="x"', "whole number"), (mesh + mesh, "own name"),
                          (mesh + mesh + 'name="b"', "same port"), (mesh + "messages_per_minute=0", "messages_per_minute"),
                          ('[[link]]\ntype="internet"', "type"), ("[link]\ntype=1", "two brackets"), ("x", "not written"),
                          (tnc + 'address="8.8.8.8"', "internet"), (tnc + 'address="example.com"', "internet"), (tnc + "tcp_port=0", "tcp_port"),
                          ('[[link]]\ntype="ham"\ncallsign="N0CALL"', "call sign"), ('[[link]]\ntype="ham"\ncallsign="HELLO"', "call sign"),
                          ('[[link]]\ntype="ham"\ncallsign="VE7AAA-16"', "call sign"), ("hold_hours=25", "hold_hours")):
            with self.assertRaises(SettingsError, msg=text) as e:
                self.load(text)
            self.assertIn(why, str(e.exception), text)


if __name__ == "__main__":
    unittest.main()
