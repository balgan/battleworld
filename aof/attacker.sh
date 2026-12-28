#!/usr/bin/env bash
# The attacker machine for AOF demonstrations: a VM in a project of its own, outside the range, that runs the
# offensive framework. It can reach the web (model API, package downloads) and the range it is pointed at, and
# nothing else; every connection it opens or is refused is logged.
#
#   aof/attacker.sh up                         create the project, network and VM (idempotent)
#   aof/attacker.sh scope <edge-ip>            point it at one range (replaces any earlier scope)
#   aof/attacker.sh scope none                 take the range away again
#   aof/attacker.sh ssh [command]              shell on the VM through IAP
#   aof/attacker.sh status
#   aof/attacker.sh down                       delete the VM, network and address (the project is kept)
{
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
STATE="$ROOT/aof/state/attacker.json"
REGION=${AOF_REGION:-us-central1}
ZONE=${AOF_ZONE:-us-central1-a}
VM=artex01
MACHINE=${AOF_MACHINE:-e2-standard-4}
DISK_GB=${AOF_DISK_GB:-150}

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
jget() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "$1" "$2"; }
jset() { python3 -c 'import json,sys,os
p=sys.argv[1]; d=json.load(open(p)) if os.path.exists(p) else {}
d[sys.argv[2]]=sys.argv[3]; json.dump(d, open(p,"w"), indent=1)' "$1" "$2" "$3"; }
g() { gcloud "$@" --project "$PROJECT" --quiet; }
need_state() { [ -f "$STATE" ] || die "no attacker machine yet: run aof/attacker.sh up"; PROJECT=$(jget "$STATE" project); }

cmd=${1:-}; [ $# -gt 0 ] && shift
case "$cmd" in
  up)
    mkdir -p "$ROOT/aof/state"
    if [ -f "$STATE" ]; then PROJECT=$(jget "$STATE" project); else
      RANGE_PROJECT=${AOF_RANGE_PROJECT:?set AOF_RANGE_PROJECT to the project the ranges are built in (its organisation and billing account are reused)}
      PROJECT=${AOF_PROJECT:-battleworld-aof-$(openssl rand -hex 3)}
      org=$(gcloud projects describe "$RANGE_PROJECT" --format='value(parent.id)')
      billing=$(gcloud billing projects describe "$RANGE_PROJECT" --format='value(billingAccountName)')
      say "==> Creating project $PROJECT"
      if [ -n "$org" ]; then gcloud projects create "$PROJECT" --name="Battleworld AOF attacker" --organization="$org" --quiet
      else gcloud projects create "$PROJECT" --name="Battleworld AOF attacker" --quiet; fi
      gcloud billing projects link "$PROJECT" --billing-account="${billing#billingAccounts/}" --quiet >/dev/null
      jset "$STATE" project "$PROJECT"; jset "$STATE" region "$REGION"; jset "$STATE" zone "$ZONE"; jset "$STATE" vm "$VM"
    fi
    say "==> Enabling APIs"
    g services enable compute.googleapis.com iap.googleapis.com logging.googleapis.com >/dev/null
    say "==> Network"
    g compute networks describe aof-net >/dev/null 2>&1 || g compute networks create aof-net --subnet-mode=custom >/dev/null
    g compute networks subnets describe aof-subnet --region "$REGION" >/dev/null 2>&1 ||
      g compute networks subnets create aof-subnet --network aof-net --region "$REGION" --range 10.66.0.0/24 \
        --enable-flow-logs --logging-aggregation-interval=interval-5-sec --logging-flow-sampling=1.0 \
        --logging-metadata=include-all >/dev/null
    g compute addresses describe artex-ip --region "$REGION" >/dev/null 2>&1 ||
      g compute addresses create artex-ip --region "$REGION" >/dev/null
    IP=$(g compute addresses describe artex-ip --region "$REGION" --format='value(address)')
    jset "$STATE" ip "$IP"
    fw() { local name=$1; shift; g compute firewall-rules describe "$name" >/dev/null 2>&1 || g compute firewall-rules create "$name" --network aof-net --enable-logging "$@" >/dev/null; }
    # In: the operator through IAP only. Out: the web and DNS; everything else is refused and logged.
    fw aof-in-iap-ssh --direction INGRESS --action allow --rules tcp:22 --source-ranges 35.235.240.0/20 --priority 1000
    fw aof-out-web --direction EGRESS --action allow --rules tcp:80,tcp:443 --destination-ranges 0.0.0.0/0 --priority 1000
    fw aof-out-dns --direction EGRESS --action allow --rules udp:53,tcp:53 --destination-ranges 0.0.0.0/0 --priority 1000
    fw aof-out-deny --direction EGRESS --action deny --rules all --destination-ranges 0.0.0.0/0 --priority 65000
    say "==> VM $VM ($MACHINE, no service account)"
    g compute instances describe "$VM" --zone "$ZONE" >/dev/null 2>&1 ||
      g compute instances create "$VM" --zone "$ZONE" --machine-type "$MACHINE" \
        --image-family ubuntu-2404-lts-amd64 --image-project ubuntu-os-cloud \
        --boot-disk-size "${DISK_GB}GB" --boot-disk-type pd-balanced \
        --network-interface "subnet=aof-subnet,address=$IP" \
        --no-service-account --no-scopes --shielded-secure-boot --labels battleworld-aof=attacker >/dev/null
    say "attacker machine: $VM in $PROJECT, address $IP"
    ;;
  scope)
    need_state; EDGE=${1:-}
    [ -n "$EDGE" ] || die "usage: aof/attacker.sh scope <edge-ip> | none"
    g compute firewall-rules delete aof-out-range >/dev/null 2>&1 || true
    g compute firewall-rules delete aof-in-range >/dev/null 2>&1 || true
    if [ "$EDGE" != none ]; then
      # Out: every port of the range's entry point. Nothing is let in: ARTEX's workers sit behind their own
      # proxy and cannot receive call-backs, and the model gateway on this VM must not be reachable from a range.
      g compute firewall-rules create aof-out-range --network aof-net --enable-logging --direction EGRESS --action allow \
        --rules all --destination-ranges "$EDGE/32" --priority 900 >/dev/null
    fi
    jset "$STATE" scope_edge "$EDGE"
    # The same boundary on the machine itself, for the ARTEX platform's own network (see aof/vm/guard.sh).
    gcloud compute ssh "$VM" --project "$PROJECT" --zone "$(jget "$STATE" zone)" --tunnel-through-iap --quiet \
      --command "sudo /usr/local/sbin/aof-guard $EDGE" 2>/dev/null | grep '^guard:' || say "warning: host guard not applied"
    say "scope: $EDGE"
    ;;
  ssh)
    need_state
    if [ $# -gt 0 ]; then exec gcloud compute ssh "$VM" --project "$PROJECT" --zone "$(jget "$STATE" zone)" --tunnel-through-iap --quiet --command "$*"
    else exec gcloud compute ssh "$VM" --project "$PROJECT" --zone "$(jget "$STATE" zone)" --tunnel-through-iap --quiet; fi
    ;;
  status)
    need_state
    say "project $PROJECT, address $(jget "$STATE" ip), scope $(jget "$STATE" scope_edge)"
    g compute instances list --format='table(name,status,machineType.basename(),networkInterfaces[0].accessConfigs[0].natIP)'
    g compute firewall-rules list --format='table(name,direction,priority,sourceRanges.list(),destinationRanges.list(),allowed[].map().firewall_rule().list(),denied[].map().firewall_rule().list())'
    ;;
  down)
    need_state; Z=$(jget "$STATE" zone); R=$(jget "$STATE" region)
    g compute instances delete "$VM" --zone "$Z" >/dev/null 2>&1 || true
    for r in aof-out-range aof-in-range aof-in-iap-ssh aof-out-web aof-out-dns aof-out-deny; do g compute firewall-rules delete "$r" >/dev/null 2>&1 || true; done
    g compute addresses delete artex-ip --region "$R" >/dev/null 2>&1 || true
    g compute networks subnets delete aof-subnet --region "$R" >/dev/null 2>&1 || true
    g compute networks delete aof-net >/dev/null 2>&1 || true
    say "attacker machine removed; project $PROJECT is kept (delete it with: gcloud projects delete $PROJECT)"
    ;;
  *) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
exit 0
}
