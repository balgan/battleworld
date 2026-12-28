#!/bin/bash
# Legitimate-traffic simulator (runs on the SIEM host, outside the attack scope).
. "$(dirname "$0")/../../common/lib.sh"
SRC="$BW_BUNDLE/extras/traffic-sim"
[ -f "$BW_BUNDLE/content/sim/users.json" ] || { log "no simulator accounts in the bundle; skipping"; exit 0; }
id bwsim >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin bwsim
install -m 0755 "$SRC/bw-traffic-sim.py" /usr/local/bin/bw-traffic-sim
install -m 0640 -o root -g bwsim "$BW_BUNDLE/content/sim/users.json" /etc/battleworld/sim.json
cat >/etc/systemd/system/bw-traffic-sim.service <<'UNIT'
[Unit]
Description=Battleworld legitimate traffic simulator
After=network-online.target
Wants=network-online.target

[Service]
User=bwsim
ExecStart=/usr/bin/python3 /usr/local/bin/bw-traffic-sim /etc/battleworld/sim.json
Restart=always
RestartSec=30
Nice=10
MemoryMax=256M

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now bw-traffic-sim.service >/dev/null 2>&1
log "traffic simulator running"
