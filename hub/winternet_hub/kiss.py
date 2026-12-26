"""KISS: how packets are wrapped on the wire to a radio modem."""
FEND, FESC, TFEND, TFESC = 0xC0, 0xDB, 0xDC, 0xDD


def frame(kind, body):
    body = bytes(body).replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc")
    return bytes([FEND, kind]) + body + bytes([FEND])


class Reader:
    """Gives back whole frames, however the bytes arrive."""

    def __init__(self, longest=1100):
        self.longest = longest
        self.clear()

    def clear(self):
        self._in, self._escaped, self._bad = bytearray(), False, False

    def feed(self, data):
        frames = []
        for c in data:
            if c == FEND:
                if self._in and not self._bad:
                    frames.append(bytes(self._in))
                self.clear()
            elif self._escaped:
                self._in.append({TFEND: FEND, TFESC: FESC}.get(c, c))
                self._escaped = False
            elif c == FESC:
                self._escaped = True
            elif len(self._in) < self.longest:
                self._in.append(c)
            else:
                self._bad = True
        return frames
