#!/bin/bash
# sensor01: out-of-band network sensor. Receives a copy of every packet in the range through GCP Packet Mirroring
# and runs Suricata (IDS), Zeek (protocol logs) and a rolling full packet capture.
. "$(dirname "$0")/../common/lib.sh"

IFACE=$(ip -o route get 1.1.1.1 | sed -n 's/.* dev \([^ ]*\).*/\1/p')
SELF=${BW_HOST_IP:-$(ip -o -4 addr show dev "$IFACE" | awk '{print $4}' | cut -d/ -f1 | head -1)}
# Mirrored packets keep their original addresses, so this filter drops only the sensor's own traffic
# (package downloads, log and capture uploads), which would otherwise be captured and uploaded again.
NOT_SELF="not host $SELF"
# The hosts' log agents talk to the SIEM all the time (1514, enrolment on 1515). That is the instrumentation,
# not the range: analysing it only makes the IDS alert on its own telemetry.
NOT_NOISE="$NOT_SELF and not port 1514 and not port 1515"
log "capture interface: $IFACE (excluding $SELF)"
# Mirrored packets are not addressed to this host: accept them and keep offloads from mangling captures.
ip link set "$IFACE" promisc on || true
ethtool -K "$IFACE" gro off lro off tso off gso off 2>/dev/null || true
cat >/etc/systemd/system/bw-promisc.service <<CONF
[Unit]
Description=Battleworld: capture interface in promiscuous mode
After=network-online.target
[Service]
Type=oneshot
ExecStart=/bin/sh -c 'ip link set $IFACE promisc on; ethtool -K $IFACE gro off lro off tso off gso off || true'
[Install]
WantedBy=multi-user.target
CONF
systemctl daemon-reload && systemctl enable bw-promisc.service >/dev/null 2>&1

# ---------------------------------------------------------------- Suricata
apt_install suricata ethtool
apt_install suricata-update || log "suricata-update package not available, continuing with local rules"
sed -i -E "s/^(\s*-?\s*interface:\s*)eth0/\1$IFACE/" /etc/suricata/suricata.yaml
# First bpf-filter entry in the file belongs to the af-packet capture section.
sed -i "0,/^\( *\)#bpf-filter:.*/s//\1bpf-filter: $NOT_NOISE/" /etc/suricata/suricata.yaml
sed -i -E 's|^(\s*HOME_NET:\s*).*|\1"[10.10.0.0/16]"|' /etc/suricata/suricata.yaml
sed -i -E 's/^(\s*community-id:\s*).*/\1true/' /etc/suricata/suricata.yaml
install -d /var/lib/suricata/rules
cat >/var/lib/suricata/rules/battleworld.rules <<'CONF'
alert tcp 10.10.0.0/16 any -> 10.10.20.10 [88,389,445,135] (msg:"BATTLEWORLD Possible AD enumeration burst toward domain controller"; flags:S; threshold:type both, track by_src, count 60, seconds 30; classtype:network-scan; sid:9100002; rev:1;)
alert tcp 10.10.0.0/16 any -> 10.10.0.0/16 any (msg:"BATTLEWORLD Internal port scan"; flags:S; threshold:type both, track by_src, count 150, seconds 20; classtype:network-scan; sid:9100003; rev:1;)
alert http any any -> 10.10.0.0/16 any (msg:"BATTLEWORLD Web shell style command parameter"; flow:established,to_server; http.uri; pcre:"/[?&](cmd|exec|command|c)=(id|whoami|uname|cat|ls|powershell|cmd)/i"; classtype:web-application-attack; sid:9100004; rev:1;)
alert tcp 10.10.0.0/16 any -> 10.10.20.20 5432 (msg:"BATTLEWORLD PostgreSQL COPY PROGRAM"; flow:established,to_server; content:"COPY"; nocase; content:"PROGRAM"; nocase; distance:0; classtype:attempted-admin; sid:9100005; rev:1;)
CONF
if command -v suricata-update >/dev/null; then
  suricata-update --no-test >/dev/null 2>&1 || log "suricata-update failed, continuing with local rules"
