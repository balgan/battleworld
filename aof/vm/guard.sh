#!/bin/bash
# Host guard for the attacker machine: what the ARTEX platform itself may reach.
#
# ARTEX's workers have no route out except its per-task scope proxy (deny by default, our allow list). The platform
# container is different: it sits on a normal Docker network and can open connections on its own, for a target that
# Turbo mode approved automatically, for example. This guard pins the platform's network to the range's entry point
# and local addresses; anything else is logged as "aof-block:" and refused.
#
#   aof-guard <edge-ip>     allow the platform to reach this range only
#   aof-guard none          allow no range (local addresses only)
#   aof-guard               re-apply the stored scope (after ARTEX was reinstalled: its network changes)
set -u
SCOPE=/etc/aof/scope
EDGE=${1:-$(cat "$SCOPE" 2>/dev/null || echo none)}
echo "$EDGE" >"$SCOPE"
iptables -w -N AOF-GUARD 2>/dev/null || iptables -w -F AOF-GUARD
iptables -w -N DOCKER-USER 2>/dev/null || true
iptables -w -C DOCKER-USER -j AOF-GUARD 2>/dev/null || iptables -w -A DOCKER-USER -j AOF-GUARD
NETS=$(docker network ls --format '{{.Name}}' 2>/dev/null | grep -E '^artex_default$' || true)
for net in $NETS; do
  for subnet in $(docker network inspect "$net" --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}'); do
    for local in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do iptables -w -A AOF-GUARD -s "$subnet" -d "$local" -j RETURN; done
    [ "$EDGE" = none ] || iptables -w -A AOF-GUARD -s "$subnet" -d "$EDGE" -j RETURN
    iptables -w -A AOF-GUARD -s "$subnet" -m conntrack --ctstate NEW -j LOG --log-prefix "aof-block: "
    iptables -w -A AOF-GUARD -s "$subnet" -j REJECT
    echo "guard: platform network $net ($subnet) may reach ${EDGE} and local addresses only"
  done
done
[ -n "$NETS" ] || echo "guard: scope ${EDGE} stored; ARTEX is not installed yet"
