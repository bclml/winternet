"""The whole program, as it runs on the Pi, with pretend radios on real ports. Linux only.

Run: python tests/test_service.py
With --find nothing is in the settings. With --installed it checks the service that install.sh set up, instead of starting the program itself."""
import os
import pty
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tty
import types

from pretend import HopCell, Modem, Tnc


class Usb:
    """A pretend USB port, with a pretend radio behind it."""

    def __init__(self, kind):
        self.master, side = pty.openpty()
        tty.setraw(side)
        self.path = os.ttyname(side)
        self.radio = kind(lambda data: os.write(self.master, data))
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            try:
                self.radio.feed(os.read(self.master, 4096))
            except OSError:
                time.sleep(0.05)  # nobody has the port open


class Direwolf:
    def __init__(self):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.link, self.visits = None, 0
        self.radio = Tnc(lambda data: self.link.sendall(data))
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            self.link, _ = self.server.accept()
            self.visits += 1
            while data := self.link.recv(4096):
                self.radio.feed(data)


def wait(what, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return
        time.sleep(0.05)
    raise SystemExit(f"Took too long: {what.__name__}")


installed = "--installed" in sys.argv
mesh, hop, tnc = Usb(Modem), Usb(HopCell), Direwolf()
listed = f"""
[[link]]
type = "ham"
callsign = "VE7AAA"
tcp_port = {tnc.port}
messages_per_minute = 60
[[link]]
type = "meshcore"
port = "{mesh.path}"
messages_per_minute = 60
"""
if not installed:  # the installed service has its own user, who can't open this user's pretend USB ports
    listed += f'[[link]]\ntype = "hopcell"\nport = "{hop.path}"\nmessages_per_minute = 60\n'
find = "--find" in sys.argv  # radios are found by themselves, with nothing in the settings
settings = "" if find else listed
places = tempfile.TemporaryDirectory()
if find:
    for i, usb in enumerate((mesh, hop, Usb(lambda to_hub: types.SimpleNamespace(feed=lambda data: None)))):
        os.symlink(usb.path, os.path.join(places.name, f"radio{i}"))
    os.environ["WINTERNET_HUB_PORTS"] = places.name + "/*"
if installed:
    subprocess.run(["sudo", "tee", "/etc/winternet-hub.toml"], input=settings.encode(), stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["sudo", "chmod", "666", mesh.path], check=True)
    subprocess.run(["sudo", "systemctl", "restart", "winternet-hub"], check=True)
else:
    file = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
    file.write(settings)
    file.close()
    program = subprocess.Popen([sys.executable, "-m", "winternet_hub", file.name],
                               cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def direwolf_connected(): return tnc.link
def ham_reached_meshcore(): return "VE7BBB @ ham: hello" in mesh.radio.texts()
def ham_reached_hopcell(): return "VE7BBB @ ham: hello" in hop.radio.sent
def meshcore_reached_ham(): return "Ana @ meshcore: hello" in tnc.radio.texts()
def hopcell_reached_both(): return all("Ben @ hopcell: hello" in t for t in (tnc.radio.texts(), mesh.radio.texts()))
def direwolf_connected_again(): return tnc.visits == 2
def late_text_reached_ham(): return "Ana @ meshcore: late" in tnc.radio.texts()


if find:
    def meshcore_reached_hopcell(): return "Ana @ meshcore: hello" in hop.radio.sent
    def hopcell_reached_meshcore(): return "Ben @ hopcell: hello" in mesh.radio.texts()
    def both_found(): return mesh.radio.radio[:4] == (910525000).to_bytes(4, "little") and hop.radio.commands.count("status") > 1
    try:
        wait(both_found)
        time.sleep(1)
        mesh.radio.says("Ana: hello")
        hop.radio.says("Ben", "hello")
        wait(meshcore_reached_hopcell)
        wait(hopcell_reached_meshcore)
        program.terminate()
        assert program.wait(5) == 0
    finally:
        program.kill()
    print("Good: the hub found the radios by itself.")
    sys.exit()

try:
    wait(direwolf_connected)
    tnc.radio.says("VE7BBB", "hello")
    wait(ham_reached_meshcore)
    mesh.radio.says("Ana: hello")
    wait(meshcore_reached_ham)
    if not installed:
        wait(ham_reached_hopcell)
        hop.radio.says("Ben", "hello")
        wait(hopcell_reached_both)
    tnc.link.shutdown(socket.SHUT_RDWR)  # Direwolf restarts
    mesh.radio.says("Ana: late")
    wait(direwolf_connected_again)
    wait(late_text_reached_ham)
    if not installed:
        program.terminate()
        assert program.wait(5) == 0
finally:
    if not installed:
        program.kill()
        os.unlink(file.name)
print("Good: the program relayed between pretend radios on real ports.")
