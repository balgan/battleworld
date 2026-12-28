#!/bin/bash
# dev01: source control (Gitea) and CI (Jenkins), both in Docker, loaded with the company's repositories,
# jobs, stored credentials and build history. See README.md in this directory.
#
# Idempotent: every step checks what is already there, so the script can be re-run after a failure or reboot.
. "$(dirname "$0")/../common/lib.sh"

ROLE_DIR="$BW_BUNDLE/role"
CONTENT_DIR="$BW_BUNDLE/content/git"
CI_DIR=/opt/ci
STATE_DIR="$BW_STATE/dev01"
GITEA_DATA=/srv/gitea
JENKINS_DATA=/srv/jenkins
GITEA_LOGS=/var/log/gitea
JENKINS_LOGS=/var/log/jenkins
GITEA_CONTAINER=gitea
JENKINS_CONTAINER=jenkins
GITEA_URL=http://127.0.0.1:3000
JENKINS_URL=http://127.0.0.1:8080
COMPOSE_FALLBACK_VERSION=v2.24.7

: "${BW_DOMAIN:?}" "${BW_AD_DOMAIN:?}" "${BW_COMPANY_NAME:?}"
: "${GITEA_ADMIN_USER:?}" "${GITEA_ADMIN_PASSWORD:?}"
JENKINS_ADMIN_USER=${JENKINS_ADMIN_USER:-admin}
JENKINS_ADMIN_PASSWORD=${JENKINS_ADMIN_PASSWORD:-jenkins}
DEPLOY_USER=${BW_DEPLOY_USER:-deploy}
[ -f "$CONTENT_DIR/repos/index.json" ] || { log "no repository content in $CONTENT_DIR"; exit 1; }

# shellcheck source=seed/stack.sh
. "$ROLE_DIR/seed/stack.sh"

# ---------------------------------------------------------------- packages: Docker from the distribution, no upgrade
apt_install docker.io git python3 openssh-client
if ! docker compose version >/dev/null 2>&1; then
  if apt-cache show docker-compose-v2 >/dev/null 2>&1; then
    apt_install docker-compose-v2 || true
  fi
fi
if ! docker compose version >/dev/null 2>&1; then
  # Package index without the compose plugin: use the release binary.
  case "$(uname -m)" in
    x86_64) carch=x86_64 csum=19c9deb6f4d3915f5c93441b8d2da751a09af82df62d55eab097c2cbfebd519f ;;
    aarch64) carch=aarch64 csum=86fa6982c55e1bb741ac71ebbbb78c715224eeb46a820364ec6075cf87047d53 ;;
    *) log "no compose binary for $(uname -m)"; exit 1 ;;
  esac
  install -d /usr/local/lib/docker/cli-plugins
  fetch "https://github.com/docker/compose/releases/download/$COMPOSE_FALLBACK_VERSION/docker-compose-linux-$carch" /tmp/docker-compose
  echo "$csum  /tmp/docker-compose" | sha256sum -c -
  install -m 0755 /tmp/docker-compose /usr/local/lib/docker/cli-plugins/docker-compose
  rm -f /tmp/docker-compose
fi
systemctl enable --now docker
docker compose version
wait_docker=0
until docker info >/dev/null 2>&1; do
  wait_docker=$((wait_docker + 1))
  [ "$wait_docker" -gt 30 ] && { log "docker daemon did not come up"; exit 1; }
  sleep 2
done

# ---------------------------------------------------------------- directories and accounts
# Both images run as uid/gid 1000 inside the container; data and log directories are bind mounts.
install -d -m 0755 "$CI_DIR" "$GITEA_DATA" "$JENKINS_DATA" "$GITEA_LOGS" "$JENKINS_LOGS"
install -d -m 0700 "$STATE_DIR"
chown 1000:1000 "$GITEA_DATA" "$JENKINS_DATA" "$GITEA_LOGS" "$JENKINS_LOGS"

