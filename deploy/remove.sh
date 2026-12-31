#!/bin/bash
# Removes the game from the server and leaves everything else on it alone.
# The student data stays in /var/lib/kimia unless you add: --with-data
set -uo pipefail
systemctl disable --now kimia kimia-tunnel
rm -f /etc/systemd/system/kimia.service /etc/systemd/system/kimia-tunnel.service /etc/cron.d/kimia-backup
systemctl daemon-reload
rm -rf /opt/kimia /etc/kimia
if [ "${1:-}" = "--with-data" ]; then rm -rf /var/lib/kimia; userdel kimia; echo "OK: the game and its data are gone.";
else echo "OK: the game is gone. Student data and backups are still in /var/lib/kimia."; fi
