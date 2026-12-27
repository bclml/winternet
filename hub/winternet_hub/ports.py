"""Opens USB ports and local network connections, and opens them again when they come back."""
import errno
import glob
import os
import select
import socket

from .question import Question


class Port:
    """One connection. Nothing here waits."""

    def __init__(self, link):
        self.link, self.fd, self.out, self.retry_at, self.connecting = link, None, bytearray(), 0, False
        self.sock = None
        link.write = self.out.extend

    def fileno(self):
        return self.fd

    def open(self, hub):
        kind, where, extra = self.link.address()
        self.retry_at = hub.now + 5
        self.out.clear()
        try:
            if kind == "tcp":
                self.sock = socket.socket()
                self.sock.setblocking(False)
                code = self.sock.connect_ex((where, extra))
                if code not in (0, errno.EINPROGRESS, errno.EWOULDBLOCK):
                    raise OSError(code, os.strerror(code))
                self.fd, self.connecting = self.sock.fileno(), True
                return
            self.fd = open_serial(where, extra)
        except OSError as e:
            self.close(hub, e)
            return
        hub.opened(self.link)

    def connected(self, hub):
        self.connecting = False
        code = self.sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if code:
            self.close(hub, OSError(code, os.strerror(code)))
        else:
            hub.opened(self.link)

    def close(self, hub, why):
        if self.sock:
            self.sock.close()
        elif self.fd is not None:
            os.close(self.fd)
        self.fd = self.sock = None
        self.connecting = False
        hub.closed(self.link)
        self.link.problem(f"not connected: {why.strerror or why}")

    def read(self, hub):
        try:
            data = self.sock.recv(4096) if self.sock else os.read(self.fd, 4096)
            if not data:
                raise OSError(errno.EPIPE, "the connection closed")
        except BlockingIOError:
            return
        except OSError as e:
            self.close(hub, e)
            return
        self.link.read(data)

    def flush(self, hub):
        try:
            sent = self.sock.send(self.out) if self.sock else os.write(self.fd, self.out)
            del self.out[:sent]
        except BlockingIOError:
            pass
        except OSError as e:
            self.close(hub, e)


def open_serial(path, speed):
    """8 data bits, no parity, 1 stop bit, no flow control."""
    import fcntl
    import struct
    import termios
    rate = getattr(termios, f"B{speed}", None)
    if rate is None:
        raise OSError(errno.EINVAL, f"{speed} is not a usual serial speed")
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        cc = termios.tcgetattr(fd)[6]
        cc[termios.VMIN], cc[termios.VTIME] = 1, 0
        # Without HUPCL, so that closing the port doesn't restart the radio.
        termios.tcsetattr(fd, termios.TCSANOW, [0, 0, termios.CS8 | termios.CREAD | termios.CLOCAL, 0, rate, rate, cc])
        fcntl.ioctl(fd, termios.TIOCEXCL)  # nothing else may open it meanwhile
        if os.path.realpath(path).startswith("/dev/ttyUSB"):
            # On some cables these two wires make a ham radio transmit, or hold a board in reset.
            fcntl.ioctl(fd, termios.TIOCMBIC, struct.pack("I", termios.TIOCM_DTR | termios.TIOCM_RTS))
        termios.tcflush(fd, termios.TCIOFLUSH)
    except termios.error as e:
        os.close(fd)
        raise OSError(*e.args) from None
    return fd


class Finder:
    """Finds radios as they are plugged in, by asking each new USB port what it is."""

    def __init__(self, make, places):
        self.make, self.places = make, places  # make(kind, port) gives a link
        self.seen, self.asking, self.next = set(), [], 0

    def look(self, hub, ports):
        if hub.now >= self.next:
            self.next = hub.now + 3
            there = set(glob.glob(self.places))
            self.seen &= there
            for path in sorted(there - self.seen - {p.link.address()[1] for p in ports}):
                self.seen.add(path)
                question = Question(path)
                question.hub = hub
                self.asking.append((Port(question), hub.now + 20))
                ports.append(self.asking[-1][0])
        for port, until in list(self.asking):
            kind = port.link.kind
            if not kind and hub.now < until:
                if port.fd is not None:
                    port.link.tick()
                continue
            self.asking.remove((port, until))
            if kind:
                port.link = self.make(kind, port.link.set["port"])
                port.link.write = port.out.extend
                hub.add(port.link)
                hub.log(f"Found a {kind} radio")
                if port.fd is not None:
                    hub.opened(port.link)
            else:
                hub.log(f"Not a radio the hub knows: {os.path.basename(port.link.set['port'])}")
                ports.remove(port)
                port.link.problem = lambda text: None
                port.close(hub, OSError(errno.ENODEV, ""))


def run(hub, keep_going=lambda: True, finder=None):
    ports = [Port(link) for link in hub.links]
    while keep_going():
        hub.tick()
        if finder:
            finder.look(hub, ports)
        for p in ports:
            if p.fd is None and hub.now >= p.retry_at:
                p.open(hub)
        live = [p for p in ports if p.fd is not None]
        readable, writable, _ = select.select([p for p in live if not p.connecting],
                                              [p for p in live if p.out or p.connecting], [], 0.1)
        hub.tick()
        for p in writable:
            if p.connecting:
                p.connected(hub)
            elif p.fd is not None:
                p.flush(hub)
        for p in readable:
            if p.fd is not None:
                p.read(hub)
        for p in live:
            if p.fd is not None and len(p.out) > 65536:  # the radio has stopped taking data
                p.close(hub, OSError(errno.ETIMEDOUT, "the radio stopped taking data"))
