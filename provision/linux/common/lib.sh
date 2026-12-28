#!/bin/bash
# Shared helpers for Battleworld Linux provisioning. Sourced by run.sh and every step.
BW_BUNDLE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BW_STATE=/var/lib/battleworld
MD=http://metadata.google.internal/computeMetadata/v1
export DEBIAN_FRONTEND=noninteractive
mkdir -p "$BW_STATE/steps" /etc/battleworld

set -a
# shellcheck disable=SC1091
. "$BW_BUNDLE/config/host.env"
[ -f "$BW_BUNDLE/config/role.env" ] && . "$BW_BUNDLE/config/role.env"
set +a

# Lines that start with "WARNING" are also published in the "warnings" guest attribute, which status.sh and
# the start.sh summary print next to the host.
log() {
  echo "[$(date -u +%T)] $*"
  case "$*" in
    WARNING*)
      mkdir -p /var/lib/battleworld
      printf '%s\n' "${*#WARNING: }" >>/var/lib/battleworld/warnings.txt
      curl -sf -X PUT --data "$(paste -sd'|' /var/lib/battleworld/warnings.txt | cut -c1-900)" -H 'Metadata-Flavor: Google' \
        "$MD/instance/guest-attributes/battleworld/warnings" >/dev/null 2>&1 || true ;;
  esac
}

status() {
  log "status: $1"
  curl -sf -X PUT --data "$1" -H 'Metadata-Flavor: Google' "$MD/instance/guest-attributes/battleworld/status" >/dev/null || true
}

run_step() {
  local name=$1 script=$2
  if [ -f "$BW_STATE/steps/$name" ]; then log "step $name: already done"; return 0; fi
  status "step: $name"
  log "step $name: start"
  if bash -euo pipefail "$script"; then
    touch "$BW_STATE/steps/$name"
    log "step $name: ok"
  else
    log "step $name: FAILED"
    status "failed: step $name"
    return 1
  fi
}

# apt can race with boot-time jobs on fresh images; wait for the lock and retry.
apt_retry() {
  local i
  for i in 1 2 3 4 5 6; do
    if apt-get -o DPkg::Lock::Timeout=300 -o Acquire::Retries=3 "$@"; then return 0; fi
    log "apt-get $1 failed (attempt $i), retrying"
    sleep 15
  done
  return 1
}

apt_install() { apt_retry install -y --no-install-recommends "$@"; }

fetch() { # fetch <url> <dest>
  local i
  for i in 1 2 3 4 5; do
    if curl -fsSL --connect-timeout 20 --retry 3 -o "$2" "$1"; then return 0; fi
    sleep 10
  done
  log "download failed: $1"
  return 1
}

wait_tcp() { # wait_tcp <host> <port> [seconds]
  local end=$(( $(date +%s) + ${3:-600} ))
  until (exec 3<>"/dev/tcp/$1/$2") 2>/dev/null; do
    [ "$(date +%s)" -ge "$end" ] && return 1
    sleep 5
  done
}

gcs_token() { curl -sf -H 'Metadata-Flavor: Google' "$MD/instance/service-accounts/default/token" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])'; }
