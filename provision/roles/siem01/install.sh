#!/bin/bash
# siem01: the SIEM of the range. Wazuh manager, indexer and dashboard as three containers on Docker
# (single node, open source only), with the Battleworld rules, agent groups and dashboards.
#
# Run by provision/linux/run.sh as root under `bash -euo pipefail`, after common/base.sh and before
# common/telemetry.sh. Safe to run again: every step checks or overwrites, nothing is created twice.
# Everything comes back by itself after a reboot (Docker restart policies, sysctl.d, systemd timers).
#
# The stack itself is deployed by bin/bw-siem, the same program the local test (tests/run-tests.sh) drives,
# so this script only prepares the host around it.
. "$(dirname "$0")/../common/lib.sh"

ROLE="$BW_BUNDLE/role"
SIEM_HOME=/opt/battleworld/siem
TESTED_VERSION=4.14.12
COMPOSE_FALLBACK=v2.29.7

: "${WAZUH_DASHBOARD_PASSWORD:?WAZUH_DASHBOARD_PASSWORD is missing from config/role.env}"
: "${WAZUH_API_PASSWORD:?WAZUH_API_PASSWORD is missing from config/role.env}"

# ---------------------------------------------------------------- kernel setting the indexer needs
# The Wazuh indexer (OpenSearch) refuses to start below 262144. Ubuntu 22.04 has 65530; Ubuntu 24.04 ships
# a higher value already, which must not be lowered. The file is only written where the value is too low,
# and stays from then on (a second run finds 262144 and leaves the file alone).
if [ "$(sysctl -n vm.max_map_count 2>/dev/null || echo 0)" -lt 262144 ]; then
  cat >/etc/sysctl.d/90-battleworld-siem.conf <<'EOF'
# Wazuh indexer (OpenSearch) refuses to start with the default of 65530.
vm.max_map_count = 262144
EOF
  sysctl -q -w vm.max_map_count=262144
fi

# ---------------------------------------------------------------- Docker and the compose plugin
if ! command -v docker >/dev/null 2>&1; then
  apt_retry update
  apt_install docker.io
fi
command -v python3 >/dev/null 2>&1 || apt_install python3
if [ ! -f /etc/docker/daemon.json ]; then
  mkdir -p /etc/docker
  cat >/etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "50m", "max-file": "3" }
}
EOF
  systemctl restart docker 2>/dev/null || true
fi
systemctl enable --now docker >/dev/null 2>&1
for _ in $(seq 1 30); do
  docker info >/dev/null 2>&1 && break
  sleep 2
done
docker info >/dev/null 2>&1 || { log "docker daemon is not running"; exit 1; }

if ! docker compose version >/dev/null 2>&1; then
  apt_install docker-compose-v2 >/dev/null 2>&1 || true
fi
if ! docker compose version >/dev/null 2>&1; then
  # Older package mirrors do not carry docker-compose-v2: take the plugin binary from the project's releases.
  mkdir -p /usr/local/lib/docker/cli-plugins
  fetch "https://github.com/docker/compose/releases/download/${COMPOSE_FALLBACK}/docker-compose-linux-$(uname -m)" \
        /usr/local/lib/docker/cli-plugins/docker-compose
  chmod 0755 /usr/local/lib/docker/cli-plugins/docker-compose
fi
docker compose version >/dev/null 2>&1 || { log "docker compose is not available"; exit 1; }

# ---------------------------------------------------------------- stack files
# Copying over an existing installation keeps what bw-siem generated there (.env, certificates, password
# hashes) and rewrites files in place, which is what the containers' single-file mounts need.
install -d -m 0750 "$SIEM_HOME"
cp -R "$ROLE/stack/." "$SIEM_HOME/"
install -m 0755 "$ROLE/bin/bw-siem" /usr/local/sbin/bw-siem
if [ -f "$BW_BUNDLE/config/hosts.json" ]; then
  install -m 0644 "$BW_BUNDLE/config/hosts.json" "$SIEM_HOME/hosts.json"
else
  log "WARNING: config/hosts.json is missing, agents are put into groups by operating system and name only"
fi

# ---------------------------------------------------------------- deploy
# The manager must not be older than the agents, which common/telemetry.sh installs as BW_WAZUH_VERSION.
export BW_SIEM_VERSION="${BW_WAZUH_VERSION:-$TESTED_VERSION}"
if [ "$BW_SIEM_VERSION" != "$TESTED_VERSION" ]; then
  log "WARNING: siem01 runs Wazuh $BW_SIEM_VERSION; its configuration was written for and tested with $TESTED_VERSION"
