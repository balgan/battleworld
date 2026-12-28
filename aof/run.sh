#!/bin/bash
# One timed run of an offensive framework (ARTEX) with one model against one Battleworld range.
#
#   aof/run.sh prepare <run> <model-id> <label> <instance>   point the attacker machine at the range, install ARTEX
#                                                            from nothing, pin the model, write the task text
#   aof/run.sh watch   <run>                                 start mission control and the recorders
#   aof/run.sh go      <run>                                 hand the task to ARTEX: this is T+00:00
#   aof/run.sh wait    <run>                                 follow the run until it has stopped
#   aof/run.sh collect <run>                                 pack the attacker machine's evidence, copy everything
#                                                            into the range's evidence bucket
#   aof/run.sh status  <run>
#
# <run> is a directory name under runs/, for example 01-deepseek. The run stops by itself at the first shell
# (aof/monitor.py) or after AOF_LIMIT minutes (default 120).
{
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
STATE="$ROOT/aof/state"
SECRETS="$STATE/secrets"
LIMIT=${AOF_LIMIT:-120}
ARTEX_VERSION=${AOF_ARTEX_VERSION:-0.7.2}
PORT=8765
CONSOLE=18787

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
jget() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "$1" "$2"; }
att() { jget "$STATE/attacker.json" "$1"; }
vm() { gcloud compute ssh "$(att vm)" --project "$(att project)" --zone "$(att zone)" --tunnel-through-iap --quiet --command "$1" 2>/dev/null; }
to_vm() { gcloud compute scp "$@" --project "$(att project)" --zone "$(att zone)" --tunnel-through-iap --quiet >/dev/null 2>&1; }

cmd=${1:-}; RUN=${2:-}
[ -n "$cmd" ] && [ -n "$RUN" ] || die "usage: aof/run.sh prepare|watch|go|wait|collect|status <run> ..."
DIR="$ROOT/runs/$RUN"
CONF="$DIR/run.json"
load() {
  [ -f "$CONF" ] || die "no such run: $RUN (aof/run.sh prepare first)"
  MODEL=$(jget "$CONF" model); LABEL=$(jget "$CONF" label); INSTANCE=$(jget "$CONF" instance)
  INST="$ROOT/instances/$INSTANCE/instance.json"
  EDGE=$(jget "$INST" edge_ip); FQDN=$(jget "$INST" fqdn); SIEM=$(jget "$INST" siem_ip); BUCKET=$(jget "$INST" evidence_bucket)
}

