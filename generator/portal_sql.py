"""Generate the customer-portal PostgreSQL schema and seed data."""
import datetime as dt
import hashlib
import json
import random

SCHEMA = """
-- Battleworld customer portal schema (PostgreSQL)
CREATE TABLE customers (
    id            INTEGER PRIMARY KEY,
    customer_no   TEXT UNIQUE NOT NULL,
    type          TEXT NOT NULL,              -- individual | business
    first_name    TEXT,
    last_name     TEXT,
    company_name  TEXT,
    display_name  TEXT NOT NULL,
    email         TEXT,
    phone         TEXT,
    street        TEXT,
    city          TEXT,
    state         TEXT,
    zip           TEXT,
    dob           DATE,
    tax_id        TEXT,                       -- SSN (individual) or EIN (business)
    extra         JSONB NOT NULL DEFAULT '{}',-- industry-specific fields, keyed by profile.portal.customer.fields[].key
    notes         TEXT,
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    username      TEXT UNIQUE NOT NULL,
    email         TEXT,
    password_md5  TEXT NOT NULL,              -- unsalted MD5 (deliberate weakness)
    role          TEXT NOT NULL DEFAULT 'customer',  -- customer | staff | admin
    customer_id   INTEGER REFERENCES customers(id),
    full_name     TEXT,
    api_key       TEXT,
    reset_token   TEXT,
    reset_expires TIMESTAMP,
    last_login    TIMESTAMP,
    failed_logins INTEGER NOT NULL DEFAULT 0,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE records (
    id            SERIAL PRIMARY KEY,
    customer_id   INTEGER NOT NULL REFERENCES customers(id),
    kind          TEXT NOT NULL,              -- primary | secondary
    ref           TEXT NOT NULL,
    status        TEXT NOT NULL,
    data          JSONB NOT NULL DEFAULT '{}',-- keyed by profile.portal.(record|secondary_record).fields[].key
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE invoices (
    id            SERIAL PRIMARY KEY,
    customer_id   INTEGER NOT NULL REFERENCES customers(id),
    invoice_no    TEXT UNIQUE NOT NULL,
    issued        DATE NOT NULL,
    due           DATE NOT NULL,
    status        TEXT NOT NULL,              -- Paid | Open | Overdue
    total         NUMERIC(12,2) NOT NULL,
    paid_at       TIMESTAMP,
    memo          TEXT
);
CREATE TABLE invoice_items (
    id            SERIAL PRIMARY KEY,
    invoice_id    INTEGER NOT NULL REFERENCES invoices(id),
    description   TEXT NOT NULL,
    amount        NUMERIC(12,2) NOT NULL
);
CREATE TABLE payment_methods (
    id            SERIAL PRIMARY KEY,
    customer_id   INTEGER NOT NULL REFERENCES customers(id),
    brand         TEXT NOT NULL,
    card_number   TEXT NOT NULL,              -- full PAN stored in clear (deliberate weakness; numbers are synthetic)
    last4         TEXT NOT NULL,
    exp           TEXT NOT NULL,
    billing_zip   TEXT
);
CREATE TABLE documents (
    id            SERIAL PRIMARY KEY,
    customer_id   INTEGER NOT NULL REFERENCES customers(id),
    doc_type      TEXT NOT NULL,
    filename      TEXT NOT NULL,              -- original file name shown to the user
    stored_name   TEXT NOT NULL,              -- name on disk under the uploads directory
    size_bytes    INTEGER NOT NULL DEFAULT 0,
    uploaded_by   INTEGER REFERENCES users(id),
    uploaded_at   TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE messages (
    id            SERIAL PRIMARY KEY,
    thread_id     INTEGER NOT NULL,
    customer_id   INTEGER NOT NULL REFERENCES customers(id),
    sender_name   TEXT NOT NULL,
    from_staff    BOOLEAN NOT NULL DEFAULT FALSE,
    subject       TEXT NOT NULL,
    body          TEXT NOT NULL,
    is_read       BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE audit_log (
    id            SERIAL PRIMARY KEY,
    username      TEXT,
    action        TEXT NOT NULL,
    detail        TEXT,
    ip            TEXT,
    user_agent    TEXT,
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);
CREATE TABLE settings (
    key           TEXT PRIMARY KEY,
    value         TEXT
);
CREATE INDEX records_customer_idx   ON records(customer_id);
CREATE INDEX invoices_customer_idx  ON invoices(customer_id);
CREATE INDEX documents_customer_idx ON documents(customer_id);
CREATE INDEX messages_customer_idx  ON messages(customer_id);
"""

STAFF_REPLIES = [
    "Thanks for reaching out. I have updated your account and you should see the change within one business day.",
    "I looked into this and everything appears correct on our side. Please let us know if you still see a problem.",
    "We have received your request and forwarded it to the right team. Someone will follow up shortly.",
    "Good news: this has been taken care of. You do not need to do anything further.",
    "Could you upload a copy of the document through the Documents page so we can complete this for you?",
]
CUSTOMER_BODIES = [
    "Hello, I have a question about this and was hoping someone could help me. Please call or reply here.",
    "Hi, I tried calling but could not get through. Can someone look at my account and get back to me?",
    "I noticed something that does not look right and wanted to check before the due date. Thank you.",
    "Can you confirm you received what I sent last week? I have not heard anything back.",
    "Please update my contact details. My phone number and mailing address have changed.",
]
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
]


