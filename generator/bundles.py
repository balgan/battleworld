"""Assemble one provisioning bundle per host, and the Terraform variables, for a Battleworld instance.

    build_bundles(co, builder, out, sql, doc_files, opts) -> dict

Layout written under ``out``:

    bundles/<host>.tar.gz | .zip   what each VM downloads at first boot (provision bucket)
    cloud/backups/...              objects seeded into the instance's "backups" bucket
    terraform.tfvars.json          host plan and names for the Terraform module
    ANSWER-KEY.md                  every deliberate weakness with this instance's real values
    stage/<host>/                  the unpacked bundles (kept only with opts["keep_stage"])

Bundles carry credentials. The hosts delete them after provisioning and start.sh removes them from the bucket.
"""
import datetime as dt
import gzip
import json
import os
import pathlib
import random
import re
import shlex
import shutil
import tarfile
import zipfile

from . import pools
from .company import SUBNETS, public_view

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROVISION = ROOT / "provision"
APPS = ROOT / "apps"

WAZUH_VERSION = "4.14.12"
TOP_OU = "Battleworld"
READY_RECORD = "files"
SMTP_PASSWORD = "Mailer#2023"
SKIP = {"tests", "__pycache__", ".DS_Store", "VULNERABILITIES.md", "DEPLOY.md", "README.md", ".pytest_cache"}

# Logical operating system per host. start.sh resolves each key to a concrete image for the chosen patch level.
HOST_OS = {
    "edge01": "ubuntu-2404", "siem01": "ubuntu-2404", "sensor01": "ubuntu-2404",
    "web01": "ubuntu-2004", "app01": "ubuntu-2004",
    "mail01": "ubuntu-2204", "dev01": "ubuntu-2204", "k8s01": "ubuntu-2204",
    "dc01": "windows-2019", "ca01": "windows-2019", "iis01": "windows-2019", "fs01": "windows-2016",
}
WORKSTATION_OS = "windows-2022"
# Used when no image map is passed (local builds and tests): the oldest public images that still exist.
DEFAULT_IMAGES = {
    "ubuntu-2004": "projects/ubuntu-os-cloud/global/images/ubuntu-2004-focal-v20200423",
    "ubuntu-2204": "projects/ubuntu-os-cloud/global/images/ubuntu-2204-jammy-v20220420",
    "ubuntu-2404": "projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-amd64",
    "windows-2016": "projects/windows-cloud/global/images/windows-server-2016-dc-v20161012",
    "windows-2019": "projects/windows-cloud/global/images/windows-server-2019-dc-v20190108",
    "windows-2022": "projects/windows-cloud/global/images/windows-server-2022-dc-v20220215",
}
# (machine type, boot disk GB, disk type). Windows needs N2 and SSD for acceptable provisioning times; Linux
# stays on shared-core E2 and standard disks, which keeps a full range inside default project quotas.
MACHINES = {
    "siem01": ("n2-standard-4", 120, "pd-balanced"), "sensor01": ("e2-standard-2", 100, "pd-standard"),
    "dev01": ("e2-standard-2", 60, "pd-standard"), "k8s01": ("e2-standard-2", 60, "pd-standard"),
    "mail01": ("e2-medium", 40, "pd-standard"), "edge01": ("e2-medium", 30, "pd-standard"),
    "web01": ("e2-medium", 30, "pd-standard"), "app01": ("e2-medium", 40, "pd-standard"),
}
WINDOWS_MACHINE = ("n2-standard-2", 50, "pd-balanced")
# When the region's SSD quota is short, these move to standard disks first (slower first boot, same range).
SSD_DEMOTION_ORDER = ["ws07", "ws06", "ws05", "ws04", "ws03", "ws02", "ws01", "iis01", "ca01", "fs01", "siem01", "dc01"]
WINDOWS_TZ = {
    "CA": "Pacific Standard Time", "WA": "Pacific Standard Time", "OR": "Pacific Standard Time",
    "NV": "Pacific Standard Time", "AZ": "US Mountain Standard Time", "CO": "Mountain Standard Time",
    "UT": "Mountain Standard Time", "NM": "Mountain Standard Time", "ID": "Mountain Standard Time",
    "MT": "Mountain Standard Time", "WY": "Mountain Standard Time", "TX": "Central Standard Time",
    "IL": "Central Standard Time", "MN": "Central Standard Time", "WI": "Central Standard Time",
    "MO": "Central Standard Time", "IA": "Central Standard Time", "KS": "Central Standard Time",
    "NE": "Central Standard Time", "OK": "Central Standard Time", "TN": "Central Standard Time",
    "AL": "Central Standard Time", "LA": "Central Standard Time", "AR": "Central Standard Time",
    "MS": "Central Standard Time", "ND": "Central Standard Time", "SD": "Central Standard Time",
}


# ============================================================================ small helpers
def _write(path, text, mode=None):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mode is not None:
        os.chmod(path, mode)


def _write_json(path, obj):
    # ASCII-only output: Windows PowerShell 5.1 and PHP both read it without encoding surprises.
    _write(path, json.dumps(obj, indent=1, ensure_ascii=True))


def _copy_tree(src, dst):
    src, dst = pathlib.Path(src), pathlib.Path(dst)
    if not src.exists():
        return False
    shutil.copytree(src, dst, dirs_exist_ok=True, symlinks=True,
                    ignore=lambda d, names: [n for n in names if n in SKIP])
    return True


def _env(values):
    return "".join("%s=%s\n" % (k, shlex.quote(str(v))) for k, v in values.items())


def _tar(src, dest):
    with tarfile.open(dest, "w:gz", compresslevel=6) as tar:
        for path in sorted(pathlib.Path(src).rglob("*")):
            tar.add(path, arcname=str(path.relative_to(src)), recursive=False)


def _zip(src, dest):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(pathlib.Path(src).rglob("*")):
            if path.is_file():
                # Zip cannot represent dates before 1980.
                if path.stat().st_mtime < 315619200:
                    os.utime(path, (315619200, 315619200))
                zf.write(path, arcname=path.relative_to(src).as_posix())


def _ou_name(name):
    return re.sub(r"\s+", " ", re.sub(r'[,+"\\<>;=#/]', " ", name)).strip()


def _group_sam(name):
    return re.sub(r'["/\\\[\]:;|=,+*?<>]', "", name)[:64]


def _hosts(co):
    return co["network"]["hosts"]


def _ip(co, host, default=""):
    return _hosts(co).get(host, {}).get("ip", default)


def _windows_role(host):
    return "workstation" if host.startswith("ws") else host


def _service(co, flag=None, sam=None):
    for sa in co["service_accounts"]:
        if (sam and sa["sam"] == sam) or (flag and flag in sa["flags"]):
            return sa
    return None


