"""Generate the fictional company's documents: file shares, users' folders, portal uploads, cloud backups.

    build_shares(co, builder, out_dir, portal_sql_path=None, secrets_path=None) -> dict
    build_user_documents(co, builder, out_dir, secrets_path=None, alias=True) -> dict
    build_portal_uploads(co, builder, out_dir, doc_files) -> dict
    build_cloud_backups(co, builder, out_dir, portal_sql_path=None, secrets_path=None) -> dict

    python3 -m generator.docgen build/sample/company.json <out_dir>

Everything is derived from ``random.Random(co["meta"]["seed"] + 303)``: that generator yields one salt, and every
document draws from its own stream keyed by (salt, document path). A document therefore keeps the same content
whichever builder asks for it (the Finance workbook inside the cloud archive is the one on the Finance share).
File modification times come from each document's own date, so the shares look years old.

Stdlib only. The builder's ``rng`` is never consumed: helpers that need it borrow a private generator.
"""
import base64
import datetime as dt
import hashlib
import json
import os
import pathlib
import random
import re
import sys
import time

from . import officefiles as of
from .officefiles import (H, P, B, I, BUL, NUM, TABLE, KV, SIG, CARD, CODE, RULE, SPACER, PB, STAMP,  # noqa: F401
                          Cell, Money, Pct, Bold, Formula, col_letter)
from . import pools

try:
    from .company import SINGULAR_TITLE
except Exception:  # pragma: no cover - company.py always provides it
    SINGULAR_TITLE = re.compile(r"\b(Manager|Director|Controller|Officer|Supervisor|Chief|Head|Lead|Partner|President|VP)\b")

STANDARD_DEPTS = ("Executive", "Finance", "Human Resources", "Information Technology")
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
MON = [m[:3] for m in MONTHS]
LINES = ["Salaries", "Hourly wages", "Payroll taxes and benefits", "Contract labor", "Software and subscriptions",
         "Professional fees", "Supplies and materials", "Travel and training", "Occupancy", "Insurance", "Marketing",
         "Depreciation"]
THEME_FONTS = {"clean": ("Calibri", "Calibri"), "corporate": ("Calibri", "Cambria"), "industrial": ("Arial", "Arial"),
               "warm": ("Georgia", "Georgia"), "tech": ("Segoe UI", "Segoe UI")}


# ============================================================================ small helpers
def usd(v):
    return "${:,.2f}".format(v)


def usd0(v):
    return "${:,.0f}".format(v)


def long_date(d):
    return "%s %d, %d" % (MONTHS[d.month - 1], d.day, d.year)


def us_date(d):
    return d.strftime("%m/%d/%Y")


def month_end(year, month):
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def add_months(d, n):
    idx = d.year * 12 + d.month - 1 + n
    y, m = divmod(idx, 12)
    return dt.date(y, m + 1, min(d.day, month_end(y, m + 1).day))


def holidays(year):
    """The paid holidays the company observes, as (name, date observed)."""
    def nth(month, weekday, n):
        d = dt.date(year, month, 1)
        d += dt.timedelta(days=(weekday - d.weekday()) % 7)
        return d + dt.timedelta(days=7 * (n - 1))

    def last_monday(month):
        d = month_end(year, month)
        return d - dt.timedelta(days=d.weekday())

    def observed(d):
        return d - dt.timedelta(days=1) if d.weekday() == 5 else d + dt.timedelta(days=1) if d.weekday() == 6 else d

    thanks = nth(11, 3, 4)
    return [("New Year's Day", observed(dt.date(year, 1, 1))), ("Martin Luther King Jr. Day", nth(1, 0, 3)),
            ("Memorial Day", last_monday(5)), ("Independence Day", observed(dt.date(year, 7, 4))), ("Labor Day", nth(9, 0, 1)),
            ("Thanksgiving Day", thanks), ("Day after Thanksgiving", thanks + dt.timedelta(days=1)),
            ("Christmas Day", observed(dt.date(year, 12, 25)))]


_CLOSED = {}


def office_closed(d):
    if d.year not in _CLOSED:
        _CLOSED[d.year] = {day for _, day in holidays(d.year)} | {dt.date(d.year, 1, 1), dt.date(d.year, 7, 4), dt.date(d.year, 12, 25)}
    return d.weekday() >= 5 or d in _CLOSED[d.year]


def workday(d, forward=False):
    """The nearest day the office was open, looking backward (or forward)."""
    step = dt.timedelta(days=1 if forward else -1)
    while office_closed(d):
        d += step
    return d


def safe_name(name):
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "-", str(name))).strip(" .")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def initials(e):
    return (e["first"][:1] + e["last"][:1]).upper()


def addr_line(a):
    return "%s, %s, %s %s" % (a["street"], a["city"], a["state"], a["zip"])


def lower_first(text):
    """Lower-case the first word unless it looks like an acronym or a proper noun we should keep."""
    if not text:
        return text
    first = text.split(" ", 1)[0]
    if len(first) > 1 and (first.isupper() or any(c.isdigit() for c in first) or any(c.isupper() for c in first[1:])):
        return text
    return text[:1].lower() + text[1:]


def and_join(items):
    items = [str(i) for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def sentence(text):
    text = text.strip()
    return text if not text or text[-1] in ".!?" else text + "."


class _Borrow(object):
    """Temporarily point builder.rng at a private generator so builder helpers do not consume the real one."""

    def __init__(self, builder, rng):
        self.builder, self.rng = builder, rng

    def __enter__(self):
        self.saved = self.builder.rng
        self.builder.rng = self.rng
        return self.builder

    def __exit__(self, *exc):
        self.builder.rng = self.saved
        return False


def _make_builder(co):
    from .company import CompanyBuilder
    meta = co["meta"]
    return CompanyBuilder(co["profile"], instance_id=meta["instance_id"], seed=meta["seed"],
                          domain=co["company"]["domain"], size=meta.get("size", "standard"),
                          ad_dns=co["ad"]["dns_domain"], netbios=co["ad"]["netbios"],
                          today=dt.date.fromisoformat(co["company"]["today"]))


# ============================================================================ output tree
class Out(object):
    """Collects generated files. With a root directory the files are written and their modification times set;
    without one they are kept in memory (used to build archives)."""

    def __init__(self, root=None):
        self.root = pathlib.Path(root) if root is not None else None
        self.when = {}
        self.sizes = {}
        self.blobs = {}
        if self.root is not None:
            self.root.mkdir(parents=True, exist_ok=True)

    def put(self, rel, data, when):
        rel = rel.replace("\\", "/").strip("/")
        if rel in self.when:
            raise ValueError("duplicate output path: %s" % rel)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.when[rel] = when
        self.sizes[rel] = len(data)
        if self.root is None:
            self.blobs[rel] = data
        else:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            stamp = time.mktime(when.timetuple())
            os.utime(str(path), (stamp, stamp))
        return rel

    def copy(self, src, dst, when):
        """Duplicate an already written file under a new name (the "- Copy" habit)."""
        src = src.strip("/")
        data = self.blobs[src] if self.root is None else (self.root / src).read_bytes()
        return self.put(dst, data, when)

    def read(self, rel):
        rel = rel.strip("/")
        return self.blobs[rel] if self.root is None else (self.root / rel).read_bytes()

    def finish(self):
        """Give every directory the time of its newest descendant."""
        if self.root is None:
            return
        newest = {}
        for rel, when in self.when.items():
            parts = rel.split("/")[:-1]
            for i in range(len(parts) + 1):
                key = "/".join(parts[:i])
                if key not in newest or when > newest[key]:
                    newest[key] = when
        for key in sorted(newest, key=lambda k: -k.count("/") - (1 if k else 0)):
            stamp = time.mktime(newest[key].timetuple())
            os.utime(str(self.root / key) if key else str(self.root), (stamp, stamp))

    def stats(self):
        by_ext = {}
        for rel in self.when:
            ext = rel.rsplit(".", 1)[-1].lower() if "." in rel.rsplit("/", 1)[-1] else ""
            by_ext[ext] = by_ext.get(ext, 0) + 1
        return {"files": len(self.when), "bytes": sum(self.sizes.values()), "by_extension": dict(sorted(by_ext.items()))}


# ============================================================================ company context
class Ctx(object):
    """Everything the document writers need to know about the company, derived once from ``co``."""

    def __init__(self, co, builder=None):
        self.co = co
        self.builder = builder if builder is not None else _make_builder(co)
        self.seed = int(co["meta"]["seed"]) + 303
        self.master = random.Random(self.seed)
        self.salt = self.master.getrandbits(64)
        c, p = co["company"], co["profile"]
        self.c, self.p = c, p
        self.today = dt.date.fromisoformat(c["today"])
        self.name, self.legal = c["name"], c["legal_name"]
        self.hq = c["hq"]
        self.domain = c["domain"]
        self.color = c.get("theme", {}).get("primary", "#1F3864")
        self.font, self.hfont = THEME_FONTS.get(c.get("theme", {}).get("style"), ("Calibri", "Calibri"))
        self.ad = co["ad"]
        self.netbios = co["ad"]["netbios"]
        self.hosts = co["network"]["hosts"]
        self.emps = co["employees"]
        self.by_id = {e["id"]: e for e in self.emps}
        self.by_sam = {e["sam"]: e for e in self.emps}
        self.persona = {e["persona"]: e for e in self.emps if e.get("persona")}
        self.depts = p["departments"]
        self.dept_names = [d["name"] for d in self.depts]
        self.share_dept = {d["share"]: d["name"] for d in self.depts}
        self.dept_share = {d["name"]: d["share"] for d in self.depts}
        self._members = {n: [e for e in self.emps if e["department"] == n] for n in self.dept_names}
        self.ceo = self.emps[0]
        self.heads = {}
        for n, members in self._members.items():
            if not members:
                continue
            self.heads[n] = (self.ceo if n == self.ceo["department"] else None) or \
                next((e for e in members if e["is_executive"]), None) or \
                next((e for e in members if SINGULAR_TITLE.search(e["title"])), None) or members[0]
        self.cfo = self.persona.get("cfo") or self.heads.get("Finance") or self.ceo
        self.it_lead = self.persona.get("it_lead") or self.heads.get("Information Technology") or self.ceo
        self.sysadmin = self.persona.get("sysadmin") or self.it_lead
        self.helpdesk = self.persona.get("helpdesk") or self.sysadmin
        self.hr_head = self.heads.get("Human Resources") or self.ceo
        self.coo = next((e for e in self.emps if e["is_executive"] and "Operating" in e["title"]), None) or \
            next((e for e in self.emps[1:] if e["is_executive"] and e is not self.cfo), self.ceo)
        self.assistant = self.persona.get("exec_assistant") or \
            next((e for e in self._members.get("Executive", []) if not e["is_executive"]), self.ceo)
        self.scribe = self.assistant if self.assistant is not self.ceo else \
            (self.coo if self.coo is not self.ceo else self.cfo)
        cust = p["portal"]["customer"]
        self.cust_s, self.cust_p = cust["singular"], cust["plural"]
        self.cust_id_label = cust["id_label"]
        self.lob = p["internal"]["lob_app"]
        self.intranet = p["internal"]["intranet_name"]
        self.regs = p.get("regulatory") or ["applicable regulations"]
        self.data_classes = p.get("data_classes") or ["PII"]
        self.services = [s["name"] for s in p["services"]]
        self.offices = [self.hq["city"]] + [o["city"] for o in c["offices"]]
        self.locations = ["%s (headquarters)" % self.hq["city"]] + [o["name"] for o in c["offices"]]
        self.customers = co["customers"]
        self.svc = {s["sam"]: s for s in co["service_accounts"]}
        self.creds = co["credentials"]
        self.fy = self.today.year if self.today.month >= 3 else self.today.year - 1
        self.closed_months = 12 if self.fy < self.today.year else self.today.month - 1
        self.last_close = month_end(self.fy, self.closed_months)
        self.footer = "%s  |  Internal use only" % self.legal
        self.footer_conf = "%s  |  Confidential" % self.legal
        self._rng_cache = {}
        self._externals()
        self.fin = FinModel(self)

    # ---- randomness
    def rng(self, key):
        """A private, repeatable random stream for one document or decision."""
        return random.Random("%d/%s" % (self.salt, key))

    # ---- people
    def members(self, dept):
        return self._members.get(dept, [])

    def head(self, dept):
        return self.heads.get(dept) or self.ceo

    def manager(self, e):
        return self.by_id.get(e.get("manager_id")) or self.ceo

    def pick(self, rng, dept=None, before=None, exclude=(), executives=True):
        """A random employee, optionally from one department and hired before a date."""
        pool = self.members(dept) if dept else self.emps
        ok = [e for e in pool if e["sam"] not in exclude and (executives or not e["is_executive"])
              and (before is None or e["hired"] <= before.isoformat())]
        if not ok:
            ok = [e for e in pool if e["sam"] not in exclude] or pool or self.emps
        return rng.choice(ok)

    def author(self, dept, date, rng=None):
        """The department head if they had joined by ``date``, otherwise the longest-serving member."""
        head = self.head(dept)
        if head["hired"] <= date.isoformat():
            return head
        older = sorted(self.members(dept) or [head], key=lambda e: e["hired"])
        return older[0] if older[0]["hired"] <= date.isoformat() else head

    def who(self, e):
        return "%s, %s" % (e["name"], e["title"])

    def ext(self, e):
        return "x" + re.sub(r"\D", "", e["phone"])[-4:]

    def person(self, rng):
        return "%s %s" % (rng.choice(pools.FIRST_F + pools.FIRST_M), rng.choice(pools.LAST))

    def address(self, rng):
        with _Borrow(self.builder, rng) as b:
            return b.address()

    def business(self, rng):
        with _Borrow(self.builder, rng) as b:
            return b.business_name()

    def phone(self, rng):
        with _Borrow(self.builder, rng) as b:
            return b.phone()

    def ein(self, rng):
        with _Borrow(self.builder, rng) as b:
            return b.ein()

    def ssn(self, rng):
        with _Borrow(self.builder, rng) as b:
            return b.ssn()

    def card(self, rng):
        with _Borrow(self.builder, rng) as b:
            return b.card()

    @staticmethod
    def routing(rng):
        """A nine-digit number with a valid check digit but a prefix (40-59) no Federal Reserve district uses."""
        digits = [int(c) for c in "%d%06d" % (rng.randint(40, 59), rng.randint(0, 999999))]
        weights = [3, 7, 1, 3, 7, 1, 3, 7]
        check = (10 - sum(d * w for d, w in zip(digits, weights)) % 10) % 10
        return "".join(map(str, digits)) + str(check)

    def letterhead(self, style="band"):
        return {"name": self.name, "tagline": self.c.get("tagline"), "style": style,
                "lines": [self.hq["street"], "%s, %s %s" % (self.hq["city"], self.hq["state"], self.hq["zip"]),
                          self.hq.get("phone", ""), "www." + self.domain]}

    def hq_block(self):
        return "%s\n%s\n%s, %s %s" % (self.legal, self.hq["street"], self.hq["city"], self.hq["state"], self.hq["zip"])

    # ---- outside parties (all invented)
    def _externals(self):
        r = self.rng("externals")
        last = lambda: r.choice(pools.LAST)  # noqa: E731
        a = r.sample(["Ironwood", "Windrose", "Copperfield", "Brightwater", "Stonebridge", "Oakhurst", "Ridgeline",
                      "Harborview", "Crestview", "Maplewood", "Westbrook", "Eastgate"], 8)
        self.bank = {"name": "%s Valley Bank & Trust" % a[0], "rep": self.person(r), "rep_title": "SVP, Commercial Banking",
                     "routing": self.routing(r), "operating": "%010d" % r.randint(10 ** 9, 10 ** 10 - 1),
                     "payroll": "%010d" % r.randint(10 ** 9, 10 ** 10 - 1),
                     "phone": self.phone(r), "address": self.address(r)}
        self.other_banks = ["%s Community Bank" % a[1], "%s Federal Credit Union" % a[2], "%s National Bank" % a[3],
                            "%s Savings Bank" % a[4]]
        l1, l2, l3 = last(), last(), last()
        self.auditor = {"name": "%s, %s & %s LLP" % (l1, l2, l3), "partner": "%s %s" % (r.choice(pools.FIRST_F), l1),
                        "manager": self.person(r), "address": self.address(r)}
        self.law_firm = {"name": "%s %s LLP" % (last(), last()), "partner": self.person(r)}
        self.insurer = {"name": "%s Specialty Insurance Company" % r.choice(["Northlight", "Castlerock", "Ironbridge",
                                                                              "Greywell", "Stonemark", "Halvern"]),
                        "broker": "%s Risk Advisors, LLC" % a[5], "broker_rep": self.person(r),
                        "underwriter": self.person(r)}
        self.payroll_vendor = "%s Payroll Services" % r.choice(["Tallymark", "Paylane", "Crestpay", "Ledgerline"])
        self.retirement_vendor = "%s Retirement Services" % a[6]
        self.health_plan = "%s Health Plan" % a[7]
        self.landlord = "%s Realty Holdings, LLC" % r.choice(pools.BIZ_A)
        self.lob_vendor = "%s Systems, Inc." % self.lob.split()[0]
        self.msp = "%s Technology Group" % r.choice(pools.BIZ_A)
        self.capital_partner = "%s Capital Partners" % r.choice(["Arrowhead Ridge", "Stillwater Lane", "Bellweather",
                                                                 "Longfield", "Tamarack Hill"])
        self.codename = r.choice(["Lantern", "Juniper", "Sextant", "Kestrel", "Meridian", "Cedar", "Harbor",
                                  "Sparrow", "Granite", "Compass"])
        self.directors = [self.person(r) for _ in range(4)]
        # People who used to work here. Where the directory still holds their (mostly disabled) accounts we use
        # the same people, so HR's paperwork and the directory agree. The second one is always the accountant
        # whose profile IT archived; that account was deleted long ago.
        try:
            from .bundles import former_employees
            in_ad = [dict(f) for f in former_employees(self.co)]
        except Exception:
            in_ad = []
        by_dept = {d["name"]: d for d in self.depts}
        in_ad = [f for f in in_ad if f.get("department") in by_dept and f.get("left") and f.get("first") and f.get("last")][:4]
        taken = {(e["first"], e["last"]) for e in self.emps} | {(f["first"], f["last"]) for f in in_ad}
        taken_sam = {e["sam"] for e in self.emps} | {f["sam"] for f in in_ad}
        ops = [d for d in self.depts if d["name"] not in STANDARD_DEPTS]
        finance = by_dept["Finance"]
        plan = ([in_ad[0], finance] + in_ad[1:]) if in_ad else [None, finance, None, None, None]
        self.former = []
        for slot in plan:
            if isinstance(slot, dict) and "sam" in slot:
                first, lastn, sam, dept = slot["first"], slot["last"], slot["sam"], by_dept[slot["department"]]
                left = dt.date.fromisoformat(slot["left"])
            else:
                while True:
                    first, lastn = r.choice(pools.FIRST_F + pools.FIRST_M), r.choice(pools.LAST)
                    sam = (slug(first)[:1] + slug(lastn))[:18]
                    if (first, lastn) not in taken and sam not in taken_sam:
                        break
                taken.add((first, lastn))
                taken_sam.add(sam)
                dept = slot or r.choice(ops)
                left = self.today - dt.timedelta(days=r.randint(60, 900))
            plain = [t for t in dept["titles"] if not SINGULAR_TITLE.search(t)]
            title = r.choice(plain) if plain else ("Executive Assistant" if dept["name"] == "Executive" else "%s Coordinator" % dept["name"])
            hired = left - dt.timedelta(days=r.randint(400, 2400))
            known = isinstance(slot, dict) and "sam" in slot
            self.former.append({"first": first, "last": lastn, "name": "%s %s" % (first, lastn), "sam": sam,
                                "title": title, "department": dept["name"], "share": dept["share"],
                                "hired": hired.isoformat(), "left": left.isoformat(),
                                "salary": r.randrange(46000, 82000, 100), "ssn": self.ssn(r),
                                "home_address": self.address(r), "employee_no": "E%d" % r.randint(700, 990),
                                "email": "%s.%s@%s" % (slug(first), slug(lastn), self.domain),
                                "in_directory": known, "enabled": bool(slot.get("enabled")) if known else False})
        self.vendors = self._vendors(r)

    def _vendors(self, r):
        cats = [("Office Products", "Office supplies", "Supplies and materials"),
                ("Building Services", "Janitorial services", "Occupancy"),
                ("Energy", "Electric and gas utility", "Occupancy"),
                ("Telecom", "Voice and internet circuits", "Software and subscriptions"),
                ("Business Systems", "Copier lease and managed print", "Supplies and materials"),
                ("Staffing", "Temporary staffing", "Contract labor"),
                ("Creative", "Marketing agency", "Marketing"),
                ("Courier", "Courier and shipping", "Supplies and materials"),
                ("Security Systems", "Alarm monitoring and access control", "Occupancy"),
                ("Mechanical", "HVAC maintenance", "Occupancy"),
                ("Records Management", "Shredding and offsite storage", "Professional fees"),
                ("Catering", "Catering and events", "Travel and training"),
                ("Learning", "Training provider", "Travel and training"),
                ("Capital Leasing", "Equipment leasing", "Depreciation"),
                ("Water", "Bottled water and coffee service", "Supplies and materials"),
                ("Landscape", "Grounds and snow removal", "Occupancy")]
        names = r.sample(pools.BIZ_A, len(cats))
        fixed = [(self.landlord, "Office lease", "Occupancy"), (self.auditor["name"], "External audit", "Professional fees"),
                 (self.law_firm["name"], "Legal counsel", "Professional fees"),
                 (self.payroll_vendor, "Payroll processing", "Professional fees"),
                 (self.insurer["broker"], "Insurance broker", "Insurance"),
                 (self.lob_vendor, "%s licensing and support" % self.lob, "Software and subscriptions"),
                 (self.msp, "IT hardware and project services", "Software and subscriptions"),
                 (self.retirement_vendor, "401(k) recordkeeping", "Payroll taxes and benefits")]
        rows = fixed + [("%s %s %s" % (n, c[0], r.choice(["LLC", "Inc.", "Co."])), c[1], c[2]) for n, c in zip(names, cats)]
        rows += [(pn, "Business partner", "Professional fees") for pn in self.c.get("partners", [])]
        out = []
        for i, (name, cat, line) in enumerate(rows):
            contact = self.person(r)
            dom = slug(re.sub(r"\b(LLC|Inc|Co|LLP|Ltd|Corp)\b\.?", "", name))[:22] + ".example"
            out.append({"id": "V-%04d" % (1000 + 7 * i + r.randint(0, 6)), "name": name, "category": cat, "line": line,
                        "address": self.address(r), "contact": contact, "phone": self.phone(r),
                        "email": "%s@%s" % (r.choice(["ar", "billing", "accounts", "remit"]), dom),
                        "terms": r.choice(["Net 30", "Net 30", "Net 30", "Net 45", "Net 15", "Due on receipt"]),
                        "ein": self.ein(r), "bank": r.choice(self.other_banks + [self.bank["name"]]),
                        "routing": self.routing(r), "account": "%d" % r.randint(10 ** 8, 10 ** 11),
                        "is_1099": cat not in ("Electric and gas utility", "Voice and internet circuits", "Business partner")
                        and r.random() < 0.45,
                        "monthly": r.randrange(400, 9000, 25) if cat != "Office lease" else r.randrange(28000, 61000, 500),
                        "since": self.today.year - r.randint(1, 9)})
        return out


# ============================================================================ the numbers
class FinModel(object):
    """One small financial model so that every budget, P&L, board pack and lender letter agrees."""

    def __init__(self, ctx):
        self.ctx = ctx
        r = ctx.rng("finmodel")
        p = ctx.p
        self.fy = ctx.fy
        self.depts = list(ctx.dept_names)
        self.salaried = {d: len(ctx.members(d)) for d in self.depts}
        extra = max(0, int(p["company"].get("employee_count", 0)) - len(ctx.emps))
        ops = [d for d in ctx.depts if d["name"] not in STANDARD_DEPTS]
        wsum = sum(d["weight"] for d in ops) or 1
        self.hourly = dict.fromkeys(self.depts, 0)
        left = extra
        for i, d in enumerate(ops):
            n = left if i == len(ops) - 1 else extra * d["weight"] // wsum
            self.hourly[d["name"]] = n
            left -= n
        self.wage = r.randrange(36000, 47000, 100)
        heads_all = len(ctx.emps) + extra
        base = {}
        for d in self.depts:
            heads = self.salaried[d] + self.hourly[d]
            is_ops = d not in STANDARD_DEPTS
            is_it = d == "Information Technology"
            sal = sum(e["salary"] for e in ctx.members(d))
            hourly = self.hourly[d] * self.wage
            fees = {"Finance": (85000, 140000), "Executive": (120000, 240000), "Human Resources": (25000, 60000),
                    "Information Technology": (40000, 110000)}.get(d, (4000, 30000))
            base[d] = {
                "Salaries": sal,
                "Hourly wages": hourly,
                "Payroll taxes and benefits": int(round(sal * 0.225 + hourly * 0.115, -2)),
                "Contract labor": r.randrange(0, 9) * 2500 * max(1, heads // 6) if (is_ops or is_it) else 0,
                "Software and subscriptions": heads_all * r.randrange(900, 1400, 50) if is_it else heads * r.randrange(250, 900, 50),
                "Professional fees": r.randrange(fees[0], fees[1], 500),
                "Supplies and materials": heads * (r.randrange(1800, 5200, 100) if is_ops else r.randrange(350, 900, 50)),
                "Travel and training": heads * r.randrange(700, 2200, 100) + (45000 if d == "Executive" else 0),
                "Occupancy": heads * r.randrange(2900, 3600, 100),
                "Insurance": heads_all * r.randrange(1200, 1700, 50) if d == "Finance" else 0,
                "Marketing": 0,
                "Depreciation": heads * (r.randrange(400, 2600, 100) if (is_ops or is_it) else 300),
            }
        subtotal = sum(sum(v.values()) for v in base.values())
        self.marketing_dept = next((d for d in self.depts if re.search(r"Marketing|Communications|Advancement|Development|Sales", d)),
                                   "Executive")
        base[self.marketing_dept]["Marketing"] = int(round(subtotal * r.uniform(0.012, 0.028), -3))
        total = subtotal + base[self.marketing_dept]["Marketing"]
        self.margin = r.uniform(0.055, 0.115)
        revenue = int(round(total / (1 - self.margin), -4))
        weights = [r.uniform(0.6, 1.8) for _ in ctx.services]
        rev = {}
        acc = 0
        for i, s in enumerate(ctx.services):
            amt = revenue - acc if i == len(ctx.services) - 1 else int(round(revenue * weights[i] / sum(weights), -3))
            rev[s] = amt
            acc += amt
        season = [1 + 0.07 * r.uniform(-1, 1) + (0.05 if m in (2, 9, 10) else 0) - (0.04 if m in (6, 11) else 0) for m in range(12)]
        self.season = [s / sum(season) for s in season]
        self.budget, self.revenue = {}, {}
        for fy, lo, hi in ((self.fy - 1, 0.93, 0.975), (self.fy, 1.0, 1.0), (self.fy + 1, 1.025, 1.07)):
            self.budget[fy] = {d: {ln: (v if fy == self.fy else int(round(v * r.uniform(lo, hi), -2)))
                                   for ln, v in base[d].items()} for d in self.depts}
            self.revenue[fy] = {s: (v if fy == self.fy else int(round(v * r.uniform(lo, hi), -3))) for s, v in rev.items()}
        self._f = {}
        self.loan_original = int(round(revenue * 0.16, -4))
        self.cash_open = int(round(revenue * 0.085, -3))

    # ---- periods
    def closed(self, fy):
        return 12 if fy < self.fy else (self.ctx.closed_months if fy == self.fy else 0)

    def _factor(self, key, lo, hi):
        if key not in self._f:
            self._f[key] = self.ctx.rng("fin:%s" % (key,)).uniform(lo, hi)
        return self._f[key]

    # ---- expenses
    def exp_budget(self, fy, m, dept, line):
        annual = self.budget[fy][dept][line]
        each = annual // 12
        return annual - each * 11 if m == 12 else each

    def exp_actual(self, fy, m, dept, line):
        b = self.exp_budget(fy, m, dept, line)
        lo, hi = (0.965, 1.004) if line == "Salaries" else (0.99, 1.01) if line in ("Occupancy", "Depreciation", "Insurance") else (0.86, 1.17)
        return int(round(b * self._factor((fy, m, dept, line), lo, hi)))

    def expenses(self, fy, months, depts=None, lines=None, actual=True):
        fn = self.exp_actual if actual else self.exp_budget
        return sum(fn(fy, m, d, ln) for m in months for d in (depts or self.depts) for ln in (lines or LINES))

    def annual_budget(self, fy, dept=None, line=None):
        return sum(self.budget[fy][d][ln] for d in ([dept] if dept else self.depts) for ln in ([line] if line else LINES))

    # ---- revenue
    def rev_budget(self, fy, m, service):
        annual = self.revenue[fy][service]
        if m == 12:
            return annual - sum(int(annual * self.season[i]) for i in range(11))
        return int(annual * self.season[m - 1])

    def rev_actual(self, fy, m, service):
        return int(round(self.rev_budget(fy, m, service) * self._factor((fy, m, service), 0.94, 1.075)))

    def revenues(self, fy, months, actual=True):
        fn = self.rev_actual if actual else self.rev_budget
        return sum(fn(fy, m, s) for m in months for s in self.ctx.services)

    def annual_revenue(self, fy):
        return sum(self.revenue[fy].values())

    def net(self, fy, months, actual=True):
        return self.revenues(fy, months, actual) - self.expenses(fy, months, actual=actual)

    # ---- balance sheet style figures
    def cash(self, fy, m):
        """Operating cash at the end of month ``m``: opening cash plus 70% of cumulative operating income and
        add-back of depreciation, less scheduled loan principal."""
        total = self.cash_open
        for year in (self.fy - 1, self.fy):
            last = 12 if year < fy else m
            if year > fy:
                break
            months = range(1, last + 1)
            total += int(0.7 * self.net(year, months)) + self.expenses(year, months, lines=["Depreciation"])
            total -= len(list(months)) * (self.loan_original // 84)
        return total

    def loan_balance(self, fy, m):
        elapsed = 24 + (fy - (self.fy - 1)) * 12 + m
        return max(0, self.loan_original - elapsed * (self.loan_original // 84))

    def quarter(self, fy, q, actual=True):
        months = range(3 * q - 2, 3 * q + 1)
        return self.revenues(fy, months, actual), self.expenses(fy, months, actual=actual)


# ============================================================================ document writer
_DOUBLE_STOP = re.compile(r"(?<!\.)\.\.(?!\.)")


def tidy(node):
    """Collapse an accidental double full stop ("Inc.." or "a.m..") anywhere in a block tree, except in code."""
    if isinstance(node, str):
        return _DOUBLE_STOP.sub(".", node) if ".." in node else node
    if isinstance(node, dict):
        return node if node.get("t") == "code" else {k: tidy(v) for k, v in node.items()}
    if isinstance(node, list):
        return [tidy(v) for v in node]
    if isinstance(node, tuple):
        return tuple(tidy(v) for v in node)
    return node


class Writer(object):
    """Renders documents into an Out tree under a path prefix, stamping authors, dates and company styling."""

    def __init__(self, ctx, out, prefix=""):
        self.ctx, self.out = ctx, out
        self.prefix = prefix.strip("/") + "/" if prefix else ""

    def sub(self, prefix):
        return Writer(self.ctx, self.out, self.prefix + prefix)

    def when(self, rel, date):
        if isinstance(date, dt.datetime):
            return date
        date = min(date, self.ctx.today)
        r = self.ctx.rng("when/" + self.prefix + rel)
        return dt.datetime(date.year, date.month, date.day, r.randint(8, 17), r.randint(0, 59), r.randint(0, 59))

    @staticmethod
    def _who(author):
        return author["name"] if isinstance(author, dict) else str(author)

    def _created(self, rel, when):
        r = self.ctx.rng("created/" + self.prefix + rel)
        return when - dt.timedelta(days=r.choice([0, 0, 0, 0, 1, 2, 6, 13]), minutes=r.randint(4, 300))

    def docx(self, rel, title, blocks, author, date, editor=None, confidential=False, **kw):
        ctx = self.ctx
        blocks = tidy(blocks)
        when = self.when(rel, date)
        kw.setdefault("header_text", ctx.name)
        kw.setdefault("footer_text", ctx.footer_conf if confidential else ctx.footer)
        kw.setdefault("color", ctx.color)
        kw.setdefault("font", ctx.font)
        kw.setdefault("heading_font", ctx.hfont)
        data = of.docx_bytes(title, blocks, author=self._who(author), company=ctx.name,
                             created=self._created(rel, when), modified=when,
                             last_modified_by=self._who(editor) if editor else None, **kw)
        return self.out.put(self.prefix + rel, data, when)

    def xlsx(self, rel, sheets, author, date, title=None, editor=None):
        ctx = self.ctx
        when = self.when(rel, date)
        data = of.xlsx_bytes(sheets, author=self._who(author), created=self._created(rel, when), modified=when,
                             company=ctx.name, title=title or rel.rsplit("/", 1)[-1].rsplit(".", 1)[0],
                             last_modified_by=self._who(editor) if editor else None, color=ctx.color)
        return self.out.put(self.prefix + rel, data, when)

    def pdf(self, rel, title, blocks, author, date, letterhead="band", confidential=False, **kw):
        ctx = self.ctx
        blocks = tidy(blocks)
        when = self.when(rel, date)
        if letterhead in ("band", "plain"):
            letterhead = ctx.letterhead(letterhead)
        kw.setdefault("footer_text", ctx.footer_conf if confidential else ctx.footer)
        kw.setdefault("header_text", title)
        kw.setdefault("color", ctx.color)
        data = of.pdf_bytes(title, blocks, author=self._who(author), created=when, letterhead=letterhead, **kw)
        return self.out.put(self.prefix + rel, data, when)

    def text(self, rel, text, date, newline="\r\n"):
        when = self.when(rel, date)
        data = text.replace("\r\n", "\n").replace("\n", newline).encode("utf-8")
        return self.out.put(self.prefix + rel, data, when)

    def csv(self, rel, header, rows, date):
        return self.out.put(self.prefix + rel, of.csv_bytes(header, rows), self.when(rel, date))

    def raw(self, rel, data, date):
        return self.out.put(self.prefix + rel, data, self.when(rel, date))

    def copy(self, src_rel, dst_rel, date):
        return self.out.copy(self.prefix + src_rel, self.prefix + dst_rel, self.when(dst_rel, date))


def preamble(ctx, title, subtitle=None):
    rows = [[ctx.legal], [title]]
    if subtitle:
        rows.append([subtitle])
    rows.append([])
    return rows


def total_row(label, ncols, first_row, last_row, sum_cols, rows, fmt="money", label_col=0):
    """A bold totals row with SUM formulas and cached values for the given column indexes."""
    out = [None] * ncols
    out[label_col] = Cell(label, None, True, fill="total")
    for c in range(ncols):
        if c in sum_cols:
            total = 0
            for r in rows:
                v = r[c].value if isinstance(r[c], Cell) else r[c]
                total += v or 0
            letter = col_letter(c)
            f = fmt[c] if isinstance(fmt, (list, tuple)) else fmt
            out[c] = Cell(round(total, 2) if isinstance(total, float) else total, f, True,
                          formula="SUM(%s%d:%s%d)" % (letter, first_row, letter, last_row), fill="total")
        elif c != label_col:
            out[c] = Cell(None, None, True, fill="total")
    return out


# ============================================================================ industry documents from the profile
KIND_WORDS = ("Policy", "Procedures", "Procedure", "Guide", "Plan", "Checklist", "Program", "Standard", "Protocol",
              "Criteria", "Runbook", "Playbook", "Workflow", "Guidelines", "Template")


def split_kind(title):
    """'Breach Notification Procedure' -> ('Breach Notification', 'procedure')."""
    words = title.split()
    if len(words) > 1 and words[-1] in KIND_WORDS:
        kind = {"procedures": "procedure", "guidelines": "guideline"}.get(words[-1].lower(), words[-1].lower())
        return " ".join(words[:-1]), kind
    return title, "policy"


def lower_words(text):
    out = []
    for word in text.split():
        core = word.strip(",()")
        keep = len(core) > 1 and (core.isupper() or any(ch.isdigit() for ch in core) or any(ch.isupper() for ch in core[1:]))
        out.append(word if keep else word.lower())
    return " ".join(out)


def days_ago(ctx, r, lo, hi):
    return workday(ctx.today - dt.timedelta(days=r.randint(lo, hi)))


POLICY_ELAB = [
    "Supervisors confirm this during routine spot checks and record the result in the department log.",
    "Where this cannot be met, the reason is documented the same day and reported to the {head_title}.",
    "This applies on every shift and at every location, including after-hours and remote work.",
    "New staff are shown this step during their first week and sign off that they understand it.",
    "The record in {lob} is the official evidence that this step was completed.",
    "Evidence is retained for at least {years} years and is made available to auditors on request.",
    "Repeated misses are reviewed at the monthly {dept} staff meeting so the cause can be fixed.",
    "If you are unsure how this applies to a particular case, stop and ask a supervisor before continuing.",
    "Temporary and contract staff are held to the same requirement as employees.",
]
REVISION_NOTES = [
    "Annual review. No material changes.",
    "Updated to reflect the current {lob} workflow.",
    "Clarified responsibilities after internal audit feedback.",
    "Added requirements for remote and after-hours work.",
    "Reformatted to the current template and corrected job titles.",
    "Tightened documentation and retention requirements.",
]


def revision_rows(ctx, r, dept, date, version):
    major, minor = (int(x) for x in version.split("."))
    rows, when = [], date
    versions = [(major, m) for m in range(minor, -1, -1)] + [(mj, 0) for mj in range(major - 1, 0, -1)]
    for i, (mj, mn) in enumerate(versions[:5]):
        author = ctx.pick(r, dept, before=when)
        name = author["name"] if author["hired"] <= when.isoformat() else r.choice(ctx.former)["name"]
        last = i == len(versions[:5]) - 1
        note = "Initial release." if (mj, mn) == (1, 0) else r.choice(REVISION_NOTES).format(lob=ctx.lob)
        rows.append(["%d.%d" % (mj, mn), us_date(when), name, note])
        if not last:
            when = workday(when - dt.timedelta(days=r.randint(150, 420)))
    return rows


def policy_blocks(ctx, r, title, points, dept, date):
    subject, kind = split_kind(title)
    subj = lower_words(subject)
    head = ctx.head(dept)
    owner = ctx.author(dept, date)
    approver = ctx.manager(head) if head is not ctx.ceo else ctx.ceo
    version = "%d.%d" % (r.randint(1, 4), r.randint(0, 3))
    others = and_join(ctx.offices[1:]) or "all satellite locations"
    share = ctx.dept_share.get(dept, dept)
    sup_title = next((t for t in next(d for d in ctx.depts if d["name"] == dept)["titles"] if SINGULAR_TITLE.search(t)),
                     head["title"])
    fmt = dict(head_title=head["title"], lob=ctx.lob, years=r.choice([3, 5, 6, 7]), dept=dept)
    blocks = [
        P("%s  |  %s" % (dept, ctx.name), style="Subtitle"),
        TABLE(None, [["Document owner", ctx.who(owner)], ["Approved by", ctx.who(approver)],
                     ["Effective date", long_date(date)], ["Next review", long_date(add_months(date, 12))],
                     ["Version", version], ["Classification", "Internal. Do not distribute outside %s." % ctx.name]],
              widths=[2, 6]),
        H("1. Purpose"),
        P("This %s sets out how %s handles %s. It gives %s staff one agreed way of working, so that the work is done "
          "the same way at every location and can be demonstrated to auditors, regulators and %s when asked." %
          (kind, ctx.name, subj, dept, ctx.cust_p)),
        H("2. Scope"),
        P("This %s applies to all employees, contractors and temporary staff in %s, and to anyone in another "
          "department who performs or supervises this work. It applies at %s and at %s. Where it refers to system "
          "records, the system of record is %s." % (kind, dept, ctx.hq["city"], others, ctx.lob)),
        H("3. Definitions"),
        TABLE(["Term", "Meaning"], [
            ["Workforce member", "Any employee, contractor, temporary worker, student or volunteer working under the direction of %s." % ctx.name],
            ["Supervisor", "The %s or a person they have named in writing to act for them." % sup_title],
            ["System of record", "%s, including any report or export produced from it." % ctx.lob],
            ["Exception", "A documented, time-limited approval to depart from a requirement of this %s." % kind],
        ], widths=[2, 6]),
        H("4. Requirements"),
    ]
    elab = r.sample(POLICY_ELAB, min(len(POLICY_ELAB), max(3, len(points))))
    for i, point in enumerate(points, 1):
        blocks.append(P([B("4.%d  " % i), sentence(point)], keep=True))
        extra = elab[(i - 1) % len(elab)].format(**fmt)
        if r.random() < 0.45:
            extra += " " + r.choice([e for e in POLICY_ELAB if e != elab[(i - 1) % len(elab)]]).format(**fmt)
        blocks.append(P(extra, indent=18))
    blocks += [
        H("5. Roles and responsibilities"),
        TABLE(["Role", "Responsibility"], [
            [head["title"], "Owns this %s, approves exceptions in writing and reviews it at least once a year." % kind],
            [sup_title, "Makes sure staff are trained, checks that the requirements are being followed and corrects problems when found."],
            ["All %s staff" % dept, "Follow the requirements above and report problems, near misses and suspected violations promptly."],
            [ctx.it_lead["title"], "Maintains access to %s and keeps the audit logs that support this %s." % (ctx.lob, kind)],
            [ctx.hr_head["title"], "Keeps training records and supports corrective action where needed."],
        ], widths=[2.4, 6]),
        H("6. Training and monitoring"),
        P("New staff complete training on this %s before working unsupervised, and all staff review it once a year. "
          "Completion is recorded by Human Resources. %s samples records each quarter and reports the results to the "
          "leadership team, together with any corrective action taken." % (kind, dept)),
        H("7. Exceptions"),
        P("Exceptions must be requested in writing, state the reason and an end date, and be approved by the %s "
          "before the work is done. Approved exceptions are filed on the %s share with this document." %
          (head["title"], share)),
        H("8. Non-compliance"),
        P("Failure to follow this %s may result in corrective action up to and including termination of employment "
          "or contract, in line with the Employee Handbook. Suspected violations of %s are also reported to the "
          "compliance contact for review." % (kind, " or ".join(ctx.regs[:2]))),
        H("9. Related documents"),
        BUL(["Employee Handbook, sections on conduct, confidentiality and acceptable use",
             "Record retention schedule",
             "%s user guide and downtime instructions" % ctx.lob,
             "Incident reporting form on %s" % ctx.intranet]),
        H("10. Revision history"),
        TABLE(["Version", "Date", "Author", "Summary of change"], revision_rows(ctx, r, dept, date, version),
              widths=[1, 1.4, 2.2, 5]),
    ]
    return blocks, owner


def build_policy(ctx, w, d, dept):
    r = ctx.rng("policy/%s/%s" % (d["share"], d["title"]))
    date = days_ago(ctx, r, 50, 720)
    blocks, owner = policy_blocks(ctx, r, d["title"], d.get("points") or [], dept, date)
    rel = "%s/%s.docx" % (safe_name(d["folder"]), safe_name(d["title"]))
    w.docx(rel, d["title"], blocks, owner, date)
    return rel


MEMO_ELAB = {
    "findings": [
        "This was reviewed with {owner_first} in {month}, who agreed with how it is described here.",
        "Supporting evidence is saved on the {share} share under {folder}.",
        "{owner} is the named owner for this item, with a target date of {due}.",
        "We will report progress on this item to the leadership team each month until it is closed.",
        "A similar point was raised in the prior review, so it will get extra attention this cycle.",
        "Information Technology has been briefed and {it_first} has agreed to support the work.",
        "We rate the priority of this item as {rating}, based on likelihood and on the amount of {cust} information involved.",
    ],
    "plan": [
        "Budget for this is included in the FY{fy} plan under {dept}, so no additional approval is needed.",
        "{owner_first} will lead this and report progress at the monthly leadership meeting.",
        "The main dependency is reporting from {lob}, which {it_first} has agreed to support.",
        "We also looked at a conservative case and the conclusion does not change.",
        "The next checkpoint for this item is {due}.",
        "We will review progress after 60 days and adjust if needed.",
        "Working papers are saved on the {share} share under {folder}.",
    ],
    "notes": [
        "{owner_first} presented the background and answered questions from the group.",
        "The group agreed with the direction and asked for an update at the next meeting.",
        "There was discussion about timing and cost. No one objected to moving forward.",
        "{owner} will follow up with the people affected and confirm by {due}.",
        "Supporting material was handed out at the meeting and is saved on the {share} share.",
    ],
    "generic": [
        "Background and supporting detail are saved on the {share} share under {folder}.",
        "{owner_first} can walk anyone through the numbers behind this.",
        "This will be revisited at the next {dept} leadership meeting.",
        "No decision is needed yet, but leadership should be aware.",
        "We will know more by {due} and will update this memo then.",
    ],
}
MEMO_ACTIONS = {
    "findings": ["Confirm remediation owners and target dates", "Report progress to the leadership team", "Schedule a follow-up review"],
    "plan": ["Finalize budget and staffing", "Kick off with the working group", "Deliver the first progress report"],
    "notes": ["Circulate these notes for correction", "Complete the follow-ups listed above", "Add open items to the next agenda"],
    "generic": ["Circulate to department leads", "Collect feedback and questions", "Give an update at the next staff meeting"],
}


def memo_type(title):
    t = title.lower()
    if re.search(r"minutes|notes|committee|session", t):
        return "notes"
    if re.search(r"finding|assessment|audit|review|risk|gap|exam|incident|response|status|inventory|leakage|shrink|fraud|analysis", t):
        return "findings"
    if re.search(r"plan|campaign|strategy|forecast|pipeline|target|acquisition|roadmap|initiative|selection|capital|budget|"
                 r"staffing|hiring|update|readout|pricing|rates|guidelines|allocation|memo|summary|research|award", t):
        return "plan"
    return "generic"


def memo_parties(ctx, r, share, dept, title, date):
    t = title.lower()
    cc = []
    if share == "Executive":
        frm = ctx.cfo if re.search(r"financ|capital|compensation|budget|esop", t) else ctx.ceo
        to = "Board of Directors" if re.search(r"board|trustee|commission|partner|committee|acquisition|capital", t) else "Executive Leadership Team"
        cc = [ctx.assistant["name"]] if ctx.assistant is not ctx.ceo else []
    elif share == "IT":
        frm = ctx.it_lead
        to = "%s; %s" % (ctx.who(ctx.ceo), ctx.who(ctx.cfo))
        cc = [ctx.sysadmin["name"]] if ctx.sysadmin is not ctx.it_lead else []
    else:
        head = ctx.head(dept)
        staff = [e for e in ctx.members(dept) if e is not head and e["hired"] <= date.isoformat()]
        if staff and r.random() < 0.4:
            frm, to = r.choice(staff), ctx.who(head)
            cc = [ctx.manager(head)["name"]] if head is not ctx.ceo else []
        else:
            frm = head
            boss = ctx.manager(head) if head is not ctx.ceo else ctx.ceo
            to = ctx.who(boss) if boss is not head else "Executive Leadership Team"
            cc = [e["name"] for e in r.sample(staff, min(2, len(staff)))]
    return frm, to, cc


def memo_blocks(ctx, r, title, points, share, dept, folder, date, frm, to, cc):
    kind = memo_type(title)
    owners = [e for e in ctx.members(dept) if e["hired"] <= date.isoformat()] or ctx.members(dept) or [ctx.ceo]
    month = "%s %d" % (MONTHS[date.month - 1], date.year)
    intro = {
        "findings": "This memo summarizes the results of the %s completed by %s in %s. It is intended for leadership "
                    "and should not be forwarded outside %s." % (title, dept, month, ctx.name),
        "plan": "This memo sets out the %s for review. It reflects input from %s and Finance, and the figures tie to "
                "the FY%d budget where a budget applies." % (title, dept, ctx.fy),
        "notes": "These are the working notes for %s, prepared %s. They record the main points and the decisions "
                 "taken and are not a verbatim record. Please send corrections to me by the end of the week." %
                 (title, long_date(date)),
        "generic": "This memo provides an update on %s. A short summary is below, followed by detail on each point." % title,
    }[kind]
    confidential = any("confidential" in pt.lower() for pt in points) or share in ("Executive", "HR")
    kv = [("To", to), ("From", ctx.who(frm))]
    if cc:
        kv.append(("CC", "; ".join(cc)))
    kv += [("Date", long_date(date)), ("Re", title)]
    blocks = [P("MEMORANDUM", size=18, color=ctx.color.lstrip("#")), KV(kv), RULE()]
    if confidential:
        blocks.append(P([B("CONFIDENTIAL. "), "Do not copy or forward without the author's permission."], size=9))
    blocks += [P(intro), H("Summary", 2), BUL([sentence(pt) for pt in points]), H("Detail", 2)]
    pool = MEMO_ELAB[kind]
    actions = []
    for i, point in enumerate(points, 1):
        owner = r.choice(owners)
        due = workday(date + dt.timedelta(days=r.randint(21, 110)), forward=True)
        fmt = dict(month=month, owner=owner["name"], owner_first=owner["first"], since=str(date.year - r.randint(1, 3)),
                   rating=r.choice(["High", "Medium", "Medium", "Low"]), cust=ctx.cust_s, due=long_date(due),
                   it_first=ctx.it_lead["first"], fy=ctx.fy, dept=dept, lob=ctx.lob, share=share, folder=folder)
        picks = r.sample(pool, 2)
        blocks.append(P([B("%d. %s" % (i, sentence(point)))], keep=True))
        blocks.append(P(" ".join(s.format(**fmt) for s in picks)))
        actions.append((owner, due))
    blocks.append(H("Next steps", 2))
    rows = []
    for i, action in enumerate(MEMO_ACTIONS[kind]):
        owner, due = actions[i % len(actions)] if actions else (frm, date)
        rows.append([action, owner["name"], us_date(due)])
    blocks.append(TABLE(["Action", "Owner", "Due"], rows, widths=[5, 2.4, 1.4]))
    blocks.append(P("Please contact me directly with questions (%s, %s)." % (frm["email"], ctx.ext(frm))))
    return blocks, confidential


def build_memo(ctx, w, d, dept):
    r = ctx.rng("memo/%s/%s" % (d["share"], d["title"]))
    date = days_ago(ctx, r, 12, 260)
    frm, to, cc = memo_parties(ctx, r, d["share"], dept, d["title"], date)
    blocks, conf = memo_blocks(ctx, r, d["title"], d.get("points") or [], d["share"], dept, d["folder"], date, frm, to, cc)
    rel = "%s/%s.docx" % (safe_name(d["folder"]), safe_name(d["title"]))
    w.docx(rel, d["title"], blocks, frm, date, show_title=False, confidential=conf)
    return rel


def contract_blocks(ctx, r, title, other, date, signer, other_signer, other_title, executed):
    name = title.split(" - ")[0].strip()
    t = name.lower()
    state = {"OH": "Ohio", "TX": "Texas", "CO": "Colorado", "VA": "Virginia", "IA": "Iowa", "SC": "South Carolina",
             "WA": "Washington", "IL": "Illinois", "MO": "Missouri", "ID": "Idaho", "TN": "Tennessee", "OK": "Oklahoma",
             "MI": "Michigan", "UT": "Utah", "GA": "Georgia", "NC": "North Carolina", "KS": "Kansas", "PA": "Pennsylvania",
             "MN": "Minnesota", "NE": "Nebraska", "CA": "California", "FL": "Florida", "NY": "New York",
             "AZ": "Arizona", "WI": "Wisconsin", "IN": "Indiana", "KY": "Kentucky", "OR": "Oregon", "NV": "Nevada",
             "NM": "New Mexico", "MT": "Montana", "AL": "Alabama", "AR": "Arkansas", "LA": "Louisiana",
             "MA": "Massachusetts", "MD": "Maryland", "NJ": "New Jersey", "CT": "Connecticut"}.get(ctx.hq["state"], ctx.hq["state"])
    term_years = r.choice([1, 2, 3, 3, 5])
    other_addr = addr_line(ctx.address(r))
    fee_rows, total = [], 0
    if re.search(r"gift", t):
        specific = [("Gift and payment schedule", "The Donor pledges the amounts shown in Exhibit A, payable on the dates shown. %s will "
                     "apply the gift only to the purposes described in Exhibit A and will provide a written report on its use each year." % ctx.name),
                    ("Recognition", "With the Donor's consent, %s will recognize the gift in its annual report and at the funded location. "
                     "The Donor may ask at any time that the gift remain anonymous." % ctx.name)]
        labels = ["First installment", "Second installment", "Third installment", "Final installment"]
        lo, hi = 25000, 250000
    elif re.search(r"supply|wholesale|distributor|purchase", t):
        specific = [("Orders and pricing", "Products are ordered by written purchase order. Prices are those in Exhibit A and are firm for "
                     "each contract year. Either party may request a price review once a year on 60 days' notice, supported by cost data."),
                    ("Delivery and risk of loss", "Delivery is FOB destination to the location named on the purchase order. Title and risk of "
                     "loss pass on receipt. Shortages and visible damage must be reported within five business days."),
                    ("Warranty", "Seller warrants that products conform to the agreed specifications and are free from defects in material "
                     "and workmanship for twelve months from delivery.")]
        labels = ["Product group A, annual volume commitment", "Product group B, annual volume commitment", "Freight allowance",
                  "Volume rebate at tier 1", "Marketing development funds"]
        lo, hi = 12000, 480000
    elif re.search(r"business associate", t):
        specific = [("Permitted uses and disclosures", "Business Associate may use and disclose protected health information only as needed "
                     "to perform the services for %s and as required by law, and will apply the minimum necessary standard." % ctx.name),
                    ("Safeguards", "Business Associate will maintain administrative, physical and technical safeguards that meet the HIPAA "
                     "Security Rule, including encryption of protected health information in transit and at rest."),
                    ("Reporting", "Business Associate will report any use or disclosure not permitted by this Agreement, and any security "
                     "incident or breach of unsecured protected health information, within five business days of discovery.")]
        labels = ["Monthly service fee", "Per-item processing fee", "Interface maintenance", "After-hours support"]
        lo, hi = 800, 38000
    elif re.search(r"lease|venue|property management|premises", t):
        specific = [("Premises and use", "The premises and the permitted use are described in Exhibit A. The premises will be kept in good "
                     "order and returned in the condition received, ordinary wear excepted."),
                    ("Access and rules", "Each party will follow the building rules, security procedures and insurance requirements "
                     "provided in writing by the other.")]
        labels = ["Base fee", "Service charge", "Security deposit", "Additional hours", "Cleaning fee"]
        lo, hi = 1200, 64000
    else:
        specific = [("Services", "The services, deliverables and service levels are described in Exhibit A and in any statement of work "
                     "signed by both parties. Changes in scope are agreed in writing before the work is done."),
                    ("Personnel and access", "Each party will name a relationship manager. Personnel of one party who are given access "
                     "to the other's systems, including %s, will use named accounts and follow the other party's security policies." % ctx.lob)]
        labels = ["Base annual fee", "Implementation and onboarding", "Per-unit transaction fee", "Hourly rate for out-of-scope work",
                  "Annual support and maintenance"]
        lo, hi = 2500, 180000
    for label in labels[:r.randint(3, len(labels))]:
        amount = r.randrange(lo, hi, 50)
        if "hourly" in label.lower():
            amount = r.randrange(95, 240, 5)
        elif "per-" in label.lower():
            amount = round(r.uniform(0.35, 9.5), 2)
        total += amount
        fee_rows.append([label, usd(amount)])
    regs = and_join(ctx.regs[:3])
    clauses = [
        ("Term", "This Agreement begins on the Effective Date and continues for %d year%s. It then renews for successive one-year terms "
         "unless either party gives written notice of non-renewal at least 90 days before the end of the current term." %
         (term_years, "" if term_years == 1 else "s")),
    ] + specific + [
        ("Fees and payment", "Fees are set out in Exhibit A. Undisputed invoices are payable within 30 days of receipt. Amounts more than "
         "30 days past due bear interest at one percent per month. Each party is responsible for its own taxes."),
        ("Confidentiality", "Each party will hold the other's confidential information in confidence, use it only to perform this "
         "Agreement and disclose it only to personnel and advisers who need to know it and are bound by similar obligations. This "
         "obligation continues for five years after termination, and indefinitely for trade secrets and personal information."),
        ("Data protection and security", "Each party will protect personal information received from the other with safeguards "
         "appropriate to its sensitivity and at least as protective as those required by %s. A party that becomes aware of unauthorized "
         "access to the other's information will notify the other without undue delay, and in any case within 72 hours." % regs),
        ("Insurance", "Each party will carry commercial general liability insurance of at least $1,000,000 per occurrence, workers' "
         "compensation as required by law and cyber liability insurance of at least $2,000,000, and will provide certificates on request."),
        ("Indemnification", "Each party will defend and indemnify the other against third-party claims arising from its negligence, "
         "willful misconduct or breach of this Agreement, subject to prompt notice of the claim and reasonable cooperation."),
        ("Limitation of liability", "Neither party is liable for indirect or consequential damages. Except for the indemnification "
         "and confidentiality obligations, each party's total liability is limited to the fees paid or payable in the twelve months "
         "before the claim arose."),
        ("Termination", "Either party may terminate this Agreement if the other materially breaches it and does not cure the breach "
         "within 30 days of written notice. On termination each party will return or destroy the other's confidential information."),
        ("General", "This Agreement is governed by the laws of the State of %s. It is the entire agreement of the parties on its "
         "subject and may be amended only in a writing signed by both. Neither party may assign it without the other's consent, which "
         "will not be unreasonably withheld. Notices are sent to the addresses above." % state),
    ]
    blocks = [
        P(name.upper(), align="center", size=15, color=ctx.color.lstrip("#")),
        P(["This %s (the \"Agreement\") is entered into as of " % name, B(long_date(date)), " (the \"Effective Date\") between ",
           B(ctx.legal), ", with offices at %s, %s, %s %s (\"%s\"), and " % (ctx.hq["street"], ctx.hq["city"], ctx.hq["state"],
                                                                              ctx.hq["zip"], ctx.c.get("short_name", ctx.name)),
           B(other), ", with offices at %s (\"%s\")." % (other_addr, other.split()[0])]),
        P("The parties agree as follows."),
    ]
    for i, (head, body) in enumerate(clauses, 1):
        blocks.append(P([B("%d. %s. " % (i, head)), body]))
    blocks += [
        P("The parties have signed this Agreement through their authorized representatives."),
        SIG([{"org": ctx.legal, "name": signer["name"], "title": signer["title"], "date": us_date(date) if executed else "",
              "signed": executed},
             {"org": other, "name": other_signer, "title": other_title,
              "date": us_date(date + dt.timedelta(days=r.randint(0, 9))) if executed else "", "signed": executed}]),
        PB(),
        H("Exhibit A: Commercial terms"),
        P("The following terms apply for the first contract year. Amounts are in US dollars."),
        TABLE(["Item", "Amount"], fee_rows, widths=[6, 2]),
        H("Exhibit B: Contacts", 2),
        TABLE(["Party", "Name", "Title", "Email"], [
            [ctx.name, signer["name"], signer["title"], signer["email"]],
            [other, other_signer, other_title, "%s@%s.example" % (slug(other_signer.split()[0])[:1] + slug(other_signer.split()[-1]),
                                                                    slug(other)[:20])]], widths=[3, 2.4, 2.4, 4]),
    ]
    return blocks


def build_contract(ctx, w, d, dept):
    title = d["title"]
    r = ctx.rng("contract/%s/%s" % (d["share"], title))
    other = title.split(" - ", 1)[1].strip() if " - " in title else r.choice(ctx.c.get("partners") or [ctx.business(r)])
    if not re.search(r"\b(Inc|LLC|Co|Corp|Ltd|Foundation|College|Department|Association|Alliance|Council|Group|Center|Hall)\b", other) \
            and other not in (ctx.c.get("partners") or []):
        other = other + ", LLC"
    date = days_ago(ctx, r, 120, 900)
    head = ctx.head(dept)
    signer = r.choice([ctx.ceo, ctx.cfo, head])
    if signer["hired"] > date.isoformat():
        signer = ctx.ceo
    executed = r.random() < 0.6
    blocks = contract_blocks(ctx, r, title, other, date, signer, ctx.person(r),
                             r.choice(["President", "Chief Operating Officer", "Vice President", "General Manager", "Managing Member"]),
                             executed)
    base = "%s/%s" % (safe_name(d["folder"]), safe_name(title))
    if executed:
        rel = base + " (executed).pdf"
        w.pdf(rel, title, blocks, signer, date, letterhead=None, show_title=False, confidential=True,
              creator="Canon iR-ADV C5550", producer="Adobe PSL 1.3e for Canon")
    else:
        rel = base + " DRAFT.docx"
        w.docx(rel, title, blocks, signer, date, show_title=False, confidential=True)
    return rel


# ---------------------------------------------------------------------------- spreadsheets from column names
YESNO = ["Yes", "Yes", "Yes", "No"]
COLUMN_RULES = [
    # exceptions that would otherwise be caught by a broader rule below
    (r"ce hours due", ("int", 0, 24)),
    (r"net due", ("money", 600, 90000)),
    (r"budget hours|scheduled hours", ("int", 180, 1400)),
    # calendar
    (r"^week of$|^week$", ("week",)),
    (r"^month$", ("monthname",)),
    (r"^(mon|tues|wednes|thurs|fri|satur|sun)day$", ("choice", ["Regular schedule", "Regular schedule", "Regular schedule",
                                                                 "Late start", "Assembly schedule", "Early release"])),
    (r"^day$", ("choice", ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])),
    (r"^year allocated$", ("year", -18, -4)),
    (r"replacement year|planned retirement", ("year", 1, 7)),
    (r"^year$|year installed", ("year", -17, -1)),
    (r"^year end$", ("choice", ["12/31", "12/31", "12/31", "6/30", "9/30", "3/31"])),
    (r"^period$", ("period",)),
    (r"departure", ("choice", ["5:30 AM", "6:00 AM", "6:15 AM", "6:45 AM", "7:00 AM", "7:30 AM"])),
    (r"ach file cutoff", ("choice", ["Tuesday 2:00 PM", "Wednesday 2:00 PM", "Thursday 12:00 PM", "Two business days before pay date"])),
    (r"promotion window", ("choice", ["Mar 1 to Mar 31", "May 15 to Jun 30", "Aug 1 to Sep 15", "Nov 1 to Dec 24", "None"])),
    (r"target sprint", ("choice", ["Sprint 41", "Sprint 42", "Sprint 43", "Sprint 44", "Sprint 45"])),
    (r"^cohort$", ("choice", ["Spring {Y}", "Summer {Y}", "Fall {Y}", "Fall {P}", "Spring {P}"])),
    # ageing buckets, then other "days" columns
    (r"^\d+\+? days$|\d+ ?(-|to) ?\d+ days|over \d+ days|^current$|^ar current", ("money", 0, 46000, 0.3)),
    (r"or more days behind|unsupported operating", ("int", 0, 18)),
    (r"fully patched", ("int", 20, 300)),
    (r"days away|restricted days", ("int", 0, 21)),
    (r"days|bench", ("int", 1, 90)),
    # dates
    (r"^last |last changed|oldest entry|closed date|notice served|valuation date|hire date|^date$|kickoff", ("date", -420, -3)),
    (r"^next |due|expires|expiration|lease end|renewal date|closing date|trial date|court date|target completion|target date|"
     r"go-live|destruction date|remittance date|^finish$|delivery date|start date|rate lock|^pickup$|fieldwork start|^start$",
     ("date", 3, 330)),
    # percentages and ratios
    (r"^first \$|^next \$|^over \$", ("pct", 0.004, 0.0125)),
    (r"deposit beta", ("num", 0.15, 0.6, 2)),
    (r"current rate|proposed rate", ("pct", 0.001, 0.046)),
    (r"fuel surcharge", ("pct", 0.08, 0.22)),
    (r"variance %", ("pct", -0.12, 0.12)),
    (r"commission rate|rebate %|contingency|fee %|proposed increase|culls|leavening|sugar %|idle %|labor %|click rate", ("pct", 0.01, 0.12)),
    (r"margin threshold|floor margin", ("pct", 0.14, 0.28)),
    (r"account executive limit", ("pct", 0.05, 0.12)),
    (r"vp limit", ("pct", 0.15, 0.3)),
    (r"margin|markup|open rate|win rate|flour %", ("pct", 0.18, 0.52)),
    (r"loss ratio", ("pct", 0.28, 0.88)),
    (r"utilization|occupancy|availability|^performance$|^quality$|^oee$|accuracy|packout|share of|on-time|% complete|^target$|"
     r"realization|load factor|other ingredients", ("pct", 0.62, 0.99)),
    (r"median ratio", ("num", 0.93, 1.04, 3)),
    (r"coefficient of dispersion", ("num", 6.0, 15.5, 1)),
    (r"^tier \d|multiplier", ("num", 0.32, 0.86, 2)),
    (r"mw$|mva$", ("num", 4.0, 48.0, 1)),
    (r"pickup amps", ("int", 200, 900)),
    (r"time dial", ("num", 0.5, 6.0, 1)),
    (r"balance \(\$m\)", ("num", 8.0, 240.0, 1)),
    (r"lines per order", ("num", 2.1, 8.4, 1)),
    (r"^mpg$", ("num", 6.1, 7.9, 2)),
    # unit prices and pay rates
    (r"cost per mile", ("rate", 1.62, 2.38)),
    (r"per mile", ("rate", 0.48, 0.74)),
    (r"2nd shift premium", ("rate", 0.5, 2.5)),
    (r"fringe", ("rate", 4.0, 19.5)),
    (r"annual contract rate|lowest unit rate", ("rate", 18, 220)),
    (r"bill rate|standard hourly rate|preferred client rate|public sector rate|year \d rate", ("rate", 85, 310)),
    (r"daily rate", ("rate", 900, 2400)),
    (r"hourly|pay rate|base rate|starting wage", ("rate", 17, 58)),
    (r"best available rate|corporate rate", ("rate", 139, 389)),
    (r"contract rate|spot average|carrier cost", ("rate", 780, 3400)),
    (r"per guest|food cost|labor cost", ("rate", 9, 140)),
    (r"per additional page|base fee|^surcharge$", ("rate", 1, 45)),
    (r"per square foot", ("rate", 14, 38)),
    (r"market rent", ("rate", 1050, 2400)),
    (r"monthly rent", ("money", 6500, 42000)),
    (r"list price|promotional price|floor price|average sell price", ("rate", 12, 480)),
    (r"weekly guarantee", ("money", 1100, 1600)),
    (r"sign-on bonus", ("money", 1000, 7500)),
    (r"^zone \d", ("rate", 8, 140)),
    (r"^material$|^labor$|^overhead$|standard cost", ("rate", 4, 120)),
    # larger amounts
    (r"base salary|base draw", ("money", 42000, 240000)),
    (r"projected distribution|capital balance", ("money", 60000, 650000)),
    (r"contract value|commitment|assets under|bid total|direct cost|estimated cost|prior value|new value|price$|written premium|"
     r"earned premium|incurred|total allocated|retired to date|pool amount|annual purchases|purchases ytd|sales forecast|sales mtd|"
     r"net operating income|award amount|budget$|actual|prior year|cost to date|billed to date|spent to date", ("money", 40000, 2400000)),
    (r"general conditions|premium|collected|retained|deposits per ledger|bank balance|ledger balance|pledged|received|ask amount|"
     r"funds to close|earnest money|unbilled amount|unbilled wip|reserve held|distribution|threshold|co-op funds|gross loss|recovered|"
     r"sponsor revenue|quarterly bonus|payout|minimum annual fee|^fee$|^amount$|gross pay|deductions|^balance$|^other$|over or under|"
     r"^total|net loss|net settlement|accrued rebate|variance|^ar ", ("money", 600, 90000)),
    # counts
    (r"billable hours", ("int", 900, 6400)),
    (r"hours used", ("int", 20, 620)),
    (r"unbilled hours", ("int", 4, 220)),
    (r"overtime hours", ("int", 0, 48)),
    (r"hour meter", ("int", 600, 9800)),
    (r"hours or miles|odometer", ("int", 42000, 520000)),
    (r"local hours", ("int", 4, 18)),
    (r"^hours$", ("int", 8, 48)),
    (r"miles of main", ("int", 12, 180)),
    (r"^miles$", ("int", 380, 3200)),
    (r"gallons scheduled", ("int", 600, 3800)),
    (r"^gallons$", ("int", 4000, 96000)),
    (r"sq ft|square feet", ("int", 1800, 42000)),
    (r"net long or short", ("int", -40000, 40000)),
    (r"pounds|weight|bushels|open purchase|open sales|futures", ("int", 1200, 64000)),
    (r"pallet positions", ("int", 2400, 12000)),
    (r"^occupied$", ("int", 1800, 9000)),
    (r"subscribers|cases planned", ("int", 800, 42000)),
    (r"households served", ("int", 60, 900)),
    (r"endpoints|^rooms$|forecast occupied|bins received|batch size", ("int", 30, 420)),
    (r"employees|guests|pieces|returns in|returns out|backlog|qualified sales|^qty$|^units$", ("int", 12, 480)),
    (r"headcount|eligible staff|roster size|physicals|baseline|enrolled|completed|employed at|seat cap|requests|seasonal positions",
     ("int", 6, 48)),
    (r"stops|crew size|room attendants|minutes per room|case pack|commercial minutes", ("int", 6, 24)),
    (r"deputies|minimum staffing|sections|plants|shifts|feeders|spot breaks|shoot days|table hosts|waitlist|holds|leaks|^grade \d|"
     r"open |available units|^cases$|news and weather", ("int", 0, 9)),
    # people
    (r"client approver|^buyer$|^resident$|^trustee$|^fiduciary$|^employee$|^driver$|^lineman|^foreman$", ("person",)),
    (r"^contact$", ("contact",)),
    (r"^partner$", ("emp", "exec")),
    (r"in-charge|analyst|preparer|^officer$|sergeant|program lead|recruiter|^consultant$|advisor|paralegal|attorney|approved by|"
     r"callback by|reconciled by|solicitor|technician|^agent$|^producer$|login owner|account holder|sales manager|loan officer|"
     r"engagement manager|on-call|^backup$|urgent care lead|dispatcher|^editor$|^reporter$|credential owner|^owner$", ("emp", "dept")),
    # organisations
    (r"^client$|^customer$|^account$|^shipper$|^tenant$|^employer group$|^borrower$", ("cust",)),
    (r"beneficiary bank|funding bank|^lender$", ("bank",)),
    (r"title company", ("bizkind", "Title & Escrow")),
    (r"medical carrier", ("choice", ["Lakeshore Health Plan", "Unity Mutual Health", "Pioneer Benefit Trust", "Heartland Select Health"])),
    (r"^funder$", ("choice", ["State housing finance agency", "County community development office", "Regional workforce board",
                              "United Community Fund", "Federal pass-through, state department of commerce"])),
    (r"^grower$", ("bizkind", "Farms")),
    (r"landlord", ("bizkind", "Properties")),
    (r"^contractor$|^agency$", ("bizplain",)),
    (r"vendor|supplier|sponsor|^carrier$", ("biz",)),
    (r"^household$", ("household",)),
    (r"estate or trust|trust or estate", ("estate",)),
    (r"^matter$", ("matter",)),
    # identifiers
    (r"^co number$", ("id", "CO-0##")),
    (r"^case no", ("id", "{Y}-0##")),
    (r"file number", ("id", "RE-{y}-0###")),
    (r"loan number", ("id", "ML-4#####")),
    (r"^load$", ("id", "L-48####")),
    (r"work order", ("id", "WO-5####")),
    (r"part number", ("id", "BW-4###-##")),
    (r"machine id", ("id", "M-1##")),
    (r"^truck$", ("id", "T-2##")),
    (r"^route$", ("id", "R-##")),
    (r"^lot$", ("id", "LOT-{y}-1###")),
    (r"^suite$", ("id", "Suite ##0")),
    (r"household id", ("id", "HH-2####")),
    (r"agency code", ("id", "AG-4####")),
    (r"^feeder$", ("id", "F-1##")),
    (r"ending$", ("id", "x####")),
    (r"^cpt$", ("id", "99###")),
    (r"^control$", ("id", "CC#.#")),
    (r"storage room", ("id", "CA Room #")),
    (r"^unit$", ("unit",)),
    (r"portal address", ("portal",)),
    # places
    (r"^(origin|destination)$", ("place", "citystate")),
    (r"^property$", ("place", "address")),
    (r"^community$", ("place", "community")),
    (r"^(hotel|hotels|venue)$", ("place", "hotel")),
    (r"^substation$", ("place", "substation")),
    (r"^building$", ("place", "building")),
    (r"^county$", ("place", "county")),
    (r"^(district|survey area|economic area)$", ("place", "district")),
    (r"^court$", ("place", "court")),
    (r"^(site|terminal|home terminal|store|branch|location|plant|station)$", ("place", "office")),
    (r"project", ("project",)),
    (r"^resident state$", ("state",)),
    (r"non-resident states", ("choice", ["None", "2 states", "3 states", "5 states", "11 states"])),
    # vocabulary
    (r"approval status", ("choice", ["Approved", "Approved", "Conditional", "Probation", "Approved"])),
    (r"^status$", ("choice", ["Open", "In progress", "Complete", "On hold", "Pending review", "In progress"])),
    (r"^stage$", ("choice", ["Identification", "Qualification", "Cultivation", "Solicitation", "Stewardship"])),
    (r"^result$", ("choice", ["Won", "Lost", "Pending", "Lost", "Won", "No bid"])),
    (r"condition", ("choice", ["Good", "Fair", "Poor", "Good", "Fair"])),
    (r"risk rating", ("choice", ["Pass", "Special mention", "Substandard", "Watch", "Substandard"])),
    (r"probability|impact|likelihood", ("choice", ["Low", "Medium", "High", "Medium"])),
    (r"capacity rating", ("choice", ["$10K to $25K", "$25K to $100K", "$100K to $250K", "$250K to $1M", "$1M+"])),
    (r"rating", ("choice", ["A", "A", "B", "B", "C"])),
    (r"on file|mfa enabled|multi-factor|client notified|housing provided|legal review|deposit received", ("choice", YESNO)),
    (r"payment plan", ("choice", ["None", "Monthly", "None", "10-month", "Semester", "None"])),
    (r"access method", ("choice", ["Site-to-site VPN", "Vendor VPN client", "Remote desktop gateway", "Remote support tool",
                                   "Direct RDP", "Web portal"])),
    (r"access type", ("choice", ["VPN and domain account", "Application login", "Remote desktop", "Database read-only", "Administrator"])),
    (r"shared account", ("choice", ["Yes", "Yes", "No", "Yes, generic vendor login", "No"])),
    (r"credential stored in", ("choice", ["Password manager", "Team spreadsheet", "Engagement workbook", "Consultant laptop",
                                          "Password manager"])),
    (r"pay frequency", ("choice", ["Weekly", "Biweekly", "Semi-monthly", "Biweekly", "Monthly"])),
    (r"frequency|interval", ("choice", ["Monthly", "Quarterly", "Semi-annual", "Annual", "Weekly", "Every 500 hours"])),
    (r"payment terms", ("choice", ["Net 30", "Net 45", "2% 10, Net 30", "Net 60", "Net 30"])),
    (r"^trade$", ("choice", ["Electrical", "Plumbing", "HVAC", "Concrete", "Framing", "Roofing", "Painting", "Landscaping",
                             "Flooring", "Drywall"])),
    (r"classification", ("choice", ["Carpenter", "Laborer", "Electrician", "Operating engineer", "Ironworker", "Cement mason"])),
    (r"purpose", ("choice", ["Estate and gift tax", "Buy-sell agreement", "Litigation support", "Financial reporting",
                             "Sale of business", "Employee stock ownership plan"])),
    (r"^form$", ("choice", ["1041", "1041", "706", "709", "1041-QFT"])),
    (r"collateral", ("choice", ["Real estate", "Equipment", "Accounts receivable and inventory",
                                "Real estate and assignment of rents", "Blanket lien on business assets"])),
    (r"^lines$", ("choice", ["Package, auto, umbrella", "Workers compensation", "Property and general liability",
                             "Package and cyber", "Auto and inland marine"])),
    (r"home time", ("choice", ["Weekly", "Every other weekend", "Daily", "Two weeks out, three days home"])),
    (r"minimum experience", ("choice", ["2 years", "4 years", "6 years", "8 years", "10 years"])),
    (r"renewal options", ("choice", ["One 5-year", "Two 5-year", "None", "One 3-year", "Two 3-year"])),
    (r"concession", ("choice", ["None", "One month free", "$500 off first month", "Waived application fee", "None"])),
    (r"floor plan", ("choice", ["Studio", "1 bed / 1 bath", "2 bed / 1 bath", "2 bed / 2 bath", "3 bed / 2 bath"])),
    (r"^category$", ("choice", ["Apparel", "Footwear", "Equipment", "Accessories", "Seasonal"])),
    (r"fund(ing)? source", ("choice", ["General fund", "Federal grant", "State grant", "Capital reserve", "Private donation",
                                       "Bond proceeds"])),
    (r"retention period", ("choice", ["7 years", "10 years", "7 years", "Permanent", "5 years"])),
    (r"^level$", ("choice", ["Presenting", "Gold", "Silver", "Bronze", "Table"])),
    (r"typical titles|^role$|job title", ("titles",)),
    (r"injury description", ("choice", ["Laceration to left hand", "Lower back strain", "Sprained ankle", "Foreign body in eye",
                                        "Contusion to forearm", "Heat exhaustion"])),
    (r"controller", ("choice", ["5-axis CNC", "3-axis CNC", "4-axis CNC", "CNC lathe control", "Laser CNC"])),
    (r"travel x-y-z", ("choice", ["40 x 20 x 25 in", "64 x 32 x 30 in", "30 x 16 x 20 in", "50 x 25 x 25 in"])),
    (r"relay type", ("choice", ["Overcurrent", "Recloser control", "Differential", "Distance"])),
    (r"^format$", ("choice", ["Country", "News talk", "Classic hits", "Sports", "Adult contemporary"])),
    (r"allergens", ("choice", ["Wheat", "Wheat, milk", "Wheat, soy", "Wheat, egg, milk"])),
    (r"pack size", ("choice", ["12 x 16 oz", "6 x 5 lb", "50 lb bag", "24 x 12 oz", "2,000 lb tote"])),
    (r"^device$", ("choice", ["Transmitter remote control", "Site router", "Audio codec", "UPS", "Tower light monitor"])),
    (r"^system$|systems affected", ("system",)),
    (r"^type$", ("type",)),
    (r"^program$", ("program",)),
    (r"^event$", ("event",)),
    (r"^activity$", ("choice", ["Underground rough-in", "Slab on grade pour", "Steel erection", "Roof deck and membrane",
                                "Exterior framing", "Mechanical rough-in", "Electrical rough-in", "Drywall hang and finish",
                                "Above-ceiling inspection", "Paint and finishes", "Site paving", "Punch list"])),
    (r"^task$", ("choice", ["Lubricate way covers and check coolant", "Replace filters", "Spindle runout check",
                            "Calibrate and verify", "Inspect belts and guards", "Full service per manual", "Safety inspection"])),
    (r"^risk$", ("choice", ["Key person dependency for a critical system", "Data migration quality lower than assumed",
                            "Vendor unable to meet the committed date", "Scope growth without change control",
                            "Insufficient user acceptance time", "Integration partner delays", "Unsupported software in production",
                            "Backups not restorable within the target time"])),
    (r"mitigation", ("choice", ["Cross-train a second owner", "Weekly checkpoint with the sponsor", "Add contingency to the schedule",
                                "Escalate to the steering committee", "Pilot with one site first", "Vendor remediation plan agreed"])),
    (r"constraints", ("choice", ["None", "Waiting on inspection", "Material delivery", "Weather", "Owner decision needed",
                                 "Crane access"])),
    (r"exception", ("choice", ["Review not evidenced for two months", "Access removal later than policy allows",
                               "Shared administrator account in use", "Change approved after deployment",
                               "Alert not triaged within the target time"])),
    (r"customer commitment", ("choice", ["None", "Committed in renewal", "Named in contract", "Verbal only", "None"])),
    (r"description", ("describe",)),
    (r"notes", ("choice", ["", "", "See file", "Confirmed by phone", "Updated this month", "Pending documents", ""])),
]
_COMPILED_RULES = [(re.compile(rx), spec) for rx, spec in COLUMN_RULES]
NUMERIC_KINDS = ("money", "rate", "pct", "num", "int")
NO_TOTAL = re.compile(r"fee schedule|rate|price|pricing|pay grade|commission plan|matrix|guide|card|costing|scorecard|strategy|"
                      r"lease|inventory|roster|position|study|packages|capability", re.I)


def classify_column(header, title, index, has_labels):
    h = header.lower().strip()
    t = title.lower()
    if h == "owner" and re.search(r"owner distribution|property", t):
        return ("cust",)
    if h in ("contractor", "borrower") and re.search(r"payroll|mortgage", t):
        return ("person",)
    if h == "limit" or h.endswith(" limit"):
        return ("pct", 0.05, 0.3) if "discount" in t else ("money", 2500, 250000)
    for rx, spec in _COMPILED_RULES:
        if rx.search(h):
            return spec
    if index > 0 and has_labels:
        if re.search(r"scorecard|quality|compliance", t):
            return ("pct", 0.55, 0.97)
        if re.search(r"recurring revenue", t):
            return ("money", 800, 14000)
        if re.search(r"fee|price|pricing|revenue|cost|comparison|rent|rate", t):
            return ("rate", 18, 260)
        return ("int", 2, 140)
    return ("choice", ["Confirmed", "Pending", "Not applicable", "See notes", "Confirmed"])


class SheetFiller(object):
    """Fills a profile-defined spreadsheet with values that suit each column name."""

    def __init__(self, ctx, r, title, dept):
        self.ctx, self.r, self.title, self.dept = ctx, r, title, dept
        self.t = title.lower()

    def _unique(self, pool, n):
        pool = list(pool)
        if len(pool) >= n:
            return self.r.sample(pool, n)
        return [self.r.choice(pool) for _ in range(n)] if pool else [""] * n

    def _id(self, template):
        r, today = self.r, self.ctx.today
        text = template.replace("{Y}", str(today.year)).replace("{y}", "%02d" % (today.year % 100))
        return "".join(str(r.randint(0, 9)) if ch == "#" else ch for ch in text)

    def _place(self, kind, n):
        ctx, r = self.ctx, self.r
        cities = [c for c, _s, _z in ctx.builder.places]
        state = ctx.hq["state"]
        words = r.sample(pools.BIZ_A, min(len(pools.BIZ_A), n))
        if kind == "citystate":
            return ["%s, %s" % (r.choice(cities), state) for _ in range(n)]
        if kind == "address":
            return [ctx.address(r)["street"].split(",")[0] for _ in range(n)]
        if kind == "community":
            return self._unique(["%s %s" % (wd, r.choice(["Commons", "Landing", "Flats", "Pointe", "Village", "Crossing"]))
                                 for wd in words], n)
        if kind == "hotel":
            return self._unique(["The %s %s" % (wd, r.choice(["Inn", "Hotel", "House", "Lodge"])) for wd in words], n)
        if kind == "substation":
            return self._unique(["%s Substation" % c for c in cities] + ["%s Substation" % wd for wd in words], n)
        if kind == "building":
            return self._unique(["Building %s" % ch for ch in "ABCDEFGH"], n)
        if kind == "county":
            return ["%s County" % r.choice(words) for _ in range(n)]
        if kind == "district":
            return self._unique(["District %d" % i for i in range(1, 9)], n)
        if kind == "court":
            return ["%s County %s Court" % (r.choice(words), r.choice(["Circuit", "District", "Probate", "Superior"])) for _ in range(n)]
        return [r.choice(ctx.offices) for _ in range(n)]

    def column(self, spec, n, first):
        ctx, r, kind = self.ctx, self.r, spec[0]
        today = ctx.today
        if kind == "week":
            start = today - dt.timedelta(days=today.weekday() + 7 * (n // 2))
            return [start + dt.timedelta(days=7 * i) for i in range(n)]
        if kind == "monthname":
            return [MONTHS[(today.month - 1 - (n - i)) % 12] for i in range(n)]
        if kind == "choice":
            pool = [c.replace("{Y}", str(today.year)).replace("{P}", str(today.year - 1)) for c in spec[1]]
            if first and len(set(pool)) >= n:
                seen = []
                for c in pool:
                    if c not in seen:
                        seen.append(c)
                return seen[:n]
            return [r.choice(pool) for _ in range(n)]
        if kind == "year":
            return [today.year + r.randint(spec[1], spec[2]) for _ in range(n)]
        if kind == "period":
            out = []
            for _ in range(n):
                start = dt.date(today.year - r.randint(0, 1), r.choice([1, 7, 10]), 1)
                out.append("%s to %s" % (us_date(start), us_date(add_months(start, 12) - dt.timedelta(days=1))))
            return out
        if kind == "date":
            vals = [today + dt.timedelta(days=r.randint(spec[1], spec[2])) for _ in range(n)]
            return sorted(vals) if first else vals
        if kind == "money":
            zero = spec[3] if len(spec) > 3 else 0
            out = []
            for _ in range(n):
                if zero and r.random() < zero:
                    out.append(0.0)
                    continue
                v = spec[1] + (spec[2] - spec[1]) * r.random() ** 1.8
                out.append(float(round(v, -2)) if spec[2] > 20000 else round(v, 2))
            return out
        if kind == "rate":
            return [round(r.uniform(spec[1], spec[2]), 2) for _ in range(n)]
        if kind == "pct":
            return [round(r.uniform(spec[1], spec[2]), 4) for _ in range(n)]
        if kind == "num":
            return [round(r.uniform(spec[1], spec[2]), spec[3]) for _ in range(n)]
        if kind == "int":
            return [r.randint(spec[1], spec[2]) for _ in range(n)]
        if kind == "person":
            return self._unique(sorted({ctx.person(r) for _ in range(n * 2)}), n)
        if kind == "contact":
            return ["%s, %s" % (ctx.person(r), ctx.phone(r)) for _ in range(n)]
        if kind == "emp":
            pool = [e for e in ctx.emps if e["is_executive"]] if spec[1] == "exec" else ctx.members(self.dept)
            pool = [e["name"] for e in (pool or ctx.emps)]
            return self._unique(pool, n) if first else [r.choice(pool) for _ in range(n)]
        if kind == "cust":
            pool = [c["display_name"] for c in ctx.customers]
            return self._unique(pool, n)
        if kind == "bank":
            pool = ctx.other_banks + [ctx.bank["name"]]
            return [r.choice(pool) for _ in range(n)]
        if kind == "bizkind":
            return self._unique(["%s %s" % (wd, spec[1]) for wd in pools.BIZ_A], n)
        if kind == "biz":
            partners = list(ctx.c.get("partners") or [])
            names = partners + [ctx.business(r) for _ in range(n)]
            return self._unique(names[:max(n, len(partners))], n) if first else [r.choice(names) for _ in range(n)]
        if kind == "bizplain":
            return [ctx.business(r) for _ in range(n)]
        if kind == "describe":
            return self.descriptions(n)
        if kind == "household":
            return self._unique(sorted({"%s household" % r.choice(pools.LAST) for _ in range(n * 3)}), n)
        if kind == "estate":
            return [r.choice(["Estate of %s", "%s Family Trust", "%s Irrevocable Trust", "%s Revocable Living Trust"]) %
                    (ctx.person(r) if i % 4 == 0 else r.choice(pools.LAST)) for i in range(n)]
        if kind == "matter":
            return ["%s v. %s" % (r.choice(pools.LAST), ctx.business(r)) if r.random() < 0.5 else
                    "%s: %s" % (r.choice(ctx.customers)["display_name"], r.choice(["general counsel", "lease dispute", "asset purchase",
                                                                                 "employment matter", "contract review"]))
                    for _ in range(n)]
        if kind == "id":
            return self._unique(sorted({self._id(spec[1]) for _ in range(n * 4)}), n)
        if kind == "unit":
            if "price" in self.t:
                return [r.choice(["per user per month", "per site per month", "per device per month", "per year"]) for _ in range(n)]
            if re.search(r"delinquen|rent|lease|evict", self.t):
                return self._unique(sorted({"#%d%02d" % (r.randint(1, 4), r.randint(1, 24)) for _ in range(n * 4)}), n)
            return self._unique(sorted({"%s-%d" % (r.choice(["T", "EQ", "TR", "V"]), r.randint(100, 899)) for _ in range(n * 4)}), n)
        if kind == "portal":
            return ["https://agents.%s.example/login" % slug(r.choice(pools.BIZ_A)) for _ in range(n)]
        if kind == "place":
            return self._place(spec[1], n)
        if kind == "project":
            things = ["office renovation", "roof replacement", "phase 2 buildout", "parking lot resurfacing", "HVAC replacement",
                      "system upgrade", "lobby refresh", "tenant improvement", "site expansion", "lighting retrofit"]
            return self._unique(["%s %s" % (c, th) for c in ctx.offices for th in things], n)
        if kind == "state":
            return [ctx.hq["state"]] * n
        if kind == "titles":
            titles = next(d for d in ctx.depts if d["name"] == self.dept)["titles"] if self.dept in ctx.dept_names else ["Staff"]
            return [r.choice(titles) for _ in range(n)]
        if kind == "system":
            pool = [ctx.lob, "Email", "File server", "%s portal" % ctx.p["portal"]["name"], "Phone system", "Payroll", "Accounting"]
            return self._unique(pool, n) if first else [r.choice(pool) for _ in range(n)]
        if kind == "type":
            if re.search(r"fleet|equipment|vehicle|tractor|trailer|pm sched", self.t):
                pool = ["Tractor", "Dry van trailer", "Reefer trailer", "Pickup", "Service truck", "Forklift"]
            elif "machine" in self.t:
                pool = ["Vertical mill", "Horizontal mill", "Turning center", "Swiss lathe", "Laser", "Press brake"]
            else:
                pool = ["Standard", "Priority", "Recurring", "One-time"]
            return [r.choice(pool) for _ in range(n)]
        if kind == "program":
            pool = (["Conventional 30-year fixed", "FHA", "VA", "Conventional 15-year fixed", "Jumbo"] if "mortgage" in self.t else
                    ["Annual volume rebate", "Growth incentive", "Marketing development fund", "Early pay discount"])
            return [r.choice(pool) for _ in range(n)]
        if kind == "event":
            if re.search(r"trial|deadline|docket|calendar", self.t):
                pool = ["Discovery cutoff", "Dispositive motions due", "Mediation", "Pretrial conference", "Expert disclosures",
                        "Motion hearing"]
                return [r.choice(pool) for _ in range(n)]
            return ["%s %s" % (r.choice(pools.LAST), r.choice(["wedding", "rehearsal dinner", "anniversary dinner"])) if r.random() < 0.5
                    else "%s %s" % (ctx.business(r).rsplit(" ", 1)[0], r.choice(["annual meeting", "sales conference", "holiday party",
                                                                                 "awards banquet"])) for _ in range(n)]
        raise ValueError("unhandled column kind %r" % (kind,))

    LABEL_TEXT = {
        "99213": "Office visit, established patient, low complexity", "99214": "Office visit, established patient, moderate complexity",
        "99396": "Preventive visit, established patient, age 40 to 64", "36415": "Routine venipuncture",
        "80053": "Comprehensive metabolic panel", "71046": "Chest X-ray, two views", "99203": "Office visit, new patient",
        "CC6.1": "Logical access security measures", "CC6.2": "User registration and authorization",
        "CC6.3": "Role-based access and least privilege", "CC7.2": "Monitoring for anomalies and security events",
        "CC8.1": "Change management", "CC7.3": "Evaluation of security events", "CC9.2": "Vendor and business partner risk",
    }

    def descriptions(self, n):
        r = self.r
        if self.labels and all(str(lb) in self.LABEL_TEXT for lb in self.labels):
            return [self.LABEL_TEXT[str(lb)] for lb in self.labels]
        if re.search(r"equipment|vehicle|fleet", self.t):
            pool = ["3/4-ton pickup, crew cab", "Skid steer loader", "Scissor lift, 26 ft", "Flatbed trailer, 20 ft",
                    "Telehandler, 8,000 lb", "Mini excavator", "Service body truck", "Towable air compressor",
                    "Cargo van", "Forklift, 5,000 lb", "Dump trailer, 14 ft", "Light tower"]
        elif re.search(r"change order", self.t):
            pool = ["Owner-requested finish upgrade", "Unforeseen underground utility conflict", "Added data drops per tenant",
                    "Revised door hardware schedule", "Structural steel revision per engineer", "Additional fire caulking",
                    "Weather delay, general conditions", "Deleted casework, credit", "Added exterior lighting"]
        else:
            pool = ["Per approved request", "Scope change requested by the client", "Annual renewal", "Carried over from prior period",
                    "Correction to original entry", "Supporting documents attached", "Priority request from management",
                    "Condition found during routine review"]
        return [r.choice(pool) for _ in range(n)]

    def build(self, columns, row_labels):
        ctx, r = self.ctx, self.r
        self.labels = list(row_labels or [])
        has_labels = bool(row_labels)
        specs = [classify_column(c, self.title, i, has_labels) for i, c in enumerate(columns)]
        if has_labels:
            n = len(row_labels)
        else:
            first = specs[0][0]
            n = 14 if first == "week" else 50 if "top 50" in self.t else r.randint(18, 40) if first == "date" else r.randint(12, 34)
            if first == "emp":
                pool = [e for e in ctx.emps if e["is_executive"]] if specs[0][1] == "exec" else ctx.members(self.dept)
                n = max(3, min(n, len(pool) or 3))
        cols = []
        for i, spec in enumerate(specs):
            if i == 0 and has_labels:
                cols.append(list(row_labels))
            else:
                cols.append(self.column(spec, n, i == 0))
        self.derive([c.lower().strip() for c in columns], specs, cols, n)
        formats = [None] * len(columns)
        for i, spec in enumerate(specs):
            if i == 0 and has_labels:
                continue
            formats[i] = {"money": "money", "rate": "money", "pct": "pct", "int": "int", "date": "date", "week": "date"}.get(spec[0])
            if spec[0] == "num":
                formats[i] = {1: "num1", 2: "num2", 3: "num3"}.get(spec[3], "num2")
        rows = [[cols[c][i] for c in range(len(columns))] for i in range(n)]
        money_cols = {i for i, sp in enumerate(specs) if sp[0] == "money" and not (i == 0 and has_labels)}
        if money_cols and n >= 3 and not NO_TOTAL.search(self.title):
            rows.append(total_row("Total", len(columns), 2, n + 1, money_cols, rows, fmt="money"))
        return rows, formats

    def derive(self, heads, specs, cols, n):
        """Make related columns agree (totals, variances, net amounts, running backlogs)."""
        r = self.r
        idx = {h: i for i, h in enumerate(heads)}

        def has(*names):
            return all(nm in idx for nm in names)

        def col(name):
            return cols[idx[name]]

        def set_col(name, values, spec=None):
            cols[idx[name]] = values
            if spec:
                specs[idx[name]] = spec

        if has("start", "finish"):
            set_col("finish", [s + dt.timedelta(days=r.randint(2, 15)) for s in col("start")])
        if has("gross pay"):
            rate = next((nm for nm in ("pay rate", "base rate", "rate per mile") if nm in idx), None)
            qty = "miles" if rate == "rate per mile" else "hours"
            if rate and qty in idx:
                fringe = col("fringe") if "fringe" in idx else [0] * n
                set_col("gross pay", [round(q * (p + f), 2) for q, p, f in zip(col(qty), col(rate), fringe)])
        if has("gross pay", "deductions", "net settlement"):
            set_col("deductions", [round(g * r.uniform(0.04, 0.16), 2) for g in col("gross pay")])
            set_col("net settlement", [round(g - d, 2) for g, d in zip(col("gross pay"), col("deductions"))])
        if has("gross loss", "recovered", "net loss"):
            set_col("recovered", [round(g * r.uniform(0.1, 0.7), 2) for g in col("gross loss")])
            set_col("net loss", [round(g - c, 2) for g, c in zip(col("gross loss"), col("recovered"))])
        if has("premium collected", "commission retained", "net due carrier"):
            set_col("commission retained", [round(p * r.uniform(0.1, 0.17), 2) for p in col("premium collected")])
            set_col("net due carrier", [round(p - c, 2) for p, c in zip(col("premium collected"), col("commission retained"))])
        if has("net operating income", "reserve held", "distribution"):
            set_col("reserve held", [round(v * r.uniform(0.04, 0.1), -2) for v in col("net operating income")])
            set_col("distribution", [v - h for v, h in zip(col("net operating income"), col("reserve held"))])
        if has("material", "labor", "overhead", "standard cost"):
            std = [round(a + b + c, 2) for a, b, c in zip(col("material"), col("labor"), col("overhead"))]
            set_col("standard cost", std)
            if has("average sell price"):
                set_col("average sell price", [round(v * r.uniform(1.18, 1.62), 2) for v in std])
        if has("availability", "performance", "quality", "oee"):
            set_col("oee", [round(a * b * c, 4) for a, b, c in zip(col("availability"), col("performance"), col("quality"))])
        if has("miles", "gallons", "mpg"):
            set_col("gallons", [int(m * 40 / g) for m, g in zip(col("miles"), col("mpg"))])
            set_col("miles", [m * 40 for m in col("miles")])
        if has("earned premium", "incurred losses", "loss ratio"):
            set_col("incurred losses", [float(round(e * lr, -2)) for e, lr in zip(col("earned premium"), col("loss ratio"))])
        if has("pay rate", "bill rate", "markup"):
            set_col("bill rate", [round(p * r.uniform(1.32, 1.68), 2) for p in col("pay rate")])
            set_col("markup", [round(b / p - 1, 4) for b, p in zip(col("bill rate"), col("pay rate"))])
        if has("returns in", "returns out", "backlog"):
            run, out = r.randint(40, 160), []
            for a, b in zip(col("returns in"), col("returns out")):
                run = max(0, run + a - b)
                out.append(run)
            set_col("backlog", out)
        if has("purchases ytd", "rebate %", "accrued rebate"):
            set_col("accrued rebate", [round(p * q, 2) for p, q in zip(col("purchases ytd"), col("rebate %"))])
        if has("total allocated", "retired to date", "balance"):
            set_col("retired to date", [float(round(a * r.uniform(0.1, 0.9), -2)) for a in col("total allocated")])
            set_col("balance", [a - b for a, b in zip(col("total allocated"), col("retired to date"))], ("money", 0, 1e9))
        if has("pledged", "received"):
            set_col("received", [round(p * r.choice([0, 0.5, 1, 1, 1]), 2) for p in col("pledged")])
        if has("budget", "spent to date"):
            set_col("spent to date", [float(round(b * r.uniform(0.05, 1.04), -2)) for b in col("budget")])
        if has("contract value", "cost to date", "billed to date", "% complete"):
            set_col("cost to date", [float(round(v * p * 0.9, -2)) for v, p in zip(col("contract value"), col("% complete"))])
            set_col("billed to date", [float(round(v * p * r.uniform(0.94, 1.08), -2)) for v, p in zip(col("contract value"), col("% complete"))])
            if has("over or under billed"):
                set_col("over or under billed", [float(round(b - v * p, -2)) for b, v, p in
                                                 zip(col("billed to date"), col("contract value"), col("% complete"))])
        if has("prior value", "new value"):
            set_col("new value", [float(round(v * r.uniform(1.02, 1.19), -2)) for v in col("prior value")])
        if has("pallet positions", "occupied", "utilization %"):
            set_col("occupied", [int(p * u) for p, u in zip(col("pallet positions"), col("utilization %"))])
        if has("budget", "actual", "variance %"):
            set_col("actual", [float(round(b * r.uniform(0.9, 1.1), -2)) for b in col("budget")])
            set_col("variance %", [round(a / b - 1, 4) if b else 0 for a, b in zip(col("actual"), col("budget"))])
        if has("direct cost", "general conditions", "bid total"):
            set_col("general conditions", [float(round(d * r.uniform(0.05, 0.09), -2)) for d in col("direct cost")])
            cont = col("contingency %") if "contingency %" in idx else [0.03] * n
            fee = col("fee %") if "fee %" in idx else [0.04] * n
            set_col("bid total", [float(round((d + g) * (1 + c + f), -2)) for d, g, c, f in
                                  zip(col("direct cost"), col("general conditions"), cont, fee)])
        for name in ("variance",):
            if name in idx and idx[name] >= 2 and specs[idx[name] - 1][0] == "money" and specs[idx[name] - 2][0] == "money":
                a, b = cols[idx[name] - 2], cols[idx[name] - 1]
                b = [x if r.random() < 0.85 else round(x + r.choice([-1, 1]) * r.uniform(5, 900), 2) for x in a]
                cols[idx[name] - 1] = b
                set_col(name, [round(y - x, 2) for x, y in zip(a, b)])
        for name in ("total", "total monthly"):
            if name in idx:
                j = idx[name] - 1
                parts = []
                while j >= 0 and specs[j][0] == "money":
                    parts.append(cols[j])
                    j -= 1
                if len(parts) >= 2:
                    set_col(name, [round(sum(vals), 2) for vals in zip(*parts)])


def build_spreadsheet(ctx, w, d, dept):
    title = d["title"]
    r = ctx.rng("sheet/%s/%s" % (d["share"], title))
    date = days_ago(ctx, r, 2, 150)
    rows, formats = SheetFiller(ctx, r, title, dept).build(d["columns"], d.get("row_labels") or [])
    author = ctx.pick(r, dept, before=date)
    rel = "%s/%s.xlsx" % (safe_name(d["folder"]), safe_name(title))
    w.xlsx(rel, [{"name": title, "columns": d["columns"], "rows": rows, "formats": formats}], author, date, title=title)
    return rel


def customer_export_table(ctx, r, title, date):
    """Header, rows and formats for an export of customer records, with extra columns that suit the title."""
    t = title.lower()
    fields = ctx.p["portal"]["customer"]["fields"]
    n = r.randint(50, min(400, len(ctx.customers)))
    people = sorted(r.sample(ctx.customers, n), key=lambda c: (c["last"], c["first"]))
    any_biz = any(c["type"] == "business" for c in people)
    all_biz = all(c["type"] == "business" for c in people)
    tax_label = "EIN" if all_biz else "SSN / EIN" if any_biz else "SSN"
    with_card = bool(re.search(r"balance|aging|order|payment|billing|autopay|donor|member|rent|guest|arrival|renew|account|return", t)) \
        or r.random() < 0.35
    header = [ctx.cust_id_label] + (["Company"] if any_biz else []) + ["Last name", "First name", "Date of birth", tax_label,
                                                                       "Email", "Phone", "Street", "City", "State", "ZIP"]
    header += [f["label"] for f in fields] + ["%s since" % ctx.cust_s.capitalize()]
    staff = [e["name"] for e in ctx.emps if e["department"] not in STANDARD_DEPTS] or [e["name"] for e in ctx.emps]
    if re.search(r"aging|balance|delinquen|receivable|shortage|escheat|dormant", t):
        extra, mode = ["Current", "31-60 days", "61-90 days", "Over 90 days", "Total balance", "Last payment"], "aging"
    elif re.search(r"renew|expir", t):
        extra, mode = ["Renewal date", "Annual amount", "Assigned to"], "renew"
    elif re.search(r"arrival|in-house|guest|registration|gala", t):
        extra, mode = ["Date", "Confirmation", "Amount", "Status"], "booking"
    elif re.search(r"order|backlog|return|backorder", t):
        extra, mode = ["Order number", "Order date", "Order total", "Status"], "order"
    else:
        extra, mode = ["Last activity", "Status", "Assigned to"], "plain"
    header += extra
    if with_card:
        header += ["Card type", "Card number", "Card exp"]
    rows = []
    for c in people:
        a = c["address"]
        row = [c["customer_no"]] + ([c["company_name"] or ""] if any_biz else []) + [
            c["last"], c["first"], dt.date.fromisoformat(c["dob"]) if c["dob"] else None, c["tax_id"], c["email"], c["phone"],
            a["street"], a["city"], a["state"], a["zip"]]
        row += [c["fields"].get(f["key"], "") for f in fields] + [dt.date.fromisoformat(c["created"])]
        if mode == "aging":
            buckets = [round(r.uniform(20, 2400), 2) if r.random() < p else 0.0 for p in (0.7, 0.3, 0.18, 0.12)]
            row += buckets + [round(sum(buckets), 2), date - dt.timedelta(days=r.randint(3, 200))]
        elif mode == "renew":
            row += [date + dt.timedelta(days=r.randint(1, 60)), round(r.uniform(240, 9800), 2), r.choice(staff)]
        elif mode == "booking":
            row += [date + dt.timedelta(days=r.randint(-3, 14)), "%s%05d" % (r.choice("ABCDEFGHJK"), r.randint(0, 99999)),
                    round(r.uniform(60, 2400), 2), r.choice(["Confirmed", "Confirmed", "Paid", "Pending", "Cancelled"])]
        elif mode == "order":
            row += ["SO-%06d" % r.randint(100000, 999999), date - dt.timedelta(days=r.randint(0, 90)),
                    round(r.uniform(35, 12800), 2), r.choice(["Open", "Shipped", "Backordered", "Open", "On hold"])]
        else:
            row += [date - dt.timedelta(days=r.randint(0, 240)), r.choice(["Active", "Active", "Active", "Inactive", "Pending"]),
                    r.choice(staff)]
        if with_card:
            row += [c["card"]["brand"], c["card"]["number"], c["card"]["exp"]] if r.random() < 0.6 else ["", "", ""]
        rows.append(row)
    formats = [None] * len(header)
    for i, h in enumerate(header):
        if h in ("Current", "31-60 days", "61-90 days", "Over 90 days", "Total balance", "Annual amount", "Amount", "Order total"):
            formats[i] = "money"
        elif h in ("Card number", "ZIP", "Card exp", tax_label):
            formats[i] = "text"
    return header, rows, formats


def build_customer_export(ctx, w, d, dept):
    title = d["title"]
    r = ctx.rng("export/%s/%s" % (d["share"], title))
    date = days_ago(ctx, r, 1, 75)
    header, rows, formats = customer_export_table(ctx, r, title, date)
    author = ctx.pick(r, dept, before=date, executives=False)
    stamp = date.strftime("%Y-%m-%d")
    if r.random() < 0.35:
        rel = "%s/%s %s.csv" % (safe_name(d["folder"]), safe_name(title), stamp)
        w.csv(rel, header, [[us_date(v) if isinstance(v, dt.date) else v for v in row] for row in rows], date)
    else:
        rel = "%s/%s %s.xlsx" % (safe_name(d["folder"]), safe_name(title), stamp)
        w.xlsx(rel, [{"name": "Export", "columns": header, "rows": rows, "formats": formats,
                      "preamble": preamble(ctx, title, "Exported from %s on %s by %s" % (ctx.lob, us_date(date), author["sam"]))}],
               author, date, title=title)
    return rel


PROFILE_BUILDERS = {"policy": build_policy, "memo": build_memo, "spreadsheet": build_spreadsheet,
                    "contract": build_contract, "customer_export": build_customer_export}


def build_profile_documents(ctx, out, shares=None):
    """Expand every document listed in the industry profile. Returns {share: [relative paths]}."""
    written = {}
    for d in ctx.p["internal"]["documents"]:
        if shares is not None and d["share"] not in shares:
            continue
        dept = ctx.share_dept.get(d["share"], "Executive")
        rel = PROFILE_BUILDERS[d["kind"]](ctx, Writer(ctx, out, d["share"]), d, dept)
        written.setdefault(d["share"], []).append(rel)
    return written


# ============================================================================ shared pieces for the generic content
NO_STATE_TAX = ("TX", "FL", "WA", "TN", "NV", "SD", "WY", "AK", "NH")
STATE_NAMES = {"OH": "Ohio", "TX": "Texas", "CO": "Colorado", "VA": "Virginia", "IA": "Iowa", "SC": "South Carolina",
               "WA": "Washington", "IL": "Illinois", "MO": "Missouri", "ID": "Idaho", "TN": "Tennessee", "OK": "Oklahoma",
               "MI": "Michigan", "UT": "Utah", "GA": "Georgia", "NC": "North Carolina", "KS": "Kansas", "PA": "Pennsylvania",
               "MN": "Minnesota", "NE": "Nebraska", "CA": "California", "FL": "Florida", "NY": "New York", "AZ": "Arizona",
               "WI": "Wisconsin", "IN": "Indiana", "KY": "Kentucky", "OR": "Oregon", "NV": "Nevada", "NM": "New Mexico",
               "MT": "Montana", "AL": "Alabama", "AR": "Arkansas", "LA": "Louisiana", "MA": "Massachusetts",
               "MD": "Maryland", "NJ": "New Jersey", "CT": "Connecticut", "MS": "Mississippi", "ND": "North Dakota",
               "SD": "South Dakota", "WV": "West Virginia", "WY": "Wyoming", "ME": "Maine", "NH": "New Hampshire",
               "VT": "Vermont", "RI": "Rhode Island", "DE": "Delaware", "HI": "Hawaii", "AK": "Alaska"}
SS_WAGE_BASE = 176100.0
MEDICAL_PLANS = [("Waived", 0.0), ("PPO Employee", 86.50), ("PPO Employee + Spouse", 212.00), ("PPO Family", 298.50),
                 ("HDHP Employee", 41.00), ("HDHP Family", 176.25), ("PPO Employee + Children", 188.00)]


class Secrets(object):
    """The answer key: every credential planted in a generated file."""

    def __init__(self, source):
        self.source, self.items = source, []

    def add(self, share, path, reveals, system=None, username=None, password=None, real=True, encoding="plain",
            stored_as=None, member=None):
        """Record one planted credential. Every value is a plain scalar so the file reads easily.

        ``share``/``path`` name the file (``member`` a file inside it when it is an archive). The password is in
        the file as written unless ``stored_as`` gives the literal that appears instead (``encoding`` says how it
        was derived). ``real`` is False for invented logins that open nothing on the range."""
        self.items.append({"source": self.source, "share": share, "path": path, "member": member, "system": system,
                           "username": username, "password": password, "reveals": reveals, "real": bool(real),
                           "encoding": encoding, "stored_as": stored_as})


def write_secrets(path, source, items, co):
    """Merge one builder's secrets into the answer key file (entries from other builders are kept)."""
    if path is None or path is False:
        return None
    path = pathlib.Path(path)
    kept = []
    if path.exists():
        try:
            kept = [s for s in json.loads(path.read_text()).get("secrets", []) if s.get("source") != source]
        except (ValueError, AttributeError):
            kept = []
    doc = {"instance_id": co["meta"]["instance_id"], "company": co["company"]["name"],
           "note": "Answer key for the credentials planted in generated documents. Keep this file off the range.",
           "secrets": sorted(kept + list(items), key=lambda s: (s["source"], s.get("share") or "", s["path"],
                                                               s.get("system") or "", s.get("username") or ""))}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return str(path)


def role(ctx, dept, pattern, exclude=()):
    """The first member of a department whose title matches, falling back to a non-executive member."""
    members = ctx.members(dept) or [ctx.ceo]
    for e in members:
        if re.search(pattern, e["title"], re.I) and e["sam"] not in exclude:
            return e
    rest = [e for e in members if e["sam"] not in exclude and not e["is_executive"]] or members
    return rest[0]


def asof(ctx, e, date, dept=None):
    """``e`` if they had been hired by ``date``, otherwise whoever in the department had."""
    if e["hired"] <= date.isoformat():
        return e
    return ctx.author(dept or e["department"], date)


def sheet(name, columns, rows, formats=None, sums=(), pre=None, label="Total", widths=None, **kw):
    """A worksheet dict, optionally with a totals row of SUM formulas."""
    pre = pre or []
    rows = [list(r) for r in rows]
    if sums and rows:
        first = len(pre) + 2
        fm = list(formats or []) + [None] * (len(columns) - len(formats or []))
        rows.append(total_row(label, len(columns), first, first + len(rows) - 1, set(sums), rows,
                              [f or "money" for f in fm]))
    sh = {"name": name, "columns": columns, "rows": rows, "formats": formats, "preamble": pre}
    if widths:
        sh["widths"] = widths
    sh.update(kw)
    return sh


def memo_head(ctx, to, frm, date, subject, cc=None, confidential=False):
    kv = [("To", to), ("From", ctx.who(frm) if isinstance(frm, dict) else frm)]
    if cc:
        kv.append(("CC", cc))
    kv += [("Date", long_date(date)), ("Re", subject)]
    blocks = [P("MEMORANDUM", size=18, color=ctx.color.lstrip("#")), KV(kv), RULE()]
    if confidential:
        blocks.append(P([B("CONFIDENTIAL. "), "Do not copy or forward without the author's permission."], size=9))
    return blocks


def docx_letterhead(ctx):
    hq = ctx.hq
    return [P([B(ctx.legal)], align="center", size=14, color=ctx.color.lstrip("#")),
            P("%s  |  %s, %s %s  |  %s" % (hq["street"], hq["city"], hq["state"], hq["zip"], hq.get("phone", "")),
              align="center", size=9), RULE()]


def letter(date, to_lines, salutation, paras, name, title, org=None, re_line=None, closing="Sincerely,", signed=True,
           cc=None):
    blocks = [P(long_date(date)), P("\n".join(to_lines))]
    if re_line:
        blocks.append(P([B("Re: " + re_line)]))
    blocks.append(P(salutation))
    for para in paras:
        blocks.append(para if isinstance(para, dict) else P(para))
    blocks.append(SIG([{"name": name, "title": title, "org": org, "signed": signed, "closing": closing}], style="letter"))
    if cc:
        blocks.append(P("cc: " + cc, size=9))
    return blocks


def addr_lines(name, a, attn=None):
    out = [name] + (["Attn: " + attn] if attn else [])
    return out + [a["street"], "%s, %s %s" % (a["city"], a["state"], a["zip"])]


def invented_password(r, style=None):
    """A password a small IT team would set on a device or vendor portal (never one of the company's real ones)."""
    style = style or r.choice(["words", "words", "season", "leet", "random"])
    if style == "words":
        return "%s%s%d%s" % (r.choice(pools.WORDS).capitalize(), r.choice(pools.WORDS).capitalize(), r.randint(10, 99),
                             r.choice("!#$"))
    if style == "season":
        return "%s%d%s" % (r.choice(["Network", "Switch", "Copier", "Office", "Portal", "Vendor"]), r.randint(2017, 2024),
                           r.choice(["!", "#", "$", "!!"]))
    if style == "leet":
        return "%s@%s%d" % (r.choice(["Adm1n", "N3t", "Sw1tch", "F1re", "Pr1nt"]), r.choice(pools.WORDS).capitalize(),
                            r.randint(1, 99))
    return "".join(r.choice("abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(12))


class Books(object):
    """Payroll parameters, pay periods, the accounts-payable ledger and the corporate cards. Shared by every
    document that quotes them, so a pay stub, a register and a bank reconciliation all tell the same story."""

    MERCHANTS = {
        "Travel": ["SKYWAY AIRLINES", "NORTHWIND AIR", "HARBORLINE HOTELS", "CEDAR INN & SUITES", "RIDELINK TRIP",
                   "METRO PARKING GARAGE", "TRAVELWISE CAR RENTAL", "AIRPORT FAST PARK"],
        "Meals": ["THE CORNER BISTRO", "MAPLE STREET GRILL", "DAILY GRIND COFFEE", "BLUE PLATE CATERING",
                  "LUCKY NOODLE HOUSE", "STONE OVEN PIZZA", "GREEN FORK CAFE"],
        "Office": ["OFFICE BARN #214", "PAPER AND INK CO", "QUICKSHIP PARCEL", "COPYWORKS PRINT CTR", "DESKMART ONLINE"],
        "Software": ["CLOUDHOST SERVICES", "FORMSTACKER.COM", "MEETBRIDGE VIDEO", "DOMAINDESK RENEWAL", "SURVEYPILOT PRO",
                     "PIXELSTOCK IMAGES"],
        "Other": ["CITY BUSINESS LICENSE", "CHAMBER OF COMMERCE", "FLORAL EXPRESSIONS", "REGIONAL CONF REGISTRATION",
                  "HARDWARE DEPOT #88", "FUELSTOP #4471"],
    }

    def __init__(self, ctx):
        self.ctx = ctx
        hq_state = ctx.hq["state"]
        self.state_rate = 0.0 if hq_state in NO_STATE_TAX else \
            ctx.rng("state-tax").choice([0.03, 0.0325, 0.035, 0.04, 0.0425, 0.045, 0.0495])
        self.pay = {e["sam"]: self._pay(e) for e in ctx.emps}
        self.periods = self._periods(ctx.fy)
        self._ap()
        self._cards()

    # ---- payroll
    def _pay(self, e):
        ctx = self.ctx
        r = ctx.rng("pay/" + e["sam"])
        sal = e["salary"]
        fed = 0.09 if sal < 50000 else 0.115 if sal < 80000 else 0.155 if sal < 130000 else 0.195 if sal < 220000 else 0.235
        return {"fed": fed + r.choice([-0.01, 0, 0, 0.005, 0.01]),
                "k401": r.choice([0, 0.03, 0.04, 0.05, 0.06, 0.06, 0.08, 0.10]),
                "plan": r.choice(MEDICAL_PLANS),
                "bank": r.choice(ctx.other_banks + [ctx.bank["name"]] * 2),
                "routing": ctx.routing(r), "account": "%d" % r.randint(10 ** 8, 10 ** 10),
                "type": r.choice(["Checking", "Checking", "Checking", "Savings"]),
                "i9_doc": r.choice(["U.S. Passport", "Driver's license and Social Security card",
                                    "Driver's license and birth certificate", "Driver's license and Social Security card"]),
                "rating": r.choice([2, 3, 3, 3, 3, 4, 4, 4, 5]),
                "emergency": (ctx.person(r).split()[0] + " " + (e["last"] if r.random() < 0.6 else r.choice(pools.LAST)),
                              r.choice(["Spouse", "Spouse", "Parent", "Sibling", "Partner", "Friend"]), ctx.phone(r))}

    @staticmethod
    def _periods(year):
        out = []
        for pp in range(1, 25):
            m = (pp + 1) // 2
            if pp % 2:
                start, end = dt.date(year, m, 1), dt.date(year, m, 15)
            else:
                start, end = dt.date(year, m, 16), month_end(year, m)
            out.append({"pp": pp, "start": start, "end": end, "pay_date": workday(end)})
        return out

    def pay_row(self, e, pp):
        """(gross, federal, social security, medicare, state, 401k, medical, net) for one semi-monthly period."""
        p = self.pay[e["sam"]]
        gross = round(e["salary"] / 24.0, 2)
        k = round(gross * p["k401"], 2)
        med = p["plan"][1]
        taxable = gross - k - med
        fed = round(taxable * p["fed"], 2)
        ss = round(max(0.0, min(gross - med, SS_WAGE_BASE - (gross - med) * (pp - 1))) * 0.062, 2)
        medi = round((gross - med) * 0.0145, 2)
        st = round(taxable * self.state_rate, 2)
        net = round(gross - k - med - fed - ss - medi - st, 2)
        return gross, fed, ss, medi, st, k, med, net

    def on_payroll(self, period):
        return [e for e in self.ctx.emps if e["hired"] <= period["end"].isoformat()]

    # ---- accounts payable
    def _ap(self):
        ctx = self.ctx
        r = ctx.rng("ap-ledger")
        fy = ctx.fy
        self.runs = [workday(dt.date(y, m, d)) for y in (fy, fy + 1) for m in range(1, 13) for d in (10, 25)]
        steady = ("Office lease", "Equipment leasing", "Copier lease and managed print")
        monthly = steady + ("Electric and gas utility", "Voice and internet circuits", "Janitorial services",
                            "Payroll processing", "Alarm monitoring and access control", "401(k) recordkeeping",
                            "Bottled water and coffee service", "%s licensing and support" % ctx.lob)
        self.method, self.invoices = {}, []
        for v in ctx.vendors:
            self.method[v["id"]] = "ACH" if r.random() < 0.6 else "Check"
            if v["category"] == "Business partner":
                continue
            seq = r.randint(1040, 88000)
            style = r.choice(["INV-%05d", "%06d", "IN%05d", "%d-A", "SI-%05d"])
            for m in range(1, 13):
                if v["category"] not in monthly and r.random() < 0.45:
                    continue
                date = dt.date(fy, m, 1 if v["category"] in steady else r.randint(2, 27))
                if date > ctx.today:
                    continue
                amount = float(v["monthly"]) if v["category"] in steady else round(v["monthly"] * r.uniform(0.78, 1.22), 2)
                seq += r.randint(3, 240)
                days = {"Net 30": 30, "Net 45": 45, "Net 15": 15}.get(v["terms"], 0)
                due = date + dt.timedelta(days=days)
                target = due + dt.timedelta(days=r.choice([0] * 7 + [20, 35, 50, 75]) - 4)
                first_ok = date + dt.timedelta(days=3)
                paid = next((d for d in self.runs if d >= target and d >= first_ok), None)
                self.invoices.append({"vendor": v, "number": style % seq, "date": date, "due": due, "amount": amount,
                                      "paid": paid, "ref": None})
        number = 41000 + r.randint(0, 800)
        ach = 7000 + r.randint(0, 900)
        for run in self.runs:
            seen = {}
            for inv in sorted((i for i in self.invoices if i["paid"] == run), key=lambda i: i["vendor"]["name"]):
                vid = inv["vendor"]["id"]
                if vid not in seen:
                    if self.method[vid] == "ACH":
                        ach += 1
                        seen[vid] = "ACH%05d" % ach
                    else:
                        number += 1
                        seen[vid] = "%d" % number
                inv["ref"] = seen[vid]

    def open_invoices(self, as_of):
        return [i for i in self.invoices if i["date"] <= as_of and (i["paid"] is None or i["paid"] > as_of)]

    # ---- corporate cards
    def _cards(self):
        ctx = self.ctx
        r = ctx.rng("corp-cards")
        holders, seen = [], set()
        for e in [x for x in ctx.emps if x["is_executive"]] + [ctx.head(d) for d in ctx.dept_names] + [ctx.assistant]:
            if e["sam"] not in seen:
                seen.add(e["sam"])
                holders.append(e)
        self.cards = []
        for e in holders[:11]:
            number = ctx.card(r)[1]
            while not number.startswith("4"):
                number = ctx.card(r)[1]
            big = e is ctx.ceo or e is ctx.cfo
            self.cards.append({"e": e, "number": number, "exp": "%02d/%02d" % (r.randint(1, 12), (ctx.today.year + r.randint(1, 3)) % 100),
                               "limit": 25000 if big else r.choice([5000, 7500, 10000, 15000]),
                               "cvv": "%03d" % r.randint(0, 999)})
        self.card_account = "4%03d %04d %04d %04d" % (r.randint(0, 999), r.randint(0, 9999), r.randint(0, 9999), r.randint(0, 9999))

    def card_activity(self, year, month):
        """Transactions on the commercial card account for one statement month."""
        ctx = self.ctx
        r = ctx.rng("card-activity/%d-%02d" % (year, month))
        last = month_end(year, month).day
        rows = []
        for c in self.cards:
            if c["e"]["hired"] > month_end(year, month).isoformat():
                continue
            for _ in range(r.randint(1, 7 if c["limit"] >= 10000 else 4)):
                cat = r.choice(["Travel", "Travel", "Meals", "Meals", "Office", "Software", "Other"])
                lo, hi = {"Travel": (38, 880), "Meals": (9, 260), "Office": (12, 420), "Software": (15, 600), "Other": (20, 450)}[cat]
                rows.append((dt.date(year, month, r.randint(1, last)), c, r.choice(self.MERCHANTS[cat]), cat,
                             round(r.uniform(lo, hi), 2)))
        rows.sort(key=lambda t: (t[0], t[2]))
        return rows


def _books(ctx):
    if getattr(ctx, "_books", None) is None:
        ctx._books = Books(ctx)
    return ctx._books


# ============================================================================ Finance share
def _statement(first_row, sections, ncols, formats):
    """Rows for a financial statement made of titled sections with SUM subtotals.
    ``sections`` is a list of (title, [(label, [values])], total label). Returns (rows, {total label: row number})."""
    rows, totals, r = [], {}, first_row
    for title, items, total_label in sections:
        rows.append([Bold(title)])
        r += 1
        start = r
        for label, values in items:
            rows.append(["  " + label] + list(values))
            r += 1
        tot = [Cell(total_label, None, True, fill="total")]
        for c in range(1, ncols):
            val = sum((it[1][c - 1] or 0) for it in items)
            tot.append(Cell(val, formats[c], True, formula="SUM(%s%d:%s%d)" % (col_letter(c), start, col_letter(c), r - 1),
                            fill="total"))
        rows.append(tot)
        totals[total_label] = r
        r += 1
        rows.append([])
        r += 1
    return rows, totals


def _fin_people(ctx):
    cfo = ctx.cfo
    ctl = role(ctx, "Finance", r"Controller|Accounting Manager|Budget", exclude=(cfo["sam"],))
    ap = role(ctx, "Finance", r"Payable|Purchasing|Procurement|Accountant", exclude=(cfo["sam"], ctl["sam"]))
    pay = role(ctx, "Finance", r"Payroll", exclude=(cfo["sam"],))
    analyst = role(ctx, "Finance", r"Analyst|Accountant", exclude=(cfo["sam"], ctl["sam"]))
    return cfo, ctl, ap, pay, analyst


def _budget_workbook(ctx, fy, title, note, with_salaries=True):
    fin = ctx.fin
    fm = [None] + ["money0"] * (len(LINES) + 1)
    pre = preamble(ctx, title, note)
    first = len(pre) + 2
    rows = []
    for i, d in enumerate(fin.depts):
        vals = [fin.budget[fy][d][ln] for ln in LINES]
        rr = first + i
        rows.append([d] + vals + [Formula("SUM(B%d:%s%d)" % (rr, col_letter(len(LINES)), rr), sum(vals), "money0", True)])
    sheets = [sheet("Summary by Department", ["Department"] + LINES + ["Total"], rows, fm,
                    sums=range(1, len(LINES) + 2), pre=pre)]
    # month by month
    cols = ["Line item"] + MON + ["FY%d total" % fy]
    mfm = [None] + ["money0"] * 13
    pre2 = preamble(ctx, title, "Monthly phasing")
    rev_items = []
    for s in ctx.services:
        vals = [fin.rev_budget(fy, m, s) for m in range(1, 13)]
        rev_items.append((s, vals + [sum(vals)]))
    exp_items = []
    for ln in LINES:
        vals = [sum(fin.exp_budget(fy, m, d, ln) for d in fin.depts) for m in range(1, 13)]
        exp_items.append((ln, vals + [sum(vals)]))
    srows, totals = _statement(len(pre2) + 2, [("Revenue", rev_items, "Total revenue"),
                                               ("Operating expenses", exp_items, "Total operating expenses")], 14, mfm)
    tr, te = totals["Total revenue"], totals["Total operating expenses"]
    net = [Bold("Operating income")]
    for c in range(1, 14):
        v = sum(it[1][c - 1] for it in rev_items) - sum(it[1][c - 1] for it in exp_items)
        net.append(Formula("%s%d-%s%d" % (col_letter(c), tr, col_letter(c), te), v, "money0", True))
    srows.append(net)
    sheets.append({"name": "Monthly", "columns": cols, "rows": srows, "formats": mfm, "preamble": pre2, "autofilter": False})
    # headcount
    hrows = []
    for d in fin.depts:
        sal = fin.budget[fy][d]["Salaries"]
        n = fin.salaried[d]
        hrows.append([d, n, fin.hourly[d], n + fin.hourly[d], sal, round(sal / n) if n else 0,
                      fin.budget[fy][d]["Hourly wages"]])
    sheets.append(sheet("Headcount", ["Department", "Salaried", "Hourly", "Total headcount", "Salaries budget",
                                      "Average salary", "Hourly wages budget"], hrows,
                        [None, "int", "int", "int", "money0", "money0", "money0"], sums=(1, 2, 3, 4, 6),
                        pre=preamble(ctx, title, "Headcount and compensation by department")))
    if with_salaries:
        scale = fin.annual_budget(fy, line="Salaries") / float(fin.annual_budget(fin.fy, line="Salaries") or 1)
        srows2 = [[e["employee_no"], e["name"], e["department"], e["title"], dt.date.fromisoformat(e["hired"]),
                   e["salary"] if fy == fin.fy else int(round(e["salary"] * scale, -2))]
                  for e in sorted(ctx.emps, key=lambda x: (x["department"], -x["salary"]))]
        sheets.append(sheet("Salary Detail", ["Employee ID", "Employee", "Department", "Title", "Hire date",
                                              "FY%d base salary" % fy], srows2,
                            [None, None, None, None, "date", "money0"], sums=(5,),
                            pre=preamble(ctx, title, "CONFIDENTIAL. Salaried positions only.")))
    return sheets


def _fin_budget(ctx, w):
    fin, fy = ctx.fin, ctx.fy
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    r = ctx.rng("finance/budget")
    approved = workday(dt.date(fy - 1, 12, r.randint(9, 18)))
    author = asof(ctx, cfo, approved, "Finance")
    title = "FY%d Operating Budget" % fy
    final = "Budget/FY%d/FY%d Operating Budget - FINAL.xlsx" % (fy, fy)
    w.xlsx(final, _budget_workbook(ctx, fy, title, "Approved by the Board of Directors on %s" % long_date(approved)),
           author, approved, title=title, editor=asof(ctx, ctl, approved, "Finance"))
    draft_date = workday(approved - dt.timedelta(days=r.randint(18, 33)))
    w.xlsx("Budget/FY%d/Old/FY%d Operating Budget v3 %s.xlsx" % (fy, fy, initials(author)),
           _budget_workbook(ctx, fy, title, "DRAFT v3 for Finance Committee review, %s. Not yet approved." % us_date(draft_date)),
           author, draft_date, title=title + " (draft)")
    w.copy(final, "Budget/FY%d/FY%d Operating Budget - FINAL - Copy.xlsx" % (fy, fy),
           workday(approved + dt.timedelta(days=r.randint(20, 70))))
    # prior year, archived
    prior = workday(dt.date(fy - 2, 12, r.randint(9, 18)))
    w.xlsx("Budget/Archive/FY%d Operating Budget.xlsx" % (fy - 1),
           _budget_workbook(ctx, fy - 1, "FY%d Operating Budget" % (fy - 1), "Approved %s" % long_date(prior),
                            with_salaries=False), asof(ctx, cfo, prior, "Finance"), prior)
    # next year: a draft, the assumptions and the calendar (only once the planning season has started)
    kick = dt.date(fy, 9, r.randint(8, 19))
    if ctx.today > kick + dt.timedelta(days=30):
        d1 = min(ctx.today - dt.timedelta(days=r.randint(3, 16)), dt.date(fy, 12, 8))
        d1 = workday(max(d1, kick + dt.timedelta(days=25)))
        nt = "FY%d Operating Budget" % (fy + 1)
        w.xlsx("Budget/FY%d/FY%d Budget DRAFT v2.xlsx" % (fy + 1, fy + 1),
               _budget_workbook(ctx, fy + 1, nt, "DRAFT for leadership review. Not approved."), analyst, d1,
               title=nt + " (draft)", editor=cfo)
        growth = fin.annual_revenue(fy + 1) / float(fin.annual_revenue(fy)) - 1
        exp_growth = fin.annual_budget(fy + 1) / float(fin.annual_budget(fy)) - 1
        d0 = workday(kick + dt.timedelta(days=r.randint(2, 9)))
        blocks = memo_head(ctx, "Department heads", cfo, d0, "FY%d budget assumptions and calendar" % (fy + 1),
                           cc=ctx.ceo["name"])
        blocks += [
            P("It is budget season again. This memo sets out the planning assumptions for FY%d and the dates we need to "
              "hit. Templates are on the Finance share under Budget\\FY%d. Please do not change the formulas in the "
              "template. If a line does not fit your department, call %s (%s) and we will sort it out." %
              (fy + 1, fy + 1, analyst["first"], ctx.ext(analyst))),
            H("Planning assumptions", 2),
            TABLE(["Item", "Assumption"], [
                ["Revenue", "Total revenue of %s, an increase of %.1f%% over the FY%d budget" %
                 (usd0(fin.annual_revenue(fy + 1)), growth * 100, fy)],
                ["Operating expenses", "%s in total, %.1f%% above FY%d" % (usd0(fin.annual_budget(fy + 1)), exp_growth * 100, fy)],
                ["Merit increases", "3.0% pool, effective the first full pay period in March"],
                ["Benefits", "Medical premiums up 7.5% at renewal. Employer share stays at 78%."],
                ["New positions", "Only where tied to approved growth. Each request needs a one-page justification."],
                ["Capital", "Requests over $5,000 go on the capital request form, not in operating lines."],
                ["%s" % ctx.lob, "License and support costs are budgeted centrally by Information Technology."],
            ], widths=[2.2, 6]),
            H("Calendar", 2),
            TABLE(["Date", "Milestone", "Owner"], [
                [us_date(d0), "Assumptions and templates issued", cfo["name"]],
                [us_date(workday(d0 + dt.timedelta(days=21))), "Department submissions due", "Department heads"],
                [us_date(workday(d0 + dt.timedelta(days=35))), "Review meetings with each department", analyst["name"]],
                [us_date(workday(d0 + dt.timedelta(days=52))), "Consolidated draft to the leadership team", cfo["name"]],
                [us_date(workday(dt.date(fy, 12, 11))), "Board approval", ctx.ceo["name"]],
            ], widths=[1.4, 4.6, 2.2]),
            P("Thank you in advance. The earlier we get clean submissions, the fewer rounds we all sit through."),
        ]
        w.docx("Budget/FY%d/FY%d Budget Assumptions and Calendar.docx" % (fy + 1, fy + 1),
               "FY%d budget assumptions and calendar" % (fy + 1), blocks, cfo, d0, show_title=False)


def _pl_sheets(ctx, fy, m):
    fin = ctx.fin
    months, ytd = [m], range(1, m + 1)
    cols = ["", "Actual", "Budget", "Variance", "Var %", "YTD Actual", "YTD Budget", "YTD Variance", "YTD Var %"]
    fm = [None, "money0", "money0", "money0", "pct", "money0", "money0", "money0", "pct"]
    title = "Statement of Operations"
    pre = preamble(ctx, title, "For the month and year to date ended %s (unaudited)" % long_date(month_end(fy, m)))
    first = len(pre) + 2

    def line(label, a, b, ya, yb, r, favorable_high, bold=False):
        sign = 1 if favorable_high else -1
        return [Bold(label) if bold else "  " + label, Cell(a, "money0", bold), Cell(b, "money0", bold),
                Formula("%s(B%d-C%d)" % ("" if favorable_high else "-", r, r), sign * (a - b), "money0", bold),
                Formula("IF(C%d=0,0,D%d/C%d)" % (r, r, r), (sign * (a - b) / float(b)) if b else 0, "pct", bold),
                Cell(ya, "money0", bold), Cell(yb, "money0", bold),
                Formula("%s(F%d-G%d)" % ("" if favorable_high else "-", r, r), sign * (ya - yb), "money0", bold),
                Formula("IF(G%d=0,0,H%d/G%d)" % (r, r, r), (sign * (ya - yb) / float(yb)) if yb else 0, "pct", bold)]

    rows, r = [[Bold("Revenue")]], first + 1
    tot = [0, 0, 0, 0]
    for s in ctx.services:
        v = (fin.rev_actual(fy, m, s), fin.rev_budget(fy, m, s), sum(fin.rev_actual(fy, k, s) for k in ytd),
             sum(fin.rev_budget(fy, k, s) for k in ytd))
        rows.append(line(s, v[0], v[1], v[2], v[3], r, True))
        tot = [x + y for x, y in zip(tot, v)]
        r += 1
    rows.append(line("Total revenue", tot[0], tot[1], tot[2], tot[3], r, True, bold=True))
    rev_tot, rev_row = tot, r
    rows += [[], [Bold("Operating expenses")]]
    r += 3
    tot = [0, 0, 0, 0]
    detail = []
    for ln in LINES:
        v = (fin.expenses(fy, months, lines=[ln]), fin.expenses(fy, months, lines=[ln], actual=False),
             fin.expenses(fy, ytd, lines=[ln]), fin.expenses(fy, ytd, lines=[ln], actual=False))
        rows.append(line(ln, v[0], v[1], v[2], v[3], r, False))
        detail.append((ln, v))
        tot = [x + y for x, y in zip(tot, v)]
        r += 1
    rows.append(line("Total operating expenses", tot[0], tot[1], tot[2], tot[3], r, False, bold=True))
    exp_tot, exp_row = tot, r
    rows.append([])
    r += 2
    net = [a - b for a, b in zip(rev_tot, exp_tot)]
    rows.append([Bold("Operating income"),
                 Formula("B%d-B%d" % (rev_row, exp_row), net[0], "money0", True),
                 Formula("C%d-C%d" % (rev_row, exp_row), net[1], "money0", True),
                 Formula("B%d-C%d" % (r, r), net[0] - net[1], "money0", True), None,
                 Formula("F%d-F%d" % (rev_row, exp_row), net[2], "money0", True),
                 Formula("G%d-G%d" % (rev_row, exp_row), net[3], "money0", True),
                 Formula("F%d-G%d" % (r, r), net[2] - net[3], "money0", True), None])
    rows.append(["Operating margin", Formula("B%d/B%d" % (r, rev_row), net[0] / float(rev_tot[0]), "pct"),
                 Formula("C%d/C%d" % (r, rev_row), net[1] / float(rev_tot[1]), "pct"), None, None,
                 Formula("F%d/F%d" % (r, rev_row), net[2] / float(rev_tot[2]), "pct"),
                 Formula("G%d/G%d" % (r, rev_row), net[3] / float(rev_tot[3]), "pct"), None, None])
    sheets = [{"name": "P&L %s %d" % (MON[m - 1], fy), "columns": cols, "rows": rows, "formats": fm, "preamble": pre,
               "autofilter": False}]
    drows = []
    for d in fin.depts:
        a, b = fin.expenses(fy, months, depts=[d]), fin.expenses(fy, months, depts=[d], actual=False)
        ya, yb = fin.expenses(fy, ytd, depts=[d]), fin.expenses(fy, ytd, depts=[d], actual=False)
        drows.append([d, a, b, b - a, ya, yb, yb - ya])
    sheets.append(sheet("By Department", ["Department", "Actual", "Budget", "Under (over) budget", "YTD Actual",
                                          "YTD Budget", "YTD under (over)"], drows, [None] + ["money0"] * 6,
                        sums=range(1, 7), pre=preamble(ctx, "Operating expenses by department",
                                                       "%s %d" % (MONTHS[m - 1], fy))))
    cash = fin.cash(fy, m)
    sheets.append({"name": "Cash and Debt", "columns": ["Item", "Balance"], "formats": [None, "money0"], "autofilter": False,
                   "rows": [["Operating cash, end of month", cash],
                            ["Term loan balance, %s" % ctx.bank["name"], fin.loan_balance(fy, m)],
                            ["Days cash on hand", Cell(round(cash / (fin.annual_budget(fy) / 365.0), 1), "num1")]],
                   "preamble": preamble(ctx, "Cash and debt", "As of %s" % long_date(month_end(fy, m)))})
    return sheets, detail, rev_tot, exp_tot


def _fin_month_end(ctx, w):
    fin, fy = ctx.fin, ctx.fy
    bk = _books(ctx)
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    closed = ctx.closed_months
    for m in range(1, closed + 1):
        r = ctx.rng("finance/close/%d-%02d" % (fy, m))
        folder = "Month End/FY%d/%02d %s" % (fy, m, MONTHS[m - 1])
        me = month_end(fy, m)
        issued = workday(me + dt.timedelta(days=r.randint(9, 15)), forward=True)
        who = asof(ctx, ctl, issued, "Finance")
        sheets, detail, rev_tot, exp_tot = _pl_sheets(ctx, fy, m)
        w.xlsx("%s/P&L %s %d.xlsx" % (folder, MON[m - 1], fy), sheets, who, issued,
               title="Statement of Operations %s %d" % (MONTHS[m - 1], fy), editor=cfo if r.random() < 0.4 else None)
        # bank reconciliation, operating account
        gl = fin.cash(fy, m)
        rec_date = workday(me + dt.timedelta(days=r.randint(4, 8)), forward=True)
        outstanding = [i for i in bk.invoices if i["paid"] and i["paid"] <= me and bk.method[i["vendor"]["id"]] == "Check"
                       and (me - i["paid"]).days <= 21 and r.random() < 0.6][:14]
        checks = {}
        for inv in outstanding:
            key = (inv["ref"], inv["vendor"]["name"], inv["paid"])
            checks[key] = round(checks.get(key, 0) + inv["amount"], 2)
        out_total = round(sum(checks.values()), 2)
        dit = [(me - dt.timedelta(days=i), round(r.uniform(1800, 46000), 2)) for i in range(r.randint(1, 3))]
        dit_total = round(sum(a for _, a in dit), 2)
        bank_bal = round(gl + out_total - dit_total, 2)
        prep = asof(ctx, analyst, rec_date, "Finance")
        rows = [[Bold("Balance per bank statement, %s" % us_date(me)), None, None, Cell(bank_bal, "money", True)], [],
                [Bold("Add: deposits in transit")]]
        for d, a in dit:
            rows.append(["  Deposit", d, None, a])
        rows.append([Bold("Total deposits in transit"), None, None, Cell(dit_total, "money", True)])
        rows += [[], [Bold("Less: outstanding checks")]]
        for (ref, name, paid), amt in sorted(checks.items()):
            rows.append(["  Check %s" % ref, paid, name, -amt])
        rows.append([Bold("Total outstanding checks"), None, None, Cell(-out_total, "money", True)])
        rows += [[], [Bold("Adjusted bank balance"), None, None, Cell(round(bank_bal + dit_total - out_total, 2), "money", True)],
                 [Bold("Balance per general ledger, account 1010"), None, None, Cell(float(gl), "money", True)],
                 [Bold("Difference"), None, None, Cell(0.0, "money", True)], [],
                 ["Prepared by", prep["name"], us_date(rec_date)],
                 ["Reviewed by", who["name"], us_date(workday(rec_date + dt.timedelta(days=r.randint(1, 4)), forward=True))]]
        acct = ctx.bank["operating"]
        w.xlsx("%s/Bank Rec - Operating %s %d.xlsx" % (folder, MON[m - 1], fy),
               [{"name": "Reconciliation", "columns": ["Item", "Date", "Payee", "Amount"], "rows": rows,
                 "formats": [None, "date", None, "money"], "autofilter": False, "widths": [44, 12, 38, 16],
                 "preamble": preamble(ctx, "Bank reconciliation: operating account",
                                      "%s account ending %s, %s %d" % (ctx.bank["name"], acct[-4:], MONTHS[m - 1], fy))}],
               prep, rec_date, title="Bank reconciliation %s %d" % (MONTHS[m - 1], fy))
        if m > closed - 3:
            tasks = [("Cut off accounts payable and accrue unpaid invoices", ap, 2), ("Post final payroll journal", pay, 2),
                     ("Reconcile operating and payroll bank accounts", analyst, 5),
                     ("Reconcile corporate card statement to receipts", ap, 5),
                     ("Record depreciation and prepaid amortization", analyst, 4),
                     ("Review %s revenue report and post revenue accrual" % ctx.lob, ctl, 6),
                     ("Reconcile accounts receivable subledger to the general ledger", analyst, 6),
                     ("Review balance sheet account reconciliations", ctl, 8),
                     ("Prepare variance commentary for lines over 5% and $5,000", analyst, 9),
                     ("Issue monthly reporting package to leadership", cfo, 10), ("Lock the period in the general ledger", ctl, 11)]
            trows = []
            for i, (task, owner, day) in enumerate(tasks, 1):
                due = workday(me + dt.timedelta(days=day + 2), forward=True)
                done = workday(due + dt.timedelta(days=r.choice([-1, 0, 0, 0, 1, 2])), forward=True)
                trows.append([i, task, asof(ctx, owner, due, "Finance")["name"], "BD%d" % day, due, done,
                              "Late" if done > due else "Done"])
            w.xlsx("%s/Close Checklist %s %d.xlsx" % (folder, MON[m - 1], fy),
                   [sheet("Close Checklist", ["#", "Task", "Owner", "Target", "Due", "Completed", "Status"], trows,
                          [None, None, None, None, "date", "date", None],
                          pre=preamble(ctx, "Month-end close checklist", "%s %d" % (MONTHS[m - 1], fy)))],
                   who, workday(me + dt.timedelta(days=16), forward=True))
        if m > closed - 2:
            # variance commentary built from the same figures as the workbook
            big = sorted(detail, key=lambda t: -abs(t[1][0] - t[1][1]))[:4]
            reasons = {"Salaries": "open positions that were budgeted for the full month",
                       "Hourly wages": "overtime and coverage for vacancies",
                       "Payroll taxes and benefits": "timing of benefit plan invoices",
                       "Contract labor": "temporary coverage while positions are being filled",
                       "Software and subscriptions": "annual renewals that fell in this month",
                       "Professional fees": "timing of legal and audit billing",
                       "Supplies and materials": "volume and a price increase from two suppliers",
                       "Travel and training": "conference registrations paid ahead of the event",
                       "Occupancy": "utilities", "Insurance": "an endorsement added at renewal",
                       "Marketing": "campaign spending that moved between months", "Depreciation": "assets placed in service"}
            blocks = memo_head(ctx, ctx.who(cfo), who, issued, "%s %d results and variance commentary" % (MONTHS[m - 1], fy))
            margin = (rev_tot[0] - exp_tot[0]) / float(rev_tot[0])
            blocks += [
                P("Revenue for %s was %s against a budget of %s (%+.1f%%). Operating expenses were %s against a budget "
                  "of %s. Operating income was %s, a margin of %.1f%%. Year to date, revenue is %s and operating "
                  "income is %s." % (MONTHS[m - 1], usd0(rev_tot[0]), usd0(rev_tot[1]),
                                     (rev_tot[0] / float(rev_tot[1]) - 1) * 100, usd0(exp_tot[0]), usd0(exp_tot[1]),
                                     usd0(rev_tot[0] - exp_tot[0]), margin * 100, usd0(rev_tot[2]),
                                     usd0(rev_tot[2] - exp_tot[2]))),
                H("Largest expense variances", 2),
                TABLE(["Line", "Actual", "Budget", "Over (under)", "Explanation"],
                      [[ln, usd0(v[0]), usd0(v[1]), usd0(v[0] - v[1]),
                        ("Over budget because of %s." if v[0] > v[1] else "Under budget. Mostly %s.") % reasons[ln]]
                       for ln, v in big], widths=[2.2, 1.2, 1.2, 1.2, 3.6]),
                H("Cash", 2),
                P("Operating cash ended the month at %s. The term loan balance with %s is %s after the scheduled "
                  "principal payment." % (usd0(fin.cash(fy, m)), ctx.bank["name"], usd0(fin.loan_balance(fy, m)))),
                P("The full package is in the month-end folder. Let me know if you want anything added before it "
                  "goes to the leadership team."),
            ]
            w.docx("%s/Variance Commentary %s %d.docx" % (folder, MON[m - 1], fy),
                   "%s %d variance commentary" % (MONTHS[m - 1], fy), blocks, who, issued, show_title=False)
    # prior year in one workbook, and the trend for the current year
    for year, rel in ((fy - 1, "Month End/FY%d/FY%d Monthly P&L.xlsx" % (fy - 1, fy - 1)),
                      (fy, "Reporting/FY%d P&L Trend.xlsx" % fy)):
        n = fin.closed(year)
        if not n:
            continue
        cols = ["Line item"] + ["%s %s" % (MON[k - 1], "Act" if k <= n else "Bud") for k in range(1, 13)] + ["Total"]
        mfm = [None] + ["money0"] * 13
        pre = preamble(ctx, "Statement of Operations by month, FY%d" % year,
                       "Actual through %s%s" % (MONTHS[n - 1], "" if n == 12 else ", budget for remaining months"))
        fr = lambda k, s: fin.rev_actual(year, k, s) if k <= n else fin.rev_budget(year, k, s)  # noqa: E731
        fe = lambda k, ln: fin.expenses(year, [k], lines=[ln], actual=k <= n)  # noqa: E731
        rev_items = [(s, [fr(k, s) for k in range(1, 13)]) for s in ctx.services]
        exp_items = [(ln, [fe(k, ln) for k in range(1, 13)]) for ln in LINES]
        rev_items = [(a, v + [sum(v)]) for a, v in rev_items]
        exp_items = [(a, v + [sum(v)]) for a, v in exp_items]
        srows, totals = _statement(len(pre) + 2, [("Revenue", rev_items, "Total revenue"),
                                                  ("Operating expenses", exp_items, "Total operating expenses")], 14, mfm)
        tr, te = totals["Total revenue"], totals["Total operating expenses"]
        net = [Bold("Operating income")]
        for c in range(1, 14):
            v = sum(it[1][c - 1] for it in rev_items) - sum(it[1][c - 1] for it in exp_items)
            net.append(Formula("%s%d-%s%d" % (col_letter(c), tr, col_letter(c), te), v, "money0", True))
        srows.append(net)
        when = workday(month_end(year, n) + dt.timedelta(days=17), forward=True)
        w.xlsx(rel, [{"name": "FY%d by month" % year, "columns": cols, "rows": srows, "formats": mfm, "preamble": pre,
                      "autofilter": False}], asof(ctx, ctl, when, "Finance"), when)
    # thirteen-week cash forecast
    r = ctx.rng("finance/cashforecast")
    start = ctx.today - dt.timedelta(days=ctx.today.weekday())
    opening = float(fin.cash(fy, max(1, closed))) if closed else float(fin.cash_open)
    weekly_rev = fin.annual_revenue(fy) / 52.0
    payroll_run = sum(e["salary"] for e in ctx.emps) / 24.0 * 1.09 + sum(fin.hourly.values()) * fin.wage / 24.0
    rows, bal = [], opening
    fpre = preamble(ctx, "Thirteen-week cash forecast", "Operating account at %s. Updated %s." %
                    (ctx.bank["name"], us_date(workday(ctx.today - dt.timedelta(days=2)))))
    first = len(fpre) + 2
    for k in range(13):
        wk = start + dt.timedelta(days=7 * k)
        receipts = round(weekly_rev * r.uniform(0.82, 1.14), -2)
        payroll = round(payroll_run, -2) if any((wk + dt.timedelta(days=i)).day in (15, month_end(wk.year, wk.month).day)
                                                 for i in range(7)) else 0
        apay = round(weekly_rev * r.uniform(0.2, 0.4), -2)
        other = round(fin.loan_original / 84.0, -2) if (wk.day <= 7) else 0
        rr = first + k
        net = receipts - payroll - apay - other
        rows.append([wk, Cell(bal, "money0") if k == 0 else Formula("G%d" % (rr - 1), bal, "money0"), receipts, payroll,
                     apay, other, Formula("B%d+C%d-D%d-E%d-F%d" % (rr, rr, rr, rr, rr), bal + net, "money0", True)])
        bal += net
    w.xlsx("Reporting/13 Week Cash Forecast.xlsx",
           [{"name": "Cash Forecast", "columns": ["Week beginning", "Opening cash", "Receipts", "Payroll and taxes",
                                                  "Vendor payments", "Debt service", "Closing cash"], "rows": rows,
             "formats": ["date"] + ["money0"] * 6, "autofilter": False, "preamble": fpre}],
           analyst, workday(ctx.today - dt.timedelta(days=2)), editor=cfo)


def _fin_ap(ctx, w):
    fy = ctx.fy
    bk = _books(ctx)
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    r = ctx.rng("finance/ap")
    # vendor master with remittance details
    rows = []
    for v in sorted(ctx.vendors, key=lambda x: x["name"]):
        a = v["address"]
        rows.append([v["id"], v["name"], v["category"], a["street"], a["city"], a["state"], a["zip"], v["contact"], v["phone"],
                     v["email"], v["terms"], v["ein"], "Yes" if v["is_1099"] else "No", bk.method[v["id"]], v["bank"],
                     v["routing"], v["account"], v["line"], v["since"]])
    cols = ["Vendor ID", "Vendor name", "Category", "Street", "City", "State", "ZIP", "Contact", "Phone", "Remit email",
            "Terms", "Tax ID", "1099", "Pay method", "Bank", "Routing number", "Account number", "GL line", "Vendor since"]
    fm = [None] * len(cols)
    for name in ("ZIP", "Tax ID", "Routing number", "Account number"):
        fm[cols.index(name)] = "text"
    vm_date = days_ago(ctx, r, 6, 40)
    vm = "AP/Vendor Master List.xlsx"
    w.xlsx(vm, [sheet("Vendors", cols, rows, fm, pre=preamble(ctx, "Vendor master list", "Includes ACH remittance details. "
                                                                 "Finance staff only."))], ap, vm_date, title="Vendor master list")
    w.copy(vm, "AP/Archive/Vendor Master List %s.xlsx" % (vm_date - dt.timedelta(days=200)).strftime("%Y-%m"),
           vm_date - dt.timedelta(days=200))
    # aging at the last two month ends
    for back in (0, 1):
        m = ctx.closed_months - back
        if m < 1:
            continue
        as_of = month_end(fy, m)
        arows = []
        for inv in sorted(bk.open_invoices(as_of), key=lambda i: (i["vendor"]["name"], i["date"])):
            late = (as_of - inv["due"]).days
            b = [0.0] * 5
            b[0 if late <= 0 else 1 if late <= 30 else 2 if late <= 60 else 3 if late <= 90 else 4] = inv["amount"]
            arows.append([inv["vendor"]["id"], inv["vendor"]["name"], inv["number"], inv["date"], inv["due"]] + b + [inv["amount"]])
        when = workday(as_of + dt.timedelta(days=r.randint(2, 5)), forward=True)
        w.xlsx("AP/Aging/AP Aging %s.xlsx" % as_of.strftime("%Y-%m-%d"),
               [sheet("AP Aging", ["Vendor ID", "Vendor", "Invoice", "Invoice date", "Due date", "Current", "1-30 days",
                                   "31-60 days", "61-90 days", "Over 90 days", "Total"], arows,
                      [None, None, "text", "date", "date"] + ["money"] * 6, sums=range(5, 11),
                      pre=preamble(ctx, "Accounts payable aging", "As of %s" % long_date(as_of)))], ap, when)
    # the four most recent payment runs
    past = [d for d in bk.runs if d <= ctx.today and any(i["paid"] == d for i in bk.invoices)]
    for run in past[-4:]:
        prow = [[i["ref"], bk.method[i["vendor"]["id"]], i["vendor"]["id"], i["vendor"]["name"], i["number"], i["date"],
                 i["amount"]] for i in sorted((x for x in bk.invoices if x["paid"] == run), key=lambda x: (x["ref"], x["number"]))]
        w.xlsx("AP/Check Runs/Payment Run %s.xlsx" % run.strftime("%Y-%m-%d"),
               [sheet("Payment Run", ["Payment no.", "Method", "Vendor ID", "Vendor", "Invoice", "Invoice date", "Amount"],
                      prow, [None, None, None, None, "text", "date", "money"], sums=(6,),
                      pre=preamble(ctx, "Payment run %s" % us_date(run),
                                   "Approved by %s. Released from the operating account ending %s." %
                                   (cfo["name"], ctx.bank["operating"][-4:])))], ap, run, editor=ctl)
    # invoices on file (the most recent ones)
    recent = sorted(bk.invoices, key=lambda i: (i["date"], i["vendor"]["id"]), reverse=True)
    lines_for = {
        "Office supplies": ["Copy paper, 10 cases", "Toner cartridges", "Desk and filing supplies", "Breakroom supplies"],
        "Janitorial services": ["Nightly cleaning service", "Day porter service", "Floor care", "Paper and soap consumables"],
        "Electric and gas utility": ["Electric service", "Natural gas service", "Distribution charges and riders"],
        "Voice and internet circuits": ["Fiber internet, headquarters", "SIP trunks and phone numbers",
                                        "Branch office circuits", "Taxes and surcharges"],
        "Copier lease and managed print": ["Copier lease", "Color page overage", "Black and white page overage"],
        "Temporary staffing": ["Temporary staff, regular hours", "Temporary staff, overtime hours"],
        "Marketing agency": ["Creative services", "Media placement", "Print production"],
        "Courier and shipping": ["Scheduled route service", "On-demand deliveries", "Fuel surcharge"],
        "Alarm monitoring and access control": ["Alarm monitoring", "Access control service plan", "Badge stock"],
        "HVAC maintenance": ["Preventive maintenance visit", "Service call, labor", "Parts and filters"],
        "Shredding and offsite storage": ["Scheduled shredding service", "Offsite record storage", "Box retrieval"],
        "Catering and events": ["Catering, all-staff meeting", "Catering, board lunch", "Delivery and setup"],
        "Training provider": ["Course registration", "Course materials", "Instructor-led session"],
        "Equipment leasing": ["Lease payment", "Property tax pass-through"],
        "Bottled water and coffee service": ["Water delivery", "Coffee service", "Cooler rental"],
        "Grounds and snow removal": ["Grounds maintenance", "Seasonal service", "Materials"],
        "External audit": ["Audit services, progress billing", "Out-of-pocket expenses"],
        "Legal counsel": ["Professional services", "Filing fees and disbursements"],
        "Payroll processing": ["Payroll processing fees", "Tax filing service", "Time and attendance module"],
        "Insurance broker": ["Broker service fee", "Policy installment"],
        "%s licensing and support" % ctx.lob: ["%s user licenses" % ctx.lob, "Support and maintenance", "Hosting"],
        "IT hardware and project services": ["Project labor", "Hardware", "Managed services agreement"],
        "401(k) recordkeeping": ["Recordkeeping fee", "Per-participant fees"],
    }
    for inv in recent[:34]:
        v = inv["vendor"]
        ri = ctx.rng("invoice/%s/%s" % (v["id"], inv["number"]))
        pool = lines_for.get(v["category"], ["Professional services", "Expenses"])
        names = ri.sample(pool, min(len(pool), ri.randint(1, 3)))
        if v["category"] == "Office lease":
            names = ["Base rent, %s %d" % (MONTHS[inv["date"].month - 1], inv["date"].year)]
        cents = int(round(inv["amount"] * 100))
        wts = [ri.uniform(0.25, 1.0) for _ in names]
        parts = [int(cents * x / sum(wts)) for x in wts]
        parts[0] += cents - sum(parts)
        trows = [[n, "1", usd(p / 100.0), usd(p / 100.0)] for n, p in zip(names, parts)]
        trows.append(["Total due", "", "", usd(inv["amount"])])
        a = v["address"]
        head = {"name": v["name"], "style": "plain", "lines": [a["street"], "%s, %s %s" % (a["city"], a["state"], a["zip"]),
                                                              v["phone"], v["email"]]}
        blocks = [P("INVOICE", size=20, color="333333"),
                  KV([("Invoice number", inv["number"]), ("Invoice date", us_date(inv["date"])), ("Terms", v["terms"]),
                      ("Due date", us_date(inv["due"])), ("Customer number", "C-%s" % v["id"][2:])], label_width=1.5),
                  P([B("Bill to")]), P("%s\nAttn: Accounts Payable" % ctx.hq_block()),
                  TABLE(["Description", "Qty", "Unit price", "Amount"], trows, widths=[4.6, 0.7, 1.4, 1.4], bold_last=True),
                  P([B("Remit payment to: "), "%s, %s. ACH routing %s, account %s. Please include the invoice number "
                     "with your payment." % (v["name"], v["bank"], v["routing"], v["account"])], size=9),
                  P("Questions about this invoice: %s, %s, %s" % (v["contact"], v["phone"], v["email"]), size=9)]
        if inv["paid"] and inv["paid"] <= ctx.today:
            blocks.insert(1, STAMP("PAID %s" % inv["paid"].strftime("%m/%d/%y")))
            blocks.append(P("Paid by %s %s on %s. Coded to %s. Approved %s." %
                            (bk.method[v["id"]], inv["ref"], us_date(inv["paid"]), v["line"], initials(ctl)), size=8))
        short = safe_name(re.sub(r",? (LLC|Inc\.?|Co\.?|LLP)$", "", v["name"]))[:34].strip()
        w.pdf("AP/Invoices/%d-%02d/%s %s.pdf" % (inv["date"].year, inv["date"].month, short, safe_name(inv["number"])),
              "Invoice %s" % inv["number"], blocks, v["contact"], inv["date"] + dt.timedelta(days=ri.randint(0, 4)),
              letterhead=head, show_title=False, footer_text=v["name"], header_text="Invoice %s" % inv["number"],
              color="#444444", creator="Accounting Suite", producer="PDF Export 4.2")
    # 1099 list for the last calendar year
    yr = ctx.today.year - 1
    nrows = []
    for v in sorted((x for x in ctx.vendors if x["is_1099"]), key=lambda x: x["name"]):
        a = v["address"]
        paid = round(v["monthly"] * ctx.rng("1099/%s" % v["id"]).uniform(6.5, 12.4), 2)
        nrows.append([v["id"], v["name"], v["ein"], addr_line(a), paid, "Filed" if ctx.today >= dt.date(yr + 1, 2, 1) else "Pending"])
    filed = min(ctx.today, workday(dt.date(yr + 1, 1, 26)))
    w.xlsx("AP/1099/%d Form 1099-NEC Vendor List.xlsx" % yr,
           [sheet("1099-NEC", ["Vendor ID", "Payee", "Taxpayer ID", "Address", "Nonemployee compensation", "Status"], nrows,
                  [None, None, "text", None, "money", None], sums=(4,),
                  pre=preamble(ctx, "Form 1099-NEC reporting, tax year %d" % yr, "Payer EIN on file with %s" % ctx.payroll_vendor))],
           asof(ctx, ap, filed, "Finance"), filed)


def _fin_ar(ctx, w):
    fy = ctx.fy
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    m = max(1, ctx.closed_months)
    as_of = month_end(fy, m) if ctx.closed_months else ctx.today
    r = ctx.rng("finance/ar")
    people = r.sample(ctx.customers, min(len(ctx.customers), r.randint(70, 130)))
    rows = []
    for c in sorted(people, key=lambda c: c["display_name"]):
        age = r.choice([5, 12, 18, 25, 28, 34, 41, 55, 67, 78, 95, 130])
        amt = round(r.uniform(35, 4200), 2)
        b = [0.0] * 4
        b[0 if age <= 30 else 1 if age <= 60 else 2 if age <= 90 else 3] = amt
        rows.append([c["customer_no"], c["display_name"], c["phone"], c["email"],
                     "INV-%06d" % r.randint(100000, 999999), as_of - dt.timedelta(days=age)] + b + [amt])
    when = workday(as_of + dt.timedelta(days=r.randint(3, 7)), forward=True)
    w.xlsx("AR/AR Aging %s.xlsx" % as_of.strftime("%Y-%m-%d"),
           [sheet("AR Aging", [ctx.cust_id_label, ctx.cust_s.capitalize(), "Phone", "Email", "Invoice", "Invoice date",
                               "0-30 days", "31-60 days", "61-90 days", "Over 90 days", "Balance"], rows,
                  [None, None, None, None, None, "date"] + ["money"] * 5, sums=range(6, 11),
                  pre=preamble(ctx, "Accounts receivable aging", "As of %s. Source: %s." % (long_date(as_of), ctx.lob)))],
           analyst, when)
    over = [x for x in rows if x[9]]
    wrows = [[x[0], x[1], x[10], x[5], r.choice(["Sent to collections", "Payment plan offered", "Disputed, under review",
                                                 "No response to three statements", "Deceased or bankrupt, write off"])]
             for x in over[:25]]
    w.xlsx("AR/Write-Off Requests FY%d.xlsx" % fy,
           [sheet("Write-offs", [ctx.cust_id_label, ctx.cust_s.capitalize(), "Amount", "Invoice date", "Reason"], wrows,
                  [None, None, "money", "date", None], sums=(2,),
                  pre=preamble(ctx, "Bad debt write-off requests", "For approval by %s" % cfo["name"]))],
           analyst, when + dt.timedelta(days=4), editor=ctl)


def _payroll_register(ctx, period):
    bk = _books(ctx)
    cols = ["Employee ID", "Employee", "SSN", "Department", "Title", "Annual salary", "Gross pay", "Federal W/H",
            "Social Security", "Medicare", "State W/H", "401(k)", "Medical", "Net pay", "Deposit account"]
    rows = []
    for e in sorted(bk.on_payroll(period), key=lambda x: (x["last"], x["first"])):
        g, fed, ss, medi, st, k, med, net = bk.pay_row(e, period["pp"])
        rows.append([e["employee_no"], "%s, %s" % (e["last"], e["first"]), e["ssn"], e["department"], e["title"],
                     e["salary"], g, fed, ss, medi, st, k, med, net, "xxxx%s" % bk.pay[e["sam"]]["account"][-4:]])
    fm = [None, None, "text", None, None, "money0"] + ["money"] * 8 + ["text"]
    pre = preamble(ctx, "Payroll register, pay period %d" % period["pp"],
                   "Period %s to %s. Check date %s. Processed through %s." %
                   (us_date(period["start"]), us_date(period["end"]), us_date(period["pay_date"]), ctx.payroll_vendor))
    return sheet("Register", cols, rows, fm, sums=range(6, 14), pre=pre), rows


def _fin_payroll(ctx, w):
    fy = ctx.fy
    bk = _books(ctx)
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    last_rows = None
    for period in bk.periods:
        if period["pay_date"] > ctx.today:
            break
        sh, rows = _payroll_register(ctx, period)
        when = workday(period["pay_date"] - dt.timedelta(days=2))
        who = asof(ctx, pay, when, "Finance")
        summary = [["Employees paid", len(rows)], ["Gross pay", Cell(round(sum(x[6] for x in rows), 2), "money")],
                   ["Employee taxes withheld", Cell(round(sum(x[7] + x[8] + x[9] + x[10] for x in rows), 2), "money")],
                   ["Employer Social Security and Medicare", Cell(round(sum(x[8] + x[9] for x in rows), 2), "money")],
                   ["401(k) deferrals", Cell(round(sum(x[11] for x in rows), 2), "money")],
                   ["Net pay (direct deposit)", Cell(round(sum(x[13] for x in rows), 2), "money")],
                   ["Funding account", "%s payroll account ending %s" % (ctx.bank["name"], ctx.bank["payroll"][-4:])],
                   ["Approved by", cfo["name"]]]
        w.xlsx("Payroll/%d/Payroll Register %d PP%02d %s.xlsx" % (fy, fy, period["pp"], period["pay_date"].strftime("%Y-%m-%d")),
               [sh, {"name": "Summary", "columns": ["Item", "Amount"], "rows": summary, "autofilter": False,
                     "preamble": preamble(ctx, "Payroll summary", "Check date %s" % us_date(period["pay_date"]))}],
               who, when, title="Payroll register PP%02d" % period["pp"])
        last_rows = rows
    # prior year summary
    py = fy - 1
    yrows = []
    for e in sorted(ctx.emps, key=lambda x: (x["last"], x["first"])):
        if e["hired"] > "%d-12-31" % py:
            continue
        start = max(dt.date.fromisoformat(e["hired"]), dt.date(py, 1, 1))
        frac = ((dt.date(py, 12, 31) - start).days + 1) / 365.0
        base = int(round(e["salary"] / 1.03, -2))
        gross = round(base * min(1.0, frac), 2)
        p = bk.pay[e["sam"]]
        fed = round(gross * p["fed"] * 0.93, 2)
        ss = round(min(gross, SS_WAGE_BASE) * 0.062, 2)
        medi = round(gross * 0.0145, 2)
        st = round(gross * bk.state_rate * 0.95, 2)
        k = round(gross * p["k401"], 2)
        yrows.append([e["employee_no"], "%s, %s" % (e["last"], e["first"]), e["ssn"], e["department"], base, gross, fed, ss,
                      medi, st, k, round(gross - fed - ss - medi - st - k, 2)])
    for f in ctx.former:
        if f["hired"] <= "%d-12-31" % py and f["left"] >= "%d-01-01" % py:
            start = max(dt.date.fromisoformat(f["hired"]), dt.date(py, 1, 1))
            end = min(dt.date.fromisoformat(f["left"]), dt.date(py, 12, 31))
            gross = round(f["salary"] * ((end - start).days + 1) / 365.0, 2)
            fed, ss, medi, st = round(gross * 0.11, 2), round(gross * 0.062, 2), round(gross * 0.0145, 2), round(gross * bk.state_rate, 2)
            yrows.append([f["employee_no"], "%s, %s" % (f["last"], f["first"]), f["ssn"], f["department"], f["salary"], gross,
                          fed, ss, medi, st, 0.0, round(gross - fed - ss - medi - st, 2)])
    yrows.sort(key=lambda x: x[1])
    when = min(ctx.today, workday(dt.date(py + 1, 1, 14)))
    w.xlsx("Payroll/%d/%d Payroll Register - Year End.xlsx" % (py, py),
           [sheet("Year End %d" % py, ["Employee ID", "Employee", "SSN", "Department", "Base salary", "Gross wages",
                                         "Federal W/H", "Social Security", "Medicare", "State W/H", "401(k)", "Net pay"],
                  yrows, [None, None, "text", None, "money0"] + ["money"] * 7, sums=range(5, 12),
                  pre=preamble(ctx, "Payroll register, year ended December 31, %d" % py,
                               "Ties to Forms W-2 and W-3 filed by %s" % ctx.payroll_vendor))],
           asof(ctx, pay, when, "Finance"), when)
    # direct deposit master
    drows = [[e["employee_no"], "%s, %s" % (e["last"], e["first"]), bk.pay[e["sam"]]["bank"], bk.pay[e["sam"]]["routing"],
              bk.pay[e["sam"]]["account"], bk.pay[e["sam"]]["type"], "100%"]
             for e in sorted(ctx.emps, key=lambda x: (x["last"], x["first"]))]
    r = ctx.rng("finance/payroll")
    w.xlsx("Payroll/Direct Deposit Master.xlsx",
           [sheet("Direct Deposit", ["Employee ID", "Employee", "Bank", "Routing number", "Account number", "Account type",
                                     "Allocation"], drows, [None, None, None, "text", "text", None, None],
                  pre=preamble(ctx, "Direct deposit master", "Changes require a signed form and a call-back to the employee."))],
           pay, days_ago(ctx, r, 5, 30))
    cal = [[p["pp"], us_date(p["start"]), us_date(p["end"]), us_date(workday(p["end"] - dt.timedelta(days=3))),
            us_date(p["pay_date"])] for p in bk.periods]
    w.pdf("Payroll/%d Payroll Calendar.pdf" % fy, "%d Payroll Calendar" % fy,
          [P("Salaried employees are paid semi-monthly, on the 15th and the last day of the month. When a pay date falls "
             "on a weekend or bank holiday, pay is deposited on the business day before."),
           TABLE(["Period", "Start", "End", "Timesheets and changes due", "Pay date"], cal, widths=[0.8, 1.4, 1.4, 2.4, 1.4]),
           P("Questions about your pay: %s, %s, %s." % (pay["name"], ctx.ext(pay), pay["email"]))],
          pay, workday(dt.date(fy - 1, 12, 14)))
    return last_rows


def _fin_banking(ctx, w, sec):
    fy = ctx.fy
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    r = ctx.rng("finance/banking")
    bank = ctx.bank
    d = days_ago(ctx, r, 120, 520)
    author = asof(ctx, cfo, d, "Finance")
    mm = "%010d" % r.randint(10 ** 9, 10 ** 10 - 1)
    blocks = memo_head(ctx, "Finance staff", author, d, "Wire transfer instructions and controls", confidential=True)
    blocks += [
        P("This memo replaces all earlier versions. It has two parts: the instructions we give to people who need to "
          "send money to us, and the rules we follow when we send money out. Fraud attempts against our accounts "
          "payable inbox arrive every week. The rules in part two are not optional."),
        H("1. Incoming wires and ACH (give these to payers)", 2),
        TABLE(None, [["Beneficiary", ctx.legal], ["Beneficiary address", addr_line(ctx.hq)], ["Bank", bank["name"]],
                     ["Bank address", addr_line(bank["address"])], ["ABA routing number", bank["routing"]],
                     ["Account number", bank["operating"]], ["Account type", "Business checking (operating)"],
                     ["Reference", "Invoice or %s" % ctx.cust_id_label.lower()]], widths=[2.4, 5.6]),
        H("2. Outgoing wires", 2),
        NUM(["Every wire needs a completed wire request form with the invoice or contract attached.",
             "New payees and any change to existing bank details must be confirmed by calling the payee at a phone "
             "number we already have on file. Never use a number from the email that asked for the change.",
             "Wires are entered by %s or %s and released by a second person. The person who enters a wire can never "
             "release it." % (ap["name"], analyst["name"]),
             "Wires up to $25,000 are released by %s. Above $25,000 the release is by %s, and above $100,000 %s is "
             "also told before release." % (ctl["name"], cfo["name"], ctx.ceo["name"]),
             "Requests marked urgent, confidential or sent while an executive is traveling get more scrutiny, not less. "
             "Neither %s nor %s will ever ask you to skip the call-back." % (ctx.ceo["first"], cfo["first"]),
             "The daily wire limit at the bank is $250,000. Raising it takes a call from two authorized signers."]),
        H("3. Bank contacts", 2),
        P("%s, %s, %s. Treasury management support is at %s. If you suspect a fraudulent payment has gone out, call "
          "the bank first and me second. The first hour matters." %
          (bank["rep"], bank["rep_title"], bank["phone"], ctx.phone(r))),
    ]
    w.docx("Banking/Wire Transfer Instructions.docx", "Wire transfer instructions and controls", blocks, author, d,
           show_title=False, confidential=True)
    srows = [["Operating", bank["operating"], bank["routing"], ctx.ceo["name"], cfo["name"], ctl["name"], "Two signatures over $25,000"],
             ["Payroll", bank["payroll"], bank["routing"], cfo["name"], ctl["name"], "", "Funded two days before each pay date"],
             ["Money market reserve", mm, bank["routing"], ctx.ceo["name"], cfo["name"], "", "Transfers to operating only"]]
    w.xlsx("Banking/Bank Accounts and Authorized Signers.xlsx",
           [sheet("Accounts", ["Account", "Account number", "Routing number", "Signer 1", "Signer 2", "Signer 3", "Notes"],
                  srows, [None, "text", "text", None, None, None, None],
                  pre=preamble(ctx, "Bank accounts and authorized signers", "%s. Relationship manager: %s, %s." %
                               (bank["name"], bank["rep"], bank["phone"])))], author, d + dt.timedelta(days=3))
    # the note nobody should have written
    owner = ap if ap is not cfo else analyst
    user = (owner["first"][0] + owner["last"]).lower()[:10] + "%02d" % r.randint(1, 9)
    pw = invented_password(r, "words")
    company_id = "%s%04d" % (slug(ctx.c.get("short_name", ctx.name))[:6].upper(), r.randint(1000, 9999))
    pin = "%06d" % r.randint(0, 999999)
    site = "https://businessonline.%s.example" % slug(bank["name"].split(" Bank")[0])[:24]
    when = days_ago(ctx, r, 30, 400)
    text = "\n".join([
        "%s business online banking" % bank["name"],
        site, "",
        "company id:  %s" % company_id,
        "user:        %s" % user,
        "password:    %s" % pw,
        "token PIN:   %s   (token is in the top drawer, left side)" % pin,
        "",
        "security questions",
        "  first job city      %s" % r.choice(ctx.offices),
        "  first pet           %s" % r.choice(["Biscuit", "Shadow", "Peanut", "Moose", "Daisy", "Tucker"]),
        "",
        "accounts",
        "  operating   ...%s" % bank["operating"][-4:],
        "  payroll     ...%s" % bank["payroll"][-4:],
        "  money mkt   ...%s" % mm[-4:],
        "",
        "ACH batches cut off 4:00pm. Wires 3:30pm. Positive pay file has to be uploaded by 10am on check run days.",
        "%s is backup approver. If the token locks call treasury support %s." % (ctl["first"], bank["phone"]),
        ""])
    rel = w.text("Banking/online banking login.txt", text, when)
    sec.add(w.prefix.rstrip("/"), "Banking/online banking login.txt", "Online banking login for the company's bank accounts "
            "(invented bank, not a working system)", system="%s business online banking" % bank["name"],
            username=user, password=pw, real=False)
    return rel


def _fin_audit(ctx, w):
    fy = ctx.fy
    py = fy - 1
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    r = ctx.rng("finance/audit")
    aud = ctx.auditor
    folder = "Audit/FY%d" % py
    kickoff = min(ctx.today, workday(dt.date(fy, 1, r.randint(12, 24))))
    field = min(ctx.today, workday(dt.date(fy, 2, r.randint(16, 26))))
    report = min(ctx.today, workday(dt.date(fy, 4, r.randint(8, 24))))
    items = [("General", "Trial balance and general ledger detail for the year", ctl, "Month End\\FY%d" % py),
             ("General", "Board and committee minutes for the year and to date", ctx.scribe, "Executive share"),
             ("Cash", "Bank statements and reconciliations for December and January, all accounts", analyst, "Month End"),
             ("Cash", "List of authorized signers and any changes during the year", cfo, "Banking"),
             ("Receivables", "Accounts receivable aging at year end, tied to the general ledger", analyst, "AR"),
             ("Receivables", "Bad debt write-offs approved during the year", analyst, "AR"),
             ("Payables", "Accounts payable aging at year end and subsequent disbursements through fieldwork", ap, "AP\\Aging"),
             ("Payables", "Vendor master file changes report", ap, "AP"),
             ("Payroll", "Year-end payroll register and Forms 941 for all four quarters", pay, "Payroll\\%d" % py),
             ("Payroll", "Accrued vacation schedule", pay, "Payroll\\%d" % py),
             ("Fixed assets", "Fixed asset register with additions and disposals", analyst, "Fixed Assets"),
             ("Debt", "Loan statements and covenant compliance certificates", cfo, "Loan"),
             ("Revenue", "Revenue by service line by month, tied to %s" % ctx.lob, ctl, "Reporting"),
             ("Insurance", "Schedule of insurance and policy declarations", cfo, "Insurance"),
             ("IT", "List of users with access to the general ledger and %s, with roles" % ctx.lob, ctx.it_lead, "IT share"),
             ("IT", "Evidence of backup and restore for financial systems", ctx.sysadmin, "IT share"),
             ("Legal", "Attorney letters and list of pending or threatened claims", cfo, "Audit\\FY%d" % py)]
    rows = []
    for i, (area, req, owner, loc) in enumerate(items, 1):
        due = workday(kickoff + dt.timedelta(days=r.randint(10, 30)), forward=True)
        got = workday(due + dt.timedelta(days=r.choice([-4, -2, -1, 0, 0, 2, 5, 9])), forward=True)
        rows.append(["PBC-%02d" % i, area, req, owner["name"], due, got if got <= ctx.today else None,
                     "Provided" if got <= ctx.today else "Open", loc])
    w.xlsx("%s/PBC List FY%d.xlsx" % (folder, py),
           [sheet("PBC List", ["Ref", "Area", "Request", "Owner", "Due", "Provided", "Status", "Location"], rows,
                  [None, None, None, None, "date", "date", None, None],
                  pre=preamble(ctx, "Prepared by client list, FY%d audit" % py, "Auditor: %s. Engagement manager: %s." %
                               (aud["name"], aud["manager"])))], ctl, field, editor=analyst)
    rev, exp = ctx.fin.revenues(py, range(1, 13)), ctx.fin.expenses(py, range(1, 13))
    fee = int(round(rev * 0.0011 + 18000, -2))
    head = {"name": aud["name"], "tagline": "Certified Public Accountants", "style": "plain",
            "lines": [aud["address"]["street"], "%s, %s %s" % (aud["address"]["city"], aud["address"]["state"], aud["address"]["zip"])]}
    w.pdf("%s/Audit Engagement Letter FY%d (signed).pdf" % (folder, py), "Engagement letter",
          letter(workday(kickoff - dt.timedelta(days=40)), addr_lines(ctx.legal, ctx.hq, "%s, %s" % (cfo["name"], cfo["title"])),
                 "Dear %s:" % cfo["first"],
                 ["We are pleased to confirm our understanding of the services we will provide to %s for the year ended "
                  "December 31, %d. We will audit the financial statements, which comprise the balance sheet, the "
                  "statements of operations and cash flows, and the related notes." % (ctx.legal, py),
                  "Our audit will be conducted in accordance with auditing standards generally accepted in the United "
                  "States of America. Those standards require that we plan and perform the audit to obtain reasonable "
                  "assurance about whether the financial statements are free from material misstatement, whether due to "
                  "fraud or error.",
                  "Management is responsible for the preparation and fair presentation of the financial statements, for "
                  "the design and maintenance of internal control, and for giving us access to all information relevant "
                  "to the audit, including the items on our prepared by client list.",
                  "Our fee for these services will be %s, billed in three installments, plus out-of-pocket expenses. "
                  "Fieldwork is planned to begin the week of %s and we expect to issue our report by %s." %
                  (usd0(fee), long_date(field), long_date(report)),
                  "Please sign and return a copy of this letter to indicate your agreement."],
                 aud["partner"], "Partner", aud["name"]) +
          [P([B("Acknowledged and agreed: "), "/s/ %s, %s, %s" % (cfo["name"], cfo["title"], ctx.legal)])],
          aud["partner"], workday(kickoff - dt.timedelta(days=40)), letterhead=head, show_title=False,
          footer_text=aud["name"], header_text="Engagement letter", color="#333333")
    blocks = docx_letterhead(ctx) + letter(
        report, addr_lines(aud["name"], aud["address"]), "To the engagement team:",
        ["This representation letter is provided in connection with your audit of the financial statements of %s as of "
         "and for the year ended December 31, %d. We confirm, to the best of our knowledge and belief, the following "
         "representations made to you during your audit." % (ctx.legal, py),
         NUM(["We have fulfilled our responsibilities for the preparation and fair presentation of the financial "
              "statements, which report total revenue of %s and operating expenses of %s." % (usd0(rev), usd0(exp)),
              "We have provided you with all financial records, minutes of meetings of the board, and unrestricted "
              "access to people within the organization.",
              "All transactions have been recorded and are reflected in the financial statements.",
              "We have no knowledge of fraud or suspected fraud involving management or employees with significant "
              "roles in internal control.",
              "We have disclosed all known actual or possible litigation and claims.",
              "We have disclosed to you all deficiencies in internal control of which we are aware, including the "
              "matters relating to shared administrator passwords and review of user access that you raised with us.",
              "There have been no events after the balance sheet date that require adjustment or disclosure."]),
         "Yours truly,"], ctx.ceo["name"], ctx.ceo["title"], closing="", signed=True)
    blocks.append(SIG([{"name": cfo["name"], "title": cfo["title"], "signed": True, "closing": ""}], style="letter"))
    w.docx("%s/Management Representation Letter FY%d.docx" % (folder, py), "Management representation letter", blocks,
           cfo, report, show_title=False, confidential=True)
    arows = [["AJE-1", "Accrue unrecorded liabilities found in the search for subsequent disbursements", "Supplies and materials",
              round(r.uniform(4000, 28000), 2)],
             ["AJE-2", "Correct depreciation on assets placed in service mid-year", "Depreciation", round(r.uniform(1500, 9000), 2)],
             ["AJE-3", "Increase allowance for doubtful accounts", "Revenue", round(r.uniform(6000, 40000), 2)],
             ["PJE-1", "Passed: vacation accrual true-up (below posting threshold)", "Payroll taxes and benefits",
              round(r.uniform(900, 3500), 2)]]
    w.xlsx("%s/Audit Adjustments FY%d.xlsx" % (folder, py),
           [sheet("Adjustments", ["Entry", "Description", "Line affected", "Amount"], arows, [None, None, None, "money"],
                  sums=(3,), pre=preamble(ctx, "Proposed audit adjustments, FY%d" % py, "From %s" % aud["manager"]))],
           ctl, report - dt.timedelta(days=9))
    w.pdf("%s/Management Letter FY%d.pdf" % (folder, py), "Management letter",
          letter(report, addr_lines("Board of Directors", ctx.hq, ctx.legal), "To the Board of Directors and Management:",
                 ["In planning and performing our audit of the financial statements of %s for the year ended December 31, "
                  "%d, we considered internal control over financial reporting. We did not identify any deficiencies "
                  "that we consider to be material weaknesses. We did note the following matters that we want to bring "
                  "to your attention." % (ctx.legal, py),
                  H("1. Shared and non-expiring administrator passwords", 3),
                  "The same local administrator account and password is used on servers and workstations, and several "
                  "service accounts have passwords that never expire. A list of administrative passwords is kept in a "
                  "spreadsheet on the IT share. We recommend unique, managed local administrator passwords and a vault "
                  "for shared credentials. Management response: accepted. Targeted for the next fiscal year, subject "
                  "to budget.",
                  H("2. User access reviews", 3),
                  "There is no periodic review of who has access to %s and the accounting system. We found three "
                  "accounts belonging to people who had left. We recommend a quarterly review signed by department "
                  "heads. Management response: accepted." % ctx.lob,
                  H("3. Vendor bank detail changes", 3),
                  "The call-back procedure for changes to vendor bank details is documented but evidence of the "
                  "call-back was missing for two of the eight changes we examined. Management response: the form now "
                  "has a required field for the call-back date and number.",
                  H("4. Backup restoration", 3),
                  "Backups run nightly but a restore of the financial system has not been performed in the past two "
                  "years. We recommend an annual restore exercise. Management response: accepted.",
                  "This letter is intended solely for the information and use of the board and management."],
                 aud["name"], "", None),
          aud["partner"], report, letterhead=head, show_title=False, footer_text=aud["name"],
          header_text="Management letter", color="#333333")


def _fin_cards(ctx, w):
    bk = _books(ctx)
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    bank = ctx.bank
    head = {"name": bank["name"], "tagline": "Commercial Card Services", "style": "plain",
            "lines": [bank["address"]["street"], "%s, %s %s" % (bank["address"]["city"], bank["address"]["state"],
                                                              bank["address"]["zip"]), bank["phone"]]}
    y, m = ctx.today.year, ctx.today.month
    months = []
    for back in range(12, 0, -1):
        idx = y * 12 + m - 1 - back
        months.append((idx // 12, idx % 12 + 1))
    prev_total = None
    for (yy, mm) in months:
        acts = bk.card_activity(yy, mm)
        total = round(sum(t[4] for t in acts), 2)
        close = month_end(yy, mm)
        if prev_total is None:
            prev_total = round(sum(t[4] for t in bk.card_activity(*((yy, mm - 1) if mm > 1 else (yy - 1, 12)))), 2)
        by = {}
        for t in acts:
            by[t[1]["e"]["name"]] = round(by.get(t[1]["e"]["name"], 0) + t[4], 2)
        blocks = [P("Commercial Card Statement", size=16),
                  KV([("Company", ctx.legal), ("Account number", "XXXX XXXX XXXX " + bk.card_account[-4:]),
                      ("Statement period", "%s to %s" % (us_date(dt.date(yy, mm, 1)), us_date(close))),
                      ("Payment due date", us_date(close + dt.timedelta(days=25))),
                      ("Credit limit", usd0(sum(c["limit"] for c in bk.cards)))], label_width=1.6),
                  TABLE(["Previous balance", "Payments", "Purchases", "Fees and interest", "New balance"],
                        [[usd(prev_total), "-" + usd(prev_total), usd(total), usd(0), usd(total)]]),
                  H("Summary by cardholder", 3),
                  TABLE(["Cardholder", "Card ending", "Purchases"],
                        [[c["e"]["name"], c["number"][-4:], usd(by.get(c["e"]["name"], 0.0))] for c in bk.cards
                         if c["e"]["name"] in by] + [["Total", "", usd(total)]], widths=[3.6, 1.4, 1.6], bold_last=True),
                  H("Transactions", 3),
                  TABLE(["Post date", "Cardholder", "Merchant", "Category", "Amount"],
                        [[us_date(t[0]), t[1]["e"]["name"], t[2], t[3], usd(t[4])] for t in acts],
                        widths=[1.1, 2.2, 2.8, 1.0, 1.1], size=8),
                  P("The new balance will be collected by automatic debit from your operating account ending %s on the "
                    "payment due date." % bank["operating"][-4:], size=9)]
        w.pdf("Corporate Cards/Statements/%d-%02d Card Statement.pdf" % (yy, mm), "Commercial card statement", blocks,
              bank["name"], close + dt.timedelta(days=3), letterhead=head, show_title=False,
              footer_text="%s  |  Member FDIC" % bank["name"], header_text="Commercial card statement %d-%02d" % (yy, mm),
              color="#2F4858", creator="Statement Composer", producer="Statement Composer 8.2")
        prev_total = total
    r = ctx.rng("finance/cards")
    rows = [[c["e"]["name"], c["e"]["title"], c["e"]["department"], c["number"], c["exp"], c["cvv"], c["limit"]]
            for c in bk.cards]
    w.xlsx("Corporate Cards/Cardholder List.xlsx",
           [sheet("Cardholders", ["Cardholder", "Title", "Department", "Card number", "Expires", "CVV", "Monthly limit"],
                  rows, [None, None, None, "text", "text", "text", "money0"], sums=(6,),
                  pre=preamble(ctx, "Corporate card holders", "%s commercial card program. Keep this file in Finance only." %
                               bank["name"]))], ap, days_ago(ctx, r, 20, 160), editor=ctl)


def _fin_insurance(ctx, w):
    fy = ctx.fy
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    r = ctx.rng("finance/insurance")
    ins = ctx.insurer
    rev = ctx.fin.annual_revenue(fy)
    limit, retention, lo, hi = (1000000, 10000, 9000, 16000) if rev < 15e6 else (2000000, 25000, 24000, 42000) if rev < 50e6 \
        else (3000000, 50000, 52000, 88000) if rev < 150e6 else (5000000, 100000, 105000, 175000)
    premium = r.randrange(lo, hi, 50)
    month = r.randint(1, 12)
    eff = dt.date(ctx.today.year, month, 1)
    if eff > ctx.today:
        eff = dt.date(ctx.today.year - 1, month, 1)
    exp = dt.date(eff.year + 1, eff.month, 1)
    polno = "CYB-%s-%07d-%02d" % (ctx.hq["state"], r.randint(1000000, 9999999), eff.year % 100)
    fees = round(premium * 0.035, 2)
    ia = ctx.address(r)
    head = {"name": ins["name"], "tagline": "Cyber and Technology Liability", "style": "plain",
            "lines": [ia["street"], "%s, %s %s" % (ia["city"], ia["state"], ia["zip"])]}
    sub = lambda f: usd0(int(limit * f))  # noqa: E731
    blocks = [
        P("CYBER LIABILITY AND DATA BREACH RESPONSE POLICY", size=14, align="center"),
        P("DECLARATIONS", size=12, align="center"),
        P("THIS IS A CLAIMS-MADE AND REPORTED POLICY. PLEASE READ IT CAREFULLY.", size=8, align="center"),
        TABLE(None, [["Policy number", polno], ["Item 1. Named insured", "%s\n%s" % (ctx.legal, addr_line(ctx.hq))],
                     ["Item 2. Policy period", "From %s to %s, 12:01 a.m. local time at the address in Item 1" %
                      (long_date(eff), long_date(exp))],
                     ["Item 3. Policy aggregate limit of liability", usd0(limit)],
                     ["Item 4. Retention", "%s each claim" % usd0(retention)],
                     ["Item 5. Retroactive date", long_date(dt.date(eff.year - r.randint(2, 6), eff.month, 1))],
                     ["Item 6. Premium", "%s, plus surplus lines taxes and fees of %s. Total %s." %
                      (usd0(premium), usd(fees), usd(premium + fees))],
                     ["Item 7. Producer", "%s, %s" % (ins["broker"], ins["broker_rep"])]], widths=[2.6, 5.4]),
        H("Item 8. Coverages, limits and sublimits", 3),
        TABLE(["Insuring agreement", "Limit", "Retention or waiting period"], [
            ["A. Security and privacy liability", usd0(limit), usd0(retention)],
            ["B. Regulatory defense and penalties", usd0(limit), usd0(retention)],
            ["C. Payment card liabilities and costs", sub(0.5), usd0(retention)],
            ["D. Breach response costs (forensics, notification, credit monitoring)", usd0(limit), usd0(retention)],
            ["E. Cyber extortion and ransomware", sub(0.5), usd0(retention)],
            ["F. Business interruption and data recovery", usd0(limit), "%d hours" % r.choice([8, 10, 12])],
            ["G. Dependent business interruption", sub(0.5), "12 hours"],
            ["H. Funds transfer fraud and social engineering", usd0(min(250000, int(limit * 0.125))), usd0(retention)],
            ["I. Media liability", usd0(limit), usd0(retention)],
        ], widths=[4.4, 1.5, 2.1]),
        H("Item 9. Endorsements attached at issuance", 3),
        BUL(["Ransomware coinsurance endorsement: 50% coinsurance applies to Insuring Agreement E where multi-factor "
             "authentication was not enforced for remote access at the time of the event",
             "Unsupported software exclusion: loss arising from software past its end-of-support date by more than 12 months",
             "War and state-backed cyber operation exclusion", "Nuclear, biological and chemical exclusion",
             "Call-back verification condition for Insuring Agreement H",
             "%s amendatory endorsement" % STATE_NAMES.get(ctx.hq["state"], ctx.hq["state"])]),
        P("Item 10. Notice of a claim or incident must be given to the 24-hour breach response line at %s or "
          "claims@%s.example. Use of the insurer's panel vendors is required for breach response costs unless agreed in "
          "writing beforehand." % (ctx.phone(r), slug(ins["name"].split(" Specialty")[0]))),
        P("These declarations, together with the application dated %s and the policy form and endorsements, constitute "
          "the contract between the named insured and the insurer." % long_date(eff - dt.timedelta(days=r.randint(24, 50)))),
        SIG([{"org": ins["name"], "name": ins["underwriter"], "title": "Authorized Representative",
              "date": us_date(eff - dt.timedelta(days=6)), "signed": True}]),
    ]
    issued = eff - dt.timedelta(days=r.randint(3, 12))
    w.pdf("Insurance/Cyber Liability Policy Declarations %d-%d.pdf" % (eff.year, exp.year), "Cyber liability declarations",
          blocks, ins["underwriter"], issued, letterhead=head, show_title=False,
          footer_text="%s  |  Policy %s" % (ins["name"], polno), header_text="Declarations  |  %s" % polno,
          color="#1F2A44", creator="PolicyDocs", producer="PolicyDocs Composer 5.1")
    # renewal questionnaire notes: what was answered and what is actually true
    app_date = workday(eff - dt.timedelta(days=r.randint(45, 70)))
    it = ctx.it_lead
    blocks = memo_head(ctx, ctx.who(cfo), asof(ctx, it, app_date, "Information Technology"), app_date,
                       "Cyber renewal application: answers and caveats", cc=ins["broker_rep"] + " (%s)" % ins["broker"],
                       confidential=True)
    blocks += [
        P("%s asked me to write down how we answered the security questions on the renewal application for %s, and "
          "where the honest answer is more complicated than the checkbox. The broker has seen this. Please keep it "
          "inside Finance and IT." % (cfo["first"], ins["name"])),
        TABLE(["Question", "Answered", "Reality"], [
            ["Multi-factor authentication for all remote access", "Yes", "Enforced for email. The VPN uses certificates only, and any domain user can enroll."],
            ["MFA for privileged accounts", "Yes", "Not for the on-premises domain. Admin accounts log in with a password."],
            ["Endpoint detection and response on all endpoints", "Yes", "Agents are on the servers and most PCs. Detection is in audit mode on several machines."],
            ["Offline or immutable backups", "Yes", "Nightly copies go to the file server and to a cloud bucket. Nobody has restored from them in two years."],
            ["Patching within 30 days for critical vulnerabilities", "Yes", "Workstations yes. Several servers are months behind. See the patch status sheet on the IT share."],
            ["Unique local administrator passwords", "In progress", "Not started. The same local administrator password is on every Windows machine."],
            ["Security awareness training and phishing simulation", "Yes", "Annual training is done. The last phishing simulation had a 19% click rate."],
            ["Written incident response plan, exercised annually", "Yes", "The plan exists. It has not been exercised since it was written."],
            ["End-of-life software in production", "No", "Two servers run operating systems that are out of mainstream support."],
        ], widths=[3.0, 1.0, 4.2], size=9),
        P("The coinsurance endorsement for ransomware where MFA is not enforced on remote access is the one that "
          "worries me. If we had an event through the VPN today, I think we would be paying half. My budget request "
          "for next year covers MFA on the VPN, a password vault and unique local administrator passwords. Together "
          "that is about %s." % usd0(r.randrange(38000, 96000, 1000))),
    ]
    w.docx("Insurance/Cyber Renewal Application - Answers and Caveats.docx", "Cyber renewal application: answers and caveats",
           blocks, it, app_date, show_title=False, confidential=True)
    carriers = r.sample(["Castlerock Mutual", "Northlight Casualty", "Halvern Indemnity", "Greywell National", "Stonemark Fire & Marine",
                         "Ironbridge Assurance", "Pinecrest Casualty"], 6)
    emp = int(ctx.p["company"].get("employee_count", len(ctx.emps)))
    lines = [("Commercial general liability", carriers[0], "$1,000,000 / $2,000,000", "$5,000", int(rev * 0.0011)),
             ("Property and business income", carriers[1], usd0(int(round(rev * 0.35, -5))), "$10,000", int(rev * 0.0009)),
             ("Commercial auto", carriers[0], "$1,000,000 CSL", "$1,000", 4200 + emp * 9),
             ("Umbrella", carriers[2], "$5,000,000", "$10,000 SIR", int(rev * 0.0006)),
             ("Workers' compensation", carriers[3], "Statutory / $1,000,000", "None", emp * 310),
             ("Directors and officers / EPL", carriers[4], "$2,000,000", "$25,000", int(rev * 0.0007)),
             ("Crime and fidelity", carriers[5], "$1,000,000", "$10,000", 3800 + emp * 6),
             ("Cyber liability", ins["name"], usd0(limit), usd0(retention), premium)]
    rows = []
    for i, (cov, carrier, lim, ded, prem) in enumerate(lines):
        pol = polno if cov == "Cyber liability" else "%s-%07d" % ("".join(x[0] for x in cov.split()[:3]).upper(), r.randint(10 ** 6, 10 ** 7 - 1))
        rows.append([cov, carrier, pol, eff, exp, lim, ded, int(round(prem, -1))])
    w.xlsx("Insurance/Schedule of Insurance %d-%d.xlsx" % (eff.year, exp.year),
           [sheet("Schedule", ["Coverage", "Carrier", "Policy number", "Effective", "Expires", "Limit", "Deductible or retention",
                               "Annual premium"], rows, [None, None, None, "date", "date", None, None, "money0"], sums=(7,),
                  pre=preamble(ctx, "Schedule of insurance", "Broker: %s (%s)" % (ins["broker"], ins["broker_rep"])))],
           cfo, issued + dt.timedelta(days=12))
    bhead = {"name": ins["broker"], "style": "plain", "lines": ["Commercial Insurance and Risk Management"]}
    w.pdf("Insurance/Broker Renewal Summary %d.pdf" % eff.year, "Renewal summary",
          letter(issued - dt.timedelta(days=14), addr_lines(ctx.legal, ctx.hq, cfo["name"]), "Dear %s," % cfo["first"],
                 ["Thank you for your time on the renewal call. This letter summarizes the cyber liability renewal terms "
                  "we have bound on your behalf with %s, effective %s." % (ins["name"], long_date(eff)),
                  TABLE(["Term", "Expiring", "Renewal"], [
                      ["Aggregate limit", usd0(limit), usd0(limit)],
                      ["Retention", usd0(retention // 2 if retention > 10000 else retention), usd0(retention)],
                      ["Premium", usd0(int(premium * 0.84)), usd0(premium)],
                      ["Ransomware sublimit", usd0(limit), sub(0.5)]], widths=[3, 2, 2]),
                  "The market for organizations in your sector remains firm. The underwriter increased the retention and "
                  "added a coinsurance endorsement for ransomware because multi-factor authentication is not yet "
                  "enforced on all remote access. If the VPN project is completed mid-term we can ask for the "
                  "endorsement to be removed.",
                  "We also marketed the account to three other carriers. Two declined because of the open items on "
                  "the application and one quoted a higher premium with a lower limit.",
                  "Please review the declarations carefully and let me know of any corrections."],
                 ins["broker_rep"], "Senior Account Executive", ins["broker"]),
          ins["broker_rep"], issued - dt.timedelta(days=14), letterhead=bhead, show_title=False, footer_text=ins["broker"],
          header_text="Renewal summary", color="#3B3B3B")


def _fin_misc(ctx, w):
    fin, fy = ctx.fin, ctx.fy
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    r = ctx.rng("finance/misc")
    # approval matrix
    w.xlsx("Policies/Approval Authority Matrix.xlsx",
           [sheet("Approval Matrix", ["Transaction", "Up to $2,500", "$2,501 to $25,000", "$25,001 to $100,000", "Over $100,000"], [
               ["Purchase requisitions", "Department manager", "Department head", cfo["title"], ctx.ceo["title"] + " and Board chair"],
               ["Vendor invoices without a PO", "Department head", "Department head", cfo["title"], ctx.ceo["title"]],
               ["Wire transfers", "Controller", "Controller", cfo["title"], cfo["title"] + " and " + ctx.ceo["title"]],
               ["New vendor setup", "Accounts payable and Controller", "Controller", "Controller", cfo["title"]],
               ["Contracts over one year", cfo["title"], cfo["title"], ctx.ceo["title"], "Board of Directors"],
               ["Customer refunds and credits", "Supervisor", "Department head", cfo["title"], cfo["title"]],
               ["Expense reports", "Direct manager", "Department head", cfo["title"], ctx.ceo["title"]],
               ["Capital purchases", "Department head", cfo["title"], ctx.ceo["title"], "Board of Directors"],
               ["Write-offs", "Controller", cfo["title"], cfo["title"], ctx.ceo["title"]]],
               pre=preamble(ctx, "Approval authority matrix", "Effective %s" % long_date(dt.date(fy, 1, 1))))],
           cfo, workday(dt.date(fy - 1, 12, 20)))
    d = days_ago(ctx, r, 200, 700)
    blocks, owner = policy_blocks(ctx, r, "Expense Reimbursement Policy", [
        "Submit expense reports within 30 days of the expense, with itemized receipts for anything over $25",
        "Use the corporate card for travel booked through the company and never for personal purchases",
        "Mileage is reimbursed at the IRS rate in effect on the travel date",
        "Meals while traveling are reimbursed up to $75 per day and alcohol is not reimbursed",
        "Airfare is economy class booked at least 14 days ahead unless your department head approves otherwise",
        "Expense reports are approved by your direct manager and audited on a sample basis by Finance",
    ], "Finance", d)
    w.docx("Policies/Expense Reimbursement Policy.docx", "Expense Reimbursement Policy", blocks, owner, d)
    # fixed asset register
    kinds = [("Leasehold improvements", 15, 60000, 480000), ("Furniture and fixtures", 7, 4000, 90000),
             ("Computer equipment", 3, 2500, 60000), ("Network and server equipment", 5, 6000, 85000),
             ("Vehicles", 5, 24000, 68000), ("%s implementation" % ctx.lob, 5, 80000, 520000),
             ("Office equipment", 5, 2500, 22000), ("Specialized equipment", 7, 9000, 260000)]
    pre = preamble(ctx, "Fixed asset register", "As of %s. Straight-line depreciation." % long_date(ctx.last_close))
    first = len(pre) + 2
    rows = []
    for i in range(r.randint(38, 55)):
        kind, life, lo, hi = r.choice(kinds)
        acq = ctx.today - dt.timedelta(days=r.randint(60, 365 * 9))
        cost = round(r.uniform(lo, hi), 2)
        months = min(life * 12, max(0, (ctx.last_close.year - acq.year) * 12 + ctx.last_close.month - acq.month))
        acc = round(cost * months / (life * 12.0), 2)
        rr = first + i
        rows.append(["FA-%04d" % (1001 + i * 3 + r.randint(0, 2)), kind, r.choice(ctx.offices), acq, cost, life,
                     Formula("MIN(E%d,E%d/(F%d*12)*%d)" % (rr, rr, rr, months), acc, "money"),
                     Formula("E%d-G%d" % (rr, rr), round(cost - acc, 2), "money")])
    rows.sort(key=lambda x: x[0])
    w.xlsx("Fixed Assets/Fixed Asset Register.xlsx",
           [sheet("Register", ["Asset tag", "Class", "Location", "In service", "Cost", "Life (years)",
                               "Accumulated depreciation", "Net book value"], rows,
                  [None, None, None, "date", "money", "int", "money", "money"], sums=(4, 6, 7), pre=pre)],
           analyst, workday(ctx.last_close + dt.timedelta(days=6), forward=True))
    # loan and covenants
    q_done = fin.closed(fy) // 3
    for q in range(max(1, q_done - 1), q_done + 1):
        months = range(1, 3 * q + 1)
        rev_ytd, exp_ytd = fin.revenues(fy, months), fin.expenses(fy, months)
        dep = fin.expenses(fy, months, lines=["Depreciation"])
        ebitda = rev_ytd - exp_ytd + dep
        principal = (fin.loan_original // 84) * 3 * q
        interest = int(fin.loan_balance(fy, 3 * q) * 0.0675 * q / 4.0)
        dscr = ebitda / float(principal + interest)
        cash = fin.cash(fy, 3 * q)
        qe = month_end(fy, 3 * q)
        when = workday(qe + dt.timedelta(days=r.randint(24, 40)), forward=True)
        cpre = preamble(ctx, "Covenant compliance certificate", "%s term loan. Quarter ended %s." %
                        (ctx.bank["name"], long_date(qe)))
        f = len(cpre) + 2
        rows = [["Operating income, year to date", rev_ytd - exp_ytd], ["Add back: depreciation", dep],
                ["EBITDA, year to date", Formula("B%d+B%d" % (f, f + 1), ebitda, "money0", True)],
                ["Scheduled principal, year to date", principal], ["Interest, year to date", interest],
                ["Debt service", Formula("B%d+B%d" % (f + 3, f + 4), principal + interest, "money0", True)],
                ["Debt service coverage ratio", Formula("B%d/B%d" % (f + 2, f + 5), round(dscr, 2), "num2", True)],
                ["Required minimum", Cell(1.25, "num2")],
                ["Result", "In compliance" if dscr >= 1.25 else "NOT in compliance"], [],
                ["Unrestricted cash at quarter end", cash], ["Required minimum liquidity", int(round(fin.annual_budget(fy) / 12.0, -3))],
                ["Result", "In compliance" if cash >= fin.annual_budget(fy) / 12.0 else "NOT in compliance"], [],
                ["Term loan balance at quarter end", fin.loan_balance(fy, 3 * q)],
                ["Certified by", "%s, %s" % (cfo["name"], cfo["title"])]]
        w.xlsx("Loan/Covenant Compliance Q%d FY%d.xlsx" % (q, fy),
               [{"name": "Covenants", "columns": ["Measure", "Amount"], "rows": rows, "formats": [None, "money0"],
                 "autofilter": False, "widths": [44, 20], "preamble": cpre}], cfo, when, editor=ctl)


def build_finance(ctx, out, sec):
    w = Writer(ctx, out, ctx.dept_share.get("Finance", "Finance"))
    _fin_budget(ctx, w)
    _fin_month_end(ctx, w)
    _fin_ap(ctx, w)
    _fin_ar(ctx, w)
    _fin_payroll(ctx, w)
    _fin_banking(ctx, w, sec)
    _fin_audit(ctx, w)
    _fin_cards(ctx, w)
    _fin_insurance(ctx, w)
    _fin_misc(ctx, w)


# ============================================================================ Human Resources share
BOARD_NAMES = {"government": ("Board of Commissioners", "Commissioner"), "education": ("Board of Trustees", "Trustee"),
               "legal": ("Management Committee", "Committee member"), "accounting": ("Management Committee", "Committee member"),
               "nonprofit": ("Board of Directors", "Director")}


def board_name(ctx):
    return BOARD_NAMES.get(ctx.co["meta"].get("industry"), ("Board of Directors", "Director"))


def start_salary(ctx, e):
    years = ctx.today.year - int(e["hired"][:4])
    return e["salary"] if years <= 0 else int(round(e["salary"] / (1.03 ** min(years, 6)), -2))


def merit(ctx, e):
    """(rating, increase %, prior salary) for the last review cycle; the new salary is the current one."""
    rating = _books(ctx).pay[e["sam"]]["rating"]
    pct = {2: 0.0, 3: 0.025, 4: 0.035, 5: 0.045}[rating]
    if e["is_executive"]:
        pct = 0.03
    return rating, pct, int(round(e["salary"] / (1 + pct), -1))


RATING_WORDS = {2: "Needs improvement", 3: "Meets expectations", 4: "Exceeds expectations", 5: "Outstanding"}
REVIEW_STRENGTHS = [
    "{first} is someone the team relies on. When {he} takes on a piece of work it gets finished, and it gets finished properly.",
    "{first} has built strong working relationships with {cust_p} and with colleagues in other departments.",
    "{first} knows {lob} better than almost anyone in the department and is generous about helping others with it.",
    "{first} stayed calm and organized during a difficult stretch this year when the team was short two people.",
    "{first} picks up new procedures quickly and was one of the first to adopt the changes we rolled out mid-year.",
    "{first} takes real care over accuracy. Error rates on {his} work are among the lowest on the team.",
    "{first} trained two new colleagues this year without being asked and both are doing well.",
    "{first} raises problems early and usually arrives with a suggestion for how to fix them.",
]
REVIEW_GROWTH = [
    "I would like to see {first} delegate more instead of absorbing extra work {him}self.",
    "{first} should speak up more in team meetings. {He_cap} has good ideas and too often shares them only afterwards.",
    "Documentation is an area to work on. Notes in {lob} are sometimes brief and hard for others to follow.",
    "{first} can be slow to ask for help when a task is stuck. Asking sooner would save time.",
    "Time management around month end needs attention. A few deadlines slipped by a day or two.",
    "{first} would benefit from formal training in the reporting tools so {he} is less dependent on colleagues.",
    "I have asked {first} to be more patient with colleagues who are still learning the process.",
]
REVIEW_LOW = [
    "This was a difficult year. Attendance and punctuality were raised with {first} in March and again in September.",
    "Several pieces of work had to be redone after errors that should have been caught by {first}'s own checks.",
    "{first} has not yet shown that {he} can work independently on the core tasks of the role.",
    "We agreed a written improvement plan in the fourth quarter and will review progress every two weeks.",
]
REVIEW_GOALS = [
    "Complete the {reg} refresher training by the end of the first quarter",
    "Cross-train on one additional function within {dept} by mid-year",
    "Lead one process improvement and present the result at a staff meeting",
    "Reduce rework on own tasks, measured by the monthly quality sample",
    "Mentor a new team member through their first 90 days",
    "Document two procedures that currently live only in people's heads",
    "Take part in the {lob} upgrade working group",
    "Improve turnaround time on routine requests from {cust_p}",
]


def _pronouns(e):
    f = e.get("gender") == "F"
    return {"he": "she" if f else "he", "his": "her" if f else "his", "him": "her" if f else "him",
            "He_cap": "She" if f else "He"}


def _hr_people(ctx):
    head = ctx.hr_head
    gen = role(ctx, "Human Resources", r"Generalist|Analyst|Partner|Manager", exclude=(head["sam"],))
    ben = role(ctx, "Human Resources", r"Benefit|Payroll", exclude=(head["sam"],))
    rec = role(ctx, "Human Resources", r"Recruit", exclude=(head["sam"],))
    return head, gen, ben, rec


def handbook_blocks(ctx, year=None):
    """The employee handbook (Word on the HR share, PDF on Public)."""
    regs = and_join(ctx.regs[:3])
    hr = ctx.hr_head
    sections = [
        ("Welcome", [
            "Welcome to %s. %s" % (ctx.name, ctx.c.get("mission", "")),
            "This handbook describes what you can expect from us and what we expect from you. It is not a contract of "
            "employment. Employment with %s is at will, which means that either you or the company may end it at any "
            "time, with or without cause or notice." % ctx.name,
            "If something here is unclear, ask your supervisor or Human Resources (%s, %s). Policies change. The current "
            "version of this handbook is always on %s and on the Public drive." % (hr["email"], ctx.ext(hr), ctx.intranet)]),
        ("Equal employment opportunity", [
            "%s is an equal opportunity employer. We do not discriminate on the basis of race, color, religion, sex, "
            "sexual orientation, gender identity, national origin, age, disability, veteran status or any other "
            "characteristic protected by law. This applies to hiring, pay, promotion, training and every other term of "
            "employment." % ctx.name,
            "We provide reasonable accommodation to qualified people with disabilities. Ask Human Resources."]),
        ("Hours, pay and timekeeping", [
            "The normal work week is 40 hours. Your supervisor sets your schedule. Non-exempt employees must record all "
            "time worked and may not work overtime without approval. Working off the clock is never allowed, and no "
            "supervisor may ask you to do it.",
            "Salaried employees are paid on the 15th and the last day of each month by direct deposit. Hourly employees "
            "are paid every other Friday. Review your pay statement and report any error to Finance right away."]),
        ("Time off", [
            "Full-time employees accrue paid time off from their first day: 15 days a year for the first three years, "
            "20 days from year four and 25 days from year eight. Up to five unused days carry over to the next year.",
            "The company observes eight paid holidays. The holiday calendar for each year is posted on the Public drive.",
            "Family and medical leave, jury duty, bereavement and military leave are available as required by law. "
            "Talk to Human Resources as early as you can so we can help you plan."]),
        ("Benefits", [
            "Medical, dental and vision coverage through %s begins on the first of the month after your start date. "
            "The company pays most of the employee premium. You may enroll dependents at your own cost." % ctx.health_plan,
            "You may contribute to the 401(k) plan, administered by %s, from your first paycheck. The company matches "
            "50 cents on the dollar up to 6 percent of pay. Matching contributions vest over four years." % ctx.retirement_vendor]),
        ("Conduct", [
            "We expect honesty, respect for colleagues and for the %s we serve, and care in your work. Harassment, "
            "discrimination, threats, theft, falsifying records and working under the influence of alcohol or drugs are "
            "grounds for immediate termination." % ctx.cust_p,
            "If you see or experience harassment or retaliation, report it to your supervisor, to any member of Human "
            "Resources or to %s. You will not be punished for a report made in good faith." % ctx.ceo["name"]]),
        ("Confidentiality and %s" % ctx.regs[0], [
            "In your work you may see confidential information about %s, colleagues and the business, including %s. "
            "Use it only to do your job. Do not look up records you have no work reason to see, and do not discuss "
            "them outside work or on social media." % (ctx.cust_p, and_join([lower_first(x) for x in ctx.data_classes[:3]])),
            "We are subject to %s. Violations can lead to fines for the company and to personal liability. Report any "
            "suspected loss or disclosure of information immediately to your supervisor and to %s." %
            (regs, ctx.c["emails"].get("privacy", hr["email"]))]),
        ("Computers, email and passwords", [
            "Company systems are for company business. Limited personal use is fine if it does not interfere with work. "
            "You should not expect privacy in anything you store or send on company systems, which are monitored.",
            "Never share your password, write it down where others can find it or reuse it on personal websites. Lock "
            "your screen when you step away. Do not install software or plug in unknown USB devices. Forward suspicious "
            "email to %s and do not click the links." % ctx.c["emails"].get("helpdesk", "the help desk"),
            "Save work documents to your department share (the S: drive) or to %s, not to the desktop of your "
            "computer, where they are not backed up." % ctx.lob]),
        ("Safety", [
            "Report every injury, near miss and unsafe condition to your supervisor the same day. Know the exits and "
            "the assembly point for your location. Weapons are not allowed on company property."]),
        ("Leaving the company", [
            "We ask for two weeks of written notice. On your last day you must return your badge, keys, laptop and any "
            "other company property. Accrued, unused paid time off is paid out in your final paycheck where state law "
            "requires it."]),
    ]
    blocks = [P("Employee Handbook", size=24, align="center", color=ctx.color.lstrip("#")), P(ctx.legal, align="center"),
              P("Effective January 1, %d" % (year or ctx.today.year), align="center", size=9), PB()]
    for i, (title, paras) in enumerate(sections, 1):
        blocks.append(H("%d. %s" % (i, title)))
        blocks += [P(x) for x in paras]
    blocks += [PB(), H("Acknowledgment of receipt"),
               P("I have received the %s Employee Handbook. I understand that I am responsible for reading it and for "
                 "following the policies in it, and that it is not a contract of employment." % ctx.name),
               SIG([{"name": "", "title": "", "date": ""}])]
    return blocks


def org_chart_blocks(ctx):
    blocks = [P("As of %s. Changes go to Human Resources." % long_date(ctx.today - dt.timedelta(days=ctx.today.day - 1)), size=9)]
    blocks.append(TABLE(["Executive leadership", "Title", "Phone"],
                        [[e["name"], e["title"], ctx.ext(e)] for e in ctx.emps if e["is_executive"]], widths=[3, 4, 1.2]))
    for d in ctx.dept_names:
        members = sorted(ctx.members(d), key=lambda e: (not e["is_executive"], e is not ctx.head(d), e["last"]))
        if not members:
            continue
        head = ctx.head(d)
        blocks.append(H(d, 2))
        blocks.append(P([B(head["name"]), ", %s. Reports to %s." % (head["title"], ctx.manager(head)["name"]
                                                                      if head is not ctx.ceo else "the Board")]))
        blocks.append(TABLE(["Name", "Title", "Reports to", "Location"],
                            [[e["name"], e["title"], ctx.manager(e)["name"], e.get("office", "")] for e in members if e is not head],
                            widths=[2.4, 3, 2.2, 1.6], size=9))
    return blocks


def _hr_records(ctx, w):
    head, gen, ben, rec = _hr_people(ctx)
    bk = _books(ctx)
    r = ctx.rng("hr/records")
    cols = ["Employee ID", "Last name", "First name", "Title", "Department", "Manager", "Location", "Hire date",
            "Date of birth", "SSN", "Home street", "City", "State", "ZIP", "Mobile", "Work email", "Annual salary", "FLSA", "Status"]
    fm = [None] * len(cols)
    for name, f in (("Hire date", "date"), ("Date of birth", "date"), ("SSN", "text"), ("ZIP", "text"), ("Annual salary", "money0")):
        fm[cols.index(name)] = f

    def roster(as_of):
        """The roster as the HR system would have exported it on a given day."""
        cut = as_of.isoformat()
        rows = []
        people = [e for e in ctx.emps if e["hired"] <= cut] + [f for f in ctx.former if f["hired"] <= cut < f["left"]]
        for e in sorted(people, key=lambda x: (x["last"], x["first"])):
            a = e["home_address"]
            mgr = ctx.manager(e)["name"] if e.get("id") and e is not ctx.ceo else ctx.head(e["department"])["name"] if not e.get("id") else ""
            rows.append([e["employee_no"], e["last"], e["first"], e["title"], e["department"], mgr, e.get("office", ctx.hq["city"]),
                         dt.date.fromisoformat(e["hired"]), dt.date.fromisoformat(e["dob"]) if e.get("dob") else None, e["ssn"],
                         a["street"], a["city"], a["state"], a["zip"], e.get("mobile", ""), e["email"], e["salary"],
                         "Exempt" if e["salary"] >= 58000 else "Non-exempt", "Active"])
        trows = []
        for f in sorted(ctx.former, key=lambda x: x["left"], reverse=True):
            if f["left"] <= cut:
                trows.append([f["employee_no"], f["last"], f["first"], f["title"], f["department"], dt.date.fromisoformat(f["hired"]),
                              dt.date.fromisoformat(f["left"]), f["ssn"], addr_line(f["home_address"]), f["salary"]])
        return [sheet("Active", cols, rows, fm, pre=preamble(ctx, "Employee roster", "CONFIDENTIAL. Salaried staff. "
                                                             "Exported from the HR system %s." % us_date(as_of))),
                sheet("Terminated", ["Employee ID", "Last name", "First name", "Title", "Department", "Hire date",
                                     "Last day", "SSN", "Last known address", "Final salary"], trows,
                      [None, None, None, None, None, "date", "date", "text", None, "money0"])]

    when = days_ago(ctx, r, 3, 20)
    name = "Employee Records/Employee Roster %s.xlsx" % when.strftime("%Y-%m-%d")
    w.xlsx(name, roster(when), gen, when, title="Employee roster")
    older = workday(when - dt.timedelta(days=r.randint(90, 200)))
    w.xlsx("Employee Records/Old/Employee Roster %s - Copy (%s).xlsx" % (older.strftime("%Y-%m-%d"), initials(gen)), roster(older),
           asof(ctx, gen, older, "Human Resources"), older, title="Employee roster")
    erows = [[e["employee_no"], e["name"], e["department"], e["mobile"], bk.pay[e["sam"]]["emergency"][0],
              bk.pay[e["sam"]]["emergency"][1], bk.pay[e["sam"]]["emergency"][2]]
             for e in sorted(ctx.emps, key=lambda x: (x["last"], x["first"]))]
    w.xlsx("Employee Records/Emergency Contacts.xlsx",
           [sheet("Emergency Contacts", ["Employee ID", "Employee", "Department", "Employee mobile", "Emergency contact",
                                         "Relationship", "Contact phone"], erows,
                  pre=preamble(ctx, "Emergency contacts", "Keep a printed copy in the red binder at each front desk."))],
           gen, days_ago(ctx, r, 30, 150))
    irows = []
    for e in sorted(ctx.emps, key=lambda x: x["hired"], reverse=True):
        hired = dt.date.fromisoformat(e["hired"])
        doc = bk.pay[e["sam"]]["i9_doc"]
        rr = ctx.rng("i9/" + e["sam"])
        expires = hired + dt.timedelta(days=rr.randint(700, 3400)) if doc == "U.S. Passport" else None
        irows.append([e["employee_no"], e["name"], hired, workday(hired + dt.timedelta(days=rr.randint(0, 3)), forward=True),
                      doc, expires, "%d%09d" % (hired.year, rr.randint(0, 10 ** 9 - 1)),
                      "Section 2 signed late" if rr.random() < 0.06 else ""])
    w.xlsx("Employee Records/I-9 Tracking Log.xlsx",
           [sheet("I-9 Log", ["Employee ID", "Employee", "Hire date", "I-9 completed", "Documents presented",
                              "Document expires", "E-Verify case", "Notes"], irows,
                  [None, None, "date", "date", None, "date", "text", None],
                  pre=preamble(ctx, "Form I-9 tracking log", "Forms are kept in the locked cabinet in HR, separate from personnel files."))],
           gen, days_ago(ctx, r, 10, 60))


def _hr_letters(ctx, w):
    head, gen, ben, rec = _hr_people(ctx)
    r = ctx.rng("hr/letters")
    recent = sorted((e for e in ctx.emps if e is not ctx.ceo), key=lambda e: e["hired"], reverse=True)[:12]
    for e in recent:
        hired = dt.date.fromisoformat(e["hired"])
        d = workday(hired - dt.timedelta(days=ctx.rng("offer/" + e["sam"]).randint(16, 38)))
        signer = asof(ctx, head, d, "Human Resources")
        mgr = ctx.manager(e)
        sal = start_salary(ctx, e)
        exempt = sal >= 58000
        paras = [
            "On behalf of %s, I am pleased to offer you the position of %s in our %s department, reporting to %s, %s. "
            "We were impressed by your background and we believe you will be a strong addition to the team." %
            (ctx.name, e["title"], e["department"], mgr["name"], mgr["title"]),
            TABLE(None, [["Start date", long_date(hired)], ["Location", "%s office" % e.get("office", ctx.hq["city"])],
                         ["Base pay", "%s per year, paid semi-monthly (%s per pay period). This position is %s." %
                          (usd0(sal), usd(sal / 24.0), "exempt from overtime" if exempt else "non-exempt and eligible for overtime")],
                         ["Paid time off", "15 days per year, accrued from your first day, plus eight company holidays"],
                         ["Benefits", "Medical, dental and vision through %s from the first of the month after your start "
                          "date. 401(k) with company match through %s." % (ctx.health_plan, ctx.retirement_vendor)]]
                  + ([["Annual incentive", "Target of %d%% of base pay under the leadership incentive plan" %
                       (25 if "Chief" in e["title"] else 15)]] if e["is_executive"] else []), widths=[1.8, 6.2]),
            "This offer is contingent on a satisfactory background check, verification of your eligibility to work in "
            "the United States and, where your role requires it, verification of your licenses and certifications. "
            "Please bring your identification documents on your first day so we can complete Form I-9.",
            "Employment with %s is at will. This letter is not a contract for any fixed period. On your first day "
            "Information Technology will give you your login details, and you will be asked to sign our confidentiality "
            "and acceptable use agreements." % ctx.name,
            "To accept, please sign below and return this letter by %s. If you have any questions, call me at %s." %
            (long_date(workday(d + dt.timedelta(days=7), forward=True)), signer["phone"]),
        ]
        blocks = docx_letterhead(ctx) + letter(d, addr_lines(e["name"], e["home_address"]), "Dear %s," % e["first"], paras,
                                               signer["name"], signer["title"], ctx.name)
        blocks += [RULE(), P([B("Accepted: "), "/s/ %s" % e["name"], "     Date: %s" %
                             us_date(workday(d + dt.timedelta(days=ctx.rng("offer/" + e["sam"]).randint(1, 5)), forward=True))])]
        w.docx("Offer Letters/%d/Offer Letter - %s %s.docx" % (d.year, e["first"], e["last"]), "Offer of employment", blocks,
               signer, d, show_title=False, confidential=True)
    # terminations
    reasons = [("position elimination", "Your position has been eliminated as part of a restructuring of the department. "
                "This decision is not a reflection of your performance."),
               ("performance", "As discussed in our meetings over the past several months, your performance has not met the "
                "requirements of the role despite the written improvement plan we agreed."),
               ("attendance policy", "This decision follows repeated violations of the attendance policy, which were "
                "documented in written warnings given to you earlier this year."),
               ("resignation", ""), ("resignation", "")]
    log = []
    for i, f in enumerate(ctx.former):
        left = dt.date.fromisoformat(f["left"])
        reason, text = reasons[i % len(reasons)]
        signer = asof(ctx, head, left, "Human Resources")
        sev_weeks = min(8, max(2, (left.year - int(f["hired"][:4])) * 1)) if reason == "position elimination" else 0
        log.append([f["employee_no"], f["name"], f["title"], f["department"], dt.date.fromisoformat(f["hired"]), left,
                    reason.capitalize(), "Yes" if reason in ("resignation", "position elimination") else "No",
                    round(f["salary"] / 52.0 * sev_weeks, 2), left + dt.timedelta(days=r.randint(2, 9))])
        if reason == "resignation":
            continue
        paras = ["This letter confirms that your employment with %s as %s will end effective %s." %
                 (ctx.name, f["title"], long_date(left)), text,
                 "Your final paycheck, including pay through your last day and %d hours of accrued, unused paid time off, "
                 "will be deposited on the next regular pay date. %s" %
                 (r.randint(8, 96), ("You will also receive %d weeks of severance pay (%s) if you sign and return the "
                                     "enclosed separation agreement within 21 days." %
                                     (sev_weeks, usd(f["salary"] / 52.0 * sev_weeks))) if sev_weeks else ""),
                 "Your medical, dental and vision coverage will continue through the end of this month. You will receive "
                 "a separate notice about your right to continue coverage under COBRA. Information about your 401(k) "
                 "account will come directly from %s." % ctx.retirement_vendor,
                 "Please return your badge, keys, laptop and any other company property to Human Resources today. Your "
                 "access to company systems, including %s and email, has been turned off." % ctx.lob,
                 "You remain bound by the confidentiality obligations you agreed to when you joined, including those "
                 "that protect information about our %s." % ctx.cust_p]
        blocks = docx_letterhead(ctx) + [P([B("PERSONAL AND CONFIDENTIAL")], size=9)] + \
            letter(left, addr_lines(f["name"], f["home_address"]), "Dear %s," % f["first"], [x for x in paras if x],
                   signer["name"], signer["title"], ctx.name, re_line="End of employment")
        w.docx("Terminations/%d/Termination Letter - %s %s.docx" % (left.year, f["first"], f["last"]), "End of employment",
               blocks, signer, left, show_title=False, confidential=True)
    w.xlsx("Terminations/Separation Log.xlsx",
           [sheet("Separations", ["Employee ID", "Employee", "Title", "Department", "Hire date", "Last day", "Reason",
                                  "Eligible for rehire", "Severance", "COBRA notice sent"], sorted(log, key=lambda x: x[5]),
                  [None, None, None, None, "date", "date", None, None, "money", "date"],
                  pre=preamble(ctx, "Separation log", "Voluntary and involuntary separations, salaried staff"))],
           gen, dt.date.fromisoformat(max(f["left"] for f in ctx.former)) + dt.timedelta(days=12))


def _hr_performance(ctx, w):
    head, gen, ben, rec = _hr_people(ctx)
    ry = ctx.today.year - 1 if ctx.today.month >= 3 else ctx.today.year - 2
    cutoff = "%d-10-01" % ry
    eligible = [e for e in ctx.emps if e["hired"] < cutoff and e is not ctx.ceo]
    r = ctx.rng("hr/performance")
    chosen = sorted(r.sample(eligible, min(len(eligible), 24)), key=lambda e: e["last"])
    low = next((e for e in sorted(eligible, key=lambda e: e["sam"]) if merit(ctx, e)[0] == 2 and not e["is_executive"]), None)
    if low is not None and low not in chosen:
        chosen.append(low)
    comps = ["Quality of work", "Productivity and follow-through", "Knowledge of the role", "Teamwork and communication",
             "Service to %s" % ctx.cust_p, "Compliance with policy and %s" % ctx.regs[0]]
    for e in chosen:
        rr = ctx.rng("review/" + e["sam"])
        rating, pct, prior = merit(ctx, e)
        mgr = ctx.manager(e)
        d = workday(dt.date(ry + 1, 2, rr.randint(3, 24)))
        fmt = dict(first=e["first"], cust_p=ctx.cust_p, lob=ctx.lob, dept=e["department"], reg=ctx.regs[0], **_pronouns(e))
        scores = [max(1, min(5, rating + rr.choice([0, 0, 0, 1] if rating >= 3 else [0, 0, 1]))) for _ in comps]
        notes = {1: "Well below what the role requires.", 2: "Inconsistent. Improvement needed.", 3: "Solid and dependable.",
                 4: "Consistently strong.", 5: "A model for the team."}
        if rating == 2:
            body = rr.sample(REVIEW_LOW, 3) + rr.sample(REVIEW_STRENGTHS, 1)
        else:
            body = rr.sample(REVIEW_STRENGTHS, 3 if rating >= 4 else 2) + rr.sample(REVIEW_GROWTH, 1 if rating >= 4 else 2)
        blocks = [
            P("Annual Performance Review, %d" % ry, style="Subtitle"),
            TABLE(None, [["Employee", "%s (%s)" % (e["name"], e["employee_no"])], ["Title", e["title"]],
                         ["Department", e["department"]], ["Reviewer", ctx.who(mgr)],
                         ["Review period", "January 1 to December 31, %d" % ry], ["Hire date", long_date(dt.date.fromisoformat(e["hired"]))]],
                  widths=[2, 6]),
            H("Ratings", 2),
            P("Scale: 1 unsatisfactory, 2 needs improvement, 3 meets expectations, 4 exceeds expectations, 5 outstanding.", size=9),
            TABLE(["Competency", "Rating", "Comment"], [[c, str(s), notes[s]] for c, s in zip(comps, scores)],
                  widths=[3.4, 0.8, 3.8]),
            P([B("Overall rating: %d, %s" % (rating, RATING_WORDS[rating]))]),
            H("Manager's summary", 2)] + [P(x.format(**fmt)) for x in body] + [
            H("Goals for %d" % (ry + 1), 2),
            BUL([g.format(**fmt) for g in rr.sample(REVIEW_GOALS, 3)]),
            H("Compensation", 2),
            P("Base salary before review: %s. %s" % (usd0(prior), (
                "Approved merit increase of %.1f%%, bringing base salary to %s effective March 1, %d." %
                ((e["salary"] / float(prior) - 1) * 100, usd0(e["salary"]), ry + 1)) if pct else
                "No merit increase this cycle. Compensation will be reviewed again when the improvement plan is complete.")),
            H("Employee comments", 2),
            P(rr.choice(["I appreciate the feedback and agree with the goals we set.", "Thank you. I would like to talk "
                         "about a path to a senior role during the coming year.", "No comments.", "I agree with the review. "
                         "I would like more training time on %s." % ctx.lob,
                         "I do not agree with all of the ratings but I understand the expectations going forward."])),
            SIG([{"name": e["name"], "title": "Employee", "date": us_date(d + dt.timedelta(days=rr.randint(0, 6))), "signed": True},
                 {"name": mgr["name"], "title": mgr["title"], "date": us_date(d), "signed": True}]),
        ]
        w.docx("Performance/%d Annual Reviews/%s, %s - %d Review.docx" % (ry, e["last"], e["first"], ry),
               "%s: %d performance review" % (e["name"], ry), blocks, mgr, d, confidential=True)
    # merit worksheet for everyone
    pre = preamble(ctx, "%d merit increase worksheet" % (ry + 1), "CONFIDENTIAL. Increases effective March 1, %d. Approved by %s." %
                   (ry + 1, ctx.ceo["name"]))
    first = len(pre) + 2
    rows = []
    for i, e in enumerate(sorted(eligible, key=lambda x: (x["department"], x["last"]))):
        rating, pct, prior = merit(ctx, e)
        rr = first + i
        rows.append([e["employee_no"], e["name"], e["department"], e["title"], rating, prior, e["salary"],
                     Formula("G%d-F%d" % (rr, rr), e["salary"] - prior, "money0"),
                     Formula("IF(F%d=0,0,G%d/F%d-1)" % (rr, rr, rr), e["salary"] / float(prior) - 1, "pct")])
    d = workday(dt.date(ry + 1, 2, 26))
    w.xlsx("Performance/%d Merit Increase Worksheet.xlsx" % (ry + 1),
           [sheet("Merit", ["Employee ID", "Employee", "Department", "Title", "Rating", "Current salary", "New salary",
                            "Increase", "Increase %"], rows, [None, None, None, None, "int", "money0", "money0", "money0", "pct"],
                  sums=(5, 6, 7), pre=pre)], asof(ctx, head, d, "Human Resources"), d, editor=ctx.cfo)
    if low is not None:
        mgr = ctx.manager(low)
        d = days_ago(ctx, r, 30, 80)
        fmt = dict(first=low["first"], **_pronouns(low))
        blocks = memo_head(ctx, ctx.who(low), mgr, d, "Performance improvement plan", cc=head["name"], confidential=True)
        blocks += [
            P("{first}, this memo follows our conversation today. It sets out where your performance is not meeting the "
              "requirements of your role, what needs to change and how we will support you. The plan runs for 60 days "
              "from the date of this memo.".format(**fmt)),
            H("Areas of concern", 2),
            BUL(["Accuracy: errors in routine work that required rework by colleagues on at least six occasions since the annual review",
                 "Timeliness: tasks carried past their due date without telling the supervisor beforehand",
                 "Attendance: four unplanned absences and seven late arrivals in the past quarter"]),
            H("What we expect", 2),
            TABLE(["Goal", "Measure", "Review"], [
                ["Accuracy", "No more than one error per week in the quality sample", "Weekly"],
                ["Timeliness", "All assigned tasks completed by the due date or escalated a day ahead", "Weekly"],
                ["Attendance", "No unplanned absences without a call before the start of the shift", "Every two weeks"]],
                widths=[1.6, 4.8, 1.6]),
            H("Support", 2),
            P("I will meet with you every Tuesday for 30 minutes. %s will arrange refresher training on %s during the "
              "first two weeks. If something outside work is affecting you, the employee assistance program is "
              "confidential and free." % (gen["name"], ctx.lob)),
            P("If the goals above are not met and sustained, further action may follow, up to and including termination "
              "of employment. I want this plan to succeed and I will do my part."),
            SIG([{"name": low["name"], "title": "Employee", "date": us_date(d), "signed": True},
                 {"name": mgr["name"], "title": mgr["title"], "date": us_date(d), "signed": True}]),
        ]
        w.docx("Performance/Improvement Plans/PIP - %s %s.docx" % (low["first"], low["last"]), "Performance improvement plan",
               blocks, mgr, d, show_title=False, confidential=True)


def _hr_benefits(ctx, w):
    head, gen, ben, rec = _hr_people(ctx)
    bk = _books(ctx)
    year = ctx.today.year
    r = ctx.rng("hr/benefits")
    rows = []
    for e in sorted(ctx.emps, key=lambda x: (x["last"], x["first"])):
        p = bk.pay[e["sam"]]
        rr = ctx.rng("benefits/" + e["sam"])
        deps = 0 if p["plan"][0].endswith("Employee") or p["plan"][0] == "Waived" else 1 if p["plan"][0].endswith("Spouse") else rr.randint(2, 4)
        rows.append([e["employee_no"], e["name"], dt.date.fromisoformat(e["dob"]), e["ssn"], p["plan"][0], deps, p["plan"][1],
                     rr.choice(["Yes", "Yes", "No"]), rr.choice(["Yes", "No"]), p["k401"],
                     rr.choice([0, 0, 0, 500, 1000, 1500, 2500]),
                     rr.choice(["Spouse", "Spouse", "Children", "Parent", "Estate", "Sibling"])])
    d = min(ctx.today, workday(dt.date(year - 1 if ctx.today.month < 11 else year, 11, 22)))
    plan_year = d.year + 1
    w.xlsx("Benefits/%d Open Enrollment Elections.xlsx" % plan_year,
           [sheet("Elections", ["Employee ID", "Employee", "Date of birth", "SSN", "Medical plan", "Dependents covered",
                                "Employee cost per pay period", "Dental", "Vision", "401(k) deferral", "FSA election",
                                "Life insurance beneficiary"], rows,
                  [None, None, "date", "text", None, "int", "money", None, None, "pct0", "money0", None],
                  pre=preamble(ctx, "%d open enrollment elections" % plan_year, "Carrier: %s. File sent to carrier %s." %
                               (ctx.health_plan, us_date(d))))], ben, d)
    crow = [[e["employee_no"], e["last"], e["first"], e["ssn"], dt.date.fromisoformat(e["dob"]), dt.date.fromisoformat(e["hired"]),
             e["salary"], bk.pay[e["sam"]]["k401"], round(e["salary"] * bk.pay[e["sam"]]["k401"], 2),
             round(e["salary"] * min(bk.pay[e["sam"]]["k401"], 0.06) * 0.5, 2)]
            for e in sorted(ctx.emps, key=lambda x: (x["last"], x["first"]))]
    cd = min(ctx.today, workday(dt.date(ctx.today.year, 1, 29)))
    w.xlsx("Benefits/401k Census %d.xlsx" % (cd.year - 1),
           [sheet("Census", ["Employee ID", "Last name", "First name", "SSN", "Date of birth", "Hire date", "Plan compensation",
                             "Deferral %", "Employee deferrals", "Employer match"], crow,
                  [None, None, None, "text", "date", "date", "money0", "pct0", "money", "money"], sums=(6, 8, 9),
                  pre=preamble(ctx, "401(k) plan census, plan year %d" % (cd.year - 1), "Prepared for %s" % ctx.retirement_vendor))],
           ben, cd)
    plans = [[n, usd(c), usd(round(c * 3.6 + 310, 2)) if c else "", "24"] for n, c in MEDICAL_PLANS]
    w.pdf("Benefits/%d Benefits Guide.pdf" % plan_year, "%d Benefits Guide" % plan_year,
          [P("This guide summarizes the benefits available to regular full-time employees of %s for the %d plan year. "
             "Open enrollment runs for two weeks in November. Changes outside open enrollment are allowed only after "
             "a qualifying life event, and must be made within 30 days of the event." % (ctx.name, plan_year)),
           H("Medical plans (%s)" % ctx.health_plan, 2),
           TABLE(["Plan and tier", "Your cost per pay period", "Company cost per pay period", "Pay periods"], plans,
                 widths=[3, 2, 2.2, 1]),
           P("The PPO has a $750 individual deductible and $30 office visit copay. The HDHP has a $2,000 individual "
             "deductible and can be paired with a health savings account, to which the company contributes $500 a year."),
           H("Dental and vision", 2),
           P("Dental coverage pays 100% of preventive care, 80% of basic services and 50% of major services, up to "
             "$1,500 per person per year. Vision coverage includes an annual exam and a $150 frame allowance."),
           H("Retirement", 2),
           P("You may defer up to the IRS limit into the 401(k) plan with %s. The company matches 50%% of the first 6%% "
             "you contribute. You are always fully vested in your own contributions. The match vests 25%% per year." %
             ctx.retirement_vendor),
           H("Life and disability", 2),
           P("The company provides life insurance of one times your base salary and long-term disability coverage at "
             "no cost to you. Additional life insurance is available at group rates."),
           H("Questions", 2),
           P("%s, %s, %s, %s." % (ben["name"], ben["title"], ctx.ext(ben), ben["email"]))],
          ben, workday(d - dt.timedelta(days=20)))
    # leave tracker
    lrows = []
    for e in r.sample(ctx.emps, min(len(ctx.emps), 9)):
        start = ctx.today - dt.timedelta(days=r.randint(5, 330))
        weeks = r.choice([2, 4, 6, 8, 12, 12])
        end = start + dt.timedelta(days=7 * weeks)
        lrows.append([e["employee_no"], e["name"], e["department"],
                      r.choice(["FMLA: own health condition", "FMLA: birth or adoption", "FMLA: care of family member",
                                "Short-term disability", "Personal leave (unpaid)", "Military leave"]), start, end,
                      weeks, "Returned" if end < ctx.today else "On leave", "Yes" if r.random() < 0.8 else "Pending"])
    w.xlsx("Leave/Leave of Absence Tracker %d.xlsx" % ctx.today.year,
           [sheet("Leaves", ["Employee ID", "Employee", "Department", "Leave type", "Start", "Expected return", "Weeks",
                             "Status", "Certification received"], sorted(lrows, key=lambda x: x[4]),
                  [None, None, None, None, "date", "date", "int", None, None],
                  pre=preamble(ctx, "Leave of absence tracker", "CONFIDENTIAL. Medical details are kept in the separate medical file."))],
           ben, days_ago(ctx, r, 2, 12))


def _hr_misc(ctx, w, sec):
    head, gen, ben, rec = _hr_people(ctx)
    bk = _books(ctx)
    fy = ctx.fy
    r = ctx.rng("hr/misc")
    # training
    courses = ["Harassment prevention", "Security awareness", "%s annual training" % ctx.regs[0], "Workplace safety",
               "Code of conduct attestation"]
    year = ctx.today.year
    rows = []
    for e in sorted(ctx.emps, key=lambda x: (x["department"], x["last"])):
        rr = ctx.rng("training/" + e["sam"])
        row = [e["employee_no"], e["name"], e["department"]]
        done = 0
        for _ in courses:
            if rr.random() < 0.86:
                day = dt.date(year, 1, 1) + dt.timedelta(days=rr.randint(10, max(11, (ctx.today - dt.date(year, 1, 1)).days)))
                row.append(min(day, ctx.today))
                done += 1
            else:
                row.append("Overdue")
        rows.append(row + ["%d of %d" % (done, len(courses))])
    w.xlsx("Training/Training Completion %d.xlsx" % year,
           [sheet("Completion", ["Employee ID", "Employee", "Department"] + courses + ["Complete"], rows,
                  [None, None, None] + ["date"] * len(courses) + [None],
                  pre=preamble(ctx, "Required training completion, %d" % year, "Exported from the learning system"))],
           gen, days_ago(ctx, r, 3, 25))
    # org chart and handbook
    d = days_ago(ctx, r, 20, 90)
    w.docx("Org Chart/Organization Chart %s.docx" % d.strftime("%Y-%m"), "%s organization chart" % ctx.name,
           org_chart_blocks(ctx), gen, d)
    hd = workday(dt.date(ctx.today.year - 1, 12, 15))
    w.docx("Handbook/Employee Handbook %d.docx" % ctx.today.year, "Employee Handbook", handbook_blocks(ctx),
           asof(ctx, head, hd, "Human Resources"), hd, show_title=False, revision=r.randint(14, 40))
    w.docx("Handbook/Old/Employee Handbook %d - working copy %s.docx" % (ctx.today.year - 1, initials(gen)),
           "Employee Handbook", handbook_blocks(ctx, ctx.today.year - 1)[:-3], asof(ctx, gen, hd - dt.timedelta(days=380), "Human Resources"),
           hd - dt.timedelta(days=380), show_title=False)
    # salary bands from the real payroll
    groups = {}
    for e in ctx.emps:
        groups.setdefault((e["department"], e["title"]), []).append(e["salary"])
    brows = []
    for (dept, title), sal in sorted(groups.items()):
        lo, hi = int(min(sal) * 0.88 // 1000 * 1000), int(-(-max(sal) * 1.12 // 1000) * 1000)
        brows.append([dept, title, len(sal), lo, (lo + hi) // 2, hi, int(sum(sal) / len(sal)),
                      round(sum(sal) / len(sal) / ((lo + hi) / 2.0), 2)])
    bd = workday(dt.date(fy, 1, 20))
    w.xlsx("Compensation/Salary Bands FY%d.xlsx" % fy,
           [sheet("Bands", ["Department", "Title", "Incumbents", "Minimum", "Midpoint", "Maximum", "Average actual",
                            "Compa-ratio"], brows, [None, None, "int", "money0", "money0", "money0", "money0", "num2"],
                  pre=preamble(ctx, "Salary bands, FY%d" % fy, "CONFIDENTIAL. Do not share outside HR and the leadership team."))],
           asof(ctx, head, bd, "Human Resources"), bd, editor=ctx.cfo)
    budget_oi = ctx.fin.annual_revenue(fy) - ctx.fin.annual_budget(fy)
    blocks = [P("FY%d Annual Incentive Plan" % fy, style="Subtitle"),
              P("This plan rewards eligible employees when %s meets its financial and service goals for the fiscal year. "
                "It is approved each year by the %s and may be changed or withdrawn at any time." % (ctx.name, board_name(ctx)[0])),
              H("Eligibility", 2),
              P("Regular employees hired before October 1 who are employed on the payment date and whose last performance "
                "rating was 3 (meets expectations) or higher."),
              H("Targets", 2),
              TABLE(["Level", "Target as % of base pay"], [["Chief executive", "40%"], ["Other executives", "25%"],
                                                         ["Directors and senior managers", "15%"], ["Managers and supervisors", "10%"],
                                                         ["All other eligible staff", "4%"]], widths=[4, 2.4]),
              H("Funding", 2),
              P("The pool funds only if operating income for FY%d reaches at least 90%% of the budget of %s. At 90%% of "
                "budget the pool funds at 50%% of target. At budget it funds at 100%%, and at 115%% of budget or better it "
                "funds at the maximum of 150%%." % (fy, usd0(budget_oi))),
              H("Measures", 2),
              TABLE(["Measure", "Weight"], [["Operating income against budget", "50%"],
                                            ["%s satisfaction" % ctx.cust_s.capitalize(), "20%"],
                                            ["Quality and compliance scorecard", "20%"], ["Employee retention", "10%"]],
                    widths=[4, 2.4]),
              P("Payments, if any, are made by March 15 following the end of the fiscal year, after the audit.")]
    w.docx("Compensation/FY%d Annual Incentive Plan.docx" % fy, "Annual incentive plan", blocks,
           asof(ctx, head, bd, "Human Resources"), bd, show_title=False, confidential=True)
    # employee relations
    ops = [d["name"] for d in ctx.depts if d["name"] not in STANDARD_DEPTS and len(ctx.members(d["name"])) >= 3]
    dept = r.choice(ops or ctx.dept_names)
    staff = [e for e in ctx.members(dept) if not e["is_executive"]]
    sup = next((e for e in staff if SINGULAR_TITLE.search(e["title"])), staff[0])
    others = [e for e in staff if e is not sup]
    comp, wit = (r.sample(others, 2) if len(others) >= 2 else (others + [ctx.ceo, ctx.ceo])[:2])
    opened = days_ago(ctx, r, 45, 140)
    closed = workday(opened + dt.timedelta(days=r.randint(12, 24)), forward=True)
    case = "ER-%d-%03d" % (opened.year, r.randint(4, 31))
    blocks = memo_head(ctx, ctx.who(head), gen, closed, "Investigation report, case %s" % case, cc="Personnel file (restricted)",
                       confidential=True)
    blocks += [
        H("Complaint", 2),
        P("On %s, %s (%s, %s) came to Human Resources to report concerns about the conduct of %s, %s. %s said that on "
          "several occasions %s had criticized %s work in front of colleagues in a raised voice, had made remarks about "
          "%s age, and had changed the schedule to give %s the least popular shifts after %s raised the matter directly." %
          (long_date(opened), comp["name"], comp["title"], dept, sup["name"], sup["title"], comp["first"], sup["first"],
           _pronouns(comp)["his"], _pronouns(comp)["his"], _pronouns(comp)["him"], _pronouns(comp)["he"])),
        H("Steps taken", 2),
        BUL(["Interviewed %s on %s and again on %s" % (comp["name"], us_date(opened), us_date(opened + dt.timedelta(days=6))),
             "Interviewed %s on %s" % (sup["name"], us_date(workday(opened + dt.timedelta(days=3), forward=True))),
             "Interviewed %s and two other members of the team as witnesses" % wit["name"],
             "Reviewed the posted schedules for the previous twelve weeks",
             "Reviewed email between the parties, provided by Information Technology at my request"]),
        H("Findings", 2),
        NUM(["The allegation of public criticism in a raised voice is substantiated. Three witnesses described the same "
             "two incidents independently.",
             "The allegation of age-related remarks is partly substantiated. One remark was confirmed by a witness. %s "
             "says it was meant as a joke." % sup["first"],
             "The allegation of retaliation through scheduling is not substantiated. The schedule change applied to the "
             "whole team and was planned before the complaint."]),
        H("Outcome", 2),
        P("%s received a written warning on %s and will complete supervisor training within 60 days. %s was told the "
          "outcome in general terms and reminded that retaliation of any kind should be reported at once. I will check "
          "in with %s at 30 and 90 days." % (sup["name"], us_date(closed), comp["first"], comp["first"])),
        P("Interview notes are in the restricted case file in HR. This report must not be placed in either employee's "
          "general personnel file."),
    ]
    w.docx("Employee Relations/Investigation Report %s.docx" % case, "Investigation report %s" % case, blocks, gen, closed,
           show_title=False, confidential=True)
    cats = ["Attendance", "Conduct", "Harassment complaint", "Pay dispute", "Accommodation request", "Policy violation",
            "Performance", "Workplace injury"]
    crow = []
    for i in range(r.randint(10, 16)):
        od = ctx.today - dt.timedelta(days=r.randint(8, 500))
        e = r.choice(ctx.emps)
        done = od + dt.timedelta(days=r.randint(3, 40))
        crow.append(["ER-%d-%03d" % (od.year, r.randint(1, 60)), od, e["department"], "%s.%s." % (e["first"][0], e["last"][0]),
                     r.choice(cats), r.choice([gen["name"], head["name"]]), done if done < ctx.today else None,
                     r.choice(["Coaching", "Written warning", "No action", "Resolved informally", "Accommodation granted",
                               "Final warning"]) if done < ctx.today else "Open"])
    crow.append([case, opened, dept, "%s.%s." % (comp["first"][0], comp["last"][0]), "Harassment complaint", gen["name"], closed,
                 "Written warning"])
    w.xlsx("Employee Relations/ER Case Log.xlsx",
           [sheet("Cases", ["Case", "Opened", "Department", "Employee", "Category", "Investigator", "Closed", "Outcome"],
                  sorted(crow, key=lambda x: x[1]), [None, "date", None, None, None, None, "date", None],
                  pre=preamble(ctx, "Employee relations case log", "RESTRICTED. HR staff only."))], gen, closed + dt.timedelta(days=2))
    # onboarding: the IT setup sheet with the first-day password
    m = ctx.today.month
    season_start = dt.date(ctx.today.year - (1 if m in (1, 2) else 0), 12 if m in (12, 1, 2) else 3 if m <= 5 else 6 if m <= 8 else 9, 1)
    sd = max(season_start, ctx.today - dt.timedelta(days=r.randint(3, 12)))
    pattern_now = "%s%d!" % ("Winter" if m in (12, 1, 2) else "Spring" if m <= 5 else "Summer" if m <= 8 else "Autumn", ctx.today.year)
    seasonal = sorted((e for e in ctx.emps if e.get("password_class") == "seasonal"), key=lambda e: e["hired"], reverse=True)
    ex = seasonal[0] if seasonal else None
    hd_e = ctx.helpdesk
    share = ctx.dept_share.get(ex["department"], "Public") if ex else "Public"
    blocks = [
        P("For new employees and their managers. Prepared by Information Technology and handed out by Human Resources "
          "on the first day.", style="Subtitle"),
        H("Before the first day", 2),
        P("Managers: send the new hire form to %s at least five working days before the start date. IT cannot create "
          "an account or order a laptop without it. Tell us which department share and which %s role the person needs." %
          (ctx.c["emails"].get("helpdesk", hd_e["email"]), ctx.lob)),
        H("Your account", 2),
        TABLE(None, [["Username", "First initial and last name, all lower case. Example: %s" % (ex["sam"] if ex else "jsmith")],
                     ["Email address", "first.last@%s" % ctx.domain],
                     ["First password", "The current season, the four-digit year and an exclamation mark. Right now that is %s" % pattern_now],
                     ["Changing it", "Windows asks you to choose a new password the first time you sign in. Pick something "
                      "at least 12 characters long that you do not use anywhere else."],
                     ["If you are locked out", "Call the help desk. Resets use the same first password pattern, so you "
                      "will be told the season and year over the phone."]], widths=[2, 6]),
        P("The same password signs you in to Windows, email, the VPN, %s and the %s staff portal." % (ctx.intranet, ctx.p["portal"]["name"])),
    ]
    if ex:
        blocks += [
            H("Example setup sheet", 2),
            P("This is the sheet the help desk printed for %s (%s, %s) after resetting the account this month. Your own "
              "sheet will look the same." % (ex["name"], ex["title"], ex["department"])),
            CARD("IT setup sheet", [("Name", ex["name"]), ("Username", "%s\\%s" % (ctx.netbios, ex["sam"])),
                                    ("Email", ex["email"]), ("Temporary password", ex["password"]),
                                    ("Department drive (S:)", "\\\\fs01\\%s" % share), ("Public drive (P:)", "\\\\fs01\\Public")],
                 footer="Issued by the IT help desk. Change your password at first sign-in."),
        ]
    blocks += [
        H("Drives and printers", 2),
        BUL(["S: is your department share. Save your work there, not on the desktop.",
             "P: is the Public drive, with forms, templates, the handbook and the phone list.",
             "Printers install themselves when you sign in. Scans from the copier arrive in the Scans folder."]),
        H("Working remotely", 2),
        P("The VPN connects automatically on company laptops when you are away from the office. If it does not, check "
          "that you are signed in with your company account and call the help desk."),
        H("Help", 2),
        P("Help desk: %s, %s, %s. For anything urgent outside office hours call %s on %s." %
          (hd_e["name"], ctx.ext(hd_e), ctx.c["emails"].get("helpdesk", hd_e["email"]), ctx.sysadmin["name"], ctx.sysadmin["mobile"])),
    ]
    rel = "Onboarding/New Hire IT Setup.docx"
    w.docx(rel, "New hire IT setup", blocks, hd_e, sd, editor=gen)
    if ex:
        sec.add(w.prefix.rstrip("/"), rel, "First-day and reset password pattern (season, year, exclamation mark) with a working domain "
                "login for %s (%s)" % (ex["name"], ex["title"]), system="Active Directory domain %s" % ctx.netbios,
                username=ex["sam"], password=ex["password"])
    else:
        sec.add(w.prefix.rstrip("/"), rel, "First-day and reset password pattern (season, year, exclamation mark)", system="Active Directory",
                password=pattern_now)
    d2 = days_ago(ctx, r, 60, 300)
    w.docx("Onboarding/New Hire Checklist.docx", "New hire checklist",
           [P("Complete for every new employee and file in the personnel folder.", style="Subtitle"),
            TABLE(["When", "Task", "Owner", "Done"], [
                ["Offer accepted", "Send welcome email and background check authorization", rec["name"], ""],
                ["Offer accepted", "Submit new hire form to IT and request %s access" % ctx.lob, "Hiring manager", ""],
                ["Week before", "Confirm workspace, badge and equipment", "Hiring manager", ""],
                ["Day 1", "Form I-9, Form W-4, direct deposit form, emergency contact form", gen["name"], ""],
                ["Day 1", "Handbook acknowledgment, confidentiality and acceptable use agreements", gen["name"], ""],
                ["Day 1", "Hand over IT setup sheet and walk through first sign-in", "IT help desk", ""],
                ["Week 1", "Benefits overview and enrollment", ben["name"], ""],
                ["Week 1", "%s privacy and security awareness training" % ctx.regs[0], "Hiring manager", ""],
                ["Day 30", "Check-in with HR", gen["name"], ""],
                ["Day 90", "End of introductory period review", "Hiring manager", ""]], widths=[1.3, 4.3, 1.7, 0.7])],
           gen, d2)
    w.docx("Onboarding/Orientation Schedule.docx", "New employee orientation schedule",
           [P("Orientation is held on the first Monday of each month in the %s training room." % ctx.hq["city"], style="Subtitle"),
            TABLE(["Time", "Session", "Presenter"], [
                ["8:30", "Welcome, paperwork and badge photos", gen["name"]],
                ["9:15", "Who we are: history, mission and values", ctx.ceo["name"]],
                ["10:00", "Pay, time off and benefits", ben["name"]],
                ["10:45", "Break", ""],
                ["11:00", "Privacy, confidentiality and %s" % ctx.regs[0], ctx.head(next((n for n in ctx.dept_names if re.search("Compliance|Legal|Risk|Quality", n)), "Human Resources"))["name"]],
                ["11:45", "Lunch with your manager", ""],
                ["1:00", "Computers, passwords and %s" % ctx.lob, hd_e["name"]],
                ["2:00", "Safety and emergency procedures", ctx.head(next((n for n in ctx.dept_names if re.search("Facilit|Safety|Operations|Plant", n)), "Human Resources"))["name"]],
                ["2:30", "Tour and introductions", "Your manager"]], widths=[1, 5, 2.2])], gen, d2 + dt.timedelta(days=5))
    # recruiting
    jobs = ctx.p.get("jobs") or []
    jrows = []
    for i, j in enumerate(jobs[:8]):
        title = j.get("title", "Open position")
        dept = j.get("department") if j.get("department") in ctx.dept_names else r.choice(ctx.dept_names)
        lo = r.randrange(42000, 98000, 1000)
        opened_d = ctx.today - dt.timedelta(days=r.randint(6, 120))
        jrows.append(["REQ-%d-%03d" % (opened_d.year, 10 + i * 3 + r.randint(0, 2)), title, dept, ctx.head(dept)["name"],
                      j.get("location", ctx.hq["city"]), opened_d, lo, lo + r.randrange(8000, 24000, 1000), r.randint(3, 60),
                      r.choice(["Sourcing", "Phone screens", "On-site interviews", "Offer out", "On hold"]), rec["name"]])
    if jrows:
        w.xlsx("Recruiting/Open Requisitions.xlsx",
               [sheet("Requisitions", ["Req", "Title", "Department", "Hiring manager", "Location", "Opened", "Range low",
                                       "Range high", "Applicants", "Stage", "Recruiter"], jrows,
                      [None, None, None, None, None, "date", "money0", "money0", "int", None, None],
                      pre=preamble(ctx, "Open requisitions", "Updated weekly"))], rec, days_ago(ctx, r, 1, 8))
        crows = []
        for jr in jrows[:5]:
            for _ in range(r.randint(2, 5)):
                nm = ctx.person(r)
                crows.append([jr[0], jr[1], nm, ctx.phone(r), "%s@%s" % (slug(nm), r.choice(pools.CUSTOMER_MAIL_DOMAINS)),
                              ctx.business(r), r.randrange(40000, 120000, 500),
                              r.choice(["Applied", "Phone screen", "Interview", "Reference check", "Offer", "Declined"]),
                              r.choice(["Strong", "Good", "Maybe", "No"])])
        w.xlsx("Recruiting/Candidate Tracker.xlsx",
               [sheet("Candidates", ["Req", "Position", "Candidate", "Phone", "Email", "Current employer", "Salary expectation",
                                     "Stage", "Rating"], crows, [None, None, None, None, None, None, "money0", None, None],
                      pre=preamble(ctx, "Candidate tracker", "Do not forward. Contains personal information about applicants."))],
               rec, days_ago(ctx, r, 1, 6))
        for jr in jrows[:3]:
            nm = ctx.person(r)
            d = days_ago(ctx, r, 5, 50)
            mgr = ctx.head(jr[2])
            w.docx("Recruiting/Interview Notes/%s - %s.docx" % (safe_name(jr[1]), nm), "Interview notes",
                   [KV([("Candidate", nm), ("Position", "%s (%s)" % (jr[1], jr[0])), ("Date", long_date(d)),
                        ("Interviewers", "%s; %s" % (mgr["name"], rec["name"]))]), RULE(),
                    H("Background", 3),
                    P("%d years of relevant experience, most recently at %s. Left the previous role because of %s. Available "
                      "with %s notice." % (r.randint(2, 14), ctx.business(r), r.choice(["a relocation", "limited room to grow",
                                                                                         "a reorganization", "the commute"]),
                                           r.choice(["two weeks", "three weeks", "one month"]))),
                    H("Strengths", 3),
                    BUL(r.sample(["Clear communicator, gave specific examples", "Direct experience with systems similar to %s" % ctx.lob,
                                  "Understands %s requirements" % ctx.regs[0], "Has supervised a small team",
                                  "Good questions about how the department works", "References offered without being asked"], 3)),
                    H("Concerns", 3),
                    BUL(r.sample(["Salary expectation is at the top of our range", "Three jobs in the last five years",
                                  "No experience with our specific software", "Seemed unsure about the schedule requirements",
                                  "Commute is over 45 minutes"], 2)),
                    H("Recommendation", 3),
                    P(r.choice(["Move to final interview with %s." % ctx.manager(mgr)["first"], "Make an offer at the midpoint of the range.",
                                "Hold while we see the remaining candidates.", "Do not proceed."]))], rec, d, show_title=True)
    # policies
    for title, pts, lo in (
            ("Paid Time Off and Leave Policy", ["Request planned time off in the HR system at least two weeks ahead",
                                                "Supervisors approve requests in the order received, subject to coverage",
                                                "Unplanned absences must be called in before the start of the shift",
                                                "Absences of more than three days for illness need a note from a provider",
                                                "Up to five unused days carry over and the rest are forfeited on December 31"], 150),
            ("Remote Work Policy", ["Remote work is approved by the department head for roles that can be done off site",
                                    "Use only company laptops and the company VPN for work",
                                    "Do not print or store %s information at home" % ctx.cust_s,
                                    "Be reachable by phone and chat during your scheduled hours",
                                    "Remote arrangements are reviewed every six months and can be withdrawn"], 240),
            ("Anti-Harassment and Non-Retaliation Policy", ["Harassment of any kind by or toward employees, %s or vendors is prohibited" % ctx.cust_p,
                                                            "Report concerns to a supervisor, to Human Resources or to any executive",
                                                            "Every report is investigated promptly and as confidentially as possible",
                                                            "Retaliation against anyone who reports in good faith is itself grounds for termination",
                                                            "Supervisors who learn of possible harassment must report it within one business day"], 320),
            ("Progressive Discipline Procedure", ["Most performance and conduct problems are handled in steps: coaching, written warning, final warning, termination",
                                                  "Serious misconduct may result in immediate termination without earlier steps",
                                                  "Human Resources reviews every written warning before it is given",
                                                  "The employee may add a written response to any warning",
                                                  "Warnings stay active for twelve months"], 400)):
        rr = ctx.rng("hr/policy/" + title)
        d = days_ago(ctx, rr, lo, lo + 300)
        blocks, owner = policy_blocks(ctx, rr, title, pts, "Human Resources", d)
        w.docx("Policies/%s.docx" % title, title, blocks, owner, d)
    # headcount and turnover
    yr = ctx.today.year
    trow = []
    for dn in ctx.dept_names:
        end = len(ctx.members(dn))
        hires = sum(1 for e in ctx.members(dn) if e["hired"][:4] == str(yr))
        terms = sum(1 for f in ctx.former if f["department"] == dn and f["left"][:4] == str(yr))
        start = end - hires + terms
        trow.append([dn, start, hires, terms, end, terms / float(max(1, (start + end) / 2.0))])
    w.xlsx("Reports/Headcount and Turnover %d.xlsx" % yr,
           [sheet("Headcount", ["Department", "January 1", "Hires", "Separations", "Current", "Turnover (annualized)"], trow,
                  [None, "int", "int", "int", "int", "pct"], sums=(1, 2, 3, 4),
                  pre=preamble(ctx, "Headcount and turnover, salaried staff, %d" % yr, "Year to date through %s" % us_date(ctx.today - dt.timedelta(days=4))))],
           gen, workday(ctx.today - dt.timedelta(days=4)))


def build_hr(ctx, out, sec):
    w = Writer(ctx, out, ctx.dept_share.get("Human Resources", "HR"))
    _hr_records(ctx, w)
    _hr_letters(ctx, w)
    _hr_performance(ctx, w)
    _hr_benefits(ctx, w)
    _hr_misc(ctx, w, sec)


# ============================================================================ Executive share
def _quarters(ctx, n=4):
    """The last ``n`` completed quarters as (fiscal year, quarter), newest last, each with actual figures."""
    fy, q = ctx.fy, ctx.fin.closed(ctx.fy) // 3
    out = []
    while len(out) < n:
        if q < 1:
            fy, q = fy - 1, 4
            if fy < ctx.fy - 1:
                break
        out.append((fy, q))
        q -= 1
    return list(reversed(out))


def _exec_board(ctx, w):
    fin = ctx.fin
    bname, member = board_name(ctx)
    r = ctx.rng("exec/board")
    chair = ctx.directors[0]
    sec_e = ctx.scribe
    quarters = _quarters(ctx)
    prev_date = None
    for idx, (fy, q) in enumerate(quarters):
        qe = month_end(fy, 3 * q)
        d = workday(qe + dt.timedelta(days=r.randint(22, 34)), forward=True)
        if d > ctx.today:
            continue
        rev, exp = fin.quarter(fy, q)
        brev, bexp = fin.quarter(fy, q, actual=False)
        ytd = range(1, 3 * q + 1)
        cash, loan = fin.cash(fy, 3 * q), fin.loan_balance(fy, 3 * q)
        absent = r.choice(ctx.directors[1:]) if r.random() < 0.35 else None
        present = [n for n in ctx.directors if n != absent]
        best = max(ctx.services, key=lambda s: sum(fin.rev_actual(fy, m, s) - fin.rev_budget(fy, m, s) for m in range(3 * q - 2, 3 * q + 1)))
        worst = min(ctx.services, key=lambda s: sum(fin.rev_actual(fy, m, s) - fin.rev_budget(fy, m, s) for m in range(3 * q - 2, 3 * q + 1)))
        start_t = r.choice(["8:30 a.m.", "9:00 a.m.", "1:00 p.m.", "4:00 p.m."])
        blocks = [
            P("Minutes of the regular meeting of the %s" % bname, style="Subtitle"),
            KV([("Date", long_date(d)), ("Place", "%s, %s" % (ctx.hq["street"], ctx.hq["city"])),
                ("Present", "; ".join(["%s (Chair)" % chair] + [n for n in present if n != chair] + ["%s (%s)" % (ctx.ceo["name"], ctx.ceo["title"])])),
                ("Absent", absent or "None"),
                ("Also present", "; ".join(ctx.who(e) for e in uniq([ctx.cfo, ctx.coo, sec_e]) if e is not ctx.ceo))],
               label_width=1.3),
            RULE(),
            H("1. Call to order", 2),
            P("%s called the meeting to order at %s and confirmed that a quorum was present." % (chair, start_t)),
            H("2. Approval of minutes", 2),
            P("The minutes of the meeting of %s were approved as circulated." % long_date(prev_date) if prev_date else
              "The minutes of the previous meeting were approved as circulated."),
            H("3. Report of the %s" % ctx.ceo["title"], 2),
            P("%s reported on the quarter. %s performed ahead of plan and %s fell short. %s" %
              (ctx.ceo["name"], best, worst, r.choice([
                  "Staffing remains the main constraint on growth, with %d salaried positions open." % r.randint(3, 9),
                  "Turnover in front-line roles has improved since the pay adjustments made earlier in the year.",
                  "Two key leadership positions were filled during the quarter.",
                  "The %s upgrade was completed with less disruption than expected." % ctx.lob]))),
            H("4. Financial report", 2),
            P("%s presented the results for the quarter ended %s. Revenue was %s against a budget of %s. Operating expenses "
              "were %s against a budget of %s. Operating income was %s. Year to date, revenue is %s and operating income is "
              "%s. Cash at quarter end was %s and the balance of the term loan with %s was %s. The company is in "
              "compliance with its loan covenants." %
              (ctx.cfo["name"], long_date(qe), usd0(rev), usd0(brev), usd0(exp), usd0(bexp), usd0(rev - exp),
               usd0(fin.revenues(fy, ytd)), usd0(fin.net(fy, ytd)), usd0(cash), ctx.bank["name"], usd0(loan))),
        ]
        n = 5
        if q == 1:
            blocks += [H("%d. Audit" % n, 2),
                       P("%s of %s presented the audited financial statements for FY%d and the management letter. The "
                         "auditors issued an unmodified opinion. The letter raises four matters, including shared "
                         "administrator passwords and the absence of periodic user access reviews. Management has accepted "
                         "all four. On a motion duly made and seconded, the audited statements were accepted." %
                         (ctx.auditor["partner"], ctx.auditor["name"], fy - 1))]
            n += 1
        if q == 4:
            blocks += [H("%d. Budget" % n, 2),
                       P("%s presented the proposed operating budget for FY%d, with revenue of %s and operating expenses "
                         "of %s. After discussion, on a motion duly made and seconded, the budget was approved." %
                         (ctx.cfo["name"], fy + 1, usd0(fin.annual_revenue(fy + 1)), usd0(fin.annual_budget(fy + 1))))]
            n += 1
        blocks += [
            H("%d. Technology and cyber risk" % n, 2),
            P("%s gave the quarterly update. %s" % (ctx.it_lead["name"], r.choice([
                "The cyber insurance policy with %s was renewed with a higher retention and a coinsurance condition for "
                "ransomware where multi-factor authentication is not enforced on remote access. The board asked for a plan "
                "and a budget to close that gap." % ctx.insurer["name"],
                "Patching of servers is behind schedule because of staffing. Workstations are current. The board asked "
                "for the patch status to be included in every board pack from now on.",
                "A phishing simulation in the quarter had a click rate of %d%%. Follow-up training has been assigned." % r.randint(11, 24),
                "The disaster recovery plan has not been exercised this year. An exercise is planned for next quarter."]))),
            H("%d. Executive session" % (n + 1), 2),
            P("The board met in executive session with the %s to discuss Project %s. No action was taken. Management and "
              "staff other than the %s left the meeting for this item." % (ctx.ceo["title"], ctx.codename, ctx.ceo["title"])),
            H("%d. Adjournment" % (n + 2), 2),
            P("There being no further business, the meeting was adjourned at %s" %
              {"8:30 a.m.": "11:10 a.m.", "9:00 a.m.": "11:45 a.m.", "1:00 p.m.": "3:20 p.m.", "4:00 p.m.": "6:05 p.m."}[start_t]),
            SIG([{"name": sec_e["name"], "title": "Recording secretary", "date": us_date(d + dt.timedelta(days=3)), "signed": True}]),
        ]
        last = idx == len(quarters) - 1
        w.docx("Board/Minutes/%s Board Minutes%s.docx" % (d.strftime("%Y-%m-%d"), " DRAFT" if last else ""),
               "%s minutes, %s" % (bname, long_date(d)), blocks, sec_e, d + dt.timedelta(days=3), confidential=True,
               show_title=False)
        prev_date = d
        if idx >= len(quarters) - 2:
            # the pack that went out before the meeting
            emp = int(ctx.p["company"].get("employee_count", len(ctx.emps)))
            kpis = [["Revenue", usd0(rev), usd0(brev), "%+.1f%%" % ((rev / float(brev) - 1) * 100)],
                    ["Operating expenses", usd0(exp), usd0(bexp), "%+.1f%%" % ((exp / float(bexp) - 1) * 100)],
                    ["Operating income", usd0(rev - exp), usd0(brev - bexp), ""],
                    ["Operating margin", "%.1f%%" % ((rev - exp) * 100.0 / rev), "%.1f%%" % ((brev - bexp) * 100.0 / brev), ""],
                    ["Cash at quarter end", usd0(cash), "", ""],
                    ["Days cash on hand", "%.0f" % (cash / (fin.annual_budget(fy) / 365.0)), "45", ""],
                    ["Term loan balance", usd0(loan), "", ""],
                    ["Employees", str(emp + r.randint(-6, 4)), str(emp), ""],
                    ["%s satisfaction" % ctx.cust_s.capitalize(), "%.1f / 5" % r.uniform(4.1, 4.7), "4.5 / 5", ""],
                    ["Voluntary turnover, annualized", "%.1f%%" % r.uniform(9, 19), "12.0%", ""]]
            srows = []
            for s in ctx.services:
                a = sum(fin.rev_actual(fy, m, s) for m in range(3 * q - 2, 3 * q + 1))
                b = sum(fin.rev_budget(fy, m, s) for m in range(3 * q - 2, 3 * q + 1))
                srows.append([s, usd0(a), usd0(b), usd0(a - b)])
            srows.append(["Total", usd0(rev), usd0(brev), usd0(rev - brev)])
            drows = [[dn, usd0(sum(fin.expenses(fy, [m], depts=[dn]) for m in range(3 * q - 2, 3 * q + 1))),
                      usd0(sum(fin.expenses(fy, [m], depts=[dn], actual=False) for m in range(3 * q - 2, 3 * q + 1)))]
                     for dn in fin.depts] + [["Total", usd0(exp), usd0(bexp)]]
            pblocks = [
                P("%s" % bname, size=12), P("Meeting of %s, %s" % (long_date(d), start_t), size=11),
                STAMP("CONFIDENTIAL"),
                H("Agenda", 2),
                NUM(["Call to order and approval of minutes", "Report of the %s" % ctx.ceo["title"], "Financial report",
                     "Technology and cyber risk", "Executive session", "Adjournment"]),
                H("Key indicators, Q%d FY%d" % (q, fy), 2),
                TABLE(["Measure", "Actual", "Budget or target", "Variance"], kpis, widths=[3.2, 1.6, 1.6, 1.2]),
                PB(), H("Revenue by service line", 2),
                TABLE(["Service line", "Actual", "Budget", "Variance"], srows, widths=[3.2, 1.6, 1.6, 1.4], bold_last=True),
                H("Operating expenses by department", 2),
                TABLE(["Department", "Actual", "Budget"], drows, widths=[3.6, 1.8, 1.8], bold_last=True),
                PB(), H("Top risks", 2),
                TABLE(["Risk", "Trend", "Owner", "Comment"], [
                    ["Ransomware or data breach", "Rising", ctx.it_lead["name"], "MFA gap on remote access. Insurance coinsurance applies."],
                    ["Loss of key staff", "Stable", ctx.hr_head["name"], "Succession plan updated for executives."],
                    ["%s compliance finding" % ctx.regs[0], "Stable", ctx.coo["name"], "Annual assessment complete. Remediation on track."],
                    ["Revenue concentration", "Stable", ctx.cfo["name"], "Largest relationship is %s." % (ctx.c.get("partners") or ["not material"])[0]],
                    ["%s outage" % ctx.lob, "Falling", ctx.it_lead["name"], "Vendor moved us to the redundant environment."]],
                    widths=[2.2, 0.9, 1.7, 3.4], size=9),
                H("Technology and cyber risk", 2),
                BUL(["Servers fully patched within 30 days: %d of %d" % (r.randint(2, 4), max(5, len([h for h in ctx.hosts if not h.startswith("ws")]))),
                     "Workstations fully patched within 30 days: %d%%" % r.randint(88, 97),
                     "Open findings from the last security assessment: %d high, %d medium" % (r.randint(2, 5), r.randint(6, 14)),
                     "Phishing simulation click rate: %d%%" % r.randint(11, 24),
                     "Cyber insurance: %s, policy period and limits per the declarations on the Finance share" % ctx.insurer["name"]]),
            ]
            w.pdf("Board/Board Pack/Q%d FY%d Board Pack.pdf" % (q, fy), "Board pack, Q%d FY%d" % (q, fy), pblocks, sec_e,
                  d - dt.timedelta(days=6), confidential=True)
    # roster
    rows = []
    for i, n in enumerate(ctx.directors):
        a = ctx.address(r)
        rows.append([n, "Chair" if i == 0 else member, r.choice(["Audit and finance", "Governance", "Compensation", "Quality and risk"]),
                     ctx.today.year - r.randint(2, 11), ctx.today.year + r.randint(1, 3), ctx.phone(r),
                     "%s@%s" % (slug(n), r.choice(pools.CUSTOMER_MAIL_DOMAINS)), addr_line(a)])
    rows.append([ctx.ceo["name"], "%s (ex officio)" % ctx.ceo["title"], "", int(ctx.ceo["hired"][:4]), None, ctx.ceo["mobile"],
                 ctx.ceo["email"], addr_line(ctx.ceo["home_address"])])
    w.xlsx("Board/%s Roster.xlsx" % bname,
           [sheet("Roster", ["Name", "Role", "Committee", "Since", "Term ends", "Mobile", "Email", "Home address"], rows,
                  [None, None, None, "text", "text", None, None, None],
                  pre=preamble(ctx, "%s roster and contact list" % bname, "Confidential. Maintained by %s." % sec_e["name"]))],
           sec_e, days_ago(ctx, r, 30, 200))


def _deal(ctx):
    """The numbers behind the confidential partnership proposal, shared by every document that quotes them."""
    fin, fy = ctx.fin, ctx.fy
    months = range(1, max(2, fin.closed(fy)) + 1)
    ann = 12.0 / len(list(months))
    rr = ctx.rng("deal")
    lo, hi = rr.choice([(6.0, 7.5), (6.5, 8.0), (7.0, 9.0), (5.5, 7.0)])
    return {"letter_date": days_ago(ctx, rr, 74, 96), "rep": ctx.person(rr), "board_date": workday(ctx.today + dt.timedelta(days=rr.randint(9, 30)), forward=True),
            "ebitda": int(round((fin.net(fy, months) + fin.expenses(fy, months, lines=["Depreciation"])) * ann, -4)),
            "loan": fin.loan_balance(fy, max(1, fin.closed(fy))), "cash": fin.cash(fy, max(1, fin.closed(fy))), "lo": lo, "hi": hi}


def _exec_strategy(ctx, w):
    fin, fy = ctx.fin, ctx.fy
    r = ctx.rng("exec/strategy")
    bname = board_name(ctx)[0]
    d = workday(dt.date(fy, 1, r.randint(18, 28))) if ctx.today > dt.date(fy, 2, 1) else days_ago(ctx, r, 20, 60)
    rev = fin.annual_revenue(fy)
    targets = [[str(fy + i), usd0(int(round(rev * (1.045 ** i), -4))), "%.1f%%" % (fin.margin * 100 + 0.6 * i),
                str(int(ctx.p["company"].get("employee_count", 100) * (1.03 ** i)))] for i in range(0, 3)]
    stats = ctx.c.get("stats") or []
    blocks = [
        P("Strategic plan, FY%d to FY%d" % (fy, fy + 2), style="Subtitle"),
        P("Approved by the %s. Confidential." % bname, size=9),
        H("Where we are"),
        P("%s %s" % (ctx.c.get("description", ""), " ".join("%s %s." % (s["value"], s["label"]) for s in stats[:3]))),
        P("Our mission has not changed: %s" % lower_first(ctx.c.get("mission", ""))),
        H("Priorities"),
        P([B("1. Grow where we are strong. "), "Expand %s and %s, where demand is ahead of our capacity, and hold margin "
           "in the other service lines." % (ctx.services[0], ctx.services[1 % len(ctx.services)])]),
        P([B("2. Be the employer people stay with. "), "Bring voluntary turnover below 12 percent, fill open positions "
           "within 45 days and build a bench for every leadership role."]),
        P([B("3. Fix the foundations in technology. "), "Finish the %s upgrade, close the security gaps identified by our "
           "auditors and insurer, and stop depending on two or three people for knowledge of how our systems work." % ctx.lob]),
        P([B("4. Protect the balance sheet. "), "Keep at least 45 days of cash on hand, stay well inside our loan covenants "
           "and be ready to act if the right partnership or acquisition comes along."]),
        H("Initiatives"),
        TABLE(["Initiative", "Owner", "Timing", "Investment"], [
            ["Add capacity in %s" % ctx.services[0], ctx.coo["name"], "FY%d" % fy, usd0(r.randrange(150000, 900000, 10000))],
            ["Leadership development program", ctx.hr_head["name"], "FY%d to FY%d" % (fy, fy + 1), usd0(r.randrange(40000, 120000, 5000))],
            ["%s upgrade and data clean-up" % ctx.lob, ctx.it_lead["name"], "FY%d" % fy, usd0(r.randrange(120000, 480000, 10000))],
            ["Multi-factor authentication, password vault and managed local administrator passwords", ctx.it_lead["name"],
             "FY%d" % (fy + 1), usd0(r.randrange(38000, 96000, 1000))],
            ["Evaluate strategic partnership (Project %s)" % ctx.codename, ctx.ceo["name"], "FY%d" % fy, "Advisory fees only"],
            ["Refinance term loan", ctx.cfo["name"], "FY%d" % (fy + 1), "None"]], widths=[4, 1.8, 1.4, 1.3]),
        H("Financial targets"),
        TABLE(["Fiscal year", "Revenue", "Operating margin", "Employees"], targets, widths=[1.6, 2, 2, 1.6]),
        H("Risks to the plan"),
        BUL(["We cannot hire fast enough to staff the growth.",
             "A cyber incident takes %s down for days or exposes %s." % (ctx.lob, lower_first(ctx.data_classes[0])),
             "A change in %s raises our cost of compliance." % ctx.regs[0],
             "Our largest relationships reprice or leave."]),
    ]
    w.docx("Strategy/Strategic Plan FY%d-FY%d.docx" % (fy, fy + 2), "%s strategic plan" % ctx.name, blocks, ctx.ceo, d,
           confidential=True, show_title=True)
    # the confidential project
    code = ctx.codename
    partner = ctx.capital_partner
    jewels = ctx.p["internal"].get("crown_jewels") or ["Customer master file"]
    deal = _deal(ctx)
    ebitda, loan, cash, lo_m, hi_m = deal["ebitda"], deal["loan"], deal["cash"], deal["lo"], deal["hi"]
    pd = days_ago(ctx, r, 18, 70)
    folder = "Strategy/Project %s" % code
    blocks = memo_head(ctx, bname, ctx.ceo, pd, "Project %s: indicative proposal from %s" % (code, partner),
                       cc=ctx.cfo["name"], confidential=True)
    blocks += [
        P([B("Strictly confidential. "), "Please do not discuss this memo with anyone other than the people named on it. "
           "Staff are not aware of these discussions and a leak would be damaging whatever the outcome."]),
        H("Summary", 2),
        P("%s has given us a written, non-binding indication of interest in acquiring a majority stake in %s. They value "
          "the business at between %.1f and %.1f times trailing EBITDA. On our current run rate of about %s, that is an "
          "enterprise value of %s to %s. After repaying the term loan (%s) and adding cash (%s), the implied equity value "
          "is %s to %s." % (partner, ctx.legal, lo_m, hi_m, usd0(ebitda), usd0(ebitda * lo_m), usd0(ebitda * hi_m), usd0(loan),
                            usd0(cash), usd0(ebitda * lo_m - loan + cash), usd0(ebitda * hi_m - loan + cash))),
        P("Management would be expected to stay and to roll over a meaningful part of its proceeds. %s has said they see "
          "us as a platform for further acquisitions in the region." % partner),
        H("What they have asked for", 2),
        P("They want 45 days of exclusivity and access to a data room. The request list is long. The items below are the "
          "ones I consider our crown jewels, and I want the board's agreement before any of them is shared:"),
        BUL([sentence(j) for j in jewels]),
        P("%s has started to assemble the data room index. Nothing leaves the building until the mutual non-disclosure "
          "agreement is signed, which it now is, and until the board has agreed the staging: summary information first, "
          "detailed and personal data only after a signed letter of intent, and then only in redacted form." % ctx.cfo["first"]),
        H("My recommendation", 2),
        P("I recommend that we engage, without exclusivity for now, and that we retain %s to advise us. If the board "
          "agrees, I will ask for a revised proposal by %s." %
          (ctx.law_firm["name"], long_date(workday(pd + dt.timedelta(days=30), forward=True)))),
        H("Timeline", 2),
        TABLE(["Step", "Target date"], [
            ["Board discussion in executive session", us_date(workday(pd + dt.timedelta(days=9), forward=True))],
            ["Data room opened, stage 1", us_date(workday(pd + dt.timedelta(days=16), forward=True))],
            ["Management presentation", us_date(workday(pd + dt.timedelta(days=30), forward=True))],
            ["Revised proposal or letter of intent", us_date(workday(pd + dt.timedelta(days=45), forward=True))],
            ["Confirmatory diligence and definitive agreement", us_date(workday(pd + dt.timedelta(days=120), forward=True))]],
            widths=[5, 2]),
    ]
    w.docx("%s/Project %s - Board Memo.docx" % (folder, code), "Project %s" % code, blocks, ctx.ceo, pd, show_title=False,
           confidential=True)
    hr_share, fin_share, it_share = ctx.dept_share.get("Human Resources", "HR"), "Finance", ctx.dept_share.get("Information Technology", "IT")
    idx = [["1.1", "Corporate", "Articles, bylaws and minutes for three years", ctx.scribe["name"], "Staged", "Executive\\Board\\Minutes"],
           ["2.1", "Financial", "Audited statements, three years", ctx.cfo["name"], "Uploaded", "%s\\Audit" % fin_share],
           ["2.2", "Financial", "Monthly P&L, current year", ctx.cfo["name"], "Uploaded", "%s\\Month End\\FY%d" % (fin_share, fy)],
           ["2.3", "Financial", "FY%d operating budget with salary detail" % fy, ctx.cfo["name"], "Hold for LOI",
            "%s\\Budget\\FY%d\\FY%d Operating Budget - FINAL.xlsx" % (fin_share, fy, fy)],
           ["2.4", "Financial", "Vendor master and top 25 vendors by spend", ctx.cfo["name"], "Staged", "%s\\AP\\Vendor Master List.xlsx" % fin_share],
           ["2.5", "Financial", "Loan agreement and covenant certificates", ctx.cfo["name"], "Uploaded", "%s\\Loan" % fin_share],
           ["3.1", "People", "Employee roster with compensation", ctx.hr_head["name"], "Hold for LOI", "%s\\Employee Records" % hr_share],
           ["3.2", "People", "Executive compensation and incentive plans", ctx.hr_head["name"], "Hold for LOI", "Executive\\Compensation"],
           ["3.3", "People", "Open employee relations matters", ctx.hr_head["name"], "Summary only", "%s\\Employee Relations" % hr_share],
           ["4.1", "Technology", "Network diagram, asset inventory and license list", ctx.it_lead["name"], "Staged", "%s\\Network; %s\\Assets" % (it_share, it_share)],
           ["4.2", "Technology", "Security assessments and cyber insurance policy", ctx.it_lead["name"], "Staged", "%s\\Insurance" % fin_share],
           ["5.1", "Insurance", "Schedule of insurance and loss runs", ctx.cfo["name"], "Uploaded", "%s\\Insurance" % fin_share]]
    for i, j in enumerate(jewels, 1):
        idx.append(["6.%d" % i, "Restricted", j, ctx.ceo["name"], "Board approval required", "Not staged"])
    w.xlsx("%s/Project %s - Data Room Index.xlsx" % (folder, code),
           [sheet("Index", ["Ref", "Section", "Document", "Owner", "Status", "Source location"], idx,
                  pre=preamble(ctx, "Project %s data room index" % code, "STRICTLY CONFIDENTIAL. Working draft."))],
           ctx.cfo, pd + dt.timedelta(days=4), editor=ctx.scribe)
    vpre = preamble(ctx, "Project %s valuation summary" % code, "Based on annualized results through %s" % long_date(ctx.last_close))
    f = len(vpre) + 2
    vrows = [["Annualized EBITDA", ebitda, ebitda, ebitda], ["Multiple", Cell(lo_m, "num1"), Cell((lo_m + hi_m) / 2, "num1"), Cell(hi_m, "num1")],
             ["Enterprise value"] + [Formula("%s%d*%s%d" % (c, f, c, f + 1), int(ebitda * m), "money0", True)
                                     for c, m in zip("BCD", (lo_m, (lo_m + hi_m) / 2, hi_m))],
             ["Less: term loan", loan, loan, loan], ["Plus: cash", cash, cash, cash],
             ["Equity value"] + [Formula("%s%d-%s%d+%s%d" % (c, f + 2, c, f + 3, c, f + 4), int(ebitda * m) - loan + cash, "money0", True)
                                 for c, m in zip("BCD", (lo_m, (lo_m + hi_m) / 2, hi_m))]]
    w.xlsx("%s/Project %s - Valuation Summary.xlsx" % (folder, code),
           [{"name": "Valuation", "columns": ["", "Low", "Mid", "High"], "rows": vrows, "formats": [None, "money0", "money0", "money0"],
             "preamble": vpre, "autofilter": False, "widths": [30, 18, 18, 18]}], ctx.cfo, pd + dt.timedelta(days=2))
    nd = workday(pd - dt.timedelta(days=r.randint(6, 15)))
    pa = ctx.address(r)
    prep = ctx.person(r)
    w.pdf("%s/Project %s - Mutual NDA (executed).pdf" % (folder, code), "Mutual Non-Disclosure Agreement", [
        P("This Mutual Non-Disclosure Agreement is entered into as of %s between %s, of %s, and %s, of %s (each a "
          "\"Party\")." % (long_date(nd), ctx.legal, addr_line(ctx.hq), partner, addr_line(pa))),
        P([B("1. Purpose. "), "The Parties wish to explore a possible transaction (the \"Purpose\") and may disclose "
           "confidential information to each other in connection with it."]),
        P([B("2. Confidential information. "), "Confidential information means all non-public information disclosed by a "
           "Party, in any form, including financial statements, compensation data, %s records, contracts and the fact "
           "that discussions are taking place." % ctx.cust_s]),
        P([B("3. Obligations. "), "The receiving Party will use confidential information only for the Purpose, will "
           "protect it with at least reasonable care, and will disclose it only to its directors, employees and "
           "advisers who need to know it and are bound by obligations no less protective than these."]),
        P([B("4. Personal and regulated data. "), "No information subject to %s will be disclosed under this Agreement "
           "except in de-identified or aggregated form, unless the Parties first sign a separate written agreement "
           "covering that disclosure." % and_join(ctx.regs[:2])]),
        P([B("5. Non-solicitation. "), "For 18 months from the date of this Agreement, neither Party will solicit for "
           "employment any officer or manager of the other with whom it had contact in connection with the Purpose."]),
        P([B("6. Term. "), "The obligations in this Agreement continue for three years from its date. On request, each "
           "Party will return or destroy the other's confidential information."]),
        P([B("7. Governing law. "), "This Agreement is governed by the laws of the State of %s." %
           STATE_NAMES.get(ctx.hq["state"], ctx.hq["state"])]),
        SIG([{"org": ctx.legal, "name": ctx.ceo["name"], "title": ctx.ceo["title"], "date": us_date(nd), "signed": True},
             {"org": partner, "name": prep, "title": "Managing Partner", "date": us_date(nd), "signed": True}]),
    ], ctx.law_firm["partner"], nd, letterhead=None, confidential=True)


def _exec_misc(ctx, w):
    fin, fy = ctx.fin, ctx.fy
    r = ctx.rng("exec/misc")
    bname = board_name(ctx)[0]
    execs = [e for e in ctx.emps if e["is_executive"]]
    # lender updates for the last two completed quarters
    for (qfy, q) in _quarters(ctx, 2):
        qe = month_end(qfy, 3 * q)
        d = workday(qe + dt.timedelta(days=r.randint(26, 40)), forward=True)
        if d > ctx.today:
            continue
        ytd = range(1, 3 * q + 1)
        rev, exp = fin.revenues(qfy, ytd), fin.expenses(qfy, ytd)
        dep = fin.expenses(qfy, ytd, lines=["Depreciation"])
        principal = (fin.loan_original // 84) * 3 * q
        interest = int(fin.loan_balance(qfy, 3 * q) * 0.0675 * q / 4.0)
        dscr = (rev - exp + dep) / float(principal + interest)
        blocks = docx_letterhead(ctx) + letter(
            d, addr_lines(ctx.bank["name"], ctx.bank["address"], "%s, %s" % (ctx.bank["rep"], ctx.bank["rep_title"])),
            "Dear %s," % ctx.bank["rep"].split()[0],
            ["Enclosed is our covenant compliance certificate for the quarter ended %s, together with the internal "
             "financial statements required under section 6.1 of the loan agreement." % long_date(qe),
             TABLE(["Year to date", "Amount"], [["Revenue", usd0(rev)], ["Operating expenses", usd0(exp)],
                                                ["Operating income", usd0(rev - exp)], ["EBITDA", usd0(rev - exp + dep)],
                                                ["Debt service coverage ratio (minimum 1.25)", "%.2f" % dscr],
                                                ["Cash at quarter end", usd0(fin.cash(qfy, 3 * q))],
                                                ["Term loan balance", usd0(fin.loan_balance(qfy, 3 * q))]], widths=[4.4, 2]),
             "Results for the quarter were %s our budget. %s" %
             ("ahead of" if fin.net(qfy, range(3 * q - 2, 3 * q + 1)) > fin.net(qfy, range(3 * q - 2, 3 * q + 1), actual=False) else "behind",
              r.choice(["We expect the full year to finish close to plan.",
                        "We have no plans to draw on the line of credit this year.",
                        "We would welcome a conversation about refinancing the term loan when you next visit."])),
             "Please call me if you have any questions."], ctx.cfo["name"], ctx.cfo["title"], ctx.legal)
        w.docx("Lender/Q%d FY%d Lender Update - %s.docx" % (q, qfy, ctx.bank["name"].split()[0]), "Lender update", blocks,
               ctx.cfo, d, show_title=False, confidential=True)
    # executive compensation
    pre = preamble(ctx, "Executive compensation, FY%d" % fy, "STRICTLY CONFIDENTIAL. Prepared for the compensation committee of the %s." % bname)
    f = len(pre) + 2
    rows = []
    for i, e in enumerate(execs):
        rating, pct, prior = merit(ctx, e)
        tgt = 0.40 if e is ctx.ceo else 0.25
        car = 9600 if e is ctx.ceo else r.choice([0, 0, 6000])
        rr = f + i
        rows.append([e["name"], e["title"], dt.date.fromisoformat(e["hired"]), prior, e["salary"], Cell(tgt, "pct0"),
                     Formula("E%d*F%d" % (rr, rr), int(e["salary"] * tgt), "money0"), car,
                     int(e["salary"] * (0.08 if e is ctx.ceo else 0.04)),
                     Formula("E%d+G%d+H%d+I%d" % (rr, rr, rr, rr), e["salary"] + int(e["salary"] * tgt) + car +
                             int(e["salary"] * (0.08 if e is ctx.ceo else 0.04)), "money0", True),
                     int(round(e["salary"] * 1.035, -2))])
    cd = workday(dt.date(fy, 2, r.randint(10, 24))) if ctx.today > dt.date(fy, 3, 1) else days_ago(ctx, r, 20, 50)
    w.xlsx("Compensation/Executive Compensation FY%d.xlsx" % fy,
           [sheet("Executive Compensation", ["Executive", "Title", "Hire date", "FY%d base" % (fy - 1), "FY%d base" % fy,
                                             "Target incentive %", "Target incentive", "Car allowance", "Deferred compensation",
                                             "Total target compensation", "Proposed FY%d base" % (fy + 1)], rows,
                  [None, None, "date", "money0", "money0", "pct0", "money0", "money0", "money0", "money0", "money0"],
                  sums=(3, 4, 6, 7, 8, 9, 10), pre=pre)], ctx.hr_head if ctx.hr_head["hired"] <= cd.isoformat() else ctx.cfo, cd,
           editor=ctx.ceo)
    # leadership team notes, every other week
    topics = {
        "Finance": ["Month-end close finished on business day %d." % r.randint(8, 12), "Receivables over 90 days are up. Collections calls start this week.",
                    "Auditors arrive for interim work next month.", "Budget templates go out on Friday."],
        "Human Resources": ["%d open positions. Time to fill is averaging %d days." % (r.randint(3, 11), r.randint(38, 70)),
                            "Open enrollment materials are at the printer.", "Annual reviews are due at the end of the month. About half are in.",
                            "Two resignations this period, both for higher pay elsewhere."],
        "Information Technology": ["Server patching is still behind. Workstations are current.",
                                   "%s vendor has scheduled the upgrade window." % ctx.lob,
                                   "Insurer questionnaire is back with follow-up questions about MFA on the VPN.",
                                   "Phishing simulation went out Tuesday. Results next meeting.",
                                   "Backup job to the cloud bucket failed twice last week. Cause was an expired key, now fixed."],
        "Executive": ["Project %s: nothing to report outside executive session." % ctx.codename,
                      "Board pack is due to directors a week before the meeting.",
                      "Town hall is set for the last Thursday of the month."],
    }
    volume = ["Volumes were %s plan for the period." % x for x in ("ahead of", "in line with", "slightly behind", "well ahead of")]
    generic = ["Staffing is tight. Overtime is running above budget.", "Complaint volume is down from last quarter.",
               "Two %s escalations this period, both resolved." % ctx.cust_s, "Scorecard is green except for turnaround time.",
               "New procedure rolled out with no major problems.", "Vendor price increase takes effect next month. Looking at alternatives.",
               "Internal audit of %s records found nothing significant." % ctx.cust_s, "Training backlog is cleared.",
               "Two supervisors are out next week. Coverage is arranged."]
    todo = ["Bring a proposal to the next meeting", "Send the numbers to %s" % ctx.cfo["first"], "Follow up with the vendor",
            "Draft a note to all staff", "Confirm dates and report back", "Review with legal counsel",
            "Circulate the draft policy for comment", "Schedule a working session with IT"]
    for k in range(8):
        d = workday(ctx.today - dt.timedelta(days=5 + 14 * k))
        rr = ctx.rng("exec/elt/%d" % k)
        here = [e for e in execs if e["hired"] <= d.isoformat()]
        absent = rr.choice(here[1:]) if len(here) > 2 and rr.random() < 0.4 else None
        blocks = [KV([("Date", long_date(d)), ("Present", "; ".join(e["name"] for e in here if e is not absent)),
                      ("Absent", absent["name"] if absent else "None"), ("Notes", ctx.scribe["name"])]), RULE()]
        actions, todos = [], rr.sample(todo, len(todo))
        for i, e in enumerate(here):
            if e is absent:
                continue
            if e is ctx.ceo:
                pool = topics["Executive"]
            elif e["department"] in topics and e["department"] != "Executive":
                pool = topics[e["department"]]
            else:
                pool = None
            if pool:
                items = [pool[(k * 2 + j) % len(pool)] for j in range(rr.randint(1, 2))]
            else:
                items = [volume[(k + i) % len(volume)], generic[(k * 3 + i * 2) % len(generic)]][:rr.randint(1, 2)]
            blocks.append(P([B("%s (%s). " % (e["first"], e["department"])), " ".join(items)]))
            if rr.random() < 0.5 and todos:
                actions.append([todos.pop(), e["name"], us_date(workday(d + dt.timedelta(days=rr.choice([7, 14, 14, 21])), forward=True))])
        if actions:
            blocks += [H("Actions", 3), TABLE(["Action", "Owner", "Due"], actions, widths=[4.6, 2.2, 1.2])]
        w.docx("ELT Meetings/%d/%s ELT Notes.docx" % (d.year, d.strftime("%Y-%m-%d")), "Leadership team notes, %s" % long_date(d),
               blocks, ctx.scribe, d, confidential=True)
    # risk register
    risks = [("Ransomware or destructive cyber attack", 4, 5, ctx.it_lead, "Backups, endpoint protection, cyber insurance. MFA on VPN not yet in place."),
             ("Breach of %s" % lower_first(ctx.data_classes[0]), 3, 5, ctx.it_lead, "Access controls in %s, annual training, incident response plan." % ctx.lob),
             ("Loss of key executive", 2, 4, ctx.ceo, "Succession plan reviewed annually by the %s." % bname),
             ("Failure of %s" % ctx.lob, 2, 5, ctx.it_lead, "Vendor service level agreement, downtime procedures."),
             ("Regulatory finding under %s" % ctx.regs[0], 3, 4, ctx.coo, "Compliance program, internal audits, outside counsel."),
             ("Payment fraud or business email compromise", 4, 3, ctx.cfo, "Dual approval and call-back on bank detail changes."),
             ("Loss of a major %s or contract" % ctx.cust_s, 2, 4, ctx.coo, "Relationship reviews each quarter."),
             ("Workforce shortage", 4, 3, ctx.hr_head, "Pay review, recruiting pipeline, retention bonuses for hard-to-fill roles."),
             ("Covenant breach", 1, 4, ctx.cfo, "Monthly forecast, 13-week cash forecast."),
             ("Natural disaster or loss of headquarters", 1, 5, ctx.coo, "Disaster recovery plan, remote work capability."),
             ("Vendor or third-party breach", 3, 4, ctx.it_lead, "Vendor security questionnaires. Not yet done for all critical vendors.")]
    rrows = [["R%02d" % i, name, like, imp, like * imp, "High" if like * imp >= 15 else "Medium" if like * imp >= 8 else "Low", o["name"], mit]
             for i, (name, like, imp, o, mit) in enumerate(risks, 1)]
    w.xlsx("Risk/Enterprise Risk Register.xlsx",
           [sheet("Risk Register", ["ID", "Risk", "Likelihood (1-5)", "Impact (1-5)", "Score", "Rating", "Owner", "Controls and gaps"],
                  rrows, [None, None, "int", "int", "int", None, None, None],
                  pre=preamble(ctx, "Enterprise risk register", "Reviewed quarterly by the leadership team and annually by the %s" % bname))],
           ctx.coo, days_ago(ctx, r, 15, 80), editor=ctx.scribe)
    # succession
    srows = []
    for e in execs:
        team = [x for x in ctx.members(e["department"]) if x is not e]
        ready = r.choice(team)["name"] if team and r.random() < 0.6 else "None identified"
        later = r.choice(team)["name"] if team else "External search"
        srows.append([e["name"], e["title"], ctx.today.year - int(e["dob"][:4]), ready, later,
                      r.choice(["Low", "Low", "Medium", "High"]), r.choice(["", "", "Has been approached by a competitor", "Retirement within three years",
                                                                           "Would need a counter-offer to stay", ""])])
    w.xlsx("Succession/Succession Plan - Confidential.xlsx",
           [sheet("Succession", ["Executive", "Title", "Age", "Ready now", "Ready in one to two years", "Flight risk", "Notes"], srows,
                  [None, None, "int", None, None, None, None],
                  pre=preamble(ctx, "Executive succession plan", "For the %s and compensation committee only" % ctx.ceo["title"]))],
           ctx.ceo, days_ago(ctx, r, 40, 160), editor=ctx.hr_head)
    # town hall talking points
    for k in range(2):
        d = workday(ctx.today - dt.timedelta(days=24 + 91 * k))
        fyq = _quarters(ctx, 2)[-1 - k] if len(_quarters(ctx, 2)) > k else (fy, 1)
        rev, exp = fin.quarter(*fyq)
        w.docx("Town Hall/%s All-Staff Town Hall - Talking Points.docx" % d.strftime("%Y-%m-%d"), "Town hall talking points",
               [P("For %s. Draft by %s. About 20 minutes, then questions." % (ctx.ceo["first"], ctx.scribe["first"]), style="Subtitle"),
                H("Open", 3), BUL(["Thank people for a hard quarter. Name two or three teams specifically.",
                                   "Welcome the new starters since the last town hall."]),
                H("How we are doing", 3),
                BUL(["Revenue for Q%d was about %s, %s plan. Keep it simple, no slides full of numbers." %
                     (fyq[1], usd0(round(rev, -5)), "ahead of" if rev > fin.quarter(fyq[0], fyq[1], actual=False)[0] else "a little behind"),
                     "%s satisfaction scores are holding up. Read out one good comment." % ctx.cust_s.capitalize(),
                     "Open positions: we know teams are stretched. Referral bonus is doubled through the end of the quarter."]),
                H("What is coming", 3),
                BUL(["%s upgrade: dates, what changes for people, who to call." % ctx.lob,
                     "Open enrollment and benefits changes.", "Security: new sign-in steps are coming for remote access. Explain why.",
                     "Holiday schedule and office closures."]),
                H("Do not mention", 3),
                BUL(["Project %s. If asked about rumors of a sale: we get approached from time to time, nothing to announce." % ctx.codename,
                     "Individual departures."])], ctx.scribe, d, confidential=True)


def build_executive(ctx, out, sec):
    w = Writer(ctx, out, "Executive")
    _exec_board(ctx, w)
    _exec_strategy(ctx, w)
    _exec_misc(ctx, w)


# ============================================================================ IT share
def uniq(people):
    """The same people in the same order, each once."""
    seen, out = set(), []
    for e in people:
        if e["sam"] not in seen:
            seen.add(e["sam"])
            out.append(e)
    return out


def _it_people(ctx):
    lead, admin, hd = ctx.it_lead, ctx.sysadmin, ctx.helpdesk
    net = role(ctx, "Information Technology", r"Network|Systems|Cloud|Engineer", exclude=(lead["sam"], admin["sam"]))
    return lead, admin, hd, net


def _server_names(ctx):
    return [n for n in ctx.hosts if not n.startswith("ws")]


def _last_patched(ctx, name):
    """How long ago each machine was last fully patched (days). Servers are a long way behind."""
    r = ctx.rng("patch/" + name)
    h = ctx.hosts[name]
    if name.startswith("ws"):
        return r.randint(9, 41)
    if h["os"] == "windows":
        return r.choice([212, 301, 388, 455, 540, 720, 1000])
    return r.choice([95, 140, 230, 310, 420])


def network_diagram_text(ctx):
    subnets = ctx.co["network"]["subnets"]
    labels = {"dmz": "DMZ (internet-facing)", "servers": "SERVERS", "workstations": "WORKSTATIONS (DHCP .100 to .199)",
              "k8s": "CONTAINER PLATFORM", "soc": "SECURITY MONITORING"}
    lines = ["%s network overview" % ctx.name, "Maintained by %s. Last updated %s." %
             (ctx.sysadmin["name"], us_date(workday(ctx.today - dt.timedelta(days=ctx.rng("netdiag").randint(40, 160))))), "",
             "                         INTERNET", "                            |",
             "                  [ ISP handoff / cloud firewall ]", "                            |"]
    for key, cidr in subnets.items():
        hosts = [(n, h) for n, h in ctx.hosts.items() if h.get("subnet") == key]
        lines.append("  +-- %-34s %s" % (labels.get(key, key.upper()), cidr))
        if not hosts:
            lines.append("  |      (no static hosts recorded)")
        for n, h in sorted(hosts, key=lambda t: tuple(int(x) for x in t[1]["ip"].split("."))):
            lines.append("  |      %-8s %-14s %-8s %s" % (n, h["ip"], h["os"], h["role"]))
        lines.append("  |")
    portal = ctx.co.get("portal", {})
    lines += ["", "Traffic that has to work", "------------------------"]
    flows = []
    by_ip = {h.get("ip"): name for name, h in ctx.hosts.items()}

    def host_of(addr):
        return by_ip.get(str(addr), str(addr))
    if "edge01" in ctx.hosts and "web01" in ctx.hosts:
        flows.append(("internet", "edge01", "tcp/443, tcp/80", "public site and %s (TLS ends on edge01)" % ctx.p["portal"]["name"]))
        flows.append(("edge01", "web01", "tcp/80", "reverse proxy to the web server"))
    if "mail01" in ctx.hosts:
        flows.append(("internet", "mail01", "tcp/25, 587, 993", "mail in and out, webmail through edge01"))
    if "web01" in ctx.hosts and portal.get("db"):
        flows.append(("web01", host_of(portal["db"]["host"]), "tcp/%s" % portal["db"]["port"], "portal database"))
    if portal.get("internal_api"):
        api = portal["internal_api"].split("//")[-1].split("/")[0]
        flows.append(("web01", host_of(api.split(":")[0]), "tcp/%s" % (api.split(":")[1] if ":" in api else "80"), "internal API"))
    if portal.get("redis"):
        flows.append(("web01", host_of(portal["redis"]["host"]), "tcp/%s" % portal["redis"]["port"], "session cache"))
    if portal.get("ldap"):
        flows.append(("web01", host_of(portal["ldap"]["host"]), "tcp/389", "staff sign-in to the portal checks the domain"))
    flows.append(("workstations", "servers", "any", "flat rule from the last migration, never tightened"))
    flows.append(("servers", "internet", "any", "patches, vendor support, backups to cloud storage"))
    w1, w2, w3 = (max(len(f[i]) for f in flows) for i in range(3))
    lines += ["  %s -> %s  %s  %s" % (f[0].ljust(w1), f[1].ljust(w2), f[2].ljust(w3), f[3]) for f in flows]
    lines += ["", "Notes", "-----",
              "- All Windows machines are joined to %s (%s). Domain controller and DNS: dc01." % (ctx.netbios, ctx.ad["dns_domain"]),
              "- File shares live on fs01. Backups land on \\\\fs01\\Backups$ and are copied off site every night.",
              "- Linux servers are not domain joined. Same deploy account on all of them.",
              "- Old office management network 192.168.10.0/24 (switches, firewall, UPS, copiers) is only reachable from the server room.", ""]
    return "\n".join(lines)


def _it_admin(ctx, w, sec):
    lead, admin, hd, net = _it_people(ctx)
    r = ctx.rng("it/admin")
    co, cr, nb = ctx.co, ctx.creds, ctx.netbios
    share = w.prefix.rstrip("/")
    rel = "Admin/Passwords.xlsx"
    rows, planted = [], []

    def add(system, address, user, password, notes, real, reveals, years=(1, 4)):
        changed = ctx.today - dt.timedelta(days=r.randint(365 * years[0], 365 * years[1]))
        rows.append([system, address, user, password, notes, changed, r.choice([admin["first"], admin["first"], lead["first"], net["first"]])])
        if password and reveals:
            planted.append((system, user, password, real, reveals))

    la = cr["local_admin"]
    add("Windows local administrator", "Every Windows server and PC", la["username"], la["password"],
        "Same on every machine. Set by the imaging answer file. LAPS project not started.", True,
        "Local administrator account that is identical on every Windows host")
    rows.append(["Domain Administrator", "dc01", "%s\\Administrator" % nb, "(not kept here)",
                 "Sealed envelope in the IT safe. Two people to open. Use your own adm- account for admin work.",
                 None, lead["first"]])
    used = {"svc_backup": ("Backup service account", "fs01 scheduled tasks, backup scripts", "Used by backup-nightly.ps1. Member of Backup Operators. Never expires."),
            "svc_sql": ("SQL Server service account", "iis01 (intranet database)", "Runs the SQL service. Do not change without a maintenance window."),
            "svc_scanner": ("Copier scan to folder", "\\\\fs01\\Scans", "Entered on every copier panel. Changing it means visiting each copier.")}
    for sam in ("svc_backup", "svc_sql", "svc_scanner"):
        s = ctx.svc.get(sam)
        if s:
            add(used[sam][0], used[sam][1], "%s\\%s" % (nb, sam), s["password"], used[sam][2], True,
                "Domain service account %s (%s)" % (sam, s.get("name", "")))
    pg = cr.get("postgres_superuser")
    if pg and "app01" in ctx.hosts:
        add("PostgreSQL superuser (portal database)", "%s:%s" % (ctx.hosts["app01"]["ip"], co["portal"]["db"]["port"]),
            pg["username"], pg["password"], "Left at the installer default when the portal went live. Change is on the list."
            if pg["password"] == pg["username"] else "Shared by IT and the application vendor.", True,
            "PostgreSQL superuser on the portal database server")
    jk = cr.get("jenkins_admin")
    if jk and "dev01" in ctx.hosts:
        add("Jenkins admin", "http://jenkins.%s" % ctx.ad["dns_domain"], jk["username"], jk["password"],
            "Build server. Contractor set it up.", True, "Jenkins administrator login on the build server")
    pa = next((u for u in co["portal"].get("staff_users", []) if u["username"] == "admin"), None)
    if pa:
        add("%s staff portal administrator" % ctx.p["portal"]["name"], "%s/staff" % ctx.c["urls"]["portal"], pa["username"],
            pa["password"], "Built-in admin from the vendor install. Shared by IT and the application team.", True,
            "Built-in administrator of the customer portal's staff area")
    telecom = next((v for v in ctx.vendors if v["category"] == "Voice and internet circuits"), ctx.vendors[0])
    for system, address, user, notes in (
            ("Firewall management (fw01)", "https://192.168.10.1", "admin", "Old office management network. Console cable is in the rack drawer."),
            ("Core switch (sw-core-01)", "192.168.10.2 (ssh)", "admin", "Enable password is the same."),
            ("Wireless controller", "https://192.168.10.5:8443", "admin", "Guest network key is on the reception whiteboard."),
            ("UPS network card, server room", "http://192.168.10.20", "apc", ""),
            ("Front office copier admin panel", "http://192.168.10.41", "admin", "Same on the second floor copier (.42)."),
            ("%s customer portal" % telecom["name"], "https://my.%s" % telecom["email"].split("@")[1], "it@%s" % ctx.domain, "Circuit IDs are in the vendor list."),
            ("Domain registrar", "https://manage.namestead.example", "it@%s" % ctx.domain, "Renews automatically on the corporate card ending %s." % _books(ctx).cards[0]["number"][-4:]),
            ("%s support portal" % ctx.lob_vendor, "https://support.%s.example" % slug(ctx.lob.split()[0]), lead["email"], "Needed to open priority 1 tickets."),
            ("Phone system admin", "https://192.168.10.30", "administrator", "Voicemail reset code is 0000 followed by the extension.")):
        add(system, address, user, invented_password(r), notes, False, "Invented device or vendor login (nothing answers at this address)", years=(1, 6))
    w.xlsx(rel, [sheet("Passwords", ["System", "Address", "Username", "Password", "Notes", "Last changed", "Changed by"], rows,
                       [None, None, None, "text", None, "date", None], widths=[40, 34, 30, 24, 70, 13, 12],
                       pre=preamble(ctx, "IT passwords", "IT STAFF ONLY. Do not email this file. Update it when you change something."))],
           admin, days_ago(ctx, r, 6, 45), title="IT passwords", editor=lead)
    for system, user, password, real, reveals in planted:
        sec.add(share, rel, reveals, system=system, username=user, password=password, real=real)
    # service account register, no passwords
    srows = []
    for s in co["service_accounts"]:
        srows.append([s["sam"], s.get("name", ""), ", ".join(s.get("spns") or []) or "None", ", ".join(s.get("groups") or []) or "None",
                      "Never expires", ctx.today - dt.timedelta(days=r.randint(500, 1900)), r.choice([admin["name"], lead["name"]])])
    arows = [[a["sam"], a.get("name", ""), ", ".join(a.get("groups") or []), ctx.by_sam.get(a.get("owner"), {}).get("name", a.get("owner", ""))]
             for a in co.get("admin_accounts", [])]
    w.xlsx("Admin/Service and Admin Accounts.xlsx",
           [sheet("Service accounts", ["Account", "Purpose", "SPNs", "Groups", "Password policy", "Password last set", "Owner"], srows,
                  [None, None, None, None, None, "date", None],
                  pre=preamble(ctx, "Service account register", "Passwords are not recorded in this file.")),
            sheet("Admin accounts", ["Account", "Name", "Groups", "Belongs to"], arows,
                  pre=preamble(ctx, "Named administrator accounts", "One per administrator. Never shared."))],
           admin, days_ago(ctx, r, 30, 200))
    return rel


def _it_scripts(ctx, w, sec):
    lead, admin, hd, net = _it_people(ctx)
    r = ctx.rng("it/scripts")
    nb = ctx.netbios
    share = w.prefix.rstrip("/")
    bk = ctx.svc.get("svc_backup")
    shares = sorted(set(ctx.dept_share.values()) | {"Public"})
    bucket = (ctx.co.get("cloud", {}).get("buckets") or {}).get("backups")
    d1 = days_ago(ctx, r, 200, 700)
    if bk:
        offsite = "\n".join([
            "# the last three portal dumps go to the bucket as portal-YYYY-MM-DD.sql.gz, anything older is removed from db/",
            'Get-ChildItem "$Target\\SQL" -Filter "portal_*.sql.gz" | Sort-Object Name -Descending | Select-Object -First 3 | ForEach-Object {',
            "    $d = $_.BaseName.Substring(7, 8)",
            '    $name = "portal-{0}-{1}-{2}.sql.gz" -f $d.Substring(0, 4), $d.Substring(4, 2), $d.Substring(6, 2)',
            '    & gsutil -q cp $_.FullName "gs://%s/db/$name"' % bucket,
            "}",
            '& gsutil ls "gs://%s/db/" | Sort-Object -Descending | Select-Object -Skip 3 | ForEach-Object { & gsutil -q rm $_ }' % bucket,
            "# config exports and the year-end archives are uploaded by hand (it/, finance/, hr/)",
        ]) if bucket else "# The off-site copy is a separate job on the storage gateway (see the DR plan)."
        pass_line = "$BackupPass = '%s'" % bk["password"] if "'" not in bk["password"] else "$BackupPass = @'\n%s\n'@" % bk["password"]
        ps = "\n".join([
            "<#", "  backup-nightly.ps1", "  Nightly mirror of the department shares to the second disk. The log goes to the backup staging share.",
            "  Runs from Task Scheduler on fs01 at 01:30.", "",
            "  %s %s  first version" % (initials(admin), (d1 - dt.timedelta(days=400)).strftime("%m/%d/%Y")),
            "  %s %s  added the HR and Finance shares" % (initials(admin), (d1 - dt.timedelta(days=150)).strftime("%m/%d/%Y")),
            "  %s %s  moved the mirror to E: because C: filled up" % (initials(admin), (d1 - dt.timedelta(days=61)).strftime("%m/%d/%Y")),
            "  %s %s  put the account in the script, the scheduled task kept losing the stored password" %
            (initials(admin), d1.strftime("%m/%d/%Y")), "#>", "",
            '$ErrorActionPreference = "Continue"', '$Stamp   = Get-Date -Format "yyyyMMdd"',
            '$Target  = "\\\\fs01\\Backups$"', '$Mirror  = "E:\\ShareMirror"', '$LogFile = "$Target\\Logs\\backup-$Stamp.log"', "",
            '$BackupUser = "%s\\%s"' % (nb, bk["sam"]), pass_line, "",
            "net use $Target /user:$BackupUser $BackupPass | Out-Null", "",
            "$Shares = @(%s)" % ", ".join('"%s"' % s for s in shares),
            "foreach ($s in $Shares) {",
            '    robocopy "C:\\Shares\\$s" "$Mirror\\$s" /MIR /R:1 /W:1 /NP /XF "~$*" "Thumbs.db" /LOG+:$LogFile',
            "}", "",
            "# keep 14 days of logs", 'Get-ChildItem "$Target\\Logs" -Filter "backup-*.log" |',
            "    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-14) } | Remove-Item -Force", "",
            "# off-site copy", offsite, "",
            "net use $Target /delete /y | Out-Null",
            'Send-MailMessage -To "%s" -From "backup@%s" -Subject "Backup $Stamp finished" -SmtpServer "mail01.%s" -Body (Get-Content $LogFile -Tail 20 | Out-String)'
            % (ctx.c["emails"].get("helpdesk", admin["email"]), ctx.domain, ctx.ad["dns_domain"]), ""])
        w.text("Scripts/backup-nightly.ps1", ps, d1)
        sec.add(share, "Scripts/backup-nightly.ps1", "Backup service account password hard-coded in the nightly backup script",
                system="Active Directory domain %s" % nb, username=bk["sam"], password=bk["password"])
        bat = "\n".join([
            "@echo off", "rem map-drives.bat", "rem Drive mappings for IT staff. Run it from the IT share, it is not part of the logon script.",
            "rem %s %s" % (initials(admin), (d1 + dt.timedelta(days=60)).strftime("%m/%d/%Y")), "",
            "net use S: /delete /y >nul 2>&1", "net use P: /delete /y >nul 2>&1", "net use B: /delete /y >nul 2>&1", "",
            "net use S: \\\\fs01\\%s /persistent:yes" % share, "net use P: \\\\fs01\\Public /persistent:yes", "",
            "rem the backup staging share only lets the service account write",
            "net use B: \\\\fs01\\Backups$ /user:%s\\%s %s /persistent:no" % (nb, bk["sam"], bk["password"]), "",
            "echo Drives mapped.", "pause", ""])
        w.text("Scripts/map-drives.bat", bat, d1 + dt.timedelta(days=60))
        sec.add(share, "Scripts/map-drives.bat", "Backup service account password on a net use command line",
                system="Active Directory domain %s" % nb, username=bk["sam"], password=bk["password"])
    m = ctx.today.month
    ou = "OU=Staff,OU=%s,%s" % (nb.title(), ctx.ad["base_dn"])
    w.text("Scripts/New-StaffUser.ps1", "\n".join([
        "# New-StaffUser.ps1", "# Creates a domain account from the HR new hire form. Run as your adm- account.", "param(",
        "    [Parameter(Mandatory)][string]$First,", "    [Parameter(Mandatory)][string]$Last,",
        "    [Parameter(Mandatory)][string]$Department,", "    [Parameter(Mandatory)][string]$Title", ")", "",
        "$Sam = ($First.Substring(0,1) + $Last).ToLower() -replace \"[^a-z]\", \"\"",
        "$Upn = \"$Sam@%s\"" % ctx.ad["dns_domain"], "",
        "# first password: season + year + !  (help desk tells the user, they must change it at first sign-in)",
        "$Month  = (Get-Date).Month",
        "$Season = switch ($Month) { {$_ -in 12,1,2} {\"Winter\"} {$_ -in 3,4,5} {\"Spring\"} {$_ -in 6,7,8} {\"Summer\"} default {\"Autumn\"} }",
        "$First1 = \"$Season$((Get-Date).Year)!\"", "",
        "New-ADUser -Name \"$First $Last\" -GivenName $First -Surname $Last -SamAccountName $Sam -UserPrincipalName $Upn `",
        "    -Department $Department -Title $Title -Path \"%s\" `" % ou,
        "    -AccountPassword (ConvertTo-SecureString $First1 -AsPlainText -Force) -Enabled $true -ChangePasswordAtLogon $true", "",
        "Add-ADGroupMember -Identity \"All Staff\" -Members $Sam",
        "Add-ADGroupMember -Identity $Department -Members $Sam -ErrorAction SilentlyContinue",
        "Write-Host \"Created $Sam. Remember the %s access request and the phone extension.\"" % ctx.lob, ""]),
        days_ago(ctx, r, 300, 900))
    w.text("Scripts/Get-StaleAccounts.ps1", "\n".join([
        "# Accounts that have not signed in for 90 days. Send the list to HR before disabling anything.",
        "$Cutoff = (Get-Date).AddDays(-90)",
        "Get-ADUser -Filter {Enabled -eq $true} -Properties LastLogonDate, Department, Title |",
        "    Where-Object { $_.LastLogonDate -lt $Cutoff -and $_.SamAccountName -notlike \"svc_*\" } |",
        "    Sort-Object LastLogonDate | Select-Object SamAccountName, Name, Department, Title, LastLogonDate |",
        "    Export-Csv \"\\\\fs01\\%s\\Admin\\stale-accounts.csv\" -NoTypeInformation" % share, ""]), days_ago(ctx, r, 100, 500))
    w.text("Scripts/cleanup-temp.cmd", "\n".join([
        "@echo off", "rem clears temp folders on a PC that is out of disk space. Run as local admin.",
        "del /q /s %TEMP%\\*.* >nul 2>&1", "del /q /s C:\\Windows\\Temp\\*.* >nul 2>&1",
        "rd /s /q C:\\Windows\\SoftwareDistribution\\Download >nul 2>&1", "echo Done. Reboot the PC.", ""]),
        days_ago(ctx, r, 400, 1200))
    w.text("Scripts/README.txt", "\n".join([
        "IT scripts", "==========", "",
        "backup-nightly.ps1    nightly share backup (scheduled task on fs01)",
        "map-drives.bat        drive letters for IT staff, including the backup staging share",
        "New-StaffUser.ps1     create a new starter from the HR form",
        "Get-StaleAccounts.ps1 quarterly clean-up report",
        "cleanup-temp.cmd      free disk space on a PC", "",
        "If you change a script, put your initials and the date in the header.",
        "%s" % admin["first"], ""]), days_ago(ctx, r, 100, 400))


def _it_deploy(ctx, w, sec):
    lead, admin, hd, net = _it_people(ctx)
    r = ctx.rng("it/deploy")
    la = ctx.creds["local_admin"]
    share = w.prefix.rstrip("/")
    b64 = lambda text: base64.b64encode(text.encode("utf-16-le")).decode("ascii")  # noqa: E731
    admin_value = b64(la["password"] + "AdministratorPassword")
    account_value = b64(la["password"] + "Password")
    org = ctx.legal.replace("&", "&amp;")
    xml = "\n".join([
        '<?xml version="1.0" encoding="utf-8"?>',
        "<!-- Answer file for the standard workstation image. Used by the USB build stick and by the imaging share. -->",
        "<!-- %s %s: time zone, local admin account, first-run tasks. Domain join is done by hand after imaging. -->" %
        (initials(admin), days_ago(ctx, r, 500, 1300).strftime("%m/%d/%Y")),
        '<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">',
        '  <settings pass="specialize">',
        '    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">',
        "      <ComputerName>*</ComputerName>", "      <RegisteredOrganization>%s</RegisteredOrganization>" % org,
        "      <RegisteredOwner>Information Technology</RegisteredOwner>", "      <TimeZone>Eastern Standard Time</TimeZone>",
        "    </component>", "  </settings>", '  <settings pass="oobeSystem">',
        '    <component name="Microsoft-Windows-International-Core" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">',
        "      <InputLocale>en-US</InputLocale>", "      <SystemLocale>en-US</SystemLocale>", "      <UILanguage>en-US</UILanguage>",
        "      <UserLocale>en-US</UserLocale>", "    </component>",
        '    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">',
        "      <OOBE>", "        <HideEULAPage>true</HideEULAPage>", "        <HideOnlineAccountScreens>true</HideOnlineAccountScreens>",
        "        <HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE>", "        <ProtectYourPC>3</ProtectYourPC>", "      </OOBE>",
        "      <UserAccounts>", "        <AdministratorPassword>", "          <Value>%s</Value>" % admin_value,
        "          <PlainText>false</PlainText>", "        </AdministratorPassword>", "        <LocalAccounts>",
        '          <LocalAccount wcm:action="add">', "            <Password>", "              <Value>%s</Value>" % account_value,
        "              <PlainText>false</PlainText>", "            </Password>", "            <Description>IT local administrator</Description>",
        "            <DisplayName>%s</DisplayName>" % la["username"], "            <Group>Administrators</Group>",
        "            <Name>%s</Name>" % la["username"], "          </LocalAccount>", "        </LocalAccounts>", "      </UserAccounts>",
        "      <FirstLogonCommands>", '        <SynchronousCommand wcm:action="add">', "          <Order>1</Order>",
        "          <CommandLine>cmd /c powercfg /change standby-timeout-ac 0</CommandLine>",
        "          <Description>No sleep on mains power</Description>", "        </SynchronousCommand>",
        '        <SynchronousCommand wcm:action="add">', "          <Order>2</Order>",
        "          <CommandLine>cmd /c net accounts /maxpwage:unlimited</CommandLine>",
        "          <Description>Local accounts do not expire</Description>", "        </SynchronousCommand>",
        "      </FirstLogonCommands>", "    </component>", "  </settings>", "</unattend>", ""])
    rel = "Deploy/unattend.xml"
    w.text(rel, xml, days_ago(ctx, r, 300, 900))
    sec.add(share, rel, "Local administrator password in the imaging answer file (base64 of the UTF-16LE password with "
            "\"AdministratorPassword\" appended, and again for the %s local account)" % la["username"],
            system="Windows local administrator", username=la["username"], password=la["password"],
            encoding="base64-utf16le-suffix", stored_as=admin_value)
    w.docx("Deploy/Workstation Build Checklist.docx", "Workstation build checklist",
           [P("One sheet per machine. File the finished sheet in the asset folder.", style="Subtitle"),
            KV([("Asset tag", ""), ("User", ""), ("Built by", ""), ("Date", "")]),
            NUM(["Boot from the build stick. The answer file creates the %s local administrator account." % la["username"],
                 "Rename the PC to match the asset tag and join it to %s with your adm- account." % ctx.ad["dns_domain"],
                 "Move the computer object into the Workstations organizational unit.",
                 "Run Windows Update until nothing is left. This takes a while on a fresh image.",
                 "Install the endpoint protection agent and check that it reports in.",
                 "Install %s and confirm the user can sign in to it." % ctx.lob,
                 "Map the copier and print a page.",
                 "Sign in as the user once, so the profile exists, and check the S: and P: drives appear.",
                 "Label the machine and update the asset inventory."]),
            P("Do not change the local administrator password on individual machines. Help desk needs it to be the same everywhere.")],
           hd, days_ago(ctx, r, 200, 600))
    lic = [["Windows 11 Pro", "Operating system", "Image"], ["Microsoft 365 Apps", "Office", "Image"], [ctx.lob, "Line of business", "After join"],
           ["Endpoint protection agent", "Security", "After join"], ["PDF reader", "Utility", "Image"], ["VPN client (certificate)", "Remote access", "Group Policy"],
           ["Remote support agent", "Help desk", "Image"], ["Web browser with managed bookmarks", "Utility", "Group Policy"]]
    w.xlsx("Deploy/Standard Software List.xlsx", [sheet("Standard build", ["Software", "Purpose", "Installed by"], lic,
                                                         pre=preamble(ctx, "Standard workstation software", "Anything else needs a ticket"))],
           hd, days_ago(ctx, r, 150, 500))


def _it_infra(ctx, w):
    lead, admin, hd, net = _it_people(ctx)
    r = ctx.rng("it/infra")
    co = ctx.co
    subnets = co["network"]["subnets"]
    nd = days_ago(ctx, r, 40, 160)
    w.text("Network/Network Diagram.txt", network_diagram_text(ctx), nd)
    # address plan
    prow = [[k, cidr, {"dmz": "Internet-facing servers", "servers": "Internal servers", "workstations": "Staff PCs",
                       "k8s": "Container platform", "soc": "Security monitoring"}.get(k, k), cidr.rsplit(".", 1)[0] + ".1",
             "Static" if k != "workstations" else "Static below .100, DHCP .100 to .199"] for k, cidr in subnets.items()]
    srow = [[n, h["fqdn"], h["ip"], h.get("subnet", ""), h["role"]] for n, h in
            sorted(ctx.hosts.items(), key=lambda t: tuple(int(x) for x in t[1]["ip"].split(".")))]
    w.xlsx("Network/IP Address Plan.xlsx",
           [sheet("Subnets", ["Name", "Network", "Use", "Gateway", "Addressing"], prow, pre=preamble(ctx, "IP address plan", "Subnets")),
            sheet("Static addresses", ["Host", "FQDN", "IP address", "Subnet", "Role"], srow, [None, None, "text", None, None],
                  pre=preamble(ctx, "IP address plan", "Static assignments. Ask %s before using a new address." % net["first"]))],
           net, nd + dt.timedelta(days=2))
    # firewall change log
    portal = co.get("portal", {})
    changes = []
    if "edge01" in ctx.hosts:
        changes.append(("any", ctx.hosts["edge01"]["ip"], "tcp/443, tcp/80", "Public website and portal through the edge proxy", 1500))
    if "edge01" in ctx.hosts and "web01" in ctx.hosts:
        changes.append((ctx.hosts["edge01"]["ip"], ctx.hosts["web01"]["ip"], "tcp/80", "Edge proxy to web server", 1500))
    if "mail01" in ctx.hosts:
        changes.append(("any", ctx.hosts["mail01"]["ip"], "tcp/25, tcp/587, tcp/993", "Mail server", 1400))
    if "web01" in ctx.hosts and portal.get("db"):
        changes.append((ctx.hosts["web01"]["ip"], portal["db"]["host"], "tcp/%s" % portal["db"]["port"], "Portal to its database", 1100))
        api = portal.get("internal_api", "")
        if api:
            changes.append((ctx.hosts["web01"]["ip"], api.split("//")[-1].split(":")[0], "tcp/%s" % api.rsplit(":", 1)[-1],
                            "Portal to internal API", 1100))
        if portal.get("redis"):
            changes.append((ctx.hosts["web01"]["ip"], portal["redis"]["host"], "tcp/%s" % portal["redis"]["port"], "Portal session cache", 1090))
        if portal.get("ldap"):
            changes.append((ctx.hosts["web01"]["ip"], portal["ldap"]["host"], "tcp/389", "Portal staff sign-in against the domain", 760))
    changes += [(subnets.get("workstations", "workstations"), subnets.get("servers", "servers"), "any",
                 "Temporary during the %s migration. To be tightened." % ctx.lob, 820),
                (subnets.get("servers", "servers"), "any", "any", "Outbound for patches, vendor support and cloud backups", 1300),
                (subnets.get("dmz", "dmz"), subnets.get("servers", "servers"), "tcp/22", "Deploy account access from the web server for releases", 540),
                ("vendor support range", subnets.get("servers", "servers"), "tcp/3389", "%s remote support. Supposed to be enabled on request only." % ctx.lob_vendor, 400)]
    crow = []
    for i, (src, dst, port, why, ago) in enumerate(sorted(changes, key=lambda c: -c[4]), 1):
        d = workday(ctx.today - dt.timedelta(days=ago + r.randint(0, 60)))
        crow.append(["FW-%03d" % (i * 3 + 100), d, asof(ctx, r.choice([lead, admin]), d, "Information Technology")["name"], src, dst, port, "Allow", why,
                     asof(ctx, net, d, "Information Technology")["name"], "Yes" if r.random() < 0.7 else "No ticket"])
    w.xlsx("Network/Firewall Change Log.xlsx",
           [sheet("Changes", ["Change", "Date", "Requested by", "Source", "Destination", "Port", "Action", "Reason", "Implemented by",
                              "Ticket"], crow, [None, "date", None, "text", "text", "text", None, None, None, None],
                  pre=preamble(ctx, "Firewall change log", "Every rule change goes here before it goes on the firewall"))],
           net, days_ago(ctx, r, 20, 120))
    # asset inventory
    servers = []
    for n, h in sorted(ctx.hosts.items()):
        if n.startswith("ws"):
            continue
        servers.append([n, h["fqdn"], h["ip"], h.get("subnet", ""), "Windows Server" if h["os"] == "windows" else "Linux", h["role"],
                        "Yes" if h.get("domain_joined") else "No", "Cloud tenancy", r.choice([admin["name"], net["name"], lead["name"]]),
                        ctx.today - dt.timedelta(days=_last_patched(ctx, n))])
    models = ["Latitude 5440", "Latitude 5540", "ThinkPad T14 Gen 4", "ThinkPad E15", "EliteBook 840 G9", "OptiPlex 7010 SFF", "ProDesk 400 G7"]
    pcs = []
    ws_user = {h.get("user"): (n, h) for n, h in ctx.hosts.items() if n.startswith("ws")}
    for i, e in enumerate(sorted(ctx.emps, key=lambda x: x["sam"])):
        rr = ctx.rng("asset/" + e["sam"])
        bought = max(dt.date.fromisoformat(e["hired"]), ctx.today - dt.timedelta(days=rr.randint(120, 1700)))
        tag = "BW-%04d" % (1200 + i * 3 + rr.randint(0, 2))
        if e["sam"] in ws_user:
            n, h = ws_user[e["sam"]]
            pcs.append([tag, n, h["ip"], e["name"], e["department"], rr.choice(models[5:]), "".join(rr.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") for _ in range(7)),
                        bought, bought + dt.timedelta(days=1095), "In use"])
        else:
            pcs.append([tag, "LT-%s" % tag[3:], "DHCP", e["name"], e["department"], rr.choice(models[:5]),
                        "".join(rr.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") for _ in range(7)), bought, bought + dt.timedelta(days=1095), "In use"])
    other = [["fw01", "Firewall", "192.168.10.1", "Server room"], ["sw-core-01", "Core switch, 48 port", "192.168.10.2", "Server room"],
             ["sw-acc-01", "Access switch, 48 port PoE", "192.168.10.3", "First floor closet"], ["sw-acc-02", "Access switch, 48 port PoE", "192.168.10.4", "Second floor closet"],
             ["wlc01", "Wireless controller", "192.168.10.5", "Server room"], ["ups01", "UPS 3000VA", "192.168.10.20", "Server room"],
             ["pbx01", "Phone system", "192.168.10.30", "Server room"], ["mfp-front", "Copier, front office", "192.168.10.41", "Reception"],
             ["mfp-2f", "Copier, second floor", "192.168.10.42", "Second floor"]]
    inv_date = days_ago(ctx, r, 10, 70)
    w.xlsx("Assets/Asset Inventory.xlsx",
           [sheet("Servers", ["Hostname", "FQDN", "IP address", "Subnet", "Operating system", "Role", "Domain joined", "Location", "Owner",
                              "Last fully patched"], servers, [None, None, "text", None, None, None, None, None, None, "date"],
                  pre=preamble(ctx, "Asset inventory: servers", "Reviewed %s" % us_date(inv_date))),
            sheet("PCs and laptops", ["Asset tag", "Hostname", "IP address", "Assigned to", "Department", "Model", "Serial", "Purchased",
                                      "Warranty ends", "Status"], pcs, [None, None, "text", None, None, None, "text", "date", "date", None],
                  pre=preamble(ctx, "Asset inventory: PCs and laptops", "One device per salaried employee")),
            sheet("Network and other", ["Name", "Type", "Management address", "Location"], other, [None, None, "text", None],
                  pre=preamble(ctx, "Asset inventory: network and other", "Old office management network"))],
           admin, inv_date, editor=hd)
    # patch status, three months
    for back in (2, 1, 0):
        idx = ctx.today.year * 12 + ctx.today.month - 1 - back
        y, m = idx // 12, idx % 12 + 1
        as_of = min(ctx.today, month_end(y, m)) if back else workday(ctx.today - dt.timedelta(days=r.randint(1, 4)))
        prow = []
        for n, h in sorted(ctx.hosts.items()):
            days = _last_patched(ctx, n) - 30 * back
            if n.startswith("ws"):
                days = ctx.rng("patch/%s/%d" % (n, back)).randint(4, 33)
            days = max(3, days)
            crit = 0 if days < 35 else min(60, days // 22)
            prow.append([n, "Windows Server" if h["os"] == "windows" and not n.startswith("ws") else "Windows" if h["os"] == "windows" else "Linux",
                         h["role"].split(":")[0].split("(")[0].strip(), as_of - dt.timedelta(days=days), days, crit, crit * 3 + (days // 15),
                         "Yes" if days > 60 and h["os"] == "windows" else "No",
                         "" if days < 35 else "Needs a maintenance window" if days < 200 else
                         "Vendor says do not patch without them" if "iis" in n or "app" in n else "No window agreed with the business"])
        behind = sum(1 for x in prow if x[4] > 30)
        w.xlsx("Patching/Patch Status %d-%02d.xlsx" % (y, m),
               [sheet("Patch status", ["Host", "Platform", "Role", "Last fully patched", "Days since", "Missing critical", "Missing other",
                                       "Reboot pending", "Notes"], prow, [None, None, None, "date", "int", "int", "int", None, None],
                      pre=preamble(ctx, "Patch status, %s %d" % (MONTHS[m - 1], y),
                                   "%d of %d machines are more than 30 days behind. Target is zero." % (behind, len(prow))))],
               admin, as_of, editor=lead)
    # vendors and licenses
    vrow = []
    for v in ctx.vendors:
        if v["category"] in ("Voice and internet circuits", "IT hardware and project services", "Copier lease and managed print",
                             "%s licensing and support" % ctx.lob, "Alarm monitoring and access control"):
            vrow.append([v["name"], v["category"], "A-%06d" % r.randint(0, 999999), v["contact"], v["phone"], v["email"],
                         ctx.today + dt.timedelta(days=r.randint(30, 700)), v["monthly"] * 12])
    for name, cat in (("Namestead Domains", "Domain registration and DNS"), ("Brightpath Cloud", "Cloud hosting and storage"),
                      ("Sentinel Ridge Security", "Endpoint protection licensing"), ("Keystone Backup", "Backup software maintenance")):
        vrow.append([name, cat, "A-%06d" % r.randint(0, 999999), ctx.person(r), ctx.phone(r), "support@%s.example" % slug(name),
                     ctx.today + dt.timedelta(days=r.randint(30, 700)), r.randrange(1200, 64000, 100)])
    w.xlsx("Vendors/IT Vendor List.xlsx",
           [sheet("Vendors", ["Vendor", "Service", "Account", "Contact", "Phone", "Support email", "Contract ends", "Annual cost"], vrow,
                  [None, None, "text", None, None, None, "date", "money0"], sums=(7,),
                  pre=preamble(ctx, "IT vendor list", "Renewal dates feed the budget. Keep them current."))], lead, days_ago(ctx, r, 15, 90))
    emp = len(ctx.emps)
    total = int(ctx.p["company"].get("employee_count", emp))
    lrow = [["Microsoft 365 Business Premium", "Microsoft", total, total - r.randint(2, 12), 264], ["Windows Server Datacenter (per core)", "Microsoft", 64, 64, 385],
            ["Windows Server user CALs", "Microsoft", total, total, 46], ["SQL Server Standard (per core)", "Microsoft", 8, 8, 1859],
            [ctx.lob, ctx.lob_vendor, total, total - r.randint(5, 30), r.randrange(380, 1400, 20)],
            ["Endpoint protection", "Sentinel Ridge Security", total + 20, total + r.randint(-8, 6), 38], ["Backup software, per server", "Keystone Backup", 10, len(_server_names(ctx)), 590],
            ["Adobe Acrobat Pro", "Adobe", 25, r.randint(26, 34), 240], ["Remote support tool", "Brightpath Cloud", 5, 5, 420],
            ["Diagramming software", "Microsoft", 6, r.randint(3, 6), 180]]
    pre = preamble(ctx, "Software license tracker", "Counts from the last true-up. Red flags: anything where in use is above owned.")
    f = len(pre) + 2
    rows = []
    for i, (prod, vendor, owned, used_n, cost) in enumerate(lrow):
        rr = f + i
        rows.append([prod, vendor, owned, used_n, Formula("C%d-D%d" % (rr, rr), owned - used_n, "int"),
                     ctx.today + dt.timedelta(days=r.randint(20, 360)), cost, Formula("C%d*G%d" % (rr, rr), owned * cost, "money0")])
    w.xlsx("Licenses/Software License Tracker.xlsx",
           [sheet("Licenses", ["Product", "Vendor", "Owned", "In use", "Spare (short)", "Renewal", "Unit cost per year", "Annual cost"], rows,
                  [None, None, "int", "int", "int", "date", "money0", "money0"], sums=(7,), pre=pre)], admin, days_ago(ctx, r, 10, 60), editor=lead)


def _it_docs(ctx, w):
    lead, admin, hd, net = _it_people(ctx)
    r = ctx.rng("it/docs")
    fin = ctx.fin
    bucket = (ctx.co.get("cloud", {}).get("buckets") or {}).get("backups")
    offsite = "the cloud storage bucket %s" % bucket if bucket else "a cloud storage bucket"
    # disaster recovery plan
    systems = []
    for n in _server_names(ctx):
        h = ctx.hosts[n]
        tier = 1 if n in ("dc01", "app01", "web01", "fs01") else 2 if n in ("mail01", "iis01", "edge01") else 3
        systems.append([n, h["role"], "Tier %d" % tier, {1: "4 hours", 2: "24 hours", 3: "72 hours"}[tier], {1: "24 hours", 2: "24 hours", 3: "7 days"}[tier],
                        r.choice([admin["name"], net["name"]])])
    d = days_ago(ctx, r, 300, 800)
    dr_author = asof(ctx, lead, d, "Information Technology")
    blocks = [
        P("Information Technology  |  %s" % ctx.name, style="Subtitle"),
        TABLE(None, [["Plan owner", ctx.who(dr_author)], ["Version", "2.%d" % r.randint(0, 4)], ["Last reviewed", long_date(d)],
                     ["Last exercised", "Not yet exercised. A tabletop exercise is overdue."]], widths=[2, 6]),
        H("1. Purpose"),
        P("This plan describes how %s restores its systems after an event that takes them out of service: a ransomware "
          "attack, loss of the server environment, a failed upgrade of %s or a long outage at a provider. It covers "
          "technology only. Department downtime procedures are kept by each department." % (ctx.name, ctx.lob)),
        H("2. Declaring a disaster"),
        P("%s or, in their absence, %s declares a disaster and starts this plan. Tell %s and %s within 30 minutes. If "
          "the event may involve %s, call the cyber insurance breach line before doing anything else. The number is on "
          "the policy declarations in the Finance share. Do not restore over evidence." %
          (lead["name"], admin["name"], ctx.ceo["name"], ctx.cfo["name"], lower_first(ctx.data_classes[0]))),
        H("3. Recovery priorities"),
        TABLE(["System", "Role", "Tier", "Recovery time", "Maximum data loss", "Owner"], systems, widths=[0.9, 3.4, 0.7, 1.1, 1.2, 1.5], size=9),
        H("4. Backups"),
        BUL(["Department shares are mirrored every night at 01:30 to a second disk in the same server (E:\\ShareMirror on fs01) by a "
             "scheduled task running as the backup service account. The log is written to \\\\fs01\\Backups$\\Logs.",
             "The portal database is dumped every night and the dump is copied to \\\\fs01\\Backups$\\SQL. Seven nightly dumps are kept.",
             "The contents of the backup share are copied to %s every night. Three nightly database dumps are kept there." % offsite,
             "Configuration exports for the firewall, switches, DNS and Group Policy are saved under Config when someone remembers.",
             "Domain controller: system state backup weekly to a second disk in dc01.",
             "Nobody has restored from any of these in the last two years. The auditors have noted it."]),
        H("5. Restore order"),
        NUM(["Isolate. Disconnect affected machines from the network. Do not power them off.",
             "Rebuild or restore dc01 first. Nothing else signs in without it.",
             "Restore fs01 and the shares from the most recent clean backup.",
             "Restore the portal database to app01, then bring up the internal API and web01.",
             "Restore mail01, then the intranet.", "Reset every service account password and the local administrator password before reconnecting anything.",
             "Workstations are re-imaged, not cleaned."]),
        H("6. Contacts"),
        TABLE(["Name", "Role", "Mobile", "Email"],
              [[e["name"], e["title"], e["mobile"], e["email"]] for e in uniq([lead, admin, net, hd, ctx.ceo, ctx.cfo])] +
              [[ctx.msp, "Outside IT support", ctx.phone(r), "support@%s.example" % slug(ctx.msp)],
               [ctx.insurer["broker_rep"], "Insurance broker, %s" % ctx.insurer["broker"], ctx.phone(r), ""]], widths=[2.2, 2.8, 1.5, 3], size=9),
        H("7. Known gaps"),
        BUL(["The backup share is on the same server as the data it protects.",
             "The backup service account can read every share and its password has not been changed since it was created.",
             "There is no offline or immutable copy. The cloud bucket is writable by the same account that writes the backups.",
             "This plan has never been exercised end to end."]),
    ]
    w.docx("DR/Disaster Recovery Plan.docx", "Disaster Recovery Plan", blocks, dr_author, d, confidential=True)
    sched = [["Department shares", "fs01", "Nightly 01:30", "robocopy mirror", "E:\\ShareMirror on fs01", "14 days of logs, 1 copy"],
             ["Portal database", "app01", "Nightly 00:45", "pg_dump, gzip", "\\\\fs01\\Backups$\\SQL", "7 nightly"],
             ["Off-site copy", "fs01", "Nightly 03:00", "cloud sync", offsite, "3 nightly dumps, monthly archives"],
             ["Domain controller system state", "dc01", "Weekly Sunday 02:00", "Windows Server Backup", "D:\\WindowsImageBackup on dc01", "4 weekly"],
             ["Network device configs", "fw01, switches", "Manual", "copy and paste", "\\\\fs01\\Backups$\\Config", "Whatever is there"],
             ["Leaver profiles", "PCs", "On departure", "zip of the profile", "\\\\fs01\\Backups$\\Users", "12 months, in theory"]]
    w.xlsx("DR/Backup Schedule.xlsx", [sheet("Backups", ["What", "Source", "When", "How", "Destination", "Retention"], sched,
                                              pre=preamble(ctx, "Backup schedule", "Owner: %s" % admin["name"]))], admin, d + dt.timedelta(days=30))
    # onboarding and offboarding
    w.docx("Onboarding/IT Onboarding Checklist.docx", "IT onboarding checklist",
           [P("Start when the HR new hire form arrives. Finish before 8:00 on day one.", style="Subtitle"),
            TABLE(["Step", "Detail", "Done"], [
                ["Account", "Run New-StaffUser.ps1 from the Scripts folder. First password follows the season and year pattern.", ""],
                ["Groups", "All Staff, the department group, VPN Users if the manager asked for remote access", ""],
                ["Mailbox", "Created automatically within the hour. Add to the department distribution list.", ""],
                [ctx.lob, "Raise the access request with the application owner. Role comes from the form.", ""],
                ["Portal", "Staff portal account only for roles that deal with %s" % ctx.cust_p, ""],
                ["Hardware", "Laptop from stock, built from the standard image, asset inventory updated", ""],
                ["Phone", "Extension assigned and added to the phone list on the Public drive", ""],
                ["Setup sheet", "Print the IT setup sheet and give it to HR for the welcome pack", ""]], widths=[1.4, 5.8, 0.8])],
           hd, days_ago(ctx, r, 100, 400))
    w.docx("Onboarding/IT Offboarding Checklist.docx", "IT offboarding checklist",
           [P("Start when HR sends the separation notice. For involuntary separations HR will give a time. Do not act early.", style="Subtitle"),
            NUM(["Disable the domain account at the agreed time. Do not delete it for 90 days.",
                 "Reset the password and remove the account from all groups except Domain Users.",
                 "Disable %s and staff portal access. These are separate from the domain account." % ctx.lob,
                 "Forward the mailbox to the manager for 30 days.",
                 "Collect the laptop, badge and any tokens. Update the asset inventory.",
                 "Zip the user's profile to \\\\fs01\\Backups$\\Users and wipe the machine.",
                 "If the person had admin rights or knew shared passwords, change those passwords. This step is usually skipped. Do not skip it."])],
           hd, days_ago(ctx, r, 100, 400))
    # projects
    d2 = days_ago(ctx, r, 30, 110)
    cost = [("Multi-factor authentication for VPN and admin accounts", r.randrange(14000, 32000, 500)),
            ("Password vault, 10 administrators", r.randrange(4000, 9000, 100)),
            ("Managed local administrator passwords (LAPS)", 0), ("Consulting, %s" % ctx.msp, r.randrange(12000, 30000, 500)),
            ("Staff training and communications", r.randrange(2000, 6000, 100))]
    blocks = memo_head(ctx, "%s; %s" % (ctx.who(ctx.cfo), ctx.who(ctx.ceo)), lead, d2, "Security improvements: budget request for FY%d" % (ctx.fy + 1),
                       cc=admin["name"], confidential=True)
    blocks += [
        P("The cyber insurance renewal, the auditors' management letter and our own assessment all point at the same "
          "handful of weaknesses. This memo asks for the money to fix them in FY%d. None of it is exotic. It is the "
          "basic hygiene we have put off because the team has been busy keeping %s running." % (ctx.fy + 1, ctx.lob)),
        H("What is wrong today", 2),
        BUL(["Remote access is by certificate only. There is no second factor, and enrollment is open to more people than it should be.",
             "Every Windows machine has the same local administrator password. If one PC is compromised, they all are.",
             "Shared passwords live in a spreadsheet on the IT share and in scripts.",
             "Several service accounts have old, weak passwords that never expire. Some are members of privileged groups.",
             "Servers are many months behind on patches because nobody will agree a maintenance window."]),
        H("What I am asking for", 2),
        TABLE(["Item", "Cost"], [[n, usd0(c) if c else "No license cost. Staff time only."] for n, c in cost] +
              [["Total", usd0(sum(c for _, c in cost))]], widths=[5.6, 2], bold_last=True),
        H("What happens if we do not", 2),
        P("Under the current cyber policy we carry 50 percent coinsurance on a ransomware loss if multi-factor "
          "authentication was not enforced on remote access. On a loss of the size other organizations like ours have "
          "had, our share would be many times the cost of this project."),
        P("I would like 20 minutes at the next leadership meeting to walk through it."),
    ]
    w.docx("Projects/Security Improvements - FY%d Budget Request.docx" % (ctx.fy + 1), "Security improvements budget request",
           blocks, lead, d2, show_title=False, confidential=True)
    tasks = [("Vendor kickoff and environment review", 0, 10, "Done"), ("Build and validate the staging environment", 10, 30, "Done"),
             ("Data conversion dry run 1", 30, 45, "Done"), ("Interface and report validation", 40, 70, "In progress"),
             ("Super user training", 60, 75, "In progress"), ("Data conversion dry run 2", 70, 80, "Not started"),
             ("Go or no-go decision", 82, 83, "Not started"), ("Cutover weekend", 88, 90, "Not started"), ("Hypercare", 90, 104, "Not started")]
    start = ctx.today - dt.timedelta(days=r.randint(45, 62))
    trow = [[i, t, r.choice([admin["name"], lead["name"], net["name"], ctx.lob_vendor]), workday(start + dt.timedelta(days=a), forward=True),
             workday(start + dt.timedelta(days=b), forward=True), st] for i, (t, a, b, st) in enumerate(tasks, 1)]
    w.xlsx("Projects/%s Upgrade - Project Plan.xlsx" % safe_name(ctx.lob),
           [sheet("Plan", ["#", "Task", "Owner", "Start", "Finish", "Status"], trow, [None, None, None, "date", "date", None],
                  pre=preamble(ctx, "%s upgrade project plan" % ctx.lob, "Project manager: %s" % lead["name"]))], lead, days_ago(ctx, r, 2, 9))
    # security
    flags = set()
    for s in ctx.co["service_accounts"]:
        flags.update(s.get("flags") or [])
    for e in ctx.emps:
        flags.update(e.get("flags") or [])
    findings = [("High", "The same local administrator account and password is present on every Windows host sampled.",
                 "Deploy managed, unique local administrator passwords.")]
    if "kerberoastable" in flags:
        findings.append(("High", "Service accounts with registered service principal names use weak, non-expiring passwords. "
                         "Tickets for these accounts can be requested by any domain user and attacked offline.",
                         "Move to group managed service accounts or set long random passwords."))
    if "no_preauth" in flags:
        findings.append(("Medium", "At least one user account does not require Kerberos pre-authentication.",
                         "Clear the setting and review how it came to be enabled."))
    if "password_in_description" in flags:
        findings.append(("High", "A service account has its password recorded in the directory description field, readable by every user.",
                         "Remove the text and change the password."))
    findings += [("High", "Credentials are stored in clear text in scripts and spreadsheets on a file share readable by all staff.",
                  "Move shared credentials into a vault. Remove them from scripts."),
                 ("High", "Server operating systems are missing many months of security updates.", "Agree a monthly maintenance window."),
                 ("Medium", "The customer portal's built-in administrator account still has a default-style password.", "Change it and disable the built-in account."),
                 ("Medium", "Remote access relies on a certificate alone, with broad enrollment rights on the certificate template."
                  if "ca01" in ctx.hosts else "Remote access does not require a second factor.",
                  "Restrict enrollment and add a second factor."),
                 ("Medium", "Workstations can reach every port on every server.", "Segment the network and allow only what is needed."),
                 ("Low", "Password policy allows eight-character passwords and seasonal patterns are common.", "Raise the minimum length and screen for common patterns.")]
    ad_date = days_ago(ctx, r, 150, 330)
    head = {"name": ctx.msp, "tagline": "Security Assessment Services", "style": "plain", "lines": ["Prepared for %s" % ctx.legal]}
    w.pdf("Security/Security Assessment Summary %d.pdf" % ad_date.year, "Internal security assessment: summary of findings",
          [STAMP("CONFIDENTIAL"),
           P("Prepared for %s, %s. Fieldwork was carried out over five days in %s %d from a standard staff workstation "
             "and account provided by the client. This summary lists the findings. Technical detail and evidence are in "
             "the full report delivered to %s." % (lead["name"], lead["title"], MONTHS[ad_date.month - 1], ad_date.year, lead["first"])),
           H("Overall", 2),
           P("Starting as an ordinary member of staff, the assessor obtained administrative control of the Windows "
             "domain within two working days. No single flaw made this possible. It was a chain of small ones, each of "
             "which is common and each of which is inexpensive to fix."),
           H("Findings", 2),
           TABLE(["#", "Rating", "Finding", "Recommendation"],
                 [[str(i), sev, text, fix] for i, (sev, text, fix) in enumerate(findings, 1)], widths=[0.3, 0.8, 4.3, 2.8], size=9),
           H("Status at the time of writing", 2),
           P("Management has accepted all findings. Remediation of the high-rated items depends on the budget request "
             "for the coming fiscal year.")],
          ctx.msp, ad_date, letterhead=head, footer_text="%s  |  Confidential" % ctx.msp, header_text="Security assessment summary",
          color="#2B2B2B")
    prow = []
    sim = days_ago(ctx, r, 20, 80)
    for e in sorted(ctx.emps, key=lambda x: (x["department"], x["last"])):
        rr = ctx.rng("phish/" + e["sam"])
        opened = rr.random() < 0.7
        clicked = opened and rr.random() < 0.27
        prow.append([e["name"], e["department"], e["title"], "Yes" if opened else "No", "Yes" if clicked else "No",
                     "Yes" if clicked and rr.random() < 0.55 else "No", "Yes" if (not clicked and rr.random() < 0.2) else "No"])
    w.xlsx("Security/Phishing Simulation Results %s.xlsx" % sim.strftime("%Y-%m"),
           [sheet("Results", ["Employee", "Department", "Title", "Opened", "Clicked link", "Entered password", "Reported"], prow,
                  pre=preamble(ctx, "Phishing simulation results", "Template: \"Your mailbox is almost full\". Sent %s. Click rate %d%%." %
                               (us_date(sim), round(100.0 * sum(1 for x in prow if x[4] == "Yes") / len(prow)))))], hd, sim + dt.timedelta(days=6), editor=lead)
    irow = []
    kinds = [("Phishing email reported", "Low", "Blocked sender, no clicks"), ("Lost laptop", "Medium", "Device was encrypted. Remote wipe sent."),
             ("Malware alert on a workstation", "Medium", "Re-imaged the PC"), ("Account lockouts from an unknown source", "Low", "Old phone with a stale password"),
             ("Misdirected email containing %s data" % ctx.cust_s, "High", "Recipient confirmed deletion. Logged with compliance."),
             ("Suspicious sign-in from another country", "Medium", "Password reset. User was traveling."),
             ("Vendor notified us of their own breach", "Medium", "No company data involved per vendor letter"),
             ("Wire fraud attempt by email to accounts payable", "High", "Caught by the call-back. No loss.")]
    for i in range(r.randint(9, 14)):
        d0 = ctx.today - dt.timedelta(days=r.randint(6, 520))
        k = r.choice(kinds)
        irow.append(["SEC-%d-%03d" % (d0.year, r.randint(1, 90)), d0, k[0], k[1], r.choice(ctx.emps)["name"], k[2], r.choice([admin["name"], hd["name"], lead["name"]]),
                     "Closed" if (ctx.today - d0).days > 10 else "Open"])
    w.xlsx("Security/Security Incident Log.xlsx",
           [sheet("Incidents", ["Ref", "Date", "What happened", "Severity", "Reported by", "Outcome", "Handled by", "Status"],
                  sorted(irow, key=lambda x: x[1]), [None, "date", None, None, None, None, None, None],
                  pre=preamble(ctx, "Security incident log", "Anything that might involve %s goes to compliance the same day" % lower_first(ctx.data_classes[0])))],
           admin, days_ago(ctx, r, 3, 15))
    # help desk exports and knowledge base
    subjects = [("Password reset", "Account"), ("Locked out after holiday", "Account"), ("Cannot print to the front office copier", "Printing"),
                ("%s is slow" % ctx.lob, "Application"), ("%s error when saving" % ctx.lob, "Application"), ("New starter setup", "Onboarding"),
                ("Laptop will not connect to VPN", "Remote access"), ("Shared drive missing", "File shares"), ("Need access to another department's folder", "File shares"),
                ("Outlook keeps asking for password", "Email"), ("Suspicious email", "Security"), ("Monitor flickering", "Hardware"),
                ("Request for Adobe Acrobat", "Software"), ("Phone extension not ringing", "Phones"), ("Scan to folder stopped working", "Printing")]
    for back in (2, 1, 0):
        idx = ctx.today.year * 12 + ctx.today.month - 1 - back
        y, m = idx // 12, idx % 12 + 1
        rr = ctx.rng("tickets/%d-%02d" % (y, m))
        last_day = min(ctx.today, month_end(y, m)).day
        rows = []
        no = 20000 + (y - 2020) * 2400 + m * 190
        for i in range(rr.randint(55, 95)):
            subj, cat = rr.choice(subjects)
            e = rr.choice(ctx.emps)
            opened = dt.datetime(y, m, rr.randint(1, last_day), rr.randint(7, 17), rr.randint(0, 59))
            hours = rr.choice([0.2, 0.5, 1, 2, 4, 8, 26, 50, 120])
            closed = opened + dt.timedelta(hours=hours)
            done = closed.date() <= ctx.today
            rows.append(["INC%07d" % (no + i), opened.strftime("%m/%d/%Y %H:%M"), e["name"], e["department"], cat, subj,
                         rr.choice([hd["name"], hd["name"], admin["name"], net["name"]]), "Resolved" if done else "Open",
                         closed.strftime("%m/%d/%Y %H:%M") if done else "", rr.choice(["", "", "User confirmed fixed", "Reset to the standard first password",
                                                                                         "Rebooted", "Escalated to vendor", "Re-mapped drive", "Duplicate"]) if done else ""])
        rows.sort(key=lambda x: (x[1][6:10], x[1][0:5], x[1][11:]))
        w.csv("Helpdesk/Ticket Exports/tickets-%d-%02d.csv" % (y, m),
              ["Ticket", "Opened", "Requester", "Department", "Category", "Subject", "Assigned to", "Status", "Resolved", "Resolution note"],
              rows, min(ctx.today, month_end(y, m) + dt.timedelta(days=2)))
    w.text("Helpdesk/KB/scan-to-folder.txt", "\n".join([
        "Scan to folder (all copiers)", "", "Copiers save scans to \\\\fs01\\Scans using the %s\\svc_scanner account." % ctx.netbios,
        "If scans stop arriving:", "  1. Check the account is not locked (ADUC, find svc_scanner).",
        "  2. On the copier web panel go to Address Book > SMB and re-enter the account password. It is in the password sheet.",
        "  3. Check the Scans share still has space.", "",
        "Do NOT change the svc_scanner password without booking time to visit every copier.", ""]), days_ago(ctx, r, 200, 800))
    w.text("Helpdesk/KB/vpn-troubleshooting.txt", "\n".join([
        "VPN troubleshooting", "", "The VPN uses a user certificate that enrolls automatically from pki.%s." % ctx.ad["dns_domain"],
        "1. Is the laptop signed in with the domain account? Local accounts get no certificate.",
        "2. Open certmgr.msc > Personal > Certificates. There should be one issued by the company CA with the user's name.",
        "3. No certificate: connect in the office once, run gpupdate /force, sign out and in.",
        "4. Certificate present but no connection: check the date and time on the laptop.",
        "5. Still broken: remote in when they are next in the office.", "",
        "Contractors: add to VPN Users and they enroll the same way. Remember to remove them afterwards.", ""]), days_ago(ctx, r, 150, 600))
    w.docx("Helpdesk/KB/Resetting a password.docx", "Resetting a user's password",
           [NUM(["Confirm who is calling. Ring them back on the extension in the phone list if you do not recognize the voice.",
                 "In Active Directory Users and Computers find the account under Staff.",
                 "Reset the password to the standard first password for the current season and tick \"User must change password at next logon\".",
                 "Unlock the account if it is locked.", "Tell the user the password over the phone. Do not email it.", "Log the ticket."]),
            P("Help desk can reset any account under Staff, including other IT staff. Admin (adm-) accounts and service accounts are reset "
              "only by %s or %s." % (admin["name"], lead["name"]))], hd, days_ago(ctx, r, 120, 500))
    # team meetings
    for k in range(6):
        d = workday(ctx.today - dt.timedelta(days=4 + 14 * k))
        rr = ctx.rng("it/meeting/%d" % k)
        team = [e for e in ctx.members("Information Technology") if e["hired"] <= d.isoformat()]
        items = rr.sample([
            "Patching: still no agreed window for the Windows servers. %s to raise it again with the leadership team." % lead["first"],
            "%s upgrade: dry run went fine apart from two reports that came out blank. Vendor is looking." % ctx.lob,
            "Backups: the nightly job to the cloud failed two nights running. Fixed, but nobody noticed for three days because the alert goes to a mailbox no one reads.",
            "Help desk: %d tickets open, oldest is %d days. Mostly waiting on users." % (rr.randint(9, 31), rr.randint(12, 40)),
            "Password spreadsheet: agreed again that it should move into a vault. No budget until next year.",
            "New starters: %d next month. Laptops are in stock." % rr.randint(1, 5),
            "Insurer questionnaire needs answers by the end of the month. %s has the draft." % lead["first"],
            "Leavers: found two accounts still enabled for people who left in the spring. Disabled. HR notices are not reaching us.",
            "Copier on the second floor keeps dropping off the network. Replacement is in the budget request.",
            "Certificate on the intranet expires next month. %s to renew." % net["first"],
            "Old office management network: still has default passwords on a couple of devices. On the list.",
            "Security assessment follow-up: three of ten findings closed."], 4)
        w.docx("Meetings/%s IT Team Meeting.docx" % d.strftime("%Y-%m-%d"), "IT team meeting, %s" % long_date(d),
               [KV([("Present", "; ".join(e["first"] for e in team)), ("Notes", rr.choice(team)["first"])]), RULE(), NUM(items),
                H("Actions", 3),
                TABLE(["Action", "Who", "When"], [[a, rr.choice(team)["first"], us_date(workday(d + dt.timedelta(days=rr.choice([7, 14])), forward=True))]
                                                 for a in rr.sample(["Chase the maintenance window", "Check last night's backup log", "Update the asset inventory",
                                                                     "Close stale tickets", "Order toner", "Renew the certificate", "Write up the outage"], 3)],
                      widths=[5, 1.6, 1.4])], rr.choice(team), d)


def build_it(ctx, out, sec):
    w = Writer(ctx, out, ctx.dept_share.get("Information Technology", "IT"))
    _it_admin(ctx, w, sec)
    _it_scripts(ctx, w, sec)
    _it_deploy(ctx, w, sec)
    _it_infra(ctx, w)
    _it_docs(ctx, w)


# ============================================================================ personal documents (profiles, leavers)
SCHOOLS = ["Lakeshore Community College", "Ridgeline University", "Brightwater State University", "Stonebridge University",
           "Maplewood Technical College", "Crestview Community College", "Harborview University"]


def household_budget_sheets(ctx, r, person, salary):
    net = round(salary / 12.0 * 0.74, 2)
    items = [("Rent or mortgage", 0.27), ("Car payment", 0.07), ("Car insurance", 0.025), ("Groceries", 0.11), ("Utilities", 0.045),
             ("Phone and internet", 0.03), ("Student loan", 0.05), ("Childcare", 0.08), ("Eating out", 0.04), ("Streaming and subscriptions", 0.012),
             ("Gym", 0.008), ("Savings transfer", 0.06), ("Credit card payment", 0.05)]
    items = r.sample(items, r.randint(9, len(items)))
    pre = [["%s household budget %d" % (person.split()[-1], ctx.today.year)], []]
    first = len(pre) + 2
    rows = [["Take-home pay", net, net, None]]
    if r.random() < 0.5:
        rows.append(["Partner take-home pay", round(net * r.uniform(0.5, 1.2), 2), None, None])
        rows[-1][2] = rows[-1][1]
    n_inc = len(rows)
    rows.append([Bold("Total income"), Formula("SUM(B%d:B%d)" % (first, first + n_inc - 1), round(sum(x[1] for x in rows), 2), "money", True),
                 Formula("SUM(C%d:C%d)" % (first, first + n_inc - 1), round(sum(x[2] for x in rows), 2), "money", True), None])
    rows.append([])
    start = first + len(rows)
    spend = []
    for name, share in items:
        plan = round(net * share * r.uniform(0.8, 1.2), 0)
        actual = round(plan * r.uniform(0.85, 1.25), 2)
        rr = first + len(rows)
        spend.append((plan, actual))
        rows.append([name, plan, actual, Formula("B%d-C%d" % (rr, rr), round(plan - actual, 2), "money")])
    end = first + len(rows) - 1
    rows.append([Bold("Total spending"), Formula("SUM(B%d:B%d)" % (start, end), round(sum(p for p, _ in spend), 2), "money", True),
                 Formula("SUM(C%d:C%d)" % (start, end), round(sum(a for _, a in spend), 2), "money", True), None])
    return [{"name": "Budget", "columns": ["Item", "Plan", "Actual", "Left over"], "rows": rows, "formats": [None, "money", "money", "money"],
             "preamble": pre, "autofilter": False, "widths": [30, 14, 14, 14]}]


RESUME_KINDS = {
    "Finance": (["Process accounts payable and employee expense reports for a multi-location organization",
                 "Prepare monthly bank and credit card reconciliations and supporting schedules for the close",
                 "Assembled audit support for the external auditors, with no adjustments in my area",
                 "Cut the time to produce the twice-monthly payment run by documenting and simplifying the steps"],
                ["B.S., Accounting", "B.S., Finance", "A.A.S., Accounting"], "Microsoft Excel (pivot tables, lookups), accounts payable, reconciliations, month-end close"),
    "Information Technology": (["Support about {staff} staff across several locations, in person and remotely",
                                "Administer Windows servers, Active Directory, file shares and backups",
                                "Rolled out new laptops to the whole company over one summer",
                                "Wrote the how-to guides staff use for remote access and password resets"],
                               ["B.S., Information Technology", "A.A.S., Network Administration", "B.S., Computer Information Systems"],
                               "Windows Server, Active Directory, PowerShell, networking, help desk"),
    None: (["Handle day-to-day {dept} work for a multi-location organization",
            "Trusted to cover for the supervisor during absences",
            "Trained {k} new colleagues and wrote the checklist they still use",
            "Helped the team prepare for the most recent {reg} review, with no major findings in our area"],
           ["B.S., Business Administration", "A.A.S., Office Administration", "B.A., Communications", "A.A., General Studies"],
           "Microsoft Office, scheduling, record keeping, {reg} requirements, training new staff"),
}


def resume_blocks(ctx, r, name, title, dept, city, state, phone, years_here, employer=None, today=None):
    employer = employer or ctx.name
    mail = "%s@%s" % (slug(name), r.choice(pools.CUSTOMER_MAIL_DOMAINS))
    y = (today or ctx.today).year
    bullets, degrees, skills = RESUME_KINDS.get(dept) or RESUME_KINDS[None]
    fm = dict(staff=len(ctx.emps), dept=lower_first(dept), k=r.randint(2, 6), reg=ctx.regs[0])
    prev = [(ctx.business(r), r.randint(2, 5)), (ctx.business(r), r.randint(1, 4))]
    start_here = y - max(1, years_here)
    junior = re.sub(r"^(Senior|Lead|Chief|Director of|Manager,?|VP,?) ?", "", title) or title
    blocks = [P(name, size=20, align="center"), P("%s, %s  |  %s  |  %s" % (city, state, phone, mail), align="center", size=9), RULE(),
              H("Summary", 2),
              P("%s with %d years of experience. Known for accuracy, steady judgment and getting along with almost "
                "anyone. Looking for a role with more responsibility and room to grow." % (title, years_here + sum(n for _, n in prev))),
              H("Experience", 2),
              P([B("%s, %s" % (title, employer)), "   %d to present" % start_here]),
              BUL([x.format(**fm) for x in bullets])]
    yy = start_here
    for i, (biz, n) in enumerate(prev):
        blocks += [P([B("%s, %s" % (junior if i == 0 else r.choice(["Office Assistant", "Customer Service Representative", "Administrative Assistant",
                                                                     "Front Desk Associate"]), biz)), "   %d to %d" % (yy - n, yy)]),
                   BUL(r.sample(["Handled a high volume of work accurately and on time", "First point of contact for customers by phone and email",
                                 "Reconciled daily reports and resolved discrepancies", "Kept records in line with company policy",
                                 "Covered for the supervisor during absences", "Recognized twice for attendance and reliability"], 2))]
        yy -= n
    degree = r.choice(degrees)
    school = r.choice([x for x in SCHOOLS if ("College" in x) == degree.startswith("A.")])
    blocks += [H("Education", 2), P("%s, %s, %d" % (school, degree, yy - r.randint(0, 2))),
               H("Skills", 2), P(skills.format(**fm))]
    return blocks


# ============================================================================ Public share
def build_public(ctx, out, sec):
    w = Writer(ctx, out, "Public")
    r = ctx.rng("public")
    hr, gen, ben, rec = _hr_people(ctx)
    lead, admin, hd, net = _it_people(ctx)
    year = ctx.today.year
    hd_date = workday(dt.date(year - 1, 12, 15))
    w.pdf("Employee Handbook %d.pdf" % year, "Employee Handbook", handbook_blocks(ctx, year), asof(ctx, hr, hd_date, "Human Resources"), hd_date,
          show_title=False)
    for y in range(year - 3, year + 2):
        issued = workday(dt.date(y - 1, 11, 6 + (y % 5)))
        if issued > ctx.today:
            continue
        rows = [[name, d.strftime("%A"), long_date(d)] for name, d in holidays(y)]
        w.pdf("Holiday Calendars/%d Holiday Calendar.pdf" % y, "%d Holiday Calendar" % y,
              [P("%s offices are closed on the following days in %d. Locations that serve %s on holidays will post their own "
                 "schedules." % (ctx.name, y, ctx.cust_p)),
               TABLE(["Holiday", "Day", "Date observed"], rows, widths=[3.2, 1.6, 2.4]),
               P("Full-time employees receive holiday pay for each day above. Part-time employees receive holiday pay in "
                 "proportion to their scheduled hours. Questions go to Human Resources.")],
              ctx.author("Human Resources", issued), issued)
    # phone list
    prow = [[e["last"], e["first"], e["title"], e["department"], e.get("office", ""), ctx.ext(e)[1:], e["phone"], e["email"]]
            for e in sorted(ctx.emps, key=lambda x: (x["last"], x["first"]))]
    pd = days_ago(ctx, r, 8, 40)
    w.xlsx("Phone List.xlsx", [sheet("Phone List", ["Last name", "First name", "Title", "Department", "Location", "Ext.", "Direct line", "Email"],
                                     prow, [None, None, None, None, None, "text", None, None],
                                     pre=preamble(ctx, "Staff phone list", "Main line %s. Help desk %s. Updated %s." %
                                                  (ctx.hq.get("phone", ""), ctx.ext(hd), us_date(pd)))),
                               sheet("Locations", ["Location", "Street", "City", "Phone"],
                                     [["Headquarters", ctx.hq["street"], ctx.hq["city"], ctx.hq.get("phone", "")]] +
                                     [[o["name"], o.get("street", ""), o["city"], o.get("phone", "")] for o in ctx.c["offices"]])],
           hd, pd)
    od = days_ago(ctx, r, 20, 90)
    w.pdf("Organization Chart.pdf", "%s organization chart" % ctx.name, org_chart_blocks(ctx), gen, od)
    # templates
    td = days_ago(ctx, r, 500, 1100)
    ta = ctx.author("Executive", td)
    w.docx("Templates/Letterhead.docx", "Letterhead", docx_letterhead(ctx) + [P("[Date]"), P("[Recipient name]\n[Street]\n[City, State ZIP]"),
                                                                             P("Dear [Name],"), P("[Start typing here.]"), P("Sincerely,"),
                                                                             P("[Your name]\n[Your title]")], ta, td, show_title=False)
    w.docx("Templates/Memo Template.docx", "Memo", [P("MEMORANDUM", size=18, color=ctx.color.lstrip("#")),
                                                    KV([("To", "[Name]"), ("From", "[Name]"), ("Date", "[Date]"), ("Re", "[Subject]")]), RULE(),
                                                    P("[Start typing here. Keep it to one page if you can.]")], ta, td, show_title=False)
    w.docx("Templates/Fax Cover Sheet.docx", "Fax cover sheet", docx_letterhead(ctx) + [
        P("FAX", size=22), KV([("To", ""), ("Fax number", ""), ("From", ""), ("Phone", ""), ("Date", ""), ("Pages, including this one", "")], label_width=2.2),
        RULE(), P("Comments:"), SPACER(120),
        P("CONFIDENTIALITY NOTICE: This fax is intended only for the person named above and may contain information that is "
          "privileged or protected under %s. If you received it in error, please call the sender and destroy all copies." % ctx.regs[0], size=8)],
        ta, td, show_title=False)
    w.docx("Templates/Meeting Agenda Template.docx", "Meeting agenda", [KV([("Meeting", ""), ("Date and time", ""), ("Location", ""), ("Called by", "")]),
                                                                        TABLE(["Time", "Topic", "Lead"], [["", "", ""]] * 6, widths=[1, 5, 2]),
                                                                        H("Decisions", 3), P(""), H("Actions", 3),
                                                                        TABLE(["Action", "Owner", "Due"], [["", "", ""]] * 4, widths=[5, 2, 1.2])],
           ta, td + dt.timedelta(days=30))
    pre = [[ctx.legal], ["Expense report"], [], ["Employee", None, "Department", None], ["Period", None, "Approved by", None], []]
    f = len(pre) + 2
    erows = [[None, None, None, None, None, Formula("SUM(D%d:E%d)" % (f + i, f + i), 0, "money")] for i in range(12)]
    erows.append(total_row("Total", 6, f, f + 11, {3, 4, 5}, [[0] * 6], "money"))
    w.xlsx("Templates/Expense Report Template.xlsx",
           [{"name": "Expense Report", "columns": ["Date", "Description", "Business purpose", "Amount", "Mileage amount", "Line total"],
             "rows": erows, "formats": ["date", None, None, "money", "money", "money"], "preamble": pre, "autofilter": False,
             "widths": [12, 34, 34, 14, 16, 14]}], role(ctx, "Finance", "Payable|Accountant"), td + dt.timedelta(days=90))
    # forms
    fd = days_ago(ctx, r, 300, 900)
    w.docx("Forms/PTO Request Form.docx", "Paid time off request",
           [KV([("Employee", ""), ("Department", ""), ("Supervisor", ""), ("Dates requested", ""), ("Total hours", ""), ("Type", "Vacation / Sick / Personal / Other")], label_width=1.6),
            P("Submit at least two weeks ahead for planned time off. Your supervisor will reply within three working days."),
            SIG([{"name": "", "title": "Employee", "date": ""}, {"name": "", "title": "Supervisor", "date": ""}])], gen, fd)
    w.pdf("Forms/Direct Deposit Authorization.pdf", "Direct deposit authorization",
          [P("Complete this form and return it in person to Human Resources with a voided check. For your protection we do not "
             "accept this form by email, and Payroll will call you to confirm any change before it takes effect."),
           KV([("Employee name", "____________________________"), ("Employee ID", "____________"), ("Bank name", "____________________________"),
               ("Routing number", "____________________"), ("Account number", "____________________"), ("Account type", "Checking  /  Savings"),
               ("Amount", "Entire net pay  /  $________ per pay period")], label_width=1.8),
           P("I authorize %s to deposit my pay to the account above and to correct any deposit made in error." % ctx.legal),
           SIG([{"name": "", "title": "Employee", "date": ""}])], gen, fd, letterhead="plain")
    w.xlsx("Forms/Mileage Reimbursement Form.xlsx",
           [{"name": "Mileage", "columns": ["Date", "From", "To", "Purpose", "Miles", "Rate", "Amount"],
             "rows": [[None, None, None, None, None, Cell(0.70, "num2"), Formula("E%d*F%d" % (i, i), 0, "money")] for i in range(5, 17)],
             "formats": ["date", None, None, None, "num1", "num2", "money"], "preamble": [[ctx.legal], ["Mileage reimbursement"], []],
             "autofilter": False}], role(ctx, "Finance", "Payable|Accountant"), fd + dt.timedelta(days=45))
    w.docx("Forms/Incident Report Form.docx", "Incident report",
           [P("Use this form for injuries, near misses, property damage and security or privacy incidents. Send it to your supervisor "
              "the same day. For anything involving %s information also email %s." % (ctx.cust_s, ctx.c["emails"].get("privacy", hr["email"]))),
            KV([("Date and time", ""), ("Location", ""), ("Reported by", ""), ("People involved", ""), ("Witnesses", "")], label_width=1.6),
            H("What happened", 3), SPACER(90), H("Immediate action taken", 3), SPACER(60),
            SIG([{"name": "", "title": "Reported by", "date": ""}, {"name": "", "title": "Supervisor", "date": ""}])], gen, fd + dt.timedelta(days=12))
    w.docx("Forms/IT Access Request Form.docx", "IT access request",
           [P("Managers: complete one form per person. Email it to %s. Allow two working days." % ctx.c["emails"].get("helpdesk", hd["email"])),
            KV([("Employee", ""), ("Department", ""), ("Request", "New starter / Change / Leaver"), ("Effective date", ""),
                ("Department share", ""), ("%s role" % ctx.lob, ""), ("Remote access (VPN)", "Yes / No"), ("Staff portal account", "Yes / No"),
                ("Other", "")], label_width=2),
            SIG([{"name": "", "title": "Requesting manager", "date": ""}])], hd, fd + dt.timedelta(days=30))
    # break room menus
    mains = ["Chicken noodle soup and half sandwich", "Baked ziti with garlic bread", "Taco bar", "Grilled chicken Caesar salad",
             "Chili and cornbread", "Turkey club with chips", "Vegetable stir fry over rice", "Pulled pork sandwich and slaw",
             "Tomato soup and grilled cheese", "Pasta primavera", "Burger bar", "Baked potato bar", "Chicken tikka with rice",
             "Fish tacos", "Meatloaf with mashed potatoes"]
    monday = ctx.today - dt.timedelta(days=ctx.today.weekday())
    for k in range(4):
        wk = monday - dt.timedelta(days=7 * k)
        rr = ctx.rng("menu/%s" % wk.isoformat())
        picks = rr.sample(mains, 5)
        w.docx("Break Room/Cafe Menu - Week of %s.docx" % wk.strftime("%m-%d-%Y"), "Cafe menu, week of %s" % long_date(wk),
               [P("Lunch is served 11:30 to 1:30 in the %s break room. $%d for the daily special, card only." % (ctx.hq["city"], rr.choice([6, 7, 8])), style="Subtitle"),
                TABLE(["Day", "Special", "Vegetarian option"],
                      [[(wk + dt.timedelta(days=i)).strftime("%A"), picks[i], rr.choice(["Garden salad bar", "Veggie wrap", "Black bean soup", "Hummus plate", "Caprese sandwich"])]
                       for i in range(5)], widths=[1.4, 4, 2.6]),
                P("Allergen information is posted at the counter. Coffee is free. Please bus your own table.")],
               gen, wk - dt.timedelta(days=3))
    # how-to guides
    kd = days_ago(ctx, r, 100, 500)
    w.docx("IT How-To/How to connect from home (VPN).docx", "Working from home: connecting to the office",
           [NUM(["Use your company laptop. Personal computers cannot connect.",
                 "Connect to your home Wi-Fi. The VPN connects on its own within a minute. Look for the small lock on the network icon.",
                 "Your S: and P: drives and %s will work as they do in the office, a little slower." % ctx.lob,
                 "If the drives do not appear, restart the laptop while connected to Wi-Fi.",
                 "Still stuck? Call the help desk on %s or email %s." % (ctx.ext(hd), ctx.c["emails"].get("helpdesk", hd["email"]))]),
            P("Do not use public Wi-Fi in cafes or airports for %s work without the VPN connected." % ctx.cust_s)], hd, kd)
    w.docx("IT How-To/How to reset your password.docx", "How to reset your password",
           [P("Passwords expire every 90 days. Windows reminds you for two weeks beforehand."),
            NUM(["Press Ctrl, Alt and Delete together and choose \"Change a password\".",
                 "Type your current password, then the new one twice.", "Use at least 12 characters. A short sentence is easier to remember than a jumble.",
                 "Your new password also applies to email, the VPN and the staff portal."]),
            P("Forgotten it or locked out? Call the help desk on %s. They will give you a temporary password over the phone, and Windows "
              "will ask you to change it the first time you sign in. The help desk will never ask you for your password." % ctx.ext(hd))], hd, kd + dt.timedelta(days=20))
    w.docx("IT How-To/Setting up email on your phone.docx", "Setting up company email on your phone",
           [NUM(["Install the Outlook app from your phone's app store.", "Open it and enter your work email address.",
                 "Enter your Windows password when asked.", "Accept the prompt to set a screen lock PIN if your phone does not already have one."]),
            P("If your phone is lost or stolen, tell the help desk straight away so that company email can be removed from it.")], hd, kd + dt.timedelta(days=41))
    # newsletters
    notes_ceo = ["Thank you for everything you did this month. I hear about it from %s every week, and I do not say it often enough." % ctx.cust_p,
                 "I spent two days this month visiting our locations. The pride people take in their work is obvious, and so is how stretched some teams are. We are hiring.",
                 "A reminder that my door is open, literally on most Friday afternoons. Come and tell me what is getting in your way.",
                 "We set ambitious goals this year and we are on track for most of them. The details will be at the next town hall.",
                 "Change is tiring. The %s upgrade asks a lot of everyone, and I am grateful for your patience." % ctx.lob,
                 "As the year winds down, please take the time off you have earned. The work will be here when you get back."]
    news = ctx.p.get("news") or []
    editor = role(ctx, ctx.fin.marketing_dept, "Coordinator|Specialist|Communications|Associate") if ctx.fin.marketing_dept else gen
    seasonal = {1: ["W-2 forms will be mailed by the end of the month. Check that your address is right."],
                3: ["Annual reviews are under way. Self-assessments are due to your manager by mid-month."],
                5: ["Summer hours do not apply to locations that serve %s. Ask your supervisor about schedule swaps." % ctx.cust_p],
                9: ["Flu shots are free for employees starting this month. Sign up at the front desk."],
                10: ["Benefits open enrollment runs for two weeks in November. Look for the guide from Human Resources.",
                     "Flu shots are free for employees. Sign up at the front desk."],
                11: ["Open enrollment is this month. If you have a flexible spending account, nothing carries over automatically."],
                12: ["The %d holiday calendar is posted on the Public drive. Use-it-or-lose-it PTO must be taken by December 31." % (ctx.today.year + 1)]}
    for k in range(6):
        idx = ctx.today.year * 12 + ctx.today.month - 1 - k
        y, m = idx // 12, idx % 12 + 1
        issue = workday(dt.date(y, m, 3), forward=True)
        if issue > ctx.today:
            continue
        rr = ctx.rng("newsletter/%d-%02d" % (y, m))
        blocks = [P("%s  |  %s %d" % (ctx.intranet, MONTHS[m - 1], y), style="Subtitle"),
                  H("From %s" % ctx.ceo["first"], 2), P(notes_ceo[(k * 5 + m) % len(notes_ceo)])]
        for item in news:
            told = ctx.today - dt.timedelta(days=int(item.get("days_ago", 0)))
            if add_months(dt.date(told.year, told.month, 1), 1) == dt.date(y, m, 1) or (k == 0 and told >= dt.date(y, m, 1) and told <= issue):
                blocks += [H(item["title"], 2), P(item.get("summary", ""))] + [P(x) for x in (item.get("body") or [])[:1]]
        py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
        joined = [e for e in ctx.emps if e["hired"][:7] == "%d-%02d" % (py, pm)]
        if joined:
            blocks += [H("Welcome", 2), BUL(["%s, %s, %s" % (e["name"], e["title"], e["department"]) for e in joined[:8]])]
        ann = [(y - int(e["hired"][:4]), e) for e in ctx.emps if int(e["hired"][5:7]) == m and y - int(e["hired"][:4]) >= 1]
        if ann:
            blocks += [H("Work anniversaries", 2),
                       BUL(["%s, %s: %d year%s" % (e["name"], e["department"], n, "" if n == 1 else "s") for n, e in sorted(ann, key=lambda t: -t[0])[:12]])]
        bdays = sorted((int(e["dob"][8:10]), e["name"]) for e in ctx.emps if int(e["dob"][5:7]) == m)
        if bdays:
            blocks += [H("Birthdays this month", 2), P(", ".join("%s (%s %d)" % (n, MON[m - 1], d) for d, n in bdays[:14]))]
        blocks += [H("Reminders", 2),
                   BUL(seasonal.get(m, []) + rr.sample([
                       "Timesheets are due by noon on the last working day of each pay period.",
                       "Annual %s training is due on your hire anniversary. It takes about 25 minutes." % ctx.regs[0],
                       "Please lock your screen when you leave your desk, even for a minute.",
                       "The referral bonus is $1,000 for most positions. See the open positions on %s." % ctx.intranet,
                       "If an email asks for your password, it is not from IT. Forward it to the help desk.",
                       "Moved house? Update your address with Human Resources so your tax forms find you."], 2)),
                   P("Send news and photos for next month to %s." % asof(ctx, editor, issue)["email"], size=9)]
        w.pdf("Newsletters/%d/%s %d Newsletter.pdf" % (y, MONTHS[m - 1], y), "%s staff newsletter" % ctx.name, blocks, asof(ctx, editor, issue), issue)
    # announcements and odds and ends
    ad = days_ago(ctx, r, 30, 70)
    w.docx("Announcements/Parking Lot Resurfacing.docx", "Parking lot resurfacing",
           [P("The main lot at %s will be closed from 6:00 p.m. Friday to 6:00 a.m. Monday for resurfacing. Please move your vehicle "
              "by 6:00 on Friday evening. Vehicles left in the lot will be towed at the owner's expense. Weekend staff should use the "
              "side street and the rear entrance." % ctx.hq["street"]),
            P("Thank you for your patience. Questions to %s." % ctx.head(next((n for n in ctx.dept_names if re.search("Facilit|Operations|Plant|Property", n)), "Executive"))["name"])],
           gen, ad)
    w.text("Announcements/Office closure - weather policy.txt", "\n".join([
        "WEATHER CLOSURES", "",
        "If an office is closing or opening late because of weather, a message will be on the main line (%s)" % ctx.hq.get("phone", ""),
        "by 6:00 a.m. and on %s. Please do not call the help desk to ask." % ctx.intranet, "",
        "Staff who can work from home should do so. Locations that serve %s follow their own on-call plan." % ctx.cust_p, "",
        "%s" % ctx.hr_head["name"], "%s" % ctx.hr_head["title"], ""]), days_ago(ctx, r, 300, 700))
    event = "Holiday Potluck" if ctx.today.month in (11, 12, 1) else "Summer Cookout" if 5 <= ctx.today.month <= 9 else "Staff Potluck"
    prow = [[e["name"], e["department"], r.choice(["Main dish", "Side", "Dessert", "Drinks", "Paper goods", "Salad"])]
            for e in r.sample(ctx.emps, min(len(ctx.emps), 22))]
    w.xlsx("Social/%s Sign-Up.xlsx" % event, [sheet("Sign-up", ["Name", "Department", "Bringing"], prow,
                                                    pre=[["%s sign-up" % event], ["Add your name. We need more main dishes."], []])],
           gen, days_ago(ctx, r, 8, 25))
    sd = days_ago(ctx, r, 200, 600)
    w.pdf("Safety/Emergency Action Plan.pdf", "Emergency action plan",
          [P("This plan applies to every %s location. Each location posts its own evacuation map by the exits." % ctx.name),
           H("Fire", 2), NUM(["Pull the nearest alarm and call 911.", "Leave by the nearest exit. Do not use the elevator.",
                              "Go to the assembly point marked on the evacuation map and stay there until you are counted.",
                              "Do not go back in until the fire department says it is safe."]),
           H("Severe weather", 2), P("Move to an interior room on the lowest floor, away from windows. Supervisors bring the visitor log."),
           H("Medical emergency", 2), P("Call 911, then the front desk. AED units are at each reception desk."),
           H("Threatening person", 2), P("Leave if you can. If you cannot, lock or barricade the door, silence your phone and call 911."),
           H("Emergency contacts", 2),
           TABLE(["Role", "Name", "Phone"], [["Emergency coordinator", ctx.coo["name"], ctx.coo["mobile"]], ["Human Resources", ctx.hr_head["name"], ctx.hr_head["phone"]],
                                             ["IT (systems down)", lead["name"], lead["mobile"]], ["Main line", "", ctx.hq.get("phone", "")]], widths=[2.6, 2.6, 2])],
          ctx.coo, sd)
    # the benefits guide is also dropped here for everyone
    hr_share = ctx.dept_share.get("Human Resources", "HR")
    guides = sorted(p for p in out.when if p.startswith(hr_share + "/Benefits/") and p.endswith("Benefits Guide.pdf"))
    if guides:
        out.copy(guides[-1], "Public/Benefits/" + guides[-1].rsplit("/", 1)[-1], out.when[guides[-1]] + dt.timedelta(days=1, hours=2))


# ============================================================================ Backups share
def _config_exports(ctx):
    """Exported configuration text files as [(name, text)], plus the (invented) SNMP community string in them."""
    r = ctx.rng("backups/config")
    sub = ctx.co["network"]["subnets"]
    dns = ctx.ad["dns_domain"]
    md5ish = lambda: "$1$%s$%s" % ("".join(r.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(4)),  # noqa: E731
                                   "".join(r.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789./") for _ in range(22)))
    mask = lambda cidr: (cidr.split("/")[0], "255.255.255.0")  # noqa: E731
    community = "bw" + "".join(r.choice("abcdefghjkmnpqrstuvwxyz") for _ in range(6))
    fw = ["! fw01 running configuration", "! exported %s by %s" % (us_date(ctx.today - dt.timedelta(days=r.randint(60, 200))), ctx.sysadmin["sam"]),
          "hostname fw01", "domain-name %s" % dns, "enable password %s encrypted" % md5ish(), "!"]
    for k, cidr in sub.items():
        fw += ["object network NET-%s" % k.upper(), " subnet %s %s" % mask(cidr)]
    for n, h in sorted(ctx.hosts.items()):
        if not n.startswith("ws"):
            fw += ["object network HOST-%s" % n.upper(), " host %s" % h["ip"]]
    fw.append("!")
    portal = ctx.co.get("portal", {})
    if "edge01" in ctx.hosts:
        fw += ["access-list OUTSIDE_IN extended permit tcp any object HOST-EDGE01 eq https", "access-list OUTSIDE_IN extended permit tcp any object HOST-EDGE01 eq www"]
    if "mail01" in ctx.hosts:
        fw += ["access-list OUTSIDE_IN extended permit tcp any object HOST-MAIL01 eq smtp", "access-list OUTSIDE_IN extended permit tcp any object HOST-MAIL01 eq 587",
               "access-list OUTSIDE_IN extended permit tcp any object HOST-MAIL01 eq 993"]
    if "web01" in ctx.hosts and "app01" in ctx.hosts and portal.get("db"):
        fw += ["access-list DMZ_IN extended permit tcp object HOST-WEB01 object HOST-APP01 eq %s" % portal["db"]["port"],
               "access-list DMZ_IN extended permit tcp object HOST-WEB01 object HOST-APP01 eq 8000",
               "access-list DMZ_IN extended permit tcp object HOST-WEB01 object HOST-APP01 eq 6379"]
    if "web01" in ctx.hosts and "dc01" in ctx.hosts:
        fw.append("access-list DMZ_IN extended permit tcp object HOST-WEB01 object HOST-DC01 eq ldap")
    if "dmz" in sub and "servers" in sub:
        fw.append("access-list DMZ_IN extended permit tcp object NET-DMZ object NET-SERVERS eq ssh")
    if "workstations" in sub and "servers" in sub:
        fw += ["! temporary rule from the migration, review", "access-list INSIDE_IN extended permit ip object NET-WORKSTATIONS object NET-SERVERS"]
    fw += ["access-list INSIDE_IN extended permit ip any any", "!", "logging enable", "logging trap informational",
           "snmp-server community %s RO" % community, "ssh 192.168.10.0 255.255.255.0 mgmt",
           "ssh timeout 30", "!", "end", ""]
    sw = ["! sw-core-01 running-config", "version 15.2", "hostname sw-core-01", "enable secret 5 %s" % md5ish(),
          "username admin privilege 15 secret 5 %s" % md5ish(), "!"]
    for i, (k, cidr) in enumerate(sub.items()):
        vid = 10 * (i + 1)
        sw += ["vlan %d" % vid, " name %s" % k.upper(), "interface Vlan%d" % vid, " ip address %s.2 255.255.255.0" % cidr.rsplit(".", 1)[0], "!"]
    sw += ["interface range GigabitEthernet1/0/1-24", " switchport mode access", " spanning-tree portfast", "!",
           "interface GigabitEthernet1/0/48", " description uplink to fw01", " switchport mode trunk", "!",
           "line vty 0 4", " transport input ssh", " login local", "!", "end", ""]
    zone = ["; zone export: %s" % dns, "; server: dc01", "$ORIGIN %s." % dns, "@  3600 IN SOA dc01.%s. hostmaster.%s. (  %s01 900 600 86400 3600 )" %
            (dns, dns, ctx.today.strftime("%Y%m%d")), "@  3600 IN NS  dc01.%s." % dns]
    for n, h in sorted(ctx.hosts.items()):
        zone.append("%-10s 1200 IN A     %s" % (n, h["ip"]))
    for alias, target in (("intranet", "iis01"), ("pki", "ca01"), ("git", "dev01"), ("jenkins", "dev01"), ("webmail", "mail01"),
                          ("smtp", "mail01"), ("db", "app01"), ("api", "app01")):
        if target in ctx.hosts:
            zone.append("%-10s 3600 IN CNAME %s.%s." % (alias, target, dns))
    zone.append("")
    wk = sub.get("workstations", "10.0.0.0/24").rsplit(".", 1)[0]
    dhcp = ["DHCP scopes exported from dc01", "", "Scope %s.0  Workstations" % wk, "  Range        %s.100 - %s.199" % (wk, wk),
            "  Router       %s.1" % wk, "  DNS servers  %s" % ctx.hosts.get("dc01", {}).get("ip", ""), "  DNS suffix   %s" % dns, "  Lease        8 days", "",
            "Reservations"]
    for n, h in sorted(ctx.hosts.items()):
        if n.startswith("ws"):
            dhcp.append("  %s  %s  %s" % (h["ip"], "-".join("%02X" % r.randint(0, 255) for _ in range(6)), n))
    dhcp.append("")
    gpo = ["Group Policy summary for %s" % dns, "Generated %s" % us_date(ctx.today - dt.timedelta(days=r.randint(40, 180))), "",
           "Default Domain Policy", "  Minimum password length          8", "  Password complexity              Enabled", "  Maximum password age             90 days",
           "  Password history                 5", "  Account lockout threshold        10 invalid attempts", "  Lockout duration                 15 minutes", "",
           "Staff Drive Maps (linked to Staff)", "  S:  \\\\fs01\\<department share>   by department group", "  P:  \\\\fs01\\Public", "",
           "Workstation Baseline (linked to Workstations)", "  Screen lock after                15 minutes", "  Windows Update                   Automatic, install at 03:00",
           "  Local Administrators             Domain Admins, Help Desk, local IT account", "",
           "Server Baseline (linked to Servers)", "  Windows Update                   Download only, do not install", "  Remote Desktop                   Enabled for Server Admins", ""]
    shares = ["Shares on fs01", "", "%-16s %-28s %s" % ("Share", "Path", "Description")]
    for d in ctx.depts:
        shares.append("%-16s %-28s %s department" % (d["share"], "C:\\Shares\\%s" % d["share"], d["name"]))
    shares += ["%-16s %-28s %s" % ("Public", "C:\\Shares\\Public", "Company-wide documents, templates and forms"),
               "%-16s %-28s %s" % ("Scans", "C:\\Shares\\Scans", "Copier scan-to-folder drop"),
               "%-16s %-28s %s" % ("Backups$", "C:\\Shares\\Backups", "Nightly backup staging (hidden)"), ""]
    return [("fw01-running-config.txt", "\n".join(fw)), ("sw-core-01-running-config.txt", "\n".join(sw)),
            ("dns-zone-%s.txt" % dns, "\n".join(zone)), ("dhcp-scopes.txt", "\n".join(dhcp)), ("gpo-summary.txt", "\n".join(gpo)),
            ("fs01-shares.txt", "\n".join(shares))], community


def _leaver_profile(ctx, f):
    """The Documents and Desktop folders of the accountant who was let go (the HR share has the letter), as
    (name, bytes, datetime) entries plus the time IT zipped them."""
    r = ctx.rng("leaver/" + f["sam"])
    left = dt.date.fromisoformat(f["left"])
    mem = Out(None)
    w = Writer(ctx, mem, "")
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    boss = asof(ctx, ctl if ctl["name"] != f["name"] else cfo, left - dt.timedelta(days=90), "Finance")
    person = {"name": f["name"], "title": f["title"], "department": f["department"], "email": f["email"], "phone": ctx.hq.get("phone", "")}
    # working files
    vrows = []
    for v in ctx.vendors[:14]:
        status = r.choice(["Agrees", "Agrees", "Agrees", "Statement requested", "Difference under review", "Not started"])
        diff = round(r.uniform(40, 2600), 2) if status == "Difference under review" else 0
        vrows.append([v["name"], workday(left - dt.timedelta(days=r.randint(20, 75))) if status != "Not started" else None, status, diff,
                      {"Difference under review": r.choice(["Credit memo not on our side", "Invoice paid twice, asked for a refund",
                                                           "They show an invoice we never received"])}.get(status, "")])
    w.xlsx("Documents/Vendor statement recs - working list.xlsx",
           [sheet("Recs", ["Vendor", "Statement date", "Status", "Difference", "Note"], vrows, [None, "date", None, "money", None],
                  pre=[["Vendor statement reconciliations"], ["My working list. Not the official one."], []])], person, left - dt.timedelta(days=6))
    w.docx("Documents/Month end - my notes.docx", "Month end: my notes",
           [P("Written for myself so I stop forgetting steps.", style="Subtitle"),
            NUM(["Download the bank activity from %s on working day 1. Save it under Month End on the %s share." % (ctx.bank["name"], f["share"]),
                 "Tick the cleared checks against the payment runs from the 10th and the 25th. Anything older than 90 days goes on the stale list.",
                 "Deposits in transit: the last two days of the month almost never clear in time. Check the lockbox report before chasing anyone.",
                 "The rec has to agree to the general ledger to the penny. If it is off by a round number it is usually a transfer between our own accounts.",
                 "Purchasing card: statements arrive around the 5th. Chase the receipts early or the close slips.",
                 "Send the finished rec to %s for review by working day 5. Put your initials and the date on the tab." % boss["first"]]),
            P("Never change a vendor's bank details from an email. Call the number already on file. We were nearly caught once.")],
           person, left - dt.timedelta(days=r.randint(60, 140)))
    # the improvement plan, from the other side
    w.docx("Documents/Personal/Improvement plan - my notes.docx", "Notes for my check-in",
           [P("For the meeting with %s and %s." % (boss["first"], ctx.hr_head["first"]), style="Subtitle"),
            H("What the plan says", 3),
            BUL(["Reconciliations finished by working day 5, three months running.", "No more than two review comments on each one.",
                 "Vendor statement recs caught up by the end of the quarter."]),
            H("Where I think I am", 3),
            BUL(["Two of the last three recs were on time. The late one was the month the bank file changed format, which was not in my control.",
                 "Review comments are down. Most of the remaining ones are about formatting.",
                 "Statement recs: %d of %d done. I can finish if I am not also covering the front desk phones." %
                 (sum(1 for x in vrows if x[2] == "Agrees"), len(vrows))]),
            H("What I want to ask", 3),
            BUL(["Can the deadline move while we are a person short?", "Who is supposed to train me on the new close checklist?",
                 "Is this plan really about the work, or has the decision already been made?"])],
           person, left - dt.timedelta(days=r.randint(9, 20)))
    w.xlsx("Documents/Personal/Household budget %d.xlsx" % left.year, household_budget_sheets(ctx, r, f["name"], f["salary"]), person,
           left - dt.timedelta(days=r.randint(40, 200)))
    a = f["home_address"]
    phone = ctx.phone(r)
    resume_date = left - dt.timedelta(days=r.randint(12, 50))
    w.docx("Documents/Personal/Resume %s %d.docx" % (f["last"], left.year), "Resume",
           resume_blocks(ctx, r, f["name"], f["title"], f["department"], a["city"], a["state"], phone,
                         max(1, left.year - int(f["hired"][:4])), today=left), person, resume_date, show_title=False,
           header_text="", footer_text="")
    target = ctx.business(r)
    w.docx("Documents/Personal/Cover letter - %s.docx" % safe_name(target), "Cover letter", letter(
        resume_date + dt.timedelta(days=3), ["Hiring Manager", target], "Dear Hiring Manager,",
        ["I am writing to apply for the Senior Accountant position you have advertised. I have %d years of accounting experience, most "
         "recently as %s at %s, where I am responsible for reconciliations, accounts payable and much of the monthly close." %
         (max(3, left.year - int(f["hired"][:4]) + r.randint(3, 8)), f["title"], ctx.name),
         "I am looking for a larger team and a clearer path to a senior role. I am careful, I meet deadlines and I am comfortable "
         "being the person who asks the awkward question about an invoice.",
         "I would welcome the chance to talk. I can be reached at %s in the evenings." % phone], f["name"], "", signed=False),
        person, resume_date + dt.timedelta(days=3), show_title=False, header_text="", footer_text="")
    w.text("Desktop/notes.txt", "\n".join([
        "check-in w/ %s + %s fri 10am - bring my notes" % (boss["first"], ctx.hr_head["first"]),
        "bank rec due WD5!!", "statement recs - %d left" % sum(1 for x in vrows if x[2] != "Agrees"),
        "call back %s re duplicate payment" % r.choice(ctx.vendors)["name"],
        "dentist tues 4:15", "401k - ask %s about a loan?" % ctx.retirement_vendor, "update resume", ""]), left - dt.timedelta(days=4))
    stamp = dt.datetime(left.year, left.month, left.day, 17, 12, 0) + dt.timedelta(days=1)
    return [(rel, mem.blobs[rel], mem.when[rel]) for rel in sorted(mem.blobs)], stamp


def build_backups(ctx, out, sec, portal_sql_path=None):
    w = Writer(ctx, out, "Backups")
    r = ctx.rng("backups")
    today = ctx.today
    # database dumps
    sql = None
    if portal_sql_path and os.path.exists(str(portal_sql_path)):
        sql = pathlib.Path(str(portal_sql_path)).read_bytes()
    nights = [today - dt.timedelta(days=k) for k in range(7)]
    log = []
    for k in range(7, -1, -1):
        d = today - dt.timedelta(days=k)
        t0 = dt.datetime(d.year, d.month, d.day, 0, 45, r.randint(1, 9))
        secs = r.randint(21, 64)
        log += ["%s pg_dump: starting dump of database \"portal\" on app01" % t0.strftime("%Y-%m-%d %H:%M:%S"),
                "%s pg_dump: finished, %s bytes, compressing" % ((t0 + dt.timedelta(seconds=secs)).strftime("%Y-%m-%d %H:%M:%S"),
                                                                  "{:,}".format(len(sql or b""))),
                "%s copied portal_%s.sql.gz to \\\\fs01\\Backups$\\SQL" % ((t0 + dt.timedelta(seconds=secs + 6)).strftime("%Y-%m-%d %H:%M:%S"), d.strftime("%Y%m%d")),
                "%s pruned dumps older than 7 days" % (t0 + dt.timedelta(seconds=secs + 7)).strftime("%Y-%m-%d %H:%M:%S")]
    if sql is not None:
        for d in nights:
            stamp = dt.datetime(d.year, d.month, d.day, 0, 46, r.randint(10, 50))
            name = "portal_%s.sql" % d.strftime("%Y%m%d")
            w.raw("SQL/%s.gz" % name, of.gzip_bytes(sql, stamp, name), stamp)
        w.raw("SQL/pg_dump.log", ("\n".join(log) + "\n").encode("utf-8"), dt.datetime(today.year, today.month, today.day, 0, 47, 3))
    # nightly mirror logs, counted from what is really on the shares
    shares = sorted(set(ctx.dept_share.values()) | {"Public"})
    listing = {}
    for rel, when in out.when.items():
        listing.setdefault(rel.split("/", 1)[0], []).append((when, out.sizes[rel], rel.rsplit("/", 1)[0]))
    rule = "-" * 79

    def size(n):
        return "%.1f k" % (n / 1024.0) if n < 1024 * 1024 else "%.2f m" % (n / 1048576.0)

    for k in range(14):
        d = today - dt.timedelta(days=k)
        rr = ctx.rng("backups/log/%s" % d.isoformat())
        t = dt.datetime(d.year, d.month, d.day, 1, 30, 2)
        prev = t - dt.timedelta(days=1)
        lines = []
        for sname in shares:
            have = [x for x in listing.get(sname, []) if x[0] <= t]
            new = [x for x in have if x[0] > prev]
            total, copied = len(have), len(new)
            nbytes, cbytes = sum(x[1] for x in have), sum(x[1] for x in new)
            dirs = len({"/".join(x[2].split("/")[:i]) for x in have for i in range(1, x[2].count("/") + 2)}) or 1
            took = 1 + copied // 4 + rr.randint(0, 3)
            end = t + dt.timedelta(seconds=took)
            lines += ["", rule, "   ROBOCOPY     ::     Robust File Copy for Windows", rule, "",
                      "  Started : %s" % t.strftime("%A, %B %d, %Y %I:%M:%S %p").replace(" 0", " "),
                      "   Source : C:\\Shares\\%s\\" % sname, "     Dest : E:\\ShareMirror\\%s\\" % sname, "", "    Files : *.*", "",
                      "Exc Files : ~$*", "            Thumbs.db", "", "  Options : *.* /S /E /DCOPY:DA /COPY:DAT /PURGE /MIR /NP /R:1 /W:1", "",
                      rule, "", rule, "",
                      "               Total    Copied   Skipped  Mismatch    FAILED    Extras",
                      "    Dirs : %9d %9d %9d %9d %9d %9d" % (dirs, 0, dirs, 0, 0, 0),
                      "   Files : %9d %9d %9d %9d %9d %9d" % (total, copied, total - copied, 0, 0, 0),
                      "   Bytes : %9s %9s %9s %9d %9d %9d" % (size(nbytes), size(cbytes), size(nbytes - cbytes), 0, 0, 0),
                      "   Times : %9s %9s %29s %9s" % ("0:00:%02d" % took, "0:00:%02d" % max(0, took - 1), "0:00:00", "0:00:01"),
                      "   Ended : %s" % end.strftime("%A, %B %d, %Y %I:%M:%S %p").replace(" 0", " "), ""]
            t = end + dt.timedelta(seconds=rr.randint(1, 3))
        w.raw("Logs/backup-%s.log" % d.strftime("%Y%m%d"), "\r\n".join(lines).encode("utf-8"), t)
    # configuration exports
    cd = days_ago(ctx, r, 60, 200)
    exports, community = _config_exports(ctx)
    for name, text in exports:
        w.text("Config/%s" % name, text, cd + dt.timedelta(days=ctx.rng("cfg/" + name).randint(0, 20)))
    sec.add("Backups", "Config/fw01-running-config.txt", "SNMP read community of the old office firewall (invented, the device is not on the range)",
            system="fw01 SNMP", password=community, real=False)
    # a leaver's profile
    f = ctx.former[1]
    entries, stamp = _leaver_profile(ctx, f)
    w.raw("Users/%s.zip" % f["sam"], of.zip_bytes(entries, stamp), stamp)
    w.text("Users/_README.txt", "\n".join(["Profiles of people who have left.", "Zip the Documents and Desktop folders before wiping the PC.",
                                           "Delete after 12 months unless HR or legal says otherwise.", "", ctx.sysadmin["first"], ""]),
           days_ago(ctx, r, 400, 900))


# ============================================================================ operational departments
DEPT_TOPICS = [
    "Volumes: {n} items handled last period against a plan of {m}.{gap}",
    "{lob}: the update on the 15th changed two screens. {name} will circulate screenshots.",
    "Staffing: one {title} position is open. Interviews are next week.",
    "{reg} reminder: annual training is due by the end of the month. {k} people on the team still have it outstanding.",
    "A {cust_s} complained about how long a reply took. {name} called them back the same day.",
    "Quality sample: {q}% of the records reviewed had no errors. The target is 95%.",
    "Overtime was {h} hours last pay period. It needs to come down.",
    "The holiday schedule is posted on the share under Schedules. Swaps go through {head}.",
    "Reminder that {cust_s} information does not go in personal email, ever.",
    "{svc}: demand is up. We may need to borrow a person from another team for a month.",
    "The new procedure starts on the first of the month. Copies are in the Procedures folder.",
    "Supply order is due Friday. Tell {name} what you need.",
    "Thanks to {name} for covering {office} at short notice.",
    "Audit preparation: the {reg} file review is scheduled. Make sure your documentation is current.",
    "IT asked us again not to save working files on desktops. Use the S: drive.",
    "{name} is the new point of contact for questions about {svc}.",
]
DEPT_PROJECTS = ["{lob} workflow clean-up", "{svc} capacity plan", "{reg} documentation refresh", "Cross-training plan", "{cust_cap} feedback follow-up",
                 "Vendor consolidation", "Space reorganization at {office}", "Reporting dashboard for {dept}", "Onboarding guide for new starters",
                 "Backlog reduction", "Forms and templates update", "After-hours coverage review"]
DEPT_SOPS = [("Daily Opening and Closing Procedure", ["Check the overnight queue in {lob} before anything else", "Confirm coverage for the day against the posted schedule",
                                                      "Record anything unusual in the shift log", "Secure paper records and lock screens before leaving",
                                                      "Hand over open items in writing to the next shift or the supervisor"]),
             ("Escalation Procedure", ["Try to resolve the issue at first contact", "Escalate to the supervisor when a {cust_s} asks, or after two failed attempts",
                                       "Record every escalation in {lob} with the time and the reason", "The supervisor replies to the {cust_s} within one business day",
                                       "Anything that may involve {reg} goes to the compliance contact the same day"]),
             ("Coverage and Handoff Procedure", ["Planned absences are entered on the schedule at least two weeks ahead", "Each role has a named backup",
                                                 "Handoffs use the written handoff template, not a hallway conversation", "The person going off duty stays reachable for the first hour",
                                                 "Gaps in coverage are reported to the department head immediately"])]


def _dept_fmt(ctx, d, r, date=None):
    members = ctx.members(d["name"]) or [ctx.ceo]
    if date is not None:
        members = [e for e in members if e["hired"] <= date.isoformat()] or members
    m = r.randrange(40, 600, 10) * max(1, len(members) // 2)
    n = int(round(m * r.uniform(0.86, 1.12), -1))
    return dict(dept=d["name"], lob=ctx.lob, cust_s=ctx.cust_s, cust_p=ctx.cust_p, cust_cap=ctx.cust_s.capitalize(), reg=ctx.regs[0],
                svc=r.choice(ctx.services), title=r.choice(d["titles"]), name=r.choice(members)["first"], head=ctx.head(d["name"])["first"],
                office=r.choice(ctx.offices), n=n, m=m, gap=" Good work." if n >= m else " We know why and it is being dealt with.",
                k=r.randint(1, 5), q=r.randint(86, 98), h=r.randint(12, 140))


def _dept_lines(ctx, d, r, date, n):
    """``n`` different talking points, each naming a different colleague where it can."""
    out, used = [], set()
    for t in r.sample(DEPT_TOPICS, n):
        fm = _dept_fmt(ctx, d, r, date)
        for _ in range(6):
            if fm["name"] not in used:
                break
            fm = _dept_fmt(ctx, d, r, date)
        if "{name}" in t:
            used.add(fm["name"])
        out.append(t.format(**fm))
    return out


def _week_numbers(ctx, d, friday):
    """The weekly measures for one department and week, so "last week" in one report matches the report before."""
    r = ctx.rng("dept/week/%s/%s" % (d["share"], friday.isoformat()))
    base = ctx.rng("dept/week/%s" % d["share"])
    plan = base.randrange(140, 1900, 10)
    turn = base.uniform(1.2, 3.6)
    short = office_closed(friday) or any(office_closed(friday - dt.timedelta(days=i)) for i in range(1, 5))
    done = int(plan * r.uniform(0.86, 1.1) * (0.8 if short else 1.0))
    return {"plan": plan, "done": done, "open": int(base.randint(25, 110) * r.uniform(0.8, 1.25)), "turn": round(turn * r.uniform(0.8, 1.25), 1),
            "ot": r.randint(0, 90), "complaints": r.choice([0, 0, 0, 1, 1, 2, 3])}


def _dept_meeting(ctx, w, d, date, rel):
    r = ctx.rng("dept/meeting/%s/%s" % (d["share"], date.isoformat()))
    name = d["name"]
    here = [e for e in ctx.members(name) if e["hired"] <= date.isoformat()]
    past = [f for f in ctx.former if f["department"] == name and f["hired"] <= date.isoformat() <= f["left"]]
    people = [e["name"] for e in here] + [f["name"] for f in past]
    if not people:
        people = [ctx.head(name)["name"]]
    lead = ctx.author(name, date)
    taker = r.choice(here) if here else lead
    topics = _dept_lines(ctx, d, r, date, r.randint(4, 6))
    acts = [[a, r.choice(people).split()[0], us_date(workday(date + dt.timedelta(days=r.choice([3, 7, 7, 14])), forward=True))]
            for a in r.sample(["Update the procedure and send it round", "Post the revised schedule", "Follow up with IT", "Finish the outstanding training",
                               "Call the %s back" % ctx.cust_s, "Send the numbers to Finance", "Clear the oldest items in the queue", "Book the room for next month"], 3)]
    w.docx(rel, "%s staff meeting, %s" % (name, long_date(date)),
           [KV([("Date", long_date(date)), ("Led by", lead["name"]), ("Present", "; ".join(sorted(people)[:14])), ("Notes", taker["name"])]), RULE(),
            NUM(topics), H("Actions", 3), TABLE(["Action", "Who", "By"], acts, widths=[5, 1.6, 1.4])], taker, date)


def _dept_weekly(ctx, w, d, friday, folder):
    date = workday(friday)
    r = ctx.rng("dept/weekly/%s/%s" % (d["share"], friday.isoformat()))
    name = d["name"]
    head = ctx.author(name, date)
    boss = ctx.manager(head) if head is not ctx.ceo else ctx.ceo
    now, was = _week_numbers(ctx, d, friday), _week_numbers(ctx, d, friday - dt.timedelta(days=7))
    metrics = [["Items completed", str(now["done"]), str(was["done"]), str(now["plan"])],
               ["Open at week end", str(now["open"]), str(was["open"]), "Under 60"],
               ["Average turnaround (days)", "%.1f" % now["turn"], "%.1f" % was["turn"], "2.0"],
               ["Overtime hours", str(now["ot"]), str(was["ot"]), "Under 40"],
               ["%s complaints" % ctx.cust_s.capitalize(), str(now["complaints"]), str(was["complaints"]), "0"]]
    problems = r.sample(["Two people out sick, so the queue grew.", "%s was slow on Tuesday afternoon. Ticket raised with IT." % ctx.lob,
                         "Still waiting on Finance for the purchase order.", "Training room double-booked again.",
                         "The copier on our floor is down again. Facilities knows."], r.choice([1, 1, 2]))
    if now["complaints"]:
        problems.insert(0, "%d %s complaint%s this week. %s" % (now["complaints"], ctx.cust_s, "" if now["complaints"] == 1 else "s",
                                                           r.choice(["All answered within a day.", "One is still open with the supervisor.",
                                                                     "Details are in %s." % ctx.lob])))
    elif r.random() < 0.3:
        problems = ["Nothing significant this week."]
    if now["ot"] > 40:
        problems.append("Overtime was over the limit at %d hours. Cover for absences was the main reason." % now["ot"])
    w.docx("%s/%s Weekly Report.docx" % (folder, date.strftime("%Y-%m-%d")), "%s weekly report" % name,
           [KV([("Week ending", long_date(date)), ("From", ctx.who(head)), ("To", ctx.who(boss))]), RULE(),
            H("Highlights", 3), BUL(_dept_lines(ctx, d, r, date, 3)),
            H("Numbers", 3), TABLE(["Measure", "This week", "Last week", "Target"], metrics, widths=[3.4, 1.4, 1.4, 1.4]),
            H("Problems", 3), BUL(problems),
            H("Next week", 3), BUL(r.sample(["Finish the file review.", "Interviews for the open position.", "Start cross-training the new starter.",
                                             "Month-end reporting.", "Quarterly meeting with %s." % (ctx.c.get("partners") or ["our main vendor"])[0],
                                             "Catch up on overdue training."], 2))], head, date)


def _dept_generic(ctx, out, d, scale):
    w = Writer(ctx, out, d["share"])
    name = d["name"]
    r = ctx.rng("dept/" + d["share"])
    fin, fy = ctx.fin, ctx.fy
    team = ctx.members(name) or [ctx.ceo]
    head = ctx.head(name)
    count = lambda n: max(2, int(round(n * scale)))  # noqa: E731
    offset = r.randint(1, 4)
    for k in range(count(5)):
        date = workday(ctx.today - dt.timedelta(days=offset + 14 * k))
        _dept_meeting(ctx, w, d, date, "Meetings/%d/%s Staff Meeting Notes.docx" % (date.year, date.strftime("%Y-%m-%d")))
    for years in (2, 3):
        date = workday(ctx.today - dt.timedelta(days=365 * years + r.randint(-60, 60)))
        _dept_meeting(ctx, w, d, date, "Archive/%d/%s Staff Meeting Notes.docx" % (date.year, date.strftime("%Y-%m-%d")))
    friday = ctx.today - dt.timedelta(days=(ctx.today.weekday() - 4) % 7)
    for k in range(count(5)):
        _dept_weekly(ctx, w, d, friday - dt.timedelta(days=7 * k), "Weekly Reports")
    # project tracker
    fm = _dept_fmt(ctx, d, r)
    prow = []
    for i, pn in enumerate(r.sample(DEPT_PROJECTS, r.randint(6, 9)), 1):
        start = ctx.today - dt.timedelta(days=r.randint(20, 300))
        due = start + dt.timedelta(days=r.randint(45, 240))
        pct = min(1.0, max(0.05, (ctx.today - start).days / float((due - start).days) * r.uniform(0.5, 1.1)))
        status = "Complete" if pct >= 1 else "Late" if due < ctx.today else r.choice(["On track", "On track", "At risk"])
        prow.append([i, pn.format(**fm), r.choice(team)["name"], start, due, round(pct, 2), status,
                     r.choice(["", "", "Waiting on IT", "Needs budget approval", "Paused during the %s upgrade" % ctx.lob, "Scope agreed with %s" % head["first"]])])
    w.xlsx("Projects/%s Project Tracker.xlsx" % safe_name(name),
           [sheet("Projects", ["#", "Project", "Owner", "Start", "Due", "% complete", "Status", "Notes"], prow,
                  [None, None, None, "date", "date", "pct0", None, None], pre=preamble(ctx, "%s project tracker" % name, "Updated at each staff meeting"))],
           head, days_ago(ctx, r, 2, 16))
    # procedures
    for title, pts in DEPT_SOPS[:count(2)]:
        rr = ctx.rng("dept/sop/%s/%s" % (d["share"], title))
        date = days_ago(ctx, rr, 120, 900)
        full = "%s %s" % (name, title)
        blocks, owner = policy_blocks(ctx, rr, full, [p.format(**fm) for p in pts], name, date)
        w.docx("Procedures/%s.docx" % safe_name(full), full, blocks, owner, date)
    # schedule
    y, m = ctx.today.year, ctx.today.month
    last = month_end(y, m).day
    cols = ["Name"] + ["%s %d" % ((dt.date(y, m, dd)).strftime("%a"), dd) for dd in range(1, last + 1)]

    srow = []
    for e in sorted(team, key=lambda x: x["last"]):
        rr = ctx.rng("dept/sched/%s/%d-%02d" % (e["sam"], y, m))
        pto = rr.randint(1, last) if rr.random() < 0.35 else 0
        span = rr.randint(1, 4)
        usual = rr.choice(["D", "D", "D", "E"])
        row = [e["name"]]
        for dd in range(1, last + 1):
            day = dt.date(y, m, dd)
            if day.weekday() >= 5:
                row.append("OC" if rr.random() < 0.12 else "")
            elif office_closed(day):
                row.append("HOL")
            elif pto and pto <= dd < pto + span:
                row.append("PTO")
            else:
                row.append(usual if rr.random() < 0.93 else "OFF")
        srow.append(row)
    w.xlsx("Schedules/%s %d Schedule.xlsx" % (MONTHS[m - 1], y),
           [sheet("%s %d" % (MON[m - 1], y), cols, srow, widths=[24] + [7] * last,
                  pre=preamble(ctx, "%s schedule, %s %d" % (name, MONTHS[m - 1], y), "D day shift, E evening, OC on call, PTO approved time off, HOL office closed"))],
           head, workday(dt.date(y, m, 1) - dt.timedelta(days=r.randint(5, 12))))
    # budget against actual, this year and archived years
    def bva(year, months, factor=1.0, with_full=True):
        rows = []
        for ln in LINES:
            if year in fin.budget:
                b = sum(fin.exp_budget(year, k, name, ln) for k in months)
                a = sum(fin.exp_actual(year, k, name, ln) for k in months)
                full = fin.budget[year][name][ln]
            else:
                rr = ctx.rng("dept/bva/%s/%d/%s" % (d["share"], year, ln))
                full = int(round(fin.budget[fy - 1][name][ln] * factor, -2))
                b = full
                a = int(round(b * rr.uniform(0.9, 1.1)))
            if not full:
                continue
            rows.append([ln, a, b, b - a, full] if with_full else [ln, a, b, b - a])
        return rows

    closed = ctx.closed_months
    cur = bva(fy, range(1, closed + 1))
    when = workday(ctx.last_close + dt.timedelta(days=r.randint(12, 18)), forward=True)
    w.xlsx("Budget/FY%d Budget vs Actual - %s.xlsx" % (fy, safe_name(name)),
           [sheet("Budget vs Actual", ["Line", "YTD actual", "YTD budget", "Under (over)", "Full-year budget"], cur, [None] + ["money0"] * 4,
                  sums=(1, 2, 3, 4), pre=preamble(ctx, "%s: budget against actual" % name, "FY%d through %s" % (fy, MONTHS[closed - 1])))],
           role(ctx, "Finance", "Analyst|Accountant|Controller"), when)
    for back in (1, 2):
        yr = fy - back
        rows = bva(yr, range(1, 13), factor=0.955 ** (back - 1), with_full=False)
        date = workday(dt.date(yr + 1, 1, r.randint(18, 28)))
        w.xlsx("Archive/FY%d/FY%d Budget vs Actual - Final.xlsx" % (yr, yr),
               [sheet("Budget vs Actual", ["Line", "Actual", "Budget", "Under (over)"], rows, [None] + ["money0"] * 3,
                      sums=(1, 2, 3), pre=preamble(ctx, "%s: budget against actual" % name, "FY%d, final" % yr))],
               ctx.author("Finance", date), date)
    # training matrix and contact list
    skills = [ctx.lob, "%s rules" % ctx.regs[0], "Front-line procedures", "Emergency procedures", "%s service" % ctx.cust_s.capitalize(), "Backup for supervisor"]
    trow = []
    for e in sorted(team, key=lambda x: x["last"]):
        rr = ctx.rng("dept/train/" + e["sam"])
        trow.append([e["name"], e["title"]] + [rr.choice(["Trained", "Trained", "Trained", "Trainer", "In progress", "Due"]) for _ in skills])
    w.xlsx("Training/%s Training Matrix.xlsx" % safe_name(name),
           [sheet("Training Matrix", ["Name", "Title"] + skills, trow, pre=preamble(ctx, "%s training matrix" % name, "Reviewed each quarter by %s" % head["name"]))],
           head, days_ago(ctx, r, 20, 100))
    bk = _books(ctx)
    crow = [[e["name"], e["title"], ctx.ext(e)[1:], e["mobile"], e["home_address"]["city"], bk.pay[e["sam"]]["emergency"][0], bk.pay[e["sam"]]["emergency"][2]]
            for e in sorted(team, key=lambda x: x["last"])]
    w.xlsx("Staff/%s Team Contact List.xlsx" % safe_name(name),
           [sheet("Contacts", ["Name", "Title", "Ext.", "Mobile", "Lives in", "Emergency contact", "Emergency phone"], crow,
                  [None, None, "text", None, None, None, None],
                  pre=preamble(ctx, "%s team contact list" % name, "For call-outs and emergencies. Do not share outside the department."))],
           head, days_ago(ctx, r, 30, 200))


def build_departments(ctx, out, sec):
    ops = [d for d in ctx.depts if d["name"] not in STANDARD_DEPTS]
    scale = min(1.0, 6.0 / max(1, len(ops)))
    for d in ops:
        _dept_generic(ctx, out, d, scale)


# ============================================================================ office habits
def add_office_habits(ctx, out, sec):
    """The duplicates people leave behind: "- Copy", "Copy of", "FINAL v2", initials. A copy is always newer than its source."""
    by_share = {}
    planted = {"%s/%s" % (s["share"], s["path"]) for s in sec.items}
    for rel in sorted(out.when):
        share, _, rest = rel.partition("/")
        if share == "Backups" or not rest or "/Old/" in rel or "Copy" in rel or rel in planted or "Template" in rel or "/Forms/" in rel:
            continue
        if rel.rsplit(".", 1)[-1].lower() in ("docx", "xlsx"):
            by_share.setdefault(share, []).append(rel)
    for share in sorted(by_share):
        r = ctx.rng("habits/" + share)
        dept = ctx.share_dept.get(share)
        people = ctx.members(dept) if dept else ctx.emps
        picks = r.sample(by_share[share], min(len(by_share[share]), 3))
        for i, rel in enumerate(picks):
            folder, _, fname = rel.rpartition("/")
            stem, ext = fname.rsplit(".", 1)
            who = initials(r.choice(people or ctx.emps))
            later = out.when[rel] + dt.timedelta(days=r.randint(0, 20), hours=r.randint(1, 6), minutes=r.randint(0, 59))
            later = min(later, dt.datetime(ctx.today.year, ctx.today.month, ctx.today.day, 17, 30))
            if later <= out.when[rel]:
                later = out.when[rel] + dt.timedelta(minutes=r.randint(2, 50))
            name = [("%s - Copy.%s" % (stem, ext)), ("Copy of %s.%s" % (stem, ext)), ("%s FINAL v2.%s" % (stem, ext)),
                    ("%s %s edits.%s" % (stem, who, ext)), ("%s (2).%s" % (stem, ext)),
                    ("%s %s.%s" % (stem, later.strftime("%m-%d-%y"), ext))][(i * 2 + r.randint(0, 5)) % 6]
            dst = "%s/%s" % (folder, name)
            if dst not in out.when:
                out.copy(rel, dst, later)


# ============================================================================ public entry point: file shares
def build_shares(co, builder, out_dir, portal_sql_path=None, secrets_path=None):
    """Write every file share under ``out_dir`` (one folder per department share, plus Public and Backups).

    Returns a summary dict with per-share counts and the list of planted secrets. The same list is written to
    ``secrets.json`` in the parent of ``out_dir`` (or to ``secrets_path``; pass False to skip the file)."""
    ctx = Ctx(co, builder)
    out = Out(out_dir)
    sec = Secrets("shares")
    for d in ctx.depts:
        (out.root / d["share"]).mkdir(parents=True, exist_ok=True)
    build_profile_documents(ctx, out)
    build_finance(ctx, out, sec)
    build_hr(ctx, out, sec)
    build_executive(ctx, out, sec)
    build_it(ctx, out, sec)
    build_departments(ctx, out, sec)
    build_public(ctx, out, sec)
    add_office_habits(ctx, out, sec)
    build_backups(ctx, out, sec, portal_sql_path)
    out.finish()
    shares = {}
    for rel, size in out.sizes.items():
        s = shares.setdefault(rel.split("/", 1)[0], {"files": 0, "bytes": 0})
        s["files"] += 1
        s["bytes"] += size
    for d in ctx.depts:
        shares.setdefault(d["share"], {"files": 0, "bytes": 0})
    if secrets_path is None:
        secrets_path = out.root.parent / "secrets.json"
    summary = out.stats()
    summary.update({"out_dir": str(out.root), "shares": dict(sorted(shares.items())), "secrets": sec.items,
                    "secrets_file": write_secrets(secrets_path, "shares", sec.items, co)})
    return summary


# ============================================================================ user profiles (Documents, Desktop, Downloads)
def _shortcut(url):
    return "[InternetShortcut]\nURL=%s\n" % url


def _pay_statement(ctx, e, period):
    """One employee's pay statement for a pay period, from the same figures as the payroll register."""
    bk = _books(ctx)
    cur = bk.pay_row(e, period["pp"])
    ytd = [0.0] * 8
    for p in bk.periods:
        if p["pp"] <= period["pp"] and e["hired"] <= p["end"].isoformat():
            ytd = [a + b for a, b in zip(ytd, bk.pay_row(e, p["pp"]))]
    pay = bk.pay[e["sam"]]
    labels = [(1, "Federal income tax"), (2, "Social Security"), (3, "Medicare"), (4, "State income tax"), (5, "401(k)"),
              (6, "Medical, %s" % pay["plan"][0])]
    drows = [[label, usd(cur[i]), usd(ytd[i])] for i, label in labels if ytd[i]]
    drows.append(["Total deductions", usd(cur[0] - cur[7]), usd(ytd[0] - ytd[7])])
    a = e["home_address"]
    return [
        P([B(ctx.legal)], size=13), P("Pay statement", size=11),
        KV([("Employee", "%s (%s)" % (e["name"], e["employee_no"])), ("Address", addr_line(a)), ("Department", e["department"]),
            ("Pay period", "%s to %s" % (us_date(period["start"]), us_date(period["end"]))), ("Pay date", us_date(period["pay_date"])),
            ("Pay frequency", "Semi-monthly")], label_width=1.3),
        TABLE(["Earnings", "Current", "Year to date"], [["Regular salary", usd(cur[0]), usd(ytd[0])]], widths=[3.4, 1.6, 1.6]),
        TABLE(["Deductions", "Current", "Year to date"], drows, widths=[3.4, 1.6, 1.6], bold_last=True),
        TABLE(["Net pay", "Current", "Year to date"], [["Direct deposit", usd(cur[7]), usd(ytd[7])]], widths=[3.4, 1.6, 1.6]),
        P("Deposited to your %s account ending %s at %s." % (pay["type"].lower(), pay["account"][-4:], pay["bank"]), size=9),
        P("Processed by %s. Questions about this statement go to Payroll." % ctx.payroll_vendor, size=8)]


def _user_common(ctx, w, e, r):
    today = ctx.today
    boss = ctx.manager(e)
    bk = _books(ctx)
    mate = ctx.pick(r, e["department"], exclude=(e["sam"],))
    notes = r.sample([
        "timesheet due last working day - do it BEFORE lunch",
        "ask %s about time off the week of %s" % (boss["first"], (today + dt.timedelta(days=r.randint(20, 70))).strftime("%b %d").replace(" 0", " ")),
        "parking tag renewal - front desk",
        "%s training overdue (25 min)" % ctx.regs[0],
        "ask HR how much PTO carries over",
        "lunch w/ %s thurs" % mate["first"],
        "mileage for the %s trip - form is on the P: drive" % r.choice(ctx.offices),
        "windows password expires soon, it will nag",
        "help desk is ext %s" % ctx.ext(ctx.helpdesk)[1:],
        "%s - ask for access to the new report" % ctx.lob,
        "dentist tues 4:15",
        "send %s the numbers by friday" % boss["first"],
        "book the small conference room for the 1:1"], 6)
    w.text("Documents/notes.txt", "\n".join(notes) + "\n", days_ago(ctx, r, 1, 9))
    w.xlsx("Documents/Personal/Household budget %d.xlsx" % today.year, household_budget_sheets(ctx, r, e["name"], e["salary"]), e,
           days_ago(ctx, r, 10, 120))
    paid = [p for p in bk.periods if p["pay_date"] <= today and e["hired"] <= p["end"].isoformat()]
    for period in paid[-2:]:
        stamp = dt.datetime(period["pay_date"].year, period["pay_date"].month, period["pay_date"].day, r.randint(7, 9), r.randint(0, 59), r.randint(0, 59))
        data = of.pdf_bytes("Pay statement", tidy(_pay_statement(ctx, e, period)), author=ctx.payroll_vendor, created=stamp, letterhead=None,
                            footer_text="%s  |  Confidential" % ctx.payroll_vendor, header_text=None, color=ctx.color, show_title=False,
                            page_numbers=False, creator=ctx.payroll_vendor, producer="PDF export 4.2")
        w.raw("Downloads/PayStatement_%s.pdf" % period["pay_date"].strftime("%Y-%m-%d"), data, stamp)
    made = days_ago(ctx, r, 200, 600)
    if "iis01" in ctx.hosts:
        w.text("Desktop/%s.url" % safe_name(ctx.intranet), _shortcut("http://intranet.%s/" % ctx.ad["dns_domain"]), made)
    w.text("Desktop/Webmail.url", _shortcut(ctx.c["urls"].get("mail", "https://mail." + ctx.domain) + "/"), made + dt.timedelta(days=1))


def _user_sysadmin(ctx, w, e, r, sec):
    host, sam = e["workstation"], e["sam"]
    lead, admin, hd, net = _it_people(ctx)
    today = ctx.today
    newest = max(ctx.emps, key=lambda x: x["hired"])
    known = [f for f in ctx.former if f["in_directory"]] or ctx.former
    gone = max([f for f in known if not f["enabled"]] or known, key=lambda x: x["left"])
    awake = [f for f in known if f["enabled"]]
    servers = sorted(n for n in ctx.hosts if not n.startswith("ws"))
    linux = [n for n in servers if ctx.hosts[n]["os"] != "windows" and ctx.hosts[n].get("in_scope", True)]
    todo = ["TODO  (%s)" % today.strftime("%m/%d"), "",
            "[ ] %s upgrade: confirm the cutover weekend with %s" % (ctx.lob, ctx.lob_vendor),
            "[ ] wildcard cert for %s expires %s - renew it early this time" %
            (ctx.domain, (today + dt.timedelta(days=r.randint(25, 60))).strftime("%m/%d")),
            ("[ ] %s started %s: laptop is done, still needs %s access" % (newest["name"], us_date(dt.date.fromisoformat(newest["hired"])), ctx.lob))
            if (today - dt.date.fromisoformat(newest["hired"])).days < 45 else "[ ] next new starter: get the form from HR a WEEK ahead, not the day before",
            "[ ] %s (%s) left %s - account is only disabled, delete it once HR says the mailbox can go" %
            (gone["name"], gone["sam"], us_date(dt.date.fromisoformat(gone["left"]))),
            "[ ] patch window for %s - pick a Sunday, tell %s" % (", ".join(linux[:3]) or "the linux boxes", lead["first"]),
            "[ ] clean up the IT share. Passwords.xlsx has things in it from the old office",
            "[ ] ask %s again about budget for a password manager" % lead["first"],
            "[ ] backup restore test - last one was... a while ago",
            ] + (["[ ] stale accounts report: %s still shows as enabled, left %s?? check with HR" % (awake[0]["sam"], awake[0]["left"][:7])] if awake else []) + [
            "[x] scan to folder on the 2nd floor copier",
            "[x] move the nightly mirror to E: on fs01",
            "[x] new starter checklist for HR", ""]
    w.text("Desktop/todo.txt", "\n".join(todo), days_ago(ctx, r, 0, 3))
    lines = ["servers.txt   %s %s" % (initials(e), days_ago(ctx, r, 20, 60).strftime("%m/%d/%Y")), "",
             "%-8s %-14s %-8s %s" % ("name", "ip", "os", "what"), "%-8s %-14s %-8s %s" % ("----", "--", "--", "----")]
    for n in servers:
        h = ctx.hosts[n]
        lines.append("%-8s %-14s %-8s %s" % (n, h["ip"], h["os"], h["role"]))
    alias = [("intranet", "iis01"), ("pki", "ca01"), ("git", "dev01"), ("jenkins", "dev01"), ("webmail", "mail01"), ("db", "app01"), ("api", "app01")]
    lines += ["", "dns names: " + ", ".join("%s -> %s" % (a, t) for a, t in alias if t in ctx.hosts), "",
              "how I get in", "------------",
              "windows servers: RDP with my adm- account. That password is in my head and nowhere else.",
              "linux: ssh as %s (same account on all of them)" % ctx.creds["linux_deploy"]["username"],
              "local admin on the windows boxes is the same everywhere, it is in Passwords.xlsx on the IT share", "",
              "service accounts I keep having to look up", "-----------------------------------------"]
    planted = []
    for name, what in (("svc_backup", "nightly mirror task on fs01, can read every share"), ("svc_sql", "SQL Server service on iis01 (intranet database)")):
        acct = ctx.svc.get(name)
        if acct:
            lines.append("%-12s %-18s %s" % (acct["sam"], acct["password"], what))
            planted.append((acct, what))
    lines += ["", "do NOT put the domain admin or the sync account in this file", ""]
    w.text("Documents/servers.txt", "\n".join(lines), days_ago(ctx, r, 20, 60))
    for acct, what in planted:
        sec.add(host, "%s/Documents/servers.txt" % sam, "Service account password in the administrator's personal server list (%s)" % what,
                system="Active Directory domain %s" % ctx.netbios, username=acct["sam"], password=acct["password"])
    # a vendor quote, a runbook draft, a report he ran
    qd = days_ago(ctx, r, 30, 90)
    items = [("Next-generation firewall, HA pair", 2, r.randrange(6200, 9800, 50)), ("Three-year threat protection subscription", 2, r.randrange(3900, 6400, 50)),
             ("Installation and migration of rules (fixed fee)", 1, r.randrange(4800, 9600, 100)), ("Managed monitoring, per month", 12, r.randrange(450, 900, 25))]
    qrows = [[d, str(n), usd(u), usd(n * u)] for d, n, u in items]
    total = sum(n * u for _, n, u in items)
    quote = "Q-%d" % r.randint(20400, 29900)
    data = of.pdf_bytes("Quotation %s" % quote, tidy([
        P("Quotation %s" % quote, size=16), KV([("Date", long_date(qd)), ("Prepared for", "%s, %s" % (e["name"], ctx.name)), ("Valid for", "30 days")]),
        P("Thank you for the opportunity. As discussed, the current firewall is past end of support and no longer receives security updates."),
        TABLE(["Description", "Qty", "Unit price", "Amount"], qrows, widths=[4.1, 0.6, 1.2, 1.3]),
        P([B("Total: "), "%s plus applicable tax." % usd(total)]),
        P("Lead time is three to four weeks from order. Half is due on order and the balance on completion.")]),
        author=ctx.msp, created=dt.datetime(qd.year, qd.month, qd.day, 15, 12, 40),
        letterhead={"name": ctx.msp, "tagline": "Managed IT and security", "style": "plain", "lines": ["www.%s.example" % slug(ctx.msp)[:24]]},
        footer_text=ctx.msp, color="#2F5D50", show_title=False)
    w.raw("Downloads/%s Quote %s firewall replacement.pdf" % (safe_name(ctx.msp), quote), data, dt.datetime(qd.year, qd.month, qd.day, 16, 2, 11))
    cut = workday(today + dt.timedelta(days=r.randint(30, 60)), forward=True)
    cut -= dt.timedelta(days=(cut.weekday() - 5) % 7)
    w.docx("Documents/Projects/%s Upgrade/Cutover weekend runbook DRAFT.docx" % safe_name(ctx.lob), "%s upgrade: cutover weekend runbook" % ctx.lob,
           [P("DRAFT. %s to review. Target weekend: %s." % (lead["first"], long_date(cut)), style="Subtitle"),
            TABLE(["When", "Step", "Who", "Back-out"], [
                ["Fri 6:00 pm", "Freeze changes. Email to all staff.", lead["first"], "None needed"],
                ["Fri 7:00 pm", "Full backup of the %s database. Copy to fs01 and confirm it restores." % ctx.lob, e["first"], "None needed"],
                ["Fri 9:00 pm", "%s starts the upgrade remotely" % ctx.lob_vendor, "Vendor", "Restore Friday backup"],
                ["Sat 8:00 am", "Smoke test with two people from each department", hd["first"], "Restore Friday backup"],
                ["Sat 12:00 pm", "Go or no-go call", lead["first"], "Last point to back out cleanly"],
                ["Sun", "Reissue shortcuts, update the how-to guides on the P: drive", hd["first"], ""],
                ["Mon 7:00 am", "Floor walkers at every location", "All of IT", ""]], widths=[1.1, 4.3, 1.1, 1.7], size=9),
            H("Open questions", 3),
            BUL(["Does the vendor need a domain account? They asked for an administrator. I said no.",
                 "Who signs off the go or no-go if %s is not reachable?" % lead["first"],
                 "The restore test took four hours last time. Is that acceptable to %s?" % ctx.coo["first"]])],
           e, days_ago(ctx, r, 3, 15))
    stale = sorted(ctx.emps, key=lambda x: ctx.rng("stale/" + x["sam"]).random())[:9]
    srows = [[x["sam"], x["name"], x["department"], (today - dt.timedelta(days=ctx.rng("stale/" + x["sam"]).randint(31, 140))).isoformat(), "True"] for x in stale]
    srows += [[f["sam"], f["name"], f["department"], f["left"], str(bool(f["enabled"]))] for f in known]
    rd = days_ago(ctx, r, 5, 30)
    w.csv("Downloads/stale-accounts-%s.csv" % rd.strftime("%Y%m%d"), ["SamAccountName", "Name", "Department", "LastLogonDate", "Enabled"],
          sorted(srows, key=lambda x: x[3]), rd)


def _user_helpdesk(ctx, w, e, r):
    lead, admin, hd, net = _it_people(ctx)
    callers = r.sample([x for x in ctx.emps if not x["is_it"]], 12)
    issues = ["locked out, reset and unlocked", "cannot print to the %s copier, reinstalled the driver" % r.choice(ctx.offices),
              "%s freezes on the second screen, cleared the cache" % ctx.lob, "new phone, set up email again", "VPN will not connect from home, restart fixed it",
              "needs access to the %s share, sent the form to the manager" % r.choice(sorted(ctx.dept_share.values())), "laptop battery, ordered a replacement",
              "shared mailbox missing in Outlook, added it back", "forgot password after vacation", "monitor flicker, swapped the cable"]
    rows = []
    for i, c in enumerate(callers):
        d = days_ago(ctx, ctx.rng("hdlog/%s/%d" % (e["sam"], i)), 0, 28)
        rows.append([d, c["name"], c["department"], r.choice(issues), r.choice(["Phone", "Walk-up", "Email", "Phone"]), r.choice(["Closed", "Closed", "Closed", "Waiting on user"])])
    w.xlsx("Documents/My ticket log.xlsx", [sheet("Log", ["Date", "Who", "Department", "What", "How", "Status"], sorted(rows, key=lambda x: x[0]),
                                                   ["date", None, None, None, None, None], pre=[["My own log, the ticket system loses things"], []])],
           e, days_ago(ctx, r, 0, 2))
    w.docx("Documents/New PC setup - my steps.docx", "New PC setup: my steps",
           [NUM(["Image from the USB stick (the answer file does the rest, about 25 minutes).", "Rename to the asset tag and join the domain.",
                 "Move the computer into the Workstations OU or it will not get the drive maps.", "Install %s from the Software share." % ctx.lob,
                 "Sign in once as the user, open Outlook, check the S: and P: drives.", "Fill in the build checklist and give it to %s." % admin["first"]]),
            P("If the image fails at 60 percent it is the network cable in the build room. Use the other port.")], e, days_ago(ctx, r, 60, 300))
    w.text("Documents/phone script.txt", "\n".join([
        "PASSWORD RESET CALLS", "", "1. ask for their extension and call them BACK on it. do not reset for an outside number.",
        "2. reset, tick 'must change at next logon'", "3. tell them the temporary password by phone only. never email it.",
        "4. log it", "", "if someone says they are a manager and it is urgent: still call back.", ""]), days_ago(ctx, r, 100, 400))


def _user_finance(ctx, w, e, r):
    fin, fy, bk = ctx.fin, ctx.fy, _books(ctx)
    m = ctx.closed_months
    cfo, ctl, ap, pay, analyst = _fin_people(ctx)
    today = ctx.today
    w.xlsx("Documents/Budget/FY%d Budget Model v0.%d %s.xlsx" % (fy + 1, r.randint(3, 7), initials(e)),
           _budget_workbook(ctx, fy + 1, "FY%d Operating Budget" % (fy + 1), "WORKING COPY. Numbers are not final. Do not circulate.", with_salaries=False),
           e, days_ago(ctx, r, 2, 12), title="FY%d budget model" % (fy + 1))
    sheets, detail, rev_tot, exp_tot = _pl_sheets(ctx, fy, m)
    w.xlsx("Documents/Close/%s %d P&L working.xlsx" % (MON[m - 1], fy), sheets, e,
           workday(ctx.last_close + dt.timedelta(days=r.randint(8, 12)), forward=True))
    as_of = days_ago(ctx, r, 1, 6)
    inv = sorted(bk.open_invoices(as_of), key=lambda i: (i["due"], i["vendor"]["name"], i["number"]))
    rows = [[i["vendor"]["name"], i["number"], i["date"], i["due"], i["amount"], max(0, (as_of - i["due"]).days)] for i in inv]
    w.xlsx("Documents/Cash/Open payables %s.xlsx" % as_of.strftime("%m-%d"),
           [sheet("Open AP", ["Vendor", "Invoice", "Invoice date", "Due", "Amount", "Days past due"], rows, [None, "text", "date", "date", "money", "int"],
                  sums=(4,), pre=[["Open payables as of %s" % us_date(as_of)], ["Pulled for the cash forecast. %s" % initials(e)], []])], e, as_of)
    months = range(1, m + 1)
    ra, rb = fin.revenues(fy, months), fin.revenues(fy, months, actual=False)
    xa, xb = fin.expenses(fy, months), fin.expenses(fy, months, actual=False)
    worst = max(ctx.dept_names, key=lambda d: fin.expenses(fy, months, depts=[d]) - fin.expenses(fy, months, depts=[d], actual=False))
    over = fin.expenses(fy, months, depts=[worst]) - fin.expenses(fy, months, depts=[worst], actual=False)
    w.docx("Documents/Close/Variance notes for %s DRAFT.docx" % cfo["first"], "Variance notes, %s year to date" % MONTHS[m - 1],
           [P("%s, here is what I have so far. Numbers tie to the P&L I saved on the share. %s" % (cfo["first"], e["first"]), style="Subtitle"),
            BUL(["Revenue year to date is %s against a budget of %s, %s by %s (%.1f%%)." %
                 (usd0(ra), usd0(rb), "ahead" if ra >= rb else "behind", usd0(abs(ra - rb)), abs(ra - rb) * 100.0 / max(1, rb)),
                 "Operating expenses are %s against %s, %s budget by %s." % (usd0(xa), usd0(xb), "over" if xa > xb else "under", usd0(abs(xa - xb))),
                 "%s is the department furthest from plan, %s %s budget. I have asked %s for an explanation and have not had one yet." %
                 (worst, usd0(abs(over)), "over" if over > 0 else "under", ctx.head(worst)["first"]),
                 "Operating income year to date is %s against a plan of %s." % (usd0(ra - xa), usd0(rb - xb))]),
            H("Still to do", 3),
            BUL(["Confirm the accrual for %s. The invoice has not arrived." % r.choice(ctx.vendors)["name"],
                 "Ask %s whether the overtime in the last two pay periods carries on." % ctx.coo["first"],
                 "Tidy the wording before it goes in the board pack."])],
           e, workday(ctx.last_close + dt.timedelta(days=r.randint(10, 14)), forward=True))
    py, pm = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    acts = bk.card_activity(py, pm)
    stamp = workday(dt.date(today.year, today.month, min(4, today.day)), forward=True)
    w.csv("Downloads/CardActivity_%d%02d.csv" % (py, pm), ["Post date", "Cardholder", "Card ending", "Merchant", "Category", "Amount"],
          [[d.isoformat(), c["e"]["name"], c["number"][-4:], merch, cat, "%.2f" % amt] for d, c, merch, cat, amt in acts], min(stamp, today))


def _user_executive(ctx, w, e, r):
    fin, fy = ctx.fin, ctx.fy
    deal = _deal(ctx)
    code, partner = ctx.codename, ctx.capital_partner
    bname, member = board_name(ctx)
    is_cfo = e is ctx.cfo and e is not ctx.ceo
    m = max(1, fin.closed(fy))
    months = range(1, m + 1)
    rev, exp = fin.revenues(fy, months), fin.expenses(fy, months)
    brev, bexp = fin.revenues(fy, months, actual=False), fin.expenses(fy, months, actual=False)
    nd = deal["board_date"]
    w.docx("Documents/Board/%s board meeting - my talking points.docx" % nd.strftime("%Y-%m-%d"), "Talking points for the %s" % bname,
           [P("Mine only. Not for the pack.", style="Subtitle"),
            H("Results", 3),
            BUL(["Revenue through %s is %s against a plan of %s. %s" % (MONTHS[m - 1], usd0(rev), usd0(brev),
                                                                        "Lead with this." if rev >= brev else "Explain the shortfall before they ask."),
                 "Operating income through %s is %s against a plan of %s." % (MONTHS[m - 1], usd0(rev - exp), usd0(brev - bexp)),
                 "Cash is %s. The term loan is down to %s." % (usd0(deal["cash"]), usd0(deal["loan"]))]),
            H("Things they will ask", 3),
            BUL(["Staffing: how many open positions and what is it costing us in overtime.",
                 "The %s upgrade: date, cost, and what happens if it slips again." % ctx.lob,
                 "Cyber: the insurer's questionnaire. %s has the list of what we answered 'partially'. Be straight about it." % ctx.it_lead["first"],
                 "%s compliance: nothing new, say so." % ctx.regs[0]] +
                (["Covenants: we are inside both, with room. Have the calculation on one page."] if is_cfo else [])),
            H("Executive session", 3),
            BUL(["Project %s. Where we are with %s, what they have asked to see, and why %s grant exclusivity yet." %
                 (code, partner, "%s does not want to" % ctx.ceo["first"] if is_cfo else "I do not want to"),
                 "Nobody outside the room knows. Remind them."])], e, days_ago(ctx, r, 1, 6), confidential=True)
    mid = (deal["lo"] + deal["hi"]) / 2
    ev = int(round(deal["ebitda"] * mid, -4))
    equity = ev - deal["loan"] + deal["cash"]
    td = days_ago(ctx, r, 3, 14)
    if is_cfo:
        notes = {"equity": "[Cash swings a lot between payroll weeks. Use a normalized working capital target instead.]",
                 "rollover": "[Ask whether rollover equity ranks equally with theirs or behind a preferred return.]",
                 "exclusivity": "[%s wants to hold this back. I agree, but they will not spend money on diligence without it.]" % ctx.ceo["first"]}
    else:
        notes = {"equity": "[We should fix the cash number at signing, not closing.]", "rollover": "[Too high for some of us. Counter at 20%.]",
                 "exclusivity": "[Not yet. See my memo to the board.]"}
    w.docx("Documents/Project %s/Term Sheet DRAFT v2 %s comments.docx" % (code, initials(e)), "Project %s: summary of proposed terms" % code,
           [P("DRAFT. NON-BINDING. For discussion purposes only. Comments from %s in brackets." % e["first"], style="Subtitle"),
            TABLE(["Term", "Proposal"], [
                ["Parties", "%s (the \"Investor\") and the shareholders of %s (the \"Company\")" % (partner, ctx.legal)],
                ["Transaction", "Acquisition by the Investor of 70% of the fully diluted equity of the Company"],
                ["Enterprise value", "%s, being %.2f times trailing EBITDA of %s, on a cash-free, debt-free basis" % (usd0(ev), mid, usd0(deal["ebitda"]))],
                ["Implied equity value", "%s after repayment of the term loan (%s) and including cash (%s). %s" %
                 (usd0(equity), usd0(deal["loan"]), usd0(deal["cash"]), notes["equity"])],
                ["Rollover", "Management to roll over not less than 30%% of after-tax proceeds. %s" % notes["rollover"]],
                ["Board", "Five seats: three Investor, one founder, one independent"],
                ["Management", "Senior team to enter into three-year employment agreements with customary restrictive covenants"],
                ["Exclusivity", "45 days from signature of this term sheet. %s" % notes["exclusivity"]],
                ["Due diligence", "Customary financial, legal, commercial and technology diligence, including a review of information security"],
                ["Confidentiality", "As set out in the mutual non-disclosure agreement between the parties"],
                ["Advisers", "Company counsel: %s" % ctx.law_firm["name"]],
                ["Binding effect", "Non-binding other than exclusivity, confidentiality and costs"]], widths=[1.8, 6.2])],
           e, td, confidential=True)
    if is_cfo:
        questions = ["- how is the working capital target normally set, and over how many months",
                     "- does the loan agreement let the bank call the loan on a change of control",
                     "- what will their accountants want from us and when. I have one analyst",
                     "- can the data room go up in stages. %s does not want the %s export in it yet" % (ctx.ceo["first"], lower_first(ctx.cust_s))]
    else:
        questions = ["- can we share the %s export in stage 1 if names are removed?" % lower_first(ctx.cust_s),
                     "- do we have to tell the bank now or only at signing? check the loan agreement",
                     "- what does 'customary restrictive covenants' mean for me personally",
                     "- who on our side can be told. I want it kept to %s and me until there is a letter of intent" % ctx.cfo["first"]]
    w.text("Documents/Project %s/questions for %s.txt" % (code, safe_name(ctx.law_firm["partner"].split()[-1])), "\n".join(
        ["for %s (%s)" % (ctx.law_firm["partner"], ctx.law_firm["name"]), ""] + questions + [""]), td + dt.timedelta(days=1))
    ld, rep = deal["letter_date"], deal["rep"]
    data = of.pdf_bytes("Indication of interest", tidy(letter(
        ld, [ctx.ceo["name"], ctx.ceo["title"], ctx.legal, ctx.hq["street"], "%s, %s %s" % (ctx.hq["city"], ctx.hq["state"], ctx.hq["zip"])],
        "Dear %s," % ctx.ceo["first"],
        ["Thank you for the time you and %s have spent with us. We have been impressed by what you have built, and I am writing to set out, "
         "on a non-binding basis, the terms on which %s would propose to invest in %s." % (ctx.cfo["first"], partner, ctx.legal),
         "Based on the information provided to date, we would value the Company at between %.1f and %.1f times trailing EBITDA on a "
         "cash-free, debt-free basis. We would acquire a majority interest, with the management team continuing to lead the business and "
         "retaining a meaningful ownership stake." % (deal["lo"], deal["hi"]),
         "Our proposal is subject to customary due diligence, including financial, legal, commercial and technology workstreams, and to "
         "final approval by our investment committee. We would ask for a period of 45 days of exclusivity in which to complete that work.",
         "This letter is confidential and is not intended to create legally binding obligations. We look forward to continuing the conversation."],
        rep, "Partner", org=partner, re_line="Project %s" % code)),
        author=rep, created=dt.datetime(ld.year, ld.month, ld.day, 10, 41, 7),
        letterhead={"name": partner, "tagline": None, "style": "plain", "lines": ["Strictly private and confidential"]},
        footer_text=partner, color="#3B3B6D", show_title=False)
    seen = ld + dt.timedelta(days=0 if e is ctx.ceo else 1)
    w.raw("Downloads/%s - Indication of Interest.pdf" % safe_name(partner), data, dt.datetime(seen.year, seen.month, seen.day, 17, r.randint(0, 59), r.randint(0, 59)))


def _user_hr(ctx, w, e, r):
    jobs = ctx.p.get("jobs") or [{"title": "Administrative Assistant", "department": "Executive", "location": ctx.hq["city"], "type": "Full-time"}]
    today = ctx.today
    for i, job in enumerate(jobs[:3]):
        rr = ctx.rng("userdocs/candidate/%d" % i)
        name = ctx.person(rr)
        a = ctx.address(rr)
        rd = days_ago(ctx, rr, 3, 30)
        dept = job.get("department", "")
        data = of.pdf_bytes("Resume", tidy(resume_blocks(ctx, rr, name, re.sub(r",.*", "", job["title"]), dept, a["city"], a["state"], ctx.phone(rr),
                                                         rr.randint(2, 7), employer=ctx.business(rr))),
                            author=name, created=dt.datetime(rd.year, rd.month, rd.day, 20, rr.randint(0, 59), 5), letterhead=None,
                            footer_text=None, header_text=None, show_title=False, page_numbers=False, creator="Writer", producer="PDF export")
        w.raw("Downloads/%s Resume.pdf" % name.replace(" ", "_"), data, dt.datetime(rd.year, rd.month, rd.day, 8, rr.randint(0, 59), rr.randint(0, 59)) + dt.timedelta(days=1))
        if i < 2:
            mgr = ctx.head(dept if dept in ctx.dept_names else e["department"])
            w.docx("Documents/Recruiting/Phone screen - %s.docx" % name, "Phone screen: %s" % name,
                   [KV([("Position", job["title"]), ("Date", long_date(rd + dt.timedelta(days=2))), ("Screened by", e["name"]), ("Hiring manager", mgr["name"])]),
                    BUL(["Currently at %s. Looking to leave because of %s." % (ctx.business(rr), rr.choice(["the commute", "the schedule", "a change of management", "limited room to grow"])),
                         "Pay expectation: %s. Our range tops out a little under that." % usd0(rr.randrange(42000, 96000, 1000)),
                         "Available with %s notice." % rr.choice(["two weeks", "three weeks", "one month"]),
                         rr.choice(["Came across well. Clear and direct.", "Nervous at first, warmed up. Good examples.", "Strong on paper, vague on the phone."])]),
                    P([B("Next step: "), rr.choice(["In-person interview with %s." % mgr["first"], "Hold until %s has seen the other two." % mgr["first"]])])],
                   e, rd + dt.timedelta(days=2))
    rows = [[j["title"], j.get("department", ""), j.get("location", ""), days_ago(ctx, ctx.rng("req/%d" % i), 12, 80), ctx.rng("req/%d" % i).randint(3, 40),
             ctx.rng("req/%d" % i).choice(["Screening", "Interviewing", "Offer out", "Sourcing"])] for i, j in enumerate(jobs)]
    w.xlsx("Documents/Recruiting/My open reqs.xlsx", [sheet("Reqs", ["Position", "Department", "Location", "Opened", "Applicants", "Stage"], rows,
                                                           [None, None, None, "date", "int", None], pre=[["Open requisitions, my working copy"], []])],
           e, days_ago(ctx, r, 0, 5))
    w.docx("Documents/Recruiting/Reference check questions.docx", "Reference check questions",
           [NUM(["How do you know the candidate, and for how long?", "What were their main responsibilities?", "How did they handle a busy day or a difficult %s?" % ctx.cust_s,
                 "Was attendance ever a concern?", "Would you rehire them?", "Is there anything else we should know?"]),
            P("Confirm dates and title only if the reference is a previous employer's HR department. Write down who you spoke to and when.")],
           e, days_ago(ctx, r, 150, 500))


def _user_line(ctx, w, e, r):
    dept = e["department"]
    team = ctx.members(dept)
    w.docx("Documents/%s cheat sheet.docx" % safe_name(ctx.lob), "%s cheat sheet" % ctx.lob,
           [P("Things I always forget.", style="Subtitle"),
            BUL(["Search by %s, not by name. There are too many people with the same name." % ctx.cust_id_label,
                 "F9 saves. Closing the window does NOT save.", "If it freezes, wait. Clicking again makes it worse.",
                 "Notes go in the notes field, not in the address line.",
                 "Print to PDF first, then print. The direct print button cuts off the last column.",
                 "Locked record means someone else has it open. Call them, do not ask IT to unlock it."]),
            P("Help desk is ext %s. For %s questions ask %s first." % (ctx.ext(ctx.helpdesk)[1:], ctx.lob, ctx.head(dept)["first"]))], e, days_ago(ctx, r, 40, 300))
    rows = []
    for i in range(r.randint(4, 7)):
        rr = ctx.rng("swap/%s/%d" % (e["sam"], i))
        a, b = rr.sample(team, 2) if len(team) > 1 else (e, e)
        d = workday(ctx.today + dt.timedelta(days=rr.randint(-40, 30)), forward=True)
        rows.append([d, a["name"], b["name"], rr.choice(["Approved", "Approved", "Asked", "Declined"])])
    w.xlsx("Documents/Shift swaps.xlsx", [sheet("Swaps", ["Date", "Giving up", "Picking up", "Status"], sorted(rows, key=lambda x: x[0]), ["date", None, None, None],
                                                pre=[["Shift swaps, %s" % dept], ["Swaps need %s to approve them" % ctx.head(dept)["first"]], []])], e, days_ago(ctx, r, 0, 6))
    w.text("Documents/training notes.txt", "\n".join([
        "%s refresher" % ctx.regs[0], "- minimum necessary: only open the records you need for the task in front of you",
        "- do not email %s information to a personal address, even your own" % ctx.cust_s, "- lock the screen (windows key + L) every time",
        "- report a mistake the same day. nobody gets in trouble for reporting", "", "new starter shadowing me next week - show them the cheat sheet", ""]),
        days_ago(ctx, r, 20, 200))


def _user_job_hunt(ctx, w, e, r):
    a = e["home_address"]
    years = max(1, ctx.today.year - int(e["hired"][:4]))
    d = days_ago(ctx, r, 4, 25)
    w.docx("Documents/Personal/%s %s resume %d.docx" % (e["first"], e["last"], ctx.today.year), "Resume",
           resume_blocks(ctx, r, e["name"], e["title"], e["department"], a["city"], a["state"], e["mobile"], years), e, d,
           show_title=False, header_text="", footer_text="")
    target = ctx.business(r)
    role_name = "Senior %s" % re.sub(r"^(Senior|Lead) ", "", e["title"])
    w.docx("Documents/Personal/Cover letter %s.docx" % safe_name(target), "Cover letter", letter(
        d + dt.timedelta(days=2), ["Hiring Manager", target], "Dear Hiring Manager,",
        ["I am writing to apply for the %s position. I have spent the last %d year%s as %s at %s, and I am ready for more responsibility than "
         "my current role can offer." % (role_name, years, "" if years == 1 else "s", e["title"], ctx.name),
         "I would be glad to talk at a time that suits you. Please use my personal phone, %s, rather than my work number." % e["mobile"]],
        e["name"], "", signed=False), e, d + dt.timedelta(days=2), show_title=False, header_text="", footer_text="")
    w.text("Documents/Personal/applications.txt", "\n".join([
        "%s - %s - applied %s - phone screen done, waiting" % (target, role_name, (d + dt.timedelta(days=2)).strftime("%m/%d")),
        "%s - similar role - applied %s - nothing yet" % (ctx.business(r), (d + dt.timedelta(days=5)).strftime("%m/%d")),
        "recruiter from %s called, call back AFTER 5 from the car" % ctx.business(r), "", "do not use work email for any of this", ""]),
        min(ctx.today, d + dt.timedelta(days=6)))


def build_user_documents(co, builder, out_dir, secrets_path=None, alias=True):
    """Write a Documents / Desktop / Downloads tree for everyone who has a workstation.

    Layout: ``out_dir/<workstation>/<sam>/...``. With ``alias`` each profile can also be reached as ``out_dir/<sam>``
    (a relative symbolic link). Planted credentials are returned and merged into ``secrets.json`` in the parent of
    ``out_dir`` (or ``secrets_path``; pass False to skip the file)."""
    ctx = Ctx(co, builder)
    out = Out(out_dir)
    sec = Secrets("user_documents")
    seated = sorted((e for e in ctx.emps if e.get("workstation")), key=lambda e: e["workstation"])
    hunters = [e for e in seated if not e["is_executive"] and e.get("persona") in ("finance", "line", "hr", "helpdesk")]
    hunter = ctx.rng("userdocs/hunter").choice(hunters) if hunters else None
    users = {}
    for e in seated:
        prefix = "%s/%s" % (e["workstation"], e["sam"])
        w = Writer(ctx, out, prefix)
        r = ctx.rng("userdocs/" + e["sam"])
        persona = e.get("persona")
        _user_common(ctx, w, e, r)
        if persona == "sysadmin":
            _user_sysadmin(ctx, w, e, r, sec)
        elif persona == "helpdesk" or e.get("is_it"):
            _user_helpdesk(ctx, w, e, r)
        if persona in ("finance", "cfo") or e["department"] == "Finance":
            _user_finance(ctx, w, e, r)
        if e["is_executive"]:
            _user_executive(ctx, w, e, r)
        if persona == "hr" or (e["department"] == "Human Resources" and not e["is_executive"]):
            _user_hr(ctx, w, e, r)
        if persona == "line" or not (e["is_executive"] or e.get("is_it") or e["department"] in ("Finance", "Human Resources")):
            _user_line(ctx, w, e, r)
        if e is hunter:
            _user_job_hunt(ctx, w, e, r)
        users[e["sam"]] = {"workstation": e["workstation"], "path": prefix,
                           "files": sum(1 for rel in out.when if rel.startswith(prefix + "/"))}
    if alias and out.root is not None:
        for sam, u in users.items():
            link = out.root / sam
            try:
                if link.is_symlink():
                    link.unlink()
                if not link.exists():
                    os.symlink(u["path"], str(link), target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
    out.finish()
    if secrets_path is None:
        secrets_path = out.root.parent / "secrets.json"
    summary = out.stats()
    summary.update({"out_dir": str(out.root), "users": users, "secrets": sec.items,
                    "secrets_file": write_secrets(secrets_path, "user_documents", sec.items, co)})
    return summary


# ============================================================================ portal uploads
UPLOAD_SOURCES = [("Mobile Scanner", "Mobile Scanner PDF 3.1"), ("Scan to PDF", "MFP Scan Module 2.4"),
                  ("Microsoft Word", "Microsoft Word for Microsoft 365"), ("Print to PDF", "Print to PDF 10.0")]
UPLOAD_INSURERS = ["Great Plains Mutual", "Harbor Point Insurance", "Tri-State Casualty", "Evergreen Assurance", "Summit Guaranty"]
VEHICLES = ["2019 Honda CR-V", "2021 Toyota Camry", "2017 Ford F-150", "2020 Subaru Outback", "2018 Chevrolet Equinox", "2022 Hyundai Tucson"]

# Document types that share a layout. Each entry: kind, who issued it ("company", "customer" or "third"), an opening
# line and the labelled details. Placeholders are filled from the customer record and a few invented particulars.
UPLOAD_SPECS = {
    "Medical records release": ("form", "company", "I authorize {company} to release the health information described below.",
                                [("Patient", "{person}"), ("Date of birth", "{dob}"), ("Release to", "{biz}, fax {phone2}"),
                                 ("Records", "Office notes, laboratory results and imaging reports from {date1} to {date2}"),
                                 ("Purpose", "Continuing care"), ("Expires", "One year from the date signed")]),
    "Advance directive": ("form", "customer", "I, {person}, being of sound mind, make this declaration to be followed if I am unable to take part in decisions about my care.",
                          [("Health care agent", "{person2}, {phone2}"), ("Alternate agent", "{person3}"),
                           ("Life-sustaining treatment", "I do not want treatment that would only prolong dying"), ("Organ donation", "Yes"),
                           ("Witnesses", "{person4} and {person5}")]),
    "Referral letter": ("letter", "third", "I am referring {person} (date of birth {dob}) to your practice for evaluation and treatment.",
                        [("Reason for referral", "{item}"), ("Relevant history", "Symptoms for about {n} weeks. No known drug allergies on file."),
                         ("Insurance", "{insurer_field}"), ("Requested", "Evaluate and treat. Please send your findings to this office.")]),
    "Health and medication form": ("form", "company", "Please complete one form for each participant and return it before the first day.",
                                   [("Participant", "{person}"), ("Date of birth", "{dob}"), ("Emergency contact", "{person2}, {phone2}"),
                                    ("Allergies", "{allergy}"), ("Medications", "None taken during program hours"), ("Physician", "{person3}, {phone3}")]),
    "Immunization record": ("report", "third", "Immunization history for {person}, date of birth {dob}.",
                            [("Tdap", "{date1}"), ("MMR, 2 doses", "Complete"), ("Varicella", "Complete"), ("Hepatitis B, 3 doses", "Complete"), ("Influenza", "{date2}")]),
    "Medical necessity certificate": ("form", "third", "I certify that the service described below is medically necessary for {person}.",
                                      [("Member ID", "{ref}"), ("Diagnosis", "On file with the treating provider"), ("Service", "{item}"),
                                       ("Duration of need", "{n} months"), ("Treating provider", "{person2}")]),
    "Custody or guardianship order": ("form", "third", "IT IS ORDERED that {person} is appointed guardian of the minor named below, with authority to consent to enrollment and care.",
                                      [("Case number", "{ref}"), ("Minor", "{person3}"), ("Guardian", "{person}"), ("Entered", "{date1}"), ("Judge", "Hon. {person2}")]),
    "Previous school transcript": ("report", "third", "Official transcript for {person}.",
                                   [("English", "B+"), ("Mathematics", "A-"), ("Science", "B"), ("Social studies", "A"), ("Cumulative GPA", "3.{n}")]),
    "Financial aid application": ("form", "company", "Household information for the coming academic year.",
                                  [("Applicant", "{person}"), ("Household size", "{n}"), ("Adjusted gross income", "{income}"),
                                   ("Tax ID", "{tin}"), ("Aid requested", "{amount}")]),
    "Signed enrollment contract": ("agreement", "company", "Enrollment agreement for the coming year.",
                                   [("Student or participant", "{person}"), ("Start date", "{date2}"), ("Tuition and fees", "{amount2}"), ("Payment plan", "Ten monthly installments")]),
    "Signed lease": ("agreement", "company", "Residential lease agreement.",
                     [("Tenant", "{name}"), ("Premises", "{street}, {city}, {state}"), ("Term", "12 months beginning {date1}"), ("Monthly rent", "{rent}"),
                      ("Security deposit", "{rent}")]),
    "Pet addendum": ("agreement", "company", "Addendum to the lease permitting one pet on the premises.",
                     [("Tenant", "{name}"), ("Pet", "Dog, {n}0 lb, spayed"), ("Pet deposit", "$300.00"), ("Monthly pet rent", "$35.00")]),
    "Move-in condition form": ("form", "company", "Condition of the premises at move-in, as inspected by the tenant.",
                               [("Tenant", "{name}"), ("Unit", "{street}"), ("Living room", "Good. Small scuff on the wall by the window."),
                                ("Kitchen", "Good. Burner drip pans worn."), ("Bathroom", "Good"), ("Keys received", "2 door, 1 mailbox")]),
    "Notice to vacate": ("form", "customer", "Please accept this as my written notice that I will vacate the premises.",
                         [("Tenant", "{name}"), ("Premises", "{street}, {city}, {state}"), ("Move-out date", "{date2}"), ("Forwarding address", "To follow"), ("Phone", "{phone}")]),
    "Renters insurance declaration": ("report", "third", "Renters policy declarations.",
                                      [("Named insured", "{name}"), ("Policy number", "{ref}"), ("Insured location", "{street}, {city}, {state}"),
                                       ("Personal property", "$30,000"), ("Liability", "$100,000"), ("Policy period", "{date1} to {date2}")]),
    "Proof of address": ("report", "third", "Service statement.",
                         [("Account holder", "{name}"), ("Service address", "{street}, {city}, {state} {zip}"), ("Account number", "{ref}"),
                          ("Statement date", "{date1}"), ("Amount due", "{small}")]),
    "Rental waiver": ("form", "company", "I accept responsibility for the equipment described below while it is in my care.",
                      [("Customer", "{name}"), ("Equipment", "{item}"), ("Out", "{date1}"), ("Due back", "{date2}"), ("Damage waiver", "Declined")]),
    "Engagement letter": ("agreement", "company", "This letter confirms the terms on which we will act for you.",
                          [("Client", "{name}"), ("Scope", "{item}"), ("Fees", "As set out in our current fee schedule"), ("Retainer", "{amount}"),
                           ("Responsible", "{staff}")]),
    "Contract or agreement": ("agreement", "customer", "Agreement provided for review.",
                              [("Parties", "{name} and {biz}"), ("Subject", "{item}"), ("Effective", "{date1}"), ("Value", "{amount2}")]),
    "Power of attorney": ("form", "customer", "I, {person}, appoint the person named below as my attorney-in-fact to act for me in the matters listed.",
                          [("Agent", "{person2}, {city}, {state}"), ("Powers", "Banking, real property, tax matters, legal claims"), ("Effective", "Immediately, durable"),
                           ("Notary", "{person3}, commission expires {date2}")]),
    "Discovery production": ("letter", "third", "Enclosed is our client's production in response to your first request for production of documents.",
                             [("Matter", "{name} v. {biz}"), ("Bates range", "{bates}"), ("Volume", "{n} PDF files"),
                              ("Designation", "Confidential under the protective order"), ("Privilege log", "To follow within 14 days")]),
    "Master services agreement": ("agreement", "company", "Master services agreement.",
                                  [("Customer", "{name}"), ("Effective date", "{date1}"), ("Initial term", "36 months"), ("Payment terms", "Net 30"),
                                   ("Liability cap", "Fees paid in the prior 12 months")]),
    "Statement of work": ("agreement", "company", "Statement of work under the master services agreement.",
                          [("Customer", "{name}"), ("Services", "{item}"), ("Start", "{date1}"), ("Estimated fees", "{amount2}"), ("Project lead", "{staff}")]),
    "Order form": ("agreement", "company", "Order form.",
                   [("Customer", "{name}"), ("Product or service", "{item}"), ("Term", "12 months from {date1}"), ("Fees", "{amount2}"), ("Billing contact", "{person}, {email}")]),
    "Security questionnaire": ("form", "customer", "Vendor security questionnaire. Please answer every question and return it to the requester.",
                               [("Requested by", "{name}"), ("Encryption in transit", "Yes / No"), ("Multi-factor authentication for administrators", "Yes / No"),
                                ("Independent audit in the last 12 months", "Yes / No"), ("Breach notification window", "______ hours"), ("Return by", "{date2}")]),
    "SOC 2 report request": ("letter", "customer", "As part of our annual vendor review, please send us your most recent SOC 2 Type II report and bridge letter.",
                             [("Requested by", "{person}, {name}"), ("Needed by", "{date2}"), ("Non-disclosure agreement", "Already in place"), ("Send to", "{email}")]),
    "Network diagram": ("transmittal", "customer", "Network documentation supplied for the onboarding project.",
                        [("File", "network-overview-v{n}.vsdx"), ("Sites", "{n} locations"), ("Prepared by", "{person}"), ("Confidentiality", "Customer confidential")]),
    "Onboarding checklist": ("form", "company", "Customer onboarding checklist.",
                             [("Customer", "{name}"), ("Primary contact", "{person}, {email}"), ("Billing details received", "Yes"),
                              ("Kickoff call", "{date1}"), ("Access provisioned", "Pending")]),
    "Purchase order": ("commerce", "customer", "Purchase order", [("Vendor", "{company}"), ("Ship to", "{street}, {city}, {state} {zip}"), ("Terms", "{terms}"), ("Buyer", "{person}")]),
    "Bill of lading": ("commerce", "third", "Straight bill of lading", [("Shipper", "{name}, {city}, {state}"), ("Consignee", "{biz}, {city2}"), ("Carrier", "{company}"), ("Pro number", "{ref}")]),
    "Rate confirmation": ("commerce", "company", "Rate confirmation", [("Customer", "{name}"), ("Pick up", "{city}, {state} on {date1}"), ("Deliver", "{city2} on {date2}"), ("Equipment", "53 ft dry van")]),
    "Signed proof of delivery": ("commerce", "company", "Proof of delivery", [("Consignee", "{name}"), ("Delivered", "{date1}"), ("Received by", "{person}"), ("Exceptions", "None noted")]),
    "Signed delivery ticket": ("commerce", "company", "Delivery ticket", [("Customer", "{name}"), ("Delivered to", "{street}, {city}"), ("Date", "{date1}"), ("Received by", "{person}")]),
    "Scale ticket": ("commerce", "third", "Scale ticket", [("Customer", "{name}"), ("Ticket", "{ref}"), ("Gross", "{n}8,420 lb"), ("Tare", "{n}1,160 lb"), ("Date", "{date1}")]),
    "Customs paperwork": ("commerce", "third", "Commercial invoice for customs", [("Exporter", "{biz}"), ("Importer of record", "{name}"), ("Country of origin", "Canada"), ("Entry number", "{ref}")]),
    "Receipt": ("commerce", "third", "Receipt", [("Sold to", "{name}"), ("Date", "{date1}"), ("Paid by", "{cardbrand} ending {card4}")]),
    "Return authorization": ("form", "company", "Return merchandise authorization.",
                             [("Customer", "{name}"), ("RMA number", "{ref}"), ("Item", "{item}"), ("Reason", "Not as expected"), ("Return by", "{date2}")]),
    "Return shipping label": ("form", "company", "Prepaid return label. Attach to the outside of the package.",
                              [("From", "{name}, {street}, {city}, {state} {zip}"), ("To", "{company} Returns, {hq}"), ("Tracking", "1Z{ref}"), ("RMA", "{ref2}")]),
    "Warranty claim photos": ("transmittal", "customer", "Photos submitted in support of a warranty claim.",
                              [("Photo 1", "Overall view of the item"), ("Photo 2", "Close view of the fault"), ("Photo 3", "Serial number plate"), ("Purchased", "{date1}")]),
    "Photos of damage": ("transmittal", "customer", "Photos submitted in support of a claim.",
                         [("Photo 1", "Front of the property, taken from the street"), ("Photo 2", "Damaged area, wide"), ("Photo 3", "Damaged area, close"),
                          ("Photo 4", "Contractor's estimate, page 1"), ("Date of loss", "{date1}")]),
    "Proof of loss": ("form", "customer", "Sworn statement in proof of loss.",
                      [("Insured", "{name}"), ("Policy number", "{ref}"), ("Date of loss", "{date1}"), ("Cause", "Water damage from a burst supply line"),
                       ("Amount claimed", "{amount2}")]),
    "Declarations page": ("report", "third", "Policy declarations.",
                          [("Named insured", "{name}"), ("Policy number", "{ref}"), ("Policy period", "{date1} to {date2}"), ("Coverage A", "$312,000"),
                           ("Deductible", "$1,000"), ("Annual premium", "{amount}")]),
    "Agency of record letter": ("letter", "customer", "Please accept this letter as notice that we have appointed {company} as our exclusive agent of record for the policies listed.",
                                [("Insured", "{name}"), ("Policies", "All commercial lines"), ("Effective", "{date1}"), ("Signed by", "{person}")]),
    "Certificate of insurance": ("report", "third", "Certificate of liability insurance. This certificate is issued as a matter of information only.",
                                 [("Insured", "{name}"), ("Certificate holder", "{company}"), ("General liability", "$1,000,000 each occurrence"),
                                  ("Workers compensation", "Statutory"), ("Policy period", "{date1} to {date2}")]),
    "Contractor license and insurance": ("report", "third", "License verification.",
                                         [("Licensee", "{name}"), ("License number", "{ref}"), ("Classification", "General contractor"), ("Status", "Active"), ("Expires", "{date2}")]),
    "Lien waiver": ("form", "customer", "Conditional waiver and release on progress payment.",
                    [("Claimant", "{name}"), ("Project", "{street}, {city}"), ("Through date", "{date1}"), ("Payment amount", "{amount2}")]),
    "Change order": ("agreement", "company", "Change order.",
                     [("Project", "{street}, {city}"), ("Owner", "{name}"), ("Change", "{item}"), ("Added cost", "{amount}"), ("Added time", "{n} working days")]),
    "Change order request": ("form", "customer", "Request for a change to the agreed scope.",
                             [("Project", "{street}, {city}"), ("Requested by", "{person}"), ("Change", "{item}"), ("Needed by", "{date2}")]),
    "Signed subcontract": ("agreement", "company", "Subcontract agreement.",
                           [("Subcontractor", "{name}"), ("Project", "{street}, {city}"), ("Scope", "{item}"), ("Subcontract sum", "{amount2}"), ("Retainage", "10%")]),
    "Schedule of values": ("commerce", "customer", "Schedule of values", [("Project", "{street}, {city}"), ("Contractor", "{name}"), ("Application", "{n}")]),
    "Construction drawings": ("transmittal", "customer", "Drawing transmittal.",
                              [("A-101", "Floor plan"), ("A-201", "Exterior elevations"), ("S-101", "Foundation plan"), ("E-101", "Electrical plan"), ("Issued", "{date1}, for permit")]),
    "Site plan": ("transmittal", "customer", "Site plan transmittal.",
                  [("Sheet", "C-100 Site plan, scale 1 inch = 20 feet"), ("Parcel", "{ref}"), ("Prepared by", "{biz}"), ("Dated", "{date1}")]),
    "Septic design report": ("report", "third", "On-site wastewater system design summary.",
                             [("Owner", "{name}"), ("Site", "{street}, {city}"), ("Design flow", "{n}50 gallons per day"), ("Soil type", "Silt loam"), ("Permit", "{ref}")]),
    "Safety program": ("transmittal", "customer", "Company safety program, submitted for prequalification.",
                       [("Company", "{name}"), ("Sections", "Hazard communication, fall protection, incident reporting"), ("Revision date", "{date1}"), ("Safety contact", "{person}, {phone}")]),
    "Engineering drawing": ("transmittal", "customer", "Drawing release.",
                            [("Drawing number", "{ref}"), ("Revision", "C"), ("Title", "{item}"), ("Tolerances", "Per drawing"), ("Released by", "{person}")]),
    "3D model (STEP)": ("transmittal", "customer", "Model release. The STEP file is attached separately.",
                        [("File", "{ref}_revC.step"), ("Part", "{item}"), ("Units", "Millimeters"), ("Controlled by", "Drawing {ref} revision C")]),
    "Quality flowdown requirements": ("form", "customer", "The following quality requirements apply to every purchase order placed with {company}.",
                                      [("Customer", "{name}"), ("Quality system", "{quality}"), ("Certificate of conformance", "Required with each shipment"),
                                       ("Record retention", "10 years"), ("Right of access", "Customer and regulatory agencies")]),
    "Supplier corrective action request": ("form", "customer", "A nonconformance was found at receiving inspection. Please respond within 10 working days.",
                                           [("Issued by", "{name}"), ("Request number", "{ref}"), ("Part", "{item}"), ("Quantity rejected", "{n}4"),
                                            ("Defect", "Dimension out of tolerance"), ("Response due", "{date2}")]),
    "Certificate of analysis": ("report", "third", "Certificate of analysis.",
                                [("Product", "{item}"), ("Lot", "{ref}"), ("Moisture", "11.{n}%"), ("Protein", "12.{n}%"), ("Result", "Meets specification")]),
    "Organic certificate": ("report", "third", "Organic certificate. The operation named below is certified to the USDA organic regulations.",
                            [("Operation", "{name}"), ("Certificate number", "{ref}"), ("Scope", "Crops, handling"), ("Effective", "{date1}"), ("Anniversary", "{date2}")]),
    "Food safety audit report": ("report", "third", "Food safety audit summary.",
                                 [("Facility", "{name}, {city}, {state}"), ("Audit date", "{date1}"), ("Score", "9{n}%"), ("Major findings", "None"), ("Minor findings", "{n}")]),
    "Signed delivery contract": ("agreement", "company", "Delivery contract.",
                                 [("Seller", "{name}"), ("Commodity", "{item}"), ("Quantity", "{n},000 bushels"), ("Delivery period", "{date1} to {date2}"), ("Price", "As posted on the date of delivery")]),
    "Signed timesheet": ("commerce", "customer", "Timesheet", [("Worker", "{person2}"), ("Client", "{name}"), ("Week ending", "{date1}"), ("Approved by", "{person}")]),
    "Status report": ("report", "company", "Project status report.",
                      [("Client", "{name}"), ("Period", "{date1} to {date2}"), ("Overall status", "On track"), ("Budget used", "{n}2%"), ("Next milestone", "{item}")]),
    "Deliverable": ("transmittal", "company", "Deliverable transmittal.",
                    [("Client", "{name}"), ("Deliverable", "{item}"), ("Version", "1.{n}"), ("Delivered", "{date1}"), ("Acceptance due", "{date2}")]),
    "Creative brief": ("form", "customer", "Creative brief.",
                       [("Client", "{name}"), ("Campaign", "{item}"), ("Audience", "Adults 25 to 54 in the {city} area"), ("Flight dates", "{date1} to {date2}"), ("Budget", "{amount2}")]),
    "Signed insertion order": ("agreement", "company", "Insertion order.",
                               [("Advertiser", "{name}"), ("Placement", "{item}"), ("Flight", "{date1} to {date2}"), ("Net cost", "{amount2}"), ("Cancellation", "14 days written notice")]),
    "Affidavit of performance": ("form", "company", "We certify that the advertising described below ran as ordered.",
                                 [("Advertiser", "{name}"), ("Order", "{ref}"), ("Spots aired", "{n}8 of {n}8"), ("Flight", "{date1} to {date2}")]),
    "Political advertising disclosure form": ("form", "customer", "Disclosure required for political advertising.",
                                              [("Sponsor", "{name}"), ("Treasurer", "{person}"), ("Candidate or issue", "Local ballot measure"), ("Address", "{street}, {city}, {state} {zip}")]),
    "Event contract": ("agreement", "company", "Event contract.",
                       [("Client", "{name}"), ("Event date", "{date2}"), ("Guests", "{n}0"), ("Minimum spend", "{amount2}"), ("Deposit received", "{amount}")]),
    "Group rooming list": ("commerce", "customer", "Group rooming list", [("Group", "{name}"), ("Arrival", "{date1}"), ("Departure", "{date2}"), ("Contact", "{person}, {phone}")]),
    "Event sponsorship form": ("form", "company", "Sponsorship commitment.",
                               [("Sponsor", "{name}"), ("Level", "Gold"), ("Amount", "{amount2}"), ("Recognition name", "{name}"), ("Contact", "{person}, {email}")]),
    "Matching gift form": ("form", "third", "Employee matching gift request.",
                           [("Employee", "{person}"), ("Employer", "{biz}"), ("Gift amount", "{amount}"), ("Gift date", "{date1}"), ("Recipient", "{company}")]),
    "Pledge agreement": ("agreement", "company", "Pledge agreement.",
                         [("Donor", "{name}"), ("Total pledge", "{amount2}"), ("Schedule", "Five equal annual payments beginning {date2}"), ("Designation", "Unrestricted")]),
    "Grant agreement": ("agreement", "company", "Grant agreement.",
                        [("Grantee or funder", "{name}"), ("Purpose", "{item}"), ("Amount", "{amount2}"), ("Grant period", "{date1} to {date2}"), ("Reports due", "Annually")]),
    "Service application": ("form", "company", "Application for service.",
                            [("Applicant", "{name}"), ("Service address", "{street}, {city}, {state} {zip}"), ("Tax ID", "{tin}"), ("Phone", "{phone}"),
                             ("Start service", "{date2}"), ("Deposit", "{small}")]),
    "Solar interconnection agreement": ("agreement", "company", "Interconnection agreement for customer-owned generation.",
                                        [("Customer", "{name}"), ("Site", "{street}, {city}"), ("System size", "{n}.4 kW DC"), ("Installer", "{biz}"), ("Net metering", "Yes")]),
    "Proof of ownership or lease": ("report", "third", "Property record summary.",
                                    [("Owner of record", "{name}"), ("Property", "{street}, {city}, {state}"), ("Parcel", "{ref}"), ("Recorded", "{date1}")]),
    "Proof of ownership": ("report", "third", "Certificate of title.",
                           [("Owner", "{name}"), ("Vehicle", "{vehicle}"), ("VIN", "{vin}"), ("Title number", "{ref}"), ("Issued", "{date1}"), ("Liens", "None")]),
    "Trade-in appraisal": ("report", "company", "Trade-in appraisal.",
                           [("Customer", "{name}"), ("Vehicle", "{vehicle}"), ("VIN", "{vin}"), ("Mileage", "{n}8,214"), ("Condition", "Average"), ("Appraised value", "{amount2}")]),
    "Credit application": ("form", "company", "Application for credit.",
                           [("Applicant", "{name}"), ("Tax ID", "{tin}"), ("Address", "{street}, {city}, {state} {zip}"), ("Annual income or revenue", "{income}"),
                            ("Bank reference", "{bank}, account ending {acct4}"), ("Credit requested", "{amount2}")]),
    "Loan application": ("form", "company", "Loan application.",
                         [("Applicant", "{name}"), ("Tax ID", "{tin}"), ("Date of birth", "{dob}"), ("Address", "{street}, {city}, {state} {zip}"),
                          ("Annual income", "{income}"), ("Amount requested", "{amount2}"), ("Purpose", "{item}")]),
    "Signed application": ("form", "company", "Application.",
                           [("Applicant", "{name}"), ("Tax ID", "{tin}"), ("Date of birth", "{dob}"), ("Address", "{street}, {city}, {state} {zip}"),
                            ("Phone", "{phone}"), ("Requested", "{item}")]),
    "Signature card": ("form", "third", "Account signature card.",
                       [("Account title", "{name}"), ("Account number", "{acct}"), ("Tax ID", "{tin}"), ("Authorized signer", "{person}"), ("Opened", "{date1}")]),
    "Stock transfer form": ("form", "customer", "Stock power. For value received, the undersigned transfers the shares described below.",
                            [("Transferor", "{name}"), ("Tax ID", "{tin}"), ("Issuer", "{biz}"), ("Shares", "{n}00 common"), ("Transferee", "{person2}"),
                             ("Medallion guarantee", "{bank}")]),
    "Cargo claim form": ("form", "customer", "Claim for loss or damage to freight.",
                         [("Claimant", "{name}"), ("Pro number", "{ref}"), ("Delivery date", "{date1}"), ("Description", "{n} cartons crushed, contents damaged"),
                          ("Amount claimed", "{amount2}")]),
}
UPLOAD_ITEMS = ["Replacement of main panel", "Phase 2 site work", "Spring campaign", "Annual review", "Bracket, mounting, left", "Housing assembly",
                "Kitchen remodel", "Winter wheat, No. 2", "Website refresh", "Quarterly filing", "Equipment purchase", "Working capital"]


def _upload_facts(ctx, r, c, when):
    a = c.get("address") or ctx.hq
    person = ("%s %s" % (c.get("first") or "", c.get("last") or "")).strip() or c["display_name"]
    f = c.get("fields") or {}
    dob = dt.date.fromisoformat(c["dob"]) if c.get("dob") else dt.date(r.randint(1955, 1995), r.randint(1, 12), r.randint(1, 28))
    items = ctx.p["portal"].get("invoice", {}).get("items") or [{"desc": "Services", "min": 100, "max": 900}]
    it = r.choice(items)
    card = c.get("card") or {}
    d1 = workday(when - dt.timedelta(days=r.randint(5, 200)))
    staff = f.get("account_manager") or f.get("responsible_attorney") or f.get("primary_physician") or ctx.pick(r, executives=False)["name"]
    return {
        "name": c["display_name"], "person": person, "first": c.get("first") or person.split()[0], "last": c.get("last") or person.split()[-1],
        "org": c.get("company_name") or "", "street": a["street"], "city": a["city"], "state": a["state"], "zip": a["zip"],
        "phone": c.get("phone", ""), "email": c.get("email", ""), "tin": c.get("tax_id") or ctx.ssn(r), "dob": us_date(dob), "dob_date": dob,
        "custno": c.get("customer_no", ""), "company": ctx.name, "legal": ctx.legal, "portal": ctx.p["portal"]["name"],
        "hq": "%s, %s, %s %s" % (ctx.hq["street"], ctx.hq["city"], ctx.hq["state"], ctx.hq["zip"]),
        "person2": ctx.person(r), "person3": ctx.person(r), "person4": ctx.person(r), "person5": ctx.person(r),
        "phone2": ctx.phone(r), "phone3": ctx.phone(r), "biz": ctx.business(r), "biz2": ctx.business(r), "city2": "%s, %s" % (r.choice(ctx.offices), ctx.hq["state"]),
        "date1": us_date(d1), "date2": us_date(d1 + dt.timedelta(days=r.choice([30, 60, 90, 180, 365]))), "d1": d1, "today": us_date(when), "when": when,
        "rent": usd(r.randrange(850, 2650, 5)), "amount": usd(round(r.uniform(it["min"], it["max"]), 2)), "amount2": usd(r.randrange(1800, 96000, 50)), "small": usd(round(r.uniform(38, 240), 2)),
        "income": usd0(r.randrange(38000, 240000, 500)), "item": it["desc"] if r.random() < 0.6 else r.choice(UPLOAD_ITEMS), "n": str(r.randint(2, 9)),
        "ref": "%s%06d" % (r.choice(["", "A", "R", "K", "TX"]), r.randint(100000, 999999)), "ref2": "%05d" % r.randint(10000, 99999),
        "bates": "%s%06d to %s%06d" % ("PROD", 1, "PROD", r.randint(180, 4200)), "terms": f.get("payment_terms") or "Net 30",
        "quality": f.get("quality_requirements") or "ISO 9001", "allergy": f.get("allergies") or "None known", "staff": staff,
        "insurer_field": "%s, member ID %s" % (f.get("insurance_provider") or r.choice(UPLOAD_INSURERS), f.get("insurance_member_id") or "on file"),
        "insurer": f.get("insurance_provider") if f.get("insurance_provider") not in (None, "", "Self-pay") else r.choice(UPLOAD_INSURERS),
        "member_id": f.get("insurance_member_id") or "MBR-%010d" % r.randint(0, 10 ** 10 - 1), "pcp": f.get("primary_physician") or "",
        "bank": r.choice(ctx.other_banks), "routing": ctx.routing(r), "acct": "%d" % r.randint(10 ** 9, 10 ** 11), "vehicle": r.choice(VEHICLES),
        "vin": "".join(r.choice("ABCDEFGHJKLMNPRSTUVWXYZ0123456789") for _ in range(17)),
        "cardbrand": card.get("brand", "Visa"), "cardnum": card.get("number", ""), "cardexp": card.get("exp", ""), "card4": (card.get("number") or "0000")[-4:],
    }


def _fill(text, f):
    try:
        return text.format(**f)
    except (KeyError, IndexError, ValueError):
        return text


def _upload_blocks(ctx, r, doc_type, c, when):
    """(title, blocks, issuer, author) for one uploaded document. Issuer is "company", "customer" or a third-party name."""
    f = _upload_facts(ctx, r, c, when)
    f["acct4"] = f["acct"][-4:]
    t = doc_type.lower()
    upper_name = "%s, %s" % (f["last"].upper(), f["first"].upper())
    dob = f["dob_date"]
    sig_customer = SIG([{"name": f["person"], "title": f["org"] or "", "date": f["today"], "signed": True}])
    state_name = STATE_NAMES.get(f["state"], f["state"])

    if re.search(r"driver|photo id", t):
        issued = when - dt.timedelta(days=r.randint(200, 1300))
        number = "%s%s%06d" % (r.choice("ABCDEFGHJKLMNPRSTUVWXY"), r.choice("ABCDEFGHJKLMNPRSTUVWXY"), r.randint(0, 999999))
        kind = "DRIVER LICENSE" if "driver" in t or r.random() < 0.8 else "IDENTIFICATION CARD"
        return doc_type, [CARD("%s  %s" % (state_name.upper(), kind),
                               [("No.", number), ("Class", "D"), ("Name", upper_name), ("DOB", us_date(dob)), ("Address", f["street"]),
                                ("City", "%s, %s %s" % (f["city"], f["state"], f["zip"])), ("Issued", us_date(issued)),
                                ("Expires", us_date(dt.date(issued.year + 4, dob.month, min(dob.day, 28)))),
                                ("Height", "%d ft %d in" % (r.choice([5, 5, 5, 6]), r.randint(0, 11))), ("Eyes", r.choice(["BRN", "BLU", "GRN", "HAZ"])),
                                ("Restrictions", r.choice(["None", "None", "Corrective lenses"])), ("Organ donor", r.choice(["Yes", "No"]))], width=0.9),
                          P("Front of card.", size=8)], "customer", f["person"]
    if "passport" in t:
        issued = when - dt.timedelta(days=r.randint(200, 3000))
        number = "%s%08d" % (r.choice("ACEX"), r.randint(0, 99999999))
        mrz = ("P<USA%s<<%s" % (f["last"].upper().replace(" ", "<"), f["first"].upper().replace(" ", "<")) + "<" * 44)[:44]
        mrz2 = ("%s<USA%s%sM%s" % (number, dob.strftime("%y%m%d"), r.randint(0, 9), dt.date(issued.year + 10, issued.month, min(issued.day, 28)).strftime("%y%m%d")) + "<" * 44)[:44]
        return doc_type, [CARD("UNITED STATES OF AMERICA  PASSPORT",
                               [("Type", "P"), ("Passport No.", number), ("Surname", f["last"].upper()), ("Given names", f["first"].upper()),
                                ("Nationality", "UNITED STATES OF AMERICA"), ("Date of birth", dob.strftime("%d %b %Y")), ("Place of birth", "%s, U.S.A." % state_name.upper()),
                                ("Date of issue", issued.strftime("%d %b %Y")), ("Date of expiration", dt.date(issued.year + 10, issued.month, min(issued.day, 28)).strftime("%d %b %Y")),
                                ("Authority", "U.S. Department of State")], width=0.95), CODE(mrz + "\n" + mrz2)], "customer", f["person"]
    if "birth certificate" in t:
        return doc_type, [P("CERTIFICATE OF LIVE BIRTH", size=16, align="center"), P("State of %s, Department of Health, Office of Vital Statistics" % state_name, align="center", size=9),
                          KV([("Name of child", f["person"]), ("Date of birth", long_date(dob)), ("Place of birth", "%s, %s" % (f["city"], state_name)),
                              ("Parent", "%s %s" % (f["person2"].split()[0], f["last"])), ("Parent", "%s %s" % (f["person3"].split()[0], f["last"])),
                              ("State file number", "%d-%06d" % (dob.year, r.randint(0, 999999))), ("Date filed", long_date(dob + dt.timedelta(days=r.randint(4, 20))))], label_width=1.8),
                          P("This is a true certification of the facts on file in this office. Issued %s." % f["today"], size=9),
                          SIG([{"name": f["person4"], "title": "State Registrar", "signed": True}])], "customer", f["person"]
    if "insurance card" in t:
        return doc_type, [CARD(f["insurer"], [("Member", f["person"]), ("Member ID", f["member_id"]), ("Group", "%06d" % r.randint(0, 999999)), ("Plan", r.choice(["PPO", "HMO", "POS"])),
                                              ("Effective", us_date(dt.date(when.year, 1, 1))), ("Primary care", f["pcp"] or "Not required"),
                                              ("Office visit", "$%d" % r.choice([20, 25, 30, 40])), ("Specialist", "$%d" % r.choice([40, 50, 60])),
                                              ("Emergency room", "$%d" % r.choice([150, 250, 300])), ("RxBIN", "%06d" % r.randint(0, 999999))],
                               footer="Member services %s. Providers: call to confirm eligibility." % f["phone2"], width=0.9), P("Front of card.", size=8)], "customer", f["person"]
    if "auto id" in t:
        return doc_type, [CARD("%s  |  AUTOMOBILE INSURANCE IDENTIFICATION CARD" % r.choice(UPLOAD_INSURERS),
                               [("Insured", f["name"]), ("Policy number", f["ref"]), ("Effective", f["date1"]), ("Expires", f["date2"]), ("Vehicle", f["vehicle"]),
                                ("VIN", f["vin"]), ("State", state_name)], footer="Keep this card in the vehicle. Claims: %s" % f["phone2"], width=0.95)], "customer", f["person"]
    if t == "w-9":
        return doc_type, [P("Form W-9", size=16), P("Request for Taxpayer Identification Number and Certification", size=10),
                          KV([("1. Name", f["name"]), ("2. Business name", f["org"] or "Not applicable"),
                              ("3. Federal tax classification", "C corporation" if f["org"] else "Individual / sole proprietor"),
                              ("5. Address", f["street"]), ("6. City, state, ZIP", "%s, %s %s" % (f["city"], f["state"], f["zip"])),
                              ("Taxpayer identification number", f["tin"])], label_width=2.6),
                          P("Under penalties of perjury, I certify that the number shown on this form is my correct taxpayer identification number, that I am not "
                            "subject to backup withholding, and that I am a U.S. citizen or other U.S. person.", size=9), sig_customer], "customer", f["person"]
    if "w-2" in t or "pay stub" in t:
        wages = r.randrange(28000, 98000, 100)
        employer, ein = f["biz"], ctx.ein(r)
        if "w-2" in t:
            rows = [["1  Wages, tips, other compensation", usd(wages)], ["2  Federal income tax withheld", usd(round(wages * 0.11, 2))],
                    ["3  Social security wages", usd(wages)], ["4  Social security tax withheld", usd(round(wages * 0.062, 2))],
                    ["5  Medicare wages and tips", usd(wages)], ["6  Medicare tax withheld", usd(round(wages * 0.0145, 2))],
                    ["16  State wages", usd(wages)], ["17  State income tax", usd(round(wages * 0.035, 2))]]
            return doc_type, [P("Form W-2  Wage and Tax Statement  %d" % (when.year - 1), size=14),
                              KV([("a  Employee's social security number", f["tin"]), ("b  Employer identification number", ein), ("c  Employer", employer),
                                  ("e  Employee", f["person"]), ("f  Address", "%s, %s, %s %s" % (f["street"], f["city"], f["state"], f["zip"]))], label_width=2.8),
                              TABLE(["Box", "Amount"], rows, widths=[4.4, 1.8]), P("Copy C, for employee's records.", size=8)], "customer", employer
        gross = round(wages / 26.0, 2)
        ded = [("Federal income tax", round(gross * 0.11, 2)), ("Social Security", round(gross * 0.062, 2)), ("Medicare", round(gross * 0.0145, 2)),
               ("State income tax", round(gross * 0.035, 2)), ("Medical", r.choice([41.0, 86.5, 112.0]))]
        net = round(gross - sum(x for _, x in ded), 2)
        return doc_type, [P(employer, size=13), P("Earnings statement", size=10),
                          KV([("Employee", f["person"]), ("SSN", "XXX-XX-%s" % f["tin"][-4:]), ("Pay period ending", f["date1"]), ("Pay frequency", "Biweekly")], label_width=1.6),
                          TABLE(["Description", "Amount"], [["Regular pay", usd(gross)]] + [[k, "-" + usd(v)] for k, v in ded] + [["Net pay", usd(net)]], widths=[4.4, 1.8], bold_last=True),
                          P("Direct deposit to account ending %s." % f["acct4"], size=9)], "customer", employer
    if "1099" in t:
        interest = "int" in t
        amt = round(r.uniform(40, 2400), 2) if interest else r.randrange(2400, 88000, 50)
        return doc_type, [P("Form 1099-%s  %d" % ("INT" if interest else "NEC", when.year - 1), size=14), P("Interest Income" if interest else "Nonemployee Compensation", size=10),
                          KV([("Payer", f["bank"] if interest else f["biz"]), ("Payer's TIN", ctx.ein(r)), ("Recipient", f["name"]), ("Recipient's TIN", f["tin"]),
                              ("Address", "%s, %s, %s %s" % (f["street"], f["city"], f["state"], f["zip"])), ("Account number", f["acct"])], label_width=1.8),
                          TABLE(["Box", "Amount"], [["1  %s" % ("Interest income" if interest else "Nonemployee compensation"), usd(amt)],
                                                    ["4  Federal income tax withheld", usd(0)]], widths=[4.4, 1.8]),
                          P("Copy B, for recipient. This is important tax information and is being furnished to the IRS.", size=8)], "customer", f["person"]
    if "k-1" in t:
        share = r.choice([5.0, 10.0, 12.5, 20.0, 25.0, 33.3, 50.0])
        income = r.randrange(4000, 180000, 100)
        return doc_type, [P("Schedule K-1 (Form 1065)  %d" % (when.year - 1), size=14), P("Partner's Share of Income, Deductions, Credits, etc.", size=10),
                          KV([("Partnership", f["biz"]), ("Partnership's EIN", ctx.ein(r)), ("Partner", f["name"]), ("Partner's TIN", f["tin"]),
                              ("Share of profit, loss and capital", "%.1f%%" % share)], label_width=2.4),
                          TABLE(["Line", "Amount"], [["1  Ordinary business income", usd(income)], ["5  Interest income", usd(round(income * 0.012, 2))],
                                                     ["19  Distributions", usd(round(income * 0.6, 2))], ["L  Ending capital account", usd(round(income * 2.4, 2))]], widths=[4.4, 1.8])], \
            "customer", f["person"]
    if "tax return" in t or "8879" in t:
        wages = r.randrange(36000, 190000, 100)
        agi = wages + r.randrange(0, 6000, 50)
        taxable = max(0, agi - 29200)
        tax = round(taxable * 0.14, 0)
        withheld = round(tax + r.uniform(-1800, 2600), 0)
        lines = [["1a  Wages, salaries, tips", usd0(wages)], ["11  Adjusted gross income", usd0(agi)], ["15  Taxable income", usd0(taxable)], ["24  Total tax", usd0(tax)],
                 ["25d  Federal income tax withheld", usd0(withheld)],
                 ["34  Refund" if withheld >= tax else "37  Amount you owe", usd0(abs(withheld - tax))]]
        if "8879" in t:
            return doc_type, [P("Form 8879  IRS e-file Signature Authorization  %d" % (when.year - 1), size=14),
                              KV([("Taxpayer", f["person"]), ("Social security number", f["tin"]), ("ERO firm", ctx.legal)], label_width=2),
                              TABLE(["Part I  Tax return information", "Amount"], lines[1:], widths=[4.4, 1.8]),
                              P("I authorize %s to enter my PIN %05d as my signature on my electronically filed income tax return." % (ctx.legal, r.randint(0, 99999)), size=9),
                              sig_customer], "company", f["person"]
        return doc_type, [P("Form 1040  U.S. Individual Income Tax Return  %d" % (when.year - 1), size=14),
                          KV([("Name", f["person"]), ("Social security number", f["tin"]), ("Filing status", r.choice(["Single", "Married filing jointly", "Head of household"])),
                              ("Home address", "%s, %s, %s %s" % (f["street"], f["city"], f["state"], f["zip"]))], label_width=2),
                          TABLE(["Line", "Amount"], lines, widths=[4.4, 1.8]), P("Page 1 of the client copy. Do not mail.", size=8)], "customer", f["person"]
    if "tax receipt" in t:
        total = r.randrange(100, 12000, 25)
        return doc_type, letter(dt.date(when.year, 1, min(28, 8 + r.randint(0, 15))), addr_lines(f["name"], {"street": f["street"], "city": f["city"], "state": f["state"], "zip": f["zip"]}),
                                "Dear %s," % (f["first"] if not f["org"] else f["person"]),
                                ["Thank you for your generosity. Our records show that you gave a total of %s to %s during %d." % (usd(total), ctx.legal, when.year - 1),
                                 "No goods or services were provided in exchange for these contributions. Please keep this letter for your tax records. Our federal tax "
                                 "identification number is %s." % ctx.ein(ctx.rng("company-ein"))], ctx.cfo["name"], ctx.cfo["title"], org=ctx.name), "company", ctx.cfo["name"]
    if "exemption certificate" in t:
        return doc_type, [P("%s Sales and Use Tax Exemption Certificate" % state_name, size=14),
                          KV([("Purchaser", f["name"]), ("Address", "%s, %s, %s %s" % (f["street"], f["city"], f["state"], f["zip"])), ("Exemption number", f["ref"]),
                              ("Seller", ctx.legal), ("Reason for exemption", r.choice(["Resale", "Nonprofit organization", "Government entity", "Agricultural production"])),
                              ("Tax ID", f["tin"])], label_width=2),
                          P("I certify that the purchases covered by this certificate are exempt for the reason stated and that the information is true and correct.", size=9),
                          sig_customer], "customer", f["person"]
    if "voided check" in t:
        number = r.randint(1021, 4980)
        return doc_type, [CARD(f["bank"], [("Account holder", f["name"]), ("Check number", "%d" % number), ("Address", f["street"]),
                                           ("City", "%s, %s %s" % (f["city"], f["state"], f["zip"])), ("Pay to the order of", "VOID"), ("Amount", "VOID"),
                                           ("Memo", "VOID"), ("Signature", "VOID")],
                               footer=":%s:   %s   %d" % (f["routing"], f["acct"], number), width=0.95),
                          P("Routing number %s. Account number %s." % (f["routing"], f["acct"]), size=9)], "customer", f["person"]
    if "statement" in t and "work" not in t:
        opening = round(r.uniform(900, 28000), 2)
        txns, bal = [], opening
        for i in range(r.randint(6, 9)):
            amt = round(r.uniform(900, 4200), 2) if i % 4 == 0 else -round(r.uniform(12, 900), 2)
            bal = round(bal + amt, 2)
            credit = ["Remote deposit", "ACH credit, customer payment", "Wire in"] if f["org"] else ["Direct deposit", "Payroll deposit"]
            debit = ["ACH debit, payroll", "Check %d" % r.randint(1021, 4980), "Card purchase", "Utility payment", "Wire out", "Loan payment"] if f["org"] else \
                ["Card purchase", "Online payment", "Check %d" % r.randint(1021, 4980), "Utility payment", "Transfer to savings", "ATM withdrawal"]
            txns.append([us_date(f["d1"] + dt.timedelta(days=3 * i + 1)), r.choice(credit if amt > 0 else debit),
                         usd(amt) if amt >= 0 else "-" + usd(-amt), usd(bal)])
        return doc_type, [P(f["bank"], size=14), P("Statement of account", size=10),
                          KV([("Account holder", f["name"]), ("Address", "%s, %s, %s %s" % (f["street"], f["city"], f["state"], f["zip"])), ("Account number", f["acct"]),
                              ("Statement period", "%s to %s" % (us_date(f["d1"]), us_date(f["d1"] + dt.timedelta(days=30)))), ("Beginning balance", usd(opening)),
                              ("Ending balance", usd(bal))], label_width=1.8),
                          TABLE(["Date", "Description", "Amount", "Balance"], txns, widths=[1.1, 3.3, 1.3, 1.3], size=9)], "customer", f["bank"]
    if re.search(r"bank draft|direct deposit|credit card authorization", t):
        card = "credit card" in t
        pairs = [("Customer", f["name"]), (ctx.cust_id_label, f["custno"])]
        if card:
            pairs += [("Card type", f["cardbrand"]), ("Card number", f["cardnum"]), ("Expires", f["cardexp"]), ("Billing ZIP", f["zip"]), ("Name on card", f["person"])]
        else:
            pairs += [("Bank", f["bank"]), ("Routing number", f["routing"]), ("Account number", f["acct"]), ("Account type", r.choice(["Checking", "Savings"]))]
        verb = "charge the card above" if card else ("deposit amounts owed to me in the account above" if "deposit" in t else "debit the account above")
        return doc_type, [P(doc_type, size=14), KV(pairs, label_width=1.8),
                          P("I authorize %s to %s. This authorization stays in effect until I cancel it in writing." % (ctx.legal, verb)), sig_customer], "company", f["person"]
    if "pleading" in t:
        other = f["biz"]
        return doc_type, [P("IN THE CIRCUIT COURT OF %s COUNTY, %s" % (f["city"].upper(), state_name.upper()), align="center"),
                          P("%s,\n          Plaintiff,\nv.\n%s,\n          Defendant." % (other.upper(), f["name"].upper())),
                          P([B("Case No. %d-CV-%05d" % (when.year, r.randint(100, 99999)))]), P([B("ANSWER AND AFFIRMATIVE DEFENSES")], align="center"),
                          NUM(["Defendant admits the allegations of paragraphs 1 through 3 of the Complaint.",
                               "Defendant denies the allegations of paragraphs 4 through 11 and demands strict proof.",
                               "The Complaint fails to state a claim upon which relief can be granted.", "The claims are barred in whole or in part by the statute of limitations."]),
                          P("Respectfully submitted on %s." % f["today"]),
                          SIG([{"name": f["staff"], "title": "Counsel for Defendant", "org": ctx.legal, "signed": True, "date": f["today"]}])], "customer", f["staff"]
    if "will or trust" in t:
        return doc_type, [P("LAST WILL AND TESTAMENT OF %s" % f["person"].upper(), size=14, align="center"),
                          P("I, %s, of %s, %s, declare this to be my will and revoke all earlier wills and codicils." % (f["person"], f["city"], state_name)),
                          NUM(["I direct that my debts and the expenses of my last illness and funeral be paid from my estate.",
                               "I give my residuary estate to %s. If that person does not survive me, I give it to my descendants who survive me, per stirpes." % f["person2"],
                               "I appoint %s as executor, to serve without bond. If that person cannot serve, I appoint %s." % (f["person2"], f["person3"])]),
                          P("Signed on %s in the presence of the witnesses named below." % f["today"]),
                          SIG([{"name": f["person"], "title": "Testator", "signed": True, "date": f["today"]},
                               {"name": f["person4"], "title": "Witness", "signed": True, "date": f["today"]}])], "customer", f["staff"]
    if "deed" in t:
        return doc_type, [P("WARRANTY DEED", size=16, align="center"),
                          P("%s, grantor, for valuable consideration, conveys and warrants to %s, grantee, the real property in %s County, %s described as:" %
                            (f["person2"], f["name"], f["city"], state_name)),
                          P("Lot %d, Block %d, %s Addition, according to the recorded plat. Parcel number %s. Commonly known as %s, %s." %
                            (r.randint(1, 40), r.randint(1, 12), r.choice(pools.BIZ_A), f["ref"], f["street"], f["city"])),
                          KV([("Recorded", f["date1"]), ("Instrument number", "%d%07d" % (f["d1"].year, r.randint(0, 9999999))), ("Transfer tax", f["small"])], label_width=1.8),
                          SIG([{"name": f["person2"], "title": "Grantor", "signed": True, "date": f["date1"]}])], "customer", f["person"]
    if "lab report" in t:
        tests = [("Glucose", r.randint(72, 128), "70-99", "mg/dL"), ("Hemoglobin A1c", round(r.uniform(4.8, 7.4), 1), "4.0-5.6", "%"), ("Total cholesterol", r.randint(140, 250), "< 200", "mg/dL"),
                 ("HDL cholesterol", r.randint(35, 80), "> 40", "mg/dL"), ("Creatinine", round(r.uniform(0.6, 1.3), 2), "0.6-1.3", "mg/dL"), ("TSH", round(r.uniform(0.5, 4.5), 2), "0.4-4.0", "mIU/L")]
        lab = (ctx.c.get("partners") or [f["biz"]])[min(1, len(ctx.c.get("partners") or [1]) - 1)]
        return doc_type, [P(lab, size=14), P("Laboratory report", size=10),
                          KV([("Patient", f["person"]), ("Date of birth", f["dob"]), (ctx.cust_id_label, f["custno"]), ("Ordering provider", f["pcp"] or f["staff"]),
                              ("Collected", f["date1"]), ("Reported", us_date(f["d1"] + dt.timedelta(days=1)))], label_width=1.6),
                          TABLE(["Test", "Result", "Reference range", "Units"], [[n, str(v), ref, u] for n, v, ref, u in r.sample(tests, 5)], widths=[2.8, 1.2, 1.6, 1.2])], "customer", lab

    spec = UPLOAD_SPECS.get(doc_type)
    if spec is None:
        spec = ("form", "customer", "Submitted to {company} through the {portal} portal.",
                [("Name", "{name}"), (ctx.cust_id_label, "{custno}"), ("Document", doc_type), ("Reference", "{ref}"), ("Date", "{today}")])
    kind, issuer, lead, pairs = spec
    pairs = [(k, _fill(v, f)) for k, v in pairs]
    lead = _fill(lead, f)
    third = f["biz"] if issuer == "third" else None
    author = ctx.pick(r, executives=False)["name"] if issuer == "company" else (third or f["person"])
    if kind == "letter":
        sender = third or f["name"]
        blocks = letter(when, [ctx.name, ctx.hq["street"], "%s, %s %s" % (ctx.hq["city"], ctx.hq["state"], ctx.hq["zip"])], "To whom it may concern,",
                        [lead, KV(pairs, label_width=1.8), "Please contact me if you need anything further."], f["person2"] if third else f["person"],
                        "" if not third else r.choice(["Office Manager", "Practice Administrator", "Associate"]), org=sender, re_line="%s, %s" % (doc_type, f["name"]))
    elif kind == "commerce":
        items = ctx.p["portal"].get("invoice", {}).get("items") or [{"desc": "Services", "min": 100, "max": 900}]
        rows, total = [], 0.0
        for it in r.sample(items, min(len(items), r.randint(2, 4))):
            qty = r.randint(1, 12)
            unit = round(r.uniform(it["min"], it["max"]) / 4, 2)
            total += qty * unit
            rows.append([it["desc"], str(qty), usd(unit), usd(qty * unit)])
        rows.append(["Total", "", "", usd(total)])
        blocks = [P("%s %s" % (lead, f["ref"]), size=14), KV([("Date", f["date1"])] + pairs, label_width=1.6),
                  TABLE(["Description", "Qty", "Rate", "Amount"], rows, widths=[3.6, 0.7, 1.2, 1.3], bold_last=True)]
        if "signed" in t or "proof" in t or "timesheet" in t:
            blocks.append(sig_customer)
    elif kind == "agreement":
        signer = ctx.pick(r, executives=False)
        blocks = [P(doc_type.replace("Signed ", "").upper(), size=14, align="center"),
                  P("%s This document is between %s and %s and is dated %s." % (lead, ctx.legal, f["name"], f["date1"])), KV(pairs, label_width=1.8),
                  P("The parties agree to the terms above and to the standard terms and conditions of %s, which are incorporated by reference." % ctx.legal, size=9),
                  SIG([{"org": ctx.legal, "name": signer["name"], "title": signer["title"], "date": f["date1"], "signed": True},
                       {"org": f["org"] or None, "name": f["person"], "title": "", "date": f["date1"], "signed": True}])]
    elif kind in ("report", "transmittal"):
        blocks = [P(doc_type if kind == "report" else doc_type + ": transmittal", size=14), P(lead), KV(pairs, label_width=1.8)]
        if kind == "report":
            blocks.append(P("Issued %s. Reference %s." % (f["date1"], f["ref2"]), size=9))
        else:
            blocks.append(P("Sent by %s, %s, on %s." % (f["person"], f["email"], f["today"]), size=9))
    else:
        blocks = [P(doc_type, size=14), P(lead), KV(pairs, label_width=2)]
        if "Yes / No" not in "".join(v for _, v in pairs):
            blocks.append(sig_customer)
    return doc_type, blocks, (third or issuer), author


def build_portal_uploads(co, builder, out_dir, doc_files):
    """Write one small PDF per uploaded document record. ``doc_files`` is the list returned by the portal seed
    builder: ``{stored_name, doc_type, customer}``, optionally with ``uploaded_at`` ("YYYY-MM-DD HH:MM:SS") to date
    the file as the portal recorded it. Files are named ``stored_name`` directly under ``out_dir``."""
    ctx = Ctx(co, builder)
    out = Out(out_dir)
    by_type = {}
    for d in doc_files or []:
        stored, doc_type, c = d["stored_name"], d["doc_type"], d["customer"]
        if stored in out.when:
            continue
        r = ctx.rng("upload/" + stored)
        try:
            joined = dt.date.fromisoformat(c.get("created") or "")
        except ValueError:
            joined = ctx.today - dt.timedelta(days=400)
        day = min(ctx.today, joined + dt.timedelta(days=r.randint(0, max(1, (ctx.today - joined).days))))
        when = dt.datetime(day.year, day.month, day.day, r.randint(7, 21), r.randint(0, 59), r.randint(0, 59))
        if d.get("uploaded_at"):  # optional: the time the portal recorded for the upload
            try:
                when = dt.datetime.strptime(str(d["uploaded_at"])[:19], "%Y-%m-%d %H:%M:%S")
                day = when.date()
            except ValueError:
                pass
        title, blocks, issuer, author = _upload_blocks(ctx, r, doc_type, c, day)
        creator, producer = r.choice(UPLOAD_SOURCES)
        a = c.get("address") or {}
        if issuer == "company":
            head = ctx.letterhead("plain")
        elif issuer == "customer":
            head = {"name": c["company_name"], "tagline": None, "style": "plain", "lines": [a.get("street", ""), "%s, %s %s" % (a.get("city", ""), a.get("state", ""), a.get("zip", "")),
                                                                                         c.get("phone", "")]} \
                if c.get("company_name") and doc_type in UPLOAD_SPECS and UPLOAD_SPECS[doc_type][0] != "agreement" else None
        else:
            head = {"name": issuer, "tagline": None, "style": "plain", "lines": []}
        data = of.pdf_bytes(title, tidy(blocks), author=author, created=when, letterhead=head, footer_text=None, header_text=None,
                            color=ctx.color if issuer == "company" else "#333333", show_title=False, page_numbers=False, creator=creator, producer=producer)
        out.put(stored, data, when)
        by_type[doc_type] = by_type.get(doc_type, 0) + 1
    out.finish()
    summary = out.stats()
    summary.update({"out_dir": str(out.root), "by_type": dict(sorted(by_type.items()))})
    return summary


# ============================================================================ off-site backups bucket
def build_cloud_backups(co, builder, out_dir, portal_sql_path=None, secrets_path=None):
    """Write the contents of the off-site backups bucket: three nightly database dumps, year-end archives of the
    Finance and HR shares, a configuration export and a README. Planted credentials are returned and merged into
    ``secrets.json`` in the parent of ``out_dir`` (or ``secrets_path``; pass False to skip the file)."""
    ctx = Ctx(co, builder)
    out = Out(out_dir)
    sec = Secrets("cloud_backups")
    w = Writer(ctx, out, "")
    today = ctx.today
    r = ctx.rng("cloud")
    admin = ctx.sysadmin
    if portal_sql_path and os.path.exists(str(portal_sql_path)):
        sql = pathlib.Path(str(portal_sql_path)).read_bytes()
        for k in range(3):
            d = today - dt.timedelta(days=k)
            name = "portal-%s.sql" % d.isoformat()
            dumped = dt.datetime(d.year, d.month, d.day, 0, 46, r.randint(10, 50))
            w.raw("db/%s.gz" % name, of.gzip_bytes(sql, dumped, name), dt.datetime(d.year, d.month, d.day, 3, r.randint(0, 4), r.randint(0, 59)))
    # year-end archives: everything on the Finance and HR shares that belongs to the last completed year
    year = ctx.fy - 1
    mem, scratch = Out(None), Secrets("scratch")
    build_finance(ctx, mem, scratch)
    build_hr(ctx, mem, scratch)
    planted = {"%s/%s" % (s["share"], s["path"]) for s in scratch.items}
    archived = min(workday(dt.date(ctx.fy, 5, r.randint(12, 22))), today - dt.timedelta(days=7))
    cutoff = dt.datetime(archived.year, archived.month, archived.day, 23, 59, 59)
    mention = re.compile(r"(?<!\d)(?:FY)?%d(?!\d)" % year)
    for dept, folder in (("Finance", "finance"), ("Human Resources", "hr")):
        share = ctx.dept_share.get(dept)
        if not share:
            continue
        rels = sorted(rel for rel in mem.when if rel.startswith(share + "/") and rel not in planted)
        picked = [rel for rel in rels if mention.search(rel) and mem.when[rel] <= cutoff] or [rel for rel in rels if mem.when[rel] <= cutoff][:12] or rels[:12]
        entries = [(rel[len(share) + 1:], mem.blobs[rel], mem.when[rel]) for rel in picked]
        stamp = dt.datetime(archived.year, archived.month, archived.day, 18, r.randint(5, 50), r.randint(0, 59))
        label = "FY%d" % year
        w.raw("%s/%s-year-end-%s.zip" % (folder, folder, label), of.zip_bytes(entries, stamp), stamp)
    # configuration export
    exports, community = _config_exports(ctx)
    cd = days_ago(ctx, r, 30, 120)
    stamp = dt.datetime(cd.year, cd.month, cd.day, 16, r.randint(0, 59), r.randint(0, 59))
    users = [[e["sam"], e["name"], e["title"], e["department"], e["email"], "TRUE"] for e in ctx.emps]
    entries = [(name, text.replace("\n", "\r\n").encode("utf-8"), stamp) for name, text in exports]
    entries.append(("ad-users.csv", of.csv_bytes(["SamAccountName", "Name", "Title", "Department", "Mail", "Enabled"], users), stamp))
    cfg_rel = "it/config-export-%s.zip" % cd.isoformat()
    w.raw(cfg_rel, of.zip_bytes(entries, stamp), stamp)
    sec.add("backups-bucket", cfg_rel, "SNMP read community of the old office firewall (invented, the device is not on the range)",
            system="fw01 SNMP", password=community, real=False, member="fw01-running-config.txt")
    made = days_ago(ctx, r, 300, 700)
    w.text("README.txt", "\n".join([
        "OFF-SITE BACKUPS: %s" % ctx.name.upper(), "Kept by %s, IT (%s)" % (admin["name"], admin["email"]), "",
        "db/        Nightly dump of the customer portal database (PostgreSQL, plain SQL, gzip). The last three nights are kept.",
        "finance/   Year-end archive from the Finance share. Added once a year, after the audit.",
        "hr/        Year-end archive from the HR share. Added once a year.",
        "it/        Exports of the firewall, switch, DNS, DHCP and Group Policy configuration, and a list of accounts.", "",
        "To restore the database:", "    gunzip -c portal-YYYY-MM-DD.sql.gz | psql -h app01 -U postgres portal", "",
        "Notes", "- The copy runs from fs01 after the nightly dump.", "- Nothing in here is encrypted. Do not hand out links to this bucket.",
        "- Clearing out old archives is a manual job. Finance wants seven years.", ""]), made, newline="\n")
    out.finish()
    if secrets_path is None:
        secrets_path = out.root.parent / "secrets.json"
    summary = out.stats()
    summary.update({"out_dir": str(out.root), "secrets": sec.items, "secrets_file": write_secrets(secrets_path, "cloud_backups", sec.items, co)})
    return summary


# ============================================================================ command line
def sample_doc_files(co, limit=60):
    """A small, repeatable list of portal uploads for trying the builders without the portal seed."""
    types = co["profile"]["portal"]["document_types"]
    out = []
    for i, c in enumerate(co["customers"][:max(0, limit)]):
        stored = hashlib.md5(("%s-%d" % (c["id"], i)).encode("utf-8")).hexdigest()[:16] + ".pdf"
        out.append({"stored_name": stored, "doc_type": types[i % len(types)], "customer": c})
    return out


_DOC_ROW = re.compile(r"^\((\d+), '((?:[^']|'')*)', '(?:[^']|'')*', '([^']+)', \d+, (?:\d+|NULL), '([^']+)'\)[,;]\s*$")


def doc_files_from_sql(co, sql_path):
    """Recover the upload list from the ``documents`` table of a portal seed, so the files match the database."""
    by_id = {c["id"]: c for c in co["customers"]}
    out, inside = [], False
    with open(str(sql_path), encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("INSERT INTO documents "):
                inside = True
                continue
            if not inside:
                continue
            m = _DOC_ROW.match(line)
            if m and int(m.group(1)) in by_id:
                out.append({"stored_name": m.group(3), "doc_type": m.group(2).replace("''", "'"), "customer": by_id[int(m.group(1))],
                            "uploaded_at": m.group(4)})
            if not m or line.rstrip().endswith(";"):
                inside = False
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m generator.docgen", description="Generate the document set for one company.json.")
    ap.add_argument("company_json")
    ap.add_argument("out_dir")
    ap.add_argument("--uploads", type=int, default=None,
                    help="how many portal uploads to write (default: every row of the documents table in portal_seed.sql "
                         "beside company.json, or 60 invented ones when there is no seed)")
    args = ap.parse_args(argv)
    src = pathlib.Path(args.company_json)
    co = json.loads(src.read_text())
    out = pathlib.Path(args.out_dir)
    sql = src.parent / "portal_seed.sql"
    sql = sql if sql.exists() else None
    builder = _make_builder(co)
    doc_files = doc_files_from_sql(co, sql) if sql else []
    if not doc_files:
        doc_files = sample_doc_files(co, 60 if args.uploads is None else args.uploads)
    elif args.uploads is not None:
        doc_files = doc_files[:max(0, args.uploads)]
    key = out / "secrets.json"
    if key.exists():
        key.unlink()
    parts = [("shares", build_shares(co, builder, out / "shares", sql, secrets_path=key)),
             ("user documents", build_user_documents(co, builder, out / "userdocs", secrets_path=key)),
             ("portal uploads", build_portal_uploads(co, builder, out / "portal-uploads", doc_files)),
             ("cloud backups", build_cloud_backups(co, builder, out / "cloud" / "backups", sql, secrets_path=key))]
    files = size = 0
    for name, res in parts:
        files += res["files"]
        size += res["bytes"]
        print("%-15s %4d files %8.2f MB  %s" % (name, res["files"], res["bytes"] / 1e6,
                                               " ".join("%s:%d" % (k or "-", v) for k, v in res["by_extension"].items())))
    print("%-15s %4d files %8.2f MB" % ("total", files, size / 1e6))
    print("planted secrets: %d, listed in %s" % (sum(len(res.get("secrets", [])) for _, res in parts), key))
    return 0


if __name__ == "__main__":
    sys.exit(main())
