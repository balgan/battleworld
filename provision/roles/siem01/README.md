# siem01: the SIEM of the range

`siem01` (10.10.90.10, Ubuntu 24.04 or 22.04, 4 vCPU, 16 GB) collects what every host of a Battleworld range logs,
turns it into alerts and shows it on six dashboards. It is Wazuh 4.14.12, single node, on Docker: open source
only, no licence, nothing to register.

```
 range hosts                         siem01
 ┌──────────────┐  1515/tcp enrol   ┌──────────────────────────────────────────────────────────────┐
 │ Wazuh agent  │ ────────────────▶ │ bw-siem-manager   wazuh-manager 4.14.12                      │
 │ (Linux and   │  1514/tcp events  │   decoders + rules (Battleworld ids 100100-100999)           │
 │  Windows)    │ ────────────────▶ │   alerts.json (level 3+)      archives.json (every event)    │
 └──────────────┘                   │   Filebeat ──────────────┐                                   │
                                    │                          ▼                                   │
 operator                           │ bw-siem-indexer   wazuh-indexer (OpenSearch), 127.0.0.1:9200 │
 ┌──────────────┐  443/tcp          │   wazuh-alerts-4.x-*  wazuh-archives-4.x-*                   │
 │ browser      │ ────────────────▶ │   template "battleworld", pipeline "battleworld-normalize"   │
 └──────────────┘                   │ bw-siem-dashboard wazuh-dashboard, six Battleworld dashboards│
                                    └──────────────────────────────────────────────────────────────┘
                                      log shipper (every 5 minutes) ──▶ gs://<evidence bucket>/hosts/siem01/
```

Published ports: 1514 and 1515 (agents), 443 (dashboard). The indexer (9200) and the manager API (55000) listen
on the loopback address of the host only.

## Files of this role

| Path | What it is |
|---|---|
| `install.sh` | Host provisioning step: kernel setting, Docker, copies `stack/` to `/opt/battleworld/siem`, runs `bw-siem deploy`, installs the timers |
| `bin/bw-siem` | Deploys and operates the stack (Python, standard library). Installed as `/usr/local/sbin/bw-siem` |
| `stack/docker-compose.yml`, `stack/generate-certs.yml` | The three containers and the certificate generator, from the official `wazuh-docker` v4.14.12 single-node layout |
| `stack/config/wazuh_cluster/wazuh_manager.conf` | Manager `ossec.conf`: `logall_json`, enrolment without password, vulnerability detection, syscollector |
| `stack/config/wazuh_cluster/etc/rules/local_rules.xml` | The Battleworld rules |
| `stack/config/wazuh_cluster/etc/decoders/local_decoder.xml` | The Battleworld decoders |
| `stack/config/wazuh_cluster/etc/lists/audit-keys` | auditd key list (the Wazuh defaults plus the keys of `provision/linux/common/audit.rules`) |
| `stack/config/wazuh_cluster/shared/<group>/agent.conf` | Shared agent configuration of the groups `windows`, `dc`, `linux`, `web` |
| `stack/config/wazuh_cluster/entrypoint-scripts/10-battleworld.sh` | Runs in the manager container at every start: enables Filebeat archives, makes the Wazuh ingest pipelines call the Battleworld pipeline, validates rules |
| `stack/config/wazuh_indexer/bw-template.json`, `bw-pipeline.json` | Index template and ingest pipeline |
| `stack/config/wazuh_dashboard/battleworld-dashboards.ndjson` | Saved objects (generated, do not edit) |
| `dashboards/build_dashboards.py` | Generator of that file |
| `ship.conf` | Files of this host for the evidence bucket |
| `tests/` | Local end-to-end test and the sample log lines of every rule |

On the host, after provisioning:

