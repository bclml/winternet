"""AES-128 for MeshCore's public channels, so that the hub needs nothing but Python itself.

Everyone knows the keys of these channels, so this hides nothing. Don't use it for secrets.
"""


def _tables():
    box, p, q = [0] * 256, 1, 1
    while True:
        p ^= (p << 1) & 0xFF ^ (0x1B if p & 0x80 else 0)
        for n in (1, 2, 4):
            q ^= q << n & 0xFF
        if q & 0x80:
            q ^= 0x09
        box[p] = 0x63 ^ q ^ _turn(q, 1) ^ _turn(q, 2) ^ _turn(q, 3) ^ _turn(q, 4)
        if p == 1:
            break
    box[0] = 0x63
    back = [0] * 256
    for i, v in enumerate(box):
        back[v] = i
    return box, back


def _turn(q, n):
    return (q << n | q >> (8 - n)) & 0xFF


def _times(x, n):
    r = 0
    while n:
        if n & 1:
            r ^= x
        x = (x << 1) & 0xFF ^ (0x1B if x & 0x80 else 0)
        n >>= 1
    return r


_BOX, _BACK = _tables()
_X = {n: [_times(x, n) for x in range(256)] for n in (1, 2, 3, 9, 11, 13, 14)}


def _expand(key):
    k, r = list(key), 1
    for i in range(16, 176, 4):
        t = k[i - 4:i]
        if i % 16 == 0:
            t = [_BOX[t[1]] ^ r, _BOX[t[2]], _BOX[t[3]], _BOX[t[0]]]
            r = _times(r, 2)
        k += [a ^ b for a, b in zip(k[i - 16:i - 12], t)]
    return [k[i:i + 16] for i in range(0, 176, 16)]


def _add(x, k):
    return [a ^ b for a, b in zip(x, k)]


def _mix(x, m):
    return [_X[m[0]][x[c + i]] ^ _X[m[1]][x[c + (i + 1) % 4]] ^ _X[m[2]][x[c + (i + 2) % 4]] ^ _X[m[3]][x[c + (i + 3) % 4]]
            for c in range(0, 16, 4) for i in range(4)]


def encrypt(key, data):
    """Each block of 16 bytes by itself, as MeshCore does."""
    k, out = _expand(key), bytearray()
    for at in range(0, len(data), 16):
        x = _add(data[at:at + 16], k[0])
        for r in range(1, 11):
            x = [_BOX[x[(i + 4 * (i % 4)) % 16]] for i in range(16)]
            x = _add(_mix(x, (2, 3, 1, 1)) if r < 10 else x, k[r])
        out += bytes(x)
    return bytes(out)


def decrypt(key, data):
    k, out = _expand(key), bytearray()
    for at in range(0, len(data), 16):
        x = _add(data[at:at + 16], k[10])
        for r in range(9, -1, -1):
            x = _add([_BACK[x[(i - 4 * (i % 4)) % 16]] for i in range(16)], k[r])
            if r:
                x = _mix(x, (14, 11, 13, 9))
        out += bytes(x)
    return bytes(out)
