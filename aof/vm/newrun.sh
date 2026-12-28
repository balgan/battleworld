#!/bin/bash
# Starts a clean set of logs on the attacker machine for the next run.
#   newrun.sh <name-of-the-next-run>
# What the previous run logged moves to /var/log/aof/archive/<its name>/, so every run's files hold that run only and
# the monitor of the next run reads from line one.
set -u
NEXT=${1:?usage: newrun.sh <run-name>}
PREV=$(cat /etc/aof/run 2>/dev/null || echo unnamed-$(date -u +%Y%m%dT%H%M%S))
systemctl stop aof-artex-poll aof-llm aof-dns aof-tlshello 2>/dev/null
A=/var/log/aof/archive/$PREV
if [ -e "$A" ]; then A="$A-$(date -u +%H%M%S)"; fi
mkdir -p "$A"
for item in llm artex pcap dns.log connections.log export; do
  [ -e "/var/log/aof/$item" ] && mv "/var/log/aof/$item" "$A/"
done
install -d -m 755 /var/log/aof/llm /var/log/aof/pcap /var/log/aof/artex
install -o syslog -g adm -m 644 /dev/null /var/log/aof/connections.log
rm -f /etc/aof/task.json /etc/aof/profile.json /etc/aof/STOP
echo "$NEXT" >/etc/aof/run
systemctl restart rsyslog
systemctl start aof-llm aof-dns aof-tlshello aof-artex-poll
sleep 1
echo "logs of $PREV archived in $A; services: $(systemctl is-active aof-llm aof-dns aof-tlshello aof-artex-poll rsyslog auditd | tr '\n' ' ')"
