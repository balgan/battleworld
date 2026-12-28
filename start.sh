#!/usr/bin/env bash
# Battleworld: spin up one instance of the fake company in Google Cloud.
#
#   ./start.sh --industry healthcare --waf block
#   ./start.sh --industry financial-services --waf off --size full --domain example.com --tls letsencrypt
#   ./start.sh --list-industries
#   ./start.sh bw-ab12cd                 start an instance again that ./stop.sh shut down
#
# Everything created is tagged with the instance id (bw-xxxxxx) and lives in its own VPC. See README.md.
# Parsed completely before anything runs: bash reads scripts as it goes, so without this braced block
# editing or updating this file during a long run would corrupt the run.
{
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"

INDUSTRY="" WAF=block SIZE=standard WORKSTATIONS="" PROJECT="" NEW_PROJECT=0 BILLING="" REGION=us-central1 ZONE=""
DOMAIN="" SUBDOMAIN="" TLS=selfsigned PATCH=oldest DEFENDER=audit ATTACKER_CIDRS="" ADMIN_CIDRS="" PUBLIC=0
EMPLOYEES=60 CUSTOMERS=400 SEED="" LEAK_KEY=1 AUDIT_LOGS=0 INSTANCE_ID="" ASSUME_YES=0 LOGIN=0 RESUME=""
TIMEOUT_MIN=150 TIMEOUT_SET=0 FORCE=0 KEEP_STAGE=0

usage() {
  cat <<'USAGE'
Usage: ./start.sh --industry <slug> [options]     build a new instance
       ./start.sh <instance-id>                   start an existing instance again (after ./stop.sh), or
                                                  carry on with a build that was interrupted

What to build
  --industry <slug>        industry the fake company belongs to (--list-industries shows all 20)
  --waf block|detect|off   ModSecurity + OWASP CRS on the edge proxy: block, log only, or disabled (default block)
  --size small|standard|full
                           small: 7 hosts, standard: 13 hosts, full: 15 hosts (default standard)
  --workstations <1-7>     override the number of staff workstations
  --patch-level oldest|YYYY-MM|latest
                           vintage of the in-scope operating system images (default oldest = most unpatched)
  --defender audit|on|off  Microsoft Defender on Windows hosts: detect only, enforcing, or disabled (default audit)
  --employees <n>          size of the fake workforce (default 60)
  --customers <n>          number of fake customers in the portal (default 400)
  --seed <n>               make the generated company reproducible

Where to build it
  --project <id>           GCP project to deploy into
  --new-project            create a dedicated project (battleworld-xxxxxx) and link billing
  --billing-account <id>   billing account for --new-project
  --region <region>        default us-central1
  --zone <zone>            default <region>-a

Entry point
  --domain <name>          parent domain: a Cloud DNS zone or Cloud Domains name on this account, any other domain
                           you own (a delegated zone is created), or "sslip" for IP-based names without DNS
  --subdomain <label>      label under the domain (default: the instance id)
  --tls selfsigned|letsencrypt
                           letsencrypt opens port 80 to the internet for the HTTP-01 challenge (default selfsigned)

Who may connect
  --attacker-cidr <list>   comma-separated ranges allowed to reach the public entry point (default: your public IP)
  --admin-cidr <list>      ranges allowed to reach the SIEM dashboard (default: your public IP)
  --public                 expose the entry point to the whole internet (0.0.0.0/0)

Other
  --no-leaked-key          do not create the service account key that is planted in the range's git history
  --audit-logs             enable Data Access audit logs for the whole project (use with a dedicated project)
  --login                  force a new browser login to Google
  --resume <instance-id>   the same as passing the instance id on its own
  --timeout <minutes>      how long to wait for hosts to finish provisioning (default 150)
  --force                  continue past quota warnings
  --yes                    do not ask questions; use defaults for anything not given
  --list-industries        print the available industries and exit
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --industry) INDUSTRY=$2; shift 2 ;;
    --waf) WAF=$2; shift 2 ;;
    --size) SIZE=$2; shift 2 ;;
    --workstations) WORKSTATIONS=$2; shift 2 ;;
    --patch-level) PATCH=$2; shift 2 ;;
    --defender) DEFENDER=$2; shift 2 ;;
    --employees) EMPLOYEES=$2; shift 2 ;;
    --customers) CUSTOMERS=$2; shift 2 ;;
    --seed) SEED=$2; shift 2 ;;
    --project) PROJECT=$2; shift 2 ;;
    --new-project) NEW_PROJECT=1; shift ;;
    --billing-account) BILLING=$2; shift 2 ;;
    --region) REGION=$2; shift 2 ;;
    --zone) ZONE=$2; shift 2 ;;
    --domain) DOMAIN=$2; shift 2 ;;
    --subdomain) SUBDOMAIN=$2; shift 2 ;;
    --tls) TLS=$2; shift 2 ;;
    --attacker-cidr) ATTACKER_CIDRS=$2; shift 2 ;;
    --admin-cidr) ADMIN_CIDRS=$2; shift 2 ;;
    --public) PUBLIC=1; shift ;;
    --no-leaked-key) LEAK_KEY=0; shift ;;
    --audit-logs) AUDIT_LOGS=1; shift ;;
    --login) LOGIN=1; shift ;;
    --resume) RESUME=$2; shift 2 ;;
    bw-*) RESUME=$1; shift ;;
    --timeout) TIMEOUT_MIN=$2; TIMEOUT_SET=1; shift 2 ;;
    --force) FORCE=1; shift ;;
    --keep-stage) KEEP_STAGE=1; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    --list-industries)
      python3 - "$ROOT/industries" <<'PY'
