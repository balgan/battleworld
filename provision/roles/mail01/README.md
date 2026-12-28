# mail01: mail server and webmail

The company's mail system for a Battleworld range: a mailbox for every employee and shared address, a webmail
front end, and months of believable corporate mail already in the mailboxes. It is an isolated lab target. Nothing
on it ever delivers mail to the internet.

## What runs where

| Piece | Where | Notes |
|---|---|---|
| Postfix 3.7 + Dovecot 2.3 | container `mailserver`, image `ghcr.io/docker-mailserver/docker-mailserver:14.0.0` | ClamAV, Amavis, SpamAssassin, Rspamd, Fail2ban, DKIM/DMARC/SPF checks, Postgrey and quotas are all off |
| Roundcube 1.6.10 (Apache, PHP 8.1, SQLite) | container `webmail`, image `roundcube/roundcubemail:1.6.10-apache` | deliberately not the newest 1.6 patch release |
| Compose project | `/opt/mail` (`compose.yaml`, `compose.ports.yaml`, `.env`, `dms/`, `roundcube/`, `apache/`) | `mail-stack.service` runs `docker compose up -d` at boot; both containers also have `restart: unless-stopped` |
| Mailboxes (Maildir) | `/srv/mail/data` → `/var/mail` | `/<domain>/<user>/`, owned by uid 5000 |
| Postfix queue, Dovecot state | `/srv/mail/state` → `/var/mail-state` | |
| Webmail database | `/srv/mail/webmail/sqlite.db` | users, identities, sessions |
| Mail log | `/var/log/mail/mail.log` | Postfix and Dovecot, rotated by the container |
| Webmail logs | `/var/log/roundcube/` | `access.log`, `userlogins.log`, `errors.log`, `sendmail.log`, rotated by `/etc/logrotate.d/mail-stack` |

Both images are pinned by tag and digest in `lib/stack.sh`. The containers share the Docker network `mail`
(`172.30.25.0/24`, mail server `.10`, webmail `.20`, MTU 1460).

### Ports on the host (10.10.10.30)

| Port | Service | |
|---|---|---|
| 25 | SMTP | accepts mail for the company domain from anyone on the network; login offered but not needed from `10.10.0.0/16` |
| 587 | Submission | login required, STARTTLS optional |
| 143 | IMAP | STARTTLS optional |
| 993 | IMAP over TLS | self-signed certificate for `mail.<domain>` |
| 80 | Webmail | the edge proxy publishes it as `https://mail.<domain>/` |

### Settings

`install.sh` reads these from the bundle (`config/host.env`, `config/role.env`):

| Variable | Use |
|---|---|
| `BW_DOMAIN` | mail domain; mailboxes are `user@$BW_DOMAIN`, the server calls itself `mail.$BW_DOMAIN` |
| `BW_COMPANY_NAME` | webmail product name (`<company> Webmail`) |
| `BW_EDGE_IP` | the only address whose `X-Forwarded-For` / `X-Forwarded-Proto` the webmail believes (default `10.10.10.10`) |
| `MAIL_POSTMASTER_PASSWORD` (role.env) | password of `postmaster@$BW_DOMAIN`, replaces the `__POSTMASTER__` placeholder in `accounts.tsv` |
| `BW_HOST`, `BW_AD_DOMAIN`, `BW_HOST_IP` | optional, extra names in the TLS certificate |
| `MAIL_TRUSTED_NETWORKS`, `MAIL_SUBNET`, `MAIL_MTU` | optional overrides: relay-without-login networks (`10.10.0.0/16`), Docker network, MTU |

## Files in this role

```
install.sh               host provisioning (packages, directories, systemd unit, logrotate, checks)
compose.yaml             both services, no published ports
compose.ports.yaml       the ports published on the host
config/                  postfix-main.cf, postfix-master.cf, dovecot.cf, roundcube.inc.php, apache-webmail.conf
lib/stack.sh             everything Docker-related; shared by install.sh and the tests
lib/mailtool.py          reads the generated content: account list, alias table, Maildir tar stream, checks
lib/hash-accounts.sh     runs inside the mail server image, hashes the mailbox passwords
lib/rc-identities.php    runs inside the webmail container, pre-creates webmail accounts and identities
wazuh-localfiles.xml     log files for the Wazuh agent
ship.conf                log files for the evidence shipper
tests/                   local tests (not copied to the host)
```

## Content and seeding

`generator/mailgen.py` writes the content into the bundle (`content/mail/`):

| File | |
|---|---|
| `accounts.tsv` | `email <TAB> password <TAB> display name`, every employee (their directory password) and the shared mailboxes |
| `aliases.tsv` | distribution lists (`all-staff@`, one per department, `executives@`, `it@`, ...) and role addresses |
| `identities.tsv` | display name, organisation and signature per mailbox, for the webmail |
| `index.tsv` | one line per stored message: mailbox, folder, file, flags (`S` seen, `R` answered, `F` flagged, `D` draft), date |
| `messages/<mailbox>/<Folder>/<nnnn>.eml` | the messages |
| `sensitive.json` | answer key: where the deliberately sensitive messages are and what they contain |

