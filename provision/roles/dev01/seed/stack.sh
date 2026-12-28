#!/bin/bash
# Bring-up and seeding steps for the dev01 stack (Gitea + Jenkins).
# Sourced by install.sh on the host and by tests/run.sh on a workstation, so both run the same code.
#
# The caller sets:
#   ROLE_DIR       this role: docker-compose.yml, jenkins/, seed/
#   CI_DIR         where docker-compose.yml and its .env live            (host: /opt/ci)
#   CONTENT_DIR    generator output for this host                        (<bundle>/content/git)
#   STATE_DIR      private working directory for the token, key and git scratch space
#   GITEA_URL      how this machine reaches Gitea                        (host: http://127.0.0.1:3000)
#   JENKINS_URL    how this machine reaches Jenkins                      (host: http://127.0.0.1:8080)
#   GITEA_CONTAINER, JENKINS_CONTAINER, JENKINS_DATA
#   GITEA_ADMIN_USER, GITEA_ADMIN_PASSWORD, JENKINS_ADMIN_USER, JENKINS_ADMIN_PASSWORD

JENKINS_VERSION=2.426.2

ci_log() { echo "[$(date -u +%T)] ci: $*"; }

# docker compose in the stack directory: picks up docker-compose.yml, an optional override file and .env.
ci_compose() { (cd "$CI_DIR" && docker compose "$@"); }

ci_wait_http() { # ci_wait_http <url> [seconds] [expected status]
  local url=$1 end=$(( $(date +%s) + ${2:-300} )) want=${3:-200} code
  while :; do
    code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "$url" || true)
    [ "$code" = "$want" ] && return 0
    if [ "$(date +%s)" -ge "$end" ]; then
      ci_log "timeout waiting for $url (last status: $code)"
      return 1
    fi
    sleep 4
  done
}

# Group id that owns the Docker socket as containers see it (differs between hosts).
ci_docker_gid() {
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock --entrypoint stat gitea/gitea:1.19.4 -c '%g' /var/run/docker.sock
}

ci_env_get() { # ci_env_get <KEY>: value from an existing .env, empty when absent
  [ -f "$CI_DIR/.env" ] || return 0
  sed -n "s/^$1=//p" "$CI_DIR/.env" | head -n1 | sed "s/^'//; s/'$//"
}

# Write the compose .env. Arguments are KEY=VALUE pairs; values are single-quoted in the file.
# The Gitea secret key is generated once and then kept.
ci_write_env() {
  local secret kv tmp
  secret=$(ci_env_get GITEA_SECRET_KEY)
  [ -n "$secret" ] || secret=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  tmp="$CI_DIR/.env.new"
  {
    echo "# Settings for docker-compose.yml in this directory."
    echo "GITEA_SECRET_KEY='$secret'"
    for kv in "$@"; do
      printf "%s='%s'\n" "${kv%%=*}" "$(printf '%s' "${kv#*=}" | tr -d "'")"
    done
  } >"$tmp"
  chmod 640 "$tmp"
  mv -f "$tmp" "$CI_DIR/.env"
}

ci_pull() {
  local i
  for i in 1 2 3 4 5; do
    if ci_compose pull -q; then return 0; fi
    ci_log "image pull failed (attempt $i), retrying"
    sleep 20
  done
  return 1
}

ci_start_gitea() {
  ci_compose up -d gitea
  ci_wait_http "$GITEA_URL/api/v1/version" 300
}

ci_seed_gitea() {
  GITEA_ADMIN_USER="$GITEA_ADMIN_USER" GITEA_ADMIN_PASSWORD="$GITEA_ADMIN_PASSWORD" \
    python3 "$ROLE_DIR/seed/seed_gitea.py" --url "$GITEA_URL" --container "$GITEA_CONTAINER" \
      --content "$CONTENT_DIR" --state "$STATE_DIR"
}

# Key pair for the deployment account. The private half ends up in the Jenkins credential store.
ci_deploy_key() {
  if [ ! -s "$STATE_DIR/deploy_key" ]; then
    rm -f "$STATE_DIR/deploy_key" "$STATE_DIR/deploy_key.pub"
    ssh-keygen -q -t ed25519 -N '' -C "jenkins@dev01" -f "$STATE_DIR/deploy_key"
  fi
}

ci_prepare_jenkins() {
  bash "$ROLE_DIR/seed/fetch-plugins.sh" "$ROLE_DIR/jenkins/plugins.txt" "$JENKINS_DATA/plugins"
  python3 "$ROLE_DIR/seed/seed_jenkins.py" --home "$JENKINS_DATA" --content "$CONTENT_DIR/jenkins" --role "$ROLE_DIR" \
    --gitea-token-file "$STATE_DIR/gitea-token" --deploy-key-file "$STATE_DIR/deploy_key" \
    --shas "$STATE_DIR/shas.json" --version "$JENKINS_VERSION"
}

ci_start_jenkins() {
  local end attempt
  ci_compose up -d jenkins
  # The controller imports bootstrap.json while it starts and removes the file afterwards. A controller that
  # was already running (re-run after an interrupted install) only picks the file up after a restart.
  for attempt in 1 2; do
    ci_wait_http "$JENKINS_URL/login" 600
    end=$(( $(date +%s) + 60 ))
    while [ -e "$JENKINS_DATA/bootstrap/bootstrap.json" ] && [ "$(date +%s)" -lt "$end" ]; do sleep 3; done
    [ -e "$JENKINS_DATA/bootstrap/bootstrap.json" ] || return 0
    [ "$attempt" = 1 ] && ci_compose restart jenkins && sleep 5
  done
  ci_log "Jenkins did not import bootstrap.json"
  return 1
}

# Run a Groovy script on the controller as the admin user (script console) and print its output.
ci_jenkins_script() {
  local jar crumb rc=0
  jar=$(mktemp)
  crumb=$(curl -fsS -c "$jar" -u "$JENKINS_ADMIN_USER:$JENKINS_ADMIN_PASSWORD" "$JENKINS_URL/crumbIssuer/api/json" \
    | python3 -c 'import sys, json; d = json.load(sys.stdin); print(d["crumbRequestField"] + ": " + d["crumb"])') || rc=$?
  if [ "$rc" = 0 ]; then
    curl -fsS -b "$jar" -u "$JENKINS_ADMIN_USER:$JENKINS_ADMIN_PASSWORD" -H "$crumb" --data-urlencode "script=$1" \
      "$JENKINS_URL/scriptText" || rc=$?
  fi
  rm -f "$jar"
  return $rc
}
