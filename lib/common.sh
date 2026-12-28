# Shared helpers for start.sh, destroy.sh and status.sh. Written for bash 3.2 (the macOS default).
# shellcheck shell=bash

if [ -t 1 ]; then
  BOLD=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RESET=$'\033[0m'
else
  BOLD=""; DIM=""; RED=""; GREEN=""; YELLOW=""; RESET=""
fi

say() { printf '%s\n' "$*"; }
step() { printf '\n%s==> %s%s\n' "$BOLD" "$*" "$RESET"; }
ok() { printf '%s  ok%s  %s\n' "$GREEN" "$RESET" "$*"; }
warn() { printf '%swarning:%s %s\n' "$YELLOW" "$RESET" "$*" >&2; }
die() { printf '%serror:%s %s\n' "$RED" "$RESET" "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "'$1' is required. $2"; }

interactive() { [ "${ASSUME_YES:-0}" != 1 ] && [ -t 0 ]; }

# confirm "question" -> 0 for yes. With --yes (or no terminal) the answer is yes.
confirm() {
  local answer
  if ! interactive; then return 0; fi
  printf '%s [y/N] ' "$1"
  read -r answer || return 1
  case "$answer" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}

# ask "prompt" "default" -> prints the answer
ask() {
  local answer
  if ! interactive; then printf '%s' "$2"; return 0; fi
  if [ -n "$2" ]; then printf '%s [%s]: ' "$1" "$2" >&2; else printf '%s: ' "$1" >&2; fi
  read -r answer || answer=""
  printf '%s' "${answer:-$2}"
}

# choose "prompt" option... -> sets CHOICE to the 1-based index
choose() {
  local prompt=$1 i=1 answer
  shift
  say "$prompt"
  for option in "$@"; do printf '  %2d) %s\n' "$i" "$option"; i=$((i + 1)); done
  while :; do
    printf 'Choice [1-%d]: ' "$#"
    read -r answer || die "no selection made"
    case "$answer" in
      ''|*[!0-9]*) ;;
      *) if [ "$answer" -ge 1 ] && [ "$answer" -le "$#" ]; then CHOICE=$answer; return 0; fi ;;
    esac
  done
}

# OpenTofu preferred, Terraform accepted.
find_tf() {
  if command -v tofu >/dev/null 2>&1; then TF_BIN=tofu
  elif command -v terraform >/dev/null 2>&1; then TF_BIN=terraform
  else die "OpenTofu (or Terraform) is required. Install it with: brew install opentofu"
  fi
}

# Run OpenTofu in the instance directory, authenticated as the gcloud user (no application-default login needed).
tf() {
  GOOGLE_OAUTH_ACCESS_TOKEN="$(gcloud auth print-access-token 2>/dev/null)" "$TF_BIN" -chdir="$INSTANCE_DIR" "$@"
}

# jget file.json dotted.path [default]
jget() {
  python3 - "$1" "$2" "${3:-}" <<'PY'
import json, sys
try:
    node = json.load(open(sys.argv[1]))
    for part in sys.argv[2].split("."):
        node = node[int(part)] if isinstance(node, list) else node[part]
    print(node if not isinstance(node, (dict, list)) else json.dumps(node))
except Exception:
    print(sys.argv[3])
PY
}

# jset file.json key value [key value...]  (string values; "true"/"false" and JSON arrays are kept as such)
jset() {
  python3 - "$@" <<'PY'
import json, os, sys
path = sys.argv[1]
doc = json.load(open(path)) if os.path.exists(path) else {}
args = sys.argv[2:]
for key, value in zip(args[0::2], args[1::2]):
    if value in ("true", "false"):
        value = value == "true"
    elif value.startswith("[") or value.startswith("{"):
        value = json.loads(value)
    doc[key] = value
with open(path, "w") as fh:
    json.dump(doc, fh, indent=1)
PY
}

gcp_get() { curl -sS -m 20 -H "Authorization: Bearer $(gcloud auth print-access-token 2>/dev/null)" "$1"; }

# Status of every host of an instance, "host=status" per line: what the host says about itself (the guest
# attribute battleworld/status: provisioning, ready, failed: ...), "booting" while it has said nothing yet, and
# "stopped" or "stopping" for a virtual machine that is not running (stop.sh).
host_statuses() {
  local id=$1 project=$2 zone=$3 hosts=$4 h s vms
  vms=$(gcloud compute instances list --project "$project" --filter="labels.battleworld=$id" \
        --format='value(name,status)' 2>/dev/null || true)
  for h in $hosts; do
    case "$(printf '%s\n' "$vms" | awk -v n="$id-$h" '$1 == n { print $2 }')" in
      TERMINATED|SUSPENDED) printf '%s=stopped\n' "$h"; continue ;;
      STOPPING|SUSPENDING) printf '%s=stopping\n' "$h"; continue ;;
    esac
    s=$(gcloud compute instances get-guest-attributes "$id-$h" --project "$project" --zone "$zone" \
        --query-path=battleworld/status --format='value(value)' 2>/dev/null || true)
    printf '%s=%s\n' "$h" "${s:-booting}"
  done
}

# Warnings a host recorded while provisioning (problems that did not stop it): "host: text" per line.
host_warnings() {
  local id=$1 project=$2 zone=$3 hosts=$4 h w
  for h in $hosts; do
    w=$(gcloud compute instances get-guest-attributes "$id-$h" --project "$project" --zone "$zone" \
        --query-path=battleworld/warnings --format='value(value)' 2>/dev/null || true)
    [ -n "$w" ] && printf '%s: %s\n' "$h" "$w"
  done
  return 0
}

# Evidence buckets of purged instances stay behind, empty, for a few hours (see destroy.sh). Remove the ones
# whose time has come. Best effort and silent: never a reason for a run to stop.
sweep_purged_buckets() {
  local project=$1 now name after
  now=$(date +%s)
  gcloud storage buckets list --project "$project" --format='value(name,labels.bw-purge-after)' 2>/dev/null |
  while read -r name after; do
    case "$after" in ''|*[!0-9]*) continue ;; esac
    if [ "$after" -le "$now" ]; then
      gcloud storage rm -r "gs://$name" --project "$project" --quiet >/dev/null 2>&1 && ok "removed the emptied evidence bucket gs://$name of an earlier purge"
    fi
  done
  return 0
}

load_instance() {
  INSTANCE_ID=$1
  INSTANCE_DIR="$ROOT/instances/$INSTANCE_ID"
  [ -f "$INSTANCE_DIR/instance.json" ] || die "unknown instance '$INSTANCE_ID' (no $INSTANCE_DIR/instance.json)"
  PROJECT=$(jget "$INSTANCE_DIR/instance.json" project)
  REGION=$(jget "$INSTANCE_DIR/instance.json" region)
  ZONE=$(jget "$INSTANCE_DIR/instance.json" zone)
  FQDN=$(jget "$INSTANCE_DIR/instance.json" fqdn)
  HOSTS=$(jget "$INSTANCE_DIR/instance.json" hosts)
}
