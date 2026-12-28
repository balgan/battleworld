#!/usr/bin/env python3
"""Validate industry profiles in industries/*.json against the Battleworld schema.

Usage: python3 generator/validate_profiles.py [slug ...]
Exits non-zero if any profile fails. Stdlib only.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ICONS = {
    "shield", "heart", "chart", "briefcase", "building", "truck", "cog", "users", "leaf", "bolt",
    "book", "scale", "globe", "lock", "cart", "wrench", "home", "cloud", "stethoscope", "dollar",
    "factory", "hardhat", "graduation", "film", "wheat", "phone", "document", "clock", "map", "star",
}
STYLES = {"clean", "corporate", "industrial", "warm", "tech"}
PATTERNS = {"waves", "grid", "dots", "diagonal", "circuit", "topo"}
DOC_KINDS = {"policy", "memo", "spreadsheet", "contract", "customer_export"}
CUSTOMER_TYPES = {"individual", "business", "mixed"}
# Shares every company has regardless of industry; profiles must map a department to each.
REQUIRED_SHARES = {"Executive", "Finance", "HR", "IT"}
REQUIRED_DEPARTMENTS = {"Executive", "Finance", "Human Resources", "Information Technology"}
GEN_RE = re.compile(
    r"^(choice:.+|date:-?\d+:-?\d+|datetime:-?\d+:-?\d+|money:\d+:\d+|int:\d+:\d+|id:[A-Z0-9]{1,6}:\d{1,2}"
    r"|employee(:.+)?|person|company|city|phone|email)$"
)
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{2,30}$")
SHARE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{1,24}$")


class Errors(list):
    def need(self, cond, msg):
        if not cond:
            self.append(msg)
        return bool(cond)


def _str(e, obj, key, where, min_len=1, max_len=None):
    v = obj.get(key) if isinstance(obj, dict) else None
    ok = e.need(isinstance(v, str) and len(v.strip()) >= min_len, f"{where}.{key}: required string")
    if ok and max_len:
        e.need(len(v) <= max_len, f"{where}.{key}: longer than {max_len} chars")
    return v if ok else ""


def _list(e, obj, key, where, min_n=1, max_n=None):
    v = obj.get(key) if isinstance(obj, dict) else None
    if not e.need(isinstance(v, list) and len(v) >= min_n, f"{where}.{key}: need a list of >= {min_n}"):
        return []
    if max_n:
        e.need(len(v) <= max_n, f"{where}.{key}: at most {max_n} items")
    return v


def _fields(e, fields, where, dept_names):
    keys = set()
    for i, f in enumerate(fields):
        w = f"{where}[{i}]"
        key = _str(e, f, "key", w)
        _str(e, f, "label", w)
        gen = _str(e, f, "gen", w)
        e.need(re.match(r"^[a-z][a-z0-9_]*$", key or ""), f"{w}.key: must be snake_case")
        e.need(key not in keys, f"{w}.key: duplicate '{key}'")
        keys.add(key)
        if gen:
            e.need(GEN_RE.match(gen), f"{w}.gen: '{gen}' is not a supported generator")
            if gen.startswith("employee:"):
                e.need(gen.split(":", 1)[1] in dept_names, f"{w}.gen: unknown department in '{gen}'")
            if gen.startswith("choice:"):
                e.need(len([c for c in gen[7:].split("|") if c.strip()]) >= 2, f"{w}.gen: choice needs >= 2 options")


def validate(path):
    e = Errors()
    try:
        p = json.loads(path.read_text())
    except Exception as exc:  # noqa: BLE001
        return [f"invalid JSON: {exc}"]

    slug = _str(e, p, "slug", "root")
    e.need(SLUG_RE.match(slug or ""), "root.slug: lowercase letters, digits, dashes")
    e.need(slug == path.stem, f"root.slug '{slug}' must match file name '{path.stem}'")
    for k in ("name", "sector_label", "threat_context"):
        _str(e, p, k, "root")
    _list(e, p, "regulatory", "root")
    _list(e, p, "data_classes", "root")

    c = p.get("company") or {}
    name = _str(e, c, "name", "company")
    e.need((name or "").startswith("Battleworld"), "company.name: must start with 'Battleworld'")
    legal = _str(e, c, "legal_name", "company")
    e.need("Battleworld" in (legal or ""), "company.legal_name: must contain 'Battleworld'")
    for k in ("tagline", "description", "mission"):
        _str(e, c, k, "company", 10)
    e.need(len(_list(e, c, "about_long", "company", 3)) >= 3, "company.about_long: 3 paragraphs")
    e.need(isinstance(c.get("founded"), int) and 1900 <= c["founded"] <= 2022, "company.founded: year 1900-2022")
    e.need(isinstance(c.get("employee_count"), int) and 40 <= c["employee_count"] <= 900,
           "company.employee_count: 40-900 (SMB to mid-market)")
    hq = c.get("hq") or {}
    for k in ("street", "city", "state", "zip", "area_code"):
        _str(e, hq, k, "company.hq")
    e.need(re.match(r"^\d{3}$", str(hq.get("area_code", ""))), "company.hq.area_code: 3 digits")
    e.need(re.match(r"^[A-Z]{2}$", str(hq.get("state", ""))), "company.hq.state: 2-letter US state")
    for i, o in enumerate(_list(e, c, "offices", "company", 2, 5)):
        for k in ("name", "city", "state"):
            _str(e, o, k, f"company.offices[{i}]")
    for i, v in enumerate(_list(e, c, "values", "company", 4, 4)):
        _str(e, v, "title", f"company.values[{i}]"); _str(e, v, "text", f"company.values[{i}]")
    for i, v in enumerate(_list(e, c, "stats", "company", 4, 4)):
        _str(e, v, "value", f"company.stats[{i}]"); _str(e, v, "label", f"company.stats[{i}]")
    hist = _list(e, c, "history", "company", 5, 7)
    for i, h in enumerate(hist):
        e.need(isinstance(h.get("year"), int), f"company.history[{i}].year: int")
        _str(e, h, "text", f"company.history[{i}]")
    if hist and isinstance(hist[0].get("year"), int):
        e.need(hist[0]["year"] == c.get("founded"), "company.history[0].year must equal company.founded")
        e.need(hist[-1]["year"] == 2026, "company.history[-1].year must be 2026")
    _list(e, c, "certifications", "company", 2)
    _list(e, c, "partners", "company", 3)

    t = p.get("theme") or {}
    for k in ("primary", "secondary", "accent", "background"):
        e.need(HEX_RE.match(str(t.get(k, ""))), f"theme.{k}: #RRGGBB")
    e.need(t.get("style") in STYLES, f"theme.style: one of {sorted(STYLES)}")
    e.need(t.get("hero_pattern") in PATTERNS, f"theme.hero_pattern: one of {sorted(PATTERNS)}")
    _str(e, t, "font_heading", "theme"); _str(e, t, "font_body", "theme")

    for i, s in enumerate(_list(e, p, "services", "root", 6, 6)):
        w = f"services[{i}]"
        e.need(SLUG_RE.match(_str(e, s, "slug", w) or ""), f"{w}.slug: kebab-case")
        _str(e, s, "name", w); _str(e, s, "summary", w, 10); _str(e, s, "description", w, 40)
        e.need(s.get("icon") in ICONS, f"{w}.icon: '{s.get('icon')}' not in the icon set")
    for i, n in enumerate(_list(e, p, "news", "root", 5, 5)):
        w = f"news[{i}]"
        _str(e, n, "title", w); _str(e, n, "summary", w, 10)
        e.need(isinstance(n.get("days_ago"), int) and 1 <= n["days_ago"] <= 400, f"{w}.days_ago: 1-400")
        _list(e, n, "body", w, 1)
    for i, x in enumerate(_list(e, p, "testimonials", "root", 3, 3)):
        for k in ("quote", "name", "role"):
            _str(e, x, k, f"testimonials[{i}]")
    for i, f in enumerate(_list(e, p, "faq", "root", 5, 5)):
        _str(e, f, "q", f"faq[{i}]"); _str(e, f, "a", f"faq[{i}]")

    depts = _list(e, p, "departments", "root", 8, 12)
    dept_names, shares = set(), set()
    for i, d in enumerate(depts):
        w = f"departments[{i}]"
        dn = _str(e, d, "name", w); sh = _str(e, d, "share", w)
        e.need(SHARE_RE.match(sh or ""), f"{w}.share: alphanumeric, no spaces")
        e.need(isinstance(d.get("weight"), int) and d["weight"] > 0, f"{w}.weight: positive int")
        e.need(len(_list(e, d, "titles", w, 3)) >= 3, f"{w}.titles: >= 3")
        e.need(dn not in dept_names, f"{w}.name duplicate"); e.need(sh not in shares, f"{w}.share duplicate")
        dept_names.add(dn); shares.add(sh)
    e.need(REQUIRED_DEPARTMENTS <= dept_names, f"departments: must include {sorted(REQUIRED_DEPARTMENTS)}")
    e.need(REQUIRED_SHARES <= shares, f"departments: shares must include {sorted(REQUIRED_SHARES)}")
    e.need(95 <= sum(d.get("weight", 0) for d in depts if isinstance(d.get("weight"), int)) <= 105,
           "departments: weights should sum to ~100")

    execs = _list(e, p, "executives", "root", 5, 8)
    titles = [x.get("title", "") for x in execs]
    for i, x in enumerate(execs):
        _str(e, x, "title", f"executives[{i}]")
        e.need(x.get("department") in dept_names, f"executives[{i}].department: unknown department")
    e.need(titles[:1] == ["Chief Executive Officer"] or (titles and "Chief Executive" in titles[0]) or
           (titles and titles[0] in ("Managing Partner", "President", "Executive Director", "Superintendent",
                                     "City Manager", "General Manager", "President & CEO")),
           "executives[0]: must be the top leader (CEO or equivalent)")
    e.need(any(x.get("department") == "Finance" for x in execs), "executives: need a finance leader")
    e.need(any(x.get("department") == "Information Technology" for x in execs), "executives: need an IT leader")

    for i, j in enumerate(_list(e, p, "jobs", "root", 5, 5)):
        w = f"jobs[{i}]"
        for k in ("title", "location", "type", "summary"):
            _str(e, j, k, w)
        e.need(j.get("department") in dept_names, f"{w}.department: unknown department")
    e.need(any(j.get("department") == "Information Technology" for j in p.get("jobs", [])),
           "jobs: include one Information Technology opening")

    po = p.get("portal") or {}
    for k in ("name", "tagline", "login_blurb", "admin_title"):
        _str(e, po, k, "portal")
    cu = po.get("customer") or {}
    _str(e, cu, "singular", "portal.customer"); _str(e, cu, "plural", "portal.customer")
    e.need(cu.get("type") in CUSTOMER_TYPES, f"portal.customer.type: one of {sorted(CUSTOMER_TYPES)}")
    _str(e, cu, "id_label", "portal.customer")
    e.need(re.match(r"^id:[A-Z0-9]{1,6}:\d{1,2}$", str(cu.get("id_gen", ""))), "portal.customer.id_gen: id:PREFIX:digits")
    cf = _list(e, cu, "fields", "portal.customer", 3, 6)
    _fields(e, cf, "portal.customer.fields", dept_names)
    e.need(any(f.get("sensitive") for f in cf), "portal.customer.fields: mark at least one field sensitive")
    for rk, required in (("record", True), ("secondary_record", False)):
        r = po.get(rk)
        if r is None and not required:
            continue
        r = r or {}
        _str(e, r, "singular", f"portal.{rk}"); _str(e, r, "plural", f"portal.{rk}")
        _fields(e, _list(e, r, "fields", f"portal.{rk}", 3, 6), f"portal.{rk}.fields", dept_names)
        _list(e, r, "statuses", f"portal.{rk}", 3, 5)
    inv = po.get("invoice") or {}
    _str(e, inv, "singular", "portal.invoice"); _str(e, inv, "plural", "portal.invoice")
    for i, it in enumerate(_list(e, inv, "items", "portal.invoice", 5, 8)):
        _str(e, it, "desc", f"portal.invoice.items[{i}]")
        e.need(isinstance(it.get("min"), (int, float)) and isinstance(it.get("max"), (int, float))
               and 0 < it["min"] < it["max"], f"portal.invoice.items[{i}]: 0 < min < max")
    _list(e, po, "document_types", "portal", 4, 7)
    _list(e, po, "message_subjects", "portal", 5, 7)

    it = p.get("internal") or {}
    _str(e, it, "intranet_name", "internal"); _str(e, it, "lob_app", "internal")
    _list(e, it, "crown_jewels", "internal", 4, 5)
    k8 = it.get("k8s") or {}
    e.need(re.match(r"^[a-z][a-z0-9-]{2,20}$", str(k8.get("cluster", ""))), "internal.k8s.cluster: dns label")
    for ns in _list(e, k8, "namespaces", "internal.k8s", 3, 3):
        e.need(re.match(r"^[a-z][a-z0-9-]{1,20}$", str(ns)), f"internal.k8s.namespaces: '{ns}' not a dns label")
    for wl in _list(e, k8, "workloads", "internal.k8s", 3, 3):
        e.need(re.match(r"^[a-z][a-z0-9-]{1,30}$", str(wl)), f"internal.k8s.workloads: '{wl}' not a dns label")
    docs = _list(e, it, "documents", "internal", 12, 20)
    doc_shares = set()
    for i, d in enumerate(docs):
        w = f"internal.documents[{i}]"
        sh = _str(e, d, "share", w); _str(e, d, "folder", w); title = _str(e, d, "title", w)
        e.need(sh in shares, f"{w}.share: '{sh}' is not a department share")
        e.need(not re.search(r'[\\/:*?"<>|]', title or ""), f"{w}.title: no characters illegal in Windows file names")
        e.need(d.get("kind") in DOC_KINDS, f"{w}.kind: one of {sorted(DOC_KINDS)}")
        if d.get("kind") in ("policy", "memo"):
            _list(e, d, "points", w, 3)
        if d.get("kind") == "spreadsheet":
            _list(e, d, "columns", w, 3)
            e.need(isinstance(d.get("row_labels"), list), f"{w}.row_labels: list (may be empty)")
        doc_shares.add(sh)
    e.need(len(doc_shares - REQUIRED_SHARES) >= 4, "internal.documents: cover at least 4 industry-specific shares")
    e.need(sum(1 for d in docs if d.get("kind") == "customer_export") >= 2, "internal.documents: >= 2 customer_export")
    for i, m in enumerate(_list(e, it, "email_threads", "internal", 6, 8)):
        w = f"internal.email_threads[{i}]"
        _str(e, m, "subject", w); _str(e, m, "body", w, 40)
        e.need(m.get("from_department") in dept_names, f"{w}.from_department: unknown department")
        e.need(m.get("to_department") in dept_names, f"{w}.to_department: unknown department")

    blob = json.dumps(p, ensure_ascii=False)
    e.need("\u2014" not in blob, "style: no em dashes anywhere (use commas, colons or periods)")
    e.need("lorem ipsum" not in blob.lower(), "style: no placeholder text")
    return e


def main():
    wanted = set(sys.argv[1:])
    files = sorted((ROOT / "industries").glob("*.json"))
    if wanted:
        files = [f for f in files if f.stem in wanted]
        missing = wanted - {f.stem for f in files}
        for m in sorted(missing):
            print(f"FAIL {m}: file industries/{m}.json not found")
    bad = bool(wanted - {f.stem for f in files})
    for f in files:
        errs = validate(f)
        if errs:
            bad = True
            print(f"FAIL {f.stem}")
            for x in errs:
                print(f"   - {x}")
        else:
            print(f"ok   {f.stem}")
    print(f"{len(files)} profile(s) checked")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
