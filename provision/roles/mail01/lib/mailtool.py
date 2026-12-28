#!/usr/bin/env python3
"""Host-side helpers for the mail01 role. Standard library only (Python 3.8+).

Works on the output of generator/mailgen.py (accounts.tsv, aliases.tsv, identities.tsv, index.tsv, messages/).
Used the same way by install.sh on the host and by tests/run.sh on a workstation.

  mailtool.py check <content>            validate the content directory, print a one-line summary
  mailtool.py accounts <content>         "email<TAB>password" per mailbox, postmaster placeholder filled in from
                                         $MAIL_POSTMASTER_PASSWORD (input for lib/hash-accounts.sh)
  mailtool.py aliases <content>          Postfix virtual alias table (docker-mailserver postfix-virtual.cf)
  mailtool.py maildir-tar <content>      tar stream of ready-made Maildir++ trees, to unpack in /var/mail
  mailtool.py expected <content>         JSON {mailbox: {folder: count}} of what maildir-tar contains
  mailtool.py site <domain> <company> <proxy-ip>[,<proxy-ip>...]
                                         JSON settings read by the webmail configuration
  mailtool.py render <template>          replace @NAME@ with the value of environment variable NAME
"""
import base64
import collections
import io
import json
import os
import pathlib
import re
import sys
import tarfile

VMAIL_UID = 5000          # the mail user inside the docker-mailserver image
VMAIL_GID = 5000
POSTMASTER_PLACEHOLDER = "__POSTMASTER__"
SEED_TAG = "bwseed"       # appears in the file name of every seeded message
ADDRESS = re.compile(r"^[a-z0-9][a-z0-9._+-]*@[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$")
FLAGS = set("DFRS")


def die(msg):
    sys.stderr.write("mailtool: %s\n" % msg)
    sys.exit(1)


def tsv(path, columns):
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) != columns:
            die("%s line %d: expected %d tab-separated fields, found %d" % (path.name, n, columns, len(parts)))
        rows.append(parts)
    return rows


def accounts(content):
    rows = tsv(content / "accounts.tsv", 3)
    seen = set()
    for email, password, _name in rows:
        if not ADDRESS.match(email):
            die("accounts.tsv: not a usable mailbox address: %r" % email)
        if email in seen:
            die("accounts.tsv: duplicate mailbox %s" % email)
        if not password or password != password.strip() or "\n" in password:
            die("accounts.tsv: empty or padded password for %s" % email)
        seen.add(email)
    if not rows:
        die("accounts.tsv is empty")
    return rows


def index(content):
    """-> [(mailbox, folder, path, flags, epoch)] in file order, validated against accounts.tsv."""
    boxes = {a[0] for a in accounts(content)}
    root = (content / "messages").resolve()
    rows = []
    for mailbox, folder, rel, flags, epoch, _msgid, _subject in tsv(content / "index.tsv", 7):
        if mailbox not in boxes:
            die("index.tsv: %s has mail but no line in accounts.tsv" % mailbox)
        if not folder or "/" in folder or "." in folder or folder.startswith("~") or folder != folder.strip():
            die("index.tsv: folder name %r cannot be stored as a Maildir++ folder" % folder)
        if set(flags) - FLAGS:
            die("index.tsv: unknown flag in %r (%s)" % (flags, rel))
        path = (content / rel).resolve()
        if root not in path.parents or not path.is_file():
            die("index.tsv: message file missing or outside messages/: %s" % rel)
        rows.append((mailbox, folder, path, "".join(sorted(set(flags))), int(epoch)))
    if not rows:
        die("index.tsv lists no messages")
    return rows


def imap_utf7(name):
    """Folder name as Dovecot stores it on disk (modified UTF-7, RFC 3501 section 5.1.3)."""
    out, buf = [], []

    def flush():
        if buf:
            raw = "".join(buf).encode("utf-16-be")
            out.append("&" + base64.b64encode(raw).decode().rstrip("=").replace("/", ",") + "-")
            del buf[:]
    for ch in name:
        if 0x20 <= ord(ch) <= 0x7e:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            buf.append(ch)
    flush()
    return "".join(out)


def expected(content):
    counts = collections.OrderedDict()
    for mailbox, folder, _path, _flags, _epoch in index(content):
        counts.setdefault(mailbox, collections.OrderedDict())
        counts[mailbox][folder] = counts[mailbox].get(folder, 0) + 1
    return counts


def cmd_check(content):
    acct, rows = accounts(content), index(content)
    for name, cols in (("aliases.tsv", 2), ("identities.tsv", 4)):
        tsv(content / name, cols)
    folders = sum(len(f) for f in expected(content).values())
    print("%d mailboxes, %d messages in %d folders" % (len(acct), len(rows), folders))


def cmd_accounts(content):
    secret = os.environ.get("MAIL_POSTMASTER_PASSWORD", "")
    out = []
    for email, password, _name in accounts(content):
        if password == POSTMASTER_PLACEHOLDER:
            if not secret:
                die("MAIL_POSTMASTER_PASSWORD is not set")
            password = secret
        if "\t" in password:
            die("password of %s contains a tab" % email)
        out.append("%s\t%s\n" % (email, password))
    sys.stdout.write("".join(out))