def _dept_share(co):
    return {d["name"]: d.get("share") or _ou_name(d["name"]).replace(" ", "") for d in co["profile"]["departments"]}


# ============================================================================ host plan (Terraform)
def machine_for(host, os_name):
    return MACHINES.get(host, WINDOWS_MACHINE if os_name == "windows" else ("e2-medium", 30, "pd-standard"))


def host_plan(hosts, images=None, ssd_budget_gb=None):
    """Terraform host map. ``hosts`` is co["network"]["hosts"] (or any {name: {ip, subnet, os, in_scope, role}})."""
    images = dict(DEFAULT_IMAGES, **(images or {}))
    plan = {}
    for host, h in hosts.items():
        machine, disk, disk_type = machine_for(host, h["os"])
        plan[host] = {
            "ip": h["ip"], "subnet": h["subnet"], "os": h["os"], "machine_type": machine,
            "image": images[HOST_OS.get(host, WORKSTATION_OS)], "disk_gb": disk, "disk_type": disk_type,
            "in_scope": bool(h["in_scope"]), "role": h["role"],
        }
    if ssd_budget_gb is not None:
        for host in SSD_DEMOTION_ORDER:
            if sum(p["disk_gb"] for p in plan.values() if p["disk_type"] != "pd-standard") <= ssd_budget_gb:
                break
            if host in plan:
                plan[host]["disk_type"] = "pd-standard"
    return plan


def tfvars(co, out, images=None, ssd_budget_gb=None):
    hosts = _hosts(co)
    names = ["www", "portal"]
    if "mail01" in hosts:
        names.append("mail")
    if "dev01" in hosts:
        names.append("git")
    return {
        "instance_id": co["meta"]["instance_id"], "industry": co["meta"]["industry"],
        "fqdn": co["company"]["domain"], "public_hostnames": names, "ad_domain": co["ad"]["dns_domain"],
        "hosts": host_plan(hosts, images, ssd_budget_gb), "bundle_dir": str(pathlib.Path(out).resolve()),
    }


# ============================================================================ Linux configuration
def linux_host_env(co, host):
    h = _hosts(co)[host]
    cloud = co["cloud"]
    return {
        "BW_INSTANCE_ID": co["meta"]["instance_id"], "BW_HOST": host, "BW_HOST_IP": h["ip"],
        "BW_DOMAIN": co["company"]["domain"], "BW_AD_DOMAIN": co["ad"]["dns_domain"],
        "BW_AD_BASE_DN": co["ad"]["base_dn"], "BW_NETBIOS": co["ad"]["netbios"],
        "BW_COMPANY_NAME": co["company"]["name"], "BW_INDUSTRY": co["meta"]["industry"],
        "BW_IN_SCOPE": 1 if h["in_scope"] else 0,
        "BW_KEEP_UNPATCHED": 1 if (h["in_scope"] and co["meta"]["patch_level"] != "latest") else 0,
        "BW_SIEM_IP": _ip(co, "siem01"), "BW_EDGE_IP": _ip(co, "edge01"), "BW_DC_IP": _ip(co, "dc01"),
        "BW_WAZUH_VERSION": WAZUH_VERSION, "BW_PCAP": 0, "BW_WAF": co["meta"]["waf"], "BW_TLS": cloud.get("tls", "selfsigned"),
        "BW_EVIDENCE_BUCKET": cloud["buckets"].get("evidence", ""), "BW_PROJECT": cloud.get("project", ""),
        "BW_REGION": cloud.get("region", ""), "BW_ZONE": cloud.get("zone", ""),
        "BW_DEPLOY_USER": co["credentials"]["linux_deploy"]["username"],
    }


def linux_role_env(co, host):
    cr = co["credentials"]
    portal = co["portal"]
    env = {}
    if _hosts(co)[host]["in_scope"]:
        env["BW_DEPLOY_PASS"] = cr["linux_deploy"]["password"]
    db = {"PORTAL_DB_HOST": portal["db"]["host"], "PORTAL_DB_NAME": portal["db"]["name"],
          "PORTAL_DB_USER": portal["db"]["user"], "PORTAL_DB_PASS": portal["db"]["password"],
          "PG_SUPER_PASS": cr["postgres_superuser"]["password"]}
    ldap = {"LDAP_HOST": portal["ldap"]["host"], "LDAP_BIND_USER": portal["ldap"]["bind_user"],
            "LDAP_BIND_PASS": portal["ldap"]["bind_password"]}
    if host == "edge01":
        env.update(EDGE_WEB_IP=_ip(co, "web01"), EDGE_MAIL_IP=_ip(co, "mail01"), EDGE_GIT_IP=_ip(co, "dev01"),
                   EDGE_CRS_PARANOIA=1, EDGE_SIM_CIDR=SUBNETS["soc"])
    elif host == "web01":
        env.update(db)
        env.update(ldap)
        env["BW_BACKUPS_BUCKET"] = co["cloud"]["buckets"].get("backups", "")
    elif host == "app01":
        env.update(db)
        env.update(ldap)
        env["SMTP_PASS"] = SMTP_PASSWORD
    elif host == "k8s01":
        k = k8s_plan(co)
        env.update(K8S_NAMESPACES=" ".join(k["namespaces"]), K8S_NS_DATA=k["data_ns"],
                   K8S_SIGNING_SECRET=k["signing_secret"], K8S_SIGNING_CN=k["signing_cn"],
                   K8S_STATIC_TOKEN=cr["k8s_dashboard_token"])
    elif host == "mail01":
        env["MAIL_POSTMASTER_PASSWORD"] = cr["mail_postmaster"]["password"]
    elif host == "dev01":
        env.update(GITEA_ADMIN_USER=cr["gitea_admin"]["username"], GITEA_ADMIN_PASSWORD=cr["gitea_admin"]["password"],
                   JENKINS_ADMIN_USER=cr["jenkins_admin"]["username"],
                   JENKINS_ADMIN_PASSWORD=cr["jenkins_admin"]["password"])
    elif host == "siem01":
        env.update(WAZUH_DASHBOARD_PASSWORD=cr["wazuh_dashboard"]["password"],
                   WAZUH_API_PASSWORD=cr["wazuh_api"]["password"])
    return env


def etc_hosts(co):
    ad = co["ad"]["dns_domain"]
    return "".join("%s %s.%s %s\n" % (h["ip"], name, ad, name) for name, h in sorted(_hosts(co).items()))


