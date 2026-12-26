#!/bin/sh
# Installs the Winternet hub as a service, or updates it. Needs no internet. Use: sudo sh install.sh
set -eu
cd "$(dirname "$0")"

if [ "$(id -u)" != 0 ]; then
  echo "Please type: sudo sh install.sh"
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  echo "This needs Python 3.11 or newer, which comes with Raspberry Pi OS 12 (Bookworm) and later."
  exit 1
fi

rm -rf /opt/winternet-hub
mkdir -p /opt/winternet-hub/winternet_hub
cp winternet_hub/*.py /opt/winternet-hub/winternet_hub/
cp LICENSE /opt/winternet-hub/ 2>/dev/null || true
chmod -R u=rwX,go=rX /opt/winternet-hub
if [ -e /etc/winternet-hub.toml ]; then
  echo "Your settings in /etc/winternet-hub.toml were kept."
else
  install -m 644 winternet-hub.toml /etc/winternet-hub.toml
fi
install -m 644 winternet-hub.service /etc/systemd/system/winternet-hub.service
systemctl daemon-reload
systemctl enable winternet-hub

if (cd /opt/winternet-hub && PYTHONDONTWRITEBYTECODE=1 python3 -m winternet_hub --check); then
  systemctl restart winternet-hub
  echo "The hub is running. To watch it: journalctl -u winternet-hub -f"
else
  echo "Installed. Now fill in the settings:  sudo nano /etc/winternet-hub.toml"
  echo "Then start it:                        sudo systemctl restart winternet-hub"
fi
