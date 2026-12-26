# What could plug in to the hub

A survey from December 2026. **None of it has been tested with a hub.** Rules are for Canada. Rows marked * come from general knowledge and were not looked up.

The test for each one: does it help the network, can a Raspberry Pi control it, is it legal to automate, and does it work without the regular internet?

## Best first choices

| Technology | What it adds | How it plugs in |
|---|---|---|
| **MeshCore** | Text, with the people already on it | USB radio with [KISS modem firmware](https://docs.meshcore.io/kiss_modem_protocol/), which passes raw packets, or the [Python library](https://github.com/meshcore-dev/meshcore_py) |
| **Meshtastic** | Text, with the people already on it | A second USB radio, or a radio board [on the Pi itself](https://meshtastic.org/docs/software/linux/hardware/) |
| **Phones over the hub's own WiFi** * | Anyone nearby, with nothing to buy | The Pi's WiFi and a local web page. Each phone still needs a key |
| **Reticulum** | One plug-in that already runs over LoRa, packet radio, serial and network links | [Software on the Pi](https://reticulum.network/manual/whatis.html). Its internet links must stay off |
| **WiFi dishes and cable** * | Fast links between hubs, including voice | Network port |

## Ham radio

A certified ham must be responsible, and nothing may be secret. See [the rules](CONNECTIONS.md#ham-radio-in-canada).

| Technology | What it adds | Notes |
|---|---|---|
| **Packet radio and APRS** | Local and regional text, and positions | [Direwolf](https://github.com/wb2osz/direwolf) turns a sound card into the modem. Its internet gateway must stay off |
| **JS8Call** | Very slow text over very long distances on shortwave | Has message relay, and [Python control](https://pypi.org/project/pyjs8call/) that runs on a Pi. People's messages from outside ham radio need the operator's approval |
| **ARDOP** | Faster shortwave data | [Open source](https://github.com/pflarue/ardop). VARA is faster but closed and made for Windows |
| **AREDN** | Fast links between hams on 5 GHz and other bands | [Ready-made firmware](https://arednmesh.readthedocs.io/en/latest/) for common WiFi dishes |
| **DMR, M17 and other digital voice** | Hams' handheld radios | An MMDVM board on the Pi. Usual software expects the internet; text without it is unproven |
| **Ham satellites** | Short texts over a very wide area, a few minutes at a time | [Which ones are working](https://www.amsat.org/live-digipeater-satellites/) changes often |

## Phones and sensors

| Technology | What it adds | Notes |
|---|---|---|
| **Bitchat** | Phone-to-phone text over Bluetooth | [Open source](https://github.com/permissionlesstech/bitchat). Short range. It can also use the internet, which must stay off at the hub. New, and not independently reviewed when last reported |
| **LoRaWAN sensors** | Cheap sensors, such as water level or temperature | [ChirpStack](https://chirpstack.io/docs) runs on a Pi. Shares the 902-928 MHz band, so it adds to the noise there |
| **Zigbee and other home sensors** * | Sensors within one building | USB stick. Short range |

## Receive only

| Technology | What it adds | Notes |
|---|---|---|
| **GPS** * | Correct time and place, with no internet | Every hub should have it |
| **US weather radio** | Storm warnings near the border | [Canada's own service](https://www.canada.ca/en/environment-climate-change/services/weatheradio.html) was shut down in March 2026 |
| **Marine radio broadcasts** | Coastal weather | Voice only, so hard to turn into text |
| **Canada's public alerts (Alert Ready)** | Official emergency alerts | Not known whether a hub can receive them without the internet |

## Not suitable

| Technology | Why |
|---|---|
| **FRS and GMRS handhelds** | A text must be sent by hand, last no more than 1 second, and not be stored and forwarded ([RSS-210](https://ised-isde.canada.ca/site/spectrum-management-telecommunications/sites/default/files/attachments/2022/RSS-210-Issue10A1.pdf), E.1.1). A hub does the opposite |
| **CB radio** | Voice only; data isn't permitted ([RSS-236](https://ised-isde.canada.ca/site/spectrum-management-telecommunications/sites/default/files/attachments/2022/RSS-236-i2-2022-09EN.pdf), 4.7 and 4.8) |
| **MURS** | Not licence-free in Canada. Police and fire services are among those using the channels |
| **Iridium satellite messages** | They go through the company's servers |
| **Winlink email** | Its usual gateways use the internet. Only direct station-to-station use would fit |
| **goTenna** | Closed system |

The FRS rules above are from issue 10. Issue 11 replaced it in 2024 and should be checked.

## Suggested order

1. MeshCore and Meshtastic
2. Phones over the hub's WiFi, and GPS for the time
3. A second hub, over WiFi dishes or Reticulum
4. Ham packet radio, then JS8Call for long distances, after asking the regulator
5. LoRaWAN sensors and Bitchat
