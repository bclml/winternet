# What can connect

There are two ways onto Winternet:

- **Directly.** The device speaks the Winternet protocol and has its own key.
- **Through a gateway.** The device stays as it is, on its own network. A gateway speaks both languages. A [hub](HUB.md) is one box with several gateways in it. The gateway has the key; the people behind it don't need one.

## Connections

| Connection | How | Voice | Private messages | Status |
|---|---|---|---|---|
| **HaLow** (long-range WiFi) | Direct | Yes | Yes | First; part of HopCell |
| **LoRa with MeshCore** | Gateway | No, too slow | Yes, MeshCore's own | First; part of HopCell and the [hub](hub/SETUP.md) |
| **Network cable or fibre** | Direct | Yes | Yes | Planned |
| **WiFi**, ordinary or with dishes | Direct | Yes | Yes | Planned |
| **Ham radio** | Gateway | Not planned | **No, not allowed** | Written in the [hub](hub/SETUP.md), not tried on a real radio |
| **Reticulum** | Gateway | No | See below | Planned |
| **Meshtastic** | Gateway | No, too slow | See below | Planned |
| **Sensors** | Gateway | No | Not needed | Later |
| FRS, GMRS, CB, company satellites | - | - | - | [Not suitable](TECHNOLOGIES.md#not-suitable) |
| **Regular internet** | - | - | - | **Never** |

"Planned" means nobody has built it for Winternet yet. [What could plug in](TECHNOLOGIES.md) lists more candidates.

## What a connection must tell Winternet

Winternet doesn't need to understand a radio. It needs these facts about each connection:

| Fact | Example: HaLow | Example: LoRa | Example: ham, long distance |
|---|---|---|---|
| Speed | Fast | Slow | Very slow |
| Largest packet | Large | Small | Small |
| Carries voice | Yes | No | No |
| May carry private messages | Yes | Yes | **No** |
| Needs a person to approve each message | No | No | Yes, for other people's messages below 29.5 MHz in Canada |
| Share of airtime Winternet may use | Set by the network | Set by the network | Set by the operator |

Adding a new kind of radio means filling in this table and writing its gateway. Nothing else on the network has to change.

## What a direct device needs

1. **Its own signing key**, made on the device with a real random number generator. The secret half never leaves it.
2. **A hardware ID** set at the factory, 6 bytes, such as a MAC address. It must stay the same after a wipe, and be reported truthfully.
3. **The correct date.** Without it, keys can't be checked.
4. **The network's owner key** (public half), to tell a real tower from a fake one.
5. **Standard algorithms:** Ed25519, X25519, ChaCha20-Poly1305, BLAKE2b and SHA-256.
6. A radio that is legal where it is used.

## What a gateway must do

- Have its own key from an admin, tied to its hardware.
- Have no connection to the regular internet, including through a VPN or a server.
- Record which connection each message came from. The first hub program can't do this yet, because its messages have no room for it. Winternet can't vouch for a name from another network.
- Never remove encryption without the sender's agreement.
- Drop messages it has already carried, and stay within its share of airtime.
- Follow the law for its radio.

**Privacy through a gateway.** A private message stays private from end to end only if both ends use the same encryption. If a gateway has to translate between two networks, the gateway can read the message. The sender must be told, and must agree, before that happens.

## Ham radio in Canada

- Secret codes aren't allowed, so only readable messages may cross.
- Ham stations may only talk to other ham stations, so a certified ham runs the gateway at **each end**.
- No business messages and no payment.
- The call sign is sent at the start and end, and at least every 30 minutes.
- Below 29.5 MHz, a message from someone without the right certificate needs the operator's approval.

This is a reading of [RBR-4](https://www.ece.unb.ca/petersen/amateur-radio-files/RBR04e-Operating-Standards-2022-Jul.pdf) and of parts of the [Radiocommunication Regulations](https://laws-lois.justice.gc.ca/eng/regulations/SOR-96-484/section-47.html), not legal advice. Ask the regulator before building one.
