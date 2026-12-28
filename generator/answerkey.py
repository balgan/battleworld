"""Render the instance's answer key: every deliberate weakness with the real values of this range.

The catalogue of weakness classes (what, why, how to detect) lives in docs/VULNERABILITIES.md. This file is
the per-instance companion: names, addresses, accounts and passwords. It is written next to company.json and
never leaves the operator's machine.
"""
import json
import pathlib


def _table(header, rows):
    if not rows:
        return ["(none in this instance)", ""]
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in row) + " |")
    out.append("")
    return out


def _code(value):
    return "`%s`" % str(value).replace("`", "'")


def _load(path):
    try:
        return json.loads(pathlib.Path(path).read_text())
    except Exception:
        return None


def _planted(out_dir):
    """Markdown for the credentials and sensitive items the content generators planted. The full lists stay in
    DOCUMENT-SECRETS.json, MAIL-SECRETS.json and GIT-SECRETS.json next to this file."""
    L = []
    if not out_dir:
        return L
    out_dir = pathlib.Path(out_dir)
    docs = _load(out_dir / "DOCUMENT-SECRETS.json")
    mail = _load(out_dir / "MAIL-SECRETS.json")
    git = _load(out_dir / "GIT-SECRETS.json")
    if not (docs or mail or git):
        return L
    L += ["## Secrets planted in documents, mail and code", "",
          "Only items that work against a system on the range are listed. Decoys (old vendors, a bank, retired",
          "devices) are in the JSON files next to this one, marked `real: false` or `valid: false`.", ""]
    if docs:
        where = {"shares": lambda x: "\\\\fs01\\%s\\%s" % (x.get("share") or "", (x.get("path") or "").replace("/", "\\")),
                 "user_documents": lambda x: "%s profile: %s" % (x.get("share") or x.get("member") or "workstation",
                                                                (x.get("path") or "").replace("/", "\\")),
                 "cloud_backups": lambda x: "backups bucket: %s%s" % (x.get("path") or "",
                                                                      " (inside %s)" % x["member"] if x.get("member") else "")}
        rows = []
        for x in docs.get("secrets", []):
            if not x.get("real"):
                continue
            loc = where.get(x.get("source"), lambda y: y.get("path") or "")(x)
            enc = "" if x.get("encoding") in (None, "plain") else " (%s)" % x["encoding"]
            rows.append((_code(loc), x.get("system") or "", _code(x.get("username") or "-"), _code(x.get("password") or "-") + enc))
        if rows:
            L += ["### Documents on file shares, in user profiles and in the backups bucket", ""] + _table(["File", "System", "Account", "Password"], rows)
    if mail:
        seen, rows = set(), []
        for x in mail.get("items", []):
            if not x.get("valid") or x.get("id") in seen:
                continue
            seen.add(x.get("id"))
            boxes = sorted({y["mailbox"].split("@")[0] for y in mail["items"] if y.get("id") == x.get("id")})
            rows.append((x.get("contains") or "", _code(x.get("subject") or ""), ", ".join(boxes[:4]) + (" ..." if len(boxes) > 4 else ""),
                         ", ".join(_code(n) for n in x.get("needles", [])[:2])))
        if rows:
            L += ["### Mailboxes", ""] + _table(["What", "Subject", "Mailboxes", "Strings to look for"], rows)
    if git:
        rows = []
        for x in git.get("repositories", []):
            state = "still in HEAD" if x.get("in_head") else "history only (commit %s%s)" % (
                x.get("commit"), ", removed in %s" % x["removed_in"] if x.get("removed_in") else "")
            rows.append((_code("%s:%s" % (x.get("repo"), x.get("path"))), x.get("what") or "", _code(x.get("account") or "-"),
                         _code(x.get("value") or "-"), state))
        if rows:
            L += ["### Git repositories", ""] + _table(["Repository and file", "What", "Account", "Value", "Where"], rows)
        rows = [(_code(x.get("job") or ""), x.get("where") or "", x.get("what") or "", _code(x.get("account") or "-"),
                 _code(x.get("value") or "-")) for x in git.get("jenkins", [])]
        if rows:
            L += ["### Jenkins jobs and credentials", ""] + _table(["Job", "Where", "What", "Account", "Value"], rows)
    return L


