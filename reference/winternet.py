"""Winternet protocol version 1, sections 1 to 7 of PROTOCOL.md, written for reading.

Needs the "cryptography" package. For checking other programs, not for real use.
"""
import hashlib
import os
import struct
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

RADIO, TOWER = 1, 2
USER, ANNOUNCER, BROADCASTER, OPERATOR, ADMIN = 1, 2, 3, 4, 5
REMOVE, BAN, UNBAN, REVOKE, RESTORE = 1, 2, 3, 4, 5
JOINED, BANNED, PENDING, APPROVED = 0, 10, 13, 16
SLACK = 600


class Refused(Exception):
    pass


# --- 1. Conventions ---

def label(name, data):
    return name.encode("ascii") + b"\0" + data


def H(name, data):
    return hashlib.blake2b(label(name, data), digest_size=32).digest()


def K(key, name, data):
    return hashlib.blake2b(label(name, data), digest_size=32, key=key).digest()


def seal(key, context, data):
    return ChaCha20Poly1305(key).encrypt(bytes(12), data, context)


def unseal(key, context, data):
    try:
        return ChaCha20Poly1305(key).decrypt(bytes(12), data, context)
    except InvalidTag:
        raise Refused("can't be opened")


def text(s):
    b = s.encode("utf-8")
    return bytes([len(b)]) + b


def blob(b):
    return struct.pack(">H", len(b)) + b


class Reader:
    def __init__(self, data):
        self.data = data

    def take(self, n):
        if n > len(self.data):
            raise Refused("too short")
        out, self.data = self.data[:n], self.data[n:]
        return out

    def number(self, n):
        return int.from_bytes(self.take(n), "big")

    def text(self, most):
        n = self.number(1)
        if n > most:
            raise Refused("text too long")
        return self.take(n)

    def blob(self):
        return self.take(self.number(2))

    def end(self):
        if self.data:
            raise Refused("bytes left over")


# --- 2. Identities ---

class SigningKey:
    def __init__(self, seed=None):
        self._key = Ed25519PrivateKey.from_private_bytes(seed or os.urandom(32))
        self.public = self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    def sign(self, name, data):
        return self._key.sign(label(name, data))


def check_signature(public, name, data, signature):
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, label(name, data))
    except InvalidSignature:
        raise Refused("bad signature")


def permanent_id(public):
    return hashlib.sha256(public).digest()[:16]


def network_id(owner):
    return H("Winternet network", owner)[:16]


def hardware_tag(secret, hardware):
    return K(secret, "Winternet hardware", hardware)[:16]


def request_code(public):
    letters = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    c = "".join(letters[b & 31] for b in H("Winternet request code", public)[:10])
    return c[:5] + "-" + c[5:]


# --- 3. Network key ---

@dataclass
class NetworkKey:
    role: int
    level: int
    network: bytes
    public: bytes
    tag: bytes
    number: int
    issued: int
    expires: int
    issuer: bytes
    name: bytes
    signature: bytes = b""

    def body(self):
        return (bytes([1, self.role, self.level]) + self.network + self.public + self.tag +
                struct.pack(">HII", self.number, self.issued, self.expires) + self.issuer +
                bytes([len(self.name)]) + self.name)

    def encode(self):
        return self.body() + self.signature

    @staticmethod
    def decode(data):
        r = Reader(data)
        if r.number(1) != 1:
            raise Refused("unknown version")
        role, level = r.number(1), r.number(1)
        if role not in (1, 2) or level > 5:
            raise Refused("unknown role or level")
        k = NetworkKey(role, level, r.take(16), r.take(32), r.take(16), r.number(2), r.number(4), r.number(4),
                       r.take(16), r.text(24), r.take(64))
        r.end()
        return k


def credential(key, admin_key=None):
    return blob(key.encode()) + blob(admin_key.encode() if admin_key else b"")


def read_credential(data):
    r = Reader(data)
    key, admin = r.blob(), r.blob()
    r.end()
    return NetworkKey.decode(key), NetworkKey.decode(admin) if admin else None


def make_key(signer, owner, public, tag, role, level, name, number, issued, days=365):
    k = NetworkKey(role, level, network_id(owner), public, tag, number, issued, issued + days * 86400,
                   permanent_id(signer.public), name.encode("utf-8"))
    k.signature = signer.sign("Winternet pass v1", k.body())
    return k


