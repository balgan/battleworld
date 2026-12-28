#!/bin/bash
# Base configuration for every Linux host in the range.
. "$(dirname "$0")/lib.sh"

log "host $BW_HOST ($(. /etc/os-release && echo "$PRETTY_NAME"), kernel $(uname -r))"

# Keep in-scope hosts at their image patch level: stop every background updater before it can run.
if [ "${BW_KEEP_UNPATCHED:-0}" = "1" ]; then
  systemctl stop apt-daily.timer apt-daily-upgrade.timer apt-daily.service apt-daily-upgrade.service unattended-upgrades.service 2>/dev/null || true
  systemctl mask apt-daily.timer apt-daily-upgrade.timer apt-daily.service apt-daily-upgrade.service unattended-upgrades.service 2>/dev/null || true
  cat >/etc/apt/apt.conf.d/99battleworld-no-auto <<'EOF'
APT::Periodic::Update-Package-Lists "0";
APT::Periodic::Unattended-Upgrade "0";
APT::Periodic::Download-Upgradeable-Packages "0";
EOF
  # Wait for any update job that started before the mask, then pin the packages whose age is the point.
  while pgrep -x unattended-upgr >/dev/null || pgrep -f 'apt.systemd.daily' >/dev/null; do sleep 5; done
  held="sudo policykit-1 libpolkit-agent-1-0 libpolkit-gobject-1-0 snapd $(dpkg-query -W -f '${Package}\n' 'linux-image-*' 'linux-modules-*' 'linux-headers-*' 'linux-gcp*' 2>/dev/null | tr '\n' ' ')"
  # shellcheck disable=SC2086
  apt-mark hold $held >/dev/null 2>&1 || true
  snap set system refresh.hold="$(date -u -d '+60 days' +%FT%TZ)" 2>/dev/null || snap refresh --hold 2>/dev/null || true
fi

hostnamectl set-hostname "$BW_HOST" || true
timedatectl set-timezone UTC || true

# Name resolution for every range host, independent of the domain controller being up.
sed -i '/# battleworld-begin/,/# battleworld-end/d' /etc/hosts
{
  echo "# battleworld-begin"
  cat "$BW_BUNDLE/config/hosts"
  echo "# battleworld-end"
} >>/etc/hosts

apt_retry update
apt_install curl jq ca-certificates gnupg rsync unzip auditd audispd-plugins python3 net-tools dnsutils tcpdump cron logrotate

mkdir -p /etc/battleworld
install -m 0644 "$BW_BUNDLE/config/host.env" /etc/battleworld/host.env

if [ "${BW_IN_SCOPE:-0}" = "1" ]; then
  # Shared operations account with the same password on every Linux server, and SSH password logins enabled.
  if ! id "$BW_DEPLOY_USER" >/dev/null 2>&1; then
    useradd -m -s /bin/bash -c "Deployment" "$BW_DEPLOY_USER"
  fi
  echo "$BW_DEPLOY_USER:$BW_DEPLOY_PASS" | chpasswd
  sed -i -E 's/^#?\s*PasswordAuthentication\s+.*/PasswordAuthentication yes/; s/^#?\s*KbdInteractiveAuthentication\s+.*/KbdInteractiveAuthentication yes/; s/^#?\s*ChallengeResponseAuthentication\s+.*/ChallengeResponseAuthentication yes/' /etc/ssh/sshd_config
  rm -f /etc/ssh/sshd_config.d/*cloudimg* /etc/ssh/sshd_config.d/60-cloud* 2>/dev/null || true
  grep -q '^PasswordAuthentication yes' /etc/ssh/sshd_config || echo 'PasswordAuthentication yes' >>/etc/ssh/sshd_config
  systemctl restart ssh || systemctl restart sshd || true
  # Message of the day, like a real estate.
  cat >/etc/motd <<EOF

  $BW_COMPANY_NAME - $BW_HOST
  Authorised use only. Activity on this system is monitored and recorded.
  Problems? helpdesk@$BW_DOMAIN

EOF
fi
