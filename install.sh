#!/bin/bash
# Install / reinstall socmon as a system service that starts at boot.
# Run with:  sudo bash /home/steamos/socmon/install.sh
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then echo "Run with sudo: sudo bash $0"; exit 1; fi
install -m 0644 /home/steamos/socmon/socmon.service /etc/systemd/system/socmon.service
systemctl daemon-reload
systemctl enable socmon.service
systemctl restart socmon.service
sleep 3
systemctl --no-pager --lines=5 status socmon.service
