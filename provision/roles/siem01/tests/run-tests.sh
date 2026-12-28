#!/bin/bash
# Local end-to-end test of the siem01 role. Needs Docker (about 4 GB of free memory) and Python 3.
#
#   tests/run-tests.sh            everything (about 8 minutes on a laptop once the images are there)
#   tests/run-tests.sh --quick    skip the agent, re-deploy, new-password, restart and broken-rule steps
#   tests/run-tests.sh --keep     leave the stack running at the end (https://127.0.0.1:18443)
#   tests/run-tests.sh --cleanup-only   remove what an earlier --keep run left (same BW_SIEM_TEST_DIR)
#
# It deploys the stack with the same program and the same files as install.sh does on the host
# (bin/bw-siem deploy on a copy of stack/), only with other names and ports:
#   containers, volumes and network  bwtest-siem*
#   host ports (loopback only)       18443 dashboard, 19200 indexer, 15500 manager API, 11514/11515 agents
# and with a 1 GB indexer heap and vulnerability detection switched off. Passwords are generated per run.
# Everything it created is removed at the end, also when a step fails.
set -uo pipefail

ROLE="$(cd "$(dirname "$0")/.." && pwd)"
QUICK=0
KEEP=0
CLEANUP_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --quick) QUICK=1 ;;
    --keep) KEEP=1 ;;
    --cleanup-only) CLEANUP_ONLY=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

PROJECT=bwtest-siem
AGENT="$PROJECT-agent-web01"
MANAGER="$PROJECT-manager"
WORK="${BW_SIEM_TEST_DIR:-$(mktemp -d "${TMPDIR:-/tmp}/bwtest-siem.XXXXXX")}"
mkdir -p "$WORK"
WORK="$(cd "$WORK" && pwd -P)"

export BW_SIEM_HOME="$WORK/siem"
export COMPOSE_PROJECT_NAME="$PROJECT"
export BW_SIEM_PORT_DASHBOARD=18443 BW_SIEM_PORT_INDEXER=19200 BW_SIEM_PORT_API=15500
export BW_SIEM_PORT_EVENTS=11514 BW_SIEM_PORT_ENROLL=11515
export BW_SIEM_BIND_AGENTS=127.0.0.1 BW_SIEM_BIND_DASHBOARD=127.0.0.1
export BW_SIEM_INDEXER_HEAP=1g BW_SIEM_VULN_DETECTION=no
export BW_SIEM_TITLE="Battleworld Test & Co. SIEM"
export BW_SIEM_HOSTS_JSON="$ROLE/tests/fixtures/hosts.json"
export PYTHONDONTWRITEBYTECODE=1
# Same shape as the generator's passwords (letters, digits, one of !#%*), plus every symbol once.
random_part() { python3 -c "import secrets,string; print(''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(18)))"; }
export WAZUH_DASHBOARD_PASSWORD="Dw4$(random_part)!#%*"
export WAZUH_API_PASSWORD="Ap7$(random_part)*%#!"

BWS=(python3 "$ROLE/bin/bw-siem")
CHECK=(python3 "$ROLE/tests/check_stack.py")
PY=/var/ossec/framework/python/bin/python3
failed=()

step() { echo; echo "=== $*"; }
expect() { # expect <what> <command...>
  local what=$1; shift
  if "$@"; then echo "PASS  $what"; else echo "FAIL  $what"; failed+=("$what"); fi
}
wait_until() { # wait_until <seconds> <command...>
  local end=$(( $(date +%s) + $1 )); shift
  until "$@" >/dev/null 2>&1; do
    [ "$(date +%s)" -ge "$end" ] && return 1
    sleep 3
  done
}

remove_everything() {
  docker rm -f "$AGENT" >/dev/null 2>&1
  if [ -f "$BW_SIEM_HOME/docker-compose.yml" ]; then
    docker compose -p "$PROJECT" --project-directory "$BW_SIEM_HOME" -f "$BW_SIEM_HOME/docker-compose.yml" down -v --remove-orphans >/dev/null 2>&1
  fi
  local ids
  ids=$(docker ps -aq --filter "name=^${PROJECT}"); [ -n "$ids" ] && docker rm -f $ids >/dev/null 2>&1
  ids=$(docker volume ls -q --filter "name=^${PROJECT}"); [ -n "$ids" ] && docker volume rm $ids >/dev/null 2>&1
  ids=$(docker network ls -q --filter "name=^${PROJECT}"); [ -n "$ids" ] && docker network rm $ids >/dev/null 2>&1
  return 0
}