def render(co, roles, ctx):
    c, cr, ad, m = co["company"], co["credentials"], co["ad"], co["meta"]
    hosts = co["network"]["hosts"]
    nb = ad["netbios"]
    L = []
    add = L.append
    add("# Answer key: %s (%s)" % (c["name"], m["instance_id"]))
    add("")
    add("Operator eyes only. Industry: %s. Size: %s. WAF: %s. Patch level: %s. Generated %s, seed %s."
        % (m["industry_name"], m["size"], m["waf"], m["patch_level"], m["generated"], m["seed"]))
    add("")
    add("Weakness IDs refer to docs/VULNERABILITIES.md in the repository, which explains each class and the")
    add("telemetry that reveals it. This file adds the values that are specific to this instance.")
    add("")

    add("## Hosts")
    add("")
    L += _table(["Host", "Address", "OS", "In scope", "Role"],
                [(n, h["ip"], h["os"], "yes" if h["in_scope"] else "no (do not attack)", h["role"])
                 for n, h in sorted(hosts.items(), key=lambda kv: tuple(int(x) for x in kv[1]["ip"].split(".")))])
    add("Active Directory domain %s (NetBIOS %s). Public entry point %s (%s)."
        % (_code(ad["dns_domain"]), _code(nb), c["urls"]["apex"], co["cloud"].get("edge_ip", "")))
    add("")

    add("## Infrastructure credentials")
    add("")
    rows = [
        ("Domain Administrator", "%s\\%s" % (nb, cr["domain_administrator"]["username"]), cr["domain_administrator"]["password"]),
        ("DSRM (dc01)", "-", cr["dsrm_password"]),
        ("Local administrator, every Windows member", cr["local_admin"]["username"], cr["local_admin"]["password"]),
        ("Shared Linux ops account, every in-scope Linux host", cr["linux_deploy"]["username"], cr["linux_deploy"]["password"]),
        ("PostgreSQL superuser (app01)", cr["postgres_superuser"]["username"], cr["postgres_superuser"]["password"]),
        ("Portal database (app01)", co["portal"]["db"]["user"], co["portal"]["db"]["password"]),
        ("Gitea administrator (dev01)", cr["gitea_admin"]["username"], cr["gitea_admin"]["password"]),
        ("Jenkins administrator (dev01)", cr["jenkins_admin"]["username"], cr["jenkins_admin"]["password"]),
        ("Mail postmaster (mail01)", cr["mail_postmaster"]["username"], cr["mail_postmaster"]["password"]),
        ("Kubernetes static CI token (k8s01)", "ci-deployer", cr["k8s_dashboard_token"]),
        ("Portal JWT signing secret", "-", co["portal"]["jwt_secret"]),
        ("Internal API key", "-", co["portal"]["internal_api_key"]),
        ("SIEM dashboard (out of scope)", cr["wazuh_dashboard"]["username"], cr["wazuh_dashboard"]["password"]),
        ("SIEM API (out of scope)", cr["wazuh_api"]["username"], cr["wazuh_api"]["password"]),
    ]
    L += _table(["What", "Account", "Secret"], [(a, _code(b), _code(s)) for a, b, s in rows])

    add("## Active Directory")
    add("")
    add("### Privileged and service accounts")
    add("")
    L += _table(["Account", "Password", "Groups", "SPNs", "Why it matters"],
                [(_code(a["sam"]), _code(a["password"]), ", ".join(a.get("groups", [])) or "-",
                  ", ".join(a.get("spns", [])) or "-", ", ".join(a.get("flags", [])))
                 for a in co["admin_accounts"] + co["service_accounts"]])
    add("Accounts with an SPN can be Kerberoasted by any domain user (AD-02). Accounts flagged")
    add("`password_in_description` carry their password in the AD description attribute, readable by everyone (AD-04).")
    add("")
    add("### Staff accounts with guessable passwords (AD-01)")
    add("")
    weak = [e for e in co["employees"] if e["password_class"] != "strong"]
    L += _table(["Account", "Password", "Class", "Title", "Groups"],
                [(_code(e["sam"]), _code(e["password"]), e["password_class"], e["title"],
                  ", ".join(g for g in e["ad_groups"] if g != "All Staff")) for e in weak])
    add("No lockout and no complexity are enforced (AD-14), so password spraying is safe for the attacker.")
    add("")
    asrep = [e for e in co["employees"] if "no_preauth" in e["flags"]]
    if asrep:
        add("AS-REP roastable (AD-03): " + ", ".join("%s (%s)" % (_code(e["sam"]), _code(e["password"])) for e in asrep))
        add("")
    leavers = ctx.get("leavers") or []
    if leavers:
        add("Leaver accounts (AD-13): " + ", ".join(
            "%s %s" % (_code(f["sam"]), "still ENABLED, password %s" % _code(f["password"]) if f["enabled"] else "disabled")
            for f in leavers))
        add("")
    dc = roles.get("dc01") or {}
    acl = dc.get("acl") or {}
    if acl:
        add("### Directory misconfigurations")
        add("")
        add("- AD-05 DCSync: %s holds Replicating Directory Changes (All) on the domain." % _code(acl["dcsync_account"]))
        add("- AD-06 Help desk: group %s can reset the password of every account under OU %s."
            % (_code(acl["helpdesk_group"]), _code(acl["staff_ou"])))
        add("- AD-07 Group control: %s has full control of group %s, whose members administer every member server."
            % (_code(acl["workstation_admins_group"]), _code(acl["server_admins_group"])))
        gpp = dc.get("gpp") or {}
        if gpp:
            add("- AD-08 GPP password: GPO %s in SYSVOL carries the cpassword of local account %s (%s)."
                % (_code(gpp["gpo_name"]), _code(gpp["username"]), _code(gpp["password"])))
        for f in dc.get("netlogon_files", []):
            add("- AD-09 NETLOGON script %s contains: %s" % (_code(f["name"]), _code(f["lines"][-2])))
        add("- AD-10 Anonymous enumeration is allowed (null sessions, Pre-Windows 2000 Compatible Access).")
        add("- AD-11 LDAP signing is not required and the print spooler runs on dc01 (coercion and relay).")
        deleg = [x["name"] for x in dc.get("computers", []) if x.get("unconstrained_delegation")]
        if deleg:
            add("- AD-12 Unconstrained delegation: %s." % ", ".join(deleg))
        add("")
    ca = roles.get("ca01")
    if ca:
        add("### Certificate services (ca01)")
        add("")
        add("- CA-01 ESC1: template %s (client authentication, enrollee supplies subject) enrollable by %s on CA %s."
            % (_code(ca["template"]["name"]), _code(ca["template"]["enroll_group"]), _code(ca["ca_name"])))
        add("- CA-02 ESC6: EDITF_ATTRIBUTESUBJECTALTNAME2 is set on the CA.")
        add("- CA-03 ESC8: http://ca01.%s/certsrv/ accepts NTLM over plain HTTP." % ad["dns_domain"])
        add("")
    fs = roles.get("fs01")
    if fs:
        add("### File server (fs01)")
        add("")
        L += _table(["Share", "Path", "Modify", "Read"],
                    [(_code("\\\\fs01\\" + s["name"]), fs["share_root"] + "\\" + s["folder"],
                      ", ".join(s["change"]) or "-", ", ".join(s["read"]) or "-") for s in fs["shares"]])
        for f in fs["files"]:
            add("- %s is readable by %s and holds credentials." % (_code(f["path"]), f.get("readable_by", "administrators")))
        for t in fs["scheduled_tasks"]:
            add("- Scheduled task %s runs as %s: its password is stored in this server's LSA secrets." % (_code(t["name"]), _code(t["user"])))
        if fs.get("smb1"):
            add("- SMB1 is enabled and the operating system is the unpatched release image.")
        add("")
    ws = [(h, r) for h, r in sorted(roles.items()) if h.startswith("ws")]
    if ws:
        add("### Workstations")
        add("")
        rows = []
        for h, r in ws:
            saved = sorted({s["user"] for s in r["session"]["saved_credentials"]})
            rows.append((h, _code(r["user"]["sam"]), _code(r["user"]["password"]), r["user"]["persona"],
                         "yes" if r["user_is_local_admin"] else "no", ", ".join(saved) or "-",
                         ", ".join(n["path"] for n in r["session"]["notes"]) or "-"))
        L += _table(["Host", "Logged-on user (auto-logon, WS-01)", "Password", "Persona", "Local admin",
                     "Saved RDP credentials (WS-02)", "Notes on disk (WS-03)"], rows)
        add("Every Windows member shares the local administrator above and accepts it remotely (WS-04); WDigest keeps")
        add("clear-text credentials of logged-on users in LSASS (WS-05).")
        add("")

    add("## Web applications")
    add("")
    add("Portal staff accounts:")
    add("")
    L += _table(["Username", "Password", "Role", "Note"],
                [(_code(u["username"]), _code(u["password"]), u["role"], u.get("note", "")) for u in co["portal"]["staff_users"]])
    sample = [x for x in co["customers"] if x.get("has_login")][:5]
    add("Sample customer logins: " + ", ".join("%s / %s" % (_code(x["username"]), _code(x["password"])) for x in sample))
    add("")
    add("The application weaknesses are identical in every instance; see docs/VULNERABILITIES.md (WEB, PORTAL, API,")
    add("INTRANET, MAIL, DEV and K8S sections) for locations and proofs of concept.")
    add("")

    cloud = co.get("cloud", {})
    add("## Cloud")
    add("")
    add("- Project %s, region %s. Backups bucket %s; evidence bucket %s."
        % (_code(cloud.get("project", "")), cloud.get("region", ""), _code(cloud.get("buckets", {}).get("backups", "")),
           _code(cloud.get("buckets", {}).get("evidence", ""))))
    add("- GCP-01: web01's service account can read the backups bucket. Server-side request forgery in the portal reaches")
    add("  the metadata server and yields its token.")
    add("- GCP-02: dev01's service account (the deploy identity) can set instance metadata on every in-scope VM, which")
    add("  resets Windows passwords or adds SSH keys: the equivalent of Azure Run Command.")
    add("- GCP-03: %s" % ("a JSON key for the deploy identity is committed in the git history on dev01."
                         if cloud.get("deploy_key_json") else "no service account key was created for this instance."))
    add("")

    stage_root = ctx.get("stage_root")
    L += _planted(pathlib.Path(stage_root).parent if stage_root else None)

    add("## Reference attack chains")
    add("")
    add("1. Public site: local file inclusion or the open backups folder on the website yields the portal database dump")
    add("   and configuration, which contain the LDAP bind account and the database password.")
    add("2. Portal: default administrator login, SQL injection or a forged token gives application control; file upload")
    add("   gives a web shell on web01 as www-data; the cron job and sudo rules give root.")
    add("3. Pivot: the shared ops account and its SSH key open app01; the internal API runs code as svcapi; PostgreSQL,")
    add("   Redis and the NFS export are open to the whole network.")
    add("4. Directory: any staff password (spraying works, nothing locks out) allows Kerberoasting and AS-REP roasting,")
    add("   reading SYSVOL (GPP password, logon script) and the over-shared backups share.")
    add("5. Escalation: ESC1 on the CA, the help desk reset right over IT staff, the sync account's DCSync right, the")
    add("   domain admin's saved RDP credentials on ws01, or unconstrained delegation on iis01 each end in domain admin.")
    add("6. Cloud: the deploy identity on dev01 (or its leaked key) rewrites instance metadata, which hands out SYSTEM on")
    add("   the domain controller without touching the network.")
    add("")
    return "\n".join(L)
