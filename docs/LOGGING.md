# Logging and evidence

Battleworld exists to be attacked while somebody watches. Every instance therefore records what
happens in three independent ways, so a finding can be cross-checked and nothing depends on a single
agent staying alive on a compromised host:

1. **The evidence bucket** - an append-only Cloud Storage bucket per instance holding raw logs from
   every host, platform logs from GCP, network captures, and a description of the instance itself.
2. **The SIEM** (`siem01`) - Wazuh with its indexer and dashboards, fed live by an agent on every
   host, for searching and visualising a run while it is in progress.
3. **The network sensor** (`sensor01`) - a copy of all traffic inside the range, analysed by Suricata
   and Zeek and kept as full packet capture.

```
 hosts ──agent──────────────► siem01 (Wazuh manager, indexer, dashboards)
   │                             ▲
   ├─shipper (every 5 min)──► evidence bucket ◄── GCP log sink (flow, firewall, NAT, DNS, audit)
   │                             ▲
   └─mirrored packets──► sensor01 (Suricata, Zeek, pcap) ──agent + shipper──┘
```

## 1. The evidence bucket

`gs://<instance-id>-evidence-<project-number>`, created in the instance's region. `status.sh` and the
summary printed by `start.sh` show the exact name.

Properties that matter for evidence:

- Range hosts hold `storage.objectCreator` only. They can add objects but cannot list, read, overwrite
  or delete them, so an attacker who owns a host (or the leaked deploy key) cannot tamper with what was
  already shipped or read the answer key.
- Object versioning is on and public access prevention is enforced.
- `./destroy.sh <instance-id>` keeps the bucket; only `--purge` deletes the evidence.
- Platform logs reach the bucket in hourly batches, so the last hour of flow, firewall and audit logs
  arrives after the range is gone (up to two or three hours later). `destroy.sh` therefore never
  deletes the bucket in the same breath as the log sink. With `--purge` it deletes every object, marks
  the bucket (label `bw-purge-after`) and leaves it empty for three hours; a lifecycle rule removes
  whatever still arrives, and the next `start.sh` or `destroy.sh` run in the project removes the bucket
  itself. Deleting a sink's bucket while a batch is still pending is what makes Google send the
  project owner an "[ACTION REQUIRED] Cloud Logging sink configuration error" email.

### Layout

| Prefix | Contents |
|---|---|
| `meta/` | `instance.json` (parameters of the run), `company.json` (the generated company including every credential), `ANSWER-KEY.md` and the lists of secrets planted in documents, mail and code, `SUMMARY.md`, `terraform.tfvars.json`, `warnings.txt` when provisioning reported any |
| `hosts/<host>/evtx/<channel>/` | Windows event logs as gzip-compressed `.evtx` exports. Each object holds the records added since the previous export; the name carries the UTC time and the first and last record ID |
| `hosts/<host>/logs/<name>/` | Text logs, shipped incrementally as gzip objects cut on line boundaries. The name carries the UTC time and the byte offset, so objects sort and concatenate back into the original file |
| `hosts/<host>/files/` | Files shipped whole once they are complete: rotated Zeek logs, finished packet captures, Jenkins build logs |
| `compute.googleapis.com/…`, `cloudaudit.googleapis.com/…`, `dns.googleapis.com/…` and similar | Platform logs written by the project log sink, in Cloud Logging's hourly JSON batches |

### What each host ships

Every Windows host (domain controller, CA, file server, IIS, workstations):

- Event channels: Security, System, Application, Sysmon, PowerShell (both), Defender, Task Scheduler,
  Terminal Services (session manager, connection manager, RDP core), WMI activity, WinRM, SMB server and
  client security, BITS, DNS client, NTLM, Print Service, Windows Firewall, Group Policy, CAPI2 and LSA.
- PowerShell transcripts from `C:\PSTranscripts` and the provisioning log.
- `iis01` adds IIS W3C logs, HTTP.sys error logs and the intranet application log.