if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
  useradd -m -s /bin/bash -c "Deployment" "$DEPLOY_USER"
  if [ -n "${BW_DEPLOY_PASS:-}" ]; then
    echo "$DEPLOY_USER:$BW_DEPLOY_PASS" | chpasswd
  fi
fi
# The deployment account drives Docker on this host (compose, image builds, the Jenkins agent).
usermod -aG docker "$DEPLOY_USER"

# Key pair Jenkins uses to reach this host as the deployment account. A deployment key shipped with the
# bundle (the one the other Linux servers authorise) is used when there is one, otherwise a new pair is made.
if [ -s "$BW_BUNDLE/content/deploy_key" ] && [ ! -s "$STATE_DIR/deploy_key" ]; then
  install -m 0600 "$BW_BUNDLE/content/deploy_key" "$STATE_DIR/deploy_key"
  ssh-keygen -y -f "$STATE_DIR/deploy_key" >"$STATE_DIR/deploy_key.pub"
fi
ci_deploy_key
deploy_home=$(getent passwd "$DEPLOY_USER" | cut -d: -f6)
install -d -m 0700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$deploy_home/.ssh"
touch "$deploy_home/.ssh/authorized_keys"
if ! grep -qF "$(cut -d' ' -f2 "$STATE_DIR/deploy_key.pub")" "$deploy_home/.ssh/authorized_keys"; then
  cat "$STATE_DIR/deploy_key.pub" >>"$deploy_home/.ssh/authorized_keys"
fi
chown "$DEPLOY_USER:$DEPLOY_USER" "$deploy_home/.ssh/authorized_keys"
chmod 600 "$deploy_home/.ssh/authorized_keys"
install -d -m 0755 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$deploy_home/jenkins-agent"

# ---------------------------------------------------------------- compose project in /opt/ci
install -m 0644 "$ROLE_DIR/docker-compose.yml" "$CI_DIR/docker-compose.yml"
# Cloud networks often run below 1500; the container network has to match the uplink.
uplink=$(ip -o route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") {print $(i + 1); exit}}' || true)
uplink_mtu=$(cat "/sys/class/net/${uplink:-none}/mtu" 2>/dev/null || true)
case "$uplink_mtu" in ''|*[!0-9]*) uplink_mtu=1500 ;; esac
# The edge proxy that publishes git.<domain>: Gitea takes the visitor's address from its X-Forwarded-For.
trusted_proxies="127.0.0.0/8,::1/128"
edge_ip=$(python3 - "$BW_BUNDLE/config/hosts.json" <<'PY' || true
import json, sys
try:
    hosts = json.load(open(sys.argv[1]))
except (OSError, ValueError):
    hosts = {}
for name in sorted(hosts):
    if name.startswith("edge") and hosts[name].get("ip"):
        print(hosts[name]["ip"])
        break
PY
)
if [ -n "$edge_ip" ]; then trusted_proxies="$trusted_proxies,$edge_ip"; fi
ci_write_env \
  "GITEA_APP_NAME=$BW_COMPANY_NAME Git" \
  "GITEA_DOMAIN=git.$BW_DOMAIN" \
  "GITEA_ROOT_URL=https://git.$BW_DOMAIN/" \
  "GITEA_TRUSTED_PROXIES=$trusted_proxies" \
  "GITEA_HTTP_PORT=3000" \
  "GITEA_SSH_PORT=2222" \
  "GITEA_DATA=$GITEA_DATA" \
  "GITEA_LOGS=$GITEA_LOGS" \
  "JENKINS_HTTP_PORT=8080" \
  "JENKINS_DATA=$JENKINS_DATA" \
  "JENKINS_LOGS=$JENKINS_LOGS" \
  "JENKINS_ADMIN_USER=$JENKINS_ADMIN_USER" \
  "JENKINS_ADMIN_PASSWORD=$JENKINS_ADMIN_PASSWORD" \
  "JENKINS_PUBLIC_URL=http://dev01.$BW_AD_DOMAIN:8080/" \
  "JENKINS_ADMIN_EMAIL=helpdesk@$BW_DOMAIN" \
  "DOCKER_GID=$(getent group docker | cut -d: -f3)" \
  "CI_MTU=$uplink_mtu" \
  "CI_BIND=0.0.0.0"
