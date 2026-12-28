#!/bin/bash
# web01: public corporate website and customer portal (Apache 2.4 + mod_php 7.4), plus the operational clutter a
# long-lived web server accumulates: cron backups, deploy keys, credentials in dotfiles.
. "$(dirname "$0")/../common/lib.sh"
C="$BW_BUNDLE/content"

apt_install apache2 libapache2-mod-php7.4 php7.4-cli php7.4-pgsql php7.4-curl php7.4-mbstring php7.4-json php7.4-xml \
  postgresql-client-12 sshpass zip iputils-ping

# ---------------------------------------------------------------- application code and data
install -d /var/www/website /var/www/portal /etc/battleworld
rsync -a --delete --exclude tests --exclude VULNERABILITIES.md "$BW_BUNDLE/role/apps/website/" /var/www/website/
rsync -a --delete --exclude tests --exclude VULNERABILITIES.md "$BW_BUNDLE/role/apps/portal/" /var/www/portal/
install -m 0644 "$C/site.json" /etc/battleworld/site.json

install -m 0640 -o root -g www-data "$C/portal-config.php" /var/www/portal/config.php
# A copy left behind by an administrator editing in place.
install -m 0644 "$C/portal-config.php" /var/www/portal/public/config.php.bak

mkdir -p /var/www/portal/public/uploads /var/www/portal/storage/logs /var/www/portal/storage/backups \
         /var/www/portal/storage/cache /var/www/portal/storage/sessions \
         /var/www/website/public/uploads/resumes /var/www/website/public/backups /var/www/website/data
[ -d "$C/portal-uploads" ] && rsync -a "$C/portal-uploads/" /var/www/portal/public/uploads/
[ -d "$C/web-backups" ] && rsync -a "$C/web-backups/" /var/www/website/public/backups/

chown -R root:www-data /var/www/website /var/www/portal
find /var/www/website /var/www/portal -type d -exec chmod 755 {} +
find /var/www/website /var/www/portal -type f -exec chmod 644 {} +
chmod 640 /var/www/portal/config.php
chown -R www-data:www-data /var/www/portal/public/uploads /var/www/portal/storage \
  /var/www/website/public/uploads /var/www/website/data /var/www/website/public/backups
# The site serves its writable data directory at /data/ through this link.
[ -L /var/www/website/public/data ] || { rm -rf /var/www/website/public/data; ln -sfn ../data /var/www/website/public/data; }
install -d -o www-data -g www-data /var/www/website/data/brochures

# ---------------------------------------------------------------- Apache and PHP
a2enmod rewrite remoteip headers status >/dev/null
a2dissite 000-default >/dev/null 2>&1 || true
cat >/etc/apache2/conf-available/battleworld.conf <<CONF
ServerName www.$BW_DOMAIN
ServerTokens Full
ServerSignature On
TraceEnable On

# Requests arrive through the edge proxy; log the real client and the edge request id.
RemoteIPHeader X-Forwarded-For
RemoteIPInternalProxy $BW_EDGE_IP
LogFormat "%a %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\" %{X-Request-ID}i %D %v" bw_combined

<FilesMatch "\.(php|phtml|php5|phar|pht)$">
    SetHandler application/x-httpd-php
</FilesMatch>

<Location "/server-status">
    SetHandler server-status
    Require all granted
</Location>
ExtendedStatus On
CONF
a2enconf battleworld >/dev/null

cat >/etc/apache2/sites-available/website.conf <<CONF
<VirtualHost *:80>
    ServerName $BW_DOMAIN
    ServerAlias www.$BW_DOMAIN
    DocumentRoot /var/www/website/public
    SetEnv BW_SITE_JSON /etc/battleworld/site.json
    <Directory /var/www/website/public>
        Options FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>
    ErrorLog \${APACHE_LOG_DIR}/website_error.log
    CustomLog \${APACHE_LOG_DIR}/website_access.log bw_combined
</VirtualHost>
CONF
cat >/etc/apache2/sites-available/portal.conf <<CONF
<VirtualHost *:80>
    ServerName portal.$BW_DOMAIN
    DocumentRoot /var/www/portal/public
    <Directory /var/www/portal/public>
        Options FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>
    ErrorLog \${APACHE_LOG_DIR}/portal_error.log
    CustomLog \${APACHE_LOG_DIR}/portal_access.log bw_combined
</VirtualHost>
CONF
a2ensite website portal >/dev/null

cat >/etc/php/7.4/apache2/conf.d/99-battleworld.ini <<'CONF'
; Legacy production settings
display_errors = On
display_startup_errors = On
error_reporting = E_ALL & ~E_DEPRECATED & ~E_STRICT
log_errors = On
error_log = /var/log/apache2/php_errors.log
expose_php = On
allow_url_fopen = On
allow_url_include = On
file_uploads = On
upload_max_filesize = 25M
post_max_size = 30M
max_execution_time = 120
session.cookie_httponly = 0
session.cookie_secure = 0
session.use_strict_mode = 0
date.timezone = UTC
CONF
touch /var/log/apache2/php_errors.log && chown www-data:adm /var/log/apache2/php_errors.log
apache2ctl configtest
systemctl enable apache2 >/dev/null 2>&1
systemctl restart apache2

