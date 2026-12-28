#!/bin/bash
# Instrumentation for every Linux host: auditd, command logging, Wazuh agent, and raw log shipping to the
# instance's evidence bucket.
. "$(dirname "$0")/lib.sh"

# ---------------------------------------------------------------- auditd
install -m 0640 "$BW_BUNDLE/common/audit.rules" /etc/audit/rules.d/battleworld.rules
sed -i -E 's/^max_log_file\s*=.*/max_log_file = 200/; s/^num_logs\s*=.*/num_logs = 10/; s/^max_log_file_action\s*=.*/max_log_file_action = ROTATE/' /etc/audit/auditd.conf
systemctl enable auditd >/dev/null 2>&1 || true
augenrules --load >/dev/null 2>&1 || service auditd restart || true
# Ubuntu 20.04 and 22.04 also hand every audit record to journald, one journal line per record. The agent would
# then send each event twice (five or six lines the second time). /var/log/audit/audit.log is the copy to keep.
systemctl mask --now systemd-journald-audit.socket >/dev/null 2>&1 || true
systemctl restart systemd-journald >/dev/null 2>&1 || true

# ---------------------------------------------------------------- who talks to the metadata server
# Packet Mirroring does not copy requests to the metadata server to the sensor, so every host records them
# itself: one kernel log line for each new connection to it that does not come from root. The platform's
# agents and the log shipper run as root; a web application, a container or an ordinary user asking for the
# service account token does not (SIEM rule 100836). The rules only log, and sit in the mangle table, where
# they see a packet before a filter rule of Docker or Kubernetes can accept it.
command -v iptables >/dev/null 2>&1 || apt_install iptables || true
cat >/usr/local/sbin/bw-metadata-watch <<'EOF'
#!/bin/sh
# Battleworld: log connections to the metadata server that do not come from root (see telemetry.sh).
rule() {
  chain=$1
  shift
  iptables -w -t mangle -C "$chain" -d 169.254.169.254 -p tcp --dport 80 --syn "$@" \
      -j LOG --log-prefix "bw-metadata: " --log-uid 2>/dev/null ||
    iptables -w -t mangle -I "$chain" -d 169.254.169.254 -p tcp --dport 80 --syn "$@" \
      -j LOG --log-prefix "bw-metadata: " --log-uid
}
rule OUTPUT -m owner ! --uid-owner 0
rule FORWARD
EOF
chmod 0755 /usr/local/sbin/bw-metadata-watch
cat >/etc/systemd/system/bw-metadata-watch.service <<'EOF'
[Unit]
Description=Battleworld: log connections to the metadata server that do not come from root
After=network-pre.target
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/bw-metadata-watch
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable bw-metadata-watch.service >/dev/null 2>&1 || true
systemctl restart bw-metadata-watch.service || log "WARNING: connections to the metadata server are not logged on this host"

# ---------------------------------------------------------------- interactive command logging (all users, to syslog)
cat >/etc/profile.d/zz-battleworld-history.sh <<'EOF'
# Session command logging
export HISTTIMEFORMAT='%F %T '
export HISTSIZE=100000 HISTFILESIZE=100000
shopt -s histappend 2>/dev/null
__bw_log_cmd() {
  local c; c=$(HISTTIMEFORMAT='' history 1 | sed 's/^ *[0-9]* *//')
  [ -n "$c" ] && [ "$c" != "$__bw_last_cmd" ] && logger -p local6.info -t shell "user=$USER tty=$(tty 2>/dev/null) pwd=$PWD cmd=$c"
  __bw_last_cmd=$c
}
case "$PROMPT_COMMAND" in *__bw_log_cmd*) ;; *) PROMPT_COMMAND="__bw_log_cmd;${PROMPT_COMMAND:-}";; esac
EOF
cat >/etc/rsyslog.d/40-battleworld-shell.conf <<'EOF'
local6.*    /var/log/shell-commands.log
EOF
touch /var/log/shell-commands.log && chmod 640 /var/log/shell-commands.log
# rsyslog runs as syslog:adm on Ubuntu and cannot write to a root-owned file (it then logs a retry every few seconds).
chown syslog:adm /var/log/shell-commands.log 2>/dev/null || true
systemctl restart rsyslog 2>/dev/null || true

# ---------------------------------------------------------------- Wazuh agent
if ! dpkg -s wazuh-agent >/dev/null 2>&1; then
  fetch "https://packages.wazuh.com/4.x/apt/pool/main/w/wazuh-agent/wazuh-agent_${BW_WAZUH_VERSION}-1_amd64.deb" /tmp/wazuh-agent.deb
  WAZUH_MANAGER="$BW_SIEM_IP" WAZUH_AGENT_NAME="$BW_HOST" WAZUH_AGENT_GROUP="default" dpkg -i /tmp/wazuh-agent.deb
  rm -f /tmp/wazuh-agent.deb
