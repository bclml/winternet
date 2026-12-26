"""Checks winternet.py against test-values.json. Use the same values to check your own program.

    python test_joining.py            check
    python test_joining.py --write    write the values again, after a change to the protocol
"""
import json
import pathlib
import sys
import unittest

from winternet import *

FILE = pathlib.Path(__file__).with_name("test-values.json")
NOW = 1800000000


def fixed(n):
    return bytes([n]) * 32


def build():
    owner, admin, tower, radio = (SigningKey(fixed(n)) for n in (1, 2, 3, 4))
    secret, hw = fixed(9), bytes.fromhex("020000000004")
    tag = lambda h: hardware_tag(secret, bytes.fromhex(h))
    admin_key = make_key(owner, owner.public, admin.public, tag("020000000002"), RADIO, ADMIN, "Admin", 2, NOW)
    tower_cred = credential(make_key(owner, owner.public, tower.public, tag("020000000003"), TOWER, 0, "Tower", 3, NOW))
    cred = credential(make_key(admin, owner.public, radio.public, hardware_tag(secret, hw), RADIO, USER, "Radio", 4, NOW),
                      admin_key)
    ban = make_notice(admin, owner.public, BAN, permanent_id(radio.public), hardware_tag(secret, hw), NOW, 1, "test", 0,
                      admin_key)
    j = Join(owner.public, radio, hw, cred, once=OneTimeKey(fixed(5)))
    hello = j.hello()
    reply = tower_reply(owner.public, tower, tower_cred, hello, OneTimeKey(fixed(6)))
    proof = j.on_reply(reply, NOW)
    answer = seal(j._k("answer"), j.T, b"\x00" + blob(b""))
    assert j.on_answer(answer, NOW) == (JOINED, b"")
    there, back, context = j.session()
    values = {
        "owner_secret": fixed(1), "admin_secret": fixed(2), "tower_secret": fixed(3), "radio_secret": fixed(4),
        "radio_one_time_secret": fixed(5), "tower_one_time_secret": fixed(6), "hardware_secret": secret,
        "radio_hardware_id": hw, "owner_public": owner.public, "radio_public": radio.public,
        "radio_permanent_id": permanent_id(radio.public), "network_id": network_id(owner.public),
        "radio_hardware_tag": hardware_tag(secret, hw), "tower_credential": tower_cred, "radio_credential": cred,
        "ban_notice": ban, "hello": hello, "reply": reply, "proof": proof, "answer": answer,
        "radio_to_tower_key": there, "tower_to_radio_key": back, "context": context}
    out = {"note": "Made-up keys for testing only. Never use them on a real network.", "time": NOW,
           "radio_request_code": request_code(radio.public)}
    out.update({k: v.hex() for k, v in values.items()})
    return out


class Joining(unittest.TestCase):
    def test_values(self):
        self.assertEqual(build(), json.loads(FILE.read_text()))

    def test_altered_keys_are_refused(self):
        v = json.loads(FILE.read_text())
        owner, good = bytes.fromhex(v["owner_public"]), bytes.fromhex(v["radio_credential"])
        check_key(owner, *read_credential(good), NOW)
        for i in range(len(good)):
            bad = good[:i] + bytes([good[i] ^ 0x41]) + good[i + 1:]
            with self.assertRaises(Refused, msg=f"byte {i}"):
                check_key(owner, *read_credential(bad), NOW)

    def test_altered_reply_is_refused(self):
        v = json.loads(FILE.read_text())
        good = bytes.fromhex(v["reply"])
        for i in range(len(good)):
            j = Join(bytes.fromhex(v["owner_public"]), SigningKey(fixed(4)), bytes(6), once=OneTimeKey(fixed(5)))
            j.hello()
            with self.assertRaises(Refused, msg=f"byte {i}"):
                j.on_reply(good[:i] + bytes([good[i] ^ 1]) + good[i + 1:], NOW)


if __name__ == "__main__":
    if "--write" in sys.argv:
        FILE.write_text(json.dumps(build(), indent=2) + "\n", newline="\n")
    else:
        unittest.main()
