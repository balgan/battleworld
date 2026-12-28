#!/bin/bash
# Download the pinned Jenkins plugins listed in plugins.txt into a plugins directory.
#
#   fetch-plugins.sh <plugins.txt> <dest-dir>
#
# Every file is verified against the SHA-256 recorded in plugins.txt. Files that are already present
# and intact are kept, so the script can be re-run after a partial download.
set -euo pipefail

list=${1:?usage: fetch-plugins.sh <plugins.txt> <dest-dir>}
dest=${2:?usage: fetch-plugins.sh <plugins.txt> <dest-dir>}
base=${JENKINS_PLUGIN_BASE:-https://updates.jenkins.io/download/plugins}
mkdir -p "$dest"

sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

count=0
while read -r spec want _; do
  case "$spec" in ''|'#'*) continue ;; esac
  name=${spec%%:*}
  version=${spec#*:}
  out="$dest/$name.jpi"
  if [ -f "$out" ] && [ "$(sha256 "$out")" = "$want" ]; then
    count=$((count + 1))
    continue
  fi
  ok=0
  for attempt in 1 2 3 4 5; do
    if curl -fsSL --connect-timeout 20 --retry 3 -o "$out.part" "$base/$name/$version/$name.hpi" \
        && [ "$(sha256 "$out.part")" = "$want" ]; then
      mv -f "$out.part" "$out"
      ok=1
      break
    fi
    echo "plugin $name $version: download or checksum failed (attempt $attempt)" >&2
    rm -f "$out.part"
    sleep $((attempt * 5))
  done
  if [ "$ok" != 1 ]; then
    echo "plugin $name $version: giving up" >&2
    exit 1
  fi
  count=$((count + 1))
done <"$list"
echo "plugins: $count present in $dest"
