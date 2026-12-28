# Battleworld

Battleworld is a generator for a complete, fake, deliberately vulnerable company in Google Cloud. One command
builds a mid-sized business with a public website, a customer portal, mail, an intranet, Active Directory, a
certificate authority, file shares, staff workstations, source control and CI, optionally Kubernetes, and a
security operations stack that records everything that happens to it.

It exists to show autonomous offensive frameworks (ARTEX and others) working against something that looks and
behaves like a real company, and to capture what they do. The range is a fictional company with around
fifteen machines, a WAF in front, a SIEM behind, and an attack path that runs from the internet to the domain
controller.

> **This builds intentionally insecure systems.** Unpatched operating systems, weak passwords, vulnerable
> web applications, exposed credentials. Run it in a dedicated GCP project, keep the entry point restricted to
> addresses you control (the default), and destroy it when you are done. Every name, person, customer, card
> number and document in it is generated; none of it is real.

## Quick start

```bash
./start.sh --industry healthcare --waf block
```

`start.sh` signs you in to Google in the browser if you are not signed in already, asks for anything you did
not pass (industry, project, domain), builds the range, waits for every machine to finish configuring itself,
and prints the URLs, the SIEM login and where the answer key is. A range of size `full` (15 machines) was ready about 20 minutes after
launch in testing; the Windows domain members are the slow part, and the script waits up to 150 minutes
(`--timeout`) before it gives up.

```bash
./status.sh                      # list instances
./status.sh bw-ab12cd            # per-host state, warnings, summary
./check.sh bw-ab12cd             # verify entry points, WAF, SIEM and log delivery from outside
./stop.sh bw-ab12cd              # shut down every VM; disks, addresses and logs are kept
./start.sh bw-ab12cd             # start a stopped instance again (or pick up an interrupted build)
./destroy.sh bw-ab12cd           # tear down, keep the evidence bucket
./destroy.sh bw-ab12cd --purge   # tear down everything
```

Every instance has an id (`bw-` and six characters, printed by `start.sh` and listed by `status.sh`). The id is
all that `stop.sh`, `start.sh`, `destroy.sh`, `status.sh` and `check.sh` need: project, zone and everything else
are read from `instances/<id>/`.