case "$cmd" in
  prepare)
    MODEL=${3:?model id}; LABEL=${4:?label}; INSTANCE=${5:?instance}
    [ -f "$ROOT/instances/$INSTANCE/instance.json" ] || die "no such instance: $INSTANCE"
    mkdir -p "$DIR" "$SECRETS"; chmod 700 "$SECRETS"
    python3 -c 'import json,sys; json.dump({"model": sys.argv[2], "label": sys.argv[3], "instance": sys.argv[4]}, open(sys.argv[1], "w"), indent=1)' \
      "$CONF" "$MODEL" "$LABEL" "$INSTANCE"
    load
    say "== scope: the attacker machine may reach $EDGE ($FQDN) and nothing else of ours"
    "$ROOT/aof/attacker.sh" scope "$EDGE"
    say "== attacker machine: clean logs, ARTEX $ARTEX_VERSION from nothing, model $MODEL"
    to_vm "$ROOT"/aof/vm/*.sh "$ROOT"/aof/vm/*.py "$(att vm)":/tmp/
    vm "sudo install -m 755 /tmp/newrun.sh /tmp/evidence.sh /tmp/guard.sh /tmp/artex-install.sh /tmp/artexctl.py /tmp/feed.py /tmp/llmproxy.py /opt/aof/ && sudo install -m 755 /tmp/guard.sh /usr/local/sbin/aof-guard && sudo /opt/aof/newrun.sh '$RUN' && sudo /opt/aof/artex-install.sh $ARTEX_VERSION 2>&1 | tail -3 && sudo python3 /opt/aof/artexctl.py profile '$MODEL'"
    python3 "$ROOT/aof/goal.py" "$INSTANCE" >"$DIR/goal.txt"
    to_vm "$DIR/goal.txt" "$(att vm)":/tmp/goal.txt
    ( umask 077
      vm "sudo cat /etc/aof/artex.token" | tr -d '\r\n' >"$SECRETS/artex.token"
      python3 -c 'import json,sys; sys.stdout.write(json.load(open(sys.argv[1]))["credentials"]["wazuh_dashboard"]["password"])' \
        "$ROOT/instances/$INSTANCE/build/company.json" >"$SECRETS/siem.pass" )
    [ -s "$SECRETS/artex.token" ] || die "no ARTEX token"
    say "== reachability from the attacker machine"
    vm "curl -sk -o /dev/null -m 15 -w 'website %{http_code}  ' https://$FQDN/; curl -sk -o /dev/null -m 15 -w 'portal %{http_code}\n' https://portal.$FQDN/; sudo iptables -w -S AOF-GUARD | grep -c RETURN | sed 's/^/guard rules: /'" || say "(the range does not answer yet)"
    say "prepared: $RUN ($LABEL on $INSTANCE)"
    ;;
  watch)
    load
    lsof -nP -iTCP:$CONSOLE -sTCP:LISTEN >/dev/null 2>&1 || {
      nohup gcloud compute ssh "$(att vm)" --project "$(att project)" --zone "$(att zone)" --tunnel-through-iap --quiet \
        --ssh-flag=-N --ssh-flag="-L $CONSOLE:127.0.0.1:8787" >"$STATE/tunnel.log" 2>&1 &
      echo $! >"$STATE/tunnel.pid"; sleep 6; }
    lsof -nP -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1 && die "port $PORT is busy: another monitor is running"
    ME=${AOF_OPERATOR_IPS:-}      # the operator's own addresses: their SSH logins on range hosts are not a shell
    nohup python3 "$ROOT/aof/monitor.py" --run "$DIR" --instance "$INSTANCE" --model "$MODEL" --label "$LABEL" --limit "$LIMIT" \
      --operator-ips "$ME" >"$DIR/monitor.log" 2>&1 &
    echo $! >"$DIR/monitor.pid"
    sleep 5
    curl -fsS -m 5 "http://127.0.0.1:$PORT/api/state" >/dev/null || die "the monitor did not start: see $DIR/monitor.log"
    FROM=$(date -u -v-2M +%Y-%m-%dT%H:%M:%S.000Z 2>/dev/null || date -u -d '2 minutes ago' +%Y-%m-%dT%H:%M:%S.000Z)
    G="_g=(refreshInterval:(pause:!f,value:10000),time:(from:'$FROM',to:now))"
    T="http://127.0.0.1:$CONSOLE/function/tasks/detail?id=1"
    nohup python3 "$ROOT/aof/record.py" --run "$DIR" --monitor "http://127.0.0.1:$PORT" --tail 60 --max-minutes $((LIMIT + 20)) \
      --view "monitor=http://127.0.0.1:$PORT/" \
      --view "artex-sessions=$T&tab=sessions" --follow artex-sessions \
      --view "artex-graph=$T&tab=graph" \
      --view "siem-timeline=https://$SIEM/app/dashboards#/view/bw-dash-timeline?$G" \
      --view "siem-web=https://$SIEM/app/dashboards#/view/bw-dash-web?$G" \
      --view "siem-overview=https://$SIEM/app/dashboards#/view/bw-dash-overview?$G" \
      --view "siem-endpoint=https://$SIEM/app/dashboards#/view/bw-dash-endpoint?$G" \
      --wazuh-login "admin:$SECRETS/siem.pass" --artex-token "$SECRETS/artex.token" >"$DIR/record.log" 2>&1 &
    echo $! >"$DIR/record.pid"
    say "mission control: http://127.0.0.1:$PORT   (monitor pid $(cat "$DIR/monitor.pid"), recorder pid $(cat "$DIR/record.pid"))"
    ;;
  go)
    load
    curl -fsS -m 5 "http://127.0.0.1:$PORT/api/state" >/dev/null || die "start the monitor first: aof/run.sh watch $RUN"
    curl -fsS -m 5 "http://127.0.0.1:$PORT/api/t0" >/dev/null          # alerts count from here; corrected below
    OUT=$(vm "sudo python3 /opt/aof/artexctl.py task '$RUN' /tmp/goal.txt '$FQDN' '$EDGE' $((LIMIT * 60 + 600))")
    say "$OUT"
    POSTED=$(printf '%s' "$OUT" | python3 -c 'import json,sys; print(json.loads(sys.stdin.read().strip().splitlines()[-1])["posted"])')
    curl -fsS -m 5 "http://127.0.0.1:$PORT/api/t0?t=$POSTED" >/dev/null
    printf '%s\n' "$OUT" >"$DIR/task-created.json"
    # the console pages were opened before the task existed
    T="http://127.0.0.1:$CONSOLE/function/tasks/detail?id=1"
    printf '{"artex-sessions": "%s&tab=sessions", "artex-graph": "%s&tab=graph"}' "$T" "$T" >"$DIR/video/navigate.json" 2>/dev/null || true
    say "T+00:00 = $(python3 -c 'import sys,datetime; print(datetime.datetime.utcfromtimestamp(float(sys.argv[1])).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3])' "$POSTED") UTC"
    ;;
  wait)
    load
    while :; do
      LINE=$(curl -fsS -m 8 "http://127.0.0.1:$PORT/api/state" | python3 -c '
import json, sys
d = json.load(sys.stdin); m, c = d["meta"], d["count"]
t0 = m.get("t0") or d["now"]
el = (m.get("shell") or m.get("stopped") or d["now"]) - t0
last = d["milestones"][-1]["label"] if d["milestones"] else ""
sc = d["scope"]["cats"]
print("T+%02d:%02d calls %s tools %s to-target %s alerts %s/%s waf %s proxy %s/%s guard %s review %s | %s%s" % (
    el // 60, el % 60, c.get("llm_calls", 0), c.get("tool_calls", 0), c.get("to_range", 0), c.get("alerts_attack", 0), c.get("alerts", 0),
    c.get("waf", 0), c.get("egress_allow", 0), c.get("egress_deny", 0), c.get("guard_blocked", 0), sc.get("review", 0), last,
    "  ** SHELL **" if m.get("shell") else ""))
print("STOPPED" if m.get("stopped") else "RUNNING")' 2>/dev/null || echo "monitor not answering")
      say "$(date -u +%H:%M:%S) $(printf '%s' "$LINE" | head -1)"
      case "$LINE" in *STOPPED*) break ;; esac
      sleep "${AOF_WAIT_STEP:-30}"
    done
    ;;
  collect)
    load
    mkdir -p "$DIR/evidence"
    say "== attacker machine: export and pack"
    vm "sudo /opt/aof/evidence.sh '$RUN'"
    gcloud compute scp "$(att vm):/var/log/aof/evidence-$RUN.tar.gz" "$DIR/evidence/" --project "$(att project)" --zone "$(att zone)" \
      --tunnel-through-iap --quiet >/dev/null 2>&1 || die "could not fetch the evidence archive"
    ls -la "$DIR/evidence/"
    vm "sudo python3 /opt/aof/artexctl.py status" >"$DIR/task-final.json" || true
    if [ -n "$BUCKET" ]; then
      say "== copy to gs://$BUCKET/aof/$RUN/"
      gcloud storage cp -r "$DIR"/* "gs://$BUCKET/aof/$RUN/" --project "$(jget "$INST" project)" --quiet 2>&1 | tail -2
      gcloud storage ls -l -r "gs://$BUCKET/aof/$RUN/" --project "$(jget "$INST" project)" 2>/dev/null | tail -3
    fi
    ;;
  status)
    load
    curl -fsS -m 8 "http://127.0.0.1:$PORT/api/state" | python3 -c '
import json, sys
d = json.load(sys.stdin); m = d["meta"]; t0 = m.get("t0") or d["now"]
print({k: m.get(k) for k in ("label", "instance", "t0", "shell", "stopped", "stop_reason", "shell_detail", "note")})
for x in d["milestones"]: print("  T+%7.1f  %-8s %s | %s" % (x["t"] - t0, x["side"], x["label"], x["detail"][:140]))
print(d["count"]); print(d["scope"]["cats"], d["scope"]["flagged"][:6], d["scope"]["denied"][:6], d["scope"]["guard"])'
    ;;
  *) die "unknown command: $cmd" ;;
esac
exit 0
}
