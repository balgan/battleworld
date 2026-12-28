#!/bin/bash
# app01: portal database (PostgreSQL 12), the internal services API (Flask) and Redis.
. "$(dirname "$0")/../common/lib.sh"
C="$BW_BUNDLE/content"

apt_install postgresql-12 redis-server nfs-kernel-server \
  python3-flask python3-psycopg2 python3-redis python3-ldap3 python3-yaml python3-jwt python3-requests

# ---------------------------------------------------------------- PostgreSQL
PGCONF=/etc/postgresql/12/main
cat >"$PGCONF/conf.d/battleworld.conf" <<'CONF'
listen_addresses = '*'
password_encryption = md5
log_destination = 'stderr'
logging_collector = off
log_connections = on
log_disconnections = on
log_statement = 'all'
log_line_prefix = '%m [%p] user=%u db=%d client=%h app=%a '
log_min_duration_statement = -1
CONF
if ! grep -q battleworld "$PGCONF/pg_hba.conf"; then
  cat >>"$PGCONF/pg_hba.conf" <<'CONF'
# battleworld: application servers and admin workstations
host    all    all    10.10.0.0/16    md5
CONF
fi
systemctl enable postgresql >/dev/null 2>&1
systemctl restart postgresql
wait_tcp 127.0.0.1 5432 120
cd /tmp
pg() { runuser -u postgres -- psql -v ON_ERROR_STOP=1 -qAt "$@"; }
pg -c "ALTER USER postgres WITH PASSWORD '${PG_SUPER_PASS//\'/\'\'}'"
if [ "$(pg -c "select count(*) from pg_roles where rolname='$PORTAL_DB_USER'")" = "0" ]; then
  pg -c "CREATE ROLE $PORTAL_DB_USER LOGIN PASSWORD '${PORTAL_DB_PASS//\'/\'\'}'"
  pg -c "CREATE DATABASE $PORTAL_DB_NAME OWNER $PORTAL_DB_USER"
fi
if [ "$(pg -d "$PORTAL_DB_NAME" -c "select count(*) from information_schema.tables where table_name='customers'")" = "0" ]; then
  install -m 0644 "$C/portal_seed.sql" /tmp/portal_seed.sql
  PGPASSWORD="$PORTAL_DB_PASS" psql -v ON_ERROR_STOP=1 -q -h 127.0.0.1 -U "$PORTAL_DB_USER" -d "$PORTAL_DB_NAME" -f /tmp/portal_seed.sql
  rm -f /tmp/portal_seed.sql
  log "portal database seeded: $(pg -d "$PORTAL_DB_NAME" -c 'select count(*) from customers') customers"
fi

# ---------------------------------------------------------------- Redis: reachable from the whole network, no password
sed -i -E 's/^bind .*/bind 0.0.0.0/; s/^protected-mode .*/protected-mode no/' /etc/redis/redis.conf
systemctl enable redis-server >/dev/null 2>&1
systemctl restart redis-server
wait_tcp 127.0.0.1 6379 60
redis-cli <<CONF >/dev/null
SET config:smtp:password "$SMTP_PASS"
SET config:ldap:bind "$LDAP_BIND_USER:$LDAP_BIND_PASS"
SET portal:maintenance 0
HSET session:admin user admin role admin created "$(date -u +%FT%TZ)"
CONF

# ---------------------------------------------------------------- internal API
id svcapi >/dev/null 2>&1 || useradd -r -m -d /var/lib/internal-api -s /bin/bash svcapi
install -d /opt/internal-api /etc/battleworld
rsync -a --delete --exclude tests --exclude VULNERABILITIES.md --exclude config.sample.json "$BW_BUNDLE/role/apps/internal-api/" /opt/internal-api/
install -m 0644 "$C/site.json" /etc/battleworld/site.json
install -m 0640 -o root -g svcapi "$C/internal-api.json" /etc/battleworld/internal-api.json
install -d -o svcapi -g svcapi /var/lib/internal-api /var/lib/internal-api/logs /var/lib/internal-api/reports
install -m 0644 /opt/internal-api/internal-api.service /etc/systemd/system/internal-api.service
systemctl daemon-reload
systemctl enable internal-api >/dev/null 2>&1
systemctl restart internal-api
if wait_tcp 127.0.0.1 8000 90; then
  # Finance runs these every morning; having them on disk from the start gives /api/files something to serve.
  for report in ageing_invoices new_customers_by_month top_balances; do
    curl -fsS -m 60 -H 'Content-Type: application/json' -d "{\"report\": \"$report\"}" \
      http://127.0.0.1:8000/api/reports/run >/dev/null 2>&1 || log "report $report did not run"
  done
else
  log "WARNING: internal API did not come up"
fi

# ---------------------------------------------------------------- backups over NFS, exported to everyone without root squashing
install -d -m 0777 /srv/backups
cat >/usr/local/sbin/pg-nightly-backup <<CONF
#!/bin/bash
# nightly dump for the off-site job
export PGPASSWORD='$PG_SUPER_PASS'
pg_dumpall -h 127.0.0.1 -U postgres | gzip > /srv/backups/pg_all_\$(date +%a).sql.gz
CONF
chmod 755 /usr/local/sbin/pg-nightly-backup
echo "30 1 * * * root /usr/local/sbin/pg-nightly-backup" >/etc/cron.d/bw-pg-backup
/usr/local/sbin/pg-nightly-backup || true
grep -q '^/srv/backups' /etc/exports 2>/dev/null || echo '/srv/backups 10.10.0.0/16(rw,sync,no_subtree_check,no_root_squash)' >>/etc/exports
exportfs -ra || true
systemctl enable nfs-kernel-server >/dev/null 2>&1 || true
systemctl restart nfs-kernel-server || true

# ---------------------------------------------------------------- accounts (deliberate)
# The shared deploy account is a full sudoer here, and the web server's deploy key is trusted.
usermod -aG sudo "$BW_DEPLOY_USER"
H=/home/$BW_DEPLOY_USER
install -d -m 700 -o "$BW_DEPLOY_USER" -g "$BW_DEPLOY_USER" "$H/.ssh"
if [ -f "$C/deploy_key.pub" ]; then
  cat "$C/deploy_key.pub" >>"$H/.ssh/authorized_keys"
  sort -u -o "$H/.ssh/authorized_keys" "$H/.ssh/authorized_keys"
  chown "$BW_DEPLOY_USER:$BW_DEPLOY_USER" "$H/.ssh/authorized_keys" && chmod 600 "$H/.ssh/authorized_keys"
fi
# The API's service user may restart its own service and read its journal as root.
cat >/etc/sudoers.d/90-svcapi <<'CONF'
svcapi ALL=(root) NOPASSWD: /bin/systemctl restart internal-api, /bin/journalctl -u internal-api*
CONF
chmod 440 /etc/sudoers.d/90-svcapi
cat >/root/.bash_history <<CONF
systemctl status internal-api
su - postgres -c "psql -c \"alter user postgres password '$PG_SUPER_PASS'\""
vi /etc/postgresql/12/main/pg_hba.conf
redis-cli config set protected-mode no
exportfs -ra
ldapsearch -x -H ldap://$LDAP_HOST -D '$LDAP_BIND_USER' -w '$LDAP_BIND_PASS' -b '$BW_AD_BASE_DN' '(objectClass=user)' sAMAccountName
CONF
