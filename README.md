# Winternet

**Winternet links different kinds of wireless connection into one network, separate from the regular internet.** Someone on long-range WiFi, someone on LoRa and someone on ham radio should all be able to reach each other. Each one connects with what they have, and Winternet works out how to relay the message.

```
 HaLow radios ---+                       +--- MeshCore radios (LoRa)
                 |                       |
 WiFi dishes ----+----   Winternet   ----+--- ham radio
                 |                       |
 cable ----------+                       +--- Reticulum, Meshtastic, others
```

**It is meant to run on a [hub](HUB.md):** a small computer such as a Raspberry Pi, with the different radios plugged in. One per city may be enough where local repeaters already give coverage.

This repository holds the hub program and the **protocol**: what can connect, how it connects, how messages are relayed, and the rules. It belongs to no product. Anyone can build something that speaks it.

**This is an early draft of version 1.0.** The [hub program](hub/SETUP.md) can be downloaded and tried. It, joining and the choice of path are tested in software only: nothing has been tested over real radios. The message format is still a draft. Winternet does not call 911.

| Document | What it answers |
|---|---|
| **[Hub](HUB.md)** | The box where the networks meet, and how many are needed |
| **[Setting up a hub](hub/SETUP.md)** | How to install the hub program on a Raspberry Pi |
| **[For hams](hub/HAM.md)** | How to use the MeshCore app over ham radio |
| **[Connections](CONNECTIONS.md)** | What can connect, and what each connection can carry |
| **[What could plug in](TECHNOLOGIES.md)** | A survey of other technologies, and which ones are ruled out |
| **[Relaying](RELAY.md)** | How Winternet finds a path between different connections |
| **[Joining](JOINING.md)** | How a radio or gateway connects: keys, messages and byte formats |
| **[Versions](VERSIONS.md)** | What 1.0, 2.0 and 3.0 add as faster radios arrive |
| **[Rules](RULES.md)** | Who gets on, what they may do, and how emergencies and bans work |
| **[Reference](reference/)** | A small Python version, to check your own against |

## In short

- **Any connection that helps may plug in, except the regular internet.**
- **The sender doesn't pick a path.** Winternet does, and says beforehand whether voice, text or only readable text will get through.
- **Every device that connects directly needs a key from an admin**, tied to that device. A banned one can't rejoin, even after it is wiped.
- **Live voice is for admins, in emergencies only.** Everyone else sends recorded messages.

## Who uses it

[HopCell](https://github.com/bclml/hopcell) is the first set of radios and app being built for Winternet. It starts with HaLow and LoRa.

Winternet is not affiliated with MeshCore, Meshtastic, Reticulum or any other project named here.

## Licence

[MIT](LICENSE)