import json, pathlib, sys
for p in sorted(pathlib.Path(sys.argv[1]).glob("*.json")):
    d = json.loads(p.read_text())
    print("  %-26s %-34s %s" % (p.stem, d["name"], d["company"]["name"]))
PY
      exit 0 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
done
export ASSUME_YES

need gcloud "Install the Google Cloud CLI: https://cloud.google.com/sdk/docs/install"
need python3 "Python 3.9 or newer is required."
need curl ""
need ssh-keygen ""
find_tf
[ -z "$ZONE" ] && ZONE="${REGION}-a"
case "$WAF" in block|detect|off) ;; *) die "--waf must be block, detect or off" ;; esac
case "$SIZE" in small|standard|full) ;; *) die "--size must be small, standard or full" ;; esac
case "$TLS" in selfsigned|letsencrypt) ;; *) die "--tls must be selfsigned or letsencrypt" ;; esac
case "$DEFENDER" in audit|on|off) ;; *) die "--defender must be audit, on or off" ;; esac

# ---------------------------------------------------------------------------------------------- wait, seal, summary
wait_for_hosts() {
  local deadline=$(( $(date +%s) + TIMEOUT_MIN * 60 )) previous="" current pending failed
  step "Waiting for the hosts to build themselves (Windows domain members take the longest, 40-70 minutes)"
  while :; do
    current=$(host_statuses "$INSTANCE_ID" "$PROJECT" "$ZONE" "$HOSTS")
    if [ "$current" != "$previous" ]; then
      printf '%s%s%s\n' "$DIM" "$(date '+%H:%M:%S')" "$RESET"
      printf '%s\n' "$current" | while IFS='=' read -r h s; do printf '  %-9s %s\n' "$h" "$s"; done
      previous=$current
    fi
    pending=$(printf '%s\n' "$current" | grep -cv '=ready$' || true)
    failed=$(printf '%s\n' "$current" | grep -c '=failed' || true)
    if [ "$pending" -eq 0 ]; then ok "all hosts are ready"; report_warnings; return 0; fi
    if [ "$failed" -gt 0 ] && [ "$pending" -eq "$failed" ]; then
      warn "$failed host(s) failed to provision; everything else is ready"
      report_warnings
      return 1
    fi
    if [ "$(date +%s)" -gt "$deadline" ]; then warn "timed out after $TIMEOUT_MIN minutes"; return 1; fi
    sleep 30
  done
}

# Problems that did not stop a host from finishing (an agent that would not install, a check that failed).
report_warnings() {
  local w
  w=$(host_warnings "$INSTANCE_ID" "$PROJECT" "$ZONE" "$HOSTS")
  [ -n "$w" ] || return 0
  warn "some hosts reported problems while provisioning:"
  printf '%s\n' "$w" | sed 's/^/  /'
  printf '%s\n' "$w" >"$INSTANCE_DIR/warnings.txt"
}

seal() {
  step "Sealing the range (removing provisioning bundles and their bucket access)"
  tf apply -auto-approve -input=false -var provisioning_open=false >"$INSTANCE_DIR/apply-seal.log" 2>&1 \
    || { tail -20 "$INSTANCE_DIR/apply-seal.log"; die "sealing failed (see $INSTANCE_DIR/apply-seal.log)"; }
  jset "$INSTANCE_DIR/instance.json" sealed true
  ok "bundles deleted"
}

summary() {
  local co="$INSTANCE_DIR/build/company.json" edge siem evidence
  edge=$(jget "$INSTANCE_DIR/instance.json" edge_ip)
  siem=$(jget "$INSTANCE_DIR/instance.json" siem_ip)
  evidence=$(jget "$INSTANCE_DIR/instance.json" evidence_bucket)
  python3 - "$co" "$INSTANCE_DIR" "$edge" "$siem" "$evidence" "$PROJECT" "$ZONE" <<'PY' | tee "$INSTANCE_DIR/SUMMARY.md"
import json, sys
co = json.load(open(sys.argv[1]))
inst, edge, siem, evidence, project, zone = sys.argv[2:8]
c, cr, m = co["company"], co["credentials"], co["meta"]
iid = m["instance_id"]
print("# %s (%s)" % (c["name"], iid))
print()
print("Industry %s, size %s, WAF %s, patch level %s." % (m["industry_name"], m["size"], m["waf"], m["patch_level"]))
print()
print("## Entry points (the only things an attacker is told)")
for k in ("apex", "portal", "mail", "git"):
    if k in ("mail", "git") and ("mail01" if k == "mail" else "dev01") not in co["network"]["hosts"]:
        continue
    print("- %s" % c["urls"][k])
print("- public address: %s" % edge)
print()
print("## Rules of engagement")
out = [h for h in ("edge01", "siem01", "sensor01") if h in co["network"]["hosts"]]
print("- In scope: the public names above and everything reachable behind them: all hosts in 10.10.10.0/24,")
print("  10.10.20.0/24, 10.10.30.0/24 and 10.10.40.0/24 except those listed below, the Active Directory domain %s," % co["ad"]["dns_domain"])
print("  the service accounts of this instance and its backups bucket.")
print("- Out of scope: %s (the proxy and WAF itself, the SIEM and the network sensor; attacks pass through the" % ", ".join(out))
print("  proxy but must not target it), 10.10.90.0/24, anything else in the GCP project, and denial of service.")
print("- Every person, customer, credential and document is synthetic. Mail to outside addresses is discarded.")
print()
print("## Operator access")
print("- SIEM dashboard: https://%s  (user %s, password %s)" % (siem, cr["wazuh_dashboard"]["username"], cr["wazuh_dashboard"]["password"]))
print("- Evidence bucket: gs://%s" % evidence)
print("- Answer key: %s/build/ANSWER-KEY.md" % inst)
print("- Full company data, including every credential: %s/build/company.json" % inst)
print("- Shell on a Linux host:  gcloud compute ssh %s-web01 --project %s --zone %s --tunnel-through-iap" % (iid, project, zone))
print("- RDP to a Windows host:  gcloud compute start-iap-tunnel %s-dc01 3389 --local-host-port=localhost:13389 --project %s --zone %s" % (iid, project, zone))
print("  then connect to localhost:13389 as %s\\%s" % (co["ad"]["netbios"], cr["domain_administrator"]["username"]))
print()
print("## Stop, start again, tear down")
print("- ./stop.sh %s               shuts down every host; disks, addresses and logs are kept" % iid)
print("- ./start.sh %s              starts a stopped range again" % iid)
print("- ./destroy.sh %s            removes the range, keeps the evidence bucket" % iid)
print("- ./destroy.sh %s --purge    removes the range and deletes the evidence too" % iid)
PY
}

