# Set up a hub

A hub is a Raspberry Pi with radios plugged in. What people say in public on one radio network, people on the others can read.

**Not tried on real radios yet.** It does not call 911.

1. **Prepare the MeshCore radio (RAK4631).** Download [meshcore-radio-rak4631.uf2](https://github.com/bclml/winternet/releases/download/hub-v0.2.0/meshcore-radio-rak4631.uf2) on your computer. Plug the radio in and press its button twice, quickly. A drive appears. Copy the file onto it.
2. **Install the hub.** Download [winternet-hub-0.2.0.tar.gz](https://github.com/bclml/winternet/releases/download/hub-v0.2.0/winternet-hub-0.2.0.tar.gz), copy it to the Pi, and type this on the Pi:

   ```sh
   tar xzf winternet-hub-0.2.0.tar.gz
   cd winternet-hub
   sudo sh install.sh
   ```

3. **Plug the radios into the Pi.** Put the antennas on first. The hub finds the radios by itself.

```
 MeshCore radio ---USB---+
                         +--- Raspberry Pi
 HopCell radio ----USB---+
```

That's it. Send a message on MeshCore's Public channel, and HopCell people see `Ana @ meshcore: hello`.

**Good to know**
- Everyone nearby on MeshCore's Public channel is included, so ask them first.
- Private messages are never converted. The hub can read the public ones.
- Take the Pi off the internet once it works.
- The HopCell radio must already be on a HopCell network.

**Not working?** Type `journalctl -u winternet-hub -f` on the Pi. It says what is wrong.

Ham radio, and everything else: [More about the hub](https://github.com/bclml/winternet/blob/main/hub/MORE.md).
