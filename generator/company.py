"""Build the fictional company (people, customers, credentials, network plan) from an industry profile.

Everything is derived from a seed, so the same (industry, seed, domain) always yields the same company.
Stdlib only.
"""
import datetime as dt
import hashlib
import random
import re

from . import pools

GENERATOR_VERSION = "1.0.0"

# Fixed addressing plan. Each instance gets its own VPC, so ranges never collide between instances.
SUBNETS = {
    "dmz": "10.10.10.0/24",
    "servers": "10.10.20.0/24",
    "workstations": "10.10.30.0/24",
    "k8s": "10.10.40.0/24",
    "soc": "10.10.90.0/24",
}
HOST_CATALOG = {
    "edge01": dict(ip="10.10.10.10", subnet="dmz", os="linux", in_scope=False,
                   role="Edge reverse proxy: TLS termination and ModSecurity WAF"),
    "web01": dict(ip="10.10.10.20", subnet="dmz", os="linux", in_scope=True,
                  role="Public website and customer portal (Apache, PHP)"),
    "mail01": dict(ip="10.10.10.30", subnet="dmz", os="linux", in_scope=True,
                   role="Mail server (Postfix, Dovecot) and Roundcube webmail"),
    "dc01": dict(ip="10.10.20.10", subnet="servers", os="windows", in_scope=True,
                 role="Active Directory domain controller and DNS"),
    "ca01": dict(ip="10.10.20.11", subnet="servers", os="windows", in_scope=True,
                 role="Enterprise certificate authority (AD CS)"),
    "fs01": dict(ip="10.10.20.12", subnet="servers", os="windows", in_scope=True,
                 role="File server (department shares, backups)"),
    "iis01": dict(ip="10.10.20.13", subnet="servers", os="windows", in_scope=True,
                  role="Intranet (IIS, ASP.NET)"),
    "app01": dict(ip="10.10.20.20", subnet="servers", os="linux", in_scope=True,
                  role="Portal database (PostgreSQL), internal API, Redis"),
    "dev01": dict(ip="10.10.20.30", subnet="servers", os="linux", in_scope=True,
                  role="Source control (Gitea) and CI (Jenkins)"),
    "k8s01": dict(ip="10.10.40.10", subnet="k8s", os="linux", in_scope=True,
                  role="Kubernetes (k3s) running line-of-business services"),
    "siem01": dict(ip="10.10.90.10", subnet="soc", os="linux", in_scope=False,
                   role="SIEM: Wazuh manager, indexer and dashboards"),
    "sensor01": dict(ip="10.10.90.20", subnet="soc", os="linux", in_scope=False,
                     role="Network sensor: Suricata IDS, Zeek, full packet capture (packet mirroring)"),
}
for _i in range(1, 8):
    HOST_CATALOG[f"ws{_i:02d}"] = dict(ip=f"10.10.30.{10 + _i}", subnet="workstations", os="windows",
                                       in_scope=True, role="Staff workstation")

SIZES = {
    "small": ["edge01", "web01", "app01", "dc01", "fs01", "ws01", "siem01"],
    "standard": ["edge01", "web01", "mail01", "app01", "dev01", "dc01", "ca01", "fs01", "iis01", "ws01", "ws02",
                 "siem01", "sensor01"],
    "full": ["edge01", "web01", "mail01", "app01", "dev01", "k8s01", "dc01", "ca01", "fs01", "iis01", "ws01",
             "ws02", "ws03", "siem01", "sensor01"],
}
# Who sits at which workstation (persona keys resolved in _assign_workstations).
WORKSTATION_PERSONAS = ["sysadmin", "finance", "ceo", "hr", "cfo", "line", "helpdesk"]

SINGULAR_TITLE = re.compile(r"\b(Manager|Director|Controller|Officer|Supervisor|Chief|Head|Lead|Superintendent|"
                            r"Counsel|Partner|President|VP)\b")


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def ascii_name(text):
    return re.sub(r"[^a-z]", "", text.lower())


def hosts_for(size, workstations=None):
    hosts = list(SIZES[size])
    if workstations is not None:
        hosts = [h for h in hosts if not h.startswith("ws")]
        hosts += [f"ws{i:02d}" for i in range(1, max(1, min(7, workstations)) + 1)]
    return hosts