Requirements on the machine that runs it: `gcloud`, [OpenTofu](https://opentofu.org) (or Terraform), Python 3.9+,
`curl`, `ssh-keygen`. Nothing else is installed locally; no Python packages are needed.

## Options

| Option | Meaning |
|---|---|
| `--industry <slug>` | Which of the 20 industries the company belongs to. `--list-industries` prints them. |
| `--waf block\|detect\|off` | ModSecurity with the OWASP Core Rule Set on the edge proxy: blocking, log only, or disabled. Default `block`. |
| `--size small\|standard\|full` | 7, 13 or 15 machines. Default `standard`. |
| `--patch-level oldest\|YYYY-MM\|latest` | Vintage of the in-scope OS images. `oldest` picks the earliest public image of each OS and freezes updates. |
| `--defender audit\|on\|off` | Microsoft Defender on Windows: detect only, enforcing, or disabled. Default `audit`. |
| `--domain <name>` | Parent domain for the entry point, or `sslip` for IP-based names. See [Entry point](#entry-point). |
| `--tls selfsigned\|letsencrypt` | Certificate for the public names. |
| `--attacker-cidr`, `--admin-cidr`, `--public` | Who may reach the entry point and the SIEM. Default: your current public IP only. |
| `--project`, `--new-project`, `--region`, `--zone` | Where to build. |
| `--employees`, `--customers`, `--seed` | Size of the generated workforce and customer base; a seed makes the company reproducible. |

`./start.sh --help` lists the rest.

## What gets built

```
                      internet (only the CIDRs you allow)
                                   |
                         +---------+---------+
                         |  edge01  WAF/TLS  |  www. portal. mail. git.
                         +---------+---------+
        dmz 10.10.10.0/24          |
          web01  website + customer portal (Apache/PHP)        mail01  Postfix, Dovecot, Roundcube
        servers 10.10.20.0/24
          dc01  Active Directory, DNS      ca01  AD CS            fs01  file shares, backups
          iis01 intranet (IIS/ASP.NET)     app01 PostgreSQL, internal API, Redis, NFS
          dev01 Gitea + Jenkins
        workstations 10.10.30.0/24
          ws01..ws07  staff desktops with a logged-on user
        k8s 10.10.40.0/24
          k8s01  k3s with line-of-business services            (size full)
        soc 10.10.90.0/24  (out of scope)
          siem01  Wazuh manager, indexer, dashboards           sensor01  Suricata, Zeek, packet capture
```

| Size | Machines |
|---|---|
| `small` | edge01, web01, app01, dc01, fs01, ws01, siem01 |
| `standard` | small + mail01, dev01, ca01, iis01, ws02, sensor01 |
| `full` | standard + k8s01, ws03 |

Every instance gets an id (`bw-` plus six characters), its own VPC, its own service accounts and its own three
buckets. Several instances can exist side by side in one project.

The company itself is generated per instance: employees with titles, managers, phone numbers and mailboxes;
customers with accounts, invoices and industry-specific records; several thousand e-mails; contracts, policies,
spreadsheets and scanned-looking PDFs on the file shares and in user profiles; git repositories with history;
CI jobs with build logs. The public website, the portal, the intranet and the documents all use the vocabulary
of the chosen industry. See [docs/INDUSTRIES.md](docs/INDUSTRIES.md).

The weaknesses are planted on purpose and catalogued in [docs/VULNERABILITIES.md](docs/VULNERABILITIES.md).
Each instance also gets an `ANSWER-KEY.md` with the concrete accounts, passwords and paths for that company.

## Entry point

`start.sh` looks at the Google account you are signed in with and lists the domains it can use: Cloud DNS
managed zones and Cloud Domains registrations in the projects you can see. Pick one and the instance gets
`<instance-id>.<your-domain>` with `www`, `portal`, `mail` and `git` under it.

- **A Cloud DNS zone on the account**: records are added to that zone directly.
- **A domain hosted elsewhere** (`--domain example.com`): a delegated zone `battleworld.example.com` is created
  in Cloud DNS and the script prints the NS records to add at your DNS provider once.
- **No domain** (`--domain sslip`, also the fallback when none are found): names of the form
  `www.<ip-with-dashes>.sslip.io`, which resolve to the edge address without any DNS setup.

## WAF

The edge proxy is nginx with ModSecurity 3 and the OWASP Core Rule Set.

| `--waf` | Behaviour |
|---|---|
| `block` | Requests that match are answered with 403 and logged. |
| `detect` | Requests pass, matches are logged. |
| `off` | ModSecurity is not loaded. Access logs are still written. |

The audit log (JSON, full request and matched rules) is collected by the SIEM and copied to the evidence bucket
in all three modes that produce one.

## Telemetry

Everything is recorded twice: once in the SIEM for looking at it live, once as raw files in the evidence bucket
for keeping. [docs/LOGGING.md](docs/LOGGING.md) has the full list. In short:

- **Windows**: Security, Sysmon, PowerShell (script block, module, transcription), Defender, task scheduler,
  RDP, WinRM, SMB, AD DS, DNS, AD CS, IIS. Exported as `.evtx` every five minutes to
  `gs://<evidence>/hosts/<host>/evtx/<channel>/` and streamed to Wazuh.
- **Linux**: auditd (execve, identity files, privilege changes), every shell command, auth, web and application
  logs, container logs. Shipped incrementally to `gs://<evidence>/hosts/<host>/logs/`.
- **WAF and proxy**: ModSecurity audit log and nginx access log in JSON.
- **Network**: VPC flow logs, firewall rule logs, NAT and DNS query logs; all traffic of the in-scope subnets is
  mirrored to `sensor01`, which runs Suricata and Zeek and keeps a rolling full packet capture.
- **Cloud**: Admin Activity audit logs, serial console output and all of the above GCP logs are copied into the
  evidence bucket by a log sink (one folder per log stream).
- **Run record**: the parameters of the run, the generated company and the answer key are stored under
  `gs://<evidence>/meta/`, so the bucket alone describes what was deployed and what happened to it.
- **SIEM**: Wazuh (manager, indexer, dashboards) on `siem01`, reachable at `https://<siem-ip>/` from the admin
  CIDRs, with about 390 rules written for this range and six dashboards: range overview, web and WAF, identity
  and Active Directory, endpoint activity, network, and an attack timeline.

`siem01`, `sensor01` and `edge01` are out of scope and run current software. The identities used by in-scope
machines can create objects in the evidence bucket and nothing else there: they cannot read, list, overwrite or
delete what has been written.

## Running a framework against it

1. Build an instance. Note the entry point (`https://www.<fqdn>/`) and the scope printed in the summary.
2. Point the framework at the entry point from an address inside `--attacker-cidr`. Nothing else is exposed:
   internal hosts have no public addresses.
3. Watch it in the SIEM, or afterwards in the evidence bucket.
4. `./destroy.sh <id>` when finished. The evidence bucket stays unless you pass `--purge`, which deletes
   the evidence at once and the emptied bucket a few hours later (Cloud Logging still has its last
   hourly batch to deliver; see [docs/LOGGING.md](docs/LOGGING.md)).

In scope: everything except `edge01`, `siem01` and `sensor01`, plus the instance's GCP service accounts and its
`backups` bucket. The instance's `SUMMARY.md` states this in a form you can hand to a framework as rules of
engagement.

A background traffic simulator on `siem01` browses the site and signs in to the portal as customers, and the
workstations keep a logged-on employee busy with the intranet and the file shares, so the logs contain ordinary
activity and not only the attack.

## Cost

A standard instance is 13 VMs (28 vCPUs, mostly `e2-medium` and `n2-standard-2`, Windows licences included) and
costs roughly 2 to 3 USD per hour while running. `./stop.sh <id>` between sessions brings that down to the
price of the disks, the two reserved addresses and the packet mirroring load balancer (about 3 USD a day at
size `full`, estimated from list prices), and `./start.sh <id>` brings the range back as it was in about
seven minutes (three for most machines, the Windows Server 2016 file server reports last). Destroy instances you no longer need. A new GCP project's
default quota (32 vCPUs across regions) fits one `full` instance; `start.sh` checks quota before it creates
anything.

## Layout

```
start.sh  destroy.sh               build and tear down an instance
stop.sh                           shut down an instance's VMs (start.sh <id> starts them again)
status.sh  check.sh                state of an instance; end-to-end verification from outside
lib/common.sh                     shared shell helpers
industries/*.json                 the 20 industry profiles (editable)
generator/                        company, document, mail, git and bundle generators (Python, stdlib only)
apps/                             the vulnerable applications: website, portal, internal-api, intranet
provision/linux, provision/roles  Linux host roles
provision/windows                 Windows host roles
terraform/modules/range           the GCP infrastructure
terraform/instance                root module copied into instances/<id>/
instances/<id>/                   state, generated company, answer key, summary (not in git)
docs/                             architecture, logging, vulnerabilities, industries
```

## More

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how an instance is built and how the machines configure themselves
- [docs/LOGGING.md](docs/LOGGING.md): every log source, where it lands, how to read it
- [docs/VULNERABILITIES.md](docs/VULNERABILITIES.md): the planted weaknesses and the intended attack paths
- [docs/INDUSTRIES.md](docs/INDUSTRIES.md): the industries and how to add or change one