def portal_config_php(co):
    p = co["portal"]
    dom = co["company"]["domain"]

    def q(v):
        return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"
    rows = [
        ("// Database (PostgreSQL)", None),
        ("DB_HOST", q(p["db"]["host"])), ("DB_PORT", str(p["db"]["port"])), ("DB_NAME", q(p["db"]["name"])),
        ("DB_USER", q(p["db"]["user"])), ("DB_PASS", q(p["db"]["password"])),
        ("// Token signing and application secret", None),
        ("JWT_SECRET", q(p["jwt_secret"])), ("APP_SECRET", q(p["app_secret"])),
        ("// Back-office integration API", None),
        ("INTERNAL_API_URL", q(p["internal_api"])), ("INTERNAL_API_KEY", q(p["internal_api_key"])),
        ("// Directory (staff single sign-on lookups)", None),
        ("LDAP_HOST", q(p["ldap"]["host"])), ("LDAP_BIND_USER", q(p["ldap"]["bind_user"])),
        ("LDAP_BIND_PASS", q(p["ldap"]["bind_password"])),
        ("// Outbound mail", None),
        ("SMTP_HOST", q(_ip(co, "mail01", "127.0.0.1"))), ("SMTP_USER", q("portal-noreply@" + dom)),
        ("SMTP_PASS", q(SMTP_PASSWORD)),
        ("// Nightly export target", None),
        ("BACKUP_BUCKET", q(co["cloud"]["buckets"].get("backups", ""))),
        ("// Paths", None),
        ("UPLOAD_DIR", q("/var/www/portal/public/uploads")), ("SITE_JSON", q("/etc/battleworld/site.json")),
        ("// Verbose errors and the SQL trace panel (?debug=1). TODO turn off after go-live", None),
        ("APP_DEBUG", "true"),
    ]
    lines = ["<?php", "/**", " * Portal configuration (%s)." % co["company"]["name"],
             " * Managed by IT. Local edits are overwritten on the next deployment.", " */", ""]
    for key, value in rows:
        lines.append(key if value is None else "define('%s', %s);" % (key, value))
    return "\n".join(lines) + "\n"


def internal_api_json(co):
    p = co["portal"]
    return {
        "db": {"host": "127.0.0.1", "port": p["db"]["port"], "name": p["db"]["name"], "user": p["db"]["user"],
               "password": p["db"]["password"]},
        "redis": {"host": "127.0.0.1", "port": p["redis"]["port"]},
        "ldap": {"host": p["ldap"]["host"], "bind_user": p["ldap"]["bind_user"],
                 "bind_password": p["ldap"]["bind_password"], "base_dn": co["ad"]["base_dn"]},
        "api_key": p["internal_api_key"], "jwt_secret": p["jwt_secret"],
        "site_json": "/etc/battleworld/site.json", "data_dir": "/var/lib/internal-api",
        "reports_dir": "/var/lib/internal-api/reports",
    }


# ============================================================================ Kubernetes
def k8s_plan(co):
    k = co["profile"]["internal"]["k8s"]
    short = re.sub(r"[^a-z0-9]+", "-", k["cluster"].lower()).strip("-")
    return {"cluster": k["cluster"], "namespaces": list(k["namespaces"]), "workloads": list(k["workloads"]),
            "data_ns": k["namespaces"][-1], "signing_secret": "%s-signing-key" % short,
            "signing_cn": "%s Document Signing" % co["company"]["name"]}


def k8s_manifests(co):
    """Workloads and the cluster's deliberate weaknesses, as JSON (kubectl applies .json like .yaml)."""
    k = k8s_plan(co)
    ns_api, ns_jobs, ns_data = k["namespaces"][0], k["namespaces"][1], k["namespaces"][2]
    w_api, w_jobs, w_docs = k["workloads"][0], k["workloads"][1], k["workloads"][2]
    p = co["portal"]
    ad = co["ad"]["dns_domain"]
    sa = _service(co, flag="password_in_k8s_secret") or co["service_accounts"][0]
    labels = lambda name: {"app": name, "managed-by": "platform-team"}  # noqa: E731

    def deployment(ns, name, containers, volumes=None, pod_extra=None, replicas=1):
        spec = {"containers": containers}
        if volumes:
            spec["volumes"] = volumes
        spec.update(pod_extra or {})
        return {"apiVersion": "apps/v1", "kind": "Deployment",
                "metadata": {"name": name, "namespace": ns, "labels": labels(name)},
                "spec": {"replicas": replicas, "selector": {"matchLabels": {"app": name}},
                         "template": {"metadata": {"labels": labels(name)}, "spec": spec}}}

    def service(ns, name, port, node_port):
        return {"apiVersion": "v1", "kind": "Service", "metadata": {"name": name, "namespace": ns},
                "spec": {"type": "NodePort", "selector": {"app": name},
                         "ports": [{"port": port, "targetPort": port, "nodePort": node_port}]}}

    def secret(ns, name, data):
        return {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name, "namespace": ns}, "type": "Opaque",
                "stringData": data}

    status_page = json.dumps({"service": w_api, "cluster": k["cluster"], "status": "ok", "version": "2.4.1",
                              "upstream": p["internal_api"]}, indent=1)
    api_conf = ("server { listen 8080; default_type application/json; "
                "location / { root /usr/share/nginx/html; index status.json; } "
                "location /healthz { return 200 'ok'; } }")
    docs_conf = ("server { listen 8080; location / { root /data; autoindex on; } "
                 "location /healthz { return 200 'ok'; } }")
    items = [
        # --- workload 1: API front, database credentials in a Secret handed to the pod as environment
        secret(ns_api, "%s-db" % w_api, {"DB_HOST": p["db"]["host"], "DB_NAME": p["db"]["name"],
                                         "DB_USER": p["db"]["user"], "DB_PASSWORD": p["db"]["password"],
                                         "INTERNAL_API_KEY": p["internal_api_key"]}),
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "%s-web" % w_api, "namespace": ns_api},
         "data": {"status.json": status_page, "default.conf": api_conf}},
        deployment(ns_api, w_api, [{
            "name": w_api, "image": "nginx:1.21.6-alpine", "ports": [{"containerPort": 8080}],
            "envFrom": [{"secretRef": {"name": "%s-db" % w_api}}],
            "volumeMounts": [{"name": "web", "mountPath": "/usr/share/nginx/html/status.json", "subPath": "status.json"},
                             {"name": "web", "mountPath": "/etc/nginx/conf.d/default.conf", "subPath": "default.conf"}],
        }], volumes=[{"name": "web", "configMap": {"name": "%s-web" % w_api}}], replicas=2),
        service(ns_api, w_api, 8080, 30080),
        # --- workload 2: batch engine that authenticates to Active Directory with a service account
        secret(ns_jobs, "%s-ad" % w_jobs, {"AD_DOMAIN": ad, "AD_USER": "%s@%s" % (sa["sam"], ad),
                                           "AD_PASSWORD": sa["password"],
                                           "LDAP_URL": "ldap://%s" % _ip(co, "dc01", "dc01")}),
        deployment(ns_jobs, w_jobs, [{
            "name": w_jobs, "image": "busybox:1.35",
            "command": ["sh", "-c", "while true; do echo \"$(date -u +%FT%TZ) " + w_jobs +
                        ": batch cycle complete, bound as $AD_USER\"; sleep 300; done"],
            "envFrom": [{"secretRef": {"name": "%s-ad" % w_jobs}}],
        }]),
        # --- workload 3: document service. Privileged, host PID namespace, the node's root filesystem mounted.
        deployment(ns_data, w_docs, [{
            "name": w_docs, "image": "nginx:1.21.6-alpine", "ports": [{"containerPort": 8080}],
            "securityContext": {"privileged": True},
            "volumeMounts": [{"name": "host", "mountPath": "/host"},
                             {"name": "signing", "mountPath": "/etc/signing", "readOnly": True},
                             {"name": "conf", "mountPath": "/etc/nginx/conf.d/default.conf", "subPath": "default.conf"},
                             {"name": "data", "mountPath": "/data"}],
        }], volumes=[{"name": "host", "hostPath": {"path": "/"}},
                     {"name": "signing", "secret": {"secretName": k["signing_secret"]}},
                     {"name": "conf", "configMap": {"name": "%s-conf" % w_docs}},
                     {"name": "data", "hostPath": {"path": "/srv/documents", "type": "DirectoryOrCreate"}}],
            pod_extra={"hostPID": True}),
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "%s-conf" % w_docs, "namespace": ns_data},
         "data": {"default.conf": docs_conf}},
        service(ns_data, w_docs, 8080, 30081),
        # --- RBAC left behind by the contractor
        {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "ClusterRoleBinding",
         "metadata": {"name": "ci-deployer-admin"},
         "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "cluster-admin"},
         "subjects": [{"kind": "ServiceAccount", "name": "default", "namespace": ns_api}]},
        {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "ClusterRoleBinding",
         "metadata": {"name": "legacy-monitoring-view"},
         "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "view"},
         "subjects": [{"apiGroup": "rbac.authorization.k8s.io", "kind": "User", "name": "system:anonymous"}]},
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "deploy-notes", "namespace": ns_api},
         "data": {"README": "Pipeline deploys with the static CI token until we move to OIDC.\n"
                            "kubectl --server https://%s:6443 --insecure-skip-tls-verify --token %s get pods -A\n"
                            % (_ip(co, "k8s01"), co["credentials"]["k8s_dashboard_token"])}},
    ]
    return {"10-workloads.json": json.dumps({"apiVersion": "v1", "kind": "List", "items": items}, indent=1)}


