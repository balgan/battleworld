#!/usr/bin/env bash
# Battleworld: list instances, or show the state of one.
#
#   ./status.sh               every instance created from this checkout (running, stopped or destroyed)
#   ./status.sh bw-ab12cd     per-host provisioning status, entry points and operator access
# Parsed completely before anything runs: bash reads scripts as it goes, so without this braced block
# editing or updating this file during a long run would corrupt the run.
{
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"

if [ $# -eq 0 ]; then
  found=0
  for f in "$ROOT"/instances/bw-*/instance.json; do
    [ -f "$f" ] || continue
    found=1
    printf '%-11s %-24s %-9s %-7s %-28s %s\n' "$(jget "$f" instance_id)" "$(jget "$f" industry)" "$(jget "$f" size)" \
      "waf=$(jget "$f" waf)" "$(jget "$f" project)" \
      "$( if [ -n "$(jget "$f" destroyed)" ]; then echo "destroyed $(jget "$f" destroyed)"
          elif [ -n "$(jget "$f" stopped)" ]; then echo "stopped $(jget "$f" stopped)  (./start.sh $(jget "$f" instance_id))"
          else echo "https://$(jget "$f" fqdn)"; fi )"
  done
  [ "$found" = 1 ] || say "No instances yet. Create one with ./start.sh --industry <slug>"
  exit 0
fi

need gcloud ""
load_instance "$1"
if [ -n "$(jget "$INSTANCE_DIR/instance.json" destroyed)" ]; then
  say "$INSTANCE_ID was destroyed at $(jget "$INSTANCE_DIR/instance.json" destroyed)."
  say "Evidence bucket: gs://$(jget "$INSTANCE_DIR/instance.json" evidence_bucket)"
  exit 0
fi
step "$INSTANCE_ID: $(jget "$INSTANCE_DIR/instance.json" company) in $PROJECT ($ZONE)"
STATUSES=$(host_statuses "$INSTANCE_ID" "$PROJECT" "$ZONE" "$HOSTS")
printf '%s\n' "$STATUSES" | while IFS='=' read -r h s; do printf '  %-9s %s\n' "$h" "$s"; done
if printf '%s\n' "$STATUSES" | grep -q '=stopped$'; then
  say ""
  say "Stopped hosts are started again with: ./start.sh $INSTANCE_ID"
fi
warnings=$(host_warnings "$INSTANCE_ID" "$PROJECT" "$ZONE" "$HOSTS")
if [ -n "$warnings" ]; then
  say ""
  warn "provisioning warnings:"
  printf '%s\n' "$warnings" | sed 's/^/  /'
fi
say ""
if [ -f "$INSTANCE_DIR/SUMMARY.md" ]; then cat "$INSTANCE_DIR/SUMMARY.md"; fi
exit 0
}
