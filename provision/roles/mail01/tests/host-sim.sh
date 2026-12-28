#!/bin/bash
# Runs the real install.sh on a simulated mail01: a disposable, privileged ubuntu:22.04 container with its own
# Docker daemon (packages from the Ubuntu archive, exactly as on the host), a bundle laid out the way the bundle
# generator lays it out, and no systemd (a small stand-in records what install.sh asks systemctl to do).
#
#   provision/roles/mail01/tests/host-sim.sh
#
# What it covers that run.sh cannot: the apt packages, real bind mounts with real ownership, the production port
# overlay (25/587/143/993/80 inside the simulated host), re-running install.sh, re-running it after the cleanup
# step removed the content, and the containers coming back when the Docker daemon restarts.
# What it still does not cover: systemd itself, the GCE image, the network path from other hosts.
#
# One container (bwtest-mail-host) and one volume (bwtest-mail-host-docker); no host ports. Both are removed at
# the end, together with the work directory.
#
# Environment:
#   BWTEST_COMPANY   company.json to generate from                  (default: build/sample/company.json)
#   BWTEST_WORKDIR   work directory                                 (default: a new temporary directory)
#   BWTEST_HOST_IMAGE  image of the simulated host (default: ubuntu:22.04 for the Docker daemon's own
#                    architecture, by digest; Dovecot does not survive amd64 emulation on Apple silicon)
#   BWTEST_KEEP=1    leave the simulated host running for a look around
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROLE_DIR=$(dirname "$HERE")
REPO_ROOT=$(cd "$ROLE_DIR/../../.." && pwd)
COMPANY_JSON=${BWTEST_COMPANY:-$REPO_ROOT/build/sample/company.json}
WORK=${BWTEST_WORKDIR:-$(mktemp -d "${TMPDIR:-/tmp}/bwtest-mail-host.XXXXXX")}
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd -P)
HOSTC=bwtest-mail-host
VOLUME=bwtest-mail-host-docker
BUNDLE=/opt/battleworld/bundle
# Inside the simulated host the test plays the edge proxy from the mail server container (first address of the
# default MAIL_SUBNET in lib/stack.sh), so that is what BW_EDGE_IP says here.
SIM_EDGE_IP=172.30.25.10

cleanup() {
  local rc=$?
  if [ "${BWTEST_KEEP:-0}" = 1 ]; then
    echo "BWTEST_KEEP=1: simulated host left running: docker exec -it $HOSTC bash"
    echo "tear down with: docker rm -f -v $HOSTC; docker volume rm $VOLUME; rm -rf $WORK"
    exit $rc
  fi
  docker rm -f -v "$HOSTC" >/dev/null 2>&1 || true
  docker volume rm -f "$VOLUME" >/dev/null 2>&1 || true
  rm -rf "$WORK" 2>/dev/null || true
  if [ "$rc" = 0 ]; then echo; echo "mail01 host simulation: PASS"; else echo; echo "mail01 host simulation: FAIL (exit $rc)"; fi
  exit $rc
}
trap cleanup EXIT

step() { echo; echo "=== $* ==="; }
in_host() { docker exec -i "$HOSTC" "$@"; }
fail() { echo "FAIL: $*"; exit 1; }

