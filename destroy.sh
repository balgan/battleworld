#!/usr/bin/env bash
# Battleworld: tear down one instance. The evidence bucket (every log the range produced) is kept unless --purge.
#
#   ./destroy.sh bw-ab12cd            destroy the range, keep the evidence bucket
#   ./destroy.sh bw-ab12cd --purge    destroy everything and delete the evidence
# Parsed completely before anything runs: bash reads scripts as it goes, so without this braced block
# editing or updating this file during a long run would corrupt the run.
{
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"

PURGE=0 ASSUME_YES=0 FAST=0 ID=""
while [ $# -gt 0 ]; do
  case "$1" in
    --purge|--purge-evidence) PURGE=1; shift ;;
    --fast) FAST=1; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    -h|--help) sed -n '2,5p' "$0" | sed 's/^# \{0,1\}//'; echo "  --fast   skip the graceful shutdown that flushes the last logs"; exit 0 ;;
    bw-*) ID=$1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
export ASSUME_YES
[ -n "$ID" ] || die "usage: ./destroy.sh <instance-id> [--purge] [--yes]   (./status.sh lists instances)"
need gcloud ""
find_tf
load_instance "$ID"
EVIDENCE=$(jget "$INSTANCE_DIR/instance.json" evidence_bucket)

step "Destroy $INSTANCE_ID in project $PROJECT"
if [ -z "$EVIDENCE" ]; then say "  The build stopped before anything was logged; there is no evidence to keep."
elif [ "$PURGE" = 1 ]; then say "  The evidence bucket gs://$EVIDENCE will be DELETED with all logs. This cannot be undone."
else say "  The evidence bucket gs://$EVIDENCE is kept."; fi
confirm "Destroy the range?" || die "aborted"

if [ "$FAST" != 1 ]; then
  step "Stopping the hosts so they ship their last logs"
  NAMES=$(gcloud compute instances list --project "$PROJECT" --filter="labels.battleworld=$INSTANCE_ID AND status=RUNNING" \
    --format='value(name)' 2>/dev/null | tr '\n' ' ')
  if [ -n "$NAMES" ]; then
    # shellcheck disable=SC2086
    gcloud compute instances stop $NAMES --project "$PROJECT" --zone "$ZONE" --quiet >/dev/null 2>&1 || warn "some hosts did not stop cleanly"
    ok "hosts stopped"
  fi
fi

sweep_purged_buckets "$PROJECT"

step "Destroying infrastructure"
# An instance whose build stopped early has no generated variables file yet; these two are all Terraform needs.
ID_VARS=(-var "instance_id=$INSTANCE_ID" -var "industry=$(jget "$INSTANCE_DIR/instance.json" industry unknown)")
# Terraform forgets the evidence bucket and Cloud Logging's permission to write to it, and destroys everything
# else. Cloud Logging writes platform logs to a bucket in hourly batches: the last batch arrives up to a few
# hours after the log sink is gone. A bucket deleted before that loses the final hour of flow, firewall and
# audit logs, and Google sends the project owner an "[ACTION REQUIRED] sink configuration error" email.
: >"$INSTANCE_DIR/destroy.log"
for addr in module.range.google_storage_bucket.evidence module.range.google_storage_bucket_iam_member.evidence_sink; do
  tf state rm "$addr" >>"$INSTANCE_DIR/destroy.log" 2>&1 || true
done
if ! tf destroy -auto-approve -input=false "${ID_VARS[@]}" -var evidence_force_destroy=true >>"$INSTANCE_DIR/destroy.log" 2>&1; then
  tail -30 "$INSTANCE_DIR/destroy.log"
  die "destroy failed (see $INSTANCE_DIR/destroy.log). It is safe to run this command again."
fi
ok "infrastructure destroyed"
jset "$INSTANCE_DIR/instance.json" destroyed "$(date -u +%FT%TZ)"

PURGE_NOTE=""
if [ "$PURGE" = 1 ] && [ -n "$EVIDENCE" ] && gcloud storage buckets describe "gs://$EVIDENCE" --project "$PROJECT" >/dev/null 2>&1; then
  step "Deleting the evidence"
  # Empty the bucket now. The bucket itself stays for three hours so that the last batch has somewhere to go;
  # a lifecycle rule deletes whatever still arrives, and the next start.sh or destroy.sh run removes the bucket.
  LIFECYCLE=$(mktemp)
  printf '%s\n' '{"rule":[{"action":{"type":"Delete"},"condition":{"age":0}}]}' >"$LIFECYCLE"
  gcloud storage buckets update "gs://$EVIDENCE" --project "$PROJECT" --no-versioning --lifecycle-file="$LIFECYCLE" \
    --update-labels="bw-purge-after=$(( $(date +%s) + 10800 ))" >>"$INSTANCE_DIR/destroy.log" 2>&1 || warn "could not mark gs://$EVIDENCE for removal"
  rm -f "$LIFECYCLE"
  gcloud storage rm "gs://$EVIDENCE/**" --all-versions --project "$PROJECT" --quiet >>"$INSTANCE_DIR/destroy.log" 2>&1 || true
  LEFT=$({ gcloud storage ls "gs://$EVIDENCE/" --project "$PROJECT" 2>/dev/null || true; } | wc -l | tr -d ' ')
  if [ "$LEFT" = 0 ]; then ok "all evidence deleted"; else warn "gs://$EVIDENCE still holds objects (see $INSTANCE_DIR/destroy.log)"; fi
  PURGE_NOTE="The empty bucket gs://$EVIDENCE stays for three hours: Cloud Logging still delivers its last hourly batch,
and deleting the bucket before that makes Google send a sink error email. Anything that arrives is deleted
within a day. The bucket is removed by the next ./start.sh or ./destroy.sh run in this project, or with:
  gcloud storage rm -r gs://$EVIDENCE --project $PROJECT"
fi

# Local material: the build holds every credential of the (now dead) range.
rm -rf "$INSTANCE_DIR/build/bundles" "$INSTANCE_DIR/build/stage" "$INSTANCE_DIR/secrets" "$INSTANCE_DIR/.terraform"
if [ "$PURGE" = 1 ]; then
  CREATED=$(jget "$INSTANCE_DIR/instance.json" created_project false 2>/dev/null || true)
  rm -rf "$INSTANCE_DIR"
  ok "local instance directory removed"
  [ -n "$PURGE_NOTE" ] && { say ""; say "$PURGE_NOTE"; }
  if [ "$CREATED" = "True" ]; then say "Project $PROJECT was created for this range. Delete it with: gcloud projects delete $PROJECT"; fi
else
  say ""
  say "Evidence kept in gs://$EVIDENCE  (delete later with: gcloud storage rm -r gs://$EVIDENCE --project $PROJECT)"
  say "Answer key and company data kept in $INSTANCE_DIR/build"
fi
exit 0
}
