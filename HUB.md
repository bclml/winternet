# The Winternet hub

**Status:** a first version you can [download and set up](hub/SETUP.md). It carries public and direct messages between MeshCore, HopCell and ham radio. **It has only been tested with pretend radios, not real ones.** The rest of this page is the plan, and says what isn't built yet.

A hub is a small computer, such as a **Raspberry Pi**, with several radios plugged in. It is where the different networks meet. People keep the radio and app they already have.

```
 MeshCore radio ----USB---+
 Meshtastic radio --USB---+                      +---> hub in the next city
 ham radio --------USB----+--- Raspberry Pi -----+     by ham radio, WiFi dish
 HaLow ---------network---+    Winternet hub           or a chain of LoRa repeaters
```

## How many

**One per city, or one for several, can be enough.** Repeaters give people coverage. A hub only has to be reachable through them. So a region needs many repeaters and few hubs.

That holds only if:

- **The local networks already cover the city.** A hub adds no coverage of its own beyond its antennas.
- **Hubs can reach each other without the internet.** This is the hard part. Between cities it takes ham radio, WiFi dishes with a clear view, or an unbroken chain of LoRa repeaters.
- **Traffic stays small.** Everything between networks goes through the hub's one radio on each. Text fits. Voice needs fast connections all the way.

**Two hubs per area is safer.** With one, a power cut or a failed memory card separates the networks. Each network keeps working by itself, but they can't reach each other.

## What it does

1. Listens on every radio.
2. Finds who each message is for, and on which network they are.
3. Picks an allowed path ([Relaying](RELAY.md)), converts the message to that network's format and sends it.
4. Holds messages for people out of reach.
5. Passes messages to other hubs.

## Names

A radio plugged in as an ordinary client would send everyone's messages under its own name. That isn't acceptable, so a hub works like this:

| Between | How the sender appears |
|---|---|
| Networks that speak the same language, such as MeshCore and HopCell | Unchanged. The hub passes whole packets, so the sender's own name and encryption stay |
| Networks that don't, such as ham radio | As a contact of their own, such as **VE7ABC**, which the hub creates on the other networks |

**The hub's common language is MeshCore's.** HopCell radios speak it too, from the first version after 1.0.2.

- The hub creates a contact only for hams it has heard, and announces each at most twice a day.
- This needs radio firmware that lets the hub send whole packets under more than one name. MeshCore publishes a [KISS modem firmware](https://docs.meshcore.io/kiss_modem_protocol/) that sends and receives raw packets, which looks like a fit. The hub uses it. It must still be tested on a real radio, and Meshtastic has yet to be checked.
- **The hub can read messages it converts** between two different networks. They aren't private from the hub's owner, and the sender must be told.

## Parts

| Part | Notes |
|---|---|
| Raspberry Pi | A small one should be enough for text. To be measured |
| MeshCore radio | One LoRa board, on the local MeshCore settings |
| Meshtastic radio | A second LoRa board. The two networks use different settings, so one board can't listen to both |
| Ham radio | Optional. Needs a data-capable radio and a certified ham who is responsible for it |
| HaLow radio | Optional. Brings voice |
| Power | House power with a backup battery. On solar it needs a much larger kit than a small tower |
| Clock | GPS or a clock chip, because there is no internet to set the time |

- Two LoRa radios on one mast can deafen each other. Keep the antennas apart, and add filters if needed.
- The Pi must not be connected to the regular internet while it runs as a hub. Update it by hand.

## Who runs it

The hub needs its own key from an admin, like any gateway. Its owner is responsible for its radios. Each network's community should agree before a hub joins it.

## Order of work

1. A hub in software, with pretend radios. **Done**
2. MeshCore and HopCell by USB: one readable channel shared between them. **Written, not tried on real radios**
3. Private messages and contacts on the other network. **Written, not tried on real radios**
4. A second hub, and a link between the two
5. Ham radio, after asking the regulator. **Written, not tried on real radios**
6. HaLow and voice