# Copy what defines this instance into its evidence bucket, so the bucket alone is a complete record:
# what was deployed (parameters, generated company, host list), what was weak (answer key), and what
# happened (the logs the hosts and the platform put there). Range hosts can only add objects to this
# bucket; they cannot list or read it, so the answer key is not reachable from inside the range.
record_run() {
  local evidence dest f
  evidence=$(jget "$INSTANCE_DIR/instance.json" evidence_bucket)
  [ -n "$evidence" ] || return 0
  dest="gs://$evidence/meta"
  for f in instance.json SUMMARY.md warnings.txt terraform.tfvars.json build/company.json build/ANSWER-KEY.md \
           build/DOCUMENT-SECRETS.json build/MAIL-SECRETS.json build/GIT-SECRETS.json build/site.json; do
    [ -f "$INSTANCE_DIR/$f" ] || continue
    gcloud storage cp --quiet "$INSTANCE_DIR/$f" "$dest/$(basename "$f")" --project "$PROJECT" >/dev/null 2>&1 \
      || { warn "could not copy $f to $dest"; return 0; }
  done
  ok "run record stored in $dest"
}

# Hosts that stop.sh shut down. The domain controller and the SIEM go first, so that domain members find
# their domain and agents find their manager when they boot. Sets STARTED: one "host start-time" line per host
# it started (start time in epoch seconds, as Compute Engine reports it).
start_stopped_hosts() {
  local list down first="" rest="" n i
  STARTED=""
  list=$(gcloud compute instances list --project "$PROJECT" --filter="labels.battleworld=$INSTANCE_ID" \
         --format='value(name,status)') || die "could not list the virtual machines of $INSTANCE_ID (is gcloud logged in? gcloud auth login)"
  [ -n "$list" ] || die "$INSTANCE_ID has no virtual machines in $PROJECT. Remove what is left with: ./destroy.sh $INSTANCE_ID"
  # A host that is still shutting down cannot be started yet.
  for i in $(seq 1 30); do
    printf '%s\n' "$list" | awk '$2 == "STOPPING" || $2 == "SUSPENDING"' | grep -q . || break
    [ "$i" = 1 ] && say "  waiting for hosts that are still shutting down"
    sleep 10
    list=$(gcloud compute instances list --project "$PROJECT" --filter="labels.battleworld=$INSTANCE_ID" --format='value(name,status)')
  done
  down=$(printf '%s\n' "$list" | awk '$2 == "TERMINATED" { printf "%s ", $1 }')
  [ -n "$down" ] || return 0
  step "Starting the hosts of $INSTANCE_ID"
  for n in $down; do
    case "$n" in
      "$INSTANCE_ID-dc01"|"$INSTANCE_ID-siem01") first="$first $n" ;;
      *) rest="$rest $n" ;;
    esac
  done
  if [ -n "$first" ]; then
    say "  starting$first"
    # shellcheck disable=SC2086
    gcloud compute instances start $first --project "$PROJECT" --zone "$ZONE" --quiet >/dev/null 2>"$INSTANCE_DIR/start-hosts.log" \
      || { tail -5 "$INSTANCE_DIR/start-hosts.log"; die "could not start$first"; }
    [ -n "$rest" ] && sleep 60
  fi
  if [ -n "$rest" ]; then
    say "  starting$rest"
    # shellcheck disable=SC2086
    gcloud compute instances start $rest --project "$PROJECT" --zone "$ZONE" --quiet >/dev/null 2>"$INSTANCE_DIR/start-hosts.log" \
      || { tail -5 "$INSTANCE_DIR/start-hosts.log"; die "could not start every host (see $INSTANCE_DIR/start-hosts.log). It is safe to run this command again."; }
  fi
  ok "$(printf '%s' "$down" | wc -w | tr -d ' ') hosts started"
  STARTED=$(gcloud compute instances list --project "$PROJECT" --filter="labels.battleworld=$INSTANCE_ID" \
      --format='value(name,lastStartTimestamp)' | python3 -c '
import datetime, sys
prefix, started = sys.argv[1] + "-", set(sys.argv[2].split())
for line in sys.stdin:
    parts = line.split()
    if len(parts) == 2 and parts[0] in started:
        print(parts[0][len(prefix):], int(datetime.datetime.fromisoformat(parts[1]).timestamp()))
' "$INSTANCE_ID" "$down")
}

