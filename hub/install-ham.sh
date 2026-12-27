#!/bin/sh
# Installs the ham program on a Raspberry Pi, or updates it. Needs no internet. Use: sudo sh install-ham.sh <call sign>
set -eu
cd "$(dirname "$0")"

if [ "$(id -u)" != 0 ]; then
  echo "Please type: sudo sh install-ham.sh"
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  echo "This needs Python 3.11 or newer, which comes with Raspberry Pi OS 12 (Bookworm) and later."
  exit 1
fi

call=${1:-}
if [ -z "$call" ] && [ ! -e /etc/winternet-ham ]; then
  printf "Your ham radio call sign: "
  read -r call
fi
if [ -n "$call" ]; then
  echo "CALLSIGN=$(printf %s "$call" | tr -cd 'A-Za-z0-9-')" > /etc/winternet-ham
fi

rm -rf /opt/winternet-ham
mkdir -p /opt/winternet-ham/winternet_hub
cp winternet_hub/*.py /opt/winternet-ham/winternet_hub/
cp LICENSE /opt/winternet-ham/ 2>/dev/null || true
chmod -R u=rwX,go=rX /opt/winternet-ham
install -m 644 winternet-ham.service /etc/systemd/system/winternet-ham.service
systemctl daemon-reload
systemctl enable winternet-ham
systemctl restart winternet-ham
echo
echo "Done. In the MeshCore app, connect over WiFi to $(hostname -I | cut -d' ' -f1), port 5000."
echo "To watch: journalctl -u winternet-ham -f"