step "bundle"
mkdir -p "$WORK/bundle/config" "$WORK/bundle/content" "$WORK/verify"
(cd "$REPO_ROOT" && python3 -m generator.mailgen "$COMPANY_JSON" "$WORK/bundle/content/mail")
cp -R "$WORK/bundle/content/mail" "$WORK/verify/content"
cp "$COMPANY_JSON" "$WORK/verify/company.json"
cp "$HERE/verify.py" "$WORK/verify/verify.py"
cp -R "$REPO_ROOT/provision/linux/common" "$WORK/bundle/common"
# The bundle generator leaves out tests/ and README.md; do the same.
(cd "$ROLE_DIR" && tar -cf - --exclude tests --exclude README.md --exclude __pycache__ .) | (mkdir -p "$WORK/bundle/role" && cd "$WORK/bundle/role" && tar -xf -)
(cd "$REPO_ROOT" && python3 - "$COMPANY_JSON" "$WORK/bundle/config" "$SIM_EDGE_IP" <<'PY'
import json, pathlib, shlex, sys
co = json.load(open(sys.argv[1]))
out = pathlib.Path(sys.argv[2])
try:  # the real thing, when the bundle generator is importable
    from generator import bundles
    host, role = bundles.linux_host_env(co, "mail01"), bundles.linux_role_env(co, "mail01")
    source = "generator.bundles"
except Exception as exc:  # noqa: BLE001
    host = {"BW_HOST": "mail01", "BW_HOST_IP": "10.10.10.30", "BW_DOMAIN": co["company"]["domain"],
            "BW_AD_DOMAIN": co["ad"]["dns_domain"], "BW_COMPANY_NAME": co["company"]["name"]}
    role = {"MAIL_POSTMASTER_PASSWORD": co["credentials"]["mail_postmaster"]["password"]}
    source = "fallback (%s)" % exc
host["BW_EDGE_IP"] = sys.argv[3]
env = lambda d: "".join("%s=%s\n" % (k, shlex.quote(str(v))) for k, v in d.items())
(out / "host.env").write_text(env(host))
(out / "role.env").write_text(env(role))
print("host.env and role.env from %s; role.env keys: %s" % (source, ", ".join(sorted(role))))
PY
)

step "simulated host (ubuntu:22.04, privileged, own Docker daemon)"
docker rm -f -v "$HOSTC" >/dev/null 2>&1 || true
docker volume rm -f "$VOLUME" >/dev/null 2>&1 || true
HOST_IMAGE=${BWTEST_HOST_IMAGE:-}
if [ -z "$HOST_IMAGE" ]; then
  # Pick the manifest for the daemon's own architecture and run it by digest, so that a local ubuntu:22.04 tag
  # that points at another architecture is neither used nor moved.
  arch=$(docker version --format '{{.Server.Arch}}')
  digest=$(docker buildx imagetools inspect ubuntu:22.04 --format '{{json .Manifest}}' 2>/dev/null | python3 -c '
import json, sys
want = sys.argv[1]
for m in json.load(sys.stdin).get("manifests", []):
    p = m.get("platform", {})
    if p.get("os") == "linux" and p.get("architecture") == want:
        print(m["digest"])
        break' "$arch" || true)
  if [ -n "$digest" ]; then HOST_IMAGE=ubuntu@$digest; else HOST_IMAGE=ubuntu:22.04; fi
fi
echo "host image: $HOST_IMAGE"
docker run -d --init --name "$HOSTC" --hostname mail01 --privileged -v "$VOLUME:/var/lib/docker" "$HOST_IMAGE" sleep infinity >/dev/null
in_host bash -c '. /etc/os-release; echo "$PRETTY_NAME $(uname -m)"'
in_host bash -c 'cat >/usr/local/bin/systemctl && chmod 0755 /usr/local/bin/systemctl' <<'STUB'
#!/bin/bash
# Stand-in for systemd in the host simulation. Starts dockerd when asked to enable docker, records everything.
echo "$*" >>/var/log/systemctl-calls.log
case "$*" in
  "enable --now docker"|"start docker")
    if ! docker info >/dev/null 2>&1; then
      if [ -f /sys/fs/cgroup/cgroup.controllers ] && [ ! -d /sys/fs/cgroup/init ]; then
        # cgroup v2 nesting, as the docker:dind image does it
        mkdir -p /sys/fs/cgroup/init
        xargs -rn1 </sys/fs/cgroup/cgroup.procs >/sys/fs/cgroup/init/cgroup.procs 2>/dev/null || true
        sed -e 's/ / +/g' -e 's/^/+/' </sys/fs/cgroup/cgroup.controllers >/sys/fs/cgroup/cgroup.subtree_control 2>/dev/null || true
      fi
      rm -f /var/run/docker.pid
      setsid nohup dockerd >>/var/log/dockerd.log 2>&1 </dev/null &
    fi ;;
  "stop docker")
    [ -f /var/run/docker.pid ] && kill "$(cat /var/run/docker.pid)"
    for _ in $(seq 1 60); do [ -e /var/run/docker.pid ] || break; sleep 1; done ;;