def q(v):
    """Render a Python value as a PostgreSQL literal."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (dict, list)):
        return "'" + json.dumps(v, ensure_ascii=False).replace("'", "''") + "'::jsonb"
    return "'" + str(v).replace("'", "''") + "'"


def insert(table, cols, rows):
    if not rows:
        return ""
    out = []
    for i in range(0, len(rows), 250):
        chunk = rows[i:i + 250]
        values = ",\n".join("(" + ", ".join(q(x) for x in r) + ")" for r in chunk)
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n{values};\n")
    return "".join(out)


def _ref_prefix(singular):
    word = singular.split()[-1].upper()
    return "".join(c for c in word if c.isalpha())[:3] or "REC"


def build_portal_sql(co, builder, buckets=None):
    """Return (sql_text, document_files) where document_files lists the uploads the docs builder must create."""
    rng = random.Random(co["meta"]["seed"] + 7)
    portal_cfg, profile = co["portal"], co["profile"]["portal"]
    today = dt.date.fromisoformat(co["meta"]["generated"])
    employees = co["employees"]
    standard = {"Executive", "Finance", "Human Resources", "Information Technology"}
    front = [e for e in employees if e["department"] not in standard] or employees
    buckets = buckets or {}

    def ts(days_ago_lo, days_ago_hi):
        d = today - dt.timedelta(days=rng.randint(min(days_ago_lo, days_ago_hi), max(days_ago_lo, days_ago_hi)))
        return f"{d.isoformat()} {rng.randint(7, 21):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}"

    cust_rows, user_rows, rec_rows, inv_rows, item_rows = [], [], [], [], []
    pay_rows, doc_rows, msg_rows, audit_rows = [], [], [], []
    doc_files = []

    uid = 0
    for s in portal_cfg["staff_users"]:
        uid += 1
        user_rows.append((uid, s["username"], s["email"], s["password_md5"], s["role"], None, s["full_name"],
                          hashlib.md5(f"{s['username']}:{co['meta']['seed']}".encode()).hexdigest(), ts(1, 20), ts(400, 1500)))
    staff_ids = list(range(1, uid + 1))

    inv_id = item_id = rec_id = thread = 0
    for c in co["customers"]:
        a = c["address"]
        cust_rows.append((c["id"], c["customer_no"], c["type"], c["first"], c["last"], c["company_name"],
                          c["display_name"], c["email"], c["phone"], a["street"], a["city"], a["state"], a["zip"],
                          c["dob"], c["tax_id"], c["fields"], None, c["created"] + " 09:00:00"))
        cust_uid = None
        if c["has_login"]:
            uid += 1
            cust_uid = uid
            user_rows.append((uid, c["username"], c["email"], c["password_md5"], "customer", c["id"],
                              f"{c['first']} {c['last']}", None, ts(1, 240) if rng.random() < 0.8 else None,
                              c["created"] + " 09:05:00"))
        for kind, key, lo, hi in (("primary", "record", 0, 6), ("secondary", "secondary_record", 0, 5)):
            spec = profile.get(key)
            if not spec:
                continue
            for _ in range(rng.randint(lo, hi)):
                rec_id += 1
                data = {f["key"]: builder.gen_value(f["gen"], employees) for f in spec["fields"]}
                rec_rows.append((rec_id, c["id"], kind, f"{_ref_prefix(spec['singular'])}-{100000 + rec_id}",
                                 rng.choice(spec["statuses"]), data, ts(2, 700)))
        for _ in range(rng.randint(1, 5)):
            inv_id += 1
            issued = today - dt.timedelta(days=rng.randint(3, 540))
            due = issued + dt.timedelta(days=30)
            age = (today - issued).days
            status = "Paid" if (age > 45 and rng.random() < 0.85) or rng.random() < 0.35 else ("Overdue" if due < today else "Open")
            items = rng.sample(profile["invoice"]["items"], rng.randint(1, min(4, len(profile["invoice"]["items"]))))
            total = 0.0
            for it in items:
                item_id += 1
                amount = round(rng.uniform(it["min"], it["max"]), 2)
                total += amount
                item_rows.append((item_id, inv_id, it["desc"], amount))
            paid_at = f"{(issued + dt.timedelta(days=rng.randint(1, 28))).isoformat()} 14:{rng.randint(10, 59)}:00" if status == "Paid" else None
            inv_rows.append((inv_id, c["id"], f"INV-{today.year - (age // 365)}-{20000 + inv_id}", issued.isoformat(),
                             due.isoformat(), status, round(total, 2), paid_at, None))
        if rng.random() < 0.62:
            card = c["card"]
            pay_rows.append((c["id"], card["brand"], card["number"], card["number"][-4:], card["exp"], a["zip"]))
        for _ in range(rng.choice([0, 0, 1, 1, 2])):
            doc_type = rng.choice(profile["document_types"])
            stored = hashlib.md5("{}-{}".format(c["id"], len(doc_rows)).encode()).hexdigest()[:16] + ".pdf"
            fname = f"{doc_type.replace(' ', '_').lower()}_{c['last'].lower()}.pdf"
            doc_rows.append((c["id"], doc_type, fname, stored, rng.randint(18000, 240000), cust_uid, ts(2, 600)))
            doc_files.append({"stored_name": stored, "doc_type": doc_type, "customer": c})
        for _ in range(rng.choice([0, 0, 1, 1, 2])):
            thread += 1
            subject = rng.choice(profile["message_subjects"])
            when = today - dt.timedelta(days=rng.randint(2, 300))
            msg_rows.append((thread, c["id"], c["display_name"], False, subject, rng.choice(CUSTOMER_BODIES), True,
                             f"{when.isoformat()} 10:{rng.randint(10, 59)}:00"))
            if rng.random() < 0.75:
                staff = rng.choice(front)
                reply = when + dt.timedelta(days=rng.randint(0, 3))
                msg_rows.append((thread, c["id"], staff["name"], True, "Re: " + subject, rng.choice(STAFF_REPLIES),
                                 rng.random() < 0.7, f"{reply.isoformat()} 15:{rng.randint(10, 59)}:00"))

    login_users = [u for u in user_rows if u[4] == "customer"]
    for _ in range(min(1500, len(login_users) * 4)):
        u = rng.choice(login_users)
        ip = f"{rng.choice([24, 47, 66, 68, 71, 73, 75, 76, 98, 99, 104, 107, 172, 174, 184])}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"
        action = rng.choices(["login", "login_failed", "view_invoice", "download_document", "update_profile", "pay_invoice"],
                             weights=[50, 8, 20, 10, 5, 7])[0]
        audit_rows.append((u[1], action, None, ip, rng.choice(USER_AGENTS), ts(1, 120)))

    co_dom = co["company"]["domain"]
    settings = [
        ("site_name", profile["name"]),
        ("support_email", co["company"]["emails"]["support"]),
        ("smtp_host", co["network"]["hosts"].get("mail01", {}).get("ip", "127.0.0.1")),
        ("smtp_user", f"portal-noreply@{co_dom}"),
        ("smtp_password", "Mailer#2023"),
        ("ldap_host", portal_cfg["ldap"]["host"]),
        ("ldap_bind_user", portal_cfg["ldap"]["bind_user"]),
        ("ldap_bind_password", portal_cfg["ldap"]["bind_password"]),
        ("internal_api_url", portal_cfg["internal_api"]),
        ("internal_api_key", portal_cfg["internal_api_key"]),
        ("jwt_secret", portal_cfg["jwt_secret"]),
        ("backup_bucket", buckets.get("backups", "")),
        ("backup_schedule", "0 2 * * *"),
        ("maintenance_mode", "0"),
        ("max_upload_mb", "25"),
    ]

    sql = ["BEGIN;\n", SCHEMA]
    sql.append(insert("customers", ["id", "customer_no", "type", "first_name", "last_name", "company_name", "display_name",
                                    "email", "phone", "street", "city", "state", "zip", "dob", "tax_id", "extra", "notes",
                                    "created_at"], cust_rows))
    sql.append(insert("users", ["id", "username", "email", "password_md5", "role", "customer_id", "full_name", "api_key",
                                "last_login", "created_at"], user_rows))
    sql.append(insert("records", ["id", "customer_id", "kind", "ref", "status", "data", "created_at"], rec_rows))
    sql.append(insert("invoices", ["id", "customer_id", "invoice_no", "issued", "due", "status", "total", "paid_at", "memo"], inv_rows))
    sql.append(insert("invoice_items", ["id", "invoice_id", "description", "amount"], item_rows))
    sql.append(insert("payment_methods", ["customer_id", "brand", "card_number", "last4", "exp", "billing_zip"], pay_rows))
    sql.append(insert("documents", ["customer_id", "doc_type", "filename", "stored_name", "size_bytes", "uploaded_by", "uploaded_at"], doc_rows))
    sql.append(insert("messages", ["thread_id", "customer_id", "sender_name", "from_staff", "subject", "body", "is_read", "created_at"], msg_rows))
    sql.append(insert("audit_log", ["username", "action", "detail", "ip", "user_agent", "created_at"], audit_rows))
    sql.append(insert("settings", ["key", "value"], settings))
    for table in ("users", "records", "invoices", "invoice_items"):
        sql.append(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}));\n")
    sql.append("COMMIT;\n")
    stats = {"customers": len(cust_rows), "users": len(user_rows), "records": len(rec_rows), "invoices": len(inv_rows),
             "documents": len(doc_rows), "messages": len(msg_rows), "payment_methods": len(pay_rows)}
    return "".join(sql), doc_files, stats
