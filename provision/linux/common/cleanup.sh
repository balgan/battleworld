#!/bin/bash
# Last provisioning step: remove provisioning-only secrets from the host so the bundle is not an attack shortcut.
. "$(dirname "$0")/lib.sh"

# Role secrets were only needed to render configuration. Whatever the scenario wants an intruder to find
# has already been placed where a real company would have left it.
rm -f "$BW_BUNDLE/config/role.env" "$BW_BUNDLE/config/"*.secret 2>/dev/null || true
rm -rf "$BW_BUNDLE/content" "$BW_BUNDLE/role/secrets" 2>/dev/null || true
chmod -R go-rwx "$BW_BUNDLE" 2>/dev/null || true
: >/root/.bash_history 2>/dev/null || true

# First evidence upload: proves the path to the bucket works before the range opens.
/usr/local/sbin/bw-ship-logs || true