finish() {
  local code=$?
  if [ "$KEEP" = "1" ]; then
    echo; echo "stack left running (--keep): https://127.0.0.1:$BW_SIEM_PORT_DASHBOARD  files: $BW_SIEM_HOME"
    echo "remove it with: BW_SIEM_TEST_DIR=$WORK $0 --cleanup-only"
  else
    step "Clean up"
    remove_everything
    rm -rf "$WORK" 2>/dev/null || docker run --rm -v "$WORK:/w" --entrypoint sh wazuh/wazuh-indexer:4.14.12 -c 'rm -rf /w/* /w/.[!.]*' >/dev/null 2>&1
    rm -rf "$WORK" 2>/dev/null
    left="$(docker ps -aq --filter "name=^${PROJECT}")$(docker volume ls -q --filter "name=^${PROJECT}")$(docker network ls -q --filter "name=^${PROJECT}")"
    if [ -z "$left" ]; then echo "PASS  no $PROJECT container, volume or network is left"; else echo "FAIL  left behind: $left"; code=1; fi
  fi
  echo
  if [ "${#failed[@]}" -gt 0 ]; then
    echo "RESULT: ${#failed[@]} step(s) FAILED:"; printf '  - %s\n' "${failed[@]}"
    exit 1
  fi
  [ "$code" = "0" ] && echo "RESULT: all steps passed"
  exit "$code"
}
trap finish EXIT
if [ "$CLEANUP_ONLY" = "1" ]; then exit 0; fi

manager_py() { docker exec "$MANAGER" "$PY" "$@"; }

# ------------------------------------------------------------------------------------------------------
step "Static checks (no stack needed)"
expect "role files are consistent" "${CHECK[@]}" static
expect "dashboards file matches its generator" python3 "$ROLE/dashboards/build_dashboards.py" --check
expect "install.sh parses" bash -n "$ROLE/install.sh"
expect "manager start hook parses" bash -n "$ROLE/stack/config/wazuh_cluster/entrypoint-scripts/10-battleworld.sh"
expect "agents map to the right groups" "${CHECK[@]}" groups-logic
if [ "${#failed[@]}" -gt 0 ]; then exit 1; fi

# ------------------------------------------------------------------------------------------------------
step "Deploy (bw-siem deploy, as install.sh does)"
remove_everything
mkdir -p "$BW_SIEM_HOME"
cp -R "$ROLE/stack/." "$BW_SIEM_HOME/"
if ! "${BWS[@]}" deploy; then
  echo "FAIL  deploy"; failed+=("deploy")
  for c in indexer manager dashboard; do echo "--- last log lines of $PROJECT-$c"; docker logs --tail 40 "$PROJECT-$c" 2>&1; done
  exit 1
fi
echo "PASS  deploy"

# ------------------------------------------------------------------------------------------------------
step "Access: supplied passwords work, default passwords do not"
expect "access checks" "${CHECK[@]}" access

step "Manager: configuration, groups, rules"
expect "manager checks" "${CHECK[@]}" manager
expect "Filebeat ships archives (wazuh-archives-4.x-*)" docker exec "$MANAGER" sh -c "grep -A1 '^ *archives:' /etc/filebeat/filebeat.yml | grep -q 'enabled: true'"
expect "start hook validated rules and decoders" sh -c "docker logs $MANAGER 2>&1 | grep -q 'battleworld: rules and decoders validated'"
expect "start hook extended the Filebeat pipelines" sh -c "docker logs $MANAGER 2>&1 | grep -q 'battleworld: Filebeat pipelines call battleworld-normalize'"
expect "wazuh-analysisd -t accepts rules and decoders" docker exec "$MANAGER" /var/ossec/bin/wazuh-analysisd -t
expect "verify-agent-conf accepts every group's agent.conf" docker exec "$MANAGER" /var/ossec/bin/verify-agent-conf
expect "indexer heap is the requested 1g" sh -c "docker exec $PROJECT-indexer sh -c 'cat /proc/[0-9]*/cmdline' | tr '\\0' ' ' | grep -q -- '-Xmx1g'"

# ------------------------------------------------------------------------------------------------------
step "Rules: every sample line raises the expected rule (wazuh-logtest)"
docker exec "$MANAGER" rm -rf /tmp/bwtests
docker cp "$ROLE/tests" "$MANAGER:/tmp/bwtests" >/dev/null
manager_py /tmp/bwtests/logtest_runner.py /tmp/bwtests/samples >"$WORK/logtest.out" 2>&1
logtest_rc=$?
grep -v '^RULES-COVERED' "$WORK/logtest.out" | tail -25
expect "wazuh-logtest samples" test "$logtest_rc" = 0

step "Rules: Windows event channel samples through the live analysis queue"
manager_py /tmp/bwtests/inject_events.py /tmp/bwtests/samples --windows >"$WORK/windows.out" 2>&1
windows_rc=$?
grep -v '^RULES-COVERED' "$WORK/windows.out" | tail -25
expect "Windows samples" test "$windows_rc" = 0

