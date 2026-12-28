# Architecture

## How an instance is built

`start.sh` does six things in order.

1. **Preflight.** Checks the tools, signs in to Google if needed, lets you pick the industry, project and
   domain, enables the required APIs, and compares the plan against the project's quota (vCPUs, SSD, addresses,
   networks) before anything is created.
2. **Bootstrap apply.** Creates what the generator needs real values from: the external addresses, the three
   buckets (`evidence`, `backups`, `provision`), the service accounts and, unless `--no-leaked-key` is given, a
   key for the deploy service account.
3. **Generate.** `python3 -m generator` builds the company from the industry profile and a seed, then one
   provisioning bundle per host under `instances/<id>/build/bundles/`. The bundle holds the role scripts, the
   applications, the generated content and the host's configuration. It also writes `ANSWER-KEY.md`.
4. **Full apply.** Creates the VPC, subnets, firewall rules, NAT, DNS, packet mirroring, the log sink and the
   VMs. Bundles are uploaded to the `provision` bucket first.
5. **Wait and seal.** Each VM reports progress through a guest attribute (`battleworld/status`). When every
   host says `ready`, the bundles are deleted from the bucket and the VMs lose their read access to it, so the
   provisioning material cannot be used as a shortcut during an exercise.
6. **Record.** The run parameters, the generated company, the answer key and the summary are copied to
   `meta/` in the evidence bucket, which the range itself can write to but not read.

`./check.sh <id>` then verifies the result from the outside: entry points, WAF behaviour, SIEM, and log delivery
from every host.

`./stop.sh <id>` shuts down every VM of an instance and keeps the rest: disks, the two reserved addresses,
the network and the evidence bucket. Hosts upload their remaining logs while they shut down; the domain
controller, the sensor and the SIEM stop last. `./start.sh <id>` starts them again, domain controller and SIEM
first. Guest attributes survive a stop, so the `battleworld/status` of a host that was just started still says
`ready` from before. Every host therefore also writes the time of its current boot to `battleworld/boot` (the
loader at each boot; on Windows the log shipping task as well, within five minutes, because old images do not
run the startup script on every boot). `start.sh <id>` waits until each host it started reports a boot that is
not older than the start of its VM, then until the entry point and the SIEM dashboard answer. The same command
continues a build that was interrupted.

State is local, in `instances/<id>/`. The directory also holds the generated company (`build/company.json`),
the answer key, the SSH key pair of the shared `deploy` account and `SUMMARY.md`.

## How a host configures itself

Every VM starts with a small loader as its startup script. The loader downloads the host's bundle from the
`provision` bucket with the VM's own service account, unpacks it and runs it.

**Linux** (`provision/linux`): `run.sh` runs `base`, the host's role (`provision/roles/<host>/install.sh`),
`telemetry` and `cleanup` in order, then marks the host ready.

**Windows** (`provision/windows`): `run.ps1` is a resumable stage runner, because building a domain needs
reboots. Stages are listed in the bundle; each runs once, may ask for a reboot, and is retried up to three
times if it fails. The order is `base`, then the role stages (forest, populate and weaknesses on the domain
controller; join and the role on members), then `telemetry`, then `cleanup`. Telemetry comes after the role on
purpose: the provisioning itself is not what the logs are for.

Members wait for the domain controller by resolving a DNS record that the controller publishes as its very last
step, so nothing joins a half-built domain.

The loader registers a scheduled task that re-runs it shortly after every boot and every five minutes until the
host is done. This was added after testing on the Server 2016 image, where the platform's own startup-script
task did not fire again after the domain-join reboot.

When a bundle is rebuilt and uploaded again (`start.sh <id>` after a fix), a host picks up the new copy on
its next boot, clears its failure counters and continues from the first stage that has not completed.

Problems that do not stop a host (an agent that would not install, a check that failed) are published in a
second guest attribute, `battleworld/warnings`, and shown by `status.sh` and at the end of `start.sh`.

## Network

