# More about the hub

You don't need this page to [set up a hub](SETUP.md).

## Settings

The hub works without changing any. They are in `/etc/winternet-hub.toml`. After a change, type `sudo systemctl restart winternet-hub`.

| Setting | What it does |
|---|---|
| `callsign` | Turns on ham radio |
| `channel` | The MeshCore channel: `"Public"`, or one that anyone can join by name, such as `"#winternet"`. Private channels are refused |
| `hold_hours` | How long to keep messages for a radio that is unplugged or out of reach. Normally 1, up to 24 |

**The HopCell radio needs the right time.** The hub gives it once the Pi has got the time from a network. If the Pi never has internet, use a HopCell radio with GPS, or `give_time` below if the Pi has a clock chip.

### Setting up each radio by hand

Only for unusual cases, such as other LoRa settings. List every radio, because the hub then stops looking for them itself:

```toml
[[link]]
type = "meshcore"
port = "/dev/serial/by-id/usb-..."   # from: ls /dev/serial/by-id/
khz = 910525                         # only 902000 to 928000 is accepted
bandwidth_hz = 62500
spreading = 7
coding = 5
power_dbm = 22
airtime_percent = 10                 # the most of the time it may transmit

[[link]]
type = "hopcell"
port = "/dev/serial/by-id/usb-..."
give_time = true                     # only if the Pi's clock is always right
other_hubs = ["North hub"]           # other hubs whose messages you pass on

[[link]]
type = "ham"
callsign = ""
tcp_port = 8001                      # Direwolf's. Or use port and speed for a modem on USB
other_hubs = []                      # call signs
```

Every link can also have a `name` and `messages_per_minute`.

## The MeshCore radio's firmware

It is MeshCore's own "KISS modem" program, version 1.19.0, unchanged. MeshCore doesn't offer it as a download, so we built it. We have not tried it on a radio. It replaces what was on the board, so the board stops working with the MeshCore phone app until you put MeshCore's usual firmware back. To build it yourself with [PlatformIO](https://platformio.org/install/cli):

```sh
git clone --branch companion-v1.19.0 https://github.com/meshcore-dev/MeshCore.git
cd MeshCore
pio run -e RAK_4631_kiss_modem -t create_uf2
```

## Ham radio

**Ask the regulator (ISED) before turning this on**, and read [Ham radio in Canada](https://github.com/bclml/winternet/blob/main/CONNECTIONS.md#ham-radio-in-canada).

The installer asks for your call sign. The hub then uses [Direwolf](https://github.com/wb2osz/direwolf) running on the same Pi.

- A certified ham must be responsible for it. The hub sends that person's call sign with every message.
- Use a frequency above 29.5 MHz. Below that, the operator must approve each message from someone without the right certificate, and the hub can't ask.
- Don't use the APRS frequency, 144.390 MHz.
- Nothing encrypted ever goes out. That is not allowed on ham radio.
- When looking for radios, the hub briefly opens each new USB port. Unplug a push-to-talk cable, or turn that radio off, while you plug in others.

In `direwolf.conf` you need your sound device, your push-to-talk method and these lines. Leave out every `IG...` line, because those use the internet.

```
MYCALL your call sign
MODEM 1200
KISSPORT 8001
```

Hams reach the hub by sending an unnumbered (UI) text packet addressed to `WNET`. The hub ignores all other packets.

### Hams as contacts

- After a ham is heard, they appear as a contact on MeshCore and HopCell, under their call sign.
- The first time someone writes to them, the hub answers that ham radio is public and sends nothing. If the person writes again, it goes out in plain text.
- Hams use the MeshCore app too, with the [ham program](HAM.md). They tap a contact and write, like everyone else. If a message can't reach the ham, the person is told.
- A ham without the program can type `@Ana hello`. This works if the hub has heard exactly one Ana. If it knows nobody by that name, or more than one, **the message goes to everyone**. Nobody can tell whether such a ham received an answer.
- The hub sends hams the names of up to 60 people it has heard most recently, so that they show up as contacts. **Those names go out over ham radio.**
- What the hub and the ham program say to each other is described in [onair.py](winternet_hub/onair.py). It is all plain text.
- Anyone can pretend to be a ham contact, just as anyone can use a false call sign on the air. The contact's key is made from the call sign, so that every hub shows the same one.
- The hub remembers the names and public keys of people it has heard, in `/var/lib/winternet-hub`.

## What the hub does with messages

- Passes whole MeshCore packets between its MeshCore and HopCell radios, unchanged. Private messages and private channels stay locked, and the hub can't read them.
- Shows the sender's own name: `VE7ABC: hello`. It doesn't show which network they are on, and it can't check names from MeshCore or ham radio, because those networks don't.
- Cuts long messages into numbered parts. HopCell takes 133 bytes at a time, names included.
- Drops repeats. Two hubs in one city can work side by side.
- Limits each person to 6 messages a minute.
- Puts HopCell emergency texts first.
- Can also join two MeshCore areas or settings that can't hear each other. Add a second `[[link]]` with `type = "meshcore"` and a `name`.

## What it can't do yet

- Voice.
- Carry direct messages to HopCell 1.0.2 or older. It has no way to take them from a hub.
- Hold a private message for someone out of reach. Their app shows that it wasn't delivered.
- Check a key from an admin. For now, anyone can run a hub.
- Keep waiting messages through a restart.
- Tell apart two identical messages from one name within a minute, or on two networks within 10 minutes. The second is dropped.

## Removing it

```sh
sudo systemctl disable --now winternet-hub
sudo rm -r /opt/winternet-hub /etc/systemd/system/winternet-hub.service /etc/winternet-hub.toml /var/lib/private/winternet-hub /var/lib/winternet-hub
```

## For developers

The program is plain Python, with nothing else to install. These run without radios, from the [repository](https://github.com/bclml/winternet):

| Command | What it checks |
|---|---|
| `python hub/tests/test_hub.py` | Everything, with pretend radios and a pretend clock |
| `python hub/tests/test_service.py` | The whole program on pretend USB ports. Linux only. Add `--find` to check that it finds radios |
| `python hub/tests/try_app.py` | The ham program against the [client library](https://pypi.org/project/meshcore/) for MeshCore radios. Needs `pip install meshcore` |
| `python hub/tests/try_hopcell.py <program>` | The hub against HopCell's own radio program, built from `hub/tests/CMakeLists.txt` |

**Adding a kind of link:** copy `hub/winternet_hub/ham.py`, the shortest one. Make a class based on `Link` ([link.py](winternet_hub/link.py) explains each part), then add it to `KINDS` in `settings.py`. Nothing else has to change.
