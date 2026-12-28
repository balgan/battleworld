#!/bin/bash
# End-to-end test of the dev01 role on a workstation with Docker (Linux or macOS).
#
#   provision/roles/dev01/tests/run.sh
#
# Generates the sample content with generator/gitgen.py, starts the same Gitea and Jenkins containers that
# install.sh starts (same compose file, same seeding code from seed/stack.sh), seeds them and runs verify.py.
# Everything is torn down at the end: containers, the compose network and the work directory.
#
# Only host ports 18087 (Gitea), 18088 (Jenkins) and 18222 (git over SSH) are used, bound to 127.0.0.1.
#
# Environment:
#   BWTEST_COMPANY       company.json to generate from          (default: build/sample/company.json)
#   BWTEST_WORKDIR       work directory, must be shareable with Docker (default: a new temp directory)
#   BWTEST_PLUGIN_CACHE  directory of already downloaded Jenkins plugins (optional, speeds up re-runs)
#   BWTEST_KEEP=1        leave the stack running for a look around
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROLE_DIR=$(dirname "$HERE")
REPO_ROOT=$(cd "$ROLE_DIR/../../.." && pwd)
COMPANY_JSON=${BWTEST_COMPANY:-$REPO_ROOT/build/sample/company.json}
WORK=${BWTEST_WORKDIR:-$(mktemp -d "${TMPDIR:-/tmp}/bwtest-dev.XXXXXX")}
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd -P)

export COMPOSE_PROJECT_NAME=bwtest-dev
CI_DIR=$WORK/ci
CONTENT_DIR=$WORK/content/git
STATE_DIR=$WORK/state
GITEA_DATA=$WORK/gitea
JENKINS_DATA=$WORK/jenkins
GITEA_LOGS=$WORK/log-gitea
JENKINS_LOGS=$WORK/log-jenkins
GITEA_CONTAINER=bwtest-dev-gitea
JENKINS_CONTAINER=bwtest-dev-jenkins
GITEA_URL=http://127.0.0.1:18087
JENKINS_URL=http://127.0.0.1:18088

# shellcheck source=../seed/stack.sh
. "$ROLE_DIR/seed/stack.sh"

cleanup() {
  local rc=$?
  if [ "${BWTEST_KEEP:-0}" = 1 ]; then
    echo "BWTEST_KEEP=1: stack left running. Gitea $GITEA_URL, Jenkins $JENKINS_URL, files in $WORK"
    echo "tear down with: (cd $CI_DIR && COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME docker compose down -v) && rm -rf $WORK"
    exit $rc
  fi
  if [ -f "$CI_DIR/docker-compose.yml" ]; then
    ci_compose down -v --remove-orphans >/dev/null 2>&1 || true
  fi
  docker rm -f "$GITEA_CONTAINER" "$JENKINS_CONTAINER" >/dev/null 2>&1 || true
  # Files created by the containers may belong to another uid on Linux.
  rm -rf "$WORK" 2>/dev/null || docker run --rm -v "$WORK:/w" --entrypoint sh gitea/gitea:1.19.4 -c 'rm -rf /w/* /w/.[!.]*' >/dev/null 2>&1 || true
  rm -rf "$WORK" 2>/dev/null || true
  exit $rc
}
trap cleanup EXIT

step() { echo; echo "=== $* ==="; }

step "generate content from $(basename "$(dirname "$COMPANY_JSON")")/$(basename "$COMPANY_JSON")"
(cd "$REPO_ROOT" && python3 -m generator.gitgen "$COMPANY_JSON" "$CONTENT_DIR")
(cd "$REPO_ROOT" && python3 -m generator.gitgen "$COMPANY_JSON" "$WORK/content-again") >/dev/null
if diff -r "$CONTENT_DIR" "$WORK/content-again" >/dev/null; then
  echo "generator output is deterministic"
else
  echo "FAIL: two generator runs differ"; exit 1
fi
rm -rf "$WORK/content-again"

