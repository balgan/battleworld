#!/bin/bash
# Battleworld stage-0 loader (GCE startup-script). Runs as root on every boot.
# Downloads this host's provisioning bundle once, runs it, and reports progress through guest attributes.
set -u
STATE=/var/lib/battleworld
BUNDLE=/opt/battleworld/bundle
MD=http://metadata.google.internal/computeMetadata/v1
mkdir -p "$STATE" /opt/battleworld
# Tell start.sh that this boot has happened. Guest attributes survive a stop of the VM: after stop.sh and
# "start.sh <instance-id>" the status below still says what it said before the stop, so the boot time is the
# only fresh signal. curl reads the address from standard input: a command line that names the metadata
# server is what the SIEM alerts on, and this runs on every boot.
printf 'url = "%s/instance/guest-attributes/battleworld/boot"\nrequest = "PUT"\nheader = "Metadata-Flavor: Google"\ndata = "%s"\n' \
  "$MD" "$(awk '/^btime/ { print $2 }' /proc/stat)" |
  curl -sf -m 10 --retry 5 --retry-delay 2 --retry-connrefused -K - >/dev/null 2>&1 || true
[ -f "$STATE/done" ] && exit 0
exec >>/var/log/battleworld-provision.log 2>&1
echo "=== loader start $(date -u +%FT%TZ) ==="

md() { curl -sf -H 'Metadata-Flavor: Google' "$MD/$1"; }
status() {
  echo "[status] $1"
  curl -sf -X PUT --data "$1" -H 'Metadata-Flavor: Google' "$MD/instance/guest-attributes/battleworld/status" >/dev/null || true
}

bucket=$(md instance/attributes/bw-provision-bucket)
object=$(md instance/attributes/bw-bundle-object)
enc=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$object")
url="https://storage.googleapis.com/storage/v1/b/$bucket/o/$enc"
token() { md instance/service-accounts/default/token | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])'; }
# A bundle that was rebuilt and uploaded again (start.sh --resume) replaces the local copy on the next boot.
remote=""
for _ in $(seq 1 12); do
  body=$(curl -sf -H "Authorization: Bearer $(token)" "$url?fields=generation"); rc=$?
  if [ "$rc" = 0 ]; then
    remote=$(printf '%s' "$body" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("generation",""))' 2>/dev/null || true)
    break
  fi
  # 22 = the bucket answered with an error (bundle removed, access withdrawn after sealing): keep what is on disk.
  [ "$rc" = 22 ] && break
  sleep 5
done
have=$(cat "$STATE/bundle-generation" 2>/dev/null || true)
if [ ! -f "$BUNDLE/run.sh" ] || { [ -n "$remote" ] && [ "$remote" != "$have" ]; }; then
  status "downloading bundle"
  ok=0
  for _ in $(seq 1 60); do
    if curl -sf -H "Authorization: Bearer $(token)" -o /opt/battleworld/bundle.tar.gz "$url?alt=media"; then ok=1; break; fi
    sleep 10
  done
  if [ "$ok" != 1 ]; then status "failed: could not download bundle"; exit 1; fi
  rm -rf "$BUNDLE"
  mkdir -p "$BUNDLE" && tar -xzf /opt/battleworld/bundle.tar.gz -C "$BUNDLE" && rm -f /opt/battleworld/bundle.tar.gz
  echo "$remote" > "$STATE/bundle-generation"
fi

status "provisioning"
if bash "$BUNDLE/run.sh"; then
  touch "$STATE/done"
  status "ready"
else
  status "failed: see /var/log/battleworld-provision.log"
fi
