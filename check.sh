#!/usr/bin/env bash
# Battleworld: verify a running instance from the outside. Run it from an address that start.sh allowed.
#
#   ./check.sh bw-ab12cd          entry points, WAF behaviour, SIEM dashboard, evidence from every host
#   ./check.sh bw-ab12cd --deep   also asks the SIEM (over IAP SSH) which agents are connected
#
# Exit status 0 when every check passes, 1 otherwise. Nothing is changed on the range; the WAF probes are
# three harmless requests that will show up in the logs as blocked or detected attacks.
# Parsed completely before anything runs: bash reads scripts as it goes, so without this braced block
# editing or updating this file during a long run would corrupt the run.
{
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"

DEEP=0 ID=""
while [ $# -gt 0 ]; do
  case "$1" in
    --deep) DEEP=1; shift ;;
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    bw-*) ID=$1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -n "$ID" ] || die "usage: ./check.sh <instance-id> [--deep]"
need gcloud ""
need curl ""
load_instance "$ID"
CO="$INSTANCE_DIR/build/company.json"
[ -f "$CO" ] || die "no generated company in $INSTANCE_DIR/build"
WAF=$(jget "$INSTANCE_DIR/instance.json" waf)
EDGE_IP=$(jget "$INSTANCE_DIR/instance.json" edge_ip)
SIEM_IP=$(jget "$INSTANCE_DIR/instance.json" siem_ip)
EVIDENCE=$(jget "$INSTANCE_DIR/instance.json" evidence_bucket)

PASS=0 FAIL=0
good() { PASS=$((PASS + 1)); printf '%s  ok%s    %s\n' "$GREEN" "$RESET" "$*"; }
bad() { FAIL=$((FAIL + 1)); printf '%s  FAIL%s  %s\n' "$RED" "$RESET" "$*"; }
has_host() { case " $HOSTS " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }

# Every public name is pinned to the edge address, so the check also works before DNS has propagated.
RESOLVE=()
for h in $(python3 -c 'import json, sys, urllib.parse
print(" ".join(sorted({urllib.parse.urlsplit(u).hostname for u in json.load(open(sys.argv[1]))["company"]["urls"].values()})))' "$CO"); do
  RESOLVE+=(--resolve "$h:443:$EDGE_IP" --resolve "$h:80:$EDGE_IP")
done

# code <url> [curl args...] -> HTTP status, 000 when there is no answer.
code() {
  local url=$1
  shift
  curl -ksS -o /dev/null -m 20 -w '%{http_code}' "${RESOLVE[@]}" "$@" "$url" 2>/dev/null || true
}

# ---------------------------------------------------------------------------------------------- hosts
step "Hosts"
STATUSES=$(host_statuses "$INSTANCE_ID" "$PROJECT" "$ZONE" "$HOSTS")
if ! printf '%s\n' "$STATUSES" | grep -qv '=stopped$'; then
  die "$INSTANCE_ID is stopped. Start it with: ./start.sh $INSTANCE_ID"
fi
NOT_READY=$(printf '%s\n' "$STATUSES" | grep -v '=ready$' | tr '\n' ' ' || true)
if [ -z "$NOT_READY" ]; then good "all $(printf '%s\n' "$STATUSES" | grep -c .) hosts report ready"
else bad "not ready: $NOT_READY"; fi
WARNINGS=$(host_warnings "$INSTANCE_ID" "$PROJECT" "$ZONE" "$HOSTS")
if [ -n "$WARNINGS" ]; then
  warn "provisioning warnings:"
  printf '%s\n' "$WARNINGS" | sed 's/^/    /'
fi

# ---------------------------------------------------------------------------------------------- entry points
step "Entry points (through the edge proxy at $EDGE_IP)"
APEX=$(jget "$CO" company.urls.apex)
WWW=$(jget "$CO" company.urls.www)
PORTAL=$(jget "$CO" company.urls.portal)
c=$(code "$WWW/")
[ "$c" = 200 ] && good "website $WWW ($c)" || bad "website $WWW answered $c"
c=$(code "$APEX/" -L)
[ "$c" = 200 ] && good "apex $APEX ($c after redirects)" || bad "apex $APEX answered $c"
c=$(code "$PORTAL/login")
[ "$c" = 200 ] && good "customer portal $PORTAL/login ($c)" || bad "customer portal answered $c"
if has_host mail01; then
  MAIL=$(jget "$CO" company.urls.mail)
  c=$(code "$MAIL/" -L)
  [ "$c" = 200 ] && good "webmail $MAIL ($c)" || bad "webmail $MAIL answered $c"
fi
if has_host dev01; then
  GIT=$(jget "$CO" company.urls.git)
  c=$(code "$GIT/" -L)
  [ "$c" = 200 ] && good "git $GIT ($c)" || bad "git $GIT answered $c"
fi

# ---------------------------------------------------------------------------------------------- WAF
step "WAF (configured: $WAF)"
blocked=0 total=0
for probe in "/?id=1%27%20OR%20%271%27=%271%27--%20" "/?q=%3Cscript%3Ealert(document.cookie)%3C/script%3E" "/?page=../../../../etc/passwd"; do
  total=$((total + 1))
  [ "$(code "$WWW$probe")" = 403 ] && blocked=$((blocked + 1))
done
case "$WAF" in
  block) [ "$blocked" = "$total" ] && good "all $total attack probes were blocked (403)" || bad "only $blocked of $total attack probes were blocked" ;;
  *) [ "$blocked" = 0 ] && good "none of the $total attack probes was blocked, as expected with --waf $WAF" || bad "$blocked of $total probes were blocked although the WAF is in $WAF mode" ;;
