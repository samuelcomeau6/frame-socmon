#!/bin/bash
# Stop and remove the socmon service. Logs in /home/steamos/socmon/logs are kept.
# Run with:  sudo bash /home/steamos/socmon/uninstall.sh
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then echo "Run with sudo: sudo bash $0"; exit 1; fi
systemctl disable --now socmon.service || true
rm -f /etc/systemd/system/socmon.service
systemctl daemon-reload
echo "socmon removed; logs kept in /home/steamos/socmon/logs"
