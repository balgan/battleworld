#!/bin/bash
# edge01: the company's internet edge. nginx reverse proxy with TLS, ModSecurity v3 + OWASP CRS (off | detect | block),
# JSON access logging with a request id that follows each request to the back ends.
. "$(dirname "$0")/../common/lib.sh"

WEB=${EDGE_WEB_IP:-10.10.10.20}
MAIL=${EDGE_MAIL_IP:-}
GIT=${EDGE_GIT_IP:-}
PARANOIA=${EDGE_CRS_PARANOIA:-1}
SIM_CIDR=${EDGE_SIM_CIDR:-10.10.90.0/24}

apt_install nginx libnginx-mod-http-modsecurity modsecurity-crs certbot openssl

# ---------------------------------------------------------------- TLS (self-signed first; replaced by Let's Encrypt below if requested)
mkdir -p /etc/nginx/tls /var/www/acme /var/log/modsec
chown www-data:adm /var/log/modsec
NAMES="$BW_DOMAIN www.$BW_DOMAIN portal.$BW_DOMAIN"
[ -n "$MAIL" ] && NAMES="$NAMES mail.$BW_DOMAIN"
[ -n "$GIT" ] && NAMES="$NAMES git.$BW_DOMAIN"
if [ ! -s /etc/nginx/tls/privkey.pem ]; then
  san=$(for n in $NAMES; do printf 'DNS:%s,' "$n"; done)
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
    -keyout /etc/nginx/tls/selfsigned.key -out /etc/nginx/tls/selfsigned.crt \
    -subj "/O=$BW_COMPANY_NAME/CN=$BW_DOMAIN" -addext "subjectAltName=${san%,}" 2>/dev/null
  ln -sf selfsigned.key /etc/nginx/tls/privkey.pem
  ln -sf selfsigned.crt /etc/nginx/tls/fullchain.pem
fi

# ---------------------------------------------------------------- ModSecurity + CRS
case "${BW_WAF:-block}" in
  off)    MODSEC=off; ENGINE=DetectionOnly ;;
  detect) MODSEC=on;  ENGINE=DetectionOnly ;;
  *)      MODSEC=on;  ENGINE=On ;;
