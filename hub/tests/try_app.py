"""The ham program against the client library for MeshCore radios (pip install meshcore), over real
network connections. Run: python tests/try_app.py"""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

from meshcore import EventType, MeshCore
from pretend import Person, World
from winternet_hub import contacts, meshcore

HERE = os.path.dirname(os.path.abspath(__file__))
w = World("meshcore", "ham")
direwolf = socket.create_server(("127.0.0.1", 0))
with socket.create_server(("127.0.0.1", 0)) as s:
    port = s.getsockname()[1]
folder = tempfile.TemporaryDirectory()
program = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "ham.py"), "ve7bbb", "--listen", "127.0.0.1", "--port", str(port),
                            "--direwolf", str(direwolf.getsockname()[1]), "--contacts", os.path.join(folder.name, "c.json")])
air, _ = direwolf.accept()
lock, ana, ham = threading.Lock(), Person("Ana", w.radios[0].hear), contacts.ham_key("VE7BBB").public
ana.stamp = int(time.time())
ana.announce()


class Other:
    def to_hub(self, data):
        air.sendall(data)


w.radios[1].nearby = [Other()]


def receive():
    try:
        return air.recv(4096)
    except OSError:
        return b""


def listen():
    while data := receive():
        with lock:
            w.radios[1].to_hub(data)


def tick():
    answered, start, first = 0, time.monotonic(), w.clock.t
    while True:
        time.sleep(0.05)
        with lock:
            w.clock.t = first + time.monotonic() - start
            w.hub.tick()
            packets = [p for _, _, p in w.radios[0].air]
            for kind, plain, _ in ana.opened(packets[answered:], ham):
                if kind == meshcore.PRIVATE_TEXT:
                    ana.confirms(plain, ham)
            answered = len(packets)


threading.Thread(target=listen, daemon=True).start()
threading.Thread(target=tick, daemon=True).start()


def do(what, *args):
    with lock:
        return what(*args)


def letters():
    return ana.letters([p for _, _, p in w.radios[0].air], ham)


async def until(what, seconds=70):
    end = time.time() + seconds
    while not await what():
        assert time.time() < end, "took too long"
        await asyncio.sleep(0.2)


async def app():
    mc = await MeshCore.create_tcp("127.0.0.1", port)
    assert mc.self_info["name"] == "VE7BBB", mc.self_info
    assert (await mc.commands.send_device_query()).type == EventType.DEVICE_INFO
    channel = await mc.commands.get_channel(0)
    assert channel.payload["channel_name"] == "Public", channel

    async def ana_is_there():
        await mc.commands.get_contacts()
        return mc.get_contact_by_name("Ana")
    await until(ana_is_there)
    got = []

    async def keep(event):
        got.append(event.payload)
    mc.subscribe(EventType.CONTACT_MSG_RECV, keep)
    mc.subscribe(EventType.CHANNEL_MSG_RECV, keep)
    await mc.start_auto_message_fetching()

    sent = await mc.commands.send_msg(mc.get_contact_by_name("Ana"), "hello Ana")
    assert sent.type == EventType.MSG_SENT, sent
    assert await mc.wait_for_event(EventType.ACK, {"code": sent.payload["expected_ack"].hex()}, timeout=20)
    assert do(letters) == ["hello Ana"], do(letters)

    assert (await mc.commands.send_chan_msg(0, "hello all")).type == EventType.OK
    do(w.radios[0].says, "Ana: morning")

    async def morning():
        return any(m["text"] == "Ana: morning" for m in got) and "VE7BBB: hello all" in do(w.radios[0].texts)
    await until(morning)

    do(ana.writes, ham, "can I write?")

    async def warned():
        return any(x.startswith("Not sent yet") for x in do(letters))
    await until(warned)
    await asyncio.sleep(1)
    do(ana.writes, ham, "yes I can")

    async def private():
        return any(m["text"] == "yes I can" and m["pubkey_prefix"] == mc.get_contact_by_name("Ana")["public_key"][:12] for m in got)
    await until(private)
    assert not any("can I" in m["text"] for m in got), got
    await mc.disconnect()


try:
    asyncio.run(asyncio.wait_for(app(), 100))
finally:
    program.kill()
print("Good: MeshCore's client library works with the ham program.")