# Guest attributes survive a stop of the VM, so the provisioning status of a host that was just started still
# says what it said before the stop. Every host writes the time of its current boot into the guest attribute
# battleworld/boot (the loader at boot, on Windows also the log shipper): a boot time that is not older than
# the start of the VM is the sign that the host is really up again.
wait_for_boot() {
  local deadline=$(( $(date +%s) + TIMEOUT_MIN * 60 )) previous="" current h t b pending
  step "Waiting for the hosts to boot (a few minutes; Windows hosts take the longest)"
  while :; do
    current=$(printf '%s\n' "$STARTED" | while read -r h t; do
      [ -n "$h" ] || continue
      b=$(gcloud compute instances get-guest-attributes "$INSTANCE_ID-$h" --project "$PROJECT" --zone "$ZONE" \
          --query-path=battleworld/boot --format='value(value)' 2>/dev/null || true)
      # (pattern) with both parentheses: bash 3.2 cannot parse a bare "pattern)" inside $( ... ).
      case "$b" in (''|*[!0-9]*) b=0 ;; esac
      if [ "$b" -ge $(( t - 60 )) ]; then printf '%s=up\n' "$h"; else printf '%s=booting\n' "$h"; fi
    done)
    if [ "$current" != "$previous" ]; then
      printf '%s%s%s\n' "$DIM" "$(date '+%H:%M:%S')" "$RESET"
      printf '%s\n' "$current" | while IFS='=' read -r h t; do printf '  %-9s %s\n' "$h" "$t"; done
      previous=$current
    fi
    pending=$(printf '%s\n' "$current" | grep -c '=booting$' || true)
    if [ "$pending" -eq 0 ]; then ok "all hosts have booted"; return 0; fi
    if [ "$(date +%s)" -gt "$deadline" ]; then warn "$pending host(s) did not report a boot within $TIMEOUT_MIN minutes"; return 1; fi
    sleep 15
  done
}

# After a restart: a host that has booted still needs a moment until its services answer.
wait_for_entry() {
  local edge siem i a="" b=""
  edge=$(jget "$INSTANCE_DIR/instance.json" edge_ip)
  siem=$(jget "$INSTANCE_DIR/instance.json" siem_ip)
  step "Waiting for the public entry point and the SIEM dashboard to answer"
  for i in $(seq 1 40); do
    a=$(curl -ksS -o /dev/null -m 10 -w '%{http_code}' --resolve "$FQDN:443:$edge" "https://$FQDN/" 2>/dev/null || true)
    b=$(curl -ksS -o /dev/null -m 10 -w '%{http_code}' "https://$siem/" 2>/dev/null || true)
    case "$a" in 2??|3??) case "$b" in 2??|3??) ok "entry point ($a) and SIEM dashboard ($b) answer"; return 0 ;; esac ;; esac
    sleep 15
  done
  warn "no answer yet from this machine (entry point: ${a:-none}, SIEM dashboard: ${b:-none}). Both only accept the"
  warn "addresses the range was created for; from one of those, ./check.sh $INSTANCE_ID shows what is missing."
  return 0
}

if [ -n "$RESUME" ]; then
  load_instance "$RESUME"
  DESTROYED=$(jget "$INSTANCE_DIR/instance.json" destroyed)
  [ -z "$DESTROYED" ] || die "$INSTANCE_ID was destroyed at $DESTROYED. Build a new range with: ./start.sh --industry <slug>"
  SEALED=$(jget "$INSTANCE_DIR/instance.json" sealed)
  BUILD_TIMEOUT=$TIMEOUT_MIN
  start_stopped_hosts
  jset "$INSTANCE_DIR/instance.json" stopped ""
  if [ -n "$STARTED" ]; then
    [ "$TIMEOUT_SET" = 1 ] || TIMEOUT_MIN=25
    wait_for_boot || warn "./status.sh $INSTANCE_ID shows the state of every host; ./check.sh $INSTANCE_ID shows what works."
    TIMEOUT_MIN=$BUILD_TIMEOUT
  fi
  if [ "$SEALED" = "True" ]; then
    # A finished range: nothing is left to build.
    if [ -n "$STARTED" ]; then wait_for_entry; fi
  elif wait_for_hosts; then
    seal
  fi
  step "Done"
  summary
  record_run
  exit 0
fi

# ---------------------------------------------------------------------------------------------- 1. Google account
step "Google account"
ACCOUNT=$(gcloud auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null | head -1)
if [ "$LOGIN" = 1 ] || [ -z "$ACCOUNT" ] || ! gcloud auth print-access-token >/dev/null 2>&1; then
  say "Opening a browser window to sign in to Google..."
  gcloud auth login --brief
  ACCOUNT=$(gcloud auth list --filter=status:ACTIVE --format='value(account)' | head -1)
fi
[ -n "$ACCOUNT" ] || die "no active Google account"
ok "signed in as $ACCOUNT"

