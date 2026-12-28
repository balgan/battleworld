"""Helpers start.sh calls before anything is created: capacity plan, quota check and image selection.

    python3 -m generator.preflight plan   --size standard [--workstations N]
    python3 -m generator.preflight quota  --size standard --region region.json --project project.json
    python3 -m generator.preflight images --patch-level oldest --windows win.json --ubuntu ubuntu.json

``quota`` prints problems and exits 1 when the range cannot fit; on success it prints the SSD budget.
``images`` prints the {os key: image} JSON map that ``python3 -m generator --images`` expects.
"""
import argparse
import json
import re
import sys

from .bundles import HOST_OS, WORKSTATION_OS, host_plan
from .company import HOST_CATALOG, SIZES, hosts_for

IMAGE_PATTERNS = {
    "ubuntu-2004": ("ubuntu-os-cloud", r"^ubuntu-2004-focal-v(\d{8})[a-z]?$"),
    "ubuntu-2204": ("ubuntu-os-cloud", r"^ubuntu-2204-jammy-v(\d{8})[a-z]?$"),
    "ubuntu-2404": ("ubuntu-os-cloud", r"^ubuntu-2404-noble-amd64-v(\d{8})[a-z]?$"),
    "windows-2016": ("windows-cloud", r"^windows-server-2016-dc-v(\d{8})$"),
    "windows-2019": ("windows-cloud", r"^windows-server-2019-dc-v(\d{8})$"),
    "windows-2022": ("windows-cloud", r"^windows-server-2022-dc-v(\d{8})$"),
}
# Hosts that are infrastructure rather than targets always run current images.
ALWAYS_LATEST = {"ubuntu-2404"}


def plan(size, workstations=None):
    hosts = {h: dict(HOST_CATALOG[h]) for h in hosts_for(size, workstations)}
    p = host_plan(hosts)
    cpus = {}
    for h in p.values():
        family, _, n = h["machine_type"].partition("-")
        count = int(re.sub(r"\D", "", h["machine_type"].split("-")[-1]) or 2)
        cpus[family.upper()] = cpus.get(family.upper(), 0) + count
    return {
        "hosts": sorted(p), "instances": len(p), "cpus": cpus, "cpus_total": sum(cpus.values()),
        "ssd_gb": sum(h["disk_gb"] for h in p.values() if h["disk_type"] != "pd-standard"),
        "ssd_gb_min": min(h["disk_gb"] for n, h in p.items() if n == "dc01"),
        "hdd_gb": sum(h["disk_gb"] for h in p.values() if h["disk_type"] == "pd-standard"),
        "disk_gb": sum(h["disk_gb"] for h in p.values()), "static_addresses": 2,
        "windows": sum(1 for h in p.values() if h["os"] == "windows"),
    }


def _quotas(doc):
    return {q["metric"]: (float(q["limit"]), float(q["usage"])) for q in doc.get("quotas", [])}


def quota(size, workstations, region_doc, project_doc):
    need = plan(size, workstations)
    rq, pq = _quotas(region_doc), _quotas(project_doc)
    problems = []

    def check(quotas, metric, wanted, label):
        if metric not in quotas:
            return
        limit, usage = quotas[metric]
        if usage + wanted > limit:
            problems.append("%s: need %d, only %d free (limit %d, in use %d)"
                            % (label, wanted, limit - usage, limit, usage))
    check(rq, "CPUS", need["cpus_total"], "vCPUs in region")
    check(pq, "CPUS_ALL_REGIONS", need["cpus_total"], "vCPUs in project (all regions)")
    for family, n in need["cpus"].items():
        check(rq, "%s_CPUS" % family, n, "%s vCPUs in region" % family)
    check(rq, "INSTANCES", need["instances"], "VM instances in region")
    check(rq, "STATIC_ADDRESSES", need["static_addresses"], "static external addresses")
    check(rq, "IN_USE_ADDRESSES", need["static_addresses"] + 1, "external addresses in use")
    check(pq, "NETWORKS", 1, "VPC networks")
    check(pq, "ROUTERS", 1, "Cloud Routers")
    ssd_free = None
    if "SSD_TOTAL_GB" in rq:
        ssd_free = int(rq["SSD_TOTAL_GB"][0] - rq["SSD_TOTAL_GB"][1])
        if ssd_free < need["ssd_gb_min"]:
            problems.append("SSD disk: need at least %d GB, only %d GB free" % (need["ssd_gb_min"], ssd_free))
    if "DISKS_TOTAL_GB" in rq:
        hdd_wanted = need["disk_gb"] - min(need["ssd_gb"], ssd_free if ssd_free is not None else need["ssd_gb"])
        check(rq, "DISKS_TOTAL_GB", hdd_wanted, "standard disk GB")
    return need, problems, ssd_free


def pick_image(names, level):
    """names: [(date 'YYYYMMDD', name)] sorted ascending. level: oldest | latest | YYYY-MM."""
    if not names:
        return None
    if level == "latest":
        return names[-1][1]
    if level == "oldest":
        return names[0][1]
    wanted = level.replace("-", "")
    for date, name in names:
        if date[:6] >= wanted[:6]:
            return name
    return names[-1][1]


def images(level, docs):
    out, notes = {}, []
    for key, (project, pattern) in IMAGE_PATTERNS.items():
        rx = re.compile(pattern)
        names = []
        for img in docs.get(project, []):
            m = rx.match(img.get("name", ""))
            state = (img.get("deprecated") or {}).get("state", "ACTIVE")
            if m and state not in ("OBSOLETE", "DELETED") and img.get("status", "READY") == "READY":
                names.append((m.group(1), img["name"]))
        names.sort()
        chosen = pick_image(names, "latest" if key in ALWAYS_LATEST else level)
        if not chosen:
            sys.exit("no usable image found for %s in project %s" % (key, project))
        out[key] = "projects/%s/global/images/%s" % (project, chosen)
        notes.append("%-13s %s" % (key, chosen))
    return out, notes


def main(argv=None):
    ap = argparse.ArgumentParser(prog="generator.preflight")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "quota"):
        sp = sub.add_parser(name)
        sp.add_argument("--size", choices=sorted(SIZES), default="standard")
        sp.add_argument("--workstations", type=int, default=None)
        if name == "quota":
            sp.add_argument("--region", required=True)
            sp.add_argument("--project", required=True)
    sp = sub.add_parser("images")
    sp.add_argument("--patch-level", default="oldest")
    sp.add_argument("--windows", required=True)
    sp.add_argument("--ubuntu", required=True)
    sp.add_argument("--notes", default=None, help="write a human-readable list of the chosen images here")
    args = ap.parse_args(argv)
    if args.cmd == "plan":
        print(json.dumps(plan(args.size, args.workstations), indent=1))
    elif args.cmd == "quota":
        need, problems, ssd_free = quota(args.size, args.workstations, json.load(open(args.region)),
                                         json.load(open(args.project)))
        if problems:
            print("\n".join(problems))
            return 1
        print(json.dumps({"ssd_budget_gb": ssd_free, "need": need}))
    else:
        if not re.match(r"^(oldest|latest|\d{4}-\d{2})$", args.patch_level):
            sys.exit("--patch-level must be oldest, latest or YYYY-MM")
        out, notes = images(args.patch_level, {"windows-cloud": json.load(open(args.windows)),
                                               "ubuntu-os-cloud": json.load(open(args.ubuntu))})
        if args.notes:
            open(args.notes, "w").write("\n".join(notes) + "\n")
        print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
