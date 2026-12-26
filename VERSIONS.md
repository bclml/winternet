# Versions

**Status:** a plan. Only parts of version 1.0 have been written so far.

Winternet grows as wireless technology does. Each version is set by the speed its features need. A new version starts when radios that can carry it exist, are affordable, and are legal where they are used.

| Version | Speed its features need | What it adds |
|---|---|---|
| **1.0** | Around 0.5 Mbps | Text, positions and maps, recorded voice messages, emergency messages, live voice for admins in an emergency |
| **2.0** | Up to 5 Mbps | Photos, documents, app and map updates, short low-resolution video clips |
| **3.0** | 10 Mbps and up | High-quality video clips, large files, big links between cities |

What versions 2.0 and 3.0 add is a first proposal. It will be settled when the technology arrives.

## How versions work together

- **Nothing is left behind.** A version 1.0 device keeps working on a network that has moved to 2.0 or 3.0.
- **The path decides, not the newest device.** A photo gets through only if every link on the way can carry it. If not, the sender is told and offered something smaller, such as text.
- **One network can mix versions.** A city hub may run 3.0 while a mountain tower stays at 1.0.
- **Text and emergencies come first**, in every version. Photos and video wait when a link is busy.
- **The rules stay the same.** More speed doesn't open live voice or live video to everyone, or a door to the regular internet. See [Rules](RULES.md).

## What counts as the speed

It is the speed a link really delivers, measured, after everyone sharing it takes their turn. It is not the number on the box.

- LoRa and most ham radio are far below 0.5 Mbps. They belong to version 1.0 but carry **text only**.
- HaLow on narrow channels fits version 1.0. On an 8 MHz channel with a strong signal it may reach 2.0 speeds, which still has to be measured on real radios.
- WiFi dishes and cable between hubs can already reach 3.0 speeds.
- A link between 5 and 10 Mbps counts as 2.0.

These versions describe features. The version number inside [joining messages](JOINING.md) is separate: it changes only when old and new devices could no longer understand each other.