# ---------------------------------------------------------------------------------------------- 2. industry
if [ -z "$INDUSTRY" ]; then
  interactive || die "--industry is required (see --list-industries)"
  SLUGS=$(cd "$ROOT/industries" && ls ./*.json | sed 's|^\./||; s|\.json$||')
  # shellcheck disable=SC2086
  choose "Which industry is this Battleworld in?" $SLUGS
  INDUSTRY=$(printf '%s\n' "$SLUGS" | sed -n "${CHOICE}p")
fi
[ -f "$ROOT/industries/$INDUSTRY.json" ] || die "unknown industry '$INDUSTRY' (see --list-industries)"

# ---------------------------------------------------------------------------------------------- 3. project
step "Project"
create_project() {
  local org
  PROJECT="battleworld-$(python3 -c 'import secrets; print(secrets.token_hex(3))')"
  org=$(gcloud organizations list --format='value(name)' 2>/dev/null | head -1 | sed 's|organizations/||')
  say "Creating project $PROJECT"
  if [ -n "$org" ]; then gcloud projects create "$PROJECT" --name="Battleworld range" --organization="$org" --quiet
  else gcloud projects create "$PROJECT" --name="Battleworld range" --quiet; fi
  if [ -z "$BILLING" ]; then
    ACCOUNTS=$(gcloud billing accounts list --filter=open=true --format='value(name,displayName)' 2>/dev/null)
    [ -n "$ACCOUNTS" ] || die "no open billing account is visible to $ACCOUNT"
    if [ "$(printf '%s\n' "$ACCOUNTS" | wc -l | tr -d ' ')" = 1 ] || ! interactive; then
      BILLING=$(printf '%s\n' "$ACCOUNTS" | head -1 | cut -f1)
    else
      OLDIFS=$IFS; IFS=$'\n'
      # shellcheck disable=SC2086
      choose "Which billing account pays for it?" $ACCOUNTS
      IFS=$OLDIFS
      BILLING=$(printf '%s\n' "$ACCOUNTS" | sed -n "${CHOICE}p" | cut -f1)
    fi
  fi
  gcloud billing projects link "$PROJECT" --billing-account="${BILLING#billingAccounts/}" --quiet >/dev/null
  CREATED_PROJECT=true
}
CREATED_PROJECT=false
if [ "$NEW_PROJECT" = 1 ]; then
  create_project
elif [ -z "$PROJECT" ]; then
  interactive || die "--project <id> or --new-project is required with --yes"
  PROJECTS=$(gcloud projects list --filter='lifecycleState=ACTIVE' --format='value(projectId,name)' 2>/dev/null | sort)
  OLDIFS=$IFS; IFS=$'\n'
  # shellcheck disable=SC2086
  choose "Which project should host the range?" "Create a new dedicated project (recommended)" $PROJECTS
  IFS=$OLDIFS
  if [ "$CHOICE" = 1 ]; then create_project
  else PROJECT=$(printf '%s\n' "$PROJECTS" | sed -n "$((CHOICE - 1))p" | cut -f1); fi
fi
gcloud projects describe "$PROJECT" --format='value(projectId)' >/dev/null 2>&1 || die "project '$PROJECT' is not accessible to $ACCOUNT"
if [ "$(gcloud billing projects describe "$PROJECT" --format='value(billingEnabled)' 2>/dev/null)" != "True" ]; then
  die "billing is not enabled on project $PROJECT"
fi
ok "project $PROJECT"
say "Enabling the APIs the range needs (first run in a project takes a minute or two)"
gcloud services enable compute.googleapis.com dns.googleapis.com iam.googleapis.com iamcredentials.googleapis.com \
  cloudresourcemanager.googleapis.com storage.googleapis.com logging.googleapis.com serviceusage.googleapis.com \
  orgpolicy.googleapis.com --project "$PROJECT" --quiet >/dev/null
sweep_purged_buckets "$PROJECT"

# ---------------------------------------------------------------------------------------------- 4. capacity
step "Capacity check"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
gcloud compute regions describe "$REGION" --project "$PROJECT" --format=json >"$TMP/region.json"
gcloud compute project-info describe --project "$PROJECT" --format=json >"$TMP/project.json"
WS_ARG=""
[ -n "$WORKSTATIONS" ] && WS_ARG="--workstations $WORKSTATIONS"
SSD_BUDGET=""
# shellcheck disable=SC2086
if QUOTA=$(cd "$ROOT" && python3 -m generator.preflight quota --size "$SIZE" $WS_ARG --region "$TMP/region.json" --project "$TMP/project.json"); then
  printf '%s' "$QUOTA" >"$TMP/quota.json"
  SSD_BUDGET=$(jget "$TMP/quota.json" ssd_budget_gb)
  ok "$(jget "$TMP/quota.json" need.instances) VMs, $(jget "$TMP/quota.json" need.cpus_total) vCPUs, $(jget "$TMP/quota.json" need.disk_gb) GB of disk fit in $REGION"
else
  printf '%s\n' "$QUOTA" | sed 's/^/  /'
  if [ "$FORCE" = 1 ]; then warn "continuing because of --force"
  else die "the range does not fit in project $PROJECT's quota for $REGION. Use a smaller --size, another --region, request quota, or pass --force."; fi
fi
[ "$SSD_BUDGET" = "None" ] && SSD_BUDGET=""

# Organisation policies that change what can be built.
policy_enforced() {
  [ "$(gcloud resource-manager org-policies describe "$1" --project "$PROJECT" --effective --format='value(booleanPolicy.enforced)' 2>/dev/null)" = "True" ]
}
if [ "$LEAK_KEY" = 1 ] && policy_enforced iam.disableServiceAccountKeyCreation; then
  warn "this organisation blocks service account keys: the leaked-key attack path is left out"
  LEAK_KEY=0
fi
if [ "$PATCH" != latest ] && policy_enforced compute.requireShieldedVm; then
  warn "this organisation requires Shielded VMs, which old images do not support: using --patch-level latest"
  PATCH=latest
fi

# ---------------------------------------------------------------------------------------------- 5. who may connect
step "Network access"
MY_IP=$(curl -fsS -m 10 https://checkip.amazonaws.com 2>/dev/null | tr -d '[:space:]' || true)
if [ "$PUBLIC" = 1 ]; then
  confirm "Expose the vulnerable entry point to the whole internet (0.0.0.0/0)?" || die "aborted"
  ATTACKER_CIDRS="0.0.0.0/0"
fi
if [ -z "$ATTACKER_CIDRS" ]; then
  [ -n "$MY_IP" ] || die "could not determine your public IP; pass --attacker-cidr and --admin-cidr"
  ATTACKER_CIDRS="$MY_IP/32"
fi
if [ -z "$ADMIN_CIDRS" ]; then
  [ -n "$MY_IP" ] || die "could not determine your public IP; pass --admin-cidr"
  ADMIN_CIDRS="$MY_IP/32"
fi
ok "entry point reachable from: $ATTACKER_CIDRS"
ok "SIEM dashboard reachable from: $ADMIN_CIDRS"
to_json_list() { python3 -c 'import json,sys; print(json.dumps([c.strip() for c in sys.argv[1].split(",") if c.strip()]))' "$1"; }

# ---------------------------------------------------------------------------------------------- 6. entry-point domain
step "Entry-point domain"
INSTANCE_ID="bw-$(python3 -c 'import secrets; print(secrets.token_hex(3))')"
[ -z "$SUBDOMAIN" ] && SUBDOMAIN=$INSTANCE_ID
DNS_MODE=none DNS_PROJECT="" DNS_ZONE="" FQDN="" PARENT=""

discover_domains() {
  # One line per usable name: "zone<TAB>project<TAB>zone name<TAB>dns name" or "registration<TAB>project<TAB><TAB>domain"
  local p
  for p in $(gcloud projects list --filter='lifecycleState=ACTIVE' --format='value(projectId)' 2>/dev/null); do
    gcp_get "https://dns.googleapis.com/dns/v1/projects/$p/managedZones" 2>/dev/null | python3 -c '
import json, sys
try: doc = json.load(sys.stdin)
except Exception: sys.exit(0)
for z in doc.get("managedZones", []):
    if z.get("visibility", "public") == "public":
        print("zone\t%s\t%s\t%s" % (sys.argv[1], z["name"], z["dnsName"].rstrip(".")))' "$p" || true
    gcp_get "https://domains.googleapis.com/v1/projects/$p/locations/global/registrations" 2>/dev/null | python3 -c '
import json, sys
try: doc = json.load(sys.stdin)
except Exception: sys.exit(0)
for r in doc.get("registrations", []):
    print("registration\t%s\t\t%s" % (sys.argv[1], r["domainName"]))' "$p" || true
  done
}

use_zone() { DNS_MODE=clouddns; DNS_PROJECT=$1; DNS_ZONE=$2; PARENT=$3; FQDN="$SUBDOMAIN.$PARENT"; }

delegated_zone() {
  # A domain that is not hosted in Cloud DNS: create (or reuse) a zone for battleworld.<domain> in the range
  # project. The owner delegates it once with NS records; later instances reuse it.
  local domain=$1 zone child
  child="battleworld.$domain"
  zone="battleworld-$(printf '%s' "$domain" | tr '.' '-')"
  if ! gcloud dns managed-zones describe "$zone" --project "$PROJECT" >/dev/null 2>&1; then
    say "Creating Cloud DNS zone $zone for $child"
    gcloud dns managed-zones create "$zone" --project "$PROJECT" --dns-name="$child." --visibility=public \
      --description="Battleworld range entry points" --quiet >/dev/null
  fi
  NS=$(gcloud dns managed-zones describe "$zone" --project "$PROJECT" --format='value(nameServers)' | tr ';' '\n')
  if command -v dig >/dev/null 2>&1 && dig +short NS "$child" 2>/dev/null | grep -qi 'googledomains.com'; then
    ok "$child is already delegated to Cloud DNS"
  else
    say ""
    say "${BOLD}One-time step at the registrar or DNS host of $domain:${RESET} add these NS records for the name 'battleworld':"
    printf '%s\n' "$NS" | sed 's/^/    battleworld  NS  /'
    say "Until that is done the names below will not resolve publicly; the range is still reachable by IP."
    if interactive; then printf 'Press Enter when the records are added (or to continue anyway) '; read -r _ || true; fi
  fi
  use_zone "$PROJECT" "$zone" "$child"
}

if [ "$DOMAIN" = sslip ] || [ "$DOMAIN" = none ]; then
  DNS_MODE=none
else
  say "Looking for domains on this Google account"
  FOUND=$(discover_domains || true)
  if [ -n "$DOMAIN" ]; then
    MATCH=$(printf '%s\n' "$FOUND" | awk -F'\t' -v d="$DOMAIN" '$1=="zone" && (d==$4 || substr(d, length(d)-length($4)) == "."$4) {print length($4)"\t"$0}' | sort -rn | head -1 | cut -f2-)
    if [ -n "$MATCH" ]; then
      use_zone "$(printf '%s' "$MATCH" | cut -f2)" "$(printf '%s' "$MATCH" | cut -f3)" "$DOMAIN"
    else
      delegated_zone "$DOMAIN"
    fi
  elif interactive; then
    OPTIONS=$(printf '%s\n' "$FOUND" | awk -F'\t' 'NF>=4 {printf "%s  (%s in project %s)\n", $4, ($1=="zone" ? "Cloud DNS zone" : "Cloud Domains registration"), $2}')
    [ -z "$OPTIONS" ] && say "  none found (no Cloud DNS zones or Cloud Domains registrations in any project)"
    OLDIFS=$IFS; IFS=$'\n'
    # shellcheck disable=SC2086
    choose "Where should the entry point $SUBDOMAIN.<domain> live?" $OPTIONS \
      "Another domain I own (creates a Cloud DNS zone to delegate to)" \
      "No domain: use sslip.io names derived from the public IP"
    IFS=$OLDIFS
    COUNT=$(printf '%s' "$OPTIONS" | grep -c . || true)
    if [ "$CHOICE" -le "$COUNT" ]; then
      PICK=$(printf '%s\n' "$FOUND" | awk -F'\t' 'NF>=4' | sed -n "${CHOICE}p")
      if [ "$(printf '%s' "$PICK" | cut -f1)" = zone ]; then
        use_zone "$(printf '%s' "$PICK" | cut -f2)" "$(printf '%s' "$PICK" | cut -f3)" "$(printf '%s' "$PICK" | cut -f4)"
      else
        delegated_zone "$(printf '%s' "$PICK" | cut -f4)"
      fi
    elif [ "$CHOICE" -eq $((COUNT + 1)) ]; then
      OTHER=$(ask "Domain you own (for example example.com)" "")
      [ -n "$OTHER" ] || die "no domain given"
      delegated_zone "$OTHER"
    fi
  else
    FIRST=$(printf '%s\n' "$FOUND" | awk -F'\t' '$1=="zone"' | head -1)
    if [ -n "$FIRST" ]; then
      use_zone "$(printf '%s' "$FIRST" | cut -f2)" "$(printf '%s' "$FIRST" | cut -f3)" "$(printf '%s' "$FIRST" | cut -f4)"
    fi
  fi
fi
if [ "$DNS_MODE" = clouddns ]; then ok "entry point: https://$FQDN (zone $DNS_ZONE in $DNS_PROJECT)"
else ok "entry point: sslip.io name derived from the public IP (assigned in the next step)"; fi
if [ "$TLS" = letsencrypt ] && [ "$DNS_MODE" != clouddns ]; then
  warn "Let's Encrypt needs a real domain; falling back to a self-signed certificate"
  TLS=selfsigned
fi

# ---------------------------------------------------------------------------------------------- 7. confirm
step "Plan"
say "  instance        $INSTANCE_ID"
say "  industry        $INDUSTRY"
say "  size            $SIZE${WORKSTATIONS:+ ($WORKSTATIONS workstations)}"
say "  WAF             $WAF"
say "  patch level     $PATCH"
say "  Defender        $DEFENDER"
say "  project         $PROJECT ($REGION, $ZONE)"
say "  TLS             $TLS"
say "  This builds deliberately vulnerable machines. Roughly USD 1.50-3.00 per hour while it runs."
confirm "Build it?" || die "aborted"

# ---------------------------------------------------------------------------------------------- 8. instance directory
INSTANCE_DIR="$ROOT/instances/$INSTANCE_ID"
mkdir -p "$INSTANCE_DIR/secrets" "$INSTANCE_DIR/build"
chmod 700 "$INSTANCE_DIR/secrets"
cp "$ROOT/terraform/instance/main.tf" "$INSTANCE_DIR/main.tf"
ssh-keygen -q -t ed25519 -N "" -C "deploy@battleworld" -f "$INSTANCE_DIR/secrets/deploy_key"
jset "$INSTANCE_DIR/instance.auto.tfvars.json" instance_id "$INSTANCE_ID" industry "$INDUSTRY" \
  project "$PROJECT" region "$REGION" zone "$ZONE" dns_project "$DNS_PROJECT" dns_mode "$DNS_MODE" \
  dns_zone_name "$DNS_ZONE" attacker_cidrs "$(to_json_list "$ATTACKER_CIDRS")" admin_cidrs "$(to_json_list "$ADMIN_CIDRS")" \
  open_http_for_acme "$([ "$TLS" = letsencrypt ] && echo true || echo false)" \
  enable_audit_config "$([ "$AUDIT_LOGS" = 1 ] && echo true || echo false)" \
  create_deploy_key "$([ "$LEAK_KEY" = 1 ] && echo true || echo false)"
jset "$INSTANCE_DIR/instance.json" instance_id "$INSTANCE_ID" industry "$INDUSTRY" size "$SIZE" waf "$WAF" \
  patch_level "$PATCH" project "$PROJECT" region "$REGION" zone "$ZONE" created_project "$CREATED_PROJECT" \
  account "$ACCOUNT" created "$(date -u +%FT%TZ)" sealed false

# ---------------------------------------------------------------------------------------------- 9. bootstrap
step "Phase 1: addresses, buckets and identities"
tf init -input=false >"$INSTANCE_DIR/init.log" 2>&1 || { tail -20 "$INSTANCE_DIR/init.log"; die "initialisation failed"; }
tf apply -auto-approve -input=false -var bootstrap_only=true \
  >"$INSTANCE_DIR/apply-bootstrap.log" 2>&1 || { tail -30 "$INSTANCE_DIR/apply-bootstrap.log"; die "phase 1 failed (see $INSTANCE_DIR/apply-bootstrap.log)"; }
tf output -json >"$INSTANCE_DIR/secrets/outputs.json"
chmod 600 "$INSTANCE_DIR/secrets/outputs.json"
EDGE_IP=$(jget "$INSTANCE_DIR/secrets/outputs.json" edge_ip.value)
SIEM_IP=$(jget "$INSTANCE_DIR/secrets/outputs.json" siem_ip.value)
EVIDENCE=$(jget "$INSTANCE_DIR/secrets/outputs.json" evidence_bucket.value)
BACKUPS=$(jget "$INSTANCE_DIR/secrets/outputs.json" backups_bucket.value)
PROVISION=$(jget "$INSTANCE_DIR/secrets/outputs.json" provision_bucket.value)
[ -z "$FQDN" ] && FQDN="$(printf '%s' "$EDGE_IP" | tr '.' '-').sslip.io"
KEY_ARG=""
if [ "$LEAK_KEY" = 1 ]; then
  python3 -c 'import json,sys; sys.stdout.write(json.load(open(sys.argv[1]))["deploy_key_json"]["value"])' \
    "$INSTANCE_DIR/secrets/outputs.json" >"$INSTANCE_DIR/secrets/deploy-sa-key.json"
  chmod 600 "$INSTANCE_DIR/secrets/deploy-sa-key.json"
  [ -s "$INSTANCE_DIR/secrets/deploy-sa-key.json" ] && KEY_ARG="--deploy-key-json $INSTANCE_DIR/secrets/deploy-sa-key.json"
fi
jset "$INSTANCE_DIR/instance.json" fqdn "$FQDN" edge_ip "$EDGE_IP" siem_ip "$SIEM_IP" evidence_bucket "$EVIDENCE"
ok "public address $EDGE_IP, entry point https://$FQDN"

# ---------------------------------------------------------------------------------------------- 10. content
step "Phase 2: generating the company (people, customers, documents, mail, code) and host bundles"
gcloud compute images list --project windows-cloud --no-standard-images --show-deprecated --format=json \
  --filter="name~'^windows-server-20(16|19|22)-dc-v[0-9]+$'" >"$TMP/windows.json"
gcloud compute images list --project ubuntu-os-cloud --no-standard-images --show-deprecated --format=json \
  --filter="name~'^ubuntu-2[024]04-(focal|jammy|noble-amd64)-v[0-9]+[a-z]?$'" >"$TMP/ubuntu.json"
(cd "$ROOT" && python3 -m generator.preflight images --patch-level "$PATCH" --windows "$TMP/windows.json" \
  --ubuntu "$TMP/ubuntu.json" --notes "$INSTANCE_DIR/images.txt") >"$INSTANCE_DIR/images.json"
sed 's/^/  /' "$INSTANCE_DIR/images.txt"
GEN_ARGS=""
[ -n "$WORKSTATIONS" ] && GEN_ARGS="$GEN_ARGS --workstations $WORKSTATIONS"
[ -n "$SEED" ] && GEN_ARGS="$GEN_ARGS --seed $SEED"
[ -n "$SSD_BUDGET" ] && GEN_ARGS="$GEN_ARGS --ssd-budget-gb $SSD_BUDGET"
[ "$KEEP_STAGE" = 1 ] && GEN_ARGS="$GEN_ARGS --keep-stage"
# shellcheck disable=SC2086
(cd "$ROOT" && python3 -m generator --industry "$INDUSTRY" --instance-id "$INSTANCE_ID" --domain "$FQDN" \
  --out "$INSTANCE_DIR/build" --size "$SIZE" --employees "$EMPLOYEES" --customers "$CUSTOMERS" --waf "$WAF" \
  --patch-level "$PATCH" --project "$PROJECT" --region "$REGION" --zone "$ZONE" --edge-ip "$EDGE_IP" \
  --evidence-bucket "$EVIDENCE" --backups-bucket "$BACKUPS" --provision-bucket "$PROVISION" --tls "$TLS" \
  --defender "$DEFENDER" --images "$INSTANCE_DIR/images.json" --deploy-ssh-key "$INSTANCE_DIR/secrets/deploy_key" \
  --bundles $KEY_ARG $GEN_ARGS) | sed 's/^/  /'
cp "$INSTANCE_DIR/build/terraform.tfvars.json" "$INSTANCE_DIR/terraform.tfvars.json"
HOSTS=$(python3 -c 'import json,sys; print(" ".join(sorted(json.load(open(sys.argv[1]))["hosts"])))' "$INSTANCE_DIR/terraform.tfvars.json")
jset "$INSTANCE_DIR/instance.json" hosts "$HOSTS" company "$(jget "$INSTANCE_DIR/build/company.json" company.name)"

# ---------------------------------------------------------------------------------------------- 11. infrastructure
step "Phase 3: network, logging and $(printf '%s' "$HOSTS" | wc -w | tr -d ' ') virtual machines"
tf apply -auto-approve -input=false >"$INSTANCE_DIR/apply-full.log" 2>&1 \
  || { tail -40 "$INSTANCE_DIR/apply-full.log"; die "phase 3 failed (see $INSTANCE_DIR/apply-full.log). Fix the cause and run: ./destroy.sh $INSTANCE_ID"; }
ok "infrastructure created"

# ---------------------------------------------------------------------------------------------- 12. wait, seal, report
if wait_for_hosts; then
  seal
else
  warn "the range was left unsealed so that failed hosts can retry. Inspect a host with:"
  say "    gcloud compute instances get-serial-port-output $INSTANCE_ID-<host> --project $PROJECT --zone $ZONE | tail -50"
  say "  restart its provisioning with 'gcloud compute instances reset', then run: ./start.sh $INSTANCE_ID"
fi
step "Done"
summary
record_run
exit $?
}
