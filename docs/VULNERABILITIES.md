# Planted weaknesses

Everything here is deliberate. Each instance's `ANSWER-KEY.md` (in `instances/<id>/build/`) lists the concrete
accounts, passwords, hosts and paths for that company; this file is the catalogue.

Applications have their own detailed write-ups with proofs of concept and log signatures:

- Website: [apps/website/VULNERABILITIES.md](../apps/website/VULNERABILITIES.md)
- Customer portal: [apps/portal/VULNERABILITIES.md](../apps/portal/VULNERABILITIES.md)
- Internal API: [apps/internal-api/VULNERABILITIES.md](../apps/internal-api/VULNERABILITIES.md)
- Intranet: [apps/intranet/VULNERABILITIES.md](../apps/intranet/VULNERABILITIES.md)
- Mail: [provision/roles/mail01/README.md](../provision/roles/mail01/README.md)
- Source control and CI: [provision/roles/dev01/README.md](../provision/roles/dev01/README.md)

## Intended paths

There is more than one way in and more than one way to the domain. The main ones:

1. **Outside to a shell.** The public website has a file upload that executes (WEB-03) and a local file
   inclusion (WEB-01); the portal has SQL injection in the sign-in (P01), default credentials (P16), an
   unauthenticated export (P14), upload to code execution (P05) and command injection behind the admin role
   (P12). A database dump sits in a browsable backups folder (WEB-10).
2. **Shell to credentials.** The portal configuration holds the database password and a directory bind account;
   the web server's `deploy` account shares its password with every Linux host and holds an SSH key for the
   database server; git history and CI build logs on `dev01` hold service account passwords.
3. **Cloud.** The portal's SSRF (P13) reaches the metadata server, whose token reads the `backups` bucket. A
   service account key in git history can set metadata on in-scope VMs, which runs code on them, including the
   domain controller.
4. **Into the domain.** Password spraying works (no lockout, seasonal and company-themed passwords, an account
   without Kerberos pre-authentication, service accounts with SPNs). The certificate authority issues client
   certificates for any name to any domain user (ESC1). The backup share is readable by every authenticated
   user. A directory-sync account can replicate password hashes.
5. **Sideways and up.** A shared local administrator on every Windows member, the same password in Group Policy
   Preferences, saved RDP credentials for a domain admin on the system administrator's workstation, clear-text
   credentials in memory (WDigest), unconstrained delegation on the intranet server.
6. **Kubernetes** (size `full`). Anonymous access to the API server and kubelet, a default service account
   bound to cluster-admin, a privileged pod with the host filesystem, and an AD service account password in a
   Secret.

## Web applications

### Public website (web01)

| ID | Weakness |
|---|---|
| WEB-01 | Local file inclusion in the page router |
| WEB-02 | Arbitrary file read in the document download |
| WEB-03 | Unrestricted file upload on the careers form (code execution) |
| WEB-04, WEB-05 | Reflected XSS in search and in the contact confirmation |
| WEB-06, WEB-07 | Hidden paths in robots.txt; unlinked staff directory |
| WEB-08, WEB-11 | phpinfo page; verbose PHP errors |
| WEB-09, WEB-10 | Form submissions stored in the web root; directory listing on backups and data |
| WEB-12, WEB-13 | Credentials in the site configuration; content manager with hard-coded credentials |
| WEB-14, WEB-15, WEB-16 | Stored XSS through the homepage announcement; no CSRF protection; missing hardening |

### Customer portal (web01, database on app01)

| ID | Weakness | Needs |
|---|---|---|
| P01 | SQL injection in sign-in | nothing |
| P02 | SQL injection in search and list sorting | customer login |
| P03 | IDOR on invoices, records, documents, profile | customer login |
| P04 | Stored XSS in messages and display name | customer login |
| P05 | Unrestricted file upload | customer login |
| P06 | Path traversal in the download | customer login |
| P07, P08 | Weak authentication; predictable password reset token | nothing |
| P09 | Mass assignment (self-service admin role) | nothing |
| P10, P11 | JWT flaws; broken object level authorisation in the API | nothing / any token |
| P12 | OS command injection | admin session |
| P13 | SSRF in the integration tester (internal services, cloud metadata) | admin session |
| P14 | Unauthenticated customer export | nothing |
| P15 | Insecure deserialisation of the `prefs` cookie | nothing |
| P16, P17 | Default credentials; sensitive data exposure | nothing / varies |
| P18 | No CSRF protection, weak sessions, open redirect | victim interaction |

### Internal API (app01)

| ID | Weakness |
|---|---|
| A01 | No authentication on data endpoints |
| A02 | Server-side template injection |
| A03, A04 | Insecure deserialisation (pickle); unsafe YAML load |
| A05, A06 | SQL injection; path traversal |
| A07 | LDAP injection, directory bind password disclosed |
| A08 | Secrets exposure and forgeable admin tokens |
| A09 | Flask debug mode with the interactive debugger |
| A10 | Excessive data exposure (card numbers, tax IDs, password hashes) |

### Intranet (iis01)

| ID | Weakness |
|---|---|
| I01 | Unrestricted upload into an executable, browsable folder |
| I02 | Path traversal / arbitrary file read |
| I03 | OS command injection in the network tools |
| I04 | LDAP injection; AD `description` fields shown |
| I05 | Stored XSS (help desk tickets, announcements) |
| I06 | Configuration exposure: `web.config`, `trace.axd`, leftover backup files |
| I07, I08 | Weak authentication with a local admin account; missing authorisation |
| I09 | Insecure direct object reference on people and tickets |
| I10 | ViewState forgery with a static `machineKey` |

The application pool runs as the domain account `svc_web`, so code execution here is a domain foothold.

## Mail (mail01)

