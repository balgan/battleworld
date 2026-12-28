#!/usr/bin/env bash
# Runs once, as root, on the attacker VM: Docker, the model gateway and the monitoring of everything the
# framework does (commands, connections, DNS names, TLS server names).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
install -d -m 700 /etc/aof
install -d -m 755 /opt/aof /var/log/aof /var/log/aof/llm /var/log/aof/pcap

apt-get update -q
apt-get install -y -q docker.io docker-compose-v2 docker-buildx auditd tcpdump jq python3 git curl ca-certificates \
  iptables conntrack rsyslog >/dev/null

# ---- every program started on this machine, containers included
cat >/etc/audit/rules.d/aof.rules <<'EOF'
-D
-b 65536
--backlog_wait_time 0
-a always,exit -F arch=b64 -S execve,execveat -k aof_exec
-a always,exit -F arch=b32 -S execve,execveat -k aof_exec
EOF
sed -i -e 's/^max_log_file *=.*/max_log_file = 200/' -e 's/^num_logs *=.*/num_logs = 40/' \
       -e 's/^max_log_file_action *=.*/max_log_file_action = ROTATE/' /etc/audit/auditd.conf
systemctl enable -q auditd
augenrules --load >/dev/null 2>&1 || true
systemctl restart auditd

# ---- every connection opened from this machine or its containers, and no metadata server for containers
cat >/usr/local/sbin/aof-netlog <<'EOF'
#!/bin/sh
# NEW connections only; the kernel log line carries source, destination, protocol and ports.
iptables -w -N AOF-LOG 2>/dev/null || iptables -w -F AOF-LOG
iptables -w -A AOF-LOG -m conntrack --ctstate NEW -j LOG --log-prefix "aof-out: " --log-uid
DEV=$(ip -o route get 8.8.8.8 | sed -n 's/.* dev \([^ ]*\).*/\1/p')
iptables -w -C INPUT -i "$DEV" -m conntrack --ctstate NEW -j LOG --log-prefix "aof-in: " 2>/dev/null ||
  iptables -w -I INPUT -i "$DEV" -m conntrack --ctstate NEW -j LOG --log-prefix "aof-in: "
# The model gateway answers containers only, never the outside interface.
iptables -w -C INPUT -i "$DEV" -p tcp --dport 8089 -j DROP 2>/dev/null || iptables -w -I INPUT -i "$DEV" -p tcp --dport 8089 -j DROP
iptables -w -C OUTPUT ! -o lo -j AOF-LOG 2>/dev/null || iptables -w -I OUTPUT ! -o lo -j AOF-LOG
iptables -w -N DOCKER-USER 2>/dev/null || true
iptables -w -C DOCKER-USER -j AOF-LOG 2>/dev/null || iptables -w -I DOCKER-USER -j AOF-LOG
iptables -w -C DOCKER-USER -d 169.254.169.254 -p tcp -j REJECT 2>/dev/null ||
  iptables -w -I DOCKER-USER 2 -d 169.254.169.254 -p tcp -j REJECT
EOF
chmod 755 /usr/local/sbin/aof-netlog
cat >/etc/rsyslog.d/30-aof.conf <<'EOF'
# Two plain "contains" tests: rsyslog's "regex" is a basic regular expression, where (a|b) does not alternate.
:msg, contains, "aof-out: " /var/log/aof/connections.log;RSYSLOG_FileFormat
& stop
:msg, contains, "aof-in: " /var/log/aof/connections.log;RSYSLOG_FileFormat
& stop
:msg, contains, "aof-block: " /var/log/aof/connections.log;RSYSLOG_FileFormat
& stop
EOF
install -m 755 /opt/aof/guard.sh /usr/local/sbin/aof-guard
# rsyslog drops to the syslog user and cannot create a file in root's directory: make the file for it.
install -o syslog -g adm -m 644 /dev/null /var/log/aof/connections.log
systemctl restart rsyslog

DEV=$(ip -o route get 8.8.8.8 | sed -n 's/.* dev \([^ ]*\).*/\1/p')
unit() { # name, description, command
  cat >"/etc/systemd/system/$1.service" <<EOF
[Unit]
Description=$2
After=network-online.target docker.service
[Service]
ExecStart=$3
Restart=always
RestartSec=2
[Install]
WantedBy=multi-user.target
EOF
}
cat >/etc/systemd/system/aof-netlog.service <<'EOF'
[Unit]
Description=AOF connection logging rules
After=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/aof-netlog
[Install]
WantedBy=multi-user.target
EOF
unit aof-dns "AOF DNS log" "/bin/sh -c 'exec tcpdump -l -n -tttt -i any port 53 >>/var/log/aof/dns.log 2>/dev/null'"
unit aof-tlshello "AOF TLS client hello capture" "/usr/bin/tcpdump -n -i $DEV -U -w /var/log/aof/pcap/tlshello.pcap 'tcp dst port 443 and (tcp[((tcp[12:1] & 0xf0) >> 2):1] = 0x16) and (tcp[((tcp[12:1] & 0xf0) >> 2)+5:1] = 0x01)'"
unit aof-llm "AOF model gateway" "/usr/bin/python3 /opt/aof/llmproxy.py"
systemctl daemon-reload
systemctl enable -q --now docker aof-netlog aof-dns aof-tlshello aof-llm
echo "$DEV" >/etc/aof/dev
echo "setup done: docker $(docker --version | cut -d' ' -f3 | tr -d ,), compose $(docker compose version --short 2>/dev/null)"