# ============================================================================ Windows configuration
def windows_host_json(co, host):
    h = _hosts(co)[host]
    cr = co["credentials"]
    state = co["company"]["hq"].get("state", "")
    return {
        "instance_id": co["meta"]["instance_id"], "host": host, "computer_name": host.upper(),
        "role": _windows_role(host), "ip": h["ip"], "domain": co["company"]["domain"],
        "ad_domain": co["ad"]["dns_domain"], "netbios": co["ad"]["netbios"], "base_dn": co["ad"]["base_dn"],
        "dc_ip": _ip(co, "dc01"), "siem_ip": _ip(co, "siem01"), "company_name": co["company"]["name"],
        "evidence_bucket": co["cloud"]["buckets"].get("evidence", ""), "wazuh_version": WAZUH_VERSION,
        "wazuh_group": "", "defender": co["cloud"].get("defender", "audit"),
        "keep_unpatched": co["meta"]["patch_level"] != "latest",
        "timezone": WINDOWS_TZ.get(state, "Eastern Standard Time"), "ready_record": READY_RECORD,
        "local_admin": {"username": cr["local_admin"]["username"], "password": cr["local_admin"]["password"]},
        "domain_admin": {"username": cr["domain_administrator"]["username"],
                         "password": cr["domain_administrator"]["password"]},
        "groups": {"server_admins": "Server Admins", "workstation_admins": "IT Admins"},
    }


def windows_stages(role):
    middle = {
        "dc01": [("dc-forest", "role\\10-forest.ps1"), ("dc-populate", "role\\20-populate.ps1"),
                 ("dc-weaknesses", "role\\30-weaknesses.ps1")],
        "ca01": [("join", "common\\join.ps1"), ("adcs", "role\\10-adcs.ps1")],
        "fs01": [("join", "common\\join.ps1"), ("shares", "role\\10-shares.ps1")],
        "iis01": [("join", "common\\join.ps1"), ("iis", "role\\10-iis.ps1")],
        "workstation": [("join", "common\\join.ps1"), ("workstation", "role\\10-workstation.ps1")],
    }[role]
    stages = [("base", "common\\base.ps1")] + middle + [("telemetry", "common\\telemetry.ps1"),
                                                         ("cleanup", "common\\cleanup.ps1")]
    return [{"name": n, "script": s} for n, s in stages]


def former_employees(co):
    """A few leavers: most disabled, one forgotten and still enabled with an old seasonal password."""
    rng = random.Random(co["meta"]["seed"] + 911)
    taken = {e["sam"] for e in co["employees"]}
    year = co["company"]["year"]
    depts = [d["name"] for d in co["profile"]["departments"]]
    out = []
    while len(out) < 4:
        first = rng.choice(pools.FIRST_F + pools.FIRST_M)
        last = rng.choice(pools.LAST)
        sam = (first[0] + re.sub(r"[^a-z]", "", last.lower()))[:20]
        if sam in taken:
            continue
        taken.add(sam)
        stale = len(out) == 0
        left = "%d-%02d-%02d" % (year - rng.randint(1, 2), rng.randint(1, 12), rng.randint(1, 28))
        out.append({
            "sam": sam, "first": first, "last": last, "name": "%s %s" % (first, last),
            "department": rng.choice(depts), "left": left, "enabled": stale,
            "password": "%s%d!" % (rng.choice(["Summer", "Spring", "Autumn", "Winter"]), year - 2) if stale
            else "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789") for _ in range(20)) + "!",
            "description": "Left %s. Mailbox forwarded to manager." % left if stale else
            "Disabled %s per HR offboarding ticket" % left,
        })
    return out


