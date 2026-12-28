#!/usr/bin/env python3
"""Checks for the mail01 test stack started by run.sh. Standard library only.

Talks to the stack the way range users and attackers do: IMAP, SMTP and HTTP on the published loopback ports,
plus a few `docker exec` calls for things only visible inside (port 993, the edge-proxy path, process list).
Exit status 0 only if every check passed. Passwords are never printed.
"""
import argparse
import collections
import email
import email.policy
import email.utils
import http.cookiejar
import imaplib
import json
import pathlib
import re
import smtplib
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HOST = "127.0.0.1"
PORT_WEB, PORT_SMTP, PORT_SUBMISSION, PORT_IMAP = 18084, 18085, 18086, 18143
WEB = "http://%s:%d" % (HOST, PORT_WEB)
HELO = "ws-fin-07.corp.example"
FLAG_NAMES = {"S": "\\Seen", "R": "\\Answered", "F": "\\Flagged", "D": "\\Draft"}
FORWARDED_CLIENT = "203.0.113.77"

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, " [%s]" % detail if detail else ""))
    return bool(ok)


def section(title):
    print("\n-- %s" % title)


def docker_exec(container, *cmd, stdin=None):
    p = subprocess.run(["docker", "exec", "-i", container] + list(cmd), input=stdin, capture_output=True, timeout=180)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def read_log(path):
    try:
        return pathlib.Path(path).read_text(errors="replace")
    except OSError:
        return ""


def wait_for(fn, seconds=40, pause=1.0):
    end = time.time() + seconds
    while True:
        value = fn()
        if value or time.time() > end:
            return value
        time.sleep(pause)


# ---------------------------------------------------------------- IMAP helpers
def imap(user, password):
    m = imaplib.IMAP4(HOST, PORT_IMAP)
    m.login(user, password)
    return m


def quote(folder):
    return '"%s"' % folder.replace("\\", "\\\\").replace('"', '\\"')


def folder_listing(m):
    names = set()
    for line in m.list()[1]:
        mm = re.match(rb'\((?P<flags>[^)]*)\) "(?P<sep>[^"]*)" (?P<name>.*)$', line)
        name = mm.group("name").decode()
        names.add(name[1:-1] if name.startswith('"') else name)
    return names


