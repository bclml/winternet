import os
import signal
import sys

from . import VERSION, ports
from .contacts import Contacts
from .hub import Hub
from .link import SettingsError
from .settings import load

DEFAULT = "/etc/winternet-hub.toml"
USE = f"Use: python3 -m winternet_hub [--check] [settings file]\nWithout a file it reads {DEFAULT}. --check only checks the settings."


def say(text):
    print(text, flush=True)


def main(args):
    check = "--check" in args
    args = [a for a in args if a != "--check"]
    if len(args) > 1 or any(a.startswith("-") for a in args):
        say(USE)
        return 2
    try:
        links, notes, hold, make = load(args[0] if args else DEFAULT)
    except SettingsError as e:
        say(f"Settings: {e}")
        return 78
    say(f"Winternet hub {VERSION}")
    for note in notes:
        say(note)
    for link in links:
        say(f"{link.name}: on, {link.address()[1]}")
    if not make and len(links) < 2:
        say("Settings: a hub needs at least two links turned on.")
        return 78
    if check:
        return 0
    finder = None
    if make:
        say("Looking for radios. Plug them in now if you haven't.")
        finder = ports.Finder(make, os.environ.get("WINTERNET_HUB_PORTS", "/dev/serial/by-id/*"))
    running = [True]
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: running.clear())
    hub = Hub(links, hold, say)
    ham = next((link for link in links if link.network == "ham"), None)
    if ham:
        folder = os.environ.get("STATE_DIRECTORY")  # systemd makes it
        hub.contacts = Contacts(hub, ham, folder and os.path.join(folder, "contacts.json"))
    ports.run(hub, lambda: running, finder)
    if ham:
        hub.contacts.save()
    say("Stopped.")
    return 0


sys.exit(main(sys.argv[1:]))
