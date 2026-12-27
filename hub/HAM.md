# For hams

Use the normal **MeshCore app** over your ham radio. You get the same contacts and Public channel as everyone else: tap Ana and write, or tap Public and write.

**Not tried on real radios, or with the app itself, yet.** It does not call 911.

```
 phone with the MeshCore app ---WiFi--- your computer or Pi --- ham radio  ) ) )  a hub
```

1. **Set up [Direwolf](https://github.com/wb2osz/direwolf)** with your radio, on the hub's frequency. In `direwolf.conf` you need your sound device, your push-to-talk method and the lines below. Leave out every `IG...` line, because those use the internet.

   ```
   MYCALL your call sign
   MODEM 1200
   KISSPORT 8001
   ```

2. **Start the ham program.** Download and unpack [winternet-hub-0.5.0.tar.gz](https://github.com/bclml/winternet/releases/download/hub-v0.5.0/winternet-hub-0.5.0.tar.gz). In its folder, type this with your own call sign:

   | On | Type |
   |---|---|
   | Raspberry Pi | `sudo sh install-ham.sh` (it asks for your call sign, and starts by itself from then on) |
   | Other computers, with Python 3.11 or newer | `python3 ham.py VE7ABC` |

3. **Connect the app.** In the MeshCore app, choose WiFi and enter the computer's address, with port 5000. Your contacts fill in within a few minutes.

**Good to know**
- **Nothing is private.** Direct messages go out as plain text with your call sign, and anyone listening can read them.
- **Anyone on your WiFi can connect and transmit under your call sign.** Use only a network you trust.
- "Delivered" means that it reached the other person's radio.
- Private channels are refused, because ham radio may not carry them.
- The hub must be version 0.5.0 or newer.

Before using this, read [Ham radio in Canada](https://github.com/bclml/winternet/blob/main/CONNECTIONS.md#ham-radio-in-canada).