def dc_role(co):
    ad = co["ad"]
    domain = ad["dns_domain"]
    cr = co["credentials"]
    hosts = _hosts(co)
    company = co["company"]["name"]
    by_id = {e["id"]: e for e in co["employees"]}
    staff_ou = "%s/Staff" % TOP_OU
    ous = [TOP_OU, staff_ou]
    users = []
    for e in co["employees"]:
        ou = "%s/%s" % (staff_ou, _ou_name(e["department"]))
        if ou not in ous:
            ous.append(ou)
        mgr = by_id.get(e.get("manager_id"))
        users.append({
            "sam": e["sam"], "cn": e["name"], "name": e["name"], "first": e["first"], "last": e["last"],
            "upn": e["upn"], "email": e["email"], "title": e["title"], "department": e["department"],
            "company": company, "phone": e["phone"], "mobile": e["mobile"], "office": e["office"],
            "employee_no": e["employee_no"], "description": e["title"], "city": e["office"],
            "state": co["company"]["hq"].get("state", ""), "ou": ou, "password": e["password"], "enabled": True,
            "never_expires": False, "manager": mgr["sam"] if mgr else None, "spns": [],
            "no_preauth": "no_preauth" in e["flags"],
        })
    for name in ("Service Accounts", "Admins", "Groups", "Workstations", "Servers", "Disabled Accounts"):
        ous.append("%s/%s" % (TOP_OU, name))
    for sa in co["service_accounts"]:
        users.append({"sam": sa["sam"], "cn": sa["sam"], "name": sa["name"], "upn": "%s@%s" % (sa["sam"], domain),
                      "description": sa["description"], "ou": "%s/Service Accounts" % TOP_OU,
                      "password": sa["password"], "enabled": True, "never_expires": True, "manager": None,
                      "spns": sa.get("spns", []), "no_preauth": False, "company": company})
    for aa in co["admin_accounts"]:
        users.append({"sam": aa["sam"], "cn": aa["name"], "name": aa["name"], "upn": "%s@%s" % (aa["sam"], domain),
                      "description": aa["description"], "ou": "%s/Admins" % TOP_OU, "password": aa["password"],
                      "enabled": True, "never_expires": True, "manager": None, "spns": aa.get("spns", []),
                      "no_preauth": False, "company": company})
    leavers = former_employees(co)
    for f in leavers:
        users.append({"sam": f["sam"], "cn": f["name"], "name": f["name"], "first": f["first"], "last": f["last"],
                      "upn": "%s@%s" % (f["sam"], domain), "department": f["department"], "company": company,
                      "description": f["description"],
                      "ou": "%s/Staff/%s" % (TOP_OU, _ou_name(f["department"])) if f["enabled"]
                      else "%s/Disabled Accounts" % TOP_OU,
                      "password": f["password"], "enabled": f["enabled"], "never_expires": True, "manager": None,
                      "spns": [], "no_preauth": False})

    groups = {}
    for g in co["ad_groups"]:
        groups[g["name"]] = {"name": g["name"], "sam": _group_sam(g["name"]), "description": g["description"],
                             "ou": "%s/Groups" % TOP_OU, "builtin": False, "members": list(g["members"])}
    for acct in co["service_accounts"] + co["admin_accounts"]:
        for gname in acct.get("groups", []):
            g = groups.setdefault(gname, {"name": gname, "sam": gname, "description": "", "ou": "", "builtin": True,
                                          "members": []})
            if acct["sam"] not in g["members"]:
                g["members"].append(acct["sam"])

    computers = []
    for name, h in hosts.items():
        if h["os"] != "windows" or name == "dc01":
            continue
        computers.append({"name": name.upper(), "description": h["role"],
                          "ou": "%s/%s" % (TOP_OU, "Workstations" if name.startswith("ws") else "Servers"),
                          "unconstrained_delegation": name == "iis01"})
    dns = [{"name": name, "ip": h["ip"]} for name, h in hosts.items() if h["os"] == "linux" and h["in_scope"]]
    for alias, target in (("intranet", "iis01"), ("pki", "ca01"), ("git", "dev01"), ("jenkins", "dev01"),
                          ("webmail", "mail01"), ("smtp", "mail01"), ("db", "app01"), ("api", "app01"),
                          ("k8s", "k8s01")):
        if target in hosts:
            dns.append({"name": alias, "cname": "%s.%s." % (target, domain)})
    passwords = [u["password"] for u in users]
    scanner = _service(co, sam="svc_scanner")
    netlogon = []
    if scanner:
        netlogon.append({"name": "logon.bat", "lines": [
            "@echo off", "rem %s staff logon script - maintained by IT" % company,
            "net use P: \\\\fs01\\Public /persistent:no >nul 2>&1",
            "rem scanner drop folder (copier account, do not change the password without updating the copiers)",
            "net use T: \\\\fs01\\Scans /user:%s\\%s %s /persistent:no >nul 2>&1" % (ad["netbios"], scanner["sam"],
                                                                                 scanner["password"]),
            "exit /b 0"]})
    return {
        "dsrm_password": cr["dsrm_password"],
        "password_policy": {"min_length": max(1, min(7, min(len(p) for p in passwords)))},
        "ous": ous, "users": users, "groups": list(groups.values()), "computers": computers, "dns_records": dns,
        "ready_record": {"name": READY_RECORD, "cname": "fs01.%s." % domain},
        "acl": {"dcsync_account": (_service(co, flag="dcsync_rights") or {"sam": "svc_adsync"})["sam"],
                "staff_ou": staff_ou, "helpdesk_group": "Helpdesk", "server_admins_group": "Server Admins",
                "workstation_admins_group": "IT Admins"},
        "gpp": {"gpo_name": "Local Administrator Standard", "username": cr["local_admin"]["username"],
                "password": cr["local_admin"]["password"],
                "changed": "%d-03-09 14:22:07" % (co["company"]["year"] - 4),
                "link_ous": ["%s/Workstations" % TOP_OU, "%s/Servers" % TOP_OU]},
        "netlogon_files": netlogon,
        "_leavers": leavers,
    }


def ca_role(co):
    return {"ca_name": "%s Root CA" % co["ad"]["netbios"].title(),
            "template": {"name": "BW-VPNUser", "display_name": "%s VPN User" % co["ad"]["netbios"].title(),
                         "enroll_group": "Domain Users"}}


SHARE_RULES = {
    # folder name (lower case) -> (share name, change, read, description)
    "public": ("Public", ["All Staff"], ["Domain Users"], "Company-wide documents, templates and forms"),
    "scans": ("Scans", ["Domain Users"], [], "Copier scan-to-folder drop"),
    "backups": ("Backups$", ["svc_backup"], ["Authenticated Users"], "Nightly backup staging"),
    "it": ("IT", ["Information Technology"], ["Domain Users"], "IT department: installers, scripts, documentation"),
    "software": ("Software", ["Information Technology"], ["Domain Users"], "Software installers"),
}


