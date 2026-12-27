"""Ed25519 keys as MeshCore uses them: signing (RFC 8032), and a secret shared by two people.

Only for the contacts that stand for hams. Their keys are made from their call signs and are no
secret, so this doesn't try to hide how long it takes.
"""
import hashlib

P = 2 ** 255 - 19
Q = 2 ** 252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, P - 2, P) % P
ROOT = pow(2, (P - 1) // 4, P)
ZERO = (0, 1, 1, 0)


def _add(a, b):
    m, n = (a[1] - a[0]) * (b[1] - b[0]) % P, (a[1] + a[0]) * (b[1] + b[0]) % P
    s, t = 2 * a[3] * b[3] * D % P, 2 * a[2] * b[2] % P
    e, f, g, h = n - m, t - s, t + s, n + m
    return e * f % P, g * h % P, f * g % P, e * h % P


def _times(n, point):
    out = ZERO
    while n:
        if n & 1:
            out = _add(out, point)
        point = _add(point, point)
        n >>= 1
    return out


def _pack(a):
    z = pow(a[2], P - 2, P)
    return (a[1] * z % P | (a[0] * z % P & 1) << 255).to_bytes(32, "little")


def _unpack(key):
    n = int.from_bytes(key, "little")
    y, odd = n & (1 << 255) - 1, n >> 255
    if y >= P:
        return None
    square = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    x = pow(square, (P + 3) // 8, P)
    if (x * x - square) % P:
        x = x * ROOT % P
    if (x * x - square) % P or not x:
        return None
    if x & 1 != odd:
        x = P - x
    return x, y, 1, x * y % P


BASE = _unpack((4 * pow(5, P - 2, P) % P).to_bytes(32, "little"))


def _number(*parts):
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little")


class Key:
    def __init__(self, seed):
        h = hashlib.sha512(seed).digest()
        self.secret = int.from_bytes(h[:32], "little") & (1 << 254) - 8 | 1 << 254
        self.prefix = h[32:]
        self.public = _pack(_times(self.secret, BASE))

    def sign(self, data):
        r = _number(self.prefix, data) % Q
        start = _pack(_times(r, BASE))
        return start + ((r + _number(start, self.public, data) * self.secret) % Q).to_bytes(32, "little")

    def shared(self, public):
        """The 32 bytes that only these two can work out (X25519), or None if the key is bad."""
        point = _unpack(public)
        x, y, z, _ = _times(self.secret, point) if point else ZERO
        if not x:
            return None
        return ((z + y) * pow(z - y, P - 2, P) % P).to_bytes(32, "little")


def signed_by(public, data, signature):
    point, start, s = _unpack(public), _unpack(signature[:32]), int.from_bytes(signature[32:], "little")
    if not point or not start or s >= Q:
        return False
    a, b = _times(s, BASE), _add(start, _times(_number(signature[:32], public, data) % Q, point))
    return (a[0] * b[2] - b[0] * a[2]) % P == 0 and (a[1] * b[2] - b[1] * a[2]) % P == 0