def folder_contents(m, folder):
    """-> [(message-id, flags frozenset, internaldate epoch)] in sequence order."""
    typ, data = m.select(quote(folder), readonly=True)
    if typ != "OK":
        raise RuntimeError("cannot open %s" % folder)
    if int(data[0]) == 0:
        return []
    typ, data = m.fetch("1:*", "(INTERNALDATE FLAGS BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
    out = []
    for item in data:
        if not isinstance(item, tuple):
            continue
        meta, header = item
        msgid = email.message_from_bytes(header)["Message-ID"]
        flags = frozenset(f.decode() for f in imaplib.ParseFlags(meta)) - {"\\Recent"}
        stamp = int(time.mktime(imaplib.Internaldate2tuple(meta)))
        out.append(((msgid or "").strip(), flags, stamp))
    return out


def find_subject(user, password, folder, token):
    try:
        m = imap(user, password)
        m.select(quote(folder), readonly=True)
        criteria = []
        for word in ([token] if isinstance(token, str) else token):
            criteria += ["SUBJECT", '"%s"' % word]
        typ, data = m.search(None, *criteria)
        ids = data[0].split()
        flags = None
        if ids:
            flags = imaplib.ParseFlags(m.fetch(ids[-1], "(FLAGS)")[1][0])
        m.logout()
        return (ids, flags) if ids else None
    except imaplib.IMAP4.error:
        return None


def message_text(raw):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    parts = [str(msg["Subject"] or "")]
    for part in msg.walk():
        if part.is_multipart():
            continue
        if part.get_content_maintype() == "text":
            try:
                parts.append(part.get_content())
            except Exception:  # noqa: BLE001
                parts.append(part.get_payload(decode=True).decode("utf-8", "replace"))
    return "\n".join(parts)


def simple_message(sender, to, subject, body="Test message.\n", name=None):
    return ("From: %s <%s>\r\nTo: %s\r\nSubject: %s\r\nDate: %s\r\nMessage-ID: <%s.%d@%s>\r\n"
            "MIME-Version: 1.0\r\nContent-Type: text/plain; charset=us-ascii\r\n\r\n%s" % (
                name or sender.split("@")[0], sender, to, subject, email.utils.formatdate(localtime=False),
                re.sub(r"[^a-z0-9]", "", subject.lower()), int(time.time() * 1000), sender.split("@")[1],
                body.replace("\n", "\r\n"))).encode()


# ---------------------------------------------------------------- webmail helpers
class Webmail(object):
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.token = None

    def get(self, path, headers=None):
        req = urllib.request.Request(WEB + path, headers=headers or {})
        r = self.op.open(req, timeout=60)
        return r.status, r.geturl(), r.read().decode("utf-8", "replace")

    def post(self, path, form):
        try:
            r = self.op.open(WEB + path, urllib.parse.urlencode(form).encode(), timeout=60)
            return r.status, r.geturl(), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, path, e.read().decode("utf-8", "replace")

    def login(self, user, password):
        status, _, page = self.get("/")
        token = re.search(r'name="_token" value="([^"]+)"', page).group(1)
        status, url, page = self.post("/?_task=login", {
            "_token": token, "_task": "login", "_action": "login", "_timezone": "America/New_York", "_url": "",
            "_user": user, "_pass": password})
        m = re.search(r'"request_token":"([^"]+)"', page)
        self.token = m.group(1) if m else None
        return status, url, page

    def inbox(self):
        status, _, body = self.get("/?_task=mail&_action=list&_mbox=INBOX&_remote=1&_unlock=1",
                                   {"X-Roundcube-Request": self.token, "X-Requested-With": "XMLHttpRequest"})
        return json.loads(body)

    def send(self, to, subject, text):
        status, url, page = self.get("/?_task=mail&_action=compose")
        compose_id = re.search(r"_id=([0-9a-f]+)", url).group(1)
        select = re.search(r'<select name="_from".*?</select>', page, re.S).group(0)
        form = {"_token": re.search(r'name="_token" value="([^"]+)"', page).group(1), "_task": "mail",
                "_action": "send", "_id": compose_id, "_attachments": "",
                "_from": re.search(r'<option value="(\d+)"', select).group(1), "_to": to, "_cc": "", "_bcc": "",
                "_replyto": "", "_followupto": "", "_subject": subject, "_draft_saveid": "", "_priority": "0",
                "_store_target": "Sent", "_is_html": "0", "_framed": "1", "_message": text}
        status, _, out = self.post("/?_task=mail&_unlock=loading1&_framed=1&_lang=en_US", form)
        return "sent_successfully" in out, page, out


# Runs inside the mail server container: a sign-in the way the edge proxy forwards one (X-Forwarded-For/-Proto).
PROXY_SNIPPET = r"""
import http.client, json, re, sys, urllib.parse
user, password, client = json.load(sys.stdin)
fwd = {"X-Forwarded-For": client, "X-Forwarded-Proto": "https", "X-Request-ID": "bwtest-proxied-1",
       "Host": "mail.proxied.example"}
c = http.client.HTTPConnection("webmail", 80, timeout=60)
c.request("GET", "/", headers=fwd)
r = c.getresponse(); page = r.read().decode("utf-8", "replace")
cookies = r.headers.get_all("Set-Cookie") or []
token = re.search(r'name="_token" value="([^"]+)"', page).group(1)
jar = "; ".join(x.split(";")[0] for x in cookies)
body = urllib.parse.urlencode({"_token": token, "_task": "login", "_action": "login", "_timezone": "UTC", "_url": "",
                               "_user": user, "_pass": password})
h = dict(fwd); h["Cookie"] = jar; h["Content-Type"] = "application/x-www-form-urlencoded"
c = http.client.HTTPConnection("webmail", 80, timeout=60)
c.request("POST", "/?_task=login", body=body, headers=h)
r = c.getresponse(); r.read()
print(json.dumps({"get": 200, "cookies": cookies, "login_status": r.status, "location": r.headers.get("Location", ""),
                  "login_cookies": r.headers.get_all("Set-Cookie") or []}))
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--content", required=True)
    ap.add_argument("--company", required=True)
    ap.add_argument("--mail-container", required=True)
    ap.add_argument("--webmail-container", required=True)
    ap.add_argument("--mail-logs", required=True)
    ap.add_argument("--webmail-logs", required=True)
    ap.add_argument("--proxy-ip", required=True)
    ap.add_argument("--etc", default="")
    ap.add_argument("--ports", default="18084,18085,18086,18143", help="webmail,smtp,submission,imap on 127.0.0.1")
    ap.add_argument("--after-restart", action="store_true")
    args = ap.parse_args()
    global PORT_WEB, PORT_SMTP, PORT_SUBMISSION, PORT_IMAP, WEB
    PORT_WEB, PORT_SMTP, PORT_SUBMISSION, PORT_IMAP = [int(x) for x in args.ports.split(",")]
    WEB = "http://%s:%d" % (HOST, PORT_WEB)

    content = pathlib.Path(args.content)
    co = json.loads(pathlib.Path(args.company).read_text())
    domain = co["company"]["domain"]
    postmaster_pw = co["credentials"]["mail_postmaster"]["password"]
    password = {}
    for line in (content / "accounts.tsv").read_text().splitlines():
        addr, pw, _name = line.split("\t")
        password[addr] = postmaster_pw if pw == "__POSTMASTER__" else pw
    expected = collections.OrderedDict()
    for line in (content / "index.tsv").read_text().splitlines():
        box, folder, rel, flags, epoch, msgid, subject = line.split("\t")
        expected.setdefault(box, collections.OrderedDict()).setdefault(folder, []).append(
            (msgid, frozenset(FLAG_NAMES[f] for f in flags), int(epoch), subject))
    sensitive = json.loads((content / "sensitive.json").read_text())["items"]
    aliases = dict(l.split("\t") for l in (content / "aliases.tsv").read_text().splitlines())
    staff = [e for e in co["employees"] if e["email"] in password]
    # Two ordinary employees for the named checks: the first non-IT, non-executive people in the directory.
    alice, bob = [e for e in staff if not e["is_it"] and not e["is_executive"]][:2]
    mail_log = pathlib.Path(args.mail_logs) / "mail.log"
    web_logs = pathlib.Path(args.webmail_logs)
    run_id = "bw%d" % int(time.time())
    fresh = not args.after_restart

    # ------------------------------------------------------------ 1. logins
    section("IMAP logins (port 143, no TLS)")
    for person in (alice, bob):
        try:
            m = imap(person["email"], person["password"])
            ok = m.state == "AUTH"
            m.logout()
        except imaplib.IMAP4.error as exc:
            ok = False
            print("   %s" % exc)
        check("employee %s logs in with the generated password" % person["email"], ok)
    try:
        m = imap(alice["email"].split("@")[0], alice["password"])
        m.logout()
        check("bare mailbox name is accepted as login (%s)" % alice["email"].split("@")[0], True)
    except imaplib.IMAP4.error as exc:
        check("bare mailbox name is accepted as login", False, str(exc))
    m = imaplib.IMAP4(HOST, PORT_IMAP)
    caps = set(m.capabilities)
    check("plaintext LOGIN is offered before STARTTLS", "LOGINDISABLED" not in caps and "AUTH=PLAIN" in caps and "STARTTLS" in caps,
          " ".join(sorted(caps)))
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    m.starttls(ssl_context=ctx)
    cert = ssl.DER_cert_to_PEM_cert(m.sock.getpeercert(True))
    m.login(bob["email"], bob["password"])
    m.logout()
    check("STARTTLS on 143 works with the self-signed certificate", "BEGIN CERTIFICATE" in cert)
    try:
        imap(alice["email"], alice["password"] + "x")
        check("wrong password is rejected", False)
    except imaplib.IMAP4.error:
        check("wrong password is rejected", True)
    try:
        m = imap("postmaster@" + domain, postmaster_pw)
        m.logout()
        ok = True
    except imaplib.IMAP4.error:
        ok = False
    check("postmaster logs in with MAIL_POSTMASTER_PASSWORD", ok)
    try:
        imap("postmaster@" + domain, "__POSTMASTER__")
        check("the postmaster placeholder is not a password", False)
    except imaplib.IMAP4.error:
        check("the postmaster placeholder is not a password", True)
    rc, out, _ = docker_exec(args.mail_container, "bash", "-c",
                             "echo 'a LOGOUT' | openssl s_client -connect 127.0.0.1:993 -quiet 2>/dev/null | head -1")
    check("IMAP over TLS answers on 993", "Dovecot" in out and "OK" in out, out.strip()[:60])
    rc, out, _ = docker_exec(args.mail_container, "bash", "-c",
                             "echo | openssl s_client -connect 127.0.0.1:993 2>/dev/null | openssl x509 -noout -subject -ext subjectAltName")
    check("certificate is for mail.%s" % domain, "CN = mail.%s" % domain in out and "DNS:mail.%s" % domain in out)

    # ------------------------------------------------------------ 2. seeded content
    section("seeded mailboxes against index.tsv (every mailbox, every folder)")
    problems, total, folders_seen, order_bad = [], 0, 0, 0
    for box, folders in expected.items():
        try:
            m = imap(box, password[box])
        except imaplib.IMAP4.error as exc:
            problems.append("%s: login failed (%s)" % (box, exc))
            continue
        listed = folder_listing(m)
        for folder, rows in folders.items():
            folders_seen += 1
            if folder not in listed:
                problems.append("%s: folder %s missing" % (box, folder))
                continue
            got = folder_contents(m, folder)
            want = collections.Counter((r[0], r[1], r[2]) for r in rows)
            have = collections.Counter(got)
            total += sum((want & have).values())
            if fresh and len(got) != len(rows):
                problems.append("%s/%s: %d messages, expected %d" % (box, folder, len(got), len(rows)))
            missing = want - have
            if missing:
                problems.append("%s/%s: %d of %d seeded messages differ (id, flags or date), e.g. %s" % (
                    box, folder, sum(missing.values()), len(rows), list(missing)[0][0]))
            seeded_ids = {r[0] for r in rows}
            stamps = [g[2] for g in got if g[0] in seeded_ids]
            if stamps != sorted(stamps):
                order_bad += 1
        subs = set()
        for line in m.lsub()[1]:
            if line:
                name = line.decode().split(' "." ', 1)[-1]
                subs.add(name[1:-1] if name.startswith('"') else name)
        not_subscribed = [f for f in folders if f != "INBOX" and f not in subs]
        if not_subscribed:
            problems.append("%s: not subscribed: %s" % (box, ", ".join(not_subscribed)))
        m.logout()
    n_expected = sum(len(r) for f in expected.values() for r in f.values())
    for p in problems[:12]:
        print("   " + p)
    check("all %d seeded messages are in their folder with the right Message-ID, flags and date" % n_expected,
          not problems and total == n_expected,
          "%d matched in %d folders of %d mailboxes" % (total, folders_seen, len(expected)))
    check("messages are numbered in date order in every folder", order_bad == 0, "%d folders out of order" % order_bad)
    for person in (alice, bob):
        m = imap(person["email"], person["password"])
        bad = []
        for folder, rows in expected[person["email"]].items():
            typ, data = m.status(quote(folder), "(MESSAGES UNSEEN)")
            mm = re.search(rb"MESSAGES (\d+) UNSEEN (\d+)", data[0])
            unseen = sum(1 for r in rows if "\\Seen" not in r[1])
            if fresh and (int(mm.group(1)), int(mm.group(2))) != (len(rows), unseen):
                bad.append(folder)
            if int(mm.group(1)) < len(rows):
                bad.append(folder)
        m.logout()
        counts = ", ".join("%s %d" % (f, len(r)) for f, r in expected[person["email"]].items())
        check("STATUS counts for %s match the generator" % person["email"], not bad, counts)

    # ------------------------------------------------------------ 3. sensitive mail
    section("deliberately sensitive mail (sensitive.json) over IMAP")
    by_box = collections.OrderedDict()
    for item in sensitive:
        by_box.setdefault(item["mailbox"], []).append(item)
    found, bad = 0, []
    for box, items in by_box.items():
        m = imap(box, password[box])
        for item in items:
            m.select(quote(item["folder"]), readonly=True)
            typ, data = m.search(None, "HEADER", "Message-ID", '"%s"' % item["message_id"])
            ids = data[0].split()
            if not ids:
                bad.append("%s %s/%s: not found" % (item["category"], box, item["folder"]))
                continue
            raw = m.fetch(ids[0], "(BODY.PEEK[])")[1][0][1]
            text = message_text(raw)
            if all(n in text for n in item["needles"]):
                found += 1
            else:
                bad.append("%s %s/%s: content differs" % (item["category"], box, item["folder"]))
        m.logout()
    for p in bad[:8]:
        print("   " + p)
    cats = collections.Counter(i["category"] for i in sensitive)
    check("all %d sensitive copies are retrievable with their secrets intact" % len(sensitive), found == len(sensitive) and not bad,
          ", ".join("%s %d" % kv for kv in sorted(cats.items())))
    loot = next((i for i in sensitive if i["category"] == "local_admin_password" and i["folder"] == "INBOX"), None)
    if loot:
        # The one-liner from the README, run from inside the network: curl, IMAP without TLS, body search.
        rc, out, err = docker_exec(args.mail_container, "curl", "-s", "-m", "30", "--url", "imap://127.0.0.1/INBOX?TEXT%20password",
                                   "--user", "%s:%s" % (loot["mailbox"].split("@")[0], password[loot["mailbox"]]))
        check("README one-liner: curl searches a mailbox for \"password\" over plain IMAP", rc == 0 and bool(re.match(r"\* SEARCH( \d+)+", out)),
              out.strip()[:60] or err.strip()[:80])
    welcome = next((i for i in sensitive if i["category"] == "initial_password" and i.get("valid")), None)
    if welcome:
        starter = next((e for e in staff if e["password"] in welcome["needles"]), None)
        ok = False
        if starter:
            m = imap(welcome["mailbox"], password[welcome["mailbox"]])
            m.select(quote(welcome["folder"]), readonly=True)
            ids = m.search(None, "HEADER", "Message-ID", '"%s"' % welcome["message_id"])[1][0].split()
            text = message_text(m.fetch(ids[0], "(BODY.PEEK[])")[1][0][1])
            m.logout()
            try:
                m2 = imap(starter["email"], starter["password"])
                m2.logout()
                ok = starter["password"] in text
            except imaplib.IMAP4.error:
                ok = False
        check("known sensitive message: initial password mail in %s/%s (\"%s\") holds a password that works" % (
            welcome["mailbox"], welcome["folder"], welcome["subject"]), ok)
    else:
        check("an initial_password item exists in sensitive.json", False)

    if args.after_restart:
        section("after restart")
        marker = wait_for(lambda: find_subject(bob["email"], bob["password"], "INBOX", ("bwtest bw", " internal")), 5)
        check("mail delivered before the restart is still there", bool(marker))
        token = "%s restart" % run_id
        s = smtplib.SMTP(HOST, PORT_SMTP, local_hostname=HELO, timeout=60)
        s.sendmail("scanner@" + domain, [alice["email"]], simple_message("scanner@" + domain, alice["email"], "bwtest " + token))
        s.quit()
        check("SMTP delivery works after the restart", bool(wait_for(lambda: find_subject(alice["email"], alice["password"], "INBOX", token))))
        w = Webmail()
        status, url, page = w.login(alice["email"], alice["password"])
        check("webmail sign-in works after the restart", "_task=mail" in url and alice["email"] in page)
        rc, out, _ = docker_exec(args.webmail_container, "php", "-r",
                                 'echo (new PDO("sqlite:/var/roundcube/db/sqlite.db"))->query("select count(*) from users")->fetchColumn();')
        check("webmail accounts survived the restart", out.strip() == str(len(password)), out.strip())
        check("mail.log on the host side is still being written", "message-id=<bwtest%srestart." % run_id in read_log(mail_log))
        return finish()

    # ------------------------------------------------------------ 4. no brute-force protection
    section("password guessing")
    failures = []

    def guess(i):
        try:
            imap(bob["email"], "Winter20%02d!" % i)
            failures.append("accepted")
        except imaplib.IMAP4.error:
            pass
        except Exception as exc:  # noqa: BLE001
            failures.append(str(exc))
    threads = [threading.Thread(target=guess, args=(i,)) for i in range(24)]
    t0 = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    burst = time.time() - t0
    t0 = time.time()
    try:
        m = imap(bob["email"], bob["password"])
        m.logout()
        ok = True
    except imaplib.IMAP4.error:
        ok = False
    check("24 wrong IMAP passwords from one address, then the right one still works at once", ok and not failures and time.time() - t0 < 2.0,
          "burst %.1fs, next login %.2fs" % (burst, time.time() - t0))

    # ------------------------------------------------------------ 5. SMTP on 25
    section("SMTP (port 25) from an internal client, no login")
    s = smtplib.SMTP(HOST, PORT_SMTP, local_hostname=HELO, timeout=60)
    s.ehlo()
    auth = s.esmtp_features.get("auth", "")
    check("AUTH PLAIN/LOGIN is offered on 25 without TLS", "PLAIN" in auth and "LOGIN" in auth, auth.strip())
    check("STARTTLS and VRFY are advertised", s.has_extn("starttls") and s.has_extn("vrfy"))
    code_ok, _ = s.verify(alice["email"])
    code_bad, _ = s.verify("no.such.person@" + domain)
    check("VRFY tells real mailboxes from invented ones", code_ok == 252 and code_bad == 550, "%d / %d" % (code_ok, code_bad))
    s.docmd("MAIL FROM:<scanner@%s>" % domain)
    rcpt_ok = s.docmd("RCPT TO:<%s>" % bob["email"])[0]
    rcpt_bad = s.docmd("RCPT TO:<no.such.person@%s>" % domain)[0]
    s.rset()
    check("RCPT TO tells real mailboxes from invented ones", rcpt_ok == 250 and rcpt_bad == 550, "%d / %d" % (rcpt_ok, rcpt_bad))
    token = "%s internal" % run_id
    refused = s.sendmail("scanner@" + domain, [bob["email"]], simple_message("scanner@" + domain, bob["email"], "bwtest " + token))
    hit = wait_for(lambda: find_subject(bob["email"], bob["password"], "INBOX", token))
    check("unauthenticated mail from an internal client is delivered to %s" % bob["email"], not refused and bool(hit))
    check("the delivered message arrives unread", bool(hit) and b"\\Seen" not in (hit[1] or ()))
    ceo = next(e for e in staff if e["is_executive"])
    token = "%s spoofed" % run_id
    s.sendmail(ceo["email"], [alice["email"]], simple_message(ceo["email"], alice["email"], "bwtest " + token, name=ceo["name"]))
    check("mail with a forged internal sender (%s) is accepted and delivered" % ceo["email"],
          bool(wait_for(lambda: find_subject(alice["email"], alice["password"], "INBOX", token))))
    list_addr = "it@" + domain if "it@" + domain in aliases else sorted(aliases)[0]
    members = [a for a in aliases[list_addr].split(",") if a in password][:2]
    token = "%s list" % run_id
    s.sendmail("scanner@" + domain, [list_addr], simple_message("scanner@" + domain, list_addr, "bwtest " + token))
    got = [bool(wait_for(lambda a=a: find_subject(a, password[a], "INBOX", token))) for a in members]
    check("mail to the distribution list %s reaches its members" % list_addr, members and all(got), ", ".join(members))
    outside = "accounts.payable@partner-%s.example" % run_id
    refused = s.sendmail("scanner@" + domain, [outside], simple_message("scanner@" + domain, outside, "bwtest outbound " + run_id))
    s.quit()
    line = wait_for(lambda: next((l for l in read_log(mail_log).splitlines() if "to=<%s>" % outside in l), None), 20)
    check("mail for an outside domain is accepted from the internal network (open relay)", not refused)
    check("and is dropped, not sent: status=sent (outbound-delivery-disabled)",
          bool(line) and "postfix/discard" in line and "outbound-delivery-disabled" in line, (line or "no log line")[-110:])
    log = read_log(mail_log)
    check("the outbound SMTP client never ran", not re.search(r"postfix/(smtp|relay)\[", log))
    rc, out, _ = docker_exec(args.mail_container, "postqueue", "-j")
    check("nothing is left in the queue", out.strip() == "", out.strip()[:80])
    s = smtplib.SMTP(HOST, PORT_SMTP, local_hostname=HELO, timeout=60)
    s.ehlo()
    code, _ = s.login(alice["email"], alice["password"])
    s.quit()
    check("login on port 25 succeeds without TLS", code == 235)
    s = smtplib.SMTP(HOST, PORT_SMTP, local_hostname=HELO, timeout=60)
    s.starttls(context=ctx)
    s.ehlo()
    s.quit()
    check("STARTTLS on 25 works", True)

    # ------------------------------------------------------------ 6. submission
    section("submission (port 587)")
    s = smtplib.SMTP(HOST, PORT_SUBMISSION, local_hostname=HELO, timeout=60)
    s.ehlo()
    try:
        s.sendmail(alice["email"], [bob["email"]], simple_message(alice["email"], bob["email"], "bwtest must not arrive"))
        check("587 refuses mail without a login", False)
    except smtplib.SMTPException:
        check("587 refuses mail without a login", True)
    s.rset()
    try:
        s.login(alice["email"], "Summer2026!")
        check("587 rejects a wrong password", False)
    except smtplib.SMTPAuthenticationError:
        check("587 rejects a wrong password", True)
    s.quit()
    s = smtplib.SMTP(HOST, PORT_SUBMISSION, local_hostname=HELO, timeout=60)
    s.ehlo()
    code, _ = s.login(alice["email"], alice["password"])
    token = "%s submission" % run_id
    s.sendmail(alice["email"], [bob["email"]], simple_message(alice["email"], bob["email"], "bwtest " + token))
    check("587 accepts a login without TLS and delivers", code == 235
          and bool(wait_for(lambda: find_subject(bob["email"], bob["password"], "INBOX", token))))
    token = "%s as-ceo" % run_id
    refused = s.sendmail(ceo["email"], [bob["email"]], simple_message(ceo["email"], bob["email"], "bwtest " + token, name=ceo["name"]))
    s.quit()
    check("a logged-in user may send as somebody else", not refused
          and bool(wait_for(lambda: find_subject(bob["email"], bob["password"], "INBOX", token))))

    # ------------------------------------------------------------ 7. webmail
    section("webmail (Roundcube)")
    w = Webmail()
    status, _, page = w.get("/")
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    check("login page loads", status == 200 and "rcmloginuser" in page and "rcmloginpwd" in page)
    check("login page carries the company name", co["company"]["name"] in (title.group(1) if title else ""), title.group(1) if title else "")
    rc, out, _ = docker_exec(args.webmail_container, "grep", "RCMAIL_VERSION", "/var/www/html/program/include/iniset.php")
    check("Roundcube is the pinned 1.6.10", "'1.6.10'" in out, out.strip())
    bad = Webmail()
    status, _, page = bad.login(alice["email"], "Autumn2026!")
    check("wrong password is refused (HTTP 401)", status == 401 and "_task=mail" not in page, "HTTP %d" % status)
    status, url, page = w.login(alice["email"].split("@")[0], alice["password"])
    check("scripted sign-in with the bare mailbox name succeeds", status == 200 and "_task=mail" in url and alice["email"] in page, url.split("&_token")[0])
    listing = w.inbox()
    plain = [r for r in expected[alice["email"]]["INBOX"] if re.match(r"^[A-Za-z0-9 ,.:()-]+$", r[3])]
    newest = sorted(plain, key=lambda r: r[2])[-1]
    check("the inbox listing shows seeded mail (\"%s\")" % newest[3], json.dumps(newest[3])[1:-1] in listing.get("exec", ""))
    status, _, ident = w.get("/?_task=settings&_action=identities")
    check("the pre-created identity carries the display name", alice["name"] in ident)
    token = "%s webmail" % run_id
    sent, compose_page, out = w.send(bob["email"], "bwtest " + token, "Sent from the webmail.\n")
    check("the compose form offers the seeded signature", '"signatures"' in compose_page and alice["name"] in compose_page)
    check("sending from the webmail succeeds", sent, re.sub(r"\s+", " ", out)[-160:] if not sent else "")
    check("the message reaches the recipient", bool(wait_for(lambda: find_subject(bob["email"], bob["password"], "INBOX", token))))
    check("and a copy is in the sender's Sent folder", bool(wait_for(lambda: find_subject(alice["email"], alice["password"], "Sent", token))))
    rc, out, _ = docker_exec(args.webmail_container, "php", "-r",
                             'echo (new PDO("sqlite:/var/roundcube/db/sqlite.db"))->query("select count(*) from users")->fetchColumn();')
    check("sign-in reused the pre-created webmail account (no duplicates)", out.strip() == str(len(password)), out.strip())
    for i in range(8):
        status, _, _ = Webmail().login(bob["email"], "Password%d!" % i)
    status, url, page = Webmail().login(bob["email"], bob["password"])
    check("8 wrong webmail passwords in a row, then the right one works (no throttling)", "_task=mail" in url)

    section("webmail behind the edge proxy")
    status, _, _ = Webmail().get("/?probe=" + run_id, {"X-Forwarded-For": "198.51.100.9", "X-Forwarded-Proto": "https"})
    rc, out, err = docker_exec(args.mail_container, "python3", "-c", PROXY_SNIPPET,
                               stdin=json.dumps([bob["email"], bob["password"], FORWARDED_CLIENT]).encode())
    try:
        res = json.loads(out)
    except ValueError:
        res = {}
        print("   " + (err or out)[-300:])
    cookies = " ".join(res.get("cookies", []) + res.get("login_cookies", []))
    check("X-Forwarded-Proto from the proxy marks the session cookie Secure", "roundcube_sessid" in cookies and "secure" in cookies.lower())
    check("sign-in through the proxy succeeds", res.get("login_status") == 302 and "_task=mail" in res.get("location", ""), res.get("location", "")[:40])
    access = read_log(web_logs / "access.log")
    logins = read_log(web_logs / "userlogins.log")
    check("access.log shows the forwarded client address first and the proxy last",
          bool(re.search(r"^%s .*\"bwtest-proxied-1\" %s$" % (re.escape(FORWARDED_CLIENT), re.escape(args.proxy_ip)), access, re.M)))
    check("userlogins.log records the forwarded client address",
          bool(re.search(r"Successful login for %s \(ID: \d+\) from %s \(X-Forwarded-For: %s\)" % (
              re.escape(bob["email"]), re.escape(args.proxy_ip), re.escape(FORWARDED_CLIENT)), logins)))
    spoof = next((l for l in access.splitlines() if "probe=" + run_id in l), "")
    check("a forged X-Forwarded-For from anyone else is ignored", spoof != "" and not spoof.startswith("198.51.100.9"), spoof[:40])

    # ------------------------------------------------------------ 8. logs and hardening that is deliberately absent
    section("log files on the host side")
    log = read_log(mail_log)
    check("mail.log has Postfix and Dovecot lines", "postfix/smtpd" in log and "dovecot: imap-login: Login:" in log,
          "%d lines" % len(log.splitlines()))
    check("mail.log records failed logins with the client address",
          bool(re.search(r"dovecot: auth: passwd-file\(%s,[0-9.]+.*\): Password mismatch" % re.escape(bob["email"]), log)))
    check("mail.log records SMTP logins (sasl_username)", "sasl_username=%s" % alice["email"] in log)
    for name, needle in (("access.log", "POST /?_task=login"), ("userlogins.log", "Failed login for"),
                         ("errors.log", "IMAP Error: Login failed"), ("sendmail.log", bob["email"])):
        text = read_log(web_logs / name)
        check("webmail %s is written" % name, needle in text, "%d lines" % len(text.splitlines()))

    section("configuration")
    rc, out, _ = docker_exec(args.mail_container, "postconf", "-h", "mynetworks", "smtpd_sasl_auth_enable",
                             "smtpd_tls_auth_only", "disable_vrfy_command", "default_transport", "relay_transport")
    values = out.strip().splitlines()
    check("Postfix: internal networks trusted, logins without TLS, VRFY on, nothing leaves",
          len(values) == 6 and "10.10.0.0/16" in values[0] and values[1:4] == ["yes", "no", "no"]
          and values[4].startswith("discard:") and values[5].startswith("discard:"), " | ".join(values))
    rc, out, _ = docker_exec(args.mail_container, "doveconf", "-h", "disable_plaintext_auth", "ssl", "auth_default_realm")
    check("Dovecot: plaintext logins allowed, TLS optional", out.split() == ["no", "yes", domain], " ".join(out.split()))
    rc, out, _ = docker_exec(args.mail_container, "ps", "-eo", "comm")
    running = set(out.split())
    unwanted = sorted(p for p in running if re.match(r"clamd|freshclam|amavis|fail2ban|spamd|spamass|rspamd|opendkim|opendmarc|postgrey", p))
    check("ClamAV, Amavis, SpamAssassin and Fail2ban are not running", not unwanted and "master" in running and "dovecot" in running,
          ", ".join(unwanted))
    if args.etc:
        leaked = []
        for path in pathlib.Path(args.etc).rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                if any(p.encode() in data for p in (alice["password"], bob["password"], postmaster_pw)):
                    leaked.append(path.name)
        check("no clear-text mailbox password in the configuration directory", not leaked, ", ".join(leaked))
    return finish()


def finish():
    failed = [n for n, ok in results if not ok]
    print("\n%d checks, %d failed" % (len(results), len(failed)))
    for n in failed:
        print("  FAILED: " + n)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