fi
grep -q 'battleworld.rules' /etc/suricata/suricata.yaml || sed -i -E 's|^(rule-files:)|\1\n  - battleworld.rules|' /etc/suricata/suricata.yaml
systemctl enable suricata >/dev/null 2>&1
# The package starts the service once with its default interface, which fails and trips the start limit.
systemctl reset-failed suricata 2>/dev/null || true
systemctl restart suricata || log "WARNING: suricata did not start"

# ---------------------------------------------------------------- Zeek (openSUSE build service packages)
if [ ! -x /opt/zeek/bin/zeek ]; then
  . /etc/os-release
  repo="https://download.opensuse.org/repositories/security:/zeek/xUbuntu_${VERSION_ID}"
  if fetch "$repo/Release.key" /tmp/zeek.key; then
    gpg --dearmor </tmp/zeek.key >/etc/apt/trusted.gpg.d/security_zeek.gpg
    echo "deb $repo/ /" >/etc/apt/sources.list.d/security-zeek.list
    apt_retry update
    apt_install zeek-lts || apt_install zeek || log "WARNING: zeek install failed"
  fi
fi
if [ -x /opt/zeek/bin/zeek ]; then
  sed -i -E "s/^interface=.*/interface=$IFACE/" /opt/zeek/etc/node.cfg
  cat >/opt/zeek/etc/networks.cfg <<'CONF'
10.10.10.0/24   DMZ
10.10.20.0/24   Servers
10.10.30.0/24   Workstations
10.10.40.0/24   Kubernetes
10.10.90.0/24   SOC
CONF
  grep -q json-logs /opt/zeek/share/zeek/site/local.zeek || cat >>/opt/zeek/share/zeek/site/local.zeek <<'CONF'

# battleworld
@load policy/tuning/json-logs
@load policy/protocols/conn/community-id-logging
@load policy/frameworks/files/hash-all-files
redef ignore_checksums = T;
CONF
  grep -q not-sensor /opt/zeek/share/zeek/site/local.zeek || \
    echo "redef restrict_filters += { [\"not-sensor\"] = \"$NOT_NOISE\" };" >>/opt/zeek/share/zeek/site/local.zeek
  /opt/zeek/bin/zeekctl deploy >/tmp/zeek-deploy.log 2>&1 || { log "WARNING: zeekctl deploy failed"; tail -5 /tmp/zeek-deploy.log; }
  cat >/etc/systemd/system/zeek.service <<'CONF'
[Unit]
Description=Zeek network monitor
After=network-online.target
[Service]
Type=forking
ExecStart=/opt/zeek/bin/zeekctl deploy
ExecStop=/opt/zeek/bin/zeekctl stop
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
CONF
  echo '*/5 * * * * root /opt/zeek/bin/zeekctl cron' >/etc/cron.d/zeekctl
  systemctl daemon-reload && systemctl enable zeek.service >/dev/null 2>&1
fi

# ---------------------------------------------------------------- rolling full packet capture, shipped to the evidence bucket
install -d /var/log/pcap
cat >/etc/systemd/system/bw-pcap.service <<CONF
[Unit]
Description=Battleworld: rolling full packet capture of mirrored range traffic
After=network-online.target
[Service]
ExecStart=/usr/bin/tcpdump -Z root -i $IFACE -s 0 -n -G 300 -w /var/log/pcap/range-%%Y%%m%%dT%%H%%M%%SZ.pcap -z gzip $NOT_NOISE
Restart=always
[Install]
WantedBy=multi-user.target
CONF
# Captures are kept locally for six hours after upload, less when the disk fills up.
cat >/usr/local/sbin/bw-pcap-prune <<'CONF'
#!/bin/bash
find /var/log/pcap -name '*.pcap.gz' -mmin +360 -delete
while [ "$(df --output=pcent /var/log/pcap | tail -1 | tr -dc 0-9)" -gt 70 ]; do
  oldest=$(ls -1tr /var/log/pcap/*.pcap.gz 2>/dev/null | head -1)
  [ -n "$oldest" ] || break
  rm -f "$oldest"
done
CONF
chmod 755 /usr/local/sbin/bw-pcap-prune
echo '*/15 * * * * root /usr/local/sbin/bw-pcap-prune' >/etc/cron.d/bw-pcap-prune
systemctl daemon-reload && systemctl enable --now bw-pcap.service >/dev/null 2>&1