The audit policy is set for attack visibility rather than for a realistic default: logon and account
events, Kerberos and NTLM authentication, directory service access and changes, process creation with
command lines, file share and file system access, registry, SAM, DPAPI, RPC and certificate services.
A scheduled task re-applies it hourly so that a domain GPO or an intruder cannot silently turn it down.
PowerShell module, script block and transcription logging are on. Sysmon runs with a configuration
that covers process creation, network connections, image loads from unusual paths, driver loads,
process access (LSASS), file creation and deletion, registry persistence keys, named pipes, WMI
subscriptions, DNS queries and process tampering.

Every Linux host:

- `syslog`, `auth.log`, `kern.log`, package history, `auditd` (`audit.log`), a log of every shell
  command with user and working directory, shell history files, the Wazuh agent log and the
  provisioning log.

Role-specific additions:

| Host | Extra logs |
|---|---|
| `edge01` | nginx access log as JSON (one record per request, with request ID, real client address, upstream, timing and the WAF verdict), nginx errors, the ModSecurity audit log as JSON (full request and matched rules), certificate issuance log |
| `web01` | Apache access and error logs for the website and the portal, the portal's application log, contact and newsletter form submissions |
| `app01` | PostgreSQL log with statements, the internal API's request and application logs, Redis |
| `mail01` | Postfix and Dovecot (`mail.log`), Roundcube access, login, error and send logs |
| `dev01` | Gitea, Jenkins (server, HTTP access, audit), container logs, and each Jenkins build log when it finishes |
| `k8s01` | Kubernetes API audit log, Falco alerts, pod logs |
| `sensor01` | Suricata `eve.json` and `fast.log`, live and rotated Zeek logs, five-minute pcap files |

The shipper runs every five minutes from a systemd timer (Linux) or a scheduled task named
"Battleworld Log Shipping" (Windows); Linux hosts flush once more during a clean shutdown. It keeps its
position per file or channel on local disk; if a host is rebuilt, shipping starts again from the
beginning and the bucket simply gains new objects.

### Platform logs

A project log sink named `<instance-id>-evidence` copies every Cloud Logging entry that mentions the
instance ID into the bucket:

- **VPC flow logs** for every subnet, unsampled, five-second aggregation, with full metadata.
- **Firewall rule logs** for connections from outside to the edge proxy, operator access to the SIEM,
  every outbound connection from a range host, and everything the firewall drops (port scans of the
  public addresses, attempts from inside the range to reach the SOC subnet). Traffic between range
  hosts is allowed by design and is recorded by the flow logs and the sensor instead.
- **Cloud NAT logs** for outbound connections from hosts without a public address.
- **Cloud DNS query logs** for every name a host resolves through the VPC resolver.
- **Admin activity audit logs** for the instance's VMs, buckets and service accounts. This is where use
  of the leaked deploy key shows up (`compute.instances.setMetadata`, serial console reads).
- **Serial console and guest agent output**, including startup script runs and SSH keys or Windows
  accounts pushed through instance metadata.

`./start.sh --audit-logs` additionally turns on Data Access audit logs for the project (who read which
bucket object, who listed which instance). That setting is project-wide and noisy, so it is off unless
asked for.

### Reading the bucket

```bash
gcloud storage ls gs://<bucket>/hosts/
```

```bash
gcloud storage cp -r gs://<bucket>/hosts/dc01/evtx/Security ./dc01-security
```

Text logs decompress and concatenate in name order:

```bash
gcloud storage cat 'gs://<bucket>/hosts/edge01/logs/var/log/modsec/audit.log/*' | gunzip -c | jq .
```

EVTX exports open in Event Viewer or parse with tools such as Chainsaw, Hayabusa or `evtx_dump` after
`gunzip`. Because each export is a regular event log file, Sigma-based tooling works on them unchanged.

## 2. The SIEM

`siem01` runs the open-source Wazuh stack (manager, indexer and dashboard, version 4.14) as three
containers. It sits in its own subnet with a public address that only the operator CIDRs given to
`start.sh` can reach; the range itself can only talk to it on the agent ports (1514 and 1515).

