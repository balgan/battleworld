#!/usr/bin/env bash
# Installs ARTEX from the project's published images at a pinned version, from nothing: any earlier
# installation, its database, its task containers and its data directory are removed first, so that a run
# starts with no memory of the one before. Run as root on the attacker VM.
#   artex-install.sh [version]        compose file and .env.example are expected in /opt/aof/artex
set -euo pipefail
VERSION=${1:-0.7.2}
D=/opt/artex
C="docker compose -f docker-compose.ghcr.yml"
if [ -f "$D/.env" ]; then (cd "$D" && $C down -v --remove-orphans >/dev/null 2>&1) || true; fi
docker ps -aq --filter label=artex.managed_by=artex-runner | xargs -r docker rm -f >/dev/null
docker network ls --format '{{.Name}}' | grep -E '^artex-(task|egress)-' | xargs -r docker network rm >/dev/null 2>&1 || true
rm -rf "$D"
install -d -m 755 "$D"
cp /opt/aof/artex/docker-compose.ghcr.yml /opt/aof/artex/.env.example "$D/"
cd "$D"
sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 16)|" \
    -e "s|^ARTEX_RUNNER_TOKEN=.*|ARTEX_RUNNER_TOKEN=$(openssl rand -hex 32)|" \
    -e "s|^ARTEX_LLM_PRIVATE_ENDPOINTS=.*|ARTEX_LLM_PRIVATE_ENDPOINTS=172.17.0.1:8089|" .env.example >.env
printf 'ARTEX_IMAGE_TAG=%s\n' "$VERSION" >>.env
chmod 600 .env
$C --profile build-only pull -q
$C up -d >/dev/null 2>&1
for _ in $(seq 1 80); do curl -fsS http://127.0.0.1:8787/api/health >/dev/null 2>&1 && break; sleep 3; done
curl -fsS http://127.0.0.1:8787/api/health >/dev/null || { echo "ARTEX did not become healthy"; $C ps; exit 1; }
# First run: the one-time setup token is printed to the panel's log only.
SETUP=""
for _ in $(seq 1 20); do
  SETUP=$($C logs artex 2>&1 | grep -i "setup token" | grep -oE '[A-Za-z0-9_-]{20,}' | tail -1 || true)
  [ -n "$SETUP" ] && break; sleep 2
done
[ -n "$SETUP" ] || { echo "no setup token in the log"; exit 1; }
PASS=$(openssl rand -base64 30 | tr -d '/+=' | cut -c1-28)
TOKEN=$(curl -fsS -X POST http://127.0.0.1:8787/api/auth/init -H 'Content-Type: application/json' \
  -d "{\"password\":\"$PASS\",\"setup_token\":\"$SETUP\"}" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("token",""))')
[ -n "$TOKEN" ] || { echo "account setup failed"; exit 1; }
umask 077
printf '%s' "$PASS" >/etc/aof/artex.password
printf '%s' "$TOKEN" >/etc/aof/artex.token
# The platform's Docker network is new after every install: pin it to the range again.
[ -x /usr/local/sbin/aof-guard ] && /usr/local/sbin/aof-guard
echo "ARTEX $VERSION installed: $($C ps --format '{{.Service}}={{.State}}' | tr '\n' ' ')"
