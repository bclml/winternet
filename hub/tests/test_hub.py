"""The hub with pretend radios. Run: python tests/test_hub.py"""
import hashlib
import os
import random
import tempfile
import types
import unittest

from pretend import START, Clock, HopCell, Modem, Person, Shack, Tnc, World  # noqa: F401
from winternet_hub import aes, contacts, curve, ham, onair, hopcell, kiss, meshcore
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
        self.assertEqual(sorted(mesh.texts()), ["Ben: from the valley", "VE7BBB: from the shack"])
        self.assertEqual(sorted(hop.sent), ["Ana: from the hill", "VE7BBB: from the shack"])
        self.assertEqual(sorted(tnc.texts()), ["Ana: from the hill", "Ben: from the valley"])

    def test_repeats_are_dropped_but_a_second_message_is_not(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        payload = meshcore.lock(meshcore.PUBLIC_KEY, "Ana: ok", START)
        for path in (b"", b"\x01", b"\x01\x02"):  # as heard from three repeaters
            mesh.hear(bytes([0x15, len(path)]) + path + payload)
        w.run(30)
        self.assertEqual(hop.sent, ["Ana: ok"])
        w.run(60)
        mesh.says("Ana: ok", START + 90)
        w.run(30)
        self.assertEqual(len(hop.sent), 2)

    def test_ham_repeater_echo_is_dropped(self):
        w = World("ham", "hopcell")
        for call in ("VE7BBB", "VE7BBB", "VE7AAA"):  # the last is the hub itself
            w.radios[0].says(call, "hi")
        w.run(30)
        self.assertEqual(w.radios[1].sent, ["VE7BBB: hi"])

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
        self.assertEqual(w.radios[1].sent, ["Mal: hi owner 00  name Bad x"])
        self.assertFalse([c for c in w.radios[1].commands if c.split()[0] in ("owner", "name")])

    def test_long_text_is_cut_for_hopcell(self):
        w = World("meshcore", "hopcell")
        text = " ".join(f"word{i}" for i in range(25))[:150]
        w.radios[0].says("Ana: " + text)
        w.run(60)
        sent = w.radios[1].sent
        self.assertEqual(len(sent), 2)
        self.assertTrue(sent[0].endswith("(1/2)") and sent[1].endswith("(2/2)"))
        self.assertTrue(all(s.startswith("Ana: ") for s in sent))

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
        self.assertIn("Ana: hello", w.radios[1].sent)

    def test_queue_has_an_end(self):
        w = World("meshcore", "hopcell")
        w.unplug(1)
        for i in range(150):
            w.radios[0].says(f"P{i}: hello", START + i)
        w.run(5)
        self.assertEqual(len(w.hub.out[w.links[1]].waiting), 100)
        w.plug(1)
        w.run(900)
        self.assertEqual(w.radios[1].sent[-1].split(" ")[0].strip(":"), "P149")

    def test_emergency_goes_first(self):
        w = World("hopcell", ("ham", {"messages_per_minute": 1}))
        for i in range(5):
            w.radios[0].says(f"P{i}", "chat")
        w.radios[0].print("*** [Public - not private] Ana: EMERGENCY. Ana needs help.")
        w.run(5)
        self.assertEqual(w.radios[1].texts(), ["Ana: EMERGENCY. Ana needs help."])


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
        self.assertEqual(hop.sent, ["Ana (20 min ago): hello"])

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
        self.assertEqual(hop.sent, ["Ana: hello"])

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
        self.assertEqual(mesh.texts(), ["Ben: one"])

    def test_deaf_radio_then_back(self):
        w = World("meshcore", "hopcell")
        mesh, hop = w.radios
        mesh.deaf = True
        hop.says("Ben", "one")
        w.run(200)
        self.assertFalse(w.links[0].up)
        mesh.deaf = False
        w.run(60)
        self.assertEqual(mesh.texts(), ["Ben: one"])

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
        self.assertEqual(hop.sent, ["Ana: hi"])
        self.assertEqual(a.texts(), ["Ben: yo"])
        self.assertEqual(b.texts(), ["Ana: hi", "Ben: yo"])
        self.assertEqual(a.air[0][2], b.air[1][2])

    def test_airtime_is_limited(self):
        w = World("meshcore", "meshcore")
        for i in range(600):
            w.radios[0].hear(bytes([0x15, 0]) + i.to_bytes(4, "big") + bytes(150))
            w.run(1)
        used = sum(meshcore.airtime(len(p), w.links[1].set) for _, _, p in w.radios[1].air)
        self.assertLess(used, 600 * 0.10 + 7)
        self.assertGreater(used, 600 * 0.08)


class OneLanguage(unittest.TestCase):
    """HopCell radios that carry MeshCore packets, and hams as contacts."""

    def world(self, **options):
        w = World("meshcore", "new hopcell", "ham", **options)
        w.ana = Person("Ana", w.radios[0].hear)
        w.ham = curve.Key(hashlib.sha256(b"winternet ham contact: VE7BBB").digest()).public
        w.air = lambda: [p for _, _, p in w.radios[0].air]
        return w

    def test_keys_match_the_published_examples(self):
        key = curve.Key(bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb"))
        self.assertEqual(key.public.hex(), "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
        self.assertEqual(key.sign(b"\x72").hex()[:32], "92a009a9f0d4cab8720e820b5f642540")
        self.assertTrue(curve.signed_by(key.public, b"\x72", key.sign(b"\x72")))
        self.assertFalse(curve.signed_by(key.public, b"\x73", key.sign(b"\x72")))
        self.assertIsNone(key.shared(b"\xff" * 32))

    def test_private_and_public_packets_pass_unchanged(self):
        w = World("meshcore", "new hopcell")
        mesh, hop = w.radios
        ben = curve.Key(b"b" * 32).public
        Person("Ana", mesh.hear).writes(ben, "secret")
        Person("Ben", hop.hear).writes(ben, "also secret")
        mesh.says("Ana: hi all")
        w.run(30)
        self.assertEqual(len(hop.packets), 2)
        self.assertEqual(meshcore.unlock(meshcore.PUBLIC_KEY, meshcore.parse(hop.packets[1]).payload)[1], "Ana: hi all")
        self.assertEqual(len(mesh.air), 1)
        self.assertEqual(hop.sent, [])  # nothing under the hub's own name
        self.assertFalse(any("secret" in x for x in w.log))

    def test_ham_text_reaches_hopcell_under_its_own_name(self):
        w = self.world()
        w.radios[2].says("VE7BBB", "hello")
        w.run(30)
        texts = [meshcore.unlock(meshcore.PUBLIC_KEY, meshcore.parse(p).payload) for p in w.radios[1].packets]
        self.assertEqual([t[1] for t in texts if t], ["VE7BBB: hello"])
        self.assertEqual(w.radios[1].sent, [])

    def test_a_public_text_waits_for_the_tower(self):
        w = self.world()
        hop = w.radios[1]
        hop.tower = False
        w.run(40)
        w.radios[0].says("Ana: hi", START + 40)
        w.run(60)
        self.assertEqual(hop.packets, [])
        hop.tower = True
        w.run(60)
        self.assertEqual([meshcore.unlock(meshcore.PUBLIC_KEY, meshcore.parse(p).payload) for p in hop.packets], [(START + 40, "Ana: hi")])

    def test_two_hubs_dont_repeat_hopcells_own_public_texts(self):
        clock = Clock()
        worlds = [World("meshcore", "new hopcell", clock=clock) for _ in range(2)]
        worlds[0].radios[0].nearby = [worlds[1].radios[0]]
        worlds[1].radios[0].nearby = [worlds[0].radios[0]]
        for w in worlds:
            w.radios[1].says("Ben", "hi")
        for _ in range(120):
            clock.t += 0.25
            for w in worlds:
                w.hub.tick()
        self.assertEqual([w.radios[1].packets for w in worlds], [[], []])

    def test_only_useful_packets_go_to_hopcell_and_not_too_many(self):
        w = World("meshcore", "new hopcell")
        mesh, hop = w.radios
        repeater = bytes([0x11, 0]) + bytes(100) + b"\x82Hill"
        mesh.hear(repeater)
        mesh.hear(bytes([0x0A, 1, 5]) + bytes(20))  # still has a repeater to pass
        mesh.hear(bytes([0x0A, 0]) + bytes(20))     # the last step
        w.run(5)
        self.assertEqual(hop.packets, [bytes([0x0A, 0]) + bytes(20)])
        for i in range(300):
            mesh.hear(bytes([0x09, 0]) + i.to_bytes(4, "big") + bytes(20))
            w.run(1)
        self.assertLessEqual(len(hop.packets), 5 * 18 + 19)
        self.assertGreater(len(hop.packets), 80)

    def test_a_ham_becomes_a_contact_on_both(self):
        w = self.world()
        for _ in range(3):
            w.radios[2].says("VE7BBB", "hello")
            w.run(100)
        for packets in (w.air(), w.radios[1].packets):
            adverts = [p.payload for p in map(meshcore.parse, packets) if p.kind == meshcore.ADVERT]
            self.assertEqual(len(adverts), 1)
            a = adverts[0]
            self.assertEqual((a[:32], a[100:]), (w.ham, b"\x81VE7BBB"))
            self.assertTrue(curve.signed_by(w.ham, a[:36] + a[100:], a[36:100]))

    def agree(self, w):
        """Ana writes to the ham, is warned, and her radio confirms the warning."""
        w.radios[2].says("VE7BBB", "hello")
        w.ana.announce()
        w.run(10)
        w.ana.writes(w.ham, "are you there?")
        w.run(10)
        warning = [x for x in w.ana.opened(w.air(), w.ham) if x[0] == meshcore.PRIVATE_TEXT]
        self.assertTrue(warning[0][1][5:].startswith(b"Not sent yet."))
        w.ana.confirms(warning[0][1], w.ham)
        w.run(5)

    def test_a_person_is_warned_first_then_reaches_the_ham(self):
        w = self.world()
        self.agree(w)
        self.assertEqual(w.radios[2].texts(), [])
        ack = w.ana.writes(w.ham, "are you there? yes, OK")
        w.run(30)
        self.assertEqual(w.radios[2].texts(), ["Ana: @VE7BBB are you there? yes, OK"])
        paths = [plain for kind, plain, _ in w.ana.opened(w.air(), w.ham) if kind == meshcore.PATH]
        self.assertEqual(paths[-1][:6], b"\0\x03" + ack)
        self.assertFalse(any("are you" in x for x in w.log))

    def test_trying_again_by_itself_doesnt_count_as_a_yes(self):
        w = self.world()
        w.radios[2].says("VE7BBB", "hello")
        w.ana.announce()
        w.run(10)
        for attempt in range(4):
            w.ana.writes(w.ham, "secret", stamp=START + 50, attempt=attempt)
            w.run(6)
        self.assertEqual(w.radios[2].texts(), [])

    def test_not_confirmed_when_the_ham_radio_is_off(self):
        w = self.world()
        self.agree(w)
        w.unplug(2)
        before = len(w.air())
        w.ana.writes(w.ham, "hi")
        w.run(30)
        self.assertEqual(w.ana.opened(w.air()[before:], w.ham), [])

    def test_a_ham_writes_to_one_person(self):
        for start in ("@Ana ", "@ana: ", "@[Ana] "):
            w = self.world()
            w.ana.announce()
            w.radios[2].says("VE7BBB", start + "hi")
            w.run(8)
            self.assertEqual(w.ana.letters(w.air(), w.ham), ["hi"])
            self.assertEqual((w.radios[0].texts(), w.radios[1].sent), ([], []))
            w.ana.confirms(w.ana.opened(w.air(), w.ham)[0][1], w.ham)
            w.run(120)
            self.assertEqual(w.ana.letters(w.air(), w.ham), ["hi"])
            self.assertEqual(w.radios[2].texts(), [])

    def test_the_ham_is_told_if_nobody_confirms(self):
        w = self.world()
        w.ana.announce()
        w.radios[2].says("VE7BBB", "@Ana hi")
        w.run(120)
        self.assertEqual(len(w.ana.letters(w.air(), w.ham)), 4)
        self.assertEqual(w.radios[2].texts(), ["Hub: @VE7BBB Ana didn't confirm: hi"])

    def test_a_shorter_way_is_used_and_given_up(self):
        w = self.world()
        w.ana.announce()
        w.radios[2].says("VE7BBB", "@Ana hi")
        w.run(8)
        w.ana.send(meshcore.PATH, w.ham, b"\x02\x07\x08\xff1234")
        w.run(5)
        self.assertEqual(w.ana.opened(w.air(), w.ham)[-1][2], b"\x02\x07\x08")  # the hub's own way back, sent along it
        w.run(60)
        routes = [r for kind, _, r in w.ana.opened(w.air(), w.ham) if kind == meshcore.PRIVATE_TEXT]
        self.assertEqual(routes, [None, b"\x02\x07\x08", None, None])

    def test_two_people_with_one_name_and_false_announcements(self):
        w = self.world()
        w.ana.announce(spoil=True)
        w.radios[2].says("VE7BBB", "@Ana one")
        w.run(10)
        self.assertEqual(w.radios[0].texts(), ["VE7BBB: @Ana one"])  # nobody by that name, so it is public
        w.ana.announce()
        Person("Ana", w.radios[0].hear, b"other").announce()
        w.radios[2].says("VE7BBB", "@Ana two")
        w.run(15)
        self.assertEqual(w.ana.letters(w.air(), w.ham), [])

    def test_messages_between_hams_and_from_other_hubs_stay_on_ham(self):
        w = self.world()
        w.radios[2].says("VE7BBB", "@VE7CCC hi")
        w.radios[2].says("VE7HUB", "Ana: @VE7CCC-7 hi")
        w.run(30)
        self.assertEqual((w.radios[0].texts(), w.radios[1].packets), ([], []))

    def test_two_hubs_send_it_once(self):
        clock = Clock()
        worlds = [self.world(clock=clock, chance=lambda n=n: n) for n in (0.1, 0.9)]
        a, b = (w.radios[0] for w in worlds)
        a.nearby, b.nearby = [b], [a]

        def both(seconds):
            for _ in range(seconds * 4):
                clock.t += 0.25
                for w in worlds:
                    w.hub.tick()
        ana = Person("Ana", lambda p: [r.hear(p) for r in (a, b)])
        ana.announce()
        for w in worlds:
            w.radios[2].says("VE7BBB", "@Ana hi")
        both(8)
        air = [p for w in worlds for p in w.air()]
        self.assertEqual(ana.letters(air, worlds[0].ham), ["hi"])
        ana.confirms(ana.opened(air, worlds[0].ham)[0][1], worlds[0].ham)
        both(120)
        self.assertEqual(ana.letters([p for w in worlds for p in w.air()], worlds[0].ham), ["hi"])
        # The warning comes from one hub, and both know that she has seen it.
        ana.writes(worlds[0].ham, "first")
        both(8)
        air = [p for w in worlds for p in w.air()]
        warnings = [x for x in ana.opened(air, worlds[0].ham) if x[1][5:].startswith(b"Not sent")]
        self.assertEqual(len(warnings), 1)
        ana.confirms(warnings[0][1], worlds[0].ham)
        both(5)
        self.assertTrue(all(w.hub.contacts.people[ana.key.public]["agreed"] for w in worlds))

    def test_contacts_survive_a_restart_and_a_broken_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "contacts.json")
            w = self.world(contacts=path)
            self.agree(w)
            w.hub.contacts.save()
            w = self.world(contacts=path)
            w.ana.stamp += 100
            w.ana.writes(w.ham, "still there?")
            w.run(20)
            self.assertEqual(w.radios[2].texts(), ["Ana: @VE7BBB still there?"])
            for bad in ("", "[]", '{"people": {"zz": 1}, "hams": {}}'):
                with open(path, "w") as f:
                    f.write(bad)
                self.assertEqual(self.world(contacts=path).hub.contacts.people, {})

    def test_changed_and_random_packets_do_no_harm(self):
        w, rng = self.world(), random.Random(7)
        self.agree(w)
        real = []
        ana = Person("Ana", real.append)
        ana.announce()
        ana.writes(w.ham, "x" * 100)
        ana.send(meshcore.PATH, w.ham, b"\x02\x07\x08\xff1234")
        ana.send(meshcore.PATH, w.ham, b"\x3f")
        for i in range(400):
            p = bytearray(real[i % len(real)])
            p[rng.randrange(len(p))] ^= rng.randrange(1, 256)
            w.radios[i % 2].hear(bytes(p[:rng.randrange(1, len(p) + 1)] if i % 3 == 0 else p))
        for line in ("packet", "packet zz", "packet 0", "packet " + "00" * 300):
            w.radios[1].print(line)
        w.run(30)
        self.assertEqual(w.radios[2].texts(), [])


class HamProgram(unittest.TestCase):
    """The MeshCore app, on ham radio, through the hub to a person's MeshCore radio."""

    def setUp(self):
        self.clock = Clock()
        self.w = World("meshcore", "ham", clock=self.clock)
        self.hub = self.w.radios[1]
        self.ana = Person("Ana", self.w.radios[0].hear)
        self.ana.announce()
        self.answered = 0
        self.shack = self.enter("VE7BBB")
        self.ham = contacts.ham_key("VE7BBB").public

    def enter(self, call, path=None):
        s = Shack(call, self.clock, path)
        self.shacks = [*getattr(self, "shacks", []), s]
        everyone = [self.hub, *(x.tnc for x in self.shacks)]
        for x in everyone:
            x.nearby = [y for y in everyone if y is not x]
        return s

    def run_all(self, seconds, answer=True):
        """Ana's radio confirms what it gets, if `answer`."""
        for _ in range(seconds * 4):
            self.clock.t += 0.25
            self.w.hub.tick()
            for s in self.shacks:
                s.station.tick()
            air = [p for _, _, p in self.w.radios[0].air]
            new, self.answered = air[self.answered:], len(air)
            for kind, plain, _ in self.ana.opened(new, self.ham) if answer else ():
                if kind == meshcore.PRIVATE_TEXT:
                    self.ana.confirms(plain, self.ham)

    def got(self):
        return self.ana.letters([p for _, _, p in self.w.radios[0].air], self.ham)

    def test_contacts_appear_by_themselves(self):
        Person("Ben; [x]", self.w.radios[0].hear).announce()
        self.enter("VE7CCC")
        self.run_all(30)
        self.assertEqual(self.shack.names(), ["Ana", "Ben, (x)", "VE7CCC"])

    def test_people_who_come_later_appear_too(self):
        self.run_all(20)
        Person("Ben", self.w.radios[0].hear).announce()
        self.run_all(70)
        self.assertEqual(self.shack.names(), ["Ana", "Ben"])
        for i in range(30):
            Person(f"P{i}", self.w.radios[0].hear).announce()
            self.run_all(10)
        self.assertLess(sum(s[2].startswith("!people") for s in self.hub.sent), 9)

    def test_a_tap_reaches_one_person_and_is_confirmed(self):
        self.run_all(20)
        code = self.shack.write("Ana", "hello")
        self.run_all(20)
        self.assertEqual(self.got(), ["hello"])
        self.assertEqual(self.shack.confirmed(), [code])
        self.assertEqual(self.w.radios[0].texts(), [])  # nothing in public
        # What went over ham radio is readable, and has the ham's call sign.
        self.assertTrue(any(s[0] == "VE7BBB" and s[2].startswith("@[Ana ") and "hello" in s[2] for s in self.shack.tnc.sent))

    def test_not_confirmed_if_the_person_doesnt_get_it(self):
        self.run_all(20)
        self.shack.write("Ana", "hello")
        self.run_all(150, answer=False)
        self.assertEqual(self.shack.confirmed(), [])
        self.assertIn("rej", self.hub.sent[-1][2])

    def test_lost_packets_are_sent_again_and_shown_once(self):
        self.run_all(20)
        self.shack.tnc.lose = 1  # the first try
        code = self.shack.write("Ana", "hello")
        self.run_all(5)
        self.hub.lose = 1        # and the first answer
        self.run_all(90)
        self.assertEqual((self.got(), set(self.shack.confirmed())), (["hello"], {code}))
        self.agree()
        self.shack.inbox()
        self.hub.lose = 1
        self.ana.writes(self.ham, "hi back")
        self.run_all(5)
        self.shack.tnc.lose = 1
        self.run_all(120)
        self.assertEqual(self.shack.inbox(), [("Ana", "hi back")])

    def test_the_app_trying_again_doesnt_send_it_twice(self):
        self.run_all(20)
        codes = {self.shack.write("Ana", "hello", attempt=n) for n in range(3)}
        self.run_all(20)
        self.assertEqual((len(codes), self.got()), (1, ["hello"]))
        self.assertEqual(sum("hello" in s[2] for s in self.shack.tnc.sent), 1)
        self.shack.write("Ana", "hello", stamp=START + 9)  # but a new message with the same words does go
        self.run_all(20)
        self.assertEqual(self.got(), ["hello", "hello"])

    def agree(self):
        self.ana.writes(self.ham, "may I?")
        self.run_all(15)

    def test_a_person_answers_after_the_warning(self):
        self.run_all(20)
        self.agree()
        self.assertEqual(self.shack.inbox(), [])
        self.ana.writes(self.ham, "hi ham {beef")
        self.run_all(15)
        self.assertEqual(self.shack.inbox(), [("Ana", "hi ham {beef")])

    def test_a_person_is_told_if_the_ham_is_gone(self):
        self.run_all(20)
        self.agree()
        self.shacks.clear()
        self.hub.nearby = []
        self.ana.writes(self.ham, "hi")
        self.run_all(200)
        self.assertEqual(self.got()[-1], "This didn't reach me: hi")

    def test_two_people_with_one_name(self):
        other = Person("Ana", self.w.radios[0].hear, b"other")
        other.announce()
        self.run_all(20)
        self.assertEqual(self.shack.names(), ["Ana", "Ana"])
        frame = b"\2\0\0" + bytes(4) + other.key.public[:3] + hashlib.sha256(
            b"winternet person: " + other.key.public[:3].hex().encode()).digest()[:3] + b"hello"
        self.assertEqual(self.shack.ask(frame)[-1][0], 6)
        self.run_all(10)
        self.assertEqual(self.got(), [])
        self.assertEqual(other.letters([p for _, _, p in self.w.radios[0].air], self.ham)[:1], ["hello"])

    def test_public_channel_both_ways(self):
        self.run_all(20)
        for text in ("hello all", "@Ana look", "?people", "!VE7AAA ack1234", "note: ok"):
            self.assertEqual(self.shack.ask(b"\3\0\0" + bytes(4) + text.encode()), [b"\0"])
            self.run_all(15)
        self.assertEqual(self.w.radios[0].texts(), [f"VE7BBB: {t}" for t in
                                                    ("hello all", "@Ana look", "?people", "!VE7AAA ack1234", "note: ok")])
        self.assertEqual(self.got(), [])
        self.w.radios[0].says("Ana: hello hams", START + 500)
        self.w.radios[0].says("!people Mal: abcdef Eve", START + 501)
        self.run_all(20)
        self.assertEqual(self.shack.inbox(), [("", "Ana: hello hams"), ("", "people Mal: abcdef Eve")])
        self.assertNotIn("Eve", self.shack.names())
        self.shack.tnc.to_hub(kiss.frame(0, ham.build("VE7CCC", "note: ok")))
        self.assertEqual(self.shack.inbox(), [("", "VE7CCC: note: ok")])

    def test_ham_to_ham_without_a_hub(self):
        self.w.unplug(1)
        self.hub.nearby = []
        other = self.enter("VE7CCC-7")
        self.hub.to_hub = lambda data: None
        self.run_all(5)
        code = self.shack.write("VE7CCC-7", "73")
        self.run_all(5)
        self.assertEqual((other.inbox(), self.shack.confirmed()), ([("VE7BBB", "73")], [code]))
        other.tnc.says("VE7DDD", "@VE7BBB typed by hand")
        self.shack.tnc.to_hub(kiss.frame(0, ham.build("VE7DDD", "@VE7BBB typed by hand")))
        self.assertEqual(self.shack.inbox(), [("VE7DDD", "typed by hand")])

    def test_private_channels_and_odd_requests_are_refused(self):
        self.run_all(20)
        sent = len(self.shack.tnc.sent)
        self.assertEqual(self.shack.ask(b"\x20\1" + bytes(48))[0][0], 1)       # add a channel
        self.assertEqual(self.shack.ask(b"\3\0\1" + bytes(4) + b"hi")[0][0], 1)  # write on one
        self.assertEqual(self.shack.ask(b"\2\0\0" + bytes(10) + b"hi")[0][0], 1)
        rng = random.Random(3)
        for i in range(3000):
            self.shack.app.read(rng.randbytes(rng.randrange(1, 40)))
        for what in range(256):
            if what not in (3, 7):
                self.shack.app.data = b""
                self.shack.ask(bytes([what]) + rng.randbytes(rng.randrange(0, 90)))
        for _ in range(500):
            self.shack.link.read(kiss.frame(0, rng.randbytes(rng.randrange(1, 60))))
            self.shack.station.heard_text(None, "VE7ZZZ", "!people " + "".join(rng.choices("ab1; x", k=20)))
        self.shack.app.data = b""
        self.assertEqual(self.shack.ask(b"\x05")[0][0], 9)
        self.assertLess(len(self.shack.tnc.sent) - sent, 40)

    def test_contacts_are_kept(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.json")
            s = self.enter("VE7CCC", path)
            self.run_all(20)
            key = s.key("Ana")
            s.ask(b"\x09" + key + b"\1\1" + bytes(100))
            s.station.save()
            again = Shack("VE7CCC", self.clock, path)
            self.assertEqual((again.names(), again.key("Ana"), again.station.contact(key)["flags"]), (["Ana", "VE7BBB"], key, 1))
            again.ask(b"\x0f" + key)
            self.assertEqual(again.names(), ["VE7BBB"])

    def test_long_lists_are_cut_to_fit(self):
        entries = [(f"{i:06x}", f"Person number {i}") for i in range(60)]
        texts = onair.people(entries, 236)
        self.assertTrue(all(len(t.encode()) <= 236 for t in texts))
        self.assertEqual([e for t in texts for e in onair.read_people(t)], entries)

    def test_two_hubs_and_the_program(self):
        """Both hubs hear the ham, and Ana gets one letter and the ham one answer."""
        w2 = World("meshcore", "ham", clock=self.clock, chance=lambda: 0.9)
        w2.links[1].callsign = "VE7AAB"
        self.w.hub.chance = lambda: 0.1
        a, b = self.w.radios[0], w2.radios[0]
        a.nearby, b.nearby = [b], [a]
        self.ana.hear = lambda p: [a.hear(p), b.hear(p)]
        self.ana.announce()
        tnc2 = w2.radios[1]
        everyone = [self.hub, tnc2, self.shack.tnc]
        for x in everyone:
            x.nearby = [y for y in everyone if y is not x]
        one = self.w.hub.tick
        self.w.hub.tick = lambda: (one(), w2.hub.tick())
        self.run_all(30)
        code = self.shack.write("Ana", "hello")
        self.run_all(60)
        self.assertEqual(self.got() + self.ana.letters([p for _, _, p in b.air], self.ham), ["hello"])
        self.assertEqual(self.shack.confirmed(), [code])
        self.agree()
        self.ana.writes(self.ham, "hi")
        self.run_all(60)
        self.assertEqual(self.shack.inbox(), [("Ana", "hi")])
        self.assertEqual(sum("]: @VE7BBB hi" in s[2] for t in (self.hub, tnc2) for s in t.sent), 1)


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
        self.assertLess(before, 12, [(w.radios[0].texts(), w.radios[1].sent, w.radios[2].texts()) for w in worlds])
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
        self.assertEqual(b.radios[0].sent, ["Ana: hello over there"])
        self.assertEqual(b.radios[2].texts(), ["Ana: hello over there"])
        self.assertEqual((a.radios[0].sent, len(a.radios[1].sent), len(b.radios[1].sent)), ([], 1, 0))

    def test_a_missed_message_comes_back_only_once(self):
        # The second hub never hears Ana herself, only the first hub's copy.
        worlds, run = self.city("meshcore", ("hopcell", {"other_hubs": ["City hub"]}))
        worlds[0].radios[0].says("Ana: hi")
        run(1800)
        self.assertEqual([w.radios[1].sent for w in worlds], [["Ana: hi"], []])
        self.assertLessEqual(sum(len(w.radios[0].air) for w in worlds), 1)

    def test_nobody_can_pose_as_someone_else(self):
        w = World("meshcore", ("hopcell", {"other_hubs": ["City hub"]}), "ham")
        w.radios[1].says("Mal", "VE7BBB: false")
        w.run(60)
        self.assertEqual(w.radios[2].texts(), ["Mal: VE7BBB: false"])

    def test_ordinary_repeats_still_go(self):
        w = World("hopcell", "ham")
        for _ in range(2):
            w.radios[0].says("Ana", "note: ok")
            w.run(90)
        self.assertEqual(w.radios[1].texts(), ["Ana: note: ok"] * 2)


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
        self.assertIn("Ana: still here", w.radios[1].sent)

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
