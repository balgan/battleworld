#!/bin/bash
# mail01: the company mail server. Postfix and Dovecot (docker-mailserver) plus Roundcube webmail, both in Docker,
# with one mailbox per employee and shared mailbox, already full of the company's mail.
# See README.md in this directory for the layout and for the weaknesses that are there on purpose.
#
# Idempotent: every step checks what is already there, so the script can be re-run after a failure or a reboot.
. "$(dirname "$0")/../common/lib.sh"

ROLE_DIR="$BW_BUNDLE/role"
STATE_DIR="$BW_STATE/mail01"
COMPOSE_FALLBACK_VERSION=v2.24.7

: "${BW_DOMAIN:?}" "${BW_COMPANY_NAME:?}"

# Inputs of lib/stack.sh (shared with tests/run.sh, which runs the same functions against local containers).
MAIL_ROLE=$ROLE_DIR
MAIL_ETC=/opt/mail                      # compose project and configuration (small, rarely changes)
MAIL_CONTENT=$BW_BUNDLE/content/mail    # output of generator/mailgen.py; removed again after provisioning
MAIL_DOMAIN=$BW_DOMAIN
MAIL_COMPANY=$BW_COMPANY_NAME
MAIL_DATA=/srv/mail/data                # mailboxes (Maildir), /var/mail in the container
MAIL_STATE=/srv/mail/state              # Postfix queue and Dovecot state
WEBMAIL_DB=/srv/mail/webmail            # Roundcube SQLite database
MAIL_LOGS=/var/log/mail                 # mail.log (Postfix and Dovecot)
WEBMAIL_LOGS=/var/log/roundcube         # access.log, userlogins.log, errors.log, sendmail.log
MAIL_PROXY_IP=${BW_EDGE_IP:-10.10.10.10}
MAIL_CERT_NAMES="${BW_HOST:-mail01} ${BW_AD_DOMAIN:+${BW_HOST:-mail01}.$BW_AD_DOMAIN} ${BW_HOST_IP:-}"
# shellcheck source=lib/stack.sh
. "$ROLE_DIR/lib/stack.sh"

have_content=0
[ -f "$MAIL_CONTENT/accounts.tsv" ] && [ -f "$MAIL_CONTENT/index.tsv" ] && have_content=1
if [ "$have_content" = 0 ] && [ ! -f "$MAIL_ETC/dms/postfix-accounts.cf" ]; then
  log "no mail content in $MAIL_CONTENT and no mailboxes configured yet"
  exit 1
fi

# ---------------------------------------------------------------- packages: Docker from the distribution, no upgrade
apt_install docker.io python3 curl ca-certificates logrotate
if ! docker compose version >/dev/null 2>&1; then
  if apt-cache show docker-compose-v2 >/dev/null 2>&1; then
    apt_install docker-compose-v2 || true
  fi
fi
if ! docker compose version >/dev/null 2>&1; then
  # Package index without the compose plugin: use the release binary (checksums from the release page).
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

# ---------------------------------------------------------------- directories
# Mail data lives outside /opt: file integrity monitoring watches /opt, and mailboxes change all day.
install -d -m 0755 "$MAIL_ETC" /srv/mail "$MAIL_DATA" "$MAIL_STATE" "$WEBMAIL_DB" "$MAIL_LOGS"
install -d -m 0700 "$STATE_DIR"
# The webmail writes its logs as www-data, uid 33 in the image (and on Ubuntu).
install -d -m 0755 -o 33 -g 33 "$WEBMAIL_LOGS"
for f in userlogins.log errors.log sendmail.log; do
  [ -e "$WEBMAIL_LOGS/$f" ] || install -m 0644 -o 33 -g 33 /dev/null "$WEBMAIL_LOGS/$f"
done

# ---------------------------------------------------------------- compose project in /opt/mail
mail_write_env
mail_render_config
mail_pull
if [ "$have_content" = 1 ]; then
  : "${MAIL_POSTMASTER_PASSWORD:?}"
  mail_tool check "$MAIL_CONTENT"
  # Hashes only: the clear-text passwords stay in the bundle, which the cleanup step removes.
  mail_render_accounts
fi
mail_make_cert
chown -R root:root "$MAIL_ETC"
chmod 0600 "$MAIL_ETC/dms/ssl/mail.key"

# ---------------------------------------------------------------- start, then fill the mailboxes (once)
status "step: role (starting mail server and webmail)"
mail_up 600
if [ ! -f "$STATE_DIR/maildirs-seeded" ]; then
  [ "$have_content" = 1 ] || { log "mailboxes were never seeded and the content is gone"; exit 1; }
  status "step: role (seeding mailboxes)"
  mail_seed_maildirs
  touch "$STATE_DIR/maildirs-seeded"
fi
if [ ! -f "$STATE_DIR/identities-seeded" ] && [ "$have_content" = 1 ]; then
  mail_seed_identities
  touch "$STATE_DIR/identities-seeded"
fi

# ---------------------------------------------------------------- come back after a reboot, keep logs in check
# The containers restart with the Docker daemon (restart policy); this unit repairs the stack if one was removed.
cat >/etc/systemd/system/mail-stack.service <<EOF
[Unit]
Description=Mail server and webmail (docker compose project in $MAIL_ETC)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$MAIL_ETC
ExecStart=/usr/bin/docker compose up -d
TimeoutStartSec=900

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable mail-stack.service >/dev/null 2>&1

# mail.log is rotated by the mail server container itself; the webmail logs are rotated here.
cat >/etc/logrotate.d/mail-stack <<EOF
$WEBMAIL_LOGS/*.log {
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

# ---------------------------------------------------------------- checks, through the published ports
mail_selfcheck
curl -fsS -m 20 http://127.0.0.1/ | grep -q rcmloginuser || { log "webmail does not answer on port 80"; exit 1; }
for port in 25 587 143 993; do
  wait_tcp 127.0.0.1 "$port" 60 || { log "port $port is not reachable on the host"; exit 1; }
done
if [ -n "${MAIL_POSTMASTER_PASSWORD:-}" ]; then
  # One real login over IMAP: proves hashed accounts, seeding, port publishing and plaintext logins in one go.
  MAIL_CHECK_PASSWORD=$MAIL_POSTMASTER_PASSWORD mail_imap_check 143 "postmaster@$BW_DOMAIN" \
    || { log "postmaster cannot log in over IMAP"; exit 1; }
fi
for f in "$MAIL_LOGS/mail.log" "$WEBMAIL_LOGS/access.log"; do
  [ -s "$f" ] || { log "expected log file is missing or empty: $f"; exit 1; }
done

# ---------------------------------------------------------------- leave nothing behind that only provisioning needed
# The account list (clear-text passwords) and the answer key of the planted mail are no longer needed; the cleanup
# step removes the rest of the content. The documentation and tests of this role are not part of the host.
rm -f "$MAIL_CONTENT/accounts.tsv" "$MAIL_CONTENT/sensitive.json" "$MAIL_CONTENT/README.txt"
rm -rf "$ROLE_DIR/README.md" "$ROLE_DIR/tests"
log "mail01 ready: https://mail.$BW_DOMAIN/ (webmail, port 80 behind the edge proxy), SMTP 25/587, IMAP 143/993"