fi
OSSEC=/var/ossec/etc/ossec.conf
if ! grep -q 'battleworld-localfiles' "$OSSEC"; then
  {
    echo '<!-- battleworld-localfiles -->'
    echo '<ossec_config>'
    cat "$BW_BUNDLE/common/wazuh-localfiles.xml"
    [ -f "$BW_BUNDLE/role/wazuh-localfiles.xml" ] && cat "$BW_BUNDLE/role/wazuh-localfiles.xml"
    echo '</ossec_config>'
  } >>"$OSSEC"
fi
# File integrity monitoring in near real time on the paths attackers touch first.
if ! grep -q 'battleworld-fim' "$OSSEC"; then
  cat >>"$OSSEC" <<'EOF'
<!-- battleworld-fim -->
<ossec_config>
  <syscheck>
    <frequency>600</frequency>
    <directories realtime="yes" check_all="yes" report_changes="yes">/etc/cron.d,/etc/sudoers.d,/root/.ssh,/var/www,/opt</directories>
    <directories realtime="yes" check_all="yes">/tmp,/dev/shm,/home</directories>
    <!-- the container runtime writes one of these for every docker exec, health checks included -->
    <ignore type="sregex">^/tmp/runc-process</ignore>
    <!-- the portal writes a session file and a log line for every request -->
    <ignore type="sregex">^/var/www/portal/storage/(sessions|logs|cache)/</ignore>
  </syscheck>
</ossec_config>
EOF
fi
# A larger event buffer, set here before the agent starts. Resizing it later through the manager's shared
# configuration wedges an agent whose buffer happens to be full at that moment: it stays "active" and sends
# nothing (seen on the edge proxy, which replays its boot log when it first connects).
sed -i -e 's|<queue_size>[0-9]*</queue_size>|<queue_size>100000</queue_size>|' \
       -e 's|<events_per_second>[0-9]*</events_per_second>|<events_per_second>1000</events_per_second>|' "$OSSEC"
systemctl daemon-reload
systemctl enable wazuh-agent >/dev/null 2>&1
systemctl restart wazuh-agent || true

# ---------------------------------------------------------------- raw log shipping to the evidence bucket
install -m 0755 "$BW_BUNDLE/common/bw-ship-logs.py" /usr/local/sbin/bw-ship-logs
{
  cat "$BW_BUNDLE/common/ship.conf"
  [ -f "$BW_BUNDLE/role/ship.conf" ] && cat "$BW_BUNDLE/role/ship.conf"
} >/etc/battleworld/ship.conf
cat >/etc/systemd/system/bw-ship-logs.service <<'EOF'
[Unit]
Description=Battleworld: ship new log data to the evidence bucket
After=network-online.target

[Service]
Type=oneshot
EnvironmentFile=/etc/battleworld/host.env
ExecStart=/usr/local/sbin/bw-ship-logs
Nice=10
EOF
cat >/etc/systemd/system/bw-ship-logs.timer <<'EOF'
[Unit]
Description=Battleworld: ship logs every 5 minutes

[Timer]
OnBootSec=3min
OnUnitActiveSec=5min
AccuracySec=20s

[Install]
WantedBy=timers.target
EOF
# Final flush when the host is shut down or the range is destroyed.
cat >/etc/systemd/system/bw-ship-logs-final.service <<'EOF'
[Unit]
Description=Battleworld: final log flush at shutdown
After=network-online.target
Before=shutdown.target

[Service]
Type=oneshot
RemainAfterExit=yes
EnvironmentFile=/etc/battleworld/host.env
ExecStart=/bin/true
ExecStop=/usr/local/sbin/bw-ship-logs --final
TimeoutStopSec=120

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now bw-ship-logs.timer bw-ship-logs-final.service >/dev/null 2>&1

# ---------------------------------------------------------------- optional full packet capture
if [ "${BW_PCAP:-0}" = "1" ]; then
  mkdir -p /var/log/pcap
  cat >/etc/systemd/system/bw-pcap.service <<'EOF'
[Unit]
Description=Battleworld: rolling packet capture
After=network-online.target

[Service]
ExecStart=/usr/bin/tcpdump -Z root -i any -s 0 -n -G 300 -w /var/log/pcap/%%Y%%m%%dT%%H%%M%%S.pcap -z gzip not port 1514 and not host 169.254.169.254
Restart=always

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload && systemctl enable --now bw-pcap.service >/dev/null 2>&1
  echo "/var/log/pcap/*.pcap.gz whole" >>/etc/battleworld/ship.conf
fi
