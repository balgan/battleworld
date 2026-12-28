#!/bin/bash
# Battleworld hook, run by the manager image on every container start after the mounted configuration
# has been copied into /var/ossec and before the manager and Filebeat are started.

# 1. Index the archives too: wazuh-archives-4.x-* holds every event, not only alerts.
#    (The image restores its own filebeat.yml whenever the container is recreated, so this is applied each start.)
FB=/etc/filebeat/filebeat.yml
if [ -f "$FB" ]; then
  awk '
    /^[[:space:]]*archives:[[:space:]]*$/ { in_archives = 1; print; next }
    in_archives && /enabled:/ { sub(/enabled:.*/, "enabled: true"); in_archives = 0 }
    { print }
  ' "$FB" >"$FB.bw" && cat "$FB.bw" >"$FB" && rm -f "$FB.bw"
  grep -A1 'archives:' "$FB" | grep -q 'enabled: true' || echo "battleworld: WARNING: could not enable Filebeat archives" >&2
fi

# 1b. The two Wazuh ingest pipelines that Filebeat loads into the indexer end by calling the Battleworld
#     pipeline (bw-siem installs it before this container starts). An index setting "final_pipeline" does
#     not do this job: the Wazuh pipeline renames the target index with a date expression, and the indexer
#     then finds no final pipeline for that name. Without this step Zeek events are refused by the indexer.
PY=/var/ossec/framework/python/bin/python3
for kind in alerts archives; do
  PJ=/usr/share/filebeat/module/wazuh/$kind/ingest/pipeline.json
  if [ ! -f "$PJ" ] || [ ! -x "$PY" ]; then
    echo "battleworld: WARNING: cannot extend the Filebeat $kind pipeline ($PJ)" >&2
    continue
  fi
  "$PY" - "$PJ" <<'PYEOF' || echo "battleworld: WARNING: could not extend the Filebeat $kind pipeline" >&2
import json
import sys

path = sys.argv[1]
with open(path) as fh:
    doc = json.load(fh)
steps = doc.setdefault("processors", [])
if not any(isinstance(s.get("pipeline"), dict) and s["pipeline"].get("name") == "battleworld-normalize" for s in steps):
    steps.append({"pipeline": {"name": "battleworld-normalize", "ignore_failure": True}})
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")
PYEOF
done
# Filebeat only creates pipelines that do not exist; with overwrite_pipelines it replaces them at each
# connection, so the indexer always holds the extended ones (bw-siem postconfig and status check it).
if grep -q '"battleworld-normalize"' /usr/share/filebeat/module/wazuh/alerts/ingest/pipeline.json 2>/dev/null \
   && grep -q '"battleworld-normalize"' /usr/share/filebeat/module/wazuh/archives/ingest/pipeline.json 2>/dev/null; then
  if [ -f "$FB" ] && ! grep -q '^filebeat.overwrite_pipelines:' "$FB"; then
    printf '\nfilebeat.overwrite_pipelines: true\n' >>"$FB"
  fi
  echo "battleworld: Filebeat pipelines call battleworld-normalize"
else
  # Never push pipelines that lack the call over ones that bw-siem has repaired.
  [ -f "$FB" ] && sed -i '/^filebeat.overwrite_pipelines:/d' "$FB"
  echo "battleworld: WARNING: Filebeat pipelines do not call battleworld-normalize; run bw-siem postconfig" >&2
fi

# 2. Files copied from the configuration mount arrive owned by root: hand them to the manager.
chown wazuh:wazuh /var/ossec/etc/rules/*.xml /var/ossec/etc/decoders/*.xml 2>/dev/null
chmod 660 /var/ossec/etc/rules/*.xml /var/ossec/etc/decoders/*.xml 2>/dev/null
chown -R wazuh:wazuh /var/ossec/etc/lists /var/ossec/etc/shared 2>/dev/null
chown root:wazuh /var/ossec/etc/ossec.conf /var/ossec/etc/local_internal_options.conf 2>/dev/null
chmod 660 /var/ossec/etc/ossec.conf 2>/dev/null
chmod 640 /var/ossec/etc/local_internal_options.conf 2>/dev/null

# 3. Vulnerability detection is on in the shipped configuration. The local test stack turns it off
#    (BW_SIEM_VULN_DETECTION=no) to avoid downloading the vulnerability feed.
if [ "${BW_SIEM_VULN_DETECTION:-yes}" = "no" ]; then
  sed -i '/<vulnerability-detection>/,/<\/vulnerability-detection>/ s|<enabled>yes</enabled>|<enabled>no</enabled>|' /var/ossec/etc/ossec.conf
  echo "battleworld: vulnerability detection disabled by BW_SIEM_VULN_DETECTION=no"
fi

# 4. A rule or decoder file that does not load stops the analysis engine, and with it every alert of the
#    range. Check what is about to be used; when it fails, go back to the files of the last good start.
GOOD=/var/ossec/etc/bw-last-good
RULES=/var/ossec/etc/rules/local_rules.xml
DECODERS=/var/ossec/etc/decoders/local_decoder.xml
if /var/ossec/bin/wazuh-analysisd -t >/tmp/bw-ruleset-check.log 2>&1; then
  mkdir -p "$GOOD"
  cp -p "$RULES" "$GOOD/local_rules.xml" && cp -p "$DECODERS" "$GOOD/local_decoder.xml"
  echo "battleworld: rules and decoders validated"
else
  echo "battleworld: WARNING: rules or decoders do not load:" >&2
  grep -E 'ERROR|CRITICAL' /tmp/bw-ruleset-check.log | head -20 >&2
  if [ -f "$GOOD/local_rules.xml" ] && [ -f "$GOOD/local_decoder.xml" ]; then
    cat "$GOOD/local_rules.xml" >"$RULES"
    cat "$GOOD/local_decoder.xml" >"$DECODERS"
    echo "battleworld: WARNING: started with the rules and decoders of the last good start; fix the files and run bw-siem reload-rules" >&2
  fi
fi

echo "battleworld: manager configuration applied"
exit 0