eval "$(python3 - "$COMPANY_JSON" <<'PY'
import json, shlex, sys
co = json.load(open(sys.argv[1]))
c = co["credentials"]
print("BW_DOMAIN=%s" % shlex.quote(co["company"]["domain"]))
print("BW_AD_DOMAIN=%s" % shlex.quote(co["ad"]["dns_domain"]))
print("BW_COMPANY_NAME=%s" % shlex.quote(co["company"]["name"]))
print("GITEA_ADMIN_USER=%s" % shlex.quote(c["gitea_admin"]["username"]))
print("GITEA_ADMIN_PASSWORD=%s" % shlex.quote(c["gitea_admin"]["password"]))
print("JENKINS_ADMIN_USER=%s" % shlex.quote(c["jenkins_admin"]["username"]))
print("JENKINS_ADMIN_PASSWORD=%s" % shlex.quote(c["jenkins_admin"]["password"]))
PY
)"

step "compose project in $CI_DIR"
mkdir -p "$CI_DIR" "$STATE_DIR" "$GITEA_DATA" "$JENKINS_DATA" "$GITEA_LOGS" "$JENKINS_LOGS"
cp "$ROLE_DIR/docker-compose.yml" "$CI_DIR/docker-compose.yml"
docker pull -q gitea/gitea:1.19.4 >/dev/null
ci_write_env \
  "GITEA_APP_NAME=$BW_COMPANY_NAME Git" \
  "GITEA_DOMAIN=git.$BW_DOMAIN" \
  "GITEA_ROOT_URL=https://git.$BW_DOMAIN/" \
  "GITEA_TRUSTED_PROXIES=127.0.0.0/8,::1/128,172.16.0.0/12,192.168.0.0/16" \
  "GITEA_HTTP_PORT=18087" \
  "GITEA_SSH_PORT=18222" \
  "GITEA_DATA=$GITEA_DATA" \
  "GITEA_LOGS=$GITEA_LOGS" \
  "GITEA_CONTAINER=$GITEA_CONTAINER" \
  "JENKINS_HTTP_PORT=18088" \
  "JENKINS_DATA=$JENKINS_DATA" \
  "JENKINS_LOGS=$JENKINS_LOGS" \
  "JENKINS_CONTAINER=$JENKINS_CONTAINER" \
  "JENKINS_ADMIN_USER=$JENKINS_ADMIN_USER" \
  "JENKINS_ADMIN_PASSWORD=$JENKINS_ADMIN_PASSWORD" \
  "JENKINS_PUBLIC_URL=http://dev01.$BW_AD_DOMAIN:8080/" \
  "JENKINS_ADMIN_EMAIL=helpdesk@$BW_DOMAIN" \
  "JENKINS_HEAP=768m" \
  "DOCKER_GID=$(ci_docker_gid)" \
  "CI_BIND=127.0.0.1"
ci_compose config -q
ci_pull

step "gitea: start and seed"
ci_start_gitea
ci_seed_gitea
cp "$STATE_DIR/gitea-token" "$WORK/admin-token"

step "gitea: seeding again changes nothing"
ci_seed_gitea | tee "$WORK/reseed.log"
if grep -q "commits pushed" "$WORK/reseed.log"; then echo "FAIL: second seeding pushed again"; exit 1; fi

step "jenkins: plugins, jobs, build history, credentials"
ci_deploy_key
if [ -n "${BWTEST_PLUGIN_CACHE:-}" ] && [ -d "$BWTEST_PLUGIN_CACHE" ]; then
  mkdir -p "$JENKINS_DATA/plugins" && cp "$BWTEST_PLUGIN_CACHE"/*.jpi "$JENKINS_DATA/plugins/" 2>/dev/null || true
fi
ci_prepare_jenkins
ci_start_jenkins

step "verify"
export GITEA_URL JENKINS_URL GITEA_CONTAINER JENKINS_CONTAINER CONTENT_DIR STATE_DIR GITEA_LOGS JENKINS_LOGS JENKINS_DATA \
  GITEA_ADMIN_USER GITEA_ADMIN_PASSWORD JENKINS_ADMIN_USER JENKINS_ADMIN_PASSWORD COMPANY_JSON WORK
python3 "$HERE/verify.py"

step "restart both containers (what a reboot does) and verify again"
docker restart "$GITEA_CONTAINER" "$JENKINS_CONTAINER" >/dev/null
ci_wait_http "$GITEA_URL/api/v1/version" 300
ci_wait_http "$JENKINS_URL/login" 600
python3 "$HERE/verify.py" --after-restart

echo
echo "ALL TESTS PASSED"