`install.sh` then:

1. **Accounts.** `accounts.tsv` is piped through a throw-away container of the mail server image, which hashes
   every password with `doveadm pw` (SHA512-CRYPT). Only the hashes are stored, in `/opt/mail/dms/postfix-accounts.cf`.
   `aliases.tsv` becomes `/opt/mail/dms/postfix-virtual.cf`. Both are read by the mail server when it starts.
2. **Mailboxes.** `lib/mailtool.py maildir-tar` turns `index.tsv` and `messages/` into one tar stream of ready-made
   Maildir++ trees, and `tar` inside the container unpacks it into `/var/mail`. No message goes through SMTP or
   IMAP, so nothing is re-stamped:
   - the file's modification time is the message date, which Dovecot serves as the IMAP internal date;
   - the file name ends in the Maildir flags (`...:2,RS`), so read, answered, flagged and draft state are kept;
   - file names start with the date, so Dovecot numbers messages in date order;
   - every folder is created and subscribed (`subscriptions`), including names with spaces.

   `doveadm index` then builds the indexes. About 3,200 messages in 67 mailboxes take under five seconds.
   This runs once (marker `/var/lib/battleworld/mail01/maildirs-seeded`).
3. **Webmail identities.** `lib/rc-identities.php` inserts one Roundcube user and default identity per mailbox, so
   everyone has a name and signature at first sign-in. Idempotent.

Afterwards `install.sh` deletes `accounts.tsv` and `sensitive.json` from the bundle; the common cleanup step
removes the rest of `content/`. The clear-text account list is not left on the host.

## Logging in

- **Webmail:** `https://mail.<domain>/` from outside, `http://10.10.10.30/` inside. User name is the mailbox name
  (`first.last`) or the full address. The password is the employee's directory password (`employees[].password`
  in `company.json`).
- **Mail clients:** IMAP `10.10.10.30:143` or `:993`, SMTP `10.10.10.30:587`, same user name and password. The
  bare mailbox name works there too.
- **Shared mailboxes** (`info`, `support`, `careers`, `helpdesk`, `billing`, `security`): passwords are in
  `accounts.tsv` in the build output, and, on purpose, in the mailboxes of the teams that use them.
- **postmaster@:** `credentials.mail_postmaster` in `company.json`. It receives everything addressed to the
  system senders (`noreply@`, `backup@`, `monitoring@`, ...).

On the host: `cd /opt/mail && docker compose ps`, `docker exec mailserver setup email list`,
`docker exec mailserver doveadm mailbox status -u <user>@<domain> messages '*'`, `tail -f /var/log/mail/mail.log`.

## Log formats

```
/var/log/mail/mail.log
  2026-12-27T20:46:48.031129+00:00 mail dovecot: imap-login: Login: user=<a.b@domain>, method=PLAIN, rip=10.10.30.51, ...
  2026-12-27T20:51:12.115530+00:00 mail dovecot: auth: passwd-file(a.b@domain,10.10.30.51,<session>): Password mismatch
  2026-12-27T20:46:45.999840+00:00 mail postfix/submission/smtpd[1770]: F41562F675C: client=unknown[10.10.30.51], sasl_method=PLAIN, sasl_username=a.b@domain
  2026-12-27T20:46:45.972729+00:00 mail postfix/discard[1768]: EBACD2F6752: to=<x@partner.example>, relay=none, ..., status=sent (outbound-delivery-disabled)
/var/log/roundcube/userlogins.log
  [27-Dec-2026 20:47:24 +0000]: <514u73bj> Successful login for a.b@domain (ID: 6) from 10.10.10.10 (X-Forwarded-For: 203.0.113.77) in session 514u73bj55i15hkf
  [27-Dec-2026 20:47:10 +0000]: <41nbi32v> Failed login for a.b from 10.10.30.51 in session 41nbi32v2ii1q6h4 (error: 0)
/var/log/roundcube/access.log     combined format plus two fields: "<X-Request-ID>" <address that connected>
  203.0.113.77 - - [27/Dec/2026:20:47:45 +0000] "GET / HTTP/1.1" 200 6182 "-" "Mozilla/5.0 ..." "req-abc123" 10.10.10.10
```

In `access.log` the first field is the browser's address: taken from `X-Forwarded-For` only when the request came
from the edge proxy, otherwise the address that connected. Webmail sign-ins reach Dovecot from the webmail
container (`172.30.25.20`); the person's address is in `userlogins.log`.

## Tests