esac
exit 0
STUB
# What base.sh has done on the real host before the role step runs: package index, the usual base tools.
in_host bash -c 'export DEBIAN_FRONTEND=noninteractive; apt-get update -qq && apt-get install -y -qq --no-install-recommends curl ca-certificates python3 iproute2 >/dev/null' 2>&1 | tail -3
in_host mkdir -p /opt/battleworld /root/verify
docker cp "$WORK/bundle" "$HOSTC:$BUNDLE"
docker cp "$WORK/verify/." "$HOSTC:/root/verify/"
in_host chown -R root:root "$BUNDLE" /root/verify

run_role() { in_host bash -c "cd $BUNDLE && bash -euo pipefail ./role/install.sh"; }
seeded_count() { in_host docker exec mailserver sh -c "find /var/mail -type f -name '*.bwseed,*' | wc -l" | tr -d '[:space:]'; }
verify() {
  in_host python3 /root/verify/verify.py --content /root/verify/content --company /root/verify/company.json \
    --mail-container mailserver --webmail-container webmail --mail-logs /var/log/mail --webmail-logs /var/log/roundcube \
    --proxy-ip "$SIM_EDGE_IP" --etc /opt/mail --ports 80,25,587,143 "$@"
}

step "install.sh, first run"
run_role 2>&1 | tee "$WORK/install-1.log" | grep -v '^\(Get:\|Selecting\|Preparing\|Unpacking\|Setting up\|Processing\|(Reading\)' | tail -45
grep -q "mail01 ready" "$WORK/install-1.log" || fail "install.sh did not finish"
want=$(grep -c . "$WORK/verify/content/index.tsv")
[ "$(seeded_count)" = "$want" ] || fail "seeded $(seeded_count) of $want messages"

step "what install.sh left on the host"
in_host bash -s <<'CHECKS'
set -u
rc=0
ok() { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; rc=1; }
t() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }
B=/opt/battleworld/bundle
t "compose project in /opt/mail"                         '[ -f /opt/mail/compose.yaml ] && [ -f /opt/mail/compose.ports.yaml ] && [ -f /opt/mail/.env ]'
t "/opt/mail belongs to root"                            '[ -z "$(find /opt/mail ! -user 0 -print -quit)" ]'
t ".env holds no password"                               '! grep -qi "pass" /opt/mail/.env'
t "account file holds only hashes"                       '[ "$(grep -vc "|{SHA512-CRYPT}\$6\\$" /opt/mail/dms/postfix-accounts.cf)" = 0 ] && [ "$(stat -c %a /opt/mail/dms/postfix-accounts.cf)" = 640 ]'
t "TLS key is root-only"                                 '[ "$(stat -c "%U %a" /opt/mail/dms/ssl/mail.key)" = "root 600" ]'
t "mailboxes are in /srv/mail/data, owned by uid 5000"   '[ "$(stat -c %u /srv/mail/data/*/postmaster/cur)" = 5000 ] && [ -z "$(find /srv/mail/data -mindepth 2 ! -user 5000 ! -name home -print -quit)" ]'
t "Postfix queue and Dovecot state are in /srv/mail/state" '[ -d /srv/mail/state/spool-postfix ] && [ -d /srv/mail/state/lib-dovecot ]'
t "webmail database is in /srv/mail/webmail"             '[ -s /srv/mail/webmail/sqlite.db ]'
t "/var/log/mail/mail.log is a plain file with content"  '[ -f /var/log/mail/mail.log ] && [ ! -L /var/log/mail/mail.log ] && [ -s /var/log/mail/mail.log ]'
t "/var/log/roundcube has all four logs"                 '[ -s /var/log/roundcube/access.log ] && [ -f /var/log/roundcube/userlogins.log ] && [ -f /var/log/roundcube/errors.log ] && [ -f /var/log/roundcube/sendmail.log ]'
t "webmail log files are writable by www-data (uid 33)"  '[ "$(stat -c %u /var/log/roundcube)" = 33 ] && [ "$(stat -c %u /var/log/roundcube/userlogins.log)" = 33 ]'
t "every path in ship.conf exists"                       'for f in $(cat $B/role/ship.conf); do [ -f "$f" ] || exit 1; done'
t "every path in wazuh-localfiles.xml exists"            'for f in $(sed -n "s:.*<location>\(.*\)</location>.*:\1:p" $B/role/wazuh-localfiles.xml); do [ -f "$f" ] || exit 1; done'
t "systemd unit written and enabled"                     '[ -f /etc/systemd/system/mail-stack.service ] && grep -q "enable mail-stack.service" /var/log/systemctl-calls.log && grep -q "daemon-reload" /var/log/systemctl-calls.log'
t "logrotate configuration is valid"                     'logrotate -d /etc/logrotate.d/mail-stack >/dev/null 2>&1'
t "account list and answer key are gone from the bundle" '[ ! -e $B/content/mail/accounts.tsv ] && [ ! -e $B/content/mail/sensitive.json ]'
t "containers restart with the daemon"                   '[ "$(docker inspect -f "{{.HostConfig.RestartPolicy.Name}}" mailserver webmail | sort -u)" = unless-stopped ]'
t "ports 25 587 143 993 80 are published"                'for p in 25 587 143 993 80; do docker ps --format "{{.Ports}}" | grep -q "0.0.0.0:$p->" || exit 1; done'
t "images are the pinned ones"                           'docker inspect -f "{{.Config.Image}}" mailserver | grep -q "docker-mailserver:14.0.0@sha256:" && docker inspect -f "{{.Config.Image}}" webmail | grep -q "roundcubemail:1.6.10-apache@sha256:"'
t "docker and compose come from Ubuntu packages"         'dpkg -s docker.io >/dev/null 2>&1 && docker compose version >/dev/null 2>&1'
dpkg -l docker.io docker-compose-v2 2>/dev/null | awk "/^ii/ {print \"      \" \$2, \$3}"
exit $rc
CHECKS

