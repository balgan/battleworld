#!/bin/bash
# Docker side of the mail01 role: configuration, containers and seeding. Sourced by install.sh on the host and by
# tests/run.sh on a workstation, so the test exercises the code that provisions the real machine.
#
# The caller sets these before calling any function:
#   MAIL_ROLE          this role's directory (compose files, config/, lib/)
#   MAIL_ETC           compose project directory (host: /opt/mail)
#   MAIL_CONTENT       output of generator/mailgen.py (accounts.tsv, aliases.tsv, identities.tsv, index.tsv, messages/)
#   MAIL_DOMAIN        mail domain, e.g. example.com (mailboxes are user@example.com, the server is mail.example.com)
#   MAIL_COMPANY       company name shown by the webmail
#   MAIL_DATA MAIL_STATE WEBMAIL_DB    volume sources for mailboxes, mail server state and the webmail database
#   MAIL_LOGS WEBMAIL_LOGS             host directories that receive the log files
# and may override:
#   MAIL_PROJECT (mail)  MAIL_OVERLAY (compose.ports.yaml)  MAIL_CONTAINER (mailserver)  WEBMAIL_CONTAINER (webmail)
#   MAIL_NETWORK (mail)  MAIL_SUBNET (172.30.25.0/24, must be a /24)  MAIL_MTU (1460)
#   MAIL_TRUSTED_NETWORKS (10.10.0.0/16)  MAIL_PROXY_IP (10.10.10.10)  MAIL_CERT_NAMES (extra names/addresses)
# MAIL_POSTMASTER_PASSWORD must be exported when mail_render_accounts runs.

# Pinned images. Both tags were checked against the registries; the digest is the multi-platform index of the tag.
MAIL_IMAGE=${MAIL_IMAGE:-ghcr.io/docker-mailserver/docker-mailserver:14.0.0@sha256:01b82c6c1c64d5b73ba161c0107e5d7d038ebdce85eb9ed084f043e9c2a7943b}
# Roundcube 1.6.10 on purpose: the last 1.6 release before the fix for CVE-2025-49113 (1.6.11).
WEBMAIL_IMAGE=${WEBMAIL_IMAGE:-roundcube/roundcubemail:1.6.10-apache@sha256:6e98656e6a6f27ab827a727b68010622186d369f4527186a06f306136c924bdb}

MAIL_PROJECT=${MAIL_PROJECT:-mail}
MAIL_OVERLAY=${MAIL_OVERLAY:-compose.ports.yaml}
MAIL_CONTAINER=${MAIL_CONTAINER:-mailserver}
WEBMAIL_CONTAINER=${WEBMAIL_CONTAINER:-webmail}
MAIL_NETWORK=${MAIL_NETWORK:-mail}
MAIL_SUBNET=${MAIL_SUBNET:-172.30.25.0/24}
MAIL_MTU=${MAIL_MTU:-1460}
MAIL_TRUSTED_NETWORKS=${MAIL_TRUSTED_NETWORKS:-10.10.0.0/16}
MAIL_PROXY_IP=${MAIL_PROXY_IP:-10.10.10.10}
MAIL_CERT_NAMES=${MAIL_CERT_NAMES:-}
MAIL_LIB="$MAIL_ROLE/lib"
MAIL_SEED_TAG=bwseed

mail_say() { echo "[mail] $*"; }

mail_tool() { python3 "$MAIL_LIB/mailtool.py" "$@"; }

mail_compose() { (cd "$MAIL_ETC" && docker compose "$@"); }

# ---------------------------------------------------------------- configuration files in $MAIL_ETC
# .env carries everything compose.yaml interpolates. No password is written here.
mail_write_env() {
  local prefix=${MAIL_SUBNET%.*} key=""
  case "$MAIL_SUBNET" in
    *.0/24) ;;
    *) mail_say "MAIL_SUBNET must be a /24 network address, got $MAIL_SUBNET"; return 1 ;;
  esac
  install -d -m 0755 "$MAIL_ETC"
  # The webmail session key must survive re-runs: stored session data is encrypted with it.
  if [ -f "$MAIL_ETC/.env" ]; then
    key=$(sed -n 's/^WEBMAIL_DES_KEY=//p' "$MAIL_ETC/.env")
  fi
  if [ "${#key}" -ne 24 ]; then
    key=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24 || true)
  fi
  [ "${#key}" -eq 24 ] || { mail_say "could not create the webmail session key"; return 1; }
  cat >"$MAIL_ETC/.env.new" <<EOF