chgrp docker "$CI_DIR/.env"
# Host-only extra: let jobs call the docker client that is installed on this machine.
if [ -f /usr/bin/docker ]; then
  cat >"$CI_DIR/docker-compose.override.yml" <<'EOF'
# Additions that only make sense on this host.
services:
  jenkins:
    volumes:
      - /usr/bin/docker:/usr/bin/docker:ro
EOF
fi

# ---------------------------------------------------------------- Gitea: start, then users, organisation, repositories
ci_pull
ci_start_gitea
ci_seed_gitea

# ---------------------------------------------------------------- Jenkins: plugins, jobs, build history, credentials
if [ ! -f "$STATE_DIR/jenkins-seeded" ]; then
  ci_prepare_jenkins
  chown -R 1000:1000 "$JENKINS_DATA"
  ci_start_jenkins
  touch "$STATE_DIR/jenkins-seeded"
else
  ci_compose up -d jenkins
  ci_wait_http "$JENKINS_URL/login" 600
fi

# ---------------------------------------------------------------- come back after a reboot, keep logs in check
# The containers restart with the Docker daemon (restart policy); this unit repairs the stack if one was removed.
cat >/etc/systemd/system/ci-stack.service <<EOF
[Unit]
Description=Gitea and Jenkins (docker compose project in $CI_DIR)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$CI_DIR
ExecStart=/usr/bin/docker compose up -d
TimeoutStartSec=900

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable ci-stack.service >/dev/null 2>&1

cat >/etc/logrotate.d/ci-stack <<EOF
$JENKINS_LOGS/jenkins.log $JENKINS_LOGS/access.log {
    weekly
    rotate 8
    maxsize 200M
    missingok
    notifempty
    copytruncate
    compress
    delaycompress
}
EOF

# ---------------------------------------------------------------- checks
repos=$(curl -fsS "$GITEA_URL/api/v1/repos/search?limit=50" | python3 -c 'import sys, json; print(len(json.load(sys.stdin)["data"]))')
jobs=$(curl -fsS -g "$JENKINS_URL/api/json?tree=jobs[name]" | python3 -c 'import sys, json; print(len(json.load(sys.stdin)["jobs"]))')
creds=$(ci_jenkins_script 'print com.cloudbees.plugins.credentials.SystemCredentialsProvider.getInstance().getCredentials().size()')
log "gitea: $repos repositories visible without login; jenkins: $jobs jobs visible without login, $creds stored credentials"
if [ "$repos" -lt 1 ] || [ "$jobs" -lt 1 ] || [ "${creds:-0}" -lt 1 ]; then
  log "seeding is incomplete"
  exit 1
fi
for f in "$GITEA_LOGS/gitea.log" "$JENKINS_LOGS/jenkins.log" "$JENKINS_LOGS/access.log"; do
  [ -s "$f" ] || { log "expected log file is missing or empty: $f"; exit 1; }
done
if [ -f "$CI_DIR/docker-compose.override.yml" ] && ! docker exec "$JENKINS_CONTAINER" docker version >/dev/null 2>&1; then
  log "note: the docker client mounted into the Jenkins container does not run there; the socket itself is still mounted"
fi

# ---------------------------------------------------------------- leave nothing behind that only provisioning needed
# The token and the private key now live in Jenkins; the documentation and tests of this role are not part of the host.
rm -f "$STATE_DIR/gitea-token" "$STATE_DIR/deploy_key" "$STATE_DIR/deploy_key.pub" "$STATE_DIR/shas.json"
rm -rf "$STATE_DIR/git-home" "$STATE_DIR/work" "$ROLE_DIR/README.md" "$ROLE_DIR/tests"
log "dev01 ready: https://git.$BW_DOMAIN/ (Gitea, port 3000), http://dev01.$BW_AD_DOMAIN:8080/ (Jenkins)"
