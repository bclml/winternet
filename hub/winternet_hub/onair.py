"""What the hub and the ham program say to each other over ham radio. All of it is plain text that
anyone can read, as the law requires.

    hello                              to everyone. "~" goes in front if it starts like one of those below
    ?people                            please tell me who is there
    !people a1b2c3 Ana; ham VE7CCC     the hub's answer. a1b2c3 is the start of Ana's MeshCore key
    @[Ana a1b2c3] hello {4f2a          from a ham to a person. 4f2a is the message's number
    [Ana a1b2c3]: @VE7BBB hello {4f2a  from a person to a ham
    @VE7CCC hello {4f2a                from a ham to a ham
    !VE7BBB ack4f2a                    it arrived. "rej" if it didn't

Hams without the program can type @Ana hello.
"""
import hashlib
import re

CALL = r"[A-Z0-9]{3,6}(?:-\d{1,2})?"
END = r"(?P<text>.*?)(?: \{(?P<number>[0-9a-f]{4}))?"
ANSWER = re.compile(rf"!(?P<call>{CALL}) (?P<what>ack|rej)(?P<number>[0-9a-f]{{4}})")
TO_PERSON = re.compile(rf"@\[(?P<name>.+?) (?P<id>[0-9a-f]{{6}})\] {END}")
FROM_PERSON = re.compile(rf"\[(?P<name>.+?) (?P<id>[0-9a-f]{{6}})\]: @(?P<call>{CALL}) {END}")
TO_HAM = re.compile(rf"@(?=\S*\d)(?=\S*[A-Z])(?P<call>{CALL}) {END}")
ASK, PEOPLE = "?people", "!people "
SPECIAL = "!?@[~"


def number(*parts):
    return hashlib.sha256("\n".join(map(str, parts)).encode()).hexdigest()[:4]


def plain_name(name):
    """A name that can't be mistaken for anything else in these texts."""
    return name.replace("[", "(").replace("]", ")").replace(";", ",")


def to_everyone(text):
    return "~" + text if text[0] in SPECIAL else text


def people(entries, room):
    """`entries` are (id, name). Gives as many texts as it takes."""
    out, line = [], ""
    for id, name in entries:
        entry = f"{id} {plain_name(name)}"
        if line and len((PEOPLE + line + "; " + entry).encode()) > room:
            out.append(PEOPLE + line)
            line = ""
        line += ("; " if line else "") + entry
    return out + [PEOPLE + line] if line else out


def read_people(text):
    for entry in text[len(PEOPLE):].split(";"):
        id, _, name = entry.strip().partition(" ")
        if name and (re.fullmatch("[0-9a-f]{6}", id) or id == "ham" and re.fullmatch(CALL, name)):
            yield id, name
