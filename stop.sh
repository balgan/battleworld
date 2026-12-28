#!/usr/bin/env bash
# Battleworld: stop every host of one instance without destroying anything.
#
#   ./stop.sh bw-ab12cd       shut down all virtual machines of the instance
#   ./start.sh bw-ab12cd      start them again
#   ./destroy.sh bw-ab12cd    remove the instance for good
#
# Disks, addresses, the network and the evidence bucket are kept, so the range comes back exactly as it was:
# same public address, same names, same users, same logs.
# Parsed completely before anything runs: bash reads scripts as it goes, so without this braced block
# editing or updating this file during a long run would corrupt the run.
{
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"

ID=""
while [ $# -gt 0 ]; do
  case "$1" in
    --yes|-y) shift ;;   # accepted so that all three scripts take the same arguments; stopping asks nothing
    -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    bw-*) ID=$1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -n "$ID" ] || die "usage: ./stop.sh <instance-id>   (./status.sh lists instances)"
need gcloud ""
load_instance "$ID"
DESTROYED=$(jget "$INSTANCE_DIR/instance.json" destroyed)
[ -z "$DESTROYED" ] || die "$INSTANCE_ID was destroyed at $DESTROYED; there is nothing to stop"

vms() {
  gcloud compute instances list --project "$PROJECT" --filter="labels.battleworld=$INSTANCE_ID" --format='value(name,status)'
}
# names_in <list> <status>... -> names of the VMs in one of these states, space separated
names_in() {
  local list=$1
  shift
  printf '%s\n' "$list" | awk -v want=" $* " '$1 != "" && index(want, " " $2 " ") { printf "%s ", $1 }'
}

step "Stop $INSTANCE_ID in project $PROJECT"
LIST=$(vms) || die "could not list the virtual machines of $INSTANCE_ID (is gcloud logged in? gcloud auth login)"
[ -n "$LIST" ] || die "$INSTANCE_ID has no virtual machines in $PROJECT"
UP=$(names_in "$LIST" RUNNING PROVISIONING STAGING REPAIRING)
if [ -z "$UP" ]; then
  ok "every host is already stopped"
else
  if [ "$(jget "$INSTANCE_DIR/instance.json" sealed)" != "True" ]; then
    warn "this range had not finished building. Hosts carry on where they stopped after ./start.sh $INSTANCE_ID"
  fi
  # The domain controller, the sensor and the SIEM go last: the other hosts log off from the domain, and their
  # last events and packets are still collected.
  FIRST="" LAST=""
  for n in $UP; do
    case "$n" in
      "$INSTANCE_ID-dc01"|"$INSTANCE_ID-siem01"|"$INSTANCE_ID-sensor01") LAST="$LAST $n" ;;
      *) FIRST="$FIRST $n" ;;
    esac
  done
  for group in "$FIRST" "$LAST"; do
    [ -n "${group// /}" ] || continue
    say "  stopping$group"
    # Every host uploads its remaining logs to the evidence bucket while it shuts down.
    # shellcheck disable=SC2086
    gcloud compute instances stop $group --project "$PROJECT" --zone "$ZONE" --quiet >/dev/null 2>&1 || true
  done
  # A Windows host that is slow to shut down can outlast the gcloud call: wait for the real state.
  for _ in $(seq 1 30); do
    LIST=$(vms) || LIST=""
    [ -n "$LIST" ] && [ -z "$(names_in "$LIST" RUNNING PROVISIONING STAGING REPAIRING STOPPING SUSPENDING)" ] && break
    sleep 10
  done
  STILL=$(names_in "$LIST" RUNNING PROVISIONING STAGING REPAIRING STOPPING SUSPENDING)
  [ -n "$LIST" ] && [ -z "$STILL" ] || die "not stopped: ${STILL:-unknown (could not list the virtual machines)}. It is safe to run this command again."
  ok "$(printf '%s\n' "$LIST" | grep -c .) hosts stopped"
fi
jset "$INSTANCE_DIR/instance.json" stopped "$(date -u +%FT%TZ)"

say ""
say "Kept: every disk, the public addresses, the network and the evidence bucket gs://$(jget "$INSTANCE_DIR/instance.json" evidence_bucket)."
say "A stopped range still costs a little: disk storage, the two reserved addresses, the packet mirroring load"
say "balancer and the bucket. Roughly USD 3 a day at size full, against about USD 2 an hour while it runs."
say ""
say "Start it again:   ./start.sh $INSTANCE_ID"
say "Remove it:        ./destroy.sh $INSTANCE_ID"
exit 0
}