COMPOSE_PROJECT_NAME=$MAIL_PROJECT
COMPOSE_FILE=compose.yaml:$MAIL_OVERLAY
MAIL_IMAGE=$MAIL_IMAGE
WEBMAIL_IMAGE=$WEBMAIL_IMAGE
MAIL_CONTAINER=$MAIL_CONTAINER
WEBMAIL_CONTAINER=$WEBMAIL_CONTAINER
MAIL_DOMAIN=$MAIL_DOMAIN
MAIL_ETC=$MAIL_ETC
MAIL_DATA=$MAIL_DATA
MAIL_STATE=$MAIL_STATE
MAIL_LOGS=$MAIL_LOGS
WEBMAIL_DB=$WEBMAIL_DB
WEBMAIL_LOGS=$WEBMAIL_LOGS
WEBMAIL_DES_KEY=$key
MAIL_NETWORK=$MAIL_NETWORK
MAIL_SUBNET=$MAIL_SUBNET
MAIL_SERVER_IP=$prefix.10
WEBMAIL_IP=$prefix.20
MAIL_MTU=$MAIL_MTU
MAIL_PROXY_IP=$MAIL_PROXY_IP
EOF
  chmod 0640 "$MAIL_ETC/.env.new"
  mv "$MAIL_ETC/.env.new" "$MAIL_ETC/.env"
}

# Compose files and service configuration. Safe to repeat; nothing here depends on the mail content.
mail_render_config() {
  local f
  install -d -m 0755 "$MAIL_ETC/dms" "$MAIL_ETC/roundcube" "$MAIL_ETC/apache"
  install -m 0644 "$MAIL_ROLE/compose.yaml" "$MAIL_ETC/compose.yaml"
  f=$MAIL_ROLE/$MAIL_OVERLAY
  [ -f "$f" ] || f=$MAIL_ROLE/tests/$MAIL_OVERLAY
  install -m 0644 "$f" "$MAIL_ETC/$MAIL_OVERLAY"
  MAIL_TRUSTED_NETWORKS=$MAIL_TRUSTED_NETWORKS MAIL_SUBNET=$MAIL_SUBNET \
    mail_tool render "$MAIL_ROLE/config/postfix-main.cf" >"$MAIL_ETC/dms/postfix-main.cf"
  MAIL_DOMAIN=$MAIL_DOMAIN mail_tool render "$MAIL_ROLE/config/dovecot.cf" >"$MAIL_ETC/dms/dovecot.cf"
  install -m 0644 "$MAIL_ROLE/config/postfix-master.cf" "$MAIL_ETC/dms/postfix-master.cf"
  install -m 0644 "$MAIL_ROLE/config/roundcube.inc.php" "$MAIL_ETC/roundcube/battleworld.inc.php"
  install -m 0644 "$MAIL_ROLE/config/apache-webmail.conf" "$MAIL_ETC/apache/webmail.conf"
  mail_tool site "$MAIL_DOMAIN" "$MAIL_COMPANY" "$MAIL_PROXY_IP" >"$MAIL_ETC/roundcube/site.json"
  chmod 0644 "$MAIL_ETC/dms/postfix-main.cf" "$MAIL_ETC/dms/dovecot.cf" "$MAIL_ETC/roundcube/site.json"
}

mail_pull() {
  local image try
  for image in "$MAIL_IMAGE" "$WEBMAIL_IMAGE"; do
    for try in 1 2 3 4 5; do
      docker image inspect "$image" >/dev/null 2>&1 && break
      docker pull -q "$image" >/dev/null && break
      [ "$try" -lt 5 ] || { mail_say "could not pull $image"; return 1; }
      sleep 15
    done
  done
}

# Mailboxes (hashed) and distribution lists in the form the mail server reads at start.
# Passwords go from accounts.tsv through a pipe into a throw-away container; only SHA512-CRYPT hashes are stored.
mail_render_accounts() {
  local want got tmp=$MAIL_ETC/dms/postfix-accounts.cf.new
  want=$(grep -c . "$MAIL_CONTENT/accounts.tsv")
  mail_tool accounts "$MAIL_CONTENT" \
    | docker run --rm -i --network none --entrypoint /bin/bash "$MAIL_IMAGE" -c "$(cat "$MAIL_LIB/hash-accounts.sh")" >"$tmp"
  got=$(grep -c '|{SHA512-CRYPT}' "$tmp" || true)
  if [ "$got" != "$want" ]; then
    rm -f "$tmp"
    mail_say "hashed $got of $want mailbox passwords"
    return 1
  fi
  chmod 0640 "$tmp"
  mv "$tmp" "$MAIL_ETC/dms/postfix-accounts.cf"
  mail_tool aliases "$MAIL_CONTENT" >"$MAIL_ETC/dms/postfix-virtual.cf.new"
  mv "$MAIL_ETC/dms/postfix-virtual.cf.new" "$MAIL_ETC/dms/postfix-virtual.cf"
  mail_say "$got mailboxes, $(grep -c . "$MAIL_ETC/dms/postfix-virtual.cf") aliases"
}

# Self-signed certificate for SMTP STARTTLS and IMAP. Created once, with the image's own openssl.
mail_make_cert() {
  local dir=$MAIL_ETC/dms/ssl san name
  [ -s "$dir/mail.crt" ] && [ -s "$dir/mail.key" ] && return 0
  install -d -m 0755 "$dir"
  san="DNS:mail.$MAIL_DOMAIN,DNS:$MAIL_DOMAIN"
  for name in $MAIL_CERT_NAMES; do
    case "$name" in
      *[!0-9.]*) san="$san,DNS:$name" ;;
      *) san="$san,IP:$name" ;;
    esac
  done
  docker run --rm --network none --entrypoint /bin/bash -v "$dir:/out" "$MAIL_IMAGE" -c '
    set -e
    umask 077
    openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 1825 -subj "/CN=$1" -addext "subjectAltName=$2" \
      -addext "keyUsage=digitalSignature,keyEncipherment" -addext "extendedKeyUsage=serverAuth" \
      -keyout /out/mail.key -out /out/mail.crt 2>/dev/null
    chmod 0644 /out/mail.crt' _ "mail.$MAIL_DOMAIN" "$san"
  [ -s "$dir/mail.crt" ] && [ -s "$dir/mail.key" ]
}