# ------------------------------------------------------------------------------------------------------
fim_rules=""
if [ "$QUICK" = "0" ]; then
  step "Agent: enrolment without a password, group assignment, shared configuration, file integrity rules"
  docker run -d --name "$AGENT" --hostname web01 --network "${PROJECT}_default" \
    -e WAZUH_MANAGER_SERVER=wazuh.manager -e WAZUH_AGENT_NAME=web01 \
    -v "$ROLE/tests/agent:/entrypoint-scripts:ro" wazuh/wazuh-agent:4.14.12 >/dev/null
  agent_active() { "${BWS[@]}" status 2>/dev/null | grep -Eq 'agent [0-9]+ web01 +active'; }
  expect "agent web01 enrolled and is active" wait_until 180 agent_active
  "${BWS[@]}" assign-groups
  agent_grouped() { "${BWS[@]}" status 2>/dev/null | grep -E 'agent [0-9]+ web01 ' | grep -q 'linux,web'; }
  expect "bw-siem assign-groups put web01 into linux and web" agent_grouped
  "${BWS[@]}" assign-groups | grep -q 'added to group' && { echo "FAIL  second assign-groups run changed something"; failed+=("assign-groups idempotent"); } || echo "PASS  a second assign-groups run changes nothing"
  shared_arrived() { docker exec "$AGENT" grep -q '/etc/nginx,/etc/apache2' /var/ossec/etc/shared/merged.mg; }
  expect "the agent received the shared configuration of its groups" wait_until 180 shared_arrived
  fim_ready() { [ "$(docker exec "$AGENT" grep -c 'Real-time file integrity monitoring started' /var/ossec/logs/ossec.log)" -ge 2 ]; }
  # The agent restarts itself when the shared configuration arrives; wait for real-time monitoring after that.
  wait_until 240 fim_ready || wait_until 5 docker exec "$AGENT" grep -q 'Real-time file integrity monitoring started' /var/ossec/logs/ossec.log
  sleep 5
  docker exec "$AGENT" sh -c 'echo "<?php system(\$_GET[0]); ?>" >/var/www/portal/public/uploads/invoice.php;
                              echo "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIbwtest attacker" >>/root/.ssh/authorized_keys;
                              echo "# changed" >>/etc/apache2/apache2.conf'
  for rule in 100760 100761 100762; do
    fim_alert() { docker exec "$MANAGER" grep -q "\"id\":\"$rule\"" /var/ossec/logs/alerts/alerts.json; }
    if wait_until 150 fim_alert; then echo "PASS  file integrity rule $rule fired for a real agent event"; fim_rules="$fim_rules $rule"
    else echo "FAIL  file integrity rule $rule did not fire"; failed+=("FIM rule $rule"); fi
  done
else
  echo; echo "SKIP  agent steps (--quick): file integrity rules 100760-100762 are not exercised"
  fim_rules=" 100760 100761 100762"
fi

step "Rules: every rule of level 1 and above was raised by a sample"
# 100827 is about built-in scheduled task files: only a Windows agent's file integrity monitor can raise it.
python3 - "$ROLE" "$WORK/logtest.out" "$WORK/windows.out" $fim_rules 100827 <<'PY'
import re, sys
role, outputs, extra = sys.argv[1], sys.argv[2:4], set(sys.argv[4:])
text = re.sub(r"<!--.*?-->", "", open(role + "/stack/config/wazuh_cluster/etc/rules/local_rules.xml", encoding="utf-8").read(), flags=re.S)
rules = {m.group(1) for m in re.finditer(r'<rule id="(\d+)" level="(\d+)"', text) if m.group(2) != "0"}
covered = set(extra)
for path in outputs:
    for line in open(path, encoding="utf-8", errors="replace"):
        if line.startswith("RULES-COVERED"):
            covered.update(line.split()[1:])
missing = sorted(rules - covered)
print("%d rules of level 1 and above, %d raised by samples" % (len(rules), len(rules & covered)))
if missing:
    print("not raised by any sample: " + " ".join(missing))
sys.exit(1 if missing else 0)
PY
expect "rule coverage" test $? = 0

# ------------------------------------------------------------------------------------------------------
step "Pipeline: manager -> archives.json -> Filebeat -> indexer (replay of all samples plus a marker event)"
marker="bw-marker-$(random_part)"
manager_py /tmp/bwtests/inject_events.py /tmp/bwtests/samples --replay --marker "$marker"
sleep 10
lines=$(docker exec "$MANAGER" sh -c 'wc -l </var/ossec/logs/archives/archives.json' | tr -d ' \r')
echo "archives.json holds $lines events"
expect "indexer checks" "${CHECK[@]}" indexer "$marker" "${lines:-1}"
expect "Filebeat reports no refused documents" sh -c "! docker logs $MANAGER 2>&1 | grep -E 'Cannot index event|mapper_parsing_exception|illegal_argument_exception' | head -3 | grep ."