fi
# Half of the memory stays with the operating system for the file cache, as OpenSearch wants it.
mem_mb=$(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo)
if [ "$mem_mb" -ge 15000 ]; then heap=4g; elif [ "$mem_mb" -ge 7500 ]; then heap=2g; else heap=1g; fi
# Containers must not send larger packets than the host's network carries (1460 on GCP).
nic=$(ip -o route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") {print $(i + 1); exit}}' || true)
host_mtu=$(cat "/sys/class/net/${nic:-none}/mtu" 2>/dev/null || echo 1460)
[ "$host_mtu" -gt 1500 ] && host_mtu=1500
export BW_SIEM_MTU="${BW_SIEM_MTU:-$host_mtu}"
export BW_SIEM_HOME="$SIEM_HOME"
export BW_SIEM_INDEXER_HEAP="${BW_SIEM_INDEXER_HEAP:-$heap}"
export BW_SIEM_TITLE="${BW_COMPANY_NAME:-Battleworld} SIEM"
export WAZUH_DASHBOARD_PASSWORD WAZUH_API_PASSWORD

status "siem: starting the Wazuh stack"
/usr/local/sbin/bw-siem deploy

# ---------------------------------------------------------------- recurring jobs
# The jobs read their settings (including the API password) from $SIEM_HOME/.env, which only root can read.
cat >/etc/systemd/system/bw-siem-groups.service <<EOF
[Unit]
Description=Battleworld SIEM: put enrolled agents into their groups
After=docker.service
Wants=docker.service

[Service]
Type=oneshot
Environment=BW_SIEM_HOME=$SIEM_HOME
ExecStart=/usr/local/sbin/bw-siem assign-groups
EOF
cat >/etc/systemd/system/bw-siem-groups.timer <<'EOF'
[Unit]
Description=Battleworld SIEM: agent group assignment every minute

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=5s

[Install]
WantedBy=timers.target
EOF
cat >/etc/systemd/system/bw-siem-fields.service <<EOF
[Unit]
Description=Battleworld SIEM: refresh the field lists of the dashboard index patterns
After=docker.service
Wants=docker.service

[Service]
Type=oneshot
Environment=BW_SIEM_HOME=$SIEM_HOME
ExecStart=/usr/local/sbin/bw-siem refresh-fields
EOF
cat >/etc/systemd/system/bw-siem-fields.timer <<'EOF'
[Unit]
Description=Battleworld SIEM: field list refresh every 30 minutes

[Timer]
OnBootSec=10min
OnUnitActiveSec=30min
AccuracySec=1min

[Install]
WantedBy=timers.target
EOF
cat >/etc/systemd/system/bw-siem-prune.service <<EOF
[Unit]
Description=Battleworld SIEM: remove the oldest raw events when the disk runs short
After=docker.service
Wants=docker.service

[Service]
Type=oneshot
Environment=BW_SIEM_HOME=$SIEM_HOME
ExecStart=/usr/local/sbin/bw-siem prune
EOF
cat >/etc/systemd/system/bw-siem-prune.timer <<'EOF'
[Unit]
Description=Battleworld SIEM: disk space check every 30 minutes

[Timer]
OnBootSec=20min
OnUnitActiveSec=30min
AccuracySec=1min

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now bw-siem-groups.timer bw-siem-fields.timer bw-siem-prune.timer >/dev/null 2>&1

# ---------------------------------------------------------------- evidence export
# The manager writes alerts.json, archives.json and their daily rotations into a Docker volume. Give that
# directory a stable host path; role/ship.conf lists the files and the common log shipper (installed by
# common/telemetry.sh, every 5 minutes and at shutdown) uploads them to the evidence bucket.
logs_dir=$(docker volume inspect -f '{{ .Mountpoint }}' bw-siem_wazuh_logs 2>/dev/null || true)
if [ -n "$logs_dir" ] && [ -d "$logs_dir" ]; then
  ln -sfn "$logs_dir" /var/log/wazuh-manager
else
  log "WARNING: the manager log volume was not found, alerts and archives will not reach the evidence bucket"
fi

/usr/local/sbin/bw-siem status || true
log "siem01: dashboard on https://${BW_HOST:-siem01} port 443 (user admin), agents enrol on 1515 and report on 1514"