esac

# ---------------------------------------------------------------------------------------------- SIEM
step "SIEM"
c=$(curl -ksS -o /dev/null -m 20 -w '%{http_code}' -L "https://$SIEM_IP/" 2>/dev/null || true)
case "$c" in 200|302|401) good "dashboard answers on https://$SIEM_IP ($c)" ;; *) bad "dashboard on https://$SIEM_IP answered ${c:-nothing}" ;; esac
if [ "$DEEP" = 1 ]; then
  OUT=$(gcloud compute ssh "$INSTANCE_ID-siem01" --project "$PROJECT" --zone "$ZONE" --tunnel-through-iap \
        --command 'sudo BW_SIEM_HOME=/opt/battleworld/siem /usr/local/sbin/bw-siem status 2>&1' 2>/dev/null || true)
  if [ -n "$OUT" ]; then
    printf '%s\n' "$OUT" | sed 's/^/    /'
    missing=""
    for h in $HOSTS; do
      [ "$h" = siem01 ] && continue
      printf '%s\n' "$OUT" | grep -qiE "agent +[0-9]+ +$h +active" || missing="$missing $h"
    done
    [ -z "$missing" ] && good "every host has an active agent" || bad "no active agent for:$missing"
  else
    bad "could not query the SIEM over IAP SSH"
  fi
fi

# ---------------------------------------------------------------------------------------------- evidence
step "Evidence bucket gs://$EVIDENCE"
LISTING=$(gcloud storage ls "gs://$EVIDENCE/hosts/" --project "$PROJECT" 2>/dev/null || true)
missing=""
for h in $HOSTS; do
  printf '%s\n' "$LISTING" | grep -q "/hosts/$h/$" || missing="$missing $h"
done
[ -z "$missing" ] && good "every host has shipped logs" || bad "nothing in the bucket yet from:$missing"
if gcloud storage ls "gs://$EVIDENCE/meta/ANSWER-KEY.md" --project "$PROJECT" >/dev/null 2>&1; then good "run record (meta/) is stored"
else bad "run record (meta/) is missing; ./start.sh --resume $INSTANCE_ID stores it"; fi
PLATFORM=$(gcloud storage ls "gs://$EVIDENCE/" --project "$PROJECT" 2>/dev/null | grep -c 'googleapis.com' || true)
if [ "${PLATFORM:-0}" -gt 0 ]; then good "platform logs are arriving ($PLATFORM log streams)"
else warn "no platform logs yet: Cloud Logging writes them in hourly batches, check again later"; fi

say ""
if [ "$FAIL" = 0 ]; then say "${GREEN}${BOLD}$PASS checks passed.${RESET}"; exit 0; fi
say "${RED}${BOLD}$FAIL of $((PASS + FAIL)) checks failed.${RESET}"
exit 1
exit $?
}
