#!/bin/bash
# Runs on the server: installs /root/kimia.tar. Goes back to the previous version if the new one does not answer.
set -euo pipefail
cd /opt/kimia
/usr/sbin/runuser -u kimia -- venv/bin/python deploy/backup.py
rm -rf app.new deploy.new; mkdir app.new
tar -x -C app.new -f /root/kimia.tar --no-same-owner; rm /root/kimia.tar
mv app.new/deploy deploy.new
venv/bin/pip install -q --disable-pip-version-check -r app.new/requirements.txt
rm -rf app.old; mv app app.old; mv app.new app
rm -rf deploy; mv deploy.new deploy
systemctl restart kimia
for _ in $(seq 20); do
  sleep 0.5
  if curl -fs -o /dev/null http://127.0.0.1:8770/; then echo "OK: the new version is live."; exit 0; fi
done
journalctl -u kimia -n 15 --no-pager -o cat
rm -rf app; mv app.old app; systemctl restart kimia
echo "ERROR: the new version did not start (lines above). The previous version is running again."
exit 1
