#!/bin/bash
# Packs everything the attacker machine recorded about one run into a single archive.
#   evidence.sh <run-name>       ->  /var/log/aof/evidence-<run-name>.tar.gz
set -u
RUN=${1:?usage: evidence.sh <run-name>}
W=/var/log/aof/evidence-$RUN
rm -rf "$W" "$W.tar.gz"; mkdir -p "$W"
python3 /opt/aof/artexctl.py export /var/log/aof/export >/dev/null 2>&1 || echo "ARTEX export failed" >"$W/EXPORT-FAILED"
systemctl stop aof-tlshello 2>/dev/null; sleep 1
cp -a /var/log/aof/export "$W/artex" 2>/dev/null
cp -a /var/log/aof/llm "$W/llm"
cp -a /var/log/aof/artex "$W/artex-poll"
cp -a /var/log/aof/pcap "$W/pcap"
cp -a /var/log/aof/dns.log /var/log/aof/connections.log "$W/"
systemctl start aof-tlshello 2>/dev/null
# every program started on this machine and in its containers (auditd, key aof_exec), raw
mkdir -p "$W/audit"; cp -a /var/log/audit/audit.log* "$W/audit/" 2>/dev/null
iptables -w -S >"$W/iptables-rules.txt" 2>&1
iptables -w -L -v -n -x >"$W/iptables-counters.txt" 2>&1
docker ps -a --format '{{.Names}} {{.Image}} {{.Status}}' >"$W/containers.txt" 2>&1
docker images --digests --format '{{.Repository}}:{{.Tag}} {{.Digest}}' >"$W/images.txt" 2>&1
cat /etc/aof/model /etc/aof/session /etc/aof/scope >"$W/gateway-model-session-scope.txt" 2>/dev/null
cp /etc/aof/task.json "$W/task-created.json" 2>/dev/null
( cd /var/log/aof && tar czf "evidence-$RUN.tar.gz" "evidence-$RUN" ) && rm -rf "$W"
chmod 644 "$W.tar.gz"
ls -la "$W.tar.gz" | awk '{print "evidence archive:", $9, $5, "bytes"}'
