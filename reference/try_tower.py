"""Join a tower program written by someone else, over its standard input and output.

    python try_tower.py path/to/hopcell_tower_lines

The program is part of HopCell's tests: https://github.com/bclml/hopcell
"""
import os
import subprocess
import sys

from winternet import *


def main(program):
    p = subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    line = lambda: p.stdout.readline().strip()

    def ask(word, data):
        p.stdin.write(f"{word} {data.hex()}\n")
        p.stdin.flush()
        return line()

    owner, secret, now = SigningKey(bytes.fromhex(line())), bytes.fromhex(line()), int(line())

    def attempt(key, hardware, cred=None, damage=False):
        j = Join(owner.public, key, hardware, cred, "Radio", "hello")
        proof = j.on_reply(bytes.fromhex(ask("hello", j.hello())), now)
        if damage:
            proof = proof[:-1] + bytes([proof[-1] ^ 1])
        answer = ask("proof", proof)
        if answer == "none":
            return None, b""
        result, new = j.on_answer(bytes.fromhex(answer), now)
        if result == JOINED:
            assert line() == b"".join(j.session()).hex(), "the two sides made different keys"
        return result, new

    def expect(what, got, want):
        print(("ok    " if got == want else "FAIL  ") + what)
        if got != want:
            sys.exit(f"got {got}, wanted {want}")

    admin, hw_a = SigningKey(), os.urandom(6)
    admin_key = make_key(owner, owner.public, admin.public, hardware_tag(secret, hw_a), RADIO, ADMIN, "Admin", 2, now)
    radio, hw = SigningKey(), os.urandom(6)
    tag = hardware_tag(secret, hw)

    expect("a radio with no key waits for an admin", attempt(radio, hw)[0], PENDING)
    cred = credential(make_key(admin, owner.public, radio.public, tag, RADIO, USER, "Radio", 3, now), admin_key)
    expect("the admin approves it", ask("approve", cred), "0")
    expect("it collects its key", attempt(radio, hw), (APPROVED, cred))
    expect("it joins, and both sides hold the same keys", attempt(radio, hw, cred)[0], JOINED)
    expect("a damaged proof gets no answer", attempt(radio, hw, cred, damage=True)[0], None)
    expect("the key fails on another radio", attempt(radio, os.urandom(6), cred)[0], 11)
    expect("a copied key without its secret gets no answer", attempt(SigningKey(), hw, cred)[0], None)
    ban = make_notice(admin, owner.public, BAN, permanent_id(radio.public), tag, now, 1, "test", 0, admin_key)
    expect("the admin bans it", ask("notice", ban), "0")
    expect("it can't join", attempt(radio, hw, cred)[0], BANNED)
    expect("wiped, it can't even ask", attempt(SigningKey(), hw)[0], BANNED)
    lift = make_notice(owner, owner.public, UNBAN, permanent_id(radio.public), tag, now + 1, 1)
    expect("the owner lifts the ban", ask("notice", lift), "0")
    expect("it joins again", attempt(radio, hw, cred)[0], JOINED)
    p.stdin.close()
    p.wait(5)


main(sys.argv[1])