esac
mkdir -p /etc/nginx/bw-modsec
cat >/etc/nginx/bw-modsec/main.conf <<CONF
# Battleworld edge WAF: ModSecurity v3 with the OWASP Core Rule Set. Mode: ${BW_WAF:-block}
Include /etc/nginx/modsecurity.conf
SecRuleEngine $ENGINE
SecRequestBodyLimit 52428800
SecRequestBodyNoFilesLimit 1048576
SecAuditEngine RelevantOnly
SecAuditLogRelevantStatus "^(?:5|4(?!04))"
SecAuditLogParts ABCFHKZ
SecAuditLogType Serial
SecAuditLogFormat JSON
SecAuditLog /var/log/modsec/audit.log
SecDebugLogLevel 0
Include /etc/modsecurity/crs/crs-setup.conf
SecAction "id:900000,phase:1,nolog,pass,t:none,setvar:tx.paranoia_level=$PARANOIA"
Include /usr/share/modsecurity-crs/rules/*.conf
CONF

# ---------------------------------------------------------------- nginx
rm -f /etc/nginx/sites-enabled/default
cat >/etc/nginx/conf.d/00-battleworld.conf <<CONF
log_format bw_json escape=json '{"@timestamp":"\$time_iso8601","log_type":"edge_access","request_id":"\$request_id",'
  '"client_ip":"\$remote_addr","peer_ip":"\$realip_remote_addr","xff":"\$http_x_forwarded_for","host":"\$host","method":"\$request_method",'
  '"uri":"\$request_uri","status":\$status,"bytes_sent":\$body_bytes_sent,"request_length":\$request_length,'
  '"referer":"\$http_referer","user_agent":"\$http_user_agent","request_time":\$request_time,'
  '"upstream":"\$upstream_addr","upstream_status":"\$upstream_status","tls":"\$ssl_protocol","waf_mode":"${BW_WAF:-block}"}';
access_log /var/log/nginx/access.json.log bw_json;
server_tokens off;
client_max_body_size 50m;

# The synthetic customer-traffic generator lives in the SOC subnet and presents its simulated client address here.
set_real_ip_from $SIM_CIDR;
real_ip_header X-Forwarded-For;

modsecurity $MODSEC;
modsecurity_rules_file /etc/nginx/bw-modsec/main.conf;

ssl_certificate     /etc/nginx/tls/fullchain.pem;
ssl_certificate_key /etc/nginx/tls/privkey.pem;
ssl_session_cache shared:SSL:10m;

proxy_http_version 1.1;
proxy_set_header Host \$host;
proxy_set_header X-Real-IP \$remote_addr;
proxy_set_header X-Forwarded-For \$remote_addr;
proxy_set_header X-Forwarded-Proto \$scheme;
proxy_set_header X-Request-ID \$request_id;
proxy_set_header Connection "";
proxy_connect_timeout 10s;
proxy_read_timeout 180s;
proxy_buffering off;
add_header X-Request-ID \$request_id always;

server {
    listen 80 default_server;
    server_name _;
    location ^~ /.well-known/acme-challenge/ { root /var/www/acme; default_type text/plain; modsecurity off; }
    location / { return 301 https://\$host\$request_uri; }
}
server {
    listen 443 ssl http2 default_server;
    server_name $BW_DOMAIN www.$BW_DOMAIN;
    location / { proxy_pass http://$WEB:80; }
}
server {
    listen 443 ssl http2;
    server_name portal.$BW_DOMAIN;
    location / { proxy_pass http://$WEB:80; }
}
CONF
if [ -n "$MAIL" ]; then
  cat >>/etc/nginx/conf.d/00-battleworld.conf <<CONF
server {
    listen 443 ssl http2;
    server_name mail.$BW_DOMAIN;
    location / { proxy_pass http://$MAIL:80; }
}
CONF
fi
if [ -n "$GIT" ]; then
  cat >>/etc/nginx/conf.d/00-battleworld.conf <<CONF
server {
    listen 443 ssl http2;
    server_name git.$BW_DOMAIN;
    client_max_body_size 512m;
    location / { proxy_pass http://$GIT:3000; }
}
CONF
fi

cat >/etc/logrotate.d/battleworld-edge <<'CONF'
/var/log/modsec/audit.log /var/log/nginx/access.json.log {
    daily
    rotate 14
    missingok
    notifempty
    compress
    delaycompress
    copytruncate
}
CONF

nginx -t
systemctl enable nginx >/dev/null 2>&1
systemctl restart nginx

# ---------------------------------------------------------------- Let's Encrypt (HTTP-01), falling back to the self-signed certificate
if [ "${BW_TLS:-selfsigned}" = "letsencrypt" ] && [ ! -e /etc/letsencrypt/live/battleworld/fullchain.pem ]; then
  domains=$(for n in $NAMES; do printf -- '-d %s ' "$n"; done)
  for attempt in 1 2 3 4 5 6 7 8; do
    # shellcheck disable=SC2086
    if certbot certonly --webroot -w /var/www/acme --cert-name battleworld $domains \
         --non-interactive --agree-tos --register-unsafely-without-email --keep-until-expiring; then
      ln -sf /etc/letsencrypt/live/battleworld/privkey.pem /etc/nginx/tls/privkey.pem
      ln -sf /etc/letsencrypt/live/battleworld/fullchain.pem /etc/nginx/tls/fullchain.pem
      mkdir -p /etc/letsencrypt/renewal-hooks/deploy
      printf '#!/bin/sh\nsystemctl reload nginx\n' >/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
      chmod +x /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
      systemctl reload nginx
      log "Let's Encrypt certificate installed"
      break
    fi
    log "certificate request failed (attempt $attempt): DNS may still be propagating, retrying in 60s"
    sleep 60
  done
  [ -e /etc/letsencrypt/live/battleworld/fullchain.pem ] || log "WARNING: staying on the self-signed certificate"
fi