| Path | Content |
|---|---|
| `/opt/battleworld/siem/` | The stack: compose files, `config/`, `hosts.json` (copy of the bundle's `config/hosts.json`) |
| `/opt/battleworld/siem/.env` | Settings and passwords written by `bw-siem render` (root only). The timers read it |
| `/opt/battleworld/siem/config/wazuh_indexer_ssl_certs/` | Private CA and certificates, generated at install |
| `/var/log/wazuh-manager/` | Link to the manager's log volume (`/var/lib/docker/volumes/bw-siem_wazuh_logs/_data`) |
| `/var/log/wazuh-manager/alerts/alerts.json` | Alerts (rule level 3 and above), one JSON object per line |
| `/var/log/wazuh-manager/archives/archives.json` | Every event received, decoded, one JSON object per line |
| `/var/log/wazuh-manager/{alerts,archives}/<year>/<Mon>/ossec-*-<day>.json.gz` | Daily rotations |
| `/etc/systemd/system/bw-siem-groups.timer`, `bw-siem-fields.timer`, `bw-siem-prune.timer` | Group assignment every minute, field list refresh every 30 minutes, disk space check every 30 minutes |
| `/etc/sysctl.d/90-battleworld-siem.conf` | `vm.max_map_count = 262144`, written only where the system value is lower (Ubuntu 22.04; 24.04 has more already) |

## Inputs

From `config/role.env` and `config/host.env` of the bundle:

| Variable | Use |
|---|---|
| `WAZUH_DASHBOARD_PASSWORD` | Password of `admin` (dashboard and indexer). 8 to 64 characters from letters, digits and `!#%*@._+=:,?~^-` |
| `WAZUH_API_PASSWORD` | Password of the manager API user `wazuh-wui`. Same characters, and it needs an upper case letter, a lower case letter, a digit and a symbol (the Wazuh API refuses anything weaker) |
| `BW_WAZUH_VERSION` | Image tag of the three containers. The configuration here was written for and tested with 4.14.12; another value works only within the same minor version and is logged as a warning |
| `BW_COMPANY_NAME` | Browser title of the dashboard (`<company> SIEM`) |
| `BW_HOST`, `BW_EVIDENCE_BUCKET` | Used by the common log shipper |
| `config/hosts.json` | Operating system and role of every host, for the group assignment |

No default password survives: the stock indexer accounts (`kibanaro`, `logstash`, `readall`, `snapshotrestore`) are
not created, `admin` and `kibanaserver` get new hashes before the first start, the manager image gives the API
user `wazuh` a random password. The test checks that the well-known defaults are refused.

Running the provisioning again with other passwords replaces the old ones: `bw-siem deploy` writes the new
hashes, loads them into the indexer with `securityadmin` when the indexer refuses the new password, and creates
the manager and dashboard containers again with the new values. The old passwords stop working.

The files that hold these values (`/opt/battleworld/siem/.env`, `config/wazuh_dashboard/wazuh.yml`,
`config/wazuh_indexer/internal_users.yml`) are below `/opt`, which the common telemetry watches with
`report_changes`. The `linux` group marks them `nodiff`: a change is reported, their text is not.

Agent enrolment on 1515 needs no password. That is by design of the range: any host that can reach the port
can register.

## Operating it

```
bw-siem status           containers, indices, ingest pipelines, agents with their groups
bw-siem deploy           everything install.sh does to the stack; safe to repeat
bw-siem postconfig       template, pipeline, groups, dashboards again (after editing files under /opt/battleworld/siem/config)
bw-siem reload-rules     check rules and decoders, then restart the manager so that it uses them
bw-siem assign-groups    group assignment now (the timer does it every minute)
bw-siem refresh-fields   re-read the field lists of the two index patterns
bw-siem export           ship new alert and archive data to the evidence bucket now
bw-siem prune            remove the oldest days of raw events when the disk is 80% full (timer, every 30 minutes)
docker logs bw-siem-manager | bw-siem-indexer | bw-siem-dashboard
```

Sign in at `https://<siem01>/` as `admin`. The landing page is the dashboard "Battleworld: Range overview";
the Wazuh application itself (agents, inventory, vulnerabilities, rule browser) is in the menu on the left.

## Agent groups

Agents enrol into `default`. Every minute `bw-siem assign-groups` (timer `bw-siem-groups`) adds each enrolled
agent to its groups; an agent that already has them is left alone.

| Host | Groups | Decided by |
|---|---|---|
| `dc01` (any `dc<N>`, or a role with "domain controller") | `windows`, `dc` | `hosts.json`: `os` is `windows` |
| `ws*`, `fs01`, `ca01`, `iis01` and every other Windows host | `windows` | `hosts.json`: `os` is `windows` |
| `web01`, `edge01` (any `web<N>`, `edge<N>`) | `linux`, `web` | `hosts.json`: `os` is `linux` |
| every other Linux host | `linux` | `hosts.json`: `os` is `linux` |
| a host that is not in `hosts.json` | `windows` or `linux` | the operating system the agent reports |

What the groups push to their agents (`stack/config/wazuh_cluster/shared/<group>/agent.conf`):

* `windows`: event channels (Security, System, Application, Sysmon, PowerShell, Defender, AppLocker, Task
  Scheduler, WMI, WinRM, BITS, Print Service, Terminal Services, SMB server, NTLM, Kerberos, DNS client, firewall),
  syscollector with hotfixes, real-time file integrity on web roots, public folders, task folders and startup.
* `dc`: KDC, DNS server audit, DFS replication, AD web services, real-time file integrity on SYSVOL.
* `linux`: syscollector, real-time file integrity on systemd units, cron, PAM, SSH configuration, `/usr/local`.
* `web`: real-time file integrity on the nginx, Apache, ModSecurity and PHP configuration.

The log files of a Linux host are declared by its own provisioning (`common/wazuh-localfiles.xml` plus the role's
`wazuh-localfiles.xml`), not by a group. Windows hosts declare their channels and log files locally as well
(`provision/windows/common/wazuh-localfiles.xml` and the roles' files); the channels of the `windows` and `dc`
groups repeat most of them and add a few, which is harmless (see the notes below the matrix).

To change a group: edit its `agent.conf` under `/opt/battleworld/siem/config/wazuh_cluster/shared/`, run
`bw-siem postconfig`. Agents pick the change up within a minute and restart themselves.

## Log source matrix

All Battleworld rules have ids from 100100 to 100999 and the group `battleworld`. Levels: 0 groups a source
(never shown), 2 labels an ordinary event in the archives, 3 to 6 are informational alerts, 7 to 9 deserve a look,
10 and above are detections, 13 and above are near-certain attack steps. Every rule of level 8 and above carries
MITRE ATT&CK technique ids.

| Source | Host | Path or channel | Decoder | Rule ids | Rule group |
|---|---|---|---|---|---|
| nginx access log (JSON) | edge01 | `/var/log/nginx/access.json.log` | `json` | 100100-100126 | `bw_edge` |
| ModSecurity v3 audit log (JSON, OWASP CRS) | edge01 | `/var/log/modsec/audit.log` | `json` | 100140-100181 | `bw_waf` |
| Customer portal request log (JSON) | web01 | `/var/www/portal/storage/logs/app.log` | `json` | 100200-100227 | `bw_portal` |
| Internal API request log (JSON) | app01 | `/var/lib/internal-api/logs/api.log` | `json` | 100240-100260 | `bw_api` |
| Apache access logs, PHP error log | web01 | `/var/log/apache2/{website,portal}_access.log`, `php_errors.log` | `web-accesslog`; PHP lines arrive under `roundcube` (same date prefix) | 100270-100284 | `bw_apache` |
| Gitea and Jenkins access logs | dev01 | `/var/log/gitea/access.log`, `/var/log/jenkins/access.log` | `web-accesslog` | 100270-100284 | `bw_apache` |
| Shell commands (syslog tag `shell`) | every Linux host | `/var/log/shell-commands.log` | `bw-shell` | 100300-100319 | `bw_shell` |
| auditd | every Linux host | `/var/log/audit/audit.log` | `auditd` | 100330-100356 | `bw_audit` |
| SSH, sudo, PAM | every Linux host | `/var/log/auth.log`, `/var/log/syslog` | Wazuh (`sshd`, `sudo`, `pam`) | stock Wazuh rules | `sshd`, `sudo`, `pam` |
| Security (Kerberos, logons, AD changes, AD CS, shares, log clearing) | dc01, ca01, fs01, ws* | `Security` | `windows_eventchannel` | 100400-100435, 100490-100493 | `bw_windows`, `bw_ad` |
| Remote desktop, WinRM, WMI | every Windows host | `TerminalServices-*`, `WinRM/Operational`, `WMI-Activity/Operational` | `windows_eventchannel` | 100440-100447 | `bw_windows` |
| Microsoft Defender | every Windows host | `Windows Defender/Operational` | `windows_eventchannel` | 100450-100453 | `bw_windows` |
| PowerShell script blocks | every Windows host | `PowerShell/Operational` (4104) | `windows_eventchannel` | 100455-100459 | `bw_windows` |
| Sysmon (process, file, network, LSASS access) | every Windows host | `Sysmon/Operational` | `windows_eventchannel` | 100460-100483 | `bw_windows` |
| Suricata | sensor01 | `/var/log/suricata/eve.json` | `json` | 100600-100607 | `bw_network`, `suricata` |
| Zeek (notice, conn, kerberos, dce_rpc, smb_files, ntlm, http, dns) | sensor01 | `/opt/zeek/logs/current/*.log` | `json` | 100620-100647 | `bw_network`, `zeek` |
| Kubernetes audit log | k8s01 | `/var/log/k3s/audit.log` | `json` | 100650-100664 | `bw_k8s` |
| Falco | k8s01 | `/var/log/falco.log` | `json` | 100670-100674 | `bw_k8s`, `falco` |
| Gitea | dev01 | `/var/log/gitea/gitea.log`, `router.log` | `bw-gitea` | 100680-100691 | `bw_cicd` |
| Jenkins | dev01 | `/var/log/jenkins/jenkins.log`, `audit.log.N` | `bw-jenkins`, `bw-jenkins-audit` | 100700-100717 | `bw_cicd` |
| PostgreSQL 12 | app01 | `/var/log/postgresql/postgresql-12-main.log` | `bw-postgresql` | 100720-100729 | `bw_db` |
| Postfix, Dovecot | mail01 | `/var/log/mail/mail.log` | Wazuh `postfix`, `dovecot` (+ `dovecot-bw-passdb`) | 100740-100744 | `bw_mail` |
| Roundcube sign-ins | mail01 | `/var/log/roundcube/userlogins.log`, `errors.log` | `roundcube` (replaced here) | 100743, 100745 | `bw_mail` |
| Roundcube access log | mail01 | `/var/log/roundcube/access.log` | `web-accesslog` | 100746 | `bw_mail` |
| File integrity monitoring | every host | syscheck | Wazuh | 100760-100762 | `bw_fim` |
| IIS access log (W3C) | iis01, ca01 | `C:\inetpub\logs\LogFiles\W3SVC1\u_ex*.log` | `web-accesslog-iis6` | 100780-100795 | `bw_iis` |
| Intranet application log | iis01 | `C:\inetpub\intranet\App_Data\logs\intranet-*.log` | `bw-intranet` | 100800-100817 | `bw_intranet` |

Free id ranges: 100500-100599, 100830-100899, 100900-100999.

Sources without Battleworld rules (Redis log, nginx error log, Docker container logs, `ss` listening sockets)
are collected, archived and matched by the stock Wazuh rules.

### Notes on single sources

* **Shell commands** reach the manager twice, from `/var/log/shell-commands.log` and from `/var/log/syslog`.
  Rule 100301 drops the syslog copy.
* **Windows Security 5145, 4663, 4656, 4660, 4670, 4907** (share and object access) are written by the hosts
  (`provision/windows/common/telemetry.ps1` sets the audit policy, `fs01` audits its shares) but the Wazuh
  agent does not send them unless its local configuration is changed: the default `ossec.conf` of the
  Windows agent reads `Security` with a query that leaves these ids out, and an agent that finds a channel
  twice keeps the first definition, the local one (logcollector warning 1958), so the `Security` entry of
  the `windows` group cannot replace it. Rules 100433-100435 (5145) stay silent until the Windows
  provisioning replaces that query in `C:\Program Files (x86)\ossec-agent\ossec.conf`, for example with
  the one of `shared/windows/agent.conf`:
  `Event/System[EventID != 5156 and EventID != 5158 and EventID != 5447 and EventID != 4658 and EventID != 4690 and EventID != 4703 and EventID != 5152 and EventID != 5157]`.
  The same administrative share and credential file accesses are also seen on the wire (Zeek, 100636-100641).
* **Event channels named both on the host and in a group** (most of them are) are read once: same rule, the
  first definition wins, the repeat is dropped with a warning in the agent's log.
* **IIS**: the stock decoder expects a `cs(Cookie)` column and reads the substatus as the status when it is
  missing. The Battleworld rules read the status from the end of the line, so the column set of
  `provision/windows/roles/iis01` must stay as it is (ending in `sc-status sc-substatus sc-win32-status sc-bytes
  cs-bytes time-taken`).
* **Roundcube**: the stock decoder takes no fields from a line with the `X-Forwarded-For` note. The decoders
  here do, and they use the forwarded address as the source (the address that connected is the edge proxy).
* **ModSecurity**: the agent cuts lines after 64 KB. A request with a very large body is archived incomplete and
  is then not decoded as JSON.
* **Zeek** must keep JSON output with its default field names, and the path must contain `zeek/`.

### Portal audit fields

The portal keeps its audit trail in the database only. Two rules can use it when it is also written to
`app.log`: add `audit_action` and `audit_detail` to the request log line of a request that wrote an audit record
(`"audit_action": "upload_document", "audit_detail": "document_id=41 name=cv.php type=text/plain size=312"`).
Rule 100215 (script uploaded as a document) depends on it; without the fields the upload is still seen by the
route rules, by the Apache rules when the script is requested, by auditd (`webroot_write`) and by file integrity
monitoring (100760).

## Index template and pipeline

Filebeat sends alerts and archives through the Wazuh pipelines into daily indices. Two additions make every
source indexable and comparable (`bw-siem deploy` installs them before the manager writes its first event):

* Template `battleworld` (order 1, on top of the Wazuh template): one shard, strings longer
  than 8191 characters are kept but not indexed (a large request body would otherwise refuse the document),
  free-form objects are stored but not indexed (`data.requestObject`, `data.responseObject`, `data.annotations`,
  `data.output_fields`, `data.transaction.request.headers`, `data.transaction.response.headers`; their text is
  searchable through `full_log`), numbers used in charts are numbers (`data.bytes_sent`, `data.request_time`,
  `data.duration_ms`, `data.orig_bytes`, `data.resp_bytes`).
* Pipeline `battleworld-normalize`, called as the last step of the two Wazuh pipelines
  (`filebeat-7.10.2-wazuh-alerts-pipeline`, `filebeat-7.10.2-wazuh-archives-pipeline`). The start hook of the
  manager adds that step to the pipeline files of Filebeat and sets `filebeat.overwrite_pipelines`, so Filebeat
  loads the extended pipelines at every connection; `bw-siem postconfig` checks what the indexer holds and
  repairs it, `bw-siem status` shows it (`ingest: alerts pipeline ok`). The index setting `final_pipeline` is
  not used: the Wazuh pipeline renames the target index with a date expression, and the indexer then finds no
  final pipeline for it (seen in the test: no document was normalised and every Zeek event was refused).
  What the pipeline does:
  * Zeek `id.orig_h`, `id.orig_p`, `id.resp_h`, `id.resp_p` become `data.src_ip`, `data.src_port`,
    `data.dest_ip`, `data.dest_port` (the names Suricata uses; `data.id` is a keyword in the Wazuh template),
    and `data.zeek_log` names the Zeek log (`conn`, `dns`, ...).
  * edge `data.tls` (a string) becomes `data.tls_version` (Suricata's `data.tls` is an object).
  * `data.timestamp` becomes `data.event_time` (the Wazuh template wants a date format the sources do not use).
    The time of the event is `timestamp` as always.
  * Any other field whose shape contradicts the mapping is moved to `<name>_object` or `<name>_value` instead
    of losing the document.
  * `bw.src_ip`, `bw.src_scope` (`internal` or `external`) and `bw.user` are filled from whatever the source
    calls them (`data.srcip`, `data.client_ip`, `data.transaction.client_ip`, `data.ip`, `data.src_ip`,
    `data.win.eventdata.ipAddress`, `data.sourceIPs`, ... and `data.dstuser`, `data.win.eventdata.targetUserName`,
    `data.user.username`, `data.shell.user`, ...). The dashboards chart these three fields.
  * External addresses get `GeoLocation` when the Wazuh pipeline has not set it.

## Dashboards

Imported from `battleworld-dashboards.ndjson` with fixed ids (importing again replaces, never duplicates).
Default time range: last 24 hours, refresh every minute, light theme, times in UTC.

| Dashboard | Id | Shows |
|---|---|---|
| Battleworld: Range overview (landing page) | `bw-dash-overview` | Alert and event counts, alerts by severity and by source, events per host, ATT&CK techniques and tactics, top sources and rules, latest high alerts |
| Battleworld: Web and WAF | `bw-dash-web` | Edge requests by status, WAF mode of this range, blocked against detected, attack classes and CRS messages, attacking addresses, attacked paths, user agents, portal, internal API, Apache, IIS and intranet alerts |
| Battleworld: Identity and Active Directory | `bw-dash-identity` | Sign-in results, failures by account and by source, password guessing, Kerberos ticket encryption, logon types, AD and AD CS detections, account and group changes, mail and web sign-ins |
| Battleworld: Endpoint activity | `bw-dash-endpoint` | Shell commands, Windows process starts, PowerShell, Linux and Windows detections, audit keys, file integrity, Defender, containers, vulnerable packages |
| Battleworld: Network | `bw-dash-network` | Suricata alerts and signatures, Zeek protocol detections, connections by service, conversations, ports, DNS names, notices |
| Battleworld: Attack timeline | `bw-dash-timeline` | Alerts tagged `attack` by tactic over time, tactic by host, first and last time of every tactic, host, technique and source, and the events themselves |

Alert panels read `wazuh-alerts-*`, volume panels read `wazuh-archives-*`. Both index patterns use `timestamp`.

To change a dashboard: edit `dashboards/build_dashboards.py`, run it, copy the new `.ndjson` to
`/opt/battleworld/siem/config/wazuh_dashboard/` and run `bw-siem postconfig`. Changes made in the browser are
overwritten by the next import.

## Adding a rule

1. Get a real line of the log. If it is JSON or a format Wazuh knows, there is nothing to decode. Otherwise add
   a decoder to `local_decoder.xml` (the existing ones are short examples).
2. Add the rule to the group of its source in `local_rules.xml`, with a free id in that source's range:

   ```xml
   <rule id="100127" level="10">
     <if_sid>100100</if_sid>                              <!-- the level 0 rule of the source -->
     <field name="uri" type="pcre2">(?i)^/\.git/</field>
     <description>Edge: git metadata requested by $(client_ip): $(uri)</description>
     <mitre><id>T1213.003</id></mitre>
     <group>info_disclosure,attack,</group>
   </rule>
   ```

   Things that are easy to get wrong (all found the hard way while writing the existing rules):
   * Among the children of one rule, level 0 is tried first, then the highest level down. A detection needs a
     higher level than the catch-all of its source, and it is not tried at all once a sibling of higher level
     matched.
   * `action`, `id`, `url`, `status`, `protocol`, `srcip`, `dstuser` and a few more are fixed fields: match them
     with `<action>`, `<id>`, `<url>`, `<status>`, not with `<field name=...>`.
   * A JSON string field `user` arrives as `dstuser`; numbers arrive as strings; empty strings do not arrive.
   * Fields inside an array of objects cannot be matched with `<field>`: use `<regex>` on the line.
   * Write `<` and `&` in patterns as `\x3c` and `\x26`.
   * A frequency rule counts events whose final rule is the one named in `<if_matched_sid>`. When children take
     the event over, count a group with `<if_matched_group>`.
   * Tag a rule `attack` when it is a step of an attack: the Attack timeline shows exactly those.
3. Add a sample to `tests/samples/<source>.samples`:

   ```
   @@ git metadata probe | rule=100127
   {"@timestamp":"2026-12-27T19:00:00+00:00","log_type":"edge_access","client_ip":"203.0.113.50","method":"GET","uri":"/.git/config","status":404, ...}
   ```

   `rule=none` means "must not alert", `repeat=5` sends the lines five times (`%N%` is the run number), `win`
   marks a Windows event written as JSON (see `tests/inject_events.py`).
4. Run `tests/run-tests.sh --quick` (or the whole test).
5. On a running range: put the files into `/opt/battleworld/siem/config/wazuh_cluster/etc/` and run
   `bw-siem reload-rules`. It refuses a file that does not load and leaves the running manager alone. Should a
   broken file be in place at a restart anyway, the manager starts with the rules of its last good start and
   says so in `docker logs bw-siem-manager`.

## Evidence export

The common log shipper (`provision/linux/common/bw-ship-logs.py`, every 5 minutes, at shutdown, and on demand
with `bw-siem export`) uploads the files of `ship.conf`. The host's service account can only create objects, so
every upload has a new name:

| What | Object |
|---|---|
| New lines of `alerts.json`, `archives.json`, manager `ossec.log`, `api.log` | `gs://<bucket>/hosts/siem01/logs/var/log/wazuh-manager/<file>/<UTC time>-<offset>.gz` |
| Finished daily rotations | `gs://<bucket>/hosts/siem01/files/var/log/wazuh-manager/{alerts,archives}/<year>/<Mon>/ossec-*-<day>.json.gz` |

The indexer data is not exported: `archives.json` holds every event with its decoded fields and the rule that
matched, and can be loaded into any Wazuh indexer again.

## Test

`tests/run-tests.sh` runs on a workstation with Docker (about 8 minutes). It deploys the stack with `bw-siem deploy` from a copy of
`stack/` (containers, volumes and network named `bwtest-siem*`, loopback ports 18443, 19200, 15500, 11514, 11515,
1 GB heap, vulnerability detection off) and checks:

* logins with the supplied passwords on API, indexer and dashboard; the default passwords are refused
* groups and their `agent.conf`, all rules and decoders loaded, no configuration errors
* every sample line raises its rule: `wazuh-logtest` for log lines, the live analysis queue for Windows events
  (logtest has no event channel decoder); every rule of level 1 and above has a sample
* a real agent container enrols without a password, lands in `linux` and `web`, receives the shared
  configuration, and its file changes raise the file integrity rules
* a marker event sent to the manager is found in `wazuh-archives-*`; all archived events are indexed, none
  refused; the Wazuh pipelines call the Battleworld pipeline, and edge, Zeek and Windows events carry its fields
* the six dashboards exist, every panel resolves, every field exists and every panel has events behind it
* a second `bw-siem deploy` (nothing duplicated), a deployment with other passwords (old ones refused, events
  keep flowing), a restart of all containers, and a rule file that does not load (refused by
  `bw-siem reload-rules`; at a restart the manager falls back to the rules of its last good start)

It removes everything it created. What it cannot cover, because it needs the real host: `install.sh` itself
(packages, sysctl, systemd timers, the link under `/var/log`), the upload to the bucket, vulnerability detection
with its feed download, and Windows agents (their events are replayed in the format an agent sends).
