"""Battleworld content generator CLI.

    python3 -m generator --industry healthcare --instance-id bw-ab12cd --domain bw.example.com --out build/bw-ab12cd

Writes company.json, the portal SQL seed and (with --bundles) one provisioning bundle per host.
"""
import argparse
import datetime as dt
import json
import pathlib
import sys

from .company import CompanyBuilder, SIZES, public_view
from .portal_sql import build_portal_sql

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_profile(slug):
    path = ROOT / "industries" / f"{slug}.json"
    if not path.exists():
        names = ", ".join(sorted(p.stem for p in (ROOT / "industries").glob("*.json")))
        sys.exit(f"unknown industry '{slug}'. Available: {names}")
    return json.loads(path.read_text())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="generator", description=__doc__.splitlines()[0])
    ap.add_argument("--industry", required=True)
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--domain", required=True, help="public FQDN of this instance, e.g. battleworld-health.example.com")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--size", choices=sorted(SIZES), default="standard")
    ap.add_argument("--workstations", type=int, default=None)
    ap.add_argument("--employees", type=int, default=60)
    ap.add_argument("--customers", type=int, default=400)
    ap.add_argument("--ad-domain", default="corp.battleworld.lan")
    ap.add_argument("--netbios", default="BATTLEWORLD")
    ap.add_argument("--waf", choices=["off", "detect", "block"], default="block")
    ap.add_argument("--patch-level", default="oldest")
    ap.add_argument("--today", default=None, help="override the generation date (YYYY-MM-DD)")
    ap.add_argument("--project", default="")
    ap.add_argument("--region", default="us-central1")
    ap.add_argument("--zone", default="us-central1-a")
    ap.add_argument("--edge-ip", default="")
    ap.add_argument("--evidence-bucket", default="")
    ap.add_argument("--backups-bucket", default="")
    ap.add_argument("--provision-bucket", default="")
    ap.add_argument("--tls", choices=["letsencrypt", "selfsigned"], default="selfsigned")
    ap.add_argument("--defender", choices=["audit", "on", "off"], default="audit")
    ap.add_argument("--bundles", action="store_true", help="also build per-host provisioning bundles")
    ap.add_argument("--images", default=None, help="JSON file mapping OS keys (ubuntu-2004, windows-2019, ...) to images")
    ap.add_argument("--deploy-ssh-key", default=None, help="private key of the shared deploy account (.pub beside it)")
    ap.add_argument("--deploy-key-json", default=None, help="file holding the leaked GCP service account key, if any")
    ap.add_argument("--keep-stage", action="store_true", help="keep the unpacked bundles under <out>/stage")
    ap.add_argument("--ssd-budget-gb", type=int, default=None, help="SSD quota available; hosts beyond it use standard disks")
    args = ap.parse_args(argv)

    profile = load_profile(args.industry)
    seed = args.seed if args.seed is not None else int.from_bytes(args.instance_id.encode(), "big") % (2 ** 31)
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    builder = CompanyBuilder(profile, instance_id=args.instance_id, seed=seed, domain=args.domain, size=args.size,
                             workstations=args.workstations, employees=args.employees, customers=args.customers,
                             ad_dns=args.ad_domain, netbios=args.netbios, today=today, waf=args.waf,
                             patch_level=args.patch_level)
    co = builder.build()
    co["cloud"] = {
        "project": args.project, "region": args.region, "zone": args.zone, "edge_ip": args.edge_ip,
        "buckets": {"evidence": args.evidence_bucket, "backups": args.backups_bucket, "provision": args.provision_bucket},
        "tls": args.tls, "defender": args.defender,
        "deploy_key_json": pathlib.Path(args.deploy_key_json).read_text() if args.deploy_key_json else "",
    }
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sql, doc_files, stats = build_portal_sql(co, builder, co["cloud"]["buckets"])
    (out / "company.json").write_text(json.dumps(co, indent=1, ensure_ascii=False))
    (out / "portal_seed.sql").write_text(sql)
    (out / "site.json").write_text(json.dumps(public_view(co), indent=1, ensure_ascii=False))
    print(f"company : {co['company']['name']} ({profile['name']}), {len(co['employees'])} employees, "
          f"{len(co['customers'])} customers")
    print(f"portal  : " + ", ".join(f"{v} {k}" for k, v in stats.items()))
    if args.bundles:
        from .bundles import build_bundles
        images = json.loads(pathlib.Path(args.images).read_text()) if args.images else None
        build_bundles(co, builder, out, sql, doc_files, {
            "images": images, "deploy_ssh_key": args.deploy_ssh_key, "keep_stage": args.keep_stage,
            "ssd_budget_gb": args.ssd_budget_gb})
    return 0


if __name__ == "__main__":
    sys.exit(main())
