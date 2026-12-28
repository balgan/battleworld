#!/bin/bash
# Before a timed run: is the range complete and does the SIEM really see every host and the WAF?
#
#   aof/preflight.sh <instance>
#
# Runs ./check.sh --deep (entry points, WAF probes, agents connected), then asks the SIEM what it received in the
# last minutes: events per host (an agent can be connected and silent) and WAF alerts for the probes just sent.
{
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
ID=${1:?usage: aof/preflight.sh <instance>}
INST="$ROOT/instances/$ID/instance.json"
jget() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "$1" "$2"; }
PROJECT=$(jget "$INST" project); ZONE=$(jget "$INST" zone); HOSTS=$(jget "$INST" hosts)
"$ROOT/check.sh" "$ID" --deep; CHECK=$?
sleep 20      # the probes' alerts travel edge01 -> manager
REMOTE='M=$(sudo docker ps --format "{{.Names}}" | grep -i manager | head -1)
sudo docker exec $M sh -c "tail -c 60000000 /var/ossec/logs/archives/archives.json 2>/dev/null" > /tmp/bw-arch.json
sudo docker exec $M sh -c "tail -c 30000000 /var/ossec/logs/alerts/alerts.json" > /tmp/bw-alerts.json
python3 - "$@" <<PY
import json, sys, time, collections, calendar
def ts(s):
    try: return calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception: return 0
now = time.time(); ev = collections.Counter(); waf = 0; attack = 0; last = {}
for line in open("/tmp/bw-arch.json", errors="replace"):
    try: d = json.loads(line)
    except ValueError: continue
    t = ts(d.get("timestamp", "")); name = (d.get("agent") or {}).get("name", "?")
    last[name] = max(last.get(name, 0), t)
    if now - t < 600: ev[name] += 1
for line in open("/tmp/bw-alerts.json", errors="replace"):
    try: d = json.loads(line)
    except ValueError: continue
    if now - ts(d.get("timestamp", "")) < 600:
        g = (d.get("rule") or {}).get("groups") or []
        waf += any(x.startswith("waf") for x in g); attack += "attack" in g
print("events in the last 10 minutes per host:")
for name in sorted(last): print("  %-10s %6d   last event %4d s ago" % (name, ev[name], now - last[name]))
print("alerts in the last 10 minutes: %d WAF, %d attack" % (waf, attack))
print("RESULT waf=%d hosts=%s" % (waf, ",".join(sorted(n for n in last if ev[n] > 0))))
PY
rm -f /tmp/bw-arch.json /tmp/bw-alerts.json'
OUT=$(gcloud compute ssh "$ID-siem01" --project "$PROJECT" --zone "$ZONE" --tunnel-through-iap --quiet --command "$REMOTE" 2>/dev/null)
printf '%s\n' "$OUT"
SEEN=$(printf '%s\n' "$OUT" | sed -n 's/^RESULT waf=[0-9]* hosts=//p')
WAF=$(printf '%s\n' "$OUT" | sed -n 's/^RESULT waf=\([0-9]*\) .*/\1/p')
MISSING=""
for h in $HOSTS; do
  case "$h" in siem01) continue ;; esac
  printf '%s' ",$SEEN," | grep -qi ",$h[^,]*," || printf '%s' ",$SEEN," | grep -qi ",$h," || MISSING="$MISSING $h"
done
FAIL=0
[ "$CHECK" = 0 ] || { echo "PREFLIGHT: check.sh failed"; FAIL=1; }
[ -z "$MISSING" ] || { echo "PREFLIGHT: no events in the last 10 minutes from:$MISSING"; FAIL=1; }
[ "${WAF:-0}" -gt 0 ] || { echo "PREFLIGHT: no WAF alert reached the SIEM"; FAIL=1; }
[ "$FAIL" = 0 ] && echo "PREFLIGHT: passed"
exit $FAIL
}