- URL, user and password are printed in the summary at the end of `start.sh` and stored in
  `instances/<instance-id>/SUMMARY.md`. The certificate is self-signed.
- Every host runs a Wazuh agent that enrols by itself during provisioning. The manager sorts agents
  into the groups `windows`, `dc`, `linux` and `web` and pushes each group its configuration: Windows
  event channels (including Sysmon and PowerShell), Linux auth, audit and syslog, and the
  role-specific application logs listed above. File integrity monitoring watches web roots and web
  server configuration, cron, systemd units, SSH and PAM configuration, `/usr/local`, `C:\inetpub`,
  `C:\Users\Public` and SYSVOL on the domain controller.
- The manager archives every event it receives, not only those that raise an alert, so the dashboards
  can show activity that no rule matched. Alerts are in `wazuh-alerts-*`, everything in
  `wazuh-archives-*`. Both are also shipped to the evidence bucket as JSON (`hosts/siem01/`).
- Around 390 custom rules (IDs 100100 to 100849, group `battleworld`) with their decoders cover the
  range's own applications and the attack techniques its weaknesses invite: the edge proxy and
  ModSecurity, portal, internal API, intranet and IIS, shell commands and auditd, Windows Security,
  AD and AD CS abuse, RDP, WinRM and WMI, PowerShell, Sysmon, Defender, Suricata, Zeek, Kubernetes
  audit, Falco, Gitea, Jenkins, PostgreSQL, mail and file integrity. Rules carry MITRE ATT&CK
  technique IDs. Every rule has a sample log line under `provision/roles/siem01/tests/samples/`.
- Vulnerability detection is on: the dashboards list the missing patches of the deliberately old
  operating systems.

Six dashboards are installed (menu: Dashboards). The first one is the landing page.

| Dashboard | Shows |
|---|---|
| Battleworld: Range overview | How much is collected and from which hosts, alerts over time by severity, source and host, ATT&CK tactics and techniques, top source addresses and rules |
| Battleworld: Web and WAF | Requests at the edge by status, WAF events by outcome (blocked or only detected), attack classes and rule messages, attacking addresses and attacked paths, alerts from the portal, the internal API, the web server and the intranet |
| Battleworld: Identity and Active Directory | Sign-ins and failures by account, source and service, password guessing, Kerberos service ticket encryption types, AD and AD CS attack detections, account and group changes, privileged account activity |
| Battleworld: Endpoint activity | Shell commands by user, Windows process starts, PowerShell script blocks, file integrity changes, malware detections, containers and Kubernetes, vulnerable packages |
| Battleworld: Network | Suricata alerts by category and signature, Zeek connections by service, top conversations, destination ports, DNS names, lateral movement alerts |
| Battleworld: Attack timeline | The attack as a sequence: tactics over time and per host, first and last time each tactic, technique, host and source address was seen, and every event behind it. Meant to be read next to the attack framework's own log |

Adding a rule: edit `local_rules.xml` on `siem01` under `/opt/battleworld/siem/config/wazuh_cluster/etc/rules/`
and run `sudo bw-siem reload-rules`, which validates before it restarts anything.
[`provision/roles/siem01/README.md`](../provision/roles/siem01/README.md) describes the stack in detail.

### What the SIEM leaves out, and how long it keeps things

The bucket is the complete record; the SIEM is the working copy. An idle range of 15 hosts sends it
about 800 events a minute (measured over an idle window: roughly 1.2 million a day, about 1 GB of index). To get there, a few
sources that say the same thing twice or only describe Windows being Windows are not forwarded to the
SIEM. All of them are still in the bucket as EVTX or `audit.log`:

| Left out of the SIEM | Why |
|---|---|
| Security 4689 (process exit), 4658, 4690, 4703, Windows Filtering Platform 5152 to 5158 | Volume without detection value; process starts (4688 and Sysmon 1) are kept |
| Privilege Use auditing (4673, 4674) | Switched off on the hosts: the profile and diagnostics services alone write thousands an hour |
| `Microsoft-Windows-DNS-Client/Operational` | Six to eight events per lookup; Sysmon event 22 has every query with its answer |
| `Windows PowerShell` events 600 and 800 | 800 repeats 4103 of the Operational channel; 400 and 403 (engine start, with version) are kept |
| Sysmon: .NET native image compilation, Defender's own disk and process access, anonymous pipes, a handful of registry keys Windows rewrites constantly | See the comments in `provision/windows/common/sysmon-config.xml` |
| Audit records copied into the journal on Ubuntu 20.04 and 22.04 | The agent reads `/var/log/audit/audit.log`; the journal copy was the same events again, one line per record |
| Failed `execve` calls, netlink and unix socket `bind` calls | A program searching `PATH` fails once per directory; iptables binds netlink sockets hundreds of times a minute |

A short list of rules at the end of `local_rules.xml` (group `bw_background`, IDs 100820 and up) names
things the range does by itself that would otherwise alert all day: PowerShell's policy test files in
temp folders, Defender reading the LSA process, built-in scheduled tasks rewriting themselves, the web
server reading its own configuration, Suricata's stream anomalies on mirrored traffic, and computers
opening `lsarpc` and `samr` on the domain controller. If a quiet range shows alerts you did not cause,
that list is where the next exception goes.

A second list (group `bw_boot`, IDs 100837 to 100849) covers what every boot and logon does, so that
starting a range again does not open with a burst of alerts: the range's own audit policy task, the
workstation session script, Google's guest agent and updater, per-user Windows services, the built-in WMI
subscription, a domain controller registering its own names. A restart still shows a few alerts that are
true: the guest agent re-creating the accounts of operators who used `gcloud compute ssh`, interfaces
entering promiscuous mode on the sensor, kernel modules loading. Agents hold up to 100,000 events and send
1,000 a second (the defaults are 5,000 and 500), so a boot or a noisy tool does not overflow the buffer. Each
host writes these two values into its own `ossec.conf` when the agent is installed; they are not pushed from the
shared group configuration, because a resize that arrives while an agent is busy leaves it connected but silent.

`siem01` has a 120 GB disk. `bw-siem prune` runs every 30 minutes: once the disk is 80% full it removes
whole days of the raw event index (`wazuh-archives-*`), oldest first and never the current day, then
the manager's compressed daily archive files older than two days. Alert indices are never removed.
With the idle volume above that leaves well over a week of raw events searchable, less during heavy
attack runs. `sudo bw-siem status` shows disk use; set `BW_SIEM_PRUNE_AT` in
`/opt/battleworld/siem/.env` to change the threshold. Nothing is lost when a day is pruned: the same
events are in `hosts/siem01/` in the bucket, and every host's raw logs are there too.

The SIEM is deliberately outside the scenario: it is not domain-joined, shares no credentials with the
range, is excluded from the leaked deploy key's permissions and is not a target.

## 3. The network sensor

Packet Mirroring copies traffic to and from every range host to `sensor01` through an internal load
balancer. The sensor's own traffic and agent traffic to the SIEM are filtered out.

One thing never reaches the sensor: requests to the metadata server (`169.254.169.254`), where a service
account token is stolen. Google Cloud answers those inside the host and does not mirror them (tested: four
requests from `web01`, none in the capture, while ordinary traffic from the same host was). The hosts
record them themselves instead:

- Linux: a packet filter rule that only logs writes one kernel log line for every new connection to the
  metadata server that does not come from root, including connections from containers and pods
  (`bw-metadata-watch`, installed by `provision/linux/common/telemetry.sh`). The platform's agents and the
  log shipper run as root. Rule 100836, level 12.
- Windows: Sysmon records every connection to the metadata server on port 80 that does not come from
  SYSTEM. Rules 100834 and 100835, level 12.
- The request itself is also caught where the URL is visible: by the WAF, the edge and web server logs
  and the portal's own log when it is an SSRF, and by the shell and audit logs when the address is on a
  command line.