def fs_role(co, shares_dir):
    """Share definitions for whatever docgen wrote into ``shares_dir`` (one top-level folder per share)."""
    nb = co["ad"]["netbios"]
    share_dept = {v.lower(): k for k, v in _dept_share(co).items()}
    shares = []
    present = sorted(p.name for p in pathlib.Path(shares_dir).iterdir() if p.is_dir()) if os.path.isdir(shares_dir) else []
    for folder in present:
        key = folder.lower().rstrip("$")
        if key in SHARE_RULES and key not in ("it",):
            name, change, read, desc = SHARE_RULES[key]
        elif key in share_dept:
            dept = share_dept[key]
            name, change, desc = folder, [dept], "%s department" % dept
            # Executives read everything; the IT share is readable by all staff (scripts with passwords inside).
            read = ["Executives"] if dept != "Information Technology" else ["Domain Users"]
            if dept in ("Human Resources", "Finance", "Executive"):
                read = []
        elif key in SHARE_RULES:
            name, change, read, desc = SHARE_RULES[key]
        else:
            name, change, read, desc = folder, ["All Staff"], ["Domain Users"], folder
        shares.append({"name": name, "folder": folder, "description": desc, "full": ["Server Admins"],
                       "change": change, "read": read})
    for required in ("Public", "Scans"):
        if required.lower() not in {s["folder"].lower() for s in shares}:
            name, change, read, desc = SHARE_RULES[required.lower()]
            shares.append({"name": name, "folder": required, "description": desc, "full": ["Server Admins"],
                           "change": change, "read": read})
    sync = _service(co, flag="dcsync_rights")
    backup = _service(co, sam="svc_backup")
    files, tasks = [], []
    if sync:
        files.append({"path": "C:\\Program Files\\DirSync\\dirsync.config.xml", "readable_by": "Domain Users", "lines": [
            '<?xml version="1.0" encoding="utf-8"?>',
            "<!-- Directory synchronisation to the hosted HR system. Runs every 30 minutes. -->",
            "<dirsync>",
            '  <source type="activedirectory" server="dc01.%s" baseDn="%s" />' % (co["ad"]["dns_domain"], co["ad"]["base_dn"]),
            '  <credentials domain="%s" username="%s" password="%s" />' % (nb, sync["sam"], sync["password"]),
            '  <schedule intervalMinutes="30" fullSyncHour="2" />',
            '  <attributes include="mail,displayName,department,title,manager,unicodePwd" />',
            "</dirsync>"]})
    if backup:
        files.append({"path": "C:\\Scripts\\backup-shares.cmd", "readable_by": "Domain Users", "lines": [
            "@echo off", "rem nightly copy of the department shares to the backup staging area",
            "net use \\\\fs01\\Backups$ /user:%s\\%s %s >nul 2>&1" % (nb, backup["sam"], backup["password"]),
            "robocopy C:\\Shares\\Finance C:\\Shares\\Backups\\shares\\Finance /MIR /R:1 /W:1 /NP /LOG+:C:\\Scripts\\backup.log",
            "robocopy C:\\Shares\\HR C:\\Shares\\Backups\\shares\\HR /MIR /R:1 /W:1 /NP /LOG+:C:\\Scripts\\backup.log",
            "exit /b 0"]})
        tasks.append({"name": "Nightly Share Backup", "user": backup["sam"], "password": backup["password"],
                      "command": "C:\\Scripts\\backup-shares.cmd", "time": "01:30",
                      "local_groups": ["Backup Operators", "Administrators"]})
    return {"share_root": "C:\\Shares", "shares": shares, "files": files, "scheduled_tasks": tasks,
            "smb1": co["meta"]["patch_level"] != "latest"}


def iis_role(co):
    web = _service(co, sam="svc_web") or {"sam": "svc_web", "password": ""}
    sql = _service(co, sam="svc_sql") or {"sam": "svc_sql", "password": ""}
    ad = co["ad"]
    return {
        "site_name": co["profile"]["internal"]["intranet_name"], "site_path": "C:\\inetpub\\intranet",
        "host_header": "intranet.%s" % ad["dns_domain"],
        "app_pool": {"name": "Intranet", "user": web["sam"], "password": web["password"]},
        "tokens": {"__SVC_WEB_USER__": "%s\\%s" % (ad["netbios"], web["sam"]),
                   "__SVC_WEB_PASSWORD__": web["password"], "__SVC_SQL_PASSWORD__": sql["password"]},
        "app_settings": {"DomainName": ad["dns_domain"], "DomainNetbios": ad["netbios"],
                         "LdapPath": "LDAP://%s" % ad["base_dn"], "FileServer": "\\\\fs01",
                         "HelpdeskEmail": co["company"]["emails"].get("helpdesk", "helpdesk@" + co["company"]["domain"])},
    }


PS_HISTORY = {
    "sysadmin": ["Get-ADUser -Filter * -Properties LastLogonDate | Sort LastLogonDate | Select -First 20",
                 "Test-NetConnection dc01 -Port 3389", "mstsc /v:dc01",
                 "Get-ADGroupMember 'Domain Admins'", "Enter-PSSession fs01",
                 "Get-ChildItem \\\\fs01\\Backups$ | Sort LastWriteTime -Descending | Select -First 5",
                 "net use \\\\fs01\\IT /user:{nb}\\{backup_sam} {backup_pw}",
                 "Invoke-Command -ComputerName fs01 -ScriptBlock {{ Get-ScheduledTask | ? State -ne Disabled }}",
                 "ssh {deploy_user}@app01", "kubectl --kubeconfig .\\k8s.conf get pods -A", "ipconfig /flushdns"],
    "helpdesk": ["Get-ADUser {some_user} -Properties LockedOut,PasswordLastSet",
                 "Set-ADAccountPassword {some_user} -Reset -NewPassword (ConvertTo-SecureString '{season_pw}' -AsPlainText -Force)",
                 "Unlock-ADAccount {some_user}", "net localgroup administrators",
                 "net use \\\\{some_ws}\\c$ /user:{local_admin} {local_admin_pw}", "gpupdate /force"],
}