def cmd_aliases(content):
    boxes = {a[0] for a in accounts(content)}
    lines = []
    for alias, targets in tsv(content / "aliases.tsv", 2):
        members = [t for t in targets.split(",") if t]
        if not ADDRESS.match(alias) or not members or any(not ADDRESS.match(t) for t in members):
            die("aliases.tsv: bad entry for %r" % alias)
        if alias in boxes:
            die("aliases.tsv: %s is also a mailbox" % alias)
        lines.append("%s %s\n" % (alias, ",".join(members)))
    sys.stdout.write("".join(lines))


def cmd_maildir_tar(content):
    """Maildir++ trees for every mailbox as one tar stream on stdout.

    Layout inside /var/mail (docker-mailserver: mail_location = maildir:/var/mail/%d/%n):
      <domain>/<user>/{cur,new,tmp}                    INBOX
      <domain>/<user>/.<Folder>/{cur,new,tmp}          every other folder, plus the marker file "maildirfolder"
      <domain>/<user>/subscriptions                    one folder name per line
    Message files are named <epoch>.M<seq>P1.bwseed,S=<size>:2,<flags>. Dovecot takes the IMAP INTERNALDATE from
    the file's mtime, the flags from the suffix and assigns UIDs in file-name order, which is date order here.
    """
    rows = index(content)
    acct = accounts(content)
    tar = tarfile.open(fileobj=sys.stdout.buffer, mode="w|", format=tarfile.GNU_FORMAT)
    made = set()
    newest = max(r[4] for r in rows)

    def entry(name, mode, kind=tarfile.REGTYPE, size=0, mtime=newest):
        ti = tarfile.TarInfo(name)
        ti.type, ti.mode, ti.size, ti.mtime = kind, mode, size, mtime
        ti.uid, ti.gid, ti.uname, ti.gname = VMAIL_UID, VMAIL_GID, "", ""
        return ti

    def mkdir(name):
        if name not in made:
            made.add(name)
            tar.addfile(entry(name, 0o700, tarfile.DIRTYPE))

    def mkfile(name, data):
        tar.addfile(entry(name, 0o600, size=len(data)), io.BytesIO(data))

    def maildir(base):
        mkdir(base)
        for sub in ("cur", "new", "tmp"):
            mkdir(base + "/" + sub)

    folders = collections.OrderedDict()
    for email, _pw, _name in acct:
        local, domain = email.split("@")
        mkdir(domain)
        maildir("%s/%s" % (domain, local))
        folders[email] = []
    for seq, (mailbox, folder, path, flags, epoch) in enumerate(rows, 1):
        local, domain = mailbox.split("@")
        base = "%s/%s" % (domain, local)
        if folder.upper() != "INBOX":
            base += "/." + imap_utf7(folder)
            if folder not in folders[mailbox]:
                folders[mailbox].append(folder)
                maildir(base)
                mkfile(base + "/maildirfolder", b"")
        data = path.read_bytes().replace(b"\r\n", b"\n")
        name = "%s/cur/%d.M%06dP1.%s,S=%d:2,%s" % (base, epoch, seq, SEED_TAG, len(data), flags)
        tar.addfile(entry(name, 0o600, size=len(data), mtime=epoch), io.BytesIO(data))
    for mailbox, names in folders.items():
        local, domain = mailbox.split("@")
        if names:
            mkfile("%s/%s/subscriptions" % (domain, local), "".join(imap_utf7(n) + "\n" for n in names).encode())
    tar.close()
    sys.stdout.buffer.flush()


def cmd_site(domain, company, proxies):
    json.dump({
        "domain": domain,
        "product_name": "%s Webmail" % company,
        "support_url": "mailto:helpdesk@%s" % domain,
        "proxies": [p for p in proxies.split(",") if p],
    }, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")


def cmd_render(template):
    text = pathlib.Path(template).read_text(encoding="utf-8")

    def value(m):
        if m.group(1) not in os.environ:
            die("%s: environment variable %s is not set" % (template, m.group(1)))
        return os.environ[m.group(1)]
    sys.stdout.write(re.sub(r"@([A-Z][A-Z0-9_]*)@", value, text))


def main(argv):
    if len(argv) < 2:
        die(__doc__.strip())
    cmd, args = argv[0], argv[1:]
    if cmd in ("check", "accounts", "aliases", "maildir-tar", "expected"):
        content = pathlib.Path(args[0])
        if not (content / "accounts.tsv").is_file() or not (content / "index.tsv").is_file():
            die("%s does not look like mail content (accounts.tsv, index.tsv)" % content)
        if cmd == "check":
            cmd_check(content)
        elif cmd == "accounts":
            cmd_accounts(content)
        elif cmd == "aliases":
            cmd_aliases(content)
        elif cmd == "maildir-tar":
            cmd_maildir_tar(content)
        else:
            json.dump(expected(content), sys.stdout, indent=1)
            sys.stdout.write("\n")
    elif cmd == "site" and len(args) == 3:
        cmd_site(*args)
    elif cmd == "render" and len(args) == 1:
        cmd_render(args[0])
    else:
        die(__doc__.strip())


if __name__ == "__main__":
    main(sys.argv[1:])