step "Dashboards: saved objects, fields, and events behind every panel"
"${BWS[@]}" refresh-fields
# Without the agent steps (--quick) nothing produces file integrity events, so those panels stay empty.
if [ "$QUICK" = 1 ]; then expect "dashboard checks" "${CHECK[@]}" dashboards --data --no-agent
else expect "dashboard checks" "${CHECK[@]}" dashboards --data; fi

# ------------------------------------------------------------------------------------------------------
if [ "$QUICK" = "0" ]; then
  step "Run the deployment again (install.sh must be safe to repeat)"
  expect "second bw-siem deploy" "${BWS[@]}" deploy
  expect "access checks after the second deploy" "${CHECK[@]}" access
  expect "dashboards after the second deploy (no copies)" "${CHECK[@]}" dashboards
  copies() { [ "$(curl -sk -u "admin:$WAZUH_DASHBOARD_PASSWORD" "https://127.0.0.1:$BW_SIEM_PORT_DASHBOARD/api/saved_objects/_find?type=dashboard&per_page=1" | python3 -c 'import sys,json; print(json.load(sys.stdin)["total"])')" = "6" ]; }
  expect "still exactly six dashboards" copies

  step "Deploy with other passwords (the old ones must stop working, events must keep flowing)"
  export BW_TEST_OLD_DASHBOARD_PASSWORD="$WAZUH_DASHBOARD_PASSWORD" BW_TEST_OLD_API_PASSWORD="$WAZUH_API_PASSWORD"
  export WAZUH_DASHBOARD_PASSWORD="Nd5$(random_part)#!*%"
  export WAZUH_API_PASSWORD="Na6$(random_part)%*!#"
  expect "bw-siem deploy with new passwords" "${BWS[@]}" deploy
  expect "new passwords work, old and default ones are refused" "${CHECK[@]}" access
  # The manager container was created again (its environment holds the indexer password): Filebeat must
  # ship with the new one, through the same pipelines.
  docker cp "$ROLE/tests" "$MANAGER:/tmp/bwtests" >/dev/null
  marker="bw-marker-$(random_part)"
  printf '{"@timestamp":"2026-12-27T19:00:00+00:00","log_type":"edge_access","client_ip":"203.0.113.77","host":"portal.battleworld.example","method":"GET","uri":"/%s","status":200,"waf_mode":"block"}\n' "$marker" \
    | docker exec -i "$MANAGER" "$PY" /tmp/bwtests/inject_events.py --raw /var/log/nginx/access.json.log --agent edge01
  expect "an event sent after the change reaches the indexer" "${CHECK[@]}" flow "$marker"
  expect "Filebeat reports no refused documents and no refused login" sh -c "! docker logs $MANAGER 2>&1 | grep -E 'Cannot index event|mapper_parsing_exception|401 Unauthorized' | head -3 | grep ."

  step "Restart all containers (what a reboot does through the restart policy)"
  docker restart "$PROJECT-indexer" "$MANAGER" "$PROJECT-dashboard" >/dev/null
  expect "stack is back with the same passwords" "${BWS[@]}" wait
  expect "manager checks after the restart" "${CHECK[@]}" manager
  expect "Filebeat still ships archives after the restart" docker exec "$MANAGER" sh -c "grep -A1 '^ *archives:' /etc/filebeat/filebeat.yml | grep -q 'enabled: true'"
  expect "dashboards after the restart" "${CHECK[@]}" dashboards

  step "A rule file that does not load must not take the manager down"
  rules="$BW_SIEM_HOME/config/wazuh_cluster/etc/rules/local_rules.xml"
  cp "$rules" "$WORK/local_rules.good"
  printf '\n<group name="broken,">\n  <rule id="100999" level="3">\n    <if_sid>100100</if_sid>\n    <field name="action">static field, analysisd refuses this</field>\n    <description>broken on purpose</description>\n  </rule>\n</group>\n' >>"$rules"
  export BW_TEST_EXPECT_RULE_ERRORS=1   # from here on ossec.log holds the error of the broken file
  expect "bw-siem reload-rules refuses the broken file" sh -c "! python3 '$ROLE/bin/bw-siem' reload-rules"
  expect "the manager kept running with the previous rules" "${CHECK[@]}" manager
  docker restart "$MANAGER" >/dev/null
  expect "manager is back after a restart with the broken file in place" "${BWS[@]}" wait
  expect "start hook fell back to the last good rules" sh -c "docker logs $MANAGER 2>&1 | grep -q 'started with the rules and decoders of the last good start'"
  cat "$WORK/local_rules.good" >"$rules"
  expect "bw-siem reload-rules accepts the repaired file" "${BWS[@]}" reload-rules
  expect "manager checks after the reload" "${CHECK[@]}" manager
fi

step "Summary"
"${BWS[@]}" status