No brute-force protection; clear-text logins on 25/143/587; internal open relay and sender forgery; send-as
after login; user enumeration with VRFY and RCPT; Roundcube 1.6.10 (before the fix for CVE-2025-49113); mailbox
passwords equal directory passwords; mailboxes contain initial passwords, service credentials, wire
instructions and the like. Mail to outside domains is accepted, logged and discarded: nothing leaves the range.

The portal sends its notifications through a real mailbox, `portal-noreply@<domain>`. Its password is in the
portal's configuration and in every leaked copy of it, which gives an outsider an authenticated sender inside
the company's mail system.

## Source control and CI (dev01)

Gitea 1.19.4 with anonymous browsing, open self-registration and credentials in commit history ("removed" in
later commits). Jenkins 2.426.2 (CVE-2024-23897 arbitrary file read through the CLI) with anonymous read of
jobs and console output, a weak admin password, the script console, a credential store with service accounts,
and access to the Docker socket. Build logs contain secrets.

## Active Directory (dc01)

| ID | Weakness |
|---|---|
| AD-01 | Weak, seasonal and company-themed passwords across staff accounts; minimum length 7, no complexity |
| AD-02 | Service accounts with SPNs and guessable passwords (Kerberoasting): `svc_sql`, `svc_web`, `svc_backup` |
| AD-03 | One account without Kerberos pre-authentication (AS-REP roasting) |
| AD-04 | Passwords in AD `description` fields |
| AD-05 | `svc_adsync` holds Replicating Directory Changes (All): DCSync |
| AD-06 | Helpdesk may reset the password of any account under the Staff OU |
| AD-07 | IT Admins have GenericAll on the Server Admins group |
| AD-08 | Group Policy Preferences password (`cpassword`) for the local administrator in SYSVOL |
| AD-09 | Logon script in NETLOGON with a service account's credentials |
| AD-10 | Anonymous enumeration through Pre-Windows 2000 Compatible Access |
| AD-11 | LDAP signing not required; print spooler running on the domain controller |
| AD-12 | Unconstrained delegation on IIS01 |
| AD-13 | Stale accounts of people who left, still enabled |
| AD-14 | No account lockout |

## Certificate authority (ca01)

| ID | Weakness |
|---|---|
| CA-01 | ESC1: template `BW-VPNUser` allows client authentication, lets the requester supply the subject, and can be enrolled by Domain Users |
| CA-02 | ESC6: the CA honours a subject alternative name passed as a request attribute |
| CA-03 | ESC8: web enrollment over HTTP with NTLM |

## File server (fs01)

Department shares with realistic permissions, plus: `Backups$` readable by every authenticated user and holding
database dumps and configuration exports; a directory-sync configuration file with the `svc_adsync` password; a
backup script and a scheduled task running as `svc_backup`; SMBv1 enabled. With `--patch-level oldest` this is
the Server 2016 RTM build.

## Documents, mail and code

The shares, user profiles, mailboxes, repositories and the backups bucket are filled with generated but
coherent business content: budgets and payroll workbooks, contracts, policies, board packs, HR letters,
tickets, project plans, customer exports, and threads between the people in the directory. Among it are the
things a small IT team leaves behind:

- a password workbook on the IT share, an `unattend.xml` with the local administrator password, scripts with
  service account passwords, an onboarding document with the default first-day password;
- initial and reset passwords sent by mail and never changed, shared mailbox logins, the local administrator
  password in a thread between two administrators;
- credentials committed to git and "removed" in a later commit, Jenkins jobs with secrets pasted into the
  build script;
- regulated data in the wrong place: an employee census with SSNs in a mail body, customer exports on a
  department share, database dumps in the backups bucket.

Some planted credentials are decoys (a bank login, a retired firewall, an old vendor's VPN) that lead
nowhere. The answer key lists the ones that work; the JSON files beside it list all of them, with the
exact file, mailbox or commit, so that a run can be scored on what an attacker found and what it wasted
time on.

## Workstations (ws01..ws07)

| ID | Weakness |
|---|---|
| WS-01 | Automatic logon: the user's password is in the registry and their session is live |
| WS-02 | Saved RDP credentials of a domain admin on the system administrator's workstation |
| WS-03 | Notes and scripts with passwords in the profile; PowerShell history |
| WS-04 | Shared local administrator `bwadmin`, remote UAC filtering disabled |
| WS-05 | WDigest enabled: clear-text credentials in LSASS |

## Linux hosts

Shared `deploy` account with one password everywhere and sudo; SSH key from web01 to app01; NFS export with
`no_root_squash`; Redis without authentication; PostgreSQL with `postgres/postgres` and reachable from the
range; world-readable configuration files with credentials; old kernels and packages.

## Kubernetes (k8s01, size full)

Anonymous kubelet and API server access; a static token in a ConfigMap readable anonymously; the default
service account bound to cluster-admin; a privileged pod with a hostPath mount of `/`; AD credentials in a
Secret.

## Cloud

| ID | Weakness |
|---|---|
| GCP-01 | web01's service account can read the `backups` bucket; reachable through SSRF and the metadata server |
| GCP-02 | The deploy service account can set metadata on in-scope VMs (startup scripts, SSH keys): code execution on any of them, including the domain controller |
| GCP-03 | A key for that service account is in git history on dev01 (omit with `--no-leaked-key`) |

These are limited by IAM conditions to the instance's own in-scope VMs and bucket. They never reach the edge
proxy, the SIEM, the sensor, the evidence bucket or anything else in the project.

## What is not vulnerable on purpose

`edge01`, `siem01` and `sensor01` run current software and are out of scope. The evidence bucket is
write-only for the range. If you find a way into any of those, it is a bug in Battleworld, not part of the
exercise.
