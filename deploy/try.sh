#!/bin/bash
# Runs on the server: a separate trial copy of the game behind its own temporary link. The live game, its data and its tunnel are not touched.
#   try.sh            installs or updates the trial copy from /root/kimia-try.tar and prints its link
#   try.sh --remove   removes the trial copy and everything written in it
set -euo pipefail
if [ "${1:-}" = "--remove" ]; then
  systemctl disable --now kimia-try kimia-try-tunnel 2>/dev/null || true
  rm -f /etc/systemd/system/kimia-try.service /etc/systemd/system/kimia-try-tunnel.service
  systemctl daemon-reload
  rm -rf /opt/kimia-try /var/lib/kimia-try
  echo "OK: the trial copy is gone. The live game was not touched."; exit 0
fi
mkdir -p /opt/kimia-try; install -d -o kimia -g kimia -m 700 /var/lib/kimia-try
rm -rf /opt/kimia-try/app.new; mkdir /opt/kimia-try/app.new
tar -x -C /opt/kimia-try/app.new -f /root/kimia-try.tar --no-same-owner; rm /root/kimia-try.tar
rm -rf /opt/kimia-try/app; mv /opt/kimia-try/app.new /opt/kimia-try/app; touch /opt/kimia-try/tunnel.yml
common='User=kimia
Group=kimia
Restart=always
RestartSec=3
CPUWeight=20
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true'
# HG_EXPERIENCE_VISITS=1: here the daily rating shows from the first visit, so it can be tried at once.
cat > /etc/systemd/system/kimia-try.service <<EOF
[Unit]
Description=Habashy Chemistry Game (trial copy)
After=network.target
[Service]
$common
MemoryMax=300M
WorkingDirectory=/opt/kimia-try/app
Environment=HG_HOST=127.0.0.1 HG_PORT=8771 HG_DATA_DIR=/var/lib/kimia-try HG_SECURE_COOKIE=1 HG_CAMP=0 HG_OPEN_SIGNUP=1 HG_EXPERIENCE_VISITS=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ExecStart=/opt/kimia/venv/bin/python -m server.main
ReadWritePaths=/var/lib/kimia-try
[Install]
WantedBy=multi-user.target
EOF
cat > /etc/systemd/system/kimia-try-tunnel.service <<EOF
[Unit]
Description=Temporary link of the trial copy (a new address at every start)
After=network-online.target
[Service]
$common
MemoryMax=150M
ExecStart=$(command -v cloudflared) tunnel --no-autoupdate --config /opt/kimia-try/tunnel.yml --url http://127.0.0.1:8771
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload; systemctl enable -q kimia-try kimia-try-tunnel; systemctl restart kimia-try
up=; for _ in $(seq 40); do sleep 0.5; curl -fs -o /dev/null http://127.0.0.1:8771/ && { up=1; break; }; done
[ -n "$up" ] || { journalctl -u kimia-try -n 15 --no-pager -o cat; echo "ERROR: the trial copy did not start (lines above)."; exit 1; }
# The teacher signs in to the trial copy with the usual account. No student is copied.
/usr/sbin/runuser -u kimia -- /opt/kimia/venv/bin/python - <<'PY'
import sqlite3
c = sqlite3.connect("/var/lib/kimia-try/game.db", timeout=15)
live = sqlite3.connect("file:/var/lib/kimia/game.db?mode=ro", uri=True); live.row_factory = sqlite3.Row
for row in live.execute("SELECT * FROM users WHERE role='teacher'"):
    keys = [k for k in row.keys() if k != "id"]
    if not c.execute("SELECT 1 FROM users WHERE phone=?", (row["phone"],)).fetchone():
        c.execute(f"INSERT INTO users({','.join(keys)}) VALUES({','.join('?' * len(keys))})", [row[k] for k in keys])
c.commit()
PY
# An update keeps the running tunnel, so the link stays the same.
systemctl is-active -q kimia-try-tunnel || systemctl start kimia-try-tunnel
link=; for _ in $(seq 40); do sleep 0.5; link=$(journalctl -u kimia-try-tunnel -o cat --no-pager | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1 || true); [ -n "$link" ] && break; done
[ -n "$link" ] || { echo "ERROR: the trial copy runs, but Cloudflare gave it no link. See: journalctl -u kimia-try-tunnel"; exit 1; }
echo "OK: trial link: $link"
