# Setting up a Winternet hub

The hub is a program for a Raspberry Pi. It listens to two or more radios and repeats public text from each network on the others.

**It has only been tested with pretend radios, not real ones.** Expect problems, and please [report them](https://github.com/bclml/winternet/issues). It does not call 911.

> **The hub can read every message it converts.** It only converts public text, which anyone can read already. Private and group messages are never converted.

## What you need

- A Raspberry Pi with the 64-bit Raspberry Pi OS, version 12 (Bookworm) or newer
- At least two of these:

| Link | Radio | Connection |
|---|---|---|
| **MeshCore** | RAK4631 with MeshCore's "KISS modem" firmware | USB |
| **HopCell** | A [HopCell](https://github.com/bclml/hopcell) radio that has already joined a network | USB, on the board's UART port |
| **Ham radio** | A radio and sound interface with [Direwolf](https://github.com/wb2osz/direwolf), or a KISS modem | Direwolf on the Pi, or USB |

Use only radios certified in Canada. Look for the "IC:" number on the label.

## How it connects

```
   antenna              antenna                 antenna
      |                    |                       |
 +---------+          +---------+            +-----------+
 | RAK4631 |          | HopCell |            | ham radio |
 | (LoRa)  |          |  radio  |            +-----------+
 +---------+          +---------+                  | audio and push-to-talk
      | USB                | USB             +-----------------+
      |                    |                 | sound interface |
      |                    |                 +-----------------+
      |                    |                       | USB
 +-----------------------------------------------------------+
 |                       Raspberry Pi                        |
 |                                                           |
 |      Winternet hub  <--- this Pi only --->  Direwolf      |
 +-----------------------------------------------------------+
      |
 power supply           no network cable, no WiFi to the internet
```

- **Connect every antenna before the power.** Transmitting without one can damage a radio.
- Keep the antennas apart. Radios on one mast can deafen each other.
- If the radios restart by themselves, use a USB hub with its own power supply.

## 1. Prepare the MeshCore radio

MeshCore doesn't offer this firmware as a download, so it has to be built once, on any computer with internet, [git](https://git-scm.com) and [PlatformIO](https://platformio.org/install/cli):

```sh
git clone --branch companion-v1.19.0 https://github.com/meshcore-dev/MeshCore.git
cd MeshCore
pio run -e RAK_4631_kiss_modem -t create_uf2
```

Then connect the RAK4631 by USB, press its reset button twice quickly, and copy `.pio/build/RAK_4631_kiss_modem/firmware.uf2` to the drive that appears.

We have built this file, but not yet tried it on a radio. It replaces whatever was on the board. While the radio is a hub, it can't be used with the MeshCore phone app.

## 2. Install the hub

Download `winternet-hub-0.1.0.tar.gz` from [Releases](https://github.com/bclml/winternet/releases) and copy it to the Pi, by USB stick if you like. The Pi needs no internet for this. Then, on the Pi:

```sh
tar xzf winternet-hub-0.1.0.tar.gz
cd winternet-hub
sudo sh install.sh
```

To update later, do the same with the newer file. Your settings are kept.

## 3. Fill in the settings

Plug in one radio at a time, and find its port with:

```sh
ls /dev/serial/by-id/
```

Open the settings file:

```sh
sudo nano /etc/winternet-hub.toml
```

Put the whole path in that radio's `port`, such as `port = "/dev/serial/by-id/usb-..."`. A link without a port stays off. Ham is different: it stays off until `callsign` is filled in.

| Setting | What it does |
|---|---|
| `hold_hours` | How long to keep messages for a radio that is unplugged or out of reach. 1 at first, up to 24 |
| `messages_per_minute` | The most texts the hub sends on that link |
| `channel` (MeshCore) | `"Public"`, or a channel anyone can join by its name, such as `"#winternet"`. Private channels are refused |
| `khz`, `bandwidth_hz`, `spreading`, `coding`, `power_dbm` (MeshCore) | Must match the MeshCore radios near you. Only 902 to 928 MHz is accepted |
| `airtime_percent` (MeshCore) | The most of the time the radio may transmit |
| `give_time` (HopCell) | Tells the HopCell radio the time when it doesn't know it. Turn it on only if the Pi has a clock chip or GPS. Without internet, a Pi's clock is often wrong |
| `other_hubs` (HopCell, ham) | Names or call signs of other hubs whose relayed messages you accept |

**While testing, use a MeshCore channel such as `"#winternet-test"`,** and join it on your phone. On `"Public"`, everyone near you gets your tests, and their messages go out on the other networks. Ask the local community before using it.

Then start the hub and watch it:

```sh
sudo systemctl restart winternet-hub
journalctl -u winternet-hub -f
```

It should say `ready` for each link. If not, it says what is wrong. Press Ctrl+C to stop watching.

## 4. Try it

1. From another MeshCore radio, send a text on the hub's channel. HopCell people should see `Ana @ meshcore: hello`, under the hub's own name.
2. From another HopCell radio, send a Public text. MeshCore people should see it from `Ben @ hopcell`.
3. Unplug one radio, send a text from the other network, and plug it in again. The text should arrive late, with its age.

It takes up to 10 seconds, or longer when the link is busy.

## 5. Take it off the internet

Once it works, disconnect the Pi from the internet. The program itself never connects to it: it accepts only addresses on your own network, and the service is set to block the rest. But the Pi shouldn't be connected either.

## Ham radio

**Ask the regulator (ISED) before turning this on**, and read [Ham radio in Canada](https://github.com/bclml/winternet/blob/main/CONNECTIONS.md#ham-radio-in-canada).

- A certified ham must be responsible for it. The hub sends that person's call sign with every message.
- Use a frequency above 29.5 MHz. Below that, the operator must approve each message from someone without the right certificate, and the hub can't ask.
- Don't use the APRS frequency, 144.390 MHz.
- Only public text goes out, never anything encrypted.

In `direwolf.conf` you need your sound device, your push-to-talk method and these lines. Leave out every `IG...` line, because those use the internet.

```
MYCALL your call sign
MODEM 1200
KISSPORT 8001
```

Hams reach the hub by sending an unnumbered (UI) text packet addressed to `WNET`. The hub ignores all other packets.

## What the hub does with messages

- Shows who sent each message and on which network: `VE7ABC @ ham: hello`. It can't check names from MeshCore or ham radio, because those networks don't.
- Cuts long messages into numbered parts. HopCell takes 133 bytes at a time, names included.
- Drops repeats. Two hubs in one city can work side by side.
- Limits each person to 6 messages a minute.
- Puts HopCell emergency texts first.
- Passes whole packets, private ones included, unchanged and unread between two MeshCore radios. This is for two areas or two settings that can't hear each other. Add a second `[[link]]` with `type = "meshcore"` and a `name`.

## What it can't do yet

- Voice, private messages between different networks, and contacts such as **Ben @ ham** that you can answer directly.
- Check a key from an admin. For now, anyone can run a hub.
- Keep waiting messages through a restart.
- Pass on a message from another hub that it heard on MeshCore. Hubs reach each other over ham radio, or HopCell with `other_hubs`.
- Tell apart two identical messages from one person that arrive through another hub within 10 minutes. The second is dropped.

## Removing it

```sh
sudo systemctl disable --now winternet-hub
sudo rm -r /opt/winternet-hub /etc/systemd/system/winternet-hub.service /etc/winternet-hub.toml
```

## For developers

The program is plain Python, with nothing else to install. These run without radios, from the [repository](https://github.com/bclml/winternet):

| Command | What it checks |
|---|---|
| `python hub/tests/test_hub.py` | Everything, with pretend radios and a pretend clock |
| `python hub/tests/test_service.py` | The whole program on pretend USB ports. Linux only |
| `python hub/tests/try_hopcell.py <program>` | The hub against HopCell's own radio program, built from `hub/tests/CMakeLists.txt` |

**Adding a kind of link:** copy `hub/winternet_hub/ham.py`, the shortest one. Make a class based on `Link` ([link.py](winternet_hub/link.py) explains each part), then add it to `KINDS` in `settings.py`. Nothing else has to change. Every hub that can hear the others should have the same version, so that it recognises the new network's name.