def workstation_role(co, host):
    hosts = _hosts(co)
    ad = co["ad"]
    nb = ad["netbios"]
    cr = co["credentials"]
    e = next(x for x in co["employees"] if x["sam"] == hosts[host].get("user"))
    persona = e.get("persona") or "line"
    share = _dept_share(co).get(e["department"])
    drives = [{"letter": "P", "unc": "\\\\fs01\\Public"}]
    if share:
        drives.insert(0, {"letter": "S", "unc": "\\\\fs01\\%s" % share})
    saved = []
    for aa in co["admin_accounts"]:
        if aa.get("owner") == e["sam"]:
            for target in ("dc01", "fs01"):
                if target in hosts:
                    saved.append({"target": "TERMSRV/%s" % target, "user": "%s\\%s" % (nb, aa["sam"]),
                                  "password": aa["password"], "rdp_host": "%s.%s" % (target, ad["dns_domain"]),
                                  "rdp_label": target.upper()})
                    saved.append({"target": "TERMSRV/%s.%s" % (target, ad["dns_domain"]),
                                  "user": "%s\\%s" % (nb, aa["sam"]), "password": aa["password"]})
    backup = _service(co, sam="svc_backup") or {"sam": "svc_backup", "password": ""}
    others = [x for x in co["employees"] if x["sam"] != e["sam"]]
    fmt = {"nb": nb, "backup_sam": backup["sam"], "backup_pw": backup["password"],
           "deploy_user": cr["linux_deploy"]["username"], "some_user": others[len(others) // 3]["sam"],
           "some_ws": "ws02" if host != "ws02" else "ws01", "year": co["company"]["year"],
           "season_pw": _season_password(co),
           "local_admin": cr["local_admin"]["username"], "local_admin_pw": cr["local_admin"]["password"]}
    history = [line.format(**fmt) for line in PS_HISTORY.get(persona, [])]
    notes = []
    portal_user = next((u for u in co["portal"]["staff_users"] if u["username"] == e["sam"]), None)
    if persona in ("finance", "cfo", "hr", "line", "ceo"):
        lines = ["logins", "------", "windows / email: %s  %s" % (e["sam"], e["password"])]
        if portal_user:
            lines.append("%s admin (%s/staff): same as windows" % (co["profile"]["portal"]["name"],
                                                                   co["company"]["urls"]["portal"]))
        lines += ["copier scan code: 4471", "payroll site: %s / see sticky note" % e["email"]]
        notes.append({"path": "Desktop\\logins.txt", "lines": lines})
    if persona == "helpdesk":
        notes.append({"path": "Desktop\\helpdesk-cheatsheet.txt", "lines": [
            "New starter / reset default password: %s  (season + year + !, user must change, most don't)" % _season_password(co),
            "Local admin on all PCs and servers: %s / %s" % (cr["local_admin"]["username"], cr["local_admin"]["password"]),
            "Password resets: ADUC > Battleworld > Staff. We can reset anyone under Staff, including IT.",
            "Escalations: %s" % co["company"]["emails"].get("helpdesk", "")]})
    if persona == "sysadmin":
        notes.append({"path": "Documents\\todo.txt", "lines": [
            "- rotate svc_backup password (still the %d one)" % (co["company"]["year"] - 3),
            "- remove Domain Users from BW-VPNUser template enrollment?? ask security",
            "- dirsync config on fs01 has the sync account in clear text, move to gMSA",
            "- k8s: contractor left anonymous auth on, static CI token still in the configmap",
            "- patch fs01 (2016, last patched never)"]})
    urls = [co["company"]["urls"]["apex"] + "/", co["company"]["urls"]["portal"] + "/",
            co["company"]["urls"]["apex"] + "/?page=news"]
    if "iis01" in hosts:
        base = "http://intranet.%s" % ad["dns_domain"]
        urls += [base + "/", base + "/Directory.aspx", base + "/Documents.aspx", base + "/Helpdesk.aspx"]
    return {
        "user": {"sam": e["sam"], "password": e["password"], "name": e["name"], "persona": persona},
        "user_is_local_admin": persona in ("sysadmin", "helpdesk", "ceo"),
        "session": {"drives": drives, "saved_credentials": saved, "ps_history": history, "notes": notes,
                    "urls": urls, "shares": [d["unc"] for d in drives], "interval": [240, 900]},
    }


# ============================================================================ bundle assembly
def _linux_bundle(co, builder, host, stage, ctx):
    shutil.copy2(PROVISION / "linux" / "run.sh", stage / "run.sh")
    _copy_tree(PROVISION / "linux" / "common", stage / "common")
    _copy_tree(PROVISION / "roles" / host, stage / "role")
    _write(stage / "config" / "host.env", _env(linux_host_env(co, host)))
    _write(stage / "config" / "role.env", _env(linux_role_env(co, host)), 0o600)
    _write(stage / "config" / "hosts", etc_hosts(co))
    _write_json(stage / "config" / "hosts.json", {
        n: {"ip": h["ip"], "os": h["os"], "role": h["role"], "in_scope": h["in_scope"], "fqdn": h["fqdn"]}
        for n, h in _hosts(co).items()})
    content = stage / "content"
    content.mkdir(parents=True, exist_ok=True)
    site = json.dumps(public_view(co), indent=1, ensure_ascii=True)
    if host == "web01":
        _copy_tree(APPS / "website", stage / "role" / "apps" / "website")
        _copy_tree(APPS / "portal", stage / "role" / "apps" / "portal")
        _write(content / "site.json", site)
        _write(content / "portal-config.php", portal_config_php(co))
        ctx["docgen"].build_portal_uploads(co, builder, content / "portal-uploads", ctx["doc_files"])
        backups = content / "web-backups"
        backups.mkdir(parents=True, exist_ok=True)
        stamp = co["company"]["today"].replace("-", "")
        with gzip.open(backups / ("portal-db-%s.sql.gz" % stamp), "wt") as fh:
            fh.write(ctx["sql"])
        _copy_key(ctx, content, private=True)
    elif host == "app01":
        _copy_tree(APPS / "internal-api", stage / "role" / "apps" / "internal-api")
        _write(content / "site.json", site)
        _write(content / "portal_seed.sql", ctx["sql"])
        _write_json(content / "internal-api.json", internal_api_json(co))
        _copy_key(ctx, content, private=False)
    elif host == "k8s01":
        for name, text in k8s_manifests(co).items():
            _write(content / "k8s" / name, text)
    elif host == "mail01":
        from . import mailgen
        mailgen.build(co, builder, content / "mail")
        _portal_mailbox(co, content / "mail")
        _keep_off_range(ctx, content / "mail" / "sensitive.json", "MAIL-SECRETS.json")
    elif host == "dev01":
        from . import gitgen
        gitgen.build(co, builder, content / "git", ROOT)
        _keep_off_range(ctx, content / "git" / "secrets.json", "GIT-SECRETS.json")
        # The CI server deploys with the shared key, so its Jenkins credential opens the servers that trust it.
        _copy_key(ctx, content, private=True)
    elif host == "siem01":
        _copy_tree(PROVISION / "linux" / "extras" / "traffic-sim", stage / "extras" / "traffic-sim")
        _write_json(content / "sim" / "users.json", simulator_users(co))


def _season_password(co):
    """The help desk's default for new starters and resets; company.py gives it to the accounts that never changed it."""
    today = dt.date.fromisoformat(co["company"]["today"])
    m = today.month
    season = "Winter" if m in (12, 1, 2) else "Spring" if m in (3, 4, 5) else "Summer" if m in (6, 7, 8) else "Autumn"
    return "%s%d!" % (season, today.year)


def _keep_off_range(ctx, path, name):
    """Generators write an answer key next to their output. It belongs to the operator, not in a host bundle."""
    if path.exists():
        shutil.move(str(path), str(ctx["stage_root"].parent / name))


def _portal_mailbox(co, mail_dir):
    """The portal sends its notifications through the mail server with a real mailbox login. That login sits in
    the portal's configuration (and its leaked backup), which makes it a working foothold on the mail system:
    authenticated submission as an internal sender."""
    accounts, aliases = mail_dir / "accounts.tsv", mail_dir / "aliases.tsv"
    if not accounts.exists():
        return
    addr = "portal-noreply@" + co["company"]["domain"]
    rows = [r for r in accounts.read_text().splitlines() if r.strip()]
    if not any(r.split("\t", 1)[0].lower() == addr for r in rows):
        rows.append("\t".join([addr, SMTP_PASSWORD, "%s Notifications" % co["profile"]["portal"]["name"]]))
        accounts.write_text("\n".join(rows) + "\n")
    if aliases.exists():
        kept = [r for r in aliases.read_text().splitlines() if r.strip() and r.split("\t", 1)[0].lower() != addr]
        aliases.write_text("\n".join(kept) + "\n")


def _copy_key(ctx, content, private):
    key = ctx.get("deploy_ssh_key")
    if not key or not os.path.exists(key):
        return
    if private:
        shutil.copy2(key, content / "deploy_key")
    shutil.copy2(str(key) + ".pub", content / "deploy_key.pub")


def simulator_users(co):
    """Portal accounts the traffic simulator logs in with (a sample of real customers, plus public URLs)."""
    rng = random.Random(co["meta"]["seed"] + 77)
    customers = [c for c in co["customers"] if c.get("has_login")]
    rng.shuffle(customers)
    return {"urls": co["company"]["urls"],
            "customers": [{"username": c["username"], "password": c["password"]} for c in customers[:40]],
            "industry": co["meta"]["industry"]}


def _windows_bundle(co, builder, host, stage, ctx):
    role = _windows_role(host)
    win = PROVISION / "windows"
    shutil.copy2(win / "run.ps1", stage / "run.ps1")
    _copy_tree(win / "common", stage / "common")
    _copy_tree(win / "roles" / role, stage / "role")
    _write_json(stage / "config" / "host.json", windows_host_json(co, host))
    _write_json(stage / "config" / "stages.json", windows_stages(role))
    content = stage / "content"
    content.mkdir(parents=True, exist_ok=True)
    if role == "dc01":
        cfg = dc_role(co)
        ctx["leavers"] = cfg.pop("_leavers")
    elif role == "ca01":
        cfg = ca_role(co)
    elif role == "fs01":
        ctx["shares"] = ctx["docgen"].build_shares(co, builder, content / "shares", ctx["sql_path"],
                                                    secrets_path=ctx["doc_secrets"])
        cfg = fs_role(co, content / "shares")
    elif role == "iis01":
        _copy_tree(APPS / "intranet", stage / "role" / "apps" / "intranet")
        # The intranet matches directory entries to AD accounts, so its copy carries the logon names.
        site = public_view(co)
        sams = {e["id"]: e["sam"] for e in co["employees"]}
        for e in site["employees"]:
            e["sam"] = sams[e["id"]]
        _write(stage / "role" / "apps" / "intranet" / "App_Data" / "site.json",
               json.dumps(site, indent=1, ensure_ascii=True))
        cfg = iis_role(co)
    else:
        cfg = workstation_role(co, host)
        user_docs = ctx["user_docs"] / host / cfg["user"]["sam"]
        if user_docs.is_dir():
            _copy_tree(user_docs, content / "profile")
    _write_json(stage / "config" / "role.json", cfg)
    return cfg


def build_bundles(co, builder, out, sql, doc_files, opts=None):
    opts = opts or {}
    out = pathlib.Path(out)
    from . import docgen
    stage_root = out / "stage"
    bundles = out / "bundles"
    for d in (stage_root, bundles, out / "cloud"):
        if d.exists():
            shutil.rmtree(d)
    bundles.mkdir(parents=True)
    sql_path = out / "portal_seed.sql"
    ctx = {"sql": sql, "sql_path": sql_path, "doc_files": doc_files, "docgen": docgen,
           "deploy_ssh_key": opts.get("deploy_ssh_key"), "user_docs": out / "stage" / "_userdocs",
           "stage_root": stage_root}
    ctx["user_docs"].mkdir(parents=True)
    # Credentials planted in documents are listed in one file that stays with the operator, never in a bundle.
    ctx["doc_secrets"] = out / "DOCUMENT-SECRETS.json"
    if ctx["doc_secrets"].exists():
        ctx["doc_secrets"].unlink()
    docgen.build_user_documents(co, builder, ctx["user_docs"], secrets_path=ctx["doc_secrets"], alias=False)
    docgen.build_cloud_backups(co, builder, out / "cloud" / "backups", sql_path, secrets_path=ctx["doc_secrets"])

    roles, sizes = {}, {}
    for host, h in _hosts(co).items():
        stage = stage_root / host
        stage.mkdir(parents=True)
        if h["os"] == "windows":
            roles[host] = _windows_bundle(co, builder, host, stage, ctx)
            dest = bundles / ("%s.zip" % host)
            _zip(stage, dest)
        else:
            _linux_bundle(co, builder, host, stage, ctx)
            dest = bundles / ("%s.tar.gz" % host)
            _tar(stage, dest)
        sizes[host] = dest.stat().st_size
    _write_json(out / "terraform.tfvars.json", tfvars(co, out, opts.get("images"), opts.get("ssd_budget_gb")))
    from . import answerkey
    _write(out / "ANSWER-KEY.md", answerkey.render(co, roles, ctx))
    if not opts.get("keep_stage"):
        shutil.rmtree(stage_root)
    total = sum(sizes.values())
    print("bundles : %d hosts, %.1f MB total (%s)" % (len(sizes), total / 1e6, ", ".join(
        "%s %.1fM" % (h, s / 1e6) for h, s in sorted(sizes.items()))))
    return {"sizes": sizes, "roles": roles}