step "verify (inside the simulated host, production ports)"
verify

step "install.sh again while the content is still there (recovery after a late failure)"
docker cp "$WORK/bundle/content/mail" "$HOSTC:$BUNDLE/content/"
in_host rm -f /var/lib/battleworld/mail01/identities-seeded
hash_before=$(in_host sha256sum /opt/mail/dms/postfix-accounts.cf)
run_role >"$WORK/install-2.log" 2>&1 || { tail -30 "$WORK/install-2.log"; fail "second run failed"; }
grep -q "mail01 ready" "$WORK/install-2.log" || fail "second run did not finish"
[ "$(seeded_count)" = "$want" ] || fail "second run changed the seeded messages: $(seeded_count)"
grep -q "0 created" "$WORK/install-2.log" || fail "second run created webmail accounts again"
[ "$hash_before" != "$(in_host sha256sum /opt/mail/dms/postfix-accounts.cf)" ] || fail "accounts were not rendered again"
echo "second run ok: mailboxes not seeded twice, accounts re-hashed, webmail accounts untouched"

step "cleanup step, then install.sh a third time (content and role.env gone)"
in_host bash -c "rm -f $BUNDLE/config/role.env; rm -rf $BUNDLE/content"
run_role >"$WORK/install-3.log" 2>&1 || { tail -30 "$WORK/install-3.log"; fail "third run failed"; }
grep -q "mail01 ready" "$WORK/install-3.log" || fail "third run did not finish"
[ "$(seeded_count)" = "$want" ] || fail "third run changed the seeded messages"
echo "third run ok"
sleep 5   # let the mail server pick up the re-hashed account file before logins are checked again

step "Docker daemon restart (reboot), no compose command"
in_host systemctl stop docker
in_host systemctl start docker
for _ in $(seq 1 90); do
  if in_host bash -c "docker exec mailserver sh -c \"ss -lnt | grep -q ':143 ' && ss -lnt | grep -q ':25 '\" && curl -fsS -m 5 http://127.0.0.1/ | grep -q rcmloginuser" >/dev/null 2>&1; then break; fi
  sleep 3
done
in_host docker ps --format 'table {{.Names}}\t{{.Status}}'
verify --after-restart