| Subnet | Range | Purpose |
|---|---|---|
| dmz | 10.10.10.0/24 | edge proxy, web server, mail |
| servers | 10.10.20.0/24 | domain controller, CA, file server, intranet, database/API, CI |
| workstations | 10.10.30.0/24 | staff desktops |
| k8s | 10.10.40.0/24 | Kubernetes node |
| soc | 10.10.90.0/24 | SIEM and network sensor (out of scope) |

- Only `edge01` (ports 80/443) and `siem01` (443, admin CIDRs only) have public addresses. Everything else
  reaches the internet through Cloud NAT.
- Inside the range the network is flat on purpose: any in-scope host can talk to any other, as in most
  mid-sized companies.
- In-scope hosts can reach the SOC subnet only on the agent ports of the SIEM (1514, 1515). They cannot reach
  the sensor or the SIEM's web interface.
- Operators reach any host through Identity-Aware Proxy TCP forwarding (`gcloud compute ssh --tunnel-through-iap`,
  or a tunnel to 3389/5985 for Windows).
- The Active Directory domain is `corp.battleworld.lan`. Domain members use the domain controller for DNS; it
  forwards everything else to Google's resolver. A Cloud DNS forwarding zone makes the AD names resolvable from
  the Linux hosts as well.
- When a real domain is used, a private zone answers the public names with the edge's internal address, so
  internal clients go through the WAF like everyone else.

## Identities

| Service account | Used by | Can do |
|---|---|---|
| `<id>-vm` | in-scope hosts | create objects in the evidence bucket; read its bundle until the range is sealed |
| `<id>-web` | web01 | the above, plus read the `backups` bucket (reachable through the portal's SSRF and the metadata server) |
| `<id>-deploy` | dev01 (CI), and a "leaked" key in git history | set metadata on in-scope VMs, i.e. run code on them; never on edge01, siem01 or sensor01 |
| `<id>-soc` | siem01, sensor01, edge01 | write evidence |

The over-privileged identities are the cloud part of the attack path and are scoped by IAM conditions to the
instance's own in-scope machines.

## Operating systems

In-scope machines run old public images and have updates frozen; out-of-scope machines run current ones.
`--patch-level` chooses the vintage (`oldest`, a month such as `2021-06`, or `latest`).

| Host | Image family | With `oldest` |
|---|---|---|
| dc01, ca01, iis01 | Windows Server 2019 | build from January 2019 |
| fs01 | Windows Server 2016 | RTM build from October 2016 |
| ws01..ws07 | Windows Server 2022 (as desktops) | build from February 2022 |
| web01, app01 | Ubuntu 20.04 | April 2020 |
| mail01, dev01, k8s01 | Ubuntu 22.04 | April 2022 |
| edge01, siem01, sensor01 | Ubuntu 24.04 | always current |

Google does not publish Windows client images, so workstations are Server 2022 with a logged-on user session,
Office-style documents, mapped drives and saved credentials.

## The generator

`generator/` is plain Python with no third-party packages.

- `company.py`: the company model: people, org chart, accounts, passwords, groups, customers, hosts.
- `docgen.py`, `officefiles.py`: documents (DOCX, XLSX, PDF, text) for shares and user profiles.
- `mailgen.py`: mailboxes with months of threaded mail.
- `gitgen.py`: repositories with commit history, and CI jobs with build logs.
- `portal_sql.py`: the portal database.
- `bundles.py`: turns the model into per-host bundles and the Terraform variables.
- `answerkey.py`: the per-instance answer key.

The same seed, industry and options produce the same company.

## Changing things

- A different company: edit or add a file in `industries/` (see [INDUSTRIES.md](INDUSTRIES.md)).
- A different host mix: `HOST_CATALOG` and `SIZES` in `generator/company.py`, machine types in
  `generator/bundles.py`.
- A new Linux role: `provision/roles/<host>/install.sh`, plus optional `ship.conf` (extra logs for the evidence
  bucket) and `wazuh-localfiles.xml` (extra logs for the SIEM).
- A new Windows role: `provision/windows/roles/<role>/` and an entry in `windows_stages()` in
  `generator/bundles.py`.