```
provision/roles/mail01/tests/run.sh        # containers on this workstation, ports 18084-18086 and 18143
provision/roles/mail01/tests/host-sim.sh   # the real install.sh in a throw-away Ubuntu 22.04 with its own Docker
```

`run.sh` generates the sample content, starts the same compose file through the same `lib/stack.sh` functions,
seeds, and runs `verify.py`: every mailbox and folder is compared with `index.tsv` over IMAP (count, Message-ID,
flags, date), every entry of `sensitive.json` is fetched and searched for its secrets, mail is sent over 25, 587 and
through the webmail, and each weakness below is demonstrated. Then both containers are restarted and checked again.
`host-sim.sh` runs `install.sh` three times (fresh, again with content, again after cleanup) inside a privileged
`ubuntu:22.04` container, checks what it left on disk, runs `verify.py` against the production ports and restarts
the Docker daemon. Both remove everything they created.

## VULNERABILITIES

All of these are deliberate. Examples assume an internal host, `D` set to the mail domain and `M=10.10.10.30`.

| # | Weakness | Demonstrate it |
|---|---|---|
| 1 | **No brute-force protection.** No Fail2ban, Dovecot's growing penalty for repeat offenders is switched off, Roundcube's per-address login limit is 0. Wrong guesses cost two seconds each and nothing else, on IMAP, SMTP and the webmail. | `hydra -L users.txt -P passwords.txt -t 16 imap://$M/PLAIN` |
| 2 | **Passwords in clear text on the wire.** IMAP 143 and SMTP 25/587 accept `LOGIN`/`AUTH PLAIN` without STARTTLS; the certificate is self-signed anyway. | `printf 'a CAPABILITY\r\nb LOGOUT\r\n' \| nc $M 143` shows `AUTH=PLAIN` and no `LOGINDISABLED`; `curl -v "imap://$M/" --user 'first.last:password'` logs in without TLS |
| 3 | **Internal open relay and sender forgery.** Anything from `10.10.0.0/16` is accepted on port 25 without a login, for any sender and any recipient. No SPF, DKIM or DMARC checks and no content filter. Mail for outside domains is accepted too, then dropped by the `discard` transport. | `swaks --server $M --from ceo@$D --to finance@$D --header 'Subject: Wire today' --body 'Please pay the attached.'` |
| 4 | **Sending as somebody else after login.** Any authenticated user may use any From address on 587. | `swaks --server $M:587 --auth-user first.last --auth-password '...' --from ceo@$D --to all-staff@$D` |
| 5 | **User enumeration.** `VRFY` is enabled and `RCPT TO` answers `550 User unknown` for addresses that do not exist. | `smtp-user-enum -M VRFY -D $D -U names.txt -t $M` or `printf 'EHLO x\r\nVRFY postmaster@%s\r\nVRFY nobody@%s\r\nQUIT\r\n' $D $D \| nc $M 25` (252 against 550) |
| 6 | **Old Roundcube.** 1.6.10 is missing the fix for CVE-2025-49113 (PHP object deserialisation through `_from` in `settings/upload`, fixed in 1.6.11): any mailbox login becomes code execution as `www-data` in the webmail container. Later 1.6.x fixes are missing as well. From there the session database (`/var/roundcube/db/sqlite.db`) and the session key (`ROUNDCUBEMAIL_DES_KEY` in the environment) give the passwords of everyone currently signed in. | `curl -s http://$M/ \| grep -o '"rcversion":[0-9]*'` prints `10610`; then any public proof of concept for the CVE with one mailbox login |
| 7 | **Sensitive mail.** Initial and reset passwords sent in clear text by the help desk, the local administrator and `svc_backup` passwords, shared mailbox logins, the portal admin password, wire instructions with bank details, an employee list with SSNs and salaries, a confidential leadership thread about where the crown-jewel data lives, card numbers mailed in by customers. `sensitive.json` in the build output lists every copy. | `curl -s "imap://$M/INBOX?TEXT%20password" --user 'first.last:...'` prints the numbers of the messages that mention a password |
| 8 | **Mailbox password = directory password.** Every employee mailbox uses the employee's Active Directory password, so one phished or sprayed mailbox password is a domain logon, and the reverse. | `nxc smb dc01 -u first.last -p 'password found for the mailbox'` |
| 9 | **No second factor and no lockout on the webmail**, which is the one mail service published to the internet. | repeat the two-request sign-in from `tests/verify.py` (`Webmail.login`: fetch `_token` and cookie, post `_user`/`_pass`) as often as you like: a wrong password answers 401, a right one redirects to `?_task=mail`, and nothing ever locks |
| 10 | **Phishing-prone users are named.** IT's unanswered reminder lists who has not done the awareness training. | search any IT mailbox for the subject `phishing awareness training` |

Not a weakness of this host: mail cannot leave the range. `default_transport` and `relay_transport` are `discard`,
the outbound SMTP client is never used, and Google Cloud blocks outbound port 25 from instances by default.
