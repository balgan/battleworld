#!/bin/bash
# Entry point of a Linux provisioning bundle. Steps are idempotent and resumable across reboots.
set -uo pipefail
cd "$(dirname "$0")"
. ./common/lib.sh

run_step base ./common/base.sh || exit 1
run_step role ./role/install.sh || exit 1
# Optional add-ons shipped with this host's bundle; a failing add-on does not fail the host.
for extra in ./extras/*/install.sh; do
  [ -f "$extra" ] || continue
  run_step "extra-$(basename "$(dirname "$extra")")" "$extra" || true
done
run_step telemetry ./common/telemetry.sh || exit 1
run_step cleanup ./common/cleanup.sh || exit 1
log "provisioning complete for $BW_HOST"