class CompanyBuilder:
    def __init__(self, profile, *, instance_id, seed, domain, size="standard", workstations=None,
                 employees=60, customers=400, ad_dns="corp.battleworld.lan", netbios="BATTLEWORLD",
                 today=None, waf="block", patch_level="oldest"):
        self.p = profile
        self.instance_id = instance_id
        self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.domain = domain.lower()
        self.size = size
        self.hosts = hosts_for(size, workstations)
        self.n_employees = max(25, min(300, int(employees)))
        self.n_customers = max(50, min(5000, int(customers)))
        self.ad_dns = ad_dns.lower()
        self.netbios = netbios.upper()[:15]
        self.today = today or dt.date.today()
        self.waf = waf
        self.patch_level = patch_level
        self._names = set()
        self._sams = set()
        self._passphrases = set()
        hq = profile["company"]["hq"]
        self.state = hq["state"]
        self.area = hq["area_code"]
        self.places = self._places()

    # ---------------------------------------------------------------- primitives
    def _places(self):
        hq = self.p["company"]["hq"]
        places = [(hq["city"], hq["state"], hq["zip"][:3])]
        for city, z3 in pools.CITIES.get(self.state, []):
            if city != hq["city"]:
                places.append((city, self.state, z3))
        for o in self.p["company"]["offices"]:
            if not any(o["city"] == c for c, _, _ in places):
                places.append((o["city"], o["state"], hq["zip"][:3]))
        return places

    def season_password(self):
        m = self.today.month
        season = "Winter" if m in (12, 1, 2) else "Spring" if m in (3, 4, 5) else "Summer" if m in (6, 7, 8) else "Autumn"
        return f"{season}{self.today.year}!"

    def passphrase(self):
        while True:
            a, b = self.rng.sample(pools.WORDS, 2)
            pw = f"{a.capitalize()}-{b.capitalize()}-{self.rng.randint(10, 99)}{self.rng.choice('!#$%&*?')}"
            if pw not in self._passphrases:
                self._passphrases.add(pw)
                return pw

    def strong(self, n=22):
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
        core = "".join(self.rng.choice(alphabet) for _ in range(n - 4))
        # Guarantee every character class so the value passes AD, Wazuh and Gitea complexity checks.
        return f"{self.rng.choice('ABCDEFGH')}{self.rng.choice('abcdefgh')}{self.rng.randint(2, 9)}{core}{self.rng.choice('!#%*')}"

    def token(self, n=32):
        return "".join(self.rng.choice("0123456789abcdef") for _ in range(n))

    def phone(self, area=None):
        return f"({area or self.area}) 555-01{self.rng.randint(0, 99):02d}"

    def person_name(self):
        for _ in range(1000):
            female = self.rng.random() < 0.5
            first = self.rng.choice(pools.FIRST_F if female else pools.FIRST_M)
            last = self.rng.choice(pools.LAST)
            if (first, last) not in self._names:
                self._names.add((first, last))
                return first, last, "F" if female else "M"
        raise RuntimeError("name pool exhausted")

    def address(self):
        city, state, z3 = self.rng.choice(self.places)
        street = f"{self.rng.randint(100, 9899)} {self.rng.choice(pools.STREETS)} {self.rng.choice(pools.STREET_TYPES)}"
        if self.rng.random() < 0.18:
            street += f", Apt {self.rng.randint(1, 40)}{self.rng.choice(['', 'A', 'B', 'C'])}"
        return {"street": street, "city": city, "state": state, "zip": f"{z3}{self.rng.randint(1, 99):02d}"}

    def business_name(self):
        return f"{self.rng.choice(pools.BIZ_A)} {self.rng.choice(pools.BIZ_B)} {self.rng.choice(pools.BIZ_SUFFIX)}"

    def ssn(self):
        # Area numbers 900-999 are never issued as SSNs, so these cannot belong to a real person.
        return f"9{self.rng.randint(0, 99):02d}-{self.rng.randint(10, 99)}-{self.rng.randint(1000, 9999)}"

    def ein(self):
        return f"00-{self.rng.randint(1000000, 9999999)}"  # prefix 00 is not a valid EIN campus code

    def card(self):
        brand, prefix, length = self.rng.choice([("Visa", "400000", 16), ("Mastercard", "510000", 16),
                                                 ("Amex", "340000", 15), ("Discover", "601100", 16)])
        digits = [int(c) for c in prefix] + [self.rng.randint(0, 9) for _ in range(length - len(prefix) - 1)]
        total = 0
        for i, d in enumerate(reversed(digits)):
            if i % 2 == 0:
                d *= 2
                if d > 9:
                    d -= 9
            total += d
        digits.append((10 - total % 10) % 10)
        return brand, "".join(map(str, digits))

    def date_between(self, lo_days, hi_days):
        lo, hi = sorted((lo_days, hi_days))
        return self.today + dt.timedelta(days=self.rng.randint(lo, hi))

    def gen_value(self, spec, employees=None):
        kind, _, arg = spec.partition(":")
        if kind == "choice":
            return self.rng.choice([c for c in arg.split("|") if c.strip()])
        if kind == "date":
            lo, hi = (int(x) for x in arg.split(":"))
            return self.date_between(lo, hi).isoformat()
        if kind == "datetime":
            lo, hi = (int(x) for x in arg.split(":"))
            d = self.date_between(lo, hi)
            return f"{d.isoformat()} {self.rng.randint(8, 16):02d}:{self.rng.choice(['00', '15', '30', '45'])}"
        if kind == "money":
            lo, hi = (int(x) for x in arg.split(":"))
            return f"{self.rng.uniform(lo, hi):.2f}"
        if kind == "int":
            lo, hi = (int(x) for x in arg.split(":"))
            return self.rng.randint(lo, hi)
        if kind == "id":
            prefix, n = arg.split(":")
            return f"{prefix}-{self.rng.randint(0, 10 ** int(n) - 1):0{int(n)}d}"
        if kind == "employee":
            pool = [e for e in (employees or []) if not arg or e["department"] == arg] or (employees or [])
            return self.rng.choice(pool)["name"] if pool else "Staff"
        if kind == "person":
            first, last, _ = self.rng.choice(pools.FIRST_F + pools.FIRST_M), self.rng.choice(pools.LAST), None
            return f"{first} {last}"
        if kind == "company":
            return self.business_name()
        if kind == "city":
            c = self.rng.choice(self.places)
            return f"{c[0]}, {c[1]}"
        if kind == "phone":
            return self.phone()
        if kind == "email":
            return f"{self.rng.choice(pools.WORDS)}{self.rng.randint(10, 99)}@{self.rng.choice(pools.CUSTOMER_MAIL_DOMAINS)}"
        raise ValueError(f"unsupported generator spec: {spec}")

    # ---------------------------------------------------------------- employees
    def _sam(self, first, last):
        base = (ascii_name(first)[:1] + ascii_name(last))[:18]
        sam, n = base, 1
        while sam in self._sams:
            n += 1
            sam = f"{base[:17]}{n}"
        self._sams.add(sam)
        return sam

    def _new_employee(self, people, title, department, **extra):
        first, last, gender = self.person_name()
        dept = next(d for d in self.p["departments"] if d["name"] == department)
        sam = self._sam(first, last)
        mailbox = f"{ascii_name(first)}.{ascii_name(last)}"
        if any(e["email"].split("@")[0] == mailbox for e in people):
            mailbox = f"{mailbox}{len(people)}"
        hired = self.date_between(-365 * min(14, max(2, self.today.year - self.p["company"]["founded"])), -40)
        e = {
            "id": len(people) + 1,
            "employee_no": f"E{1000 + len(people) + 1}",
            "first": first, "last": last, "name": f"{first} {last}", "gender": gender,
            "sam": sam, "upn": f"{sam}@{self.ad_dns}", "email": f"{mailbox}@{self.domain}",
            "title": title, "department": department, "share": dept["share"],
            "manager_id": None,
            "phone": self.phone(), "mobile": self.phone(),
            "office": self.p["company"]["hq"]["city"],
            "hired": hired.isoformat(),
            "dob": self.date_between(-365 * 62, -365 * 23).isoformat(),
            "ssn": self.ssn(),
            "salary": 0,
            "home_address": self.address(),
            "is_executive": False, "is_it": department == "Information Technology",
            "persona": None, "public": False,
            "password": None, "password_class": "strong",
            "ad_groups": [], "flags": [], "workstation": None, "bio": "",
        }
        e.update(extra)
        people.append(e)
        return e

    def build_employees(self):
        p, rng = self.p, self.rng
        people = []
        depts = {d["name"]: d for d in p["departments"]}
        for i, ex in enumerate(p["executives"]):
            self._new_employee(people, ex["title"], ex["department"], is_executive=True, public=True,
                               persona="ceo" if i == 0 else None)
        for e in people:
            if e["persona"] is None and e["department"] == "Finance":
                e["persona"] = "cfo"
                break
        it_lead = next((e for e in people if e["department"] == "Information Technology"), None)
        if it_lead:
            it_lead["persona"] = "it_lead"
        self._new_employee(people, "Systems Administrator", "Information Technology", persona="sysadmin")
        self._new_employee(people, "Help Desk Technician", "Information Technology", persona="helpdesk")

        # Fill the remaining headcount across departments by weight (largest remainder).
        total_w = sum(d["weight"] for d in p["departments"])
        target = {n: d["weight"] * self.n_employees / total_w for n, d in depts.items()}
        have = {n: sum(1 for e in people if e["department"] == n) for n in depts}
        slots = []
        need = self.n_employees - len(people)
        alloc = {n: max(0, int(target[n]) - have[n]) for n in depts}
        rema = sorted(depts, key=lambda n: target[n] - int(target[n]), reverse=True)
        i = 0
        while sum(alloc.values()) < need:
            alloc[rema[i % len(rema)]] += 1
            i += 1
        while sum(alloc.values()) > need:
            big = max(alloc, key=alloc.get)
            alloc[big] -= 1
        for name, count in alloc.items():
            slots += [name] * count
        used_titles = {n: {e["title"] for e in people if e["department"] == n} for n in depts}
        for name in slots:
            titles = depts[name]["titles"]
            choices = [t for t in titles if not (SINGULAR_TITLE.search(t) and t in used_titles[name])]
            plural = [t for t in choices if not SINGULAR_TITLE.search(t)] or choices or titles
            # Bias toward filling each singular (manager-type) title once, then individual contributors.
            singular_open = [t for t in choices if SINGULAR_TITLE.search(t)]
            title = rng.choice(singular_open) if singular_open and rng.random() < 0.35 else rng.choice(plural)
            used_titles[name].add(title)
            self._new_employee(people, title, name)

        # Reporting lines.
        ceo = people[0]
        heads = {}
        for name in depts:
            members = [e for e in people if e["department"] == name]
            if not members:
                continue
            head = (next((e for e in members if e["is_executive"]), None)
                    or next((e for e in members if SINGULAR_TITLE.search(e["title"])), None) or members[0])
            heads[name] = head
        for e in people:
            head = heads[e["department"]]
            e["manager_id"] = None if e is ceo else (ceo["id"] if e is head or e["is_executive"] else head["id"])

        # Personas used for workstation assignment and the attack paths.
        def pick(pred, persona):
            cand = [e for e in people if e["persona"] is None and not e["is_executive"] and pred(e)]
            if cand:
                rng.choice(cand)["persona"] = persona
        pick(lambda e: e["department"] == "Finance", "finance")
        pick(lambda e: e["department"] == "Human Resources", "hr")
        standard = {"Executive", "Finance", "Human Resources", "Information Technology"}
        line_dept = max((d for d in p["departments"] if d["name"] not in standard), key=lambda d: d["weight"])["name"]
        pick(lambda e: e["department"] == line_dept, "line")
        pick(lambda e: e["department"] == line_dept, "asrep")
        pick(lambda e: e["department"] == "Executive", "exec_assistant")

        # Salaries, bios, visibility.
        for e in people:
            base = 215000 if e["is_executive"] else 118000 if SINGULAR_TITLE.search(e["title"]) else 62000
            if e["is_it"] and not e["is_executive"]:
                base += 14000
            e["salary"] = int(round(base * rng.uniform(0.82, 1.28), -2)) + (165000 if e is ceo else 0)
            year = int(e["hired"][:4])
            field = e["department"].lower() if e["department"] != "Executive" else p["name"].lower()
            e["bio"] = " ".join([
                rng.choice(pools.BIO_OPENERS).format(first=e["first"], company=p["company"]["name"], year=year,
                                                    years=rng.randint(8, 24), field=field),
                f"As {e['title']}, {e['first']} leads our {field} team." if e["is_executive"] else
                f"{e['first']} works in our {e['department']} team as {e['title']}.",
                rng.choice(pools.BIO_CLOSERS).format(first=e["first"], city=e["office"]),
            ])
            if not e["is_executive"] and SINGULAR_TITLE.search(e["title"]) and rng.random() < 0.6:
                e["public"] = True
        offices = [p["company"]["hq"]["city"]] * 3 + [o["city"] for o in p["company"]["offices"]]
        for e in people:
            if not e["is_executive"] and not e["is_it"]:
                e["office"] = rng.choice(offices)

        self._assign_passwords(people)
        self._assign_groups(people)
        self._assign_workstations(people)
        return people

    def _assign_passwords(self, people):
        rng = self.rng
        season = self.season_password()
        themed = f"Battleworld{self.today.year}!"
        weak_pool = list(pools.WEAK_PASSWORDS)
        rng.shuffle(weak_pool)
        spare = list(weak_pool)

        def next_weak():
            # A large company has more weak passwords than the pool holds: people do share "Password1".
            if not weak_pool:
                weak_pool.extend(spare)
            return weak_pool.pop()
        for e in people:
            e["password"] = self.passphrase()
        regular = [e for e in people if e["persona"] in (None, "line", "finance", "hr", "exec_assistant")]
        rng.shuffle(regular)
        n_weak = max(4, int(len(people) * 0.14))
        for e in regular[:n_weak]:
            e["password"], e["password_class"] = next_weak(), "weak"
        for e in regular[n_weak:n_weak + 3]:
            e["password"], e["password_class"] = season, "seasonal"
        for e in regular[n_weak + 3:n_weak + 5]:
            e["password"], e["password_class"] = themed, "company-themed"
        by = {e["persona"]: e for e in people if e["persona"]}
        if "helpdesk" in by:
            by["helpdesk"]["password"], by["helpdesk"]["password_class"] = next_weak(), "weak"
        if "asrep" in by:
            by["asrep"]["password"], by["asrep"]["password_class"] = next_weak(), "weak"
            by["asrep"]["flags"].append("no_preauth")
        if "exec_assistant" in by:
            by["exec_assistant"]["password"], by["exec_assistant"]["password_class"] = season, "seasonal"

    def _assign_groups(self, people):
        for e in people:
            groups = ["All Staff", e["department"]]
            if e["is_executive"]:
                groups.append("Executives")
            if e["office"] != self.p["company"]["hq"]["city"] or e["is_executive"] or e["is_it"]:
                groups.append("VPN Users")
            if e["persona"] == "helpdesk":
                groups.append("Helpdesk")
            if e["persona"] in ("sysadmin", "it_lead"):
                groups += ["IT Admins", "Server Admins"]
            elif e["is_it"]:
                groups += ["IT Admins"] if "Network" in e["title"] or "Engineer" in e["title"] else ["Helpdesk"]
            e["ad_groups"] = sorted(set(groups))

    def _assign_workstations(self, people):
        by = {e["persona"]: e for e in people if e["persona"]}
        ws_hosts = [h for h in self.hosts if h.startswith("ws")]
        for host, persona in zip(ws_hosts, WORKSTATION_PERSONAS):
            e = by.get(persona)
            if e:
                e["workstation"] = host

    # ---------------------------------------------------------------- AD extras
    def build_service_accounts(self, employees):
        fq = lambda h: f"{h}.{self.ad_dns}"  # noqa: E731
        wl = self.p["internal"]["k8s"]["workloads"][1]
        svc_k8s = "svc_" + re.sub(r"[^a-z0-9]", "", wl.split("-")[0])[:12]
        year = self.today.year - 3
        accounts = [
            dict(sam="svc_sql", name="SQL Server Service", password="Sqlserver1",
                 description="SQL Server service account (intranet database)",
                 spns=[f"MSSQLSvc/{fq('iis01')}:1433", f"MSSQLSvc/{fq('iis01')}"], groups=["Server Admins"],
                 flags=["kerberoastable", "weak_password", "password_never_expires"]),
            dict(sam="svc_web", name="Intranet App Pool", password=self.passphrase(),
                 description="IIS application pool identity for the intranet",
                 spns=[f"HTTP/intranet.{self.ad_dns}", f"HTTP/{fq('iis01')}"], groups=[],
                 flags=["kerberoastable", "password_never_expires"]),
            dict(sam="svc_portal", name="Portal LDAP Bind", password=f"Portal#{year}bind",
                 description="LDAP bind account used by the customer portal and internal API", spns=[], groups=[],
                 flags=["password_in_app_config", "password_in_git_history", "password_never_expires"]),
            dict(sam="svc_adsync", name="Directory Sync", password=self.strong(24),
                 description="Directory synchronization service account. Do not disable.", spns=[], groups=[],
                 flags=["dcsync_rights", "password_in_config_on_fs01", "password_never_expires"]),
            dict(sam="svc_backup", name="Backup Service", password=f"Backup{year}!",
                 description="Nightly backup jobs", spns=[f"backup/{fq('fs01')}"], groups=["Backup Operators"],
                 flags=["kerberoastable", "password_in_script_on_it_share", "password_never_expires"]),
            dict(sam="svc_scanner", name="Copier Scan to Folder", password="Scan2Folder!",
                 description="Copier scan-to-folder account. pw: Scan2Folder!", spns=[], groups=[],
                 flags=["password_in_description", "password_never_expires"]),
            dict(sam=svc_k8s, name=f"{wl} service", password=f"{wl.split('-')[0].capitalize()}@{year}!",
                 description=f"Service account for the {wl} workload", spns=[], groups=["Server Admins"],
                 flags=["password_in_k8s_secret", "password_never_expires"]),
        ]
        by = {e["persona"]: e for e in employees if e["persona"]}
        admins = []
        for persona in ("sysadmin", "it_lead"):
            e = by.get(persona)
            if e:
                admins.append(dict(sam=f"adm-{e['sam']}"[:20], name=f"{e['name']} (Admin)", password=self.strong(18),
                                   description=f"Privileged account for {e['name']}", owner=e["sam"],
                                   groups=["Domain Admins"], spns=[],
                                   flags=["domain_admin"] + (["saved_rdp_credentials_on_ws01"] if persona == "sysadmin" else [])))
        return accounts, admins

    def build_ad_groups(self, employees):
        groups = {
            "All Staff": "Every employee",
            "Executives": "Executive leadership team",
            "VPN Users": "Remote access (always-on VPN certificate enrollment)",
            "Helpdesk": "IT help desk: password resets and workstation support",
            "IT Admins": "Local administrators on staff workstations",
            "Server Admins": "Local administrators on member servers",
        }
        for d in self.p["departments"]:
            groups[d["name"]] = f"{d['name']} department"
        return [{"name": n, "description": desc,
                 "members": sorted(e["sam"] for e in employees if n in e["ad_groups"])} for n, desc in groups.items()]

    # ---------------------------------------------------------------- customers & portal
    def build_customers(self, employees):
        rng, portal = self.rng, self.p["portal"]
        ctype = portal["customer"]["type"]
        prefix, digits = portal["customer"]["id_gen"].split(":")[1:]
        season = self.season_password()
        # Portal logins share one table with staff accounts, so customer usernames must not shadow them.
        usernames = {e["sam"] for e in employees} | {"admin", "administrator", "support", "helpdesk", "billing", "root"}
        customers, numbers = [], set()
        for i in range(self.n_customers):
            kind = ctype if ctype != "mixed" else ("individual" if rng.random() < 0.65 else "business")
            first = rng.choice(pools.FIRST_F + pools.FIRST_M)
            last = rng.choice(pools.LAST)
            company = self.business_name() if kind == "business" else None
            base = (ascii_name(first)[:1] + ascii_name(last))
            username = base + str(rng.randint(1, 99)) if base in usernames or rng.random() < 0.5 else base
            while username in usernames:
                username = base + str(rng.randint(100, 9999))
            usernames.add(username)
            if company:
                mail_domain = slugify(company.rsplit(" ", 1)[0]).replace("-", "") + ".example"
                email = f"{ascii_name(first)}.{ascii_name(last)}@{mail_domain}"
            else:
                email = f"{ascii_name(first)}.{ascii_name(last)}{rng.randint(1, 99)}@{rng.choice(pools.CUSTOMER_MAIL_DOMAINS)}"
            roll = rng.random()
            if roll < 0.22:
                password = rng.choice(pools.WEAK_PASSWORDS).lower()
            elif roll < 0.30:
                password = f"{first}{rng.randint(1960, 2005)}"
            elif roll < 0.36:
                password = season
            else:
                password = self.passphrase()
            brand, pan = self.card()
            number = f"{prefix}-{rng.randint(0, 10 ** int(digits) - 1):0{int(digits)}d}"
            while number in numbers:
                number = f"{prefix}-{rng.randint(0, 10 ** int(digits) - 1):0{int(digits)}d}"
            numbers.add(number)
            customers.append({
                "id": 1001 + i,
                "customer_no": number,
                "type": kind, "first": first, "last": last, "company_name": company,
                "display_name": company or f"{first} {last}",
                "email": email, "phone": self.phone(), "address": self.address(),
                "dob": self.date_between(-365 * 88, -365 * 19).isoformat() if kind == "individual" else None,
                "tax_id": self.ein() if kind == "business" else self.ssn(),
                "fields": {f["key"]: self.gen_value(f["gen"], employees) for f in portal["customer"]["fields"]},
                "has_login": rng.random() < 0.72,
                "username": username, "password": password,
                "password_md5": hashlib.md5(password.encode()).hexdigest(),
                "created": self.date_between(-365 * 6, -3).isoformat(),
                "card": {"brand": brand, "number": pan, "exp": f"{rng.randint(1, 12):02d}/{self.today.year % 100 + rng.randint(1, 4)}"},
            })
        return customers

    def build_portal(self, employees):
        by = {e["persona"]: e for e in employees if e["persona"]}
        standard = {"Executive", "Finance", "Human Resources", "Information Technology"}
        line = [e for e in employees if e["department"] not in standard and not e["is_executive"]]
        staff = [{"username": "admin", "password": "admin123", "role": "admin", "full_name": "Portal Administrator",
                  "email": f"portal-admin@{self.domain}", "note": "default password, never changed"}]
        sysadmin = by.get("sysadmin")
        if sysadmin:
            staff.append({"username": sysadmin["sam"], "password": sysadmin["password"], "role": "admin",
                          "full_name": sysadmin["name"], "email": sysadmin["email"],
                          "note": "same password as the AD account"})
        for e in self.rng.sample(line, min(4, len(line))):
            staff.append({"username": e["sam"], "password": e["password"], "role": "staff", "full_name": e["name"],
                          "email": e["email"], "note": "same password as the AD account"})
        staff.append({"username": "support", "password": "Support2024", "role": "staff", "full_name": "Support Desk",
                      "email": f"support@{self.domain}", "note": "shared account"})
        for s in staff:
            s["password_md5"] = hashlib.md5(s["password"].encode()).hexdigest()
        return {
            "staff_users": staff,
            "jwt_secret": "battleworld",
            "app_secret": self.token(24),
            "internal_api_key": "bw-internal-" + self.token(16),
            "db": {"host": HOST_CATALOG["app01"]["ip"], "port": 5432, "name": "portal", "user": "portal_app",
                   "password": f"PortalDb!{self.today.year - 2}"},
            "internal_api": f"http://{HOST_CATALOG['app01']['ip']}:8000",
            "redis": {"host": HOST_CATALOG["app01"]["ip"], "port": 6379},
            "ldap": {"host": HOST_CATALOG["dc01"]["ip"], "bind_user": f"svc_portal@{self.ad_dns}"},
        }

    # ---------------------------------------------------------------- assemble
    def build(self):
        p, c = self.p, dict(self.p["company"])
        employees = self.build_employees()
        service_accounts, admin_accounts = self.build_service_accounts(employees)
        ad_groups = self.build_ad_groups(employees)
        for sa in service_accounts + admin_accounts:
            for g in sa["groups"]:
                grp = next((x for x in ad_groups if x["name"] == g), None)
                if grp is not None:
                    grp["members"] = sorted(set(grp["members"]) | {sa["sam"]})
        customers = self.build_customers(employees)
        portal = self.build_portal(employees)
        svc = {s["sam"]: s for s in service_accounts}
        portal["ldap"]["bind_password"] = svc["svc_portal"]["password"]

        hq = dict(c["hq"])
        hq["phone"] = f"({hq['area_code']}) 555-0100"
        c["hq"] = hq
        c["offices"] = [dict(o, street=self.address()["street"], phone=self.phone()) for o in c["offices"]]
        c.update({
            "short_name": "Battleworld",
            "domain": self.domain, "email_domain": self.domain,
            "urls": {"apex": f"https://{self.domain}", "www": f"https://www.{self.domain}",
                     "portal": f"https://portal.{self.domain}", "mail": f"https://mail.{self.domain}",
                     "git": f"https://git.{self.domain}"},
            "emails": {k: f"{k}@{self.domain}" for k in ("info", "support", "careers", "privacy", "security", "press",
                                                         "billing", "helpdesk")},
            "theme": p["theme"],
            "year": self.today.year, "today": self.today.isoformat(),
        })
        hosts = {}
        for h in self.hosts:
            meta = dict(HOST_CATALOG[h])
            meta["fqdn"] = f"{h}.{self.ad_dns}"
            meta["domain_joined"] = meta["os"] == "windows"
            hosts[h] = meta
        for e in employees:
            if e["workstation"]:
                hosts[e["workstation"]]["user"] = e["sam"]
                hosts[e["workstation"]]["role"] = f"Workstation: {e['name']} ({e['title']})"

        credentials = {
            "domain_administrator": {"username": "Administrator", "password": self.strong(20)},
            "dsrm_password": self.strong(20),
            "local_admin": {"username": "bwadmin", "password": f"Bw-Local#{self.today.year - 4}",
                            "note": "same local administrator on every Windows host (no LAPS)"},
            "postgres_superuser": {"username": "postgres", "password": "postgres"},
            "linux_deploy": {"username": "deploy", "password": f"Deploy{self.today.year - 1}!",
                             "note": "same account and password on every Linux server; in sudo group on app01"},
            "gitea_admin": {"username": "gitadmin", "password": self.strong(18)},
            "jenkins_admin": {"username": "admin", "password": "jenkins"},
            "mail_postmaster": {"username": f"postmaster@{self.domain}", "password": self.strong(18)},
            "wazuh_dashboard": {"username": "admin", "password": self.strong(20)},
            "wazuh_api": {"username": "wazuh-wui", "password": self.strong(20)},
            "wazuh_enrollment": self.token(32),
            "k8s_dashboard_token": self.token(40),
        }
        return {
            "meta": {"instance_id": self.instance_id, "seed": self.seed, "industry": p["slug"],
                     "industry_name": p["name"], "size": self.size, "generated": self.today.isoformat(),
                     "generator_version": GENERATOR_VERSION, "waf": self.waf, "patch_level": self.patch_level},
            "company": c,
            "profile": p,
            "ad": {"dns_domain": self.ad_dns, "netbios": self.netbios,
                   "base_dn": ",".join(f"DC={x}" for x in self.ad_dns.split("."))},
            "network": {"subnets": SUBNETS, "hosts": hosts},
            "employees": employees,
            "service_accounts": service_accounts,
            "admin_accounts": admin_accounts,
            "ad_groups": ad_groups,
            "customers": customers,
            "portal": portal,
            "credentials": credentials,
        }


PUBLIC_EMPLOYEE_KEYS = ("id", "first", "last", "name", "gender", "email", "title", "department", "manager_id", "phone",
                        "office", "bio", "is_executive", "public", "hired")


def public_view(co):
    """The slice of the company that applications are allowed to read: no passwords, SSNs, salaries or credentials.

    Written to /etc/battleworld/site.json on web hosts so that a file-read bug there does not hand over the answer key.
    """
    return {
        "meta": {k: co["meta"][k] for k in ("instance_id", "industry", "industry_name", "generated")},
        "company": co["company"],
        "profile": co["profile"],
        "employees": [{k: e[k] for k in PUBLIC_EMPLOYEE_KEYS} for e in co["employees"]],
    }
