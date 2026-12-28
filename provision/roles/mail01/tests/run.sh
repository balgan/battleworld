#!/bin/bash
# End-to-end test of the mail01 role on a workstation with Docker (Linux or macOS).
#
#   provision/roles/mail01/tests/run.sh
#
# Generates the sample mail content with generator/mailgen.py, starts the same two containers install.sh starts
# (same compose.yaml, same functions from lib/stack.sh), seeds them and runs verify.py against the result, then
# restarts both containers the way a reboot would and checks again. Everything is removed at the end: containers,
# named volumes, the network and the work directory.
#
# Host ports, loopback only: 18084 webmail, 18085 SMTP, 18086 submission, 18143 IMAP.
#
# Environment:
#   BWTEST_COMPANY   company.json to generate from                  (default: build/sample/company.json)
#   BWTEST_WORKDIR   work directory, must be shareable with Docker  (default: a new temporary directory)
#   BWTEST_SUBNET    /24 for the test network                       (default: 192.168.213.0/24)
#   BWTEST_KEEP=1    leave the stack running for a look around
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROLE_DIR=$(dirname "$HERE")
REPO_ROOT=$(cd "$ROLE_DIR/../../.." && pwd)
COMPANY_JSON=${BWTEST_COMPANY:-$REPO_ROOT/build/sample/company.json}
WORK=${BWTEST_WORKDIR:-$(mktemp -d "${TMPDIR:-/tmp}/bwtest-mail.XXXXXX")}
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd -P)

MAIL_ROLE=$ROLE_DIR
MAIL_ETC=$WORK/etc
MAIL_CONTENT=$WORK/content/mail
MAIL_PROJECT=bwtest-mail
MAIL_OVERLAY=compose.test.yaml
MAIL_CONTAINER=bwtest-mail-server
WEBMAIL_CONTAINER=bwtest-mail-webmail
MAIL_NETWORK=bwtest-mail-net
MAIL_SUBNET=${BWTEST_SUBNET:-192.168.213.0/24}
MAIL_DATA=bwtest-mail-data
MAIL_STATE=bwtest-mail-state
WEBMAIL_DB=bwtest-mail-webmail
MAIL_LOGS=$WORK/log-mail
WEBMAIL_LOGS=$WORK/log-webmail
# The test plays the edge proxy from inside the mail server container, so that address is the trusted proxy.
MAIL_PROXY_IP=${MAIL_SUBNET%.*}.10
MAIL_CERT_NAMES="mail01 10.10.10.30"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE

# shellcheck source=../lib/stack.sh
. "$ROLE_DIR/lib/stack.sh"

cleanup() {
  local rc=$?
  if [ "${BWTEST_KEEP:-0}" = 1 ]; then
    echo "BWTEST_KEEP=1: stack left running (webmail http://127.0.0.1:18084/, IMAP 18143, SMTP 18085/18086), files in $WORK"
    echo "tear down with: (cd $MAIL_ETC && docker compose down -v --remove-orphans); rm -rf $WORK"
    exit $rc
  fi
  if [ -f "$MAIL_ETC/.env" ]; then
    mail_compose down -v --remove-orphans >/dev/null 2>&1 || true
  fi
  docker rm -f -v "$MAIL_CONTAINER" "$WEBMAIL_CONTAINER" >/dev/null 2>&1 || true
  docker volume rm -f "$MAIL_DATA" "$MAIL_STATE" "$WEBMAIL_DB" >/dev/null 2>&1 || true
  docker network rm "$MAIL_NETWORK" >/dev/null 2>&1 || true
  rm -rf "$WORK" 2>/dev/null || true
  if [ "$rc" = 0 ]; then echo; echo "mail01 test: PASS"; else echo; echo "mail01 test: FAIL (exit $rc)"; fi
  exit $rc
}
trap cleanup EXIT

step() { echo; echo "=== $* ==="; }

step "generate content from $(basename "$(dirname "$COMPANY_JSON")")/$(basename "$COMPANY_JSON")"
(cd "$REPO_ROOT" && python3 -m generator.mailgen "$COMPANY_JSON" "$MAIL_CONTENT")
(cd "$REPO_ROOT" && python3 -m generator.mailgen "$COMPANY_JSON" "$WORK/content-again") >/dev/null
if diff -r "$MAIL_CONTENT" "$WORK/content-again" >/dev/null; then
  echo "generator output is deterministic"
else
  echo "FAIL: two generator runs differ"
  exit 1
fi
rm -rf "$WORK/content-again"
mail_tool check "$MAIL_CONTENT"

eval "$(python3 - "$COMPANY_JSON" <<'PY'
import json, shlex, sys
co = json.load(open(sys.argv[1]))
print("MAIL_DOMAIN=%s" % shlex.quote(co["company"]["domain"]))
print("MAIL_COMPANY=%s" % shlex.quote(co["company"]["name"]))
print("export MAIL_POSTMASTER_PASSWORD=%s" % shlex.quote(co["credentials"]["mail_postmaster"]["password"]))
PY
)"

step "configuration (the same functions install.sh calls)"
mkdir -p "$MAIL_LOGS" "$WEBMAIL_LOGS"
mail_write_env
mail_render_config
mail_pull
mail_render_accounts
mail_make_cert

step "start"
mail_up 420

step "seed"
time mail_seed_maildirs
mail_seed_identities

step "repeat configuration and seeding (what a re-run of install.sh does before its marker is written)"
key_before=$(grep '^WEBMAIL_DES_KEY=' "$MAIL_ETC/.env")
mail_write_env
[ "$key_before" = "$(grep '^WEBMAIL_DES_KEY=' "$MAIL_ETC/.env")" ] || { echo "FAIL: webmail key changed on re-run"; exit 1; }
mail_render_config
mail_make_cert
mail_up 420
mail_seed_maildirs
mail_seed_identities
mail_selfcheck
MAIL_CHECK_PASSWORD=$MAIL_POSTMASTER_PASSWORD mail_imap_check 18143 "postmaster@$MAIL_DOMAIN"

verify() {
  python3 "$HERE/verify.py" --content "$MAIL_CONTENT" --company "$COMPANY_JSON" \
    --mail-container "$MAIL_CONTAINER" --webmail-container "$WEBMAIL_CONTAINER" \
    --mail-logs "$MAIL_LOGS" --webmail-logs "$WEBMAIL_LOGS" --proxy-ip "$MAIL_PROXY_IP" --etc "$MAIL_ETC" "$@"
}

step "verify"
verify

step "restart both containers (reboot) and verify again"
docker restart "$MAIL_CONTAINER" "$WEBMAIL_CONTAINER" >/dev/null
mail_wait_ready 420
verify --after-restart