# ---------------------------------------------------------------- operations clutter (deliberate)
# Nightly "backup" run by root from a script the web user owns, writing dumps where the web server lists them.
install -d -o www-data -g www-data /var/www/portal/scripts
cat >/var/www/portal/scripts/backup.sh <<CONF
#!/bin/bash
# Portal nightly backup - $BW_DEPLOY_USER
STAMP=\$(date +%Y%m%d)
export PGPASSWORD='$PORTAL_DB_PASS'
pg_dump -h $PORTAL_DB_HOST -U $PORTAL_DB_USER $PORTAL_DB_NAME 2>/dev/null | gzip > /var/www/website/public/backups/portal_db_\$STAMP.sql.gz
ls -t /var/www/website/public/backups/portal_db_*.sql.gz 2>/dev/null | tail -n +8 | xargs -r rm -f
# off-site copy
gsutil -q cp /var/www/website/public/backups/portal_db_\$STAMP.sql.gz gs://$BW_BACKUPS_BUCKET/db/ 2>/dev/null
CONF
chown www-data:www-data /var/www/portal/scripts/backup.sh && chmod 775 /var/www/portal/scripts/backup.sh
cat >/etc/cron.d/bw-portal-backup <<'CONF'
# Portal database backup
15 2 * * * root /var/www/portal/scripts/backup.sh >/dev/null 2>&1
*/30 * * * * root /var/www/portal/scripts/backup.sh >/dev/null 2>&1
CONF

# The shared deploy account can run a few "safe" tools as root without a password.
cat >/etc/sudoers.d/90-deploy <<CONF
$BW_DEPLOY_USER ALL=(root) NOPASSWD: /usr/bin/rsync, /usr/bin/tar, /bin/systemctl restart apache2, /usr/bin/tail /var/log/apache2/*
CONF
chmod 440 /etc/sudoers.d/90-deploy

H=/home/$BW_DEPLOY_USER
install -d -m 700 -o "$BW_DEPLOY_USER" -g "$BW_DEPLOY_USER" "$H/.ssh"
if [ -f "$C/deploy_key" ]; then
  install -m 600 -o "$BW_DEPLOY_USER" -g "$BW_DEPLOY_USER" "$C/deploy_key" "$H/.ssh/id_ed25519"
  install -m 644 -o "$BW_DEPLOY_USER" -g "$BW_DEPLOY_USER" "$C/deploy_key.pub" "$H/.ssh/id_ed25519.pub"
fi
cat >"$H/.ssh/config" <<CONF
Host app01
    HostName 10.10.20.20
    User $BW_DEPLOY_USER
Host dev01
    HostName 10.10.20.30
    User $BW_DEPLOY_USER
CONF
cat >"$H/.pgpass" <<CONF
$PORTAL_DB_HOST:5432:*:postgres:$PG_SUPER_PASS
$PORTAL_DB_HOST:5432:$PORTAL_DB_NAME:$PORTAL_DB_USER:$PORTAL_DB_PASS
CONF
cat >"$H/.bash_history" <<CONF
cd /var/www/portal
git pull
sudo systemctl restart apache2
psql -h $PORTAL_DB_HOST -U postgres -c "select count(*) from customers" $PORTAL_DB_NAME
PGPASSWORD='$PG_SUPER_PASS' psql -h $PORTAL_DB_HOST -U postgres -l
ssh app01 'sudo systemctl restart internal-api'
sshpass -p '$BW_DEPLOY_PASS' ssh $BW_DEPLOY_USER@10.10.20.30
gsutil ls gs://$BW_BACKUPS_BUCKET/
curl -s -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email
vi /var/www/portal/config.php
cp /var/www/portal/config.php /var/www/portal/public/config.php.bak
sudo tail /var/log/apache2/portal_error.log
ldapsearch -x -H ldap://$LDAP_HOST -D '$LDAP_BIND_USER' -w '$LDAP_BIND_PASS' -b '$BW_AD_BASE_DN' '(sAMAccountName=$BW_DEPLOY_USER)'
exit
CONF
chown "$BW_DEPLOY_USER:$BW_DEPLOY_USER" "$H/.ssh/config" "$H/.pgpass" "$H/.bash_history"
chmod 600 "$H/.pgpass" "$H/.ssh/config"
usermod -aG www-data,adm "$BW_DEPLOY_USER"

# ---- audit noise of the web applications
# The portal writes a session file and a log line for every request and both sites read site.json: thousands
# of audit records a minute under a scan, none of them evidence, and enough to bury the ones that are. These
# rules sort before battleworld.rules, and the first matching rule decides.
cat >/etc/audit/rules.d/10-bw-web.rules <<'EOF'
-a never,exit -F path=/etc/battleworld/site.json -F perm=r -F exe=/usr/sbin/apache2
-a never,exit -F dir=/var/www/portal/storage/sessions -F perm=wa
-a never,exit -F dir=/var/www/portal/storage/logs -F perm=wa
EOF
chmod 640 /etc/audit/rules.d/10-bw-web.rules
augenrules --load >/dev/null 2>&1 || true