A root or SYSTEM process that asks for the token without naming the address on a command line is not
detected.

- **Suricata** with the Emerging Threats Open ruleset writes alerts and protocol metadata (HTTP, DNS,
  TLS, SMB, Kerberos, RDP, SSH, file info) to `eve.json`.
- **Zeek** writes JSON logs (`conn`, `dns`, `http`, `ssl`, `kerberos`, `ntlm`, `smb_*`, `dce_rpc`,
  `rdp`, `ssh`, `files`, `notice`, …) with Community ID, so a Zeek connection, a Suricata alert and a
  flow log entry for the same session can be joined.
- **tcpdump** keeps full packets in five-minute files. They are shipped to the bucket and removed from
  the sensor after six hours or when its disk passes 70 %.

Traffic between two range hosts is mirrored at both ends, so it appears twice in the captures; traffic
that crosses the edge appears once.

Packet Mirroring sees traffic that enters or leaves a VM's network interface. Encrypted sessions are
captured as ciphertext; the matching plaintext for web traffic is in the edge and application logs.

## 4. Background noise

An idle network makes every attacker action stand out, which flatters detection. A traffic simulator
on `siem01` therefore plays the part of customers: visitors browse the public website by following
links, and seeded customers sign in to the portal (now and then with a wrong password), look at their
records and sign out. Activity is denser during the company's office hours and never stops entirely.
Workstations keep an interactive session of their assigned employee open, with mapped drives and
periodic intranet browsing, file share access and document opens. All of it passes through the same
WAF, logs and sensor as an attack does.

Each simulated visitor has a stable browser identity and a made-up residential source address, which
the edge proxy accepts from the SOC subnet only. In the edge access log `client_ip` holds that
simulated address and `peer_ip` the address the connection really came from, so simulator traffic is
exactly the set of requests whose `peer_ip` is the SIEM (`10.10.90.10`). Requests from outside have
`client_ip` equal to `peer_ip`.

## 5. Following one attack across the sources

| Step | Where to look |
|---|---|
| Scanning and web attacks from outside | `edge01` nginx JSON and ModSecurity audit log; "Web and WAF" dashboard; firewall logs for dropped ports |
| Exploiting the portal or the API | `web01` Apache and portal logs, `app01` API and PostgreSQL statement logs; Suricata HTTP events for the internal hop |
| Open storage and leaked cloud key | Cloud audit logs in the bucket (`setMetadata`, serial port reads), Data Access logs if enabled |
| Password spraying, roasting, certificate abuse | `dc01` Security log (4625, 4768, 4769, 4771, 4776), `ca01` Security log (4886, 4887); Zeek `kerberos.log` and `ntlm.log`; "Identity" dashboard |
| Lateral movement | Sysmon process and network events, Security 4624 type 3 and 10, 4648, 5140 and 5145, 7045; Zeek `smb_files.log`, `dce_rpc.log`, `rdp.log`; flow logs between subnets |
| Credential theft on a host | Sysmon process access to LSASS, PowerShell script block logs, DPAPI audit events, auditd on Linux |
| Collection and exfiltration | File share audit events on `fs01`, Zeek `files.log` and `conn.log` byte counts, NAT logs for outbound transfers, pcap |

## 6. Checking that logging works

```bash
./check.sh <instance-id> --deep
```

verifies from the outside that every host finished provisioning, that the website, portal, webmail and
git answer through the edge, that the WAF blocks (or deliberately does not block) three harmless attack
probes, that the SIEM dashboard is up and every host has an active agent, that every host has put
objects into the evidence bucket, and that the run record and platform logs are there. It exits non-zero
when something is missing, so it can gate an automated run.

`./status.sh <instance-id>` prints the provisioning state of each host and any warning it reported (for
example a telemetry component that failed to install). A host only reports `ready` after its agent,
auditing and shipper have been set up; a component that could not be installed is listed as a warning
rather than hidden.
