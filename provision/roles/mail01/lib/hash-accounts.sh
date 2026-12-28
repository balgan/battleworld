#!/bin/bash
# Runs inside the docker-mailserver image (not on the host): turns "email<TAB>password" lines on stdin into
# docker-mailserver account lines "email|{SHA512-CRYPT}hash" on stdout. Passwords never touch a file.
set -euo pipefail
tab=$(printf '\t')
count=0
while IFS="$tab" read -r email password; do
  [ -n "$email" ] || continue
  hash=$(doveadm pw -s SHA512-CRYPT -p "$password")
  case "$hash" in
    '{SHA512-CRYPT}$6$'*) ;;
    *) echo "unexpected hash for $email" >&2; exit 1 ;;
  esac
  printf '%s|%s\n' "$email" "$hash"
  count=$((count + 1))
done
[ "$count" -gt 0 ] || { echo "no accounts on stdin" >&2; exit 1; }
