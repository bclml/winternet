# Set up a hub

A hub is a Raspberry Pi with radios plugged in. It translates, so people on different radio networks can talk to each other.

**Not tried on real radios yet.** It does not call 911.

1. **Prepare the MeshCore radio (RAK4631).** Download [meshcore-radio-rak4631.uf2](https://github.com/bclml/winternet/releases/download/hub-v0.5.0/meshcore-radio-rak4631.uf2) on your computer. Plug the radio in and press its button twice, quickly. A drive appears. Copy the file onto it.
2. **Install the hub.** Download [winternet-hub-0.5.0.tar.gz](https://github.com/bclml/winternet/releases/download/hub-v0.5.0/winternet-hub-0.5.0.tar.gz), copy it to the Pi, and type this on the Pi:

   ```sh
   tar xzf winternet-hub-0.5.0.tar.gz
   cd winternet-hub
   sudo sh install.sh
   ```

3. **Plug the radios into the Pi.** Put the antennas on first. The hub finds the radios by itself.

```
 MeshCore radio ---USB---+
                         +--- Raspberry Pi
 HopCell radio ----USB---+
```

That's it. Send a message on MeshCore's Public channel, and HopCell people see `Ana: hello`.

**Good to know**
- Everyone nearby on MeshCore's Public channel is included, so ask them first.
- **Contacts and direct messages** also work between MeshCore and HopCell, and stay locked: the hub can't read them. This needs [HopCell 1.0.3](https://github.com/bclml/hopcell/releases) or newer, on the hub's HopCell radio and on people's own. Older ones get public messages only, with the hub's name in front.
- **Ham radio can't be private.** Hams show up as contacts too, but the hub warns people before their first message to one.
- Take the Pi off the internet once it works.
- The HopCell radio must already be on a HopCell network.

**Not working?** Type `journalctl -u winternet-hub -f` on the Pi. It says what is wrong.

**Are you a ham?** [Use the MeshCore app over your ham radio](https://github.com/bclml/winternet/blob/main/hub/HAM.md).

Everything else: [More about the hub](https://github.com/bclml/winternet/blob/main/hub/MORE.md).
