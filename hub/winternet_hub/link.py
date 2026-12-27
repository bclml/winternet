"""What every kind of link has in common. To add a new kind, see "Adding a kind of link" in MORE.md."""
from enum import Enum


class SettingsError(Exception):
    """Something in the settings file is wrong. The message is shown to the person who runs the hub."""


class Result(Enum):
    SENT = 1
    RETRY = 2    # not sent, worth trying again
    REFUSED = 3  # not sent, and trying again won't help


class Link:
    """One radio. It turns bytes from the radio into texts for the hub, and texts into bytes.

    The hub calls opened(), closed(), read(), tick() and send(). The link calls
    hub.heard_text(), and hub.done() once for each send(). It never waits or sleeps.
    """
    network = ""             # what kind of network it is
    max_bytes = 0            # the longest text it carries, including who it is from
    shows_time = False       # its texts carry the time they were written
    carries_packets = False  # carries whole MeshCore packets, so names and locked messages pass unchanged
    settings = {"port": "", "messages_per_minute": 6}  # every setting, with its default

    def __init__(self, name, settings):
        self.name = name
        self.set = settings
        self.hub = None               # set by the hub
        self.write = lambda data: None  # set by whatever opens the port
        self.up = False               # True when a text can be sent
        self.other_hubs = tuple(settings.get("other_hubs", ()))
        self._problem = None

    def off(self):
        """Why this link is turned off in the settings, or "" if it is on."""
        return "" if self.set["port"] else "no port is set"

    def address(self):
        """("serial", path, speed) or ("tcp", address, port)."""
        return "serial", self.set["port"], 115200

    def opened(self):
        """The port is open. The radio may still need setting up."""

    def closed(self):
        self.up = False

    def read(self, data):
        raise NotImplementedError

    def tick(self):
        """Called several times a second while the port is open."""

    def send(self, text, stamp):
        """Send one text, no longer than max_bytes. `stamp` is when it was written, in seconds since 1970."""
        raise NotImplementedError

    def send_packet(self, packet):
        """Pass on a whole MeshCore packet, if carries_packets. False if it can't go now."""
        return False

    def problem(self, text):
        """Tell the person who runs the hub what is wrong, once. "" means that all is well."""
        if text != self._problem:
            self._problem = text
            self.hub.log(f"{self.name}: {text or 'ready'}")