# ---------------------------------------------------------------- containers
mail_ports_listening() {
  docker exec "$MAIL_CONTAINER" sh -c "ss -lnt | grep -q ':25 ' && ss -lnt | grep -q ':587 ' && ss -lnt | grep -q ':143 ' && ss -lnt | grep -q ':993 '" 2>/dev/null
}

mail_webmail_answers() {
  docker exec "$WEBMAIL_CONTAINER" sh -c "curl -fsS -m 10 http://127.0.0.1/ | grep -q rcmloginuser" 2>/dev/null
}

mail_wait_ready() { # mail_wait_ready [seconds]
  local end=$(( $(date +%s) + ${1:-420} ))
  until mail_ports_listening && docker exec "$MAIL_CONTAINER" doveadm -f flow who >/dev/null 2>&1; do
    if [ "$(date +%s)" -ge "$end" ]; then
      mail_say "mail server did not come up"
      docker logs --tail 40 "$MAIL_CONTAINER" 2>&1 || true
      return 1
    fi
    sleep 3
  done
  until mail_webmail_answers; do
    if [ "$(date +%s)" -ge "$end" ]; then
      mail_say "webmail did not come up"
      docker logs --tail 40 "$WEBMAIL_CONTAINER" 2>&1 || true
      return 1
    fi
    sleep 3
  done
}

mail_up() {
  mail_compose up -d --remove-orphans
  mail_wait_ready "${1:-420}"
}

# ---------------------------------------------------------------- seeding
mail_seeded_count() {
  docker exec "$MAIL_CONTAINER" sh -c "find /var/mail -type f -name '*.$MAIL_SEED_TAG,*' | wc -l" | tr -d '[:space:]'
}

# Every generated message goes into its mailbox and folder as a ready-made Maildir file: one tar stream from
# mailtool.py, unpacked inside the container. Dates (file mtime), read/answered/flagged state (file name) and
# folder subscriptions arrive with it, and a few thousand messages take seconds. Unpacking twice is harmless
# (same names, same content), but the caller should seed only once: after people have used their mailboxes the
# server has renamed files to record new flags, and a second pass would bring those messages back as copies.
mail_seed_maildirs() {
  local want got
  want=$(grep -c . "$MAIL_CONTENT/index.tsv")
  mail_tool maildir-tar "$MAIL_CONTENT" | docker exec -i "$MAIL_CONTAINER" tar -x -p --numeric-owner -f - -C /var/mail
  got=$(mail_seeded_count)
  if [ "$got" != "$want" ]; then
    mail_say "seeded $got of $want messages"
    return 1
  fi
  # Build Dovecot's indexes now so that the first login of each user is as fast as any later one.
  docker exec "$MAIL_CONTAINER" doveadm index -A '*'
  mail_say "$got messages in place"
}

# Display name, organisation and signature for every mailbox in the webmail (idempotent).
mail_seed_identities() {
  docker exec -i -u www-data "$WEBMAIL_CONTAINER" php -r "$(tail -n +2 "$MAIL_LIB/rc-identities.php")" -- mailserver \
    <"$MAIL_CONTENT/identities.tsv"
}

# ---------------------------------------------------------------- checks
# One real IMAP login without TLS through a published port. The password comes from $MAIL_CHECK_PASSWORD.
mail_imap_check() { # mail_imap_check <port> <user>
  MAIL_CHECK_PORT=$1 MAIL_CHECK_USER=$2 python3 - <<'PY'
import imaplib
import os
import sys

m = imaplib.IMAP4("127.0.0.1", int(os.environ["MAIL_CHECK_PORT"]))
m.login(os.environ["MAIL_CHECK_USER"], os.environ["MAIL_CHECK_PASSWORD"])
typ, data = m.select("INBOX", readonly=True)
m.logout()
count = int(data[0]) if typ == "OK" else 0
print("[mail] %s: login ok, %d messages in the inbox" % (os.environ["MAIL_CHECK_USER"], count))
sys.exit(0 if count > 0 else 1)
PY
}

mail_selfcheck() {
  local boxes messages
  boxes=$(docker exec "$MAIL_CONTAINER" doveadm user '*' | grep -c '@' || true)
  messages=$(mail_seeded_count)
  mail_say "mailboxes: $boxes, seeded messages on disk: $messages"
  [ "$boxes" -ge 1 ] && [ "$messages" -ge 1 ] || return 1
  docker exec "$MAIL_CONTAINER" postconf -h mynetworks default_transport disable_vrfy_command | tr '\n' ';'
  echo
  mail_webmail_answers || { mail_say "webmail login page is not served"; return 1; }
}