def check_key(owner, key, admin, now):
    """Rules 1 to 5. Bans and removals (6 and 7) need the tower's notices."""
    if not now:
        raise Refused("date not known")
    if key.network != network_id(owner):
        raise Refused("wrong network")
    signer = owner
    if admin:
        if admin.network != key.network or (admin.role, admin.level) != (RADIO, ADMIN):
            raise Refused("signer is not an admin")
        if admin.issuer != permanent_id(owner):
            raise Refused("admin not appointed by the owner")
        check_signature(owner, "Winternet pass v1", admin.body(), admin.signature)
        if not admin.issued <= key.issued <= admin.expires:
            raise Refused("signer was not an admin then")
        signer = admin.public
    if key.issuer != permanent_id(signer):
        raise Refused("wrong signer")
    check_signature(signer, "Winternet pass v1", key.body(), key.signature)
    if (key.role == TOWER) != (key.level == 0) or (key.level == ADMIN and admin):
        raise Refused("not allowed")
    if key.issued > now + SLACK or now >= key.expires:
        raise Refused("not valid now")


# --- 4. Notices ---

def make_notice(signer, owner, action, person, tag, issued, number, reason="", until=0, admin_key=None):
    body = (bytes([1, action]) + network_id(owner) + person + tag + struct.pack(">III", issued, number, until) +
            permanent_id(signer.public) + text(reason))
    return body + signer.sign("Winternet notice v1", body) + blob(admin_key.encode() if admin_key else b"")


# --- 5. Joining a tower ---

def mix(T, data):
    return H("Winternet join transcript", T + data)


class OneTimeKey:
    def __init__(self, secret=None):
        self._key = X25519PrivateKey.from_private_bytes(secret or os.urandom(32))
        self.public = self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    def shared(self, other):
        try:
            return self._key.exchange(X25519PublicKey.from_public_bytes(other))
        except ValueError:  # all zeros
            raise Refused("useless key")


class Join:
    """The radio's side of one attempt."""

    def __init__(self, owner, key, hardware, cred=None, name="", note="", once=None):
        self.owner, self.key, self.hardware, self.cred = owner, key, hardware, cred
        self.name, self.note = name, note
        self.once = once or OneTimeKey()

    def _k(self, use):
        return K(self.base, use, self.T)

    def hello(self):
        self._hello = b"\x01" + network_id(self.owner) + self.once.public
        return self._hello

    def on_reply(self, reply, now):
        theirs, sealed = reply[:32], reply[32:]
        self.T = mix(mix(bytes(32), self._hello), theirs)
        self.base = K(self.once.shared(theirs), "Winternet join base", self.T)
        r = Reader(unseal(self._k("reply"), self.T, sealed))
        cred, signature = r.blob(), r.take(64)
        r.end()
        tower, admin = read_credential(cred)
        check_key(self.owner, tower, admin, now)
        if tower.role != TOWER:
            raise Refused("not a tower")
        check_signature(tower.public, "Winternet join tower v1", mix(self.T, cred), signature)
        self.T = mix(self.T, sealed)

        if self.cred:
            body = b"\x01" + self.hardware + blob(self.cred)
        else:
            body = b"\x02" + self.hardware + self.key.public + text(self.name) + text(self.note)
        out = seal(self._k("proof"), self.T, body + self.key.sign("Winternet join radio v1", mix(self.T, body)))
        self.T = mix(self.T, out)
        return out

    def on_answer(self, answer, now):
        r = Reader(unseal(self._k("answer"), self.T, answer))
        result, cred = r.number(1), r.blob()
        r.end()
        if result == APPROVED:
            key, admin = read_credential(cred)
            if key.public != self.key.public:
                raise Refused("key is for another radio")
            check_key(self.owner, key, admin, now)
        return result, cred

    def session(self):
        return self._k("radio to tower"), self._k("tower to radio"), self.T


def tower_reply(owner, tower_key, cred, hello, once=None):
    """The tower's first step, enough for a radio to check itself against."""
    once = once or OneTimeKey()
    if len(hello) != 49 or hello[:17] != b"\x01" + network_id(owner):
        raise Refused("not for this network")
    T = mix(mix(bytes(32), hello), once.public)
    base = K(once.shared(hello[17:]), "Winternet join base", T)
    signature = tower_key.sign("Winternet join tower v1", mix(T, cred))
    return once.public + seal(K(base, "reply", T), T, blob(cred) + signature)
