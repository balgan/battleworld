"""Source-control and CI content for dev01: Gitea repositories with full history, Jenkins jobs and build records.

    python3 -m generator.gitgen build/sample/company.json <out_dir>

``build(co, builder, out_dir, repo_root)`` fills ``out_dir`` with everything the dev01 role replays at install
time (see README.txt in the output for the exact layout). The company's IT staff are the commit authors, the
application repositories are built from the real sources under ``apps/`` and every repository carries the kind
of credentials a small IT team leaves behind in history. ``secrets.json`` is the answer key.

Deterministic: the same company.json always produces the same output. Stdlib only, Python 3.8+.
"""
import datetime as dt
import hashlib
import json
import os
import pathlib
import random
import re
import shutil
import sys
import textwrap
from xml.sax.saxutils import escape as xml_escape

FORMAT_VERSION = 1
MAX_FILE_BYTES = 4 * 1024 * 1024

# Placeholders that only the install-time seeder can resolve.
PH_GITEA_TOKEN = "@@GITEA_TOKEN@@"
PH_DEPLOY_KEY = "@@DEPLOY_SSH_PRIVATE_KEY@@"

# Directories and files of the application sources that never go into the company's repositories: test rigs,
# runtime state and anything that documents the weaknesses.
SKIP_DIRS = {"tests", "test", "storage", "__pycache__", ".git", ".idea", ".vscode", "node_modules", ".pytest_cache"}
SKIP_NAME = re.compile(r"(?i)^(vulnerabilit|vulns?[._-]|exploit|solution|walkthrough|answer|writeup|attack|"
                       r"hints?[._-]|poc[._-]|\.ds_store$|thumbs\.db$)|\.(pyc|pyo|swp|orig|rej)$")
DOC_EXT = (".md", ".txt", ".rst", ".adoc")
DOC_LABELS = re.compile(r"(?i)intentional(ly)?[ -]+(vulnerab|weak|insecure)|deliberate(ly)?[ -]+(vulnerab|weak|insecure)|"
                        r"cyber[ -]?range|\bCTF\b|answer key|\bVULNERABILIT|attack path|red[ -]?team|\bexploit")
SRC_LABELS = re.compile(r"(?i)intentional(ly)?[ -]+(vulnerab|weak|insecure)|deliberate(ly)?[ -]+(vulnerab|weak|insecure)|"
                        r"cyber[ -]?range|answer key|\bVULN(ERABLE|ERABILITY)?\s*[:(]")

FALLBACK_IPS = {"edge01": "10.10.10.10", "web01": "10.10.10.20", "mail01": "10.10.10.30", "dc01": "10.10.20.10",
                "ca01": "10.10.20.11", "fs01": "10.10.20.12", "iis01": "10.10.20.13", "app01": "10.10.20.20",
                "dev01": "10.10.20.30", "k8s01": "10.10.40.10"}

TZ_BASE = {}
for _st in "CT DE FL GA IN KY ME MD MA MI NH NJ NY NC OH PA RI SC VT VA WV DC".split():
    TZ_BASE[_st] = (-5, True)
for _st in "AL AR IL IA KS LA MN MS MO NE ND OK SD TN TX WI".split():
    TZ_BASE[_st] = (-6, True)
for _st in "CO ID MT NM UT WY".split():
    TZ_BASE[_st] = (-7, True)
for _st in "CA NV OR WA".split():
    TZ_BASE[_st] = (-8, True)
TZ_BASE.update({"AZ": (-7, False), "AK": (-9, True), "HI": (-10, False)})


# ====================================================================================================== helpers
def fill(text, **kw):
    """Dedent a template and substitute %%name%% markers. Unknown names are an error."""
    text = textwrap.dedent(text).lstrip("\n")
    return re.sub(r"%%(\w+)%%", lambda m: str(kw[m.group(1)]), text)


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def php_str(value):
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def sh_sq(value):
    """Single-quote a value for a shell script."""
    return "'" + str(value).replace("'", "'\\''") + "'"


def xtrace(value):
    """How bash -x prints a word: bare when harmless, single-quoted otherwise."""
    value = str(value)
    return value if re.match(r"^[A-Za-z0-9_@%+=:,./-]+$", value) else sh_sq(value)


def nth_weekday(year, month, weekday, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(days=7 * (n - 1))


def utc_offset(state, day):
    base, dst = TZ_BASE.get(state, (-5, True))
    if dst and nth_weekday(day.year, 3, 6, 2) <= day < nth_weekday(day.year, 11, 6, 1):
        base += 1
    return base


class Exe(object):
    """Marks a file's content as executable (mode 100755)."""

    def __init__(self, content):
        self.content = content


def to_bytes(content):
    if isinstance(content, Exe):
        content = content.content
    return content.encode("utf-8") if isinstance(content, str) else bytes(content)


def schedule(rng, flags, start, end, gamma=1.0):
    """Spread commits over [start, end] the way people work: bursts on a day, gaps of days or weeks between.

    flags[i] is "new" (first commit of a new day), "same" (minutes after the previous one) or None (either).
    Returns naive local datetimes in strictly increasing order.
    """
    sessions = []
    for i, flag in enumerate(flags):
        if i == 0 or flag == "new" or (flag is None and (rng.random() < 0.62 or len(sessions[-1]) >= 4)):
            sessions.append([i])
        else:
            sessions[-1].append(i)
    while start.weekday() >= 5:
        start += dt.timedelta(days=1)
    span = max((end - start).days, len(sessions))
    last_off = span
    while last_off > 1 and (start + dt.timedelta(days=last_off)).weekday() >= 5:
        last_off -= 1
    offsets = {0}
    if len(sessions) > 1:
        offsets.add(last_off)
    guard = 0
    while len(offsets) < len(sessions) and guard < 200000:
        guard += 1
        off = int(span * (rng.random() ** gamma))
        day = start + dt.timedelta(days=off)
        if day.weekday() >= 5 and rng.random() > 0.03:
            continue
        offsets.add(off)
    off = 0
    while len(offsets) < len(sessions):
        off += 1
        offsets.add(off)
    out = [None] * len(flags)
    last = None
    for session, off in zip(sessions, sorted(offsets)):
        day = start + dt.timedelta(days=off)
        hour = rng.randint(19, 22) if rng.random() < 0.1 else rng.choice([8, 9, 9, 10, 10, 11, 11, 13, 14, 14, 15, 15, 16, 16, 17])
        when = dt.datetime(day.year, day.month, day.day, hour, rng.randint(0, 59), rng.randint(0, 59))
        for idx in session:
            if last is not None and when <= last:
                when = last + dt.timedelta(minutes=rng.randint(3, 20), seconds=rng.randint(1, 59))
            out[idx] = last = when
            when = when + dt.timedelta(minutes=rng.randint(4, 70), seconds=rng.randint(0, 59))
    return out


# ====================================================================================================== context
class Ctx(object):
    def __init__(self, co, repo_root):
        self.co = co
        self.repo_root = pathlib.Path(repo_root) if repo_root else None
        self.seed = int(co["meta"]["seed"]) + 202
        self.rng = random.Random(self.seed)
        self.today = dt.date.fromisoformat(co["meta"]["generated"])
        c = co["company"]
        self.company = c["name"]
        self.legal = c.get("legal_name", c["name"])
        self.short = c.get("short_name") or c["name"].split()[0]
        self.org = slugify(self.short) or "company"
        self.domain = c["domain"]
        self.state = c["hq"]["state"]
        self.city = c["hq"]["city"]
        self.ad_dns = co["ad"]["dns_domain"]
        self.netbios = co["ad"]["netbios"]
        self.base_dn = co["ad"]["base_dn"]
        self.hosts = co["network"]["hosts"]
        self.subnets = co["network"]["subnets"]
        self.inst = co["meta"]["instance_id"]
        cloud = co.get("cloud") or {}
        self.project = cloud.get("project") or "%s-prod" % self.inst
        self.zone = cloud.get("zone") or "us-central1-a"
        self.region = cloud.get("region") or self.zone.rsplit("-", 1)[0]
        buckets = cloud.get("buckets") or {}
        self.backups_bucket = buckets.get("backups") or "%s-backups" % self.inst
        key = cloud.get("deploy_key_json")
        self.deploy_key_json = key if isinstance(key, str) and key.strip() else ""
        self.svc = {s["sam"]: s for s in co["service_accounts"]}
        self.creds = co["credentials"]
        self.portal = co["portal"]
        prof = co.get("profile") or {}
        pp = prof.get("portal") or {}
        self.portal_name = pp.get("name") or "%s Portal" % self.short
        self.customers = (pp.get("customer") or {}).get("plural") or "customers"
        self.customer = (pp.get("customer") or {}).get("singular") or "customer"
        self.records = (pp.get("record") or {}).get("plural") or "records"
        internal = prof.get("internal") or {}
        self.intranet_name = internal.get("intranet_name") or "Intranet"
        self.lob_app = internal.get("lob_app") or "line-of-business system"
        self.deploy_user = self.creds["linux_deploy"]["username"]
        self.deploy_pass = self.creds["linux_deploy"]["password"]
        self.gitea_admin = self.creds["gitea_admin"]["username"]
        self.jenkins_admin = self.creds["jenkins_admin"]

        it = [e for e in co["employees"] if e.get("is_it")]
        if not it:
            raise ValueError("company has no IT staff to author the repositories")
        by = {e["persona"]: e for e in it if e.get("persona")}
        self.it = it
        self.dev = by.get("sysadmin") or it[0]
        self.lead = by.get("it_lead") or self.dev
        self.help = by.get("helpdesk") or it[-1]
        others = [e for e in it if e not in (self.dev, self.lead, self.help)]
        self.dev2 = next((e for e in others if re.search(r"Admin|Engineer|Develop|Analyst", e["title"])), None) \
            or (others[0] if others else self.dev)
        self.net = next((e for e in others if re.search(r"Network|Security|Infrastructure", e["title"])), None) or self.dev2
        self.roles = {"dev": self.dev, "dev2": self.dev2, "net": self.net, "help": self.help, "lead": self.lead}
        self.gitea_url = "http://%s:3000" % self.ip("dev01")
        self.jenkins_url = "http://%s:8080" % self.ip("dev01")

    def ip(self, host):
        meta = self.hosts.get(host)
        return meta["ip"] if meta else FALLBACK_IPS.get(host, "10.10.20.99")

    def has(self, host):
        return host in self.hosts

    def sub_rng(self, label):
        return random.Random("%d:%s" % (self.seed, label))

    def days_ago(self, n):
        return self.today - dt.timedelta(days=n)

    def author(self, role, day):
        """The employee who plays `role`, unless they had not been hired yet on `day`."""
        person = self.roles.get(role, self.dev)
        if person["hired"] <= day.isoformat():
            return person
        earlier = [e for e in (self.dev, self.dev2, self.net, self.lead, self.help) if e["hired"] <= day.isoformat()]
        return earlier[0] if earlier else min(self.it, key=lambda e: e["hired"])

    def local_iso(self, when):
        off = utc_offset(self.state, when.date())
        return "%s%+03d:00" % (when.strftime("%Y-%m-%dT%H:%M:%S"), off)

    def to_utc(self, when):
        return when - dt.timedelta(hours=utc_offset(self.state, when.date()))


# ====================================================================================================== repository model
class Repo(object):
    def __init__(self, ctx, owner, name, description, owner_type="org", private=False, topics=(), website="",
                 start_days=540, end_days=10, gamma=1.0):
        self.ctx = ctx
        self.owner = owner
        self.name = name
        self.owner_type = owner_type
        self.description = description
        self.private = private
        self.topics = list(topics)
        self.website = website
        self.start = ctx.days_ago(start_days)
        self.end = ctx.days_ago(max(1, end_days))
        self.gamma = gamma
        self.rng = ctx.sub_rng("repo:%s/%s" % (owner, name))
        self.steps = []
        self.secrets = []
        self.commits = []
        self.blobs = {}
        self.tree = {}

    @property
    def full_name(self):
        return "%s/%s" % (self.owner, self.name)

    def add(self, who, message, changes, when=None, tag=None):
        """Queue a commit. changes: path -> str | bytes | Exe(...) | None (delete). Returns the commit index."""
        self.steps.append({"who": who, "message": message, "changes": dict(changes), "when": when, "tag": tag})
        return len(self.steps) - 1

    def secret(self, commit, path, kind, what, value, **extra):
        entry = {"repo": self.full_name, "commit": commit, "path": path, "kind": kind, "what": what, "value": value}
        entry.update(extra)
        self.secrets.append(entry)
        return entry

    def finalize(self):
        ctx = self.ctx
        times = schedule(self.rng, [s["when"] for s in self.steps], self.start, self.end, self.gamma)
        tree = {}
        index_map = {}
        for i, (step, when) in enumerate(zip(self.steps, times)):
            changes = []
            for path in sorted(step["changes"]):
                content = step["changes"][path]
                if content is None:
                    if path in tree:
                        del tree[path]
                        changes.append({"op": "delete", "path": path})
                    continue
                data = to_bytes(content)
                mode = "100755" if isinstance(content, Exe) else "100644"
                digest = hashlib.sha256(data).hexdigest()
                if tree.get(path) == (digest, mode):
                    continue
                self.blobs[digest] = data
                changes.append({"op": "modify" if path in tree else "add", "path": path, "mode": mode,
                                "blob": "blobs/" + digest})
                tree[path] = (digest, mode)
            if not changes:
                index_map[i] = None
                continue
            person = ctx.author(step["who"], when.date())
            index_map[i] = len(self.commits)
            commit = {"id": len(self.commits), "branch": "main", "parent": None,
                      "author": {"name": person["name"], "email": person["email"], "username": person["sam"]},
                      "date": ctx.local_iso(when), "message": step["message"], "changes": changes}
            if step["tag"]:
                commit["tags"] = [step["tag"]]
            self.commits.append(commit)
        self.tree = tree
        head = {path: self.blobs[digest] for path, (digest, _) in tree.items()}
        for s in self.secrets:
            s["commit"] = index_map.get(s["commit"])
            if s.get("removed_in") is not None:
                s["removed_in"] = index_map.get(s["removed_in"])
            if s.get("also_in"):
                s["also_in"] = [index_map[a] for a in s["also_in"] if index_map.get(a) is not None]
            needle = str(s["value"]).encode("utf-8")
            s["in_head"] = any(needle in data for data in head.values()) if len(needle) > 40 else \
                (s["path"] in head and needle in head[s["path"]])
            s["date"] = self.commits[s["commit"]]["date"] if s["commit"] is not None else None
        return self

    def first_date(self):
        return self.commits[0]["date"]

    def last_date(self):
        return self.commits[-1]["date"]

    def meta(self):
        return {"name": self.name, "owner": self.owner, "owner_type": self.owner_type,
                "description": self.description, "private": self.private, "website": self.website,
                "topics": self.topics, "default_branch": "main", "commit_count": len(self.commits),
                "tags": [t for c in self.commits for t in c.get("tags", [])],
                "created": self.first_date(), "updated": self.last_date(),
                "pushed_by": self.commits[-1]["author"]["username"]}


# ====================================================================================================== application sources
def load_app_tree(ctx, name, warnings):
    """Read apps/<name>/ into {path: bytes | Exe}. Returns {} when the directory is missing or empty."""
    files = {}
    if ctx.repo_root is None:
        return files
    root = ctx.repo_root / "apps" / name
    if not root.is_dir():
        return files
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            full = pathlib.Path(dirpath) / fn
            rel = full.relative_to(root).as_posix()
            if SKIP_NAME.search(fn) or full.is_symlink():
                continue
            try:
                if full.stat().st_size > MAX_FILE_BYTES:
                    continue
                data = full.read_bytes()
            except OSError:
                continue
            text = None
            if b"\0" not in data[:4096]:
                try:
                    text = data.decode("utf-8")
                except UnicodeDecodeError:
                    text = None
            if text is not None:
                if fn.lower().endswith(DOC_EXT) and DOC_LABELS.search(text):
                    continue
                if SRC_LABELS.search(text):
                    warnings.append("apps/%s/%s: source text contains wording that labels a weakness" % (name, rel))
            files[rel] = Exe(data) if os.access(str(full), os.X_OK) else data
    return files


def take(files, done, *patterns):
    """Move every not-yet-committed file matching one of the regexes into a change set."""
    out = {}
    for path in sorted(files):
        if path in done:
            continue
        if any(re.search(p, path) for p in patterns):
            out[path] = files[path]
            done.add(path)
    return out


def text_of(content):
    data = to_bytes(content)
    return data.decode("utf-8", "replace")


def php_function_cuts(text):
    """Line indexes where top-level PHP functions (with their comment block) start, and their names."""
    lines = text.split("\n")
    cuts = []
    for i, line in enumerate(lines):
        m = re.match(r"^function\s+(\w+)\s*\(", line)
        if not m:
            continue
        start = i
        while start > 0 and re.match(r"^\s*(/\*\*|\*|\*/|//)", lines[start - 1]):
            start -= 1
        while start > 0 and lines[start - 1].strip() == "":
            start -= 1
        cuts.append((start, m.group(1)))
    return lines, cuts


def grow_php_functions(text, parts):
    """Split a file of top-level functions into `parts` cumulative versions: [(text, [new function names])]."""
    lines, cuts = php_function_cuts(text)
    if len(cuts) < parts * 3:
        return [(text, [])]
    first = int(len(cuts) * 0.5)
    bounds = [first + int((len(cuts) - first) * k / (parts - 1)) for k in range(parts - 1)] + [len(cuts)]
    versions, prev = [], 0
    for k, b in enumerate(bounds):
        names = [n for _, n in cuts[prev:b]]
        if b >= len(cuts):
            versions.append((text, names))
        else:
            body = "\n".join(lines[:cuts[b][0]]).rstrip("\n") + "\n"
            versions.append((body, names))
        prev = b
    return [v for i, v in enumerate(versions) if i == 0 or v[1]]


def py_blocks(text):
    """Split a Python module into (preamble lines, [top-level blocks], tail lines).

    A block is a decorated or plain top-level def/class with everything up to the next one. The tail is the
    ``if __name__ == "__main__"`` section.
    """
    lines = text.split("\n")
    starts = []
    i = 0
    while i < len(lines):
        if re.match(r"^(@|def |class |async def )", lines[i]):
            j = i
            while j < len(lines) and lines[j].startswith("@"):
                j += 1
                while j < len(lines) and not re.match(r"^(@|def |class |async def )", lines[j]):
                    j += 1
            starts.append(i)
            i = j + 1
        else:
            i += 1
    tail_at = next((k for k, line in enumerate(lines) if re.match(r"^if __name__\s*==", line)), len(lines))
    starts = [s for s in starts if s < tail_at]
    if not starts:
        return lines, [], []
    # Pull the comment lines directly above a block into the block.
    fixed = []
    for s in starts:
        while s > 0 and lines[s - 1].startswith("#"):
            s -= 1
        fixed.append(s)
    blocks = []
    for k, s in enumerate(fixed):
        e = fixed[k + 1] if k + 1 < len(fixed) else tail_at
        blocks.append(lines[s:e])
    return lines[:fixed[0]], blocks, lines[tail_at:]


def grow_python(text, parts):
    """Cumulative versions of a single-file service: [(text, routes added, function names added)]."""
    pre, blocks, tail = py_blocks(text)
    if len(blocks) < parts * 3:
        return [(text, [], [])]
    first = max(3, int(len(blocks) * 0.4))
    bounds = [first + int((len(blocks) - first) * k / (parts - 1)) for k in range(parts - 1)] + [len(blocks)]
    versions, prev = [], 0
    for b in bounds:
        added = blocks[prev:b]
        routes, names = [], []
        for blk in added:
            for line in blk:
                m = re.match(r"^@\w+\.(?:route|get|post|put|delete)\(\s*[\"']([^\"']+)", line)
                if m:
                    routes.append(m.group(1))
                m = re.match(r"^(?:async )?def (\w+)|^class (\w+)", line)
                if m:
                    names.append(m.group(1) or m.group(2))
        if b >= len(blocks):
            body = text
        else:
            body = "\n".join(pre + [ln for blk in blocks[:b] for ln in blk] + tail)
            if not body.endswith("\n"):
                body += "\n"
        versions.append((body, routes, names))
        prev = b
    return versions


def route_topic(routes, names):
    """A commit subject for a batch of new handlers."""
    topics = []
    for r in routes:
        segs = [s for s in r.strip("/").split("/") if s and not s.startswith("<") and s not in ("api", "v1", "v2")]
        if segs and segs[0] not in topics:
            topics.append(segs[0])
    if topics:
        shown = topics[:3]
        return "add %s endpoint%s" % (", ".join(shown) + (" + more" if len(topics) > 3 else ""),
                                       "s" if len(topics) > 1 or len(routes) > 1 else "")
    if names:
        return "add %s helper%s" % (", ".join(n.strip("_") for n in names[:2]), "s" if len(names) > 1 else "")
    return "more work on the api"


def version_walk(final, steps):
    """[oldest .. final] for a dotted version, stepping the patch number down."""
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", final)
    if not m:
        return [final]
    major, minor, patch = (int(x) for x in m.groups())
    out = []
    for k in range(steps, -1, -1):
        p, mi = patch - k, minor
        while p < 0 and mi > 0:
            mi -= 1
            p += 6
        if p < 0:
            continue
        out.append("%d.%d.%d" % (major, mi, p))
    return out or [final]


# ====================================================================================================== customer-portal
PORTAL_CONFIG_FALLBACK = r"""<?php
/**
 * Portal configuration.
 */

// Database (PostgreSQL)
define('DB_HOST', '127.0.0.1');
define('DB_PORT', 5432);
define('DB_NAME', 'portal');
define('DB_USER', 'portal_app');
define('DB_PASS', 'changeme');

// Token signing and application secret
define('JWT_SECRET', 'changeme');
define('APP_SECRET', 'changeme');

// Back-office integration API
define('INTERNAL_API_URL', 'http://127.0.0.1:8000');
define('INTERNAL_API_KEY', 'changeme');

// Directory (staff single sign-on lookups)
define('LDAP_HOST', '127.0.0.1');
define('LDAP_BIND_USER', 'svc_portal@example.lan');
define('LDAP_BIND_PASS', 'changeme');

// Paths
define('UPLOAD_DIR', '/var/www/portal/public/uploads');
define('SITE_JSON', '/etc/battleworld/site.json');

define('APP_DEBUG', true);
"""

PORTAL_PLACEHOLDER = {
    "public/index.php": r"""<?php
require dirname(__DIR__) . '/src/bootstrap.php';

$page = isset($_GET['p']) ? preg_replace('/[^a-z_]/', '', $_GET['p']) : 'home';
$file = APP_ROOT . '/src/pages/' . $page . '.php';
if (!is_file($file)) {
    http_response_code(404);
    $file = APP_ROOT . '/src/pages/notfound.php';
}
require APP_ROOT . '/src/pages/_header.php';
require $file;
require APP_ROOT . '/src/pages/_footer.php';
""",
    "public/.htaccess": "RewriteEngine On\nRewriteCond %{REQUEST_FILENAME} !-f\nRewriteRule ^ index.php [QSA,L]\n",
    "src/bootstrap.php": r"""<?php
define('APP_ROOT', dirname(__DIR__));
define('APP_VERSION', '4.2.7');

$configFile = '/var/www/portal/config.php';
if (!is_file($configFile)) {
    $configFile = APP_ROOT . '/config.php';
}
require $configFile;
require APP_ROOT . '/src/lib/db.php';
session_name('PORTALSESSID');
session_start();
""",
    "src/lib/db.php": r"""<?php
function db()
{
    static $pdo = null;
    if ($pdo === null) {
        $dsn = sprintf('pgsql:host=%s;port=%d;dbname=%s', DB_HOST, DB_PORT, DB_NAME);
        $pdo = new PDO($dsn, DB_USER, DB_PASS, array(PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION));
    }
    return $pdo;
}

function db_all($sql, $args = array())
{
    $st = db()->prepare($sql);
    $st->execute($args);
    return $st->fetchAll(PDO::FETCH_ASSOC);
}
""",
    "src/pages/_header.php": "<!doctype html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\"><title>Portal</title>"
                             "<link rel=\"stylesheet\" href=\"/assets/app.css\"></head>\n<body>\n<main>\n",
    "src/pages/_footer.php": "</main>\n<footer><small>v<?php echo APP_VERSION; ?></small></footer>\n</body>\n</html>\n",
    "src/pages/home.php": "<h1>Welcome</h1>\n<p><a href=\"?p=login\">Sign in</a> to view your account.</p>\n",
    "src/pages/login.php": r"""<?php
$error = '';
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $rows = db_all('SELECT id, username FROM users WHERE username = ? AND password_md5 = ?',
        array($_POST['username'], md5($_POST['password'])));
    if ($rows) {
        $_SESSION['uid'] = $rows[0]['id'];
        header('Location: /?p=account');
        exit;
    }
    $error = 'Invalid username or password.';
}
?>
<h1>Sign in</h1>
<?php if ($error) { echo '<p class="error">' . htmlspecialchars($error) . '</p>'; } ?>
<form method="post">
  <label>Username <input name="username"></label>
  <label>Password <input name="password" type="password"></label>
  <button>Sign in</button>
</form>
""",
    "src/pages/account.php": r"""<?php
if (empty($_SESSION['uid'])) {
    header('Location: /?p=login');
    exit;
}
$rows = db_all('SELECT * FROM customers WHERE id = ?', array($_SESSION['uid']));
?>
<h1>Your account</h1>
<pre><?php echo htmlspecialchars(print_r($rows, true)); ?></pre>
""",
    "src/pages/notfound.php": "<h1>Page not found</h1>\n",
    "public/assets/app.css": "body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:48rem}\n.error{color:#b00020}\n",
}

DEFINE_RE = re.compile(r"^(\s*define\(\s*'([A-Z0-9_]+)'\s*,\s*)(.+?)(\s*\)\s*;.*)$")
SECRET_KEY_RE = re.compile(r"PASS|SECRET|_KEY$|TOKEN")


def render_php_defines(text, values, mask=False):
    """Rewrite define('KEY', value) lines: real values from `values`, or placeholders when mask is set."""
    out = []
    for line in text.split("\n"):
        m = DEFINE_RE.match(line)
        if m:
            key = m.group(2)
            if mask and SECRET_KEY_RE.search(key):
                line = m.group(1) + "'changeme'" + m.group(4)
            elif key in values:
                v = values[key]
                lit = ("true" if v else "false") if isinstance(v, bool) else str(v) if isinstance(v, int) else php_str(v)
                line = m.group(1) + lit + m.group(4)
        out.append(line)
    return "\n".join(out)


def portal_config_values(ctx, local=False):
    p = ctx.portal
    return {
        "DB_HOST": "127.0.0.1" if local else p["db"]["host"], "DB_PORT": int(p["db"]["port"]),
        "DB_NAME": p["db"]["name"], "DB_USER": p["db"]["user"], "DB_PASS": p["db"]["password"],
        "JWT_SECRET": p["jwt_secret"], "APP_SECRET": p["app_secret"],
        "INTERNAL_API_URL": "http://127.0.0.1:8000" if local else p["internal_api"],
        "INTERNAL_API_KEY": p["internal_api_key"],
        "LDAP_HOST": p["ldap"]["host"], "LDAP_BIND_USER": p["ldap"]["bind_user"],
        "LDAP_BIND_PASS": p["ldap"]["bind_password"],
        "SMTP_HOST": ctx.ip("mail01") if ctx.has("mail01") else "127.0.0.1",
        "SMTP_USER": "portal-noreply@%s" % ctx.domain,
        "BACKUP_BUCKET": ctx.backups_bucket,
    }


PORTAL_FEATURES = [
    # controller stem, commit subject, extra path patterns that belong to the feature
    ("auth", "login, registration and password reset", [r"views/auth/", r"lib/Auth\.php$", r"lib/UserPrefs\.php$"]),
    ("dashboard", "%%customer%% dashboard", [r"views/customer/dashboard", r"lib/FragmentCache\.php$"]),
    ("profile", "profile page, change password", [r"profile", r"payment_method"]),
    ("records", "%%records%%: list, detail and search", [r"record", r"search"]),
    ("documents", "document upload and download", [r"document", r"public/download\.php$", r"public/uploads/"]),
    ("invoices", "invoices and the printable invoice", [r"invoice"]),
    ("messages", "secure messages between %%customers%% and staff", [r"message", r"compose", r"thread", r"lib/Mailer\.php$"]),
    ("admin", "staff admin area", [r"views/admin/", r"layout/admin", r"lib/Charts\.php$"]),
    ("api", "json api + jwt for the mobile app people", [r"lib/Jwt\.php$", r"/api"]),
    ("admin_system", "admin: system page (backups, log viewer, diagnostics)", [r"system"]),
]


def repo_customer_portal(ctx, warnings):
    r = Repo(ctx, ctx.org, "customer-portal",
             "%s customer portal (portal.%s). PHP, PostgreSQL on app01." % (ctx.portal_name, ctx.domain),
             topics=["php", "portal", "production"], website="https://portal.%s" % ctx.domain,
             start_days=548, end_days=ctx.rng.randint(6, 16), gamma=1.25)
    files = load_app_tree(ctx, "portal", warnings)
    real = len(files) >= 3
    if not real:
        files = dict(PORTAL_PLACEHOLDER)
    sample = files.pop("config.sample.php", None)
    files.pop("config.php", None)
    sample_text = text_of(sample) if sample is not None else PORTAL_CONFIG_FALLBACK
    values = portal_config_values(ctx)
    config_v1 = render_php_defines(sample_text, portal_config_values(ctx, local=True))
    # The first config still pointed at the database on the web server itself.
    config_v2 = render_php_defines(sample_text, values)
    if config_v2 == config_v1:
        config_v2 = config_v1.replace("define('APP_DEBUG', true)", "define('APP_DEBUG', false)")
    config_sample = render_php_defines(sample_text, {"DB_HOST": "127.0.0.1", "INTERNAL_API_URL": "http://127.0.0.1:8000",
                                                     "LDAP_HOST": "127.0.0.1", "SMTP_HOST": "127.0.0.1",
                                                     "BACKUP_BUCKET": ""}, mask=True)
    config_sample = config_sample.replace("This file is generated by provisioning on managed installs; local edits\n"
                                          " * are overwritten on the next deployment.",
                                          "The real values are filled in by the Jenkins deploy job.")

    # Version history, read from the application itself.
    boot_path = next((p for p in files if p.endswith("bootstrap.php")), None)
    versions = []
    boot_final = text_of(files[boot_path]) if boot_path else ""
    vm = re.search(r"(define\('APP_VERSION',\s*')(\d+\.\d+\.\d+)('\))", boot_final)
    if vm:
        versions = version_walk(vm.group(2), 5)
    bm = re.search(r"(define\('APP_BUILD',\s*')(\d+)('\))", boot_final)

    def boot_at(k):
        text = boot_final
        if vm:
            text = text.replace(vm.group(0), vm.group(1) + versions[k] + vm.group(3))
        if bm:
            build = int(bm.group(2)) - 7 * (len(versions) - 1 - k)
            text = text.replace(bm.group(0), bm.group(1) + str(build) + bm.group(3))
        return text

    web = ctx.ip("web01")
    kw = dict(company=ctx.company, portal_name=ctx.portal_name, domain=ctx.domain, web01=web, app01=ctx.ip("app01"),
              deploy=ctx.deploy_user, gitea=ctx.gitea_url, org=ctx.org, dev=ctx.dev["first"], dev2=ctx.dev2["first"],
              customers=ctx.customers, customer=ctx.customer, records=ctx.records, jenkins=ctx.jenkins_url,
              helpdesk="helpdesk@%s" % ctx.domain)
    readme_v1 = fill("""
        # %%portal_name%%

        Customer portal for %%company%% (https://portal.%%domain%%).

        Plain PHP, no framework. PostgreSQL database `portal` lives on app01 (%%app01%%).

        ## Layout

            public/     document root (index.php is the front controller)
            src/        controllers, views, libraries
            config.php  settings for the environment

        ## Running it locally

            php -S 127.0.0.1:8080 -t public

        Needs php-pgsql and a copy of the database. Ask %%dev%% for a dump.
        """, **kw)
    readme_v2 = readme_v1 + fill("""

        ## Deploying

        `deploy/deploy.sh` copies the tree to web01 (%%web01%%, /var/www/portal) as the `%%deploy%%` user and
        restarts Apache. Run it from your own checkout, you need the %%deploy%% password.
        """, **kw)
    readme_v3 = readme_v1.replace("    config.php  settings for the environment",
                                  "    config.sample.php  template for config.php (config.php itself is NOT in git any more)") + fill("""

        ## Configuration

        Copy `config.sample.php` to `config.php` and fill in the values. Production values are written by the
        Jenkins job at deploy time. Do not commit config.php again.

        ## Deploying

        Jenkins job `portal-build-deploy` on dev01 (%%jenkins%%/job/portal-build-deploy/): press "Build Now"
        after you push to main. It runs `ci/build.sh`, then `deploy/deploy.sh` against web01 (%%web01%%).

        Problems: %%helpdesk%%
        """, **kw)
    gitignore_v1 = "*.log\n.DS_Store\n*.swp\n"
    gitignore_v2 = gitignore_v1 + "storage/\npublic/uploads/*\n!public/uploads/.gitkeep\n"
    gitignore_v3 = gitignore_v2 + "config.php\n*.tgz\n"
    deploy_v1 = fill("""
        #!/bin/bash
        # Copy the portal to web01 and restart apache.
        set -e
        HOST=%%web01%%
        cd "$(dirname "$0")/.."
        tar czf /tmp/portal.tgz --exclude=.git --exclude=deploy .
        scp /tmp/portal.tgz %%deploy%%@$HOST:/tmp/portal.tgz
        ssh %%deploy%%@$HOST "sudo tar xzf /tmp/portal.tgz -C /var/www/portal && sudo systemctl restart apache2"
        rm -f /tmp/portal.tgz
        echo "deployed to $HOST"
        """, **kw)
    deploy_v2 = fill("""
        #!/bin/bash
        # Copy a built portal tarball to web01 and restart apache.
        # Called by the Jenkins job portal-build-deploy; DEPLOY_KEY is the ssh key from the Jenkins credential store.
        set -e
        HOST=${DEPLOY_HOST:-%%web01%%}
        TARBALL=${1:?usage: deploy.sh <tarball>}
        SSH_OPTS="-o StrictHostKeyChecking=no"
        [ -n "$DEPLOY_KEY" ] && SSH_OPTS="$SSH_OPTS -i $DEPLOY_KEY"

        scp $SSH_OPTS "$TARBALL" %%deploy%%@$HOST:/tmp/portal.tgz
        ssh $SSH_OPTS %%deploy%%@$HOST "sudo tar xzf /tmp/portal.tgz -C /var/www/portal && sudo systemctl restart apache2 && rm -f /tmp/portal.tgz"
        echo "deployed $(basename "$TARBALL") to $HOST"
        """, **kw)
    build_sh = fill(r"""
        #!/bin/bash
        # CI build: syntax-check every PHP file and pack a tarball for deploy/deploy.sh.
        set -e
        cd "$(dirname "$0")/.."
        VERSION=$(sed -n "s/.*APP_VERSION', '\([0-9.]*\)'.*/\1/p" src/bootstrap.php)
        echo "portal $VERSION build ${BUILD_NUMBER:-local}"
        find public src -name '*.php' -print0 | xargs -0 -n1 php -l > /dev/null
        OUT=${OUT:-/tmp/portal-$VERSION-${BUILD_NUMBER:-0}.tgz}
        tar czf "$OUT" --exclude=.git --exclude=ci --exclude=deploy --exclude='*.tgz' .
        echo "$OUT"
        """, **kw)

    changelog = ["# Changelog\n"]

    def changelog_add(version, lines):
        changelog.insert(1, "\n## %s\n\n%s\n" % (version, "\n".join("- " + ln[:1].upper() + ln[1:] for ln in lines)))
        return "".join(changelog)

    done = set()
    core = take(files, done, r"^public/index\.php$", r"^public/\.htaccess$", r"(^|/)bootstrap\.php$", r"^src/routes\.php$",
                r"^src/lib/(helpers|Database|View|Site|Logger|db)\.php$", r"^src/views/layout/(?!admin)", r"^src/views/errors/",
                r"^public/assets/", r"^src/pages/_")
    if boot_path and versions:
        core[boot_path] = boot_at(0)
    helpers_path = next((p for p in core if p.endswith("lib/helpers.php")), None)
    helper_versions = grow_php_functions(text_of(core[helpers_path]), 3) if helpers_path else []
    if len(helper_versions) > 1:
        core[helpers_path] = helper_versions[0][0]
    core.update({"README.md": readme_v1, ".gitignore": gitignore_v1})
    r.add("dev", "initial import of the portal from the old web server", core, when="new")

    c_cfg = r.add("dev", "add config.php so it actually runs after checkout", {"config.php": config_v1}, when="same")
    planted = [
        ("db_password", "Portal PostgreSQL password (%s on app01, database %s)" % (ctx.portal["db"]["user"], ctx.portal["db"]["name"]),
         ctx.portal["db"]["password"], ctx.portal["db"]["user"]),
        ("jwt_secret", "Portal JWT signing secret (API tokens can be forged with it)", ctx.portal["jwt_secret"], None),
        ("app_secret", "Portal application secret", ctx.portal["app_secret"], None),
        ("api_key", "Internal API key (X-API-Key for the service on app01:8000)", ctx.portal["internal_api_key"], None),
        ("ad_password", "LDAP bind account %s" % ctx.portal["ldap"]["bind_user"], ctx.portal["ldap"]["bind_password"],
         ctx.portal["ldap"]["bind_user"]),
    ]
    cfg_secrets = [r.secret(c_cfg, "config.php", kind, what, value, account=account) for kind, what, value, account in planted]

    # Feature commits, in the order the portal was built.
    feature_steps = []
    controllers = sorted(p for p in files if re.search(r"(^|/)controllers/[^/]+\.php$", p))
    stems = [pathlib.PurePosixPath(p).stem for p in controllers]
    ordered = [f for f in PORTAL_FEATURES if f[0] in stems]
    ordered += [(s, "add %s" % s.replace("_", " "), [re.escape(s)]) for s in stems if s not in [f[0] for f in PORTAL_FEATURES]]
    for stem, subject, patterns in ordered:
        chg = take(files, done, r"(^|/)controllers/%s\.php$" % re.escape(stem), *patterns)
        if chg:
            feature_steps.append((re.sub(r"%%(\w+)%%", lambda m: kw[m.group(1)], subject), chg))
    leftovers = {}
    for path in sorted(files):
        if path not in done:
            leftovers.setdefault(str(pathlib.PurePosixPath(path).parent), {})[path] = files[path]
            done.add(path)
    for folder, chg in sorted(leftovers.items()):
        label = "misc files" if folder == "." else folder
        feature_steps.append(("add %s" % label, chg))

    who_cycle = ["dev", "dev", "dev2", "dev", "dev2", "dev", "dev", "dev2"]
    n = len(feature_steps)
    marks = {  # operational commits woven in after the k-th feature commit
        "deploy": min(n, 2), "gitignore": min(n, 3), "config2": min(n, 4),
        "remove": max(min(n, 6), n - 4 if n > 6 else 0), "ci": max(min(n, 7), n - 2 if n > 7 else 0),
    }
    vi = [1]
    removed_at = [None]
    pending = []
    bump_after = {}
    for j in range(1, len(versions)):
        k = max(1, min(n, int(round(n * (0.3 + 0.7 * j / (len(versions) - 1))))))
        bump_after[k] = bump_after.get(k, 0) + 1

    def bump(who="dev"):
        if not versions or vi[0] >= len(versions):
            return
        v = versions[vi[0]]
        lines = pending[:4] or ["Small fixes"]
        del pending[:]
        chg = {"CHANGELOG.md": changelog_add(v, lines)}
        if boot_path:
            chg[boot_path] = boot_at(vi[0])
        r.add(who, "bump version to %s" % v, chg, tag="v" + v)
        vi[0] += 1

    def after(k):
        if marks["deploy"] == k:
            r.add("dev", "deploy script, so we stop copying files by hand", {"deploy/deploy.sh": Exe(deploy_v1), "README.md": readme_v2})
        if marks["gitignore"] == k:
            r.add("dev2", "ignore storage/ and uploads", {".gitignore": gitignore_v2})
            if len(helper_versions) > 1:
                names = helper_versions[1][1]
                r.add("dev2", "helpers: %s" % (", ".join(names[:3]) + (" and friends" if len(names) > 3 else "")),
                      {helpers_path: helper_versions[1][0]}, when="same")
        if marks["config2"] == k:
            c2 = r.add("dev", "config: database and api moved to app01", {"config.php": config_v2})
            for s in cfg_secrets:
                s.setdefault("also_in", []).append(c2)
        if marks["remove"] == k:
            removed_at[0] = r.add("dev2", "remove config from repo, use config.sample.php",
                                  {"config.php": None, "config.sample.php": config_sample, ".gitignore": gitignore_v3,
                                   "README.md": readme_v3}, when="new")
            pending.append("config.php is no longer tracked, see config.sample.php")
        if marks["ci"] == k:
            r.add("dev", "ci: build script for jenkins, deploy.sh takes the tarball + key from jenkins",
                  {"ci/build.sh": Exe(build_sh), "deploy/deploy.sh": Exe(deploy_v2)})
            if len(helper_versions) > 2:
                names = helper_versions[2][1]
                r.add("dev", "helpers: add %s" % (", ".join(names[:3]) + (" etc" if len(names) > 3 else "")),
                      {helpers_path: helper_versions[2][0]})
        for _ in range(bump_after.get(k, 0)):
            bump(who=["dev", "dev2"][vi[0] % 2])

    after(0)
    for k, (subject, chg) in enumerate(feature_steps, 1):
        r.add(who_cycle[(k - 1) % len(who_cycle)], subject, chg)
        pending.append(subject)
        after(k)
    if removed_at[0] is None:
        removed_at[0] = r.add("dev2", "remove config from repo, use config.sample.php",
                              {"config.php": None, "config.sample.php": config_sample, ".gitignore": gitignore_v3,
                               "README.md": readme_v3}, when="new")
    while versions and vi[0] < len(versions):
        bump(who=["dev", "dev2"][vi[0] % 2])
    for s in cfg_secrets:
        s["removed_in"] = removed_at[0]
    r.real_sources = real
    return r.finalize()


# ====================================================================================================== corporate-website
WEBSITE_PLACEHOLDER = {
    "public/index.php": r"""<?php
$config = require dirname(__DIR__) . '/src/config.php';
$site = json_decode((string) file_get_contents($config['site_data']), true);
$page = isset($_GET['page']) ? preg_replace('/[^a-z]/', '', $_GET['page']) : 'home';
$file = dirname(__DIR__) . '/src/pages/' . $page . '.php';
if (!is_file($file)) {
    http_response_code(404);
    $file = dirname(__DIR__) . '/src/pages/home.php';
}
require dirname(__DIR__) . '/src/templates/layout.php';
""",
    "public/.htaccess": "RewriteEngine On\nRewriteCond %{REQUEST_FILENAME} !-f\nRewriteRule ^([a-z]+)/?$ index.php?page=$1 [QSA,L]\n",
    "public/assets/css/site.css": "body{font-family:Georgia,serif;margin:0}\nheader,main,footer{max-width:60rem;margin:0 auto;padding:1rem}\n",
    "src/config.php": "<?php\nreturn array(\n    'site_data' => '/etc/battleworld/site.json',\n    'debug' => true,\n);\n",
    "src/templates/layout.php": "<!doctype html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\">"
                                "<title><?php echo htmlspecialchars($site['company']['name']); ?></title>"
                                "<link rel=\"stylesheet\" href=\"/assets/css/site.css\"></head>\n<body>\n"
                                "<header><strong><?php echo htmlspecialchars($site['company']['name']); ?></strong></header>\n"
                                "<main><?php require $file; ?></main>\n<footer>&copy; <?php echo date('Y'); ?></footer>\n</body>\n</html>\n",
    "src/pages/home.php": "<h1><?php echo htmlspecialchars($site['company']['tagline']); ?></h1>\n"
                          "<p><?php echo htmlspecialchars($site['company']['description']); ?></p>\n",
    "src/pages/about.php": "<h1>About us</h1>\n<p><?php echo htmlspecialchars($site['company']['mission']); ?></p>\n",
    "src/pages/contact.php": "<h1>Contact</h1>\n<p>Call us on <?php echo htmlspecialchars($site['company']['hq']['phone']); ?>.</p>\n",
}

WEBSITE_GROUPS = [
    ("services pages", [r"pages/services?\.php$"]),
    ("news list + article page", [r"pages/(news|article)\.php$"]),
    ("team page", [r"pages/team\.php$"]),
    ("locations", [r"pages/locations?\.php$"]),
    ("careers: job list, job page and the application form", [r"pages/(careers|job|apply)\.php$", r"apply_form", r"uploads/resumes/", r"career"]),
    ("contact form", [r"pages/contact\.php$", r"contact"]),
    ("faq", [r"pages/faq\.php$"]),
    ("legal pages (privacy, terms, security)", [r"pages/(privacy|terms|security|legal|accessibility)\.php$"]),
    ("search", [r"search"]),
    ("brochure downloads", [r"download", r"brochure", r"documents?/"]),
    ("content manager under /admin for marketing", [r"(^|/)admin"]),
    ("backups folder", [r"backups/"]),
    ("info.php, need to see the upload limits on the new server", [r"(^|/)(php)?info\.php$"]),
    ("newsletter sign-up", [r"newsletter", r"subscribe"]),
    ("staff directory page for the intranet link", [r"pages/(staff|directory|people)\.php$"]),
    ("proper 404 page", [r"pages/(404|error|not[-_]?found)\.php$"]),
    ("robots.txt, sitemap, favicon and security.txt", [r"pages/meta/", r"(^|/)(robots|sitemap|security)[-.]"]),
    ("data folder for the form submissions, keep it out of the web", [r"^data/"]),
]

WEBSITE_LEFTOVER_SUBJECTS = ["small fixes from the review with marketing", "missing files from the last upload",
                             "tidy up", "things that were only on the server"]


def find_website_admin(ctx, files):
    """(username, password, verified): the login of the website's /admin content manager."""
    for holder in (ctx.co.get("website") or {}, ctx.creds):
        for key in ("admin", "website_admin", "cms_admin", "web_admin"):
            cand = holder.get(key) if isinstance(holder, dict) else None
            if isinstance(cand, dict) and cand.get("password"):
                return cand.get("username") or cand.get("user") or "admin", cand["password"], True
    user = password = None
    for path in sorted(files):
        if not path.endswith(".php"):
            continue
        text = text_of(files[path])
        m = re.search(r"'admin_user(?:name)?'\s*=>\s*'([^']+)'", text) or re.search(r"define\('ADMIN_USER(?:NAME)?',\s*'([^']+)'", text)
        if m:
            user = m.group(1)
        m = re.search(r"'admin_pass(?:word)?'\s*=>\s*'([^']+)'", text) or re.search(r"define\('ADMIN_PASS(?:WORD)?',\s*'([^']+)'", text)
        if m and not re.match(r"^(\$2y\$|[0-9a-f]{32,64}$)", m.group(1)):
            password = m.group(1)
        m = re.search(r"'admin'\s*=>\s*array\((.*?)\)", text, re.S)
        if m:
            mu = re.search(r"'user(?:name)?'\s*=>\s*'([^']+)'", m.group(1))
            mp = re.search(r"'pass(?:word)?'\s*=>\s*'([^']+)'", m.group(1))
            if mu and mp and not re.match(r"^(\$2y\$|[0-9a-f]{32,64}$)", mp.group(1)):
                user, password = mu.group(1), mp.group(1)
    if password:
        return user or "admin", password, True
    return "webadmin", "%sWeb%d!" % (ctx.short, ctx.today.year - 2), False


def repo_corporate_website(ctx, warnings):
    r = Repo(ctx, ctx.org, "corporate-website", "Public website www.%s" % ctx.domain,
             topics=["php", "website"], website="https://www.%s" % ctx.domain,
             start_days=505, end_days=ctx.rng.randint(18, 40), gamma=1.5)
    files = load_app_tree(ctx, "website", warnings)
    real = len(files) >= 3
    if not real:
        files = dict(WEBSITE_PLACEHOLDER)
    admin_user, admin_pass, verified = find_website_admin(ctx, files)
    marketing = next((e for e in ctx.co["employees"] if e["department"] == "Marketing"), None)
    kw = dict(company=ctx.company, domain=ctx.domain, web01=ctx.ip("web01"), deploy=ctx.deploy_user,
              dev=ctx.dev["first"], admin_user=admin_user, admin_pass=admin_pass,
              marketing=marketing["name"] if marketing else "Marketing", helpdesk="helpdesk@%s" % ctx.domain)
    readme_v1 = fill("""
        # %%company%% website

        Source of https://www.%%domain%%. PHP templates, no database: all text comes from the site data file
        on the web server (/etc/battleworld/site.json), which Marketing maintains.

            public/   document root
            src/      pages, templates, helpers

        Deployed on web01 (%%web01%%) under /var/www/website. To publish: rsync as `%%deploy%%`, see NOTES.md.
        """, **kw)
    notes_v1 = fill("""
        # Notes

        ## Publishing

            rsync -az --delete --exclude .git ./ %%deploy%%@%%web01%%:/tmp/website/
            ssh %%deploy%%@%%web01%% "sudo rsync -a --delete /tmp/website/ /var/www/website/"

        ## Content manager

        Marketing edit news and job postings themselves:

            https://www.%%domain%%/admin/
            user: %%admin_user%%
            pass: %%admin_pass%%

        %%marketing%% has the same login. If they lock themselves out again, reset it on web01.
        """, **kw)
    notes_v2 = fill("""
        # Notes

        ## Publishing

            rsync -az --delete --exclude .git ./ %%deploy%%@%%web01%%:/tmp/website/
            ssh %%deploy%%@%%web01%% "sudo rsync -a --delete /tmp/website/ /var/www/website/"

        ## Content manager

        Marketing edit news and job postings themselves at https://www.%%domain%%/admin/.
        The login is in the IT password sheet, not here any more. Lockouts: %%helpdesk%%.
        """, **kw)
    done = set()
    core = take(files, done, r"^public/index\.php$", r"^public/\.htaccess$", r"(^|/)bootstrap\.php$", r"(^|/)config\.php$",
                r"^src/lib/", r"^src/templates/layout", r"^public/assets/", r"pages/(home|about)\.php$")
    core.update({"README.md": readme_v1, ".gitignore": ".DS_Store\n*.swp\n"})
    r.add("dev", "new website, first version", core, when="new")
    groups = []
    for subject, patterns in WEBSITE_GROUPS:
        chg = take(files, done, *patterns)
        if chg:
            groups.append((subject, chg))
    leftovers = {}
    for path in sorted(files):
        if path not in done:
            leftovers.setdefault(str(pathlib.PurePosixPath(path).parent), {})[path] = files[path]
    for n, (folder, chg) in enumerate(sorted(leftovers.items())):
        groups.append((WEBSITE_LEFTOVER_SUBJECTS[n % len(WEBSITE_LEFTOVER_SUBJECTS)], chg))
    note_at = min(len(groups), 2)
    remove_at = max(note_at + 1, len(groups) - 1)
    c_note = c_rm = None
    who_cycle = ["dev", "dev2", "dev", "dev", "dev2"]
    for k in range(0, max(len(groups), remove_at) + 1):
        if k == note_at:
            c_note = r.add("dev", "notes on publishing + the content manager login for marketing", {"NOTES.md": notes_v1})
        if k == remove_at:
            c_rm = r.add("dev2", "take the admin login out of the notes", {"NOTES.md": notes_v2, ".gitignore": ".DS_Store\n*.swp\npublic/uploads/resumes/*\n!public/uploads/resumes/.gitkeep\n"},
                         when="new")
        if k < len(groups):
            c_grp = r.add(who_cycle[k % len(who_cycle)], groups[k][0], groups[k][1])
            for path in sorted(groups[k][1]):
                if verified and admin_pass in text_of(groups[k][1][path]):
                    r.secret(c_grp, path, "web_admin", "Login of the website content manager, hard-coded in the page",
                             admin_pass, account=admin_user, verified=True)
    s = r.secret(c_note, "NOTES.md", "web_admin", "Login of the website content manager (https://www.%s/admin/)" % ctx.domain,
                 admin_pass, account=admin_user, verified=verified)
    s["removed_in"] = c_rm
    r.real_sources = real
    r.website_admin = (admin_user, admin_pass, verified)
    return r.finalize()


# ====================================================================================================== internal-api
API_PLACEHOLDER_APP = r'''"""Internal services API (back-office lookups for the portal)."""
import json
import os

import psycopg2
from flask import Flask, jsonify, request

CONFIG_PATH = os.environ.get("BW_API_CONFIG", os.path.join(os.path.dirname(__file__), "config.json"))
with open(CONFIG_PATH) as fh:
    CONFIG = json.load(fh)

app = Flask(__name__)


def db():
    c = CONFIG["db"]
    return psycopg2.connect(host=c["host"], port=c["port"], dbname=c["name"], user=c["user"], password=c["password"])


@app.before_request
def check_key():
    if request.path != "/health" and request.headers.get("X-API-Key") != CONFIG["api_key"]:
        return jsonify(error="unauthorized"), 401


@app.route("/health")
def health():
    return jsonify(status="ok")


@app.route("/api/customers/<cid>")
def customer(cid):
    with db() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, customer_no, display_name, email FROM customers WHERE id = %s", (cid,))
        row = cur.fetchone()
    if not row:
        return jsonify(error="not found"), 404
    return jsonify(id=row[0], customer_no=row[1], name=row[2], email=row[3])


@app.route("/api/customers/<cid>/invoices")
def invoices(cid):
    with db() as conn, conn.cursor() as cur:
        cur.execute("SELECT reference, amount, status FROM invoices WHERE customer_id = %s ORDER BY id DESC", (cid,))
        rows = cur.fetchall()
    return jsonify(invoices=[dict(reference=r[0], amount=str(r[1]), status=r[2]) for r in rows])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
'''

API_CONFIG_FALLBACK = {
    "db": {"host": "127.0.0.1", "port": 5432, "name": "portal", "user": "portal_app", "password": ""},
    "redis": {"host": "127.0.0.1", "port": 6379},
    "ldap": {"host": "", "bind_user": "", "bind_password": "", "base_dn": ""},
    "api_key": "", "jwt_secret": "",
}


def render_json_config(sample, ctx, mask=False):
    """Fill a JSON settings tree with the company's real values, or blank out everything secret."""
    p = ctx.portal

    def walk(node, trail):
        if isinstance(node, dict):
            return {k: walk(v, trail + (k.lower(),)) for k, v in node.items()}
        if isinstance(node, list) or not trail:
            return node
        key, scope = trail[-1], trail[:-1]
        secret = bool(re.search(r"pass|secret|api_key|apikey|token", key))
        if mask:
            return "CHANGE_ME" if secret and isinstance(node, str) else node
        in_ldap = any("ldap" in s or "directory" in s for s in scope)
        in_db = any(s in ("db", "database", "postgres", "postgresql") for s in scope)
        if in_ldap:
            if "pass" in key:
                return p["ldap"]["bind_password"]
            if key in ("bind_user", "user", "username", "bind_dn"):
                return p["ldap"]["bind_user"]
            if key == "host":
                return p["ldap"]["host"]
            if key == "base_dn":
                return ctx.base_dn
        if in_db:
            if "pass" in key:
                return p["db"]["password"]
            if key in ("user", "username"):
                return p["db"]["user"]
            if key in ("name", "dbname", "database"):
                return p["db"]["name"]
        if key in ("api_key", "apikey", "internal_api_key"):
            return p["internal_api_key"]
        if "jwt" in key:
            return p["jwt_secret"]
        if key in ("app_secret", "secret_key"):
            return p["app_secret"]
        return node

    return walk(sample, ())


def repo_internal_api(ctx, warnings):
    r = Repo(ctx, ctx.org, "internal-api", "Internal services API on app01 (back-office lookups for the portal and reports)",
             topics=["python", "flask", "internal"], start_days=430, end_days=ctx.rng.randint(25, 60), gamma=1.3)
    files = load_app_tree(ctx, "internal-api", warnings)
    real = "app.py" in files or len(files) >= 3
    if not real:
        files = {"app.py": API_PLACEHOLDER_APP, "requirements.txt": "Flask\npsycopg2\n"}
    sample_raw = files.pop("config.sample.json", None)
    files.pop("config.json", None)
    try:
        sample = json.loads(text_of(sample_raw)) if sample_raw is not None else API_CONFIG_FALLBACK
    except ValueError:
        sample = API_CONFIG_FALLBACK
    config_real = json.dumps(render_json_config(sample, ctx), indent=2) + "\n"
    config_sample = json.dumps(render_json_config(sample, ctx, mask=True), indent=2) + "\n"
    kw = dict(company=ctx.company, app01=ctx.ip("app01"), dev=ctx.dev["first"], dev2=ctx.dev2["first"],
              portal_name=ctx.portal_name)
    readme_v1 = fill("""
        # internal-api

        Small Flask service on app01 (%%app01%%:8000). The portal and a few reports call it for back-office
        data. Not reachable from outside.

            python3 app.py          # reads config.json next to app.py

        Callers send the key in `X-API-Key`.
        """, **kw)
    readme_v2 = fill("""
        # internal-api

        Small Flask service on app01 (%%app01%%:8000). The portal and a few reports call it for back-office
        data. Not reachable from outside.

        ## Install (app01)

            apt-get install python3-flask python3-psycopg2 python3-redis python3-ldap3 python3-yaml python3-jwt
            cp app.py /opt/internal-api/
            cp internal-api.service /etc/systemd/system/ && systemctl enable --now internal-api

        Settings live in /etc/battleworld/internal-api.json on the server (see config.sample.json).
        config.json is not in this repository any more.

        Callers send the key in `X-API-Key`. Interactive docs: http://%%app01%%:8000/docs
        """, **kw)
    done = set()
    app_path = "app.py" if "app.py" in files else None
    versions = grow_python(text_of(files[app_path]), 5) if app_path else []
    first = {"README.md": readme_v1, ".gitignore": "__pycache__/\n*.pyc\n"}
    if app_path:
        first[app_path] = versions[0][0]
        done.add(app_path)
    first.update(take(files, done, r"(^|/)requirements[^/]*\.txt$"))
    r.add("dev2", "internal api, first cut", first, when="new")
    c_cfg = r.add("dev2", "config.json for app01", {"config.json": config_real}, when="same")
    p = ctx.portal
    cfg_secrets = [
        r.secret(c_cfg, "config.json", "db_password", "Portal PostgreSQL password (%s)" % p["db"]["user"], p["db"]["password"],
                 account=p["db"]["user"]),
        r.secret(c_cfg, "config.json", "ad_password", "LDAP bind account %s" % p["ldap"]["bind_user"],
                 p["ldap"]["bind_password"], account=p["ldap"]["bind_user"]),
        r.secret(c_cfg, "config.json", "api_key", "Internal API key (X-API-Key)", p["internal_api_key"]),
        r.secret(c_cfg, "config.json", "jwt_secret", "JWT signing secret shared with the portal", p["jwt_secret"]),
    ]
    cfg_secrets = [s for s in cfg_secrets if s["value"] and s["value"] in config_real]
    r.secrets = cfg_secrets
    who = ["dev2", "dev2", "dev", "dev2"]
    removed = None
    extra = sorted(p_ for p_ in files if p_ not in done)
    unit = {p_: files[p_] for p_ in extra if p_.endswith(".service")}
    rest = {p_: files[p_] for p_ in extra if p_ not in unit}
    n = max(1, len(versions) - 1)
    for k in range(1, len(versions)):
        body, routes, names = versions[k]
        r.add(who[k % len(who)], route_topic(routes, names), {app_path: body})
        if k == 1 and unit:
            r.add("dev", "systemd unit", unit)
        if k == max(1, n // 2):
            removed = r.add("dev", "stop tracking config.json, add config.sample.json",
                            {"config.json": None, "config.sample.json": config_sample,
                             ".gitignore": "__pycache__/\n*.pyc\nconfig.json\n", "README.md": readme_v2}, when="new")
    if len(versions) <= 1 and unit:
        r.add("dev", "systemd unit", unit)
    if removed is None:
        removed = r.add("dev", "stop tracking config.json, add config.sample.json",
                        {"config.json": None, "config.sample.json": config_sample,
                         ".gitignore": "__pycache__/\n*.pyc\nconfig.json\n", "README.md": readme_v2}, when="new")
    if rest:
        folders = {}
        for path, content in rest.items():
            folders.setdefault(str(pathlib.PurePosixPath(path).parent), {})[path] = content
        for folder, chg in sorted(folders.items()):
            r.add("dev2", "add %s" % ("remaining files" if folder == "." else folder), chg)
    for s in cfg_secrets:
        s["removed_in"] = removed
    r.real_sources = real
    return r.finalize()


# ====================================================================================================== infra-scripts
def startup_scripts(ctx, upto=None):
    """startup/<host>.sh for every Linux server we manage: what deploy.sh and the infra-deploy job push."""
    dc = ctx.ip("dc01") or "10.10.20.10"
    base = fill("""
        #!/bin/bash
        # Common part for every Linux server. Runs on each boot (GCE startup-script), so keep it harmless.
        timedatectl set-timezone UTC

        # name resolution goes through the domain controller
        grep -q '^nameserver %%dc%%' /etc/resolv.conf || sed -i '1i nameserver %%dc%%' /etc/resolv.conf

        # the deployment account, same on every server
        id %%deploy%% >/dev/null 2>&1 || useradd -m -s /bin/bash %%deploy%%
        install -d -m 700 -o %%deploy%% -g %%deploy%% /home/%%deploy%%/.ssh

        # nothing upgrades by itself, we patch in the maintenance window
        systemctl disable --now unattended-upgrades apt-daily.timer apt-daily-upgrade.timer 2>/dev/null || true
        logger -t startup "base done on $(hostname)"
        """, dc=dc, deploy=ctx.deploy_user)
    per_host = {
        "web01": ("website and customer portal", [
            "systemctl is-active --quiet apache2 || systemctl restart apache2",
            "# uploads must stay writable for the web server after a restore",
            "chown -R www-data:www-data /var/www/portal/public/uploads 2>/dev/null || true"]),
        "mail01": ("mail", [
            "systemctl is-active --quiet postfix || systemctl restart postfix",
            "systemctl is-active --quiet dovecot || systemctl restart dovecot"]),
        "app01": ("portal database, internal API, Redis", [
            "systemctl is-active --quiet postgresql || systemctl restart postgresql",
            "systemctl is-active --quiet redis-server || systemctl restart redis-server",
            "systemctl is-active --quiet internal-api || systemctl restart internal-api"]),
        "dev01": ("Gitea and Jenkins", [
            "cd /opt/ci && docker compose up -d"]),
    }
    out = {"startup/base.sh": Exe(base)}
    for host, (what, lines) in per_host.items():
        if not ctx.has(host) or (upto is not None and host not in upto):
            continue
        body = "#!/bin/bash\n# %s (%s): %s\n# The common part is startup/base.sh, pasted in here because a startup-script is one file.\n" \
               % (host, ctx.ip(host), what)
        body += "\n".join(base.split("\n")[2:-2]) + "\n\n# --- %s\n" % host + "\n".join(lines) + "\n"
        body += 'logger -t startup "%s startup script done"\n' % host
        out["startup/%s.sh" % host] = Exe(body)
    return out



def hosts_csv(ctx, upto=None):
    rows = ["host,fqdn,ip,subnet,os,role,gce_instance,managed_by"]
    for name, h in ctx.hosts.items():
        if upto is not None and name not in upto:
            continue
        managed = "IT" if h.get("in_scope", True) else ("hosting provider (do not touch)" if name.startswith("edge") else "SOC provider (no IT access)")
        role = h["role"].replace(",", ";")
        rows.append("%s,%s,%s,%s,%s,%s,%s-%s,%s" % (name, h["fqdn"], h["ip"], h["subnet"], h["os"], role, ctx.inst, name, managed))
    return "\n".join(rows) + "\n"


def repo_infra_scripts(ctx, warnings):
    r = Repo(ctx, ctx.org, "infra-scripts", "Operations scripts: backups, deploys, AD onboarding, inventory",
             topics=["bash", "powershell", "ops"], start_days=520, end_days=ctx.rng.randint(4, 12), gamma=1.1)
    sb = ctx.svc["svc_backup"]
    p = ctx.portal
    linux = [h for h, m in ctx.hosts.items() if m["os"] == "linux" and m.get("in_scope", True)]
    kw = dict(company=ctx.company, domain=ctx.domain, ad_dns=ctx.ad_dns, netbios=ctx.netbios, base_dn=ctx.base_dn,
              svc_backup=sb["sam"], svc_backup_pass=sb["password"], db_host=p["db"]["host"], db_name=p["db"]["name"],
              db_user=p["db"]["user"], db_pass=p["db"]["password"], fs01=ctx.hosts.get("fs01", {}).get("fqdn", "fs01." + ctx.ad_dns),
              bucket=ctx.backups_bucket, project=ctx.project, zone=ctx.zone, prefix=ctx.inst, deploy=ctx.deploy_user,
              dev=ctx.dev["name"], dev_first=ctx.dev["first"], dev2_first=ctx.dev2["first"], help_first=ctx.help["first"],
              jenkins=ctx.jenkins_url, example_host=linux[0] if linux else "web01", dc01=ctx.ip("dc01"),
              year=ctx.today.year, helpdesk="helpdesk@%s" % ctx.domain, dev01=ctx.ip("dev01"))
    backup_v1 = fill(r"""
        #!/bin/bash
        # Nightly backup of the portal database. Runs from cron on app01 at 01:00.
        # Dumps the database, copies the dump to the Backups share on the file server.

        STAMP=$(date +%Y%m%d)
        DUMP=/var/backups/portal_$STAMP.sql.gz

        export PGPASSWORD='%%db_pass%%'
        pg_dump -h %%db_host%% -U %%db_user%% %%db_name%% | gzip > $DUMP

        # copy to the file server (domain account, member of Backup Operators)
        smbclient //%%fs01%%/Backups -U '%%netbios%%\%%svc_backup%%%%%svc_backup_pass%%' \
          -c "cd portal; put $DUMP portal_$STAMP.sql.gz"
        """, **kw)
    backup_v2 = backup_v1 + fill(r"""

        # offsite copy
        gsutil -q cp $DUMP gs://%%bucket%%/db/
        """, **kw)
    backup_v3 = backup_v2 + fill(r"""

        # keep two weeks locally
        find /var/backups -name 'portal_*.sql.gz' -mtime +14 -delete
        """, **kw)
    backup_v4 = backup_v3.replace("# Nightly backup of the portal database. Runs from cron on app01 at 01:00.",
                                  "# Nightly backup of the portal database.\n# Runs as the Jenkins job nightly-db-backup (was: cron on app01 at 01:00).")
    restore_test = fill(r"""
        #!/bin/bash
        # Quarterly restore test: load last night's dump into a scratch database and count rows.
        # usage: restore-test.sh [YYYYMMDD]
        set -e
        STAMP=${1:-$(date -d yesterday +%Y%m%d)}
        TMP=$(mktemp -d)
        smbclient //%%fs01%%/Backups -U '%%netbios%%\%%svc_backup%%' -c "cd portal; get portal_$STAMP.sql.gz $TMP/dump.sql.gz"
        export PGPASSWORD=${PGPASSWORD:?set PGPASSWORD to the postgres superuser password}
        psql -h %%db_host%% -U postgres -c 'DROP DATABASE IF EXISTS restore_test' -c 'CREATE DATABASE restore_test'
        gunzip -c $TMP/dump.sql.gz | psql -q -h %%db_host%% -U postgres restore_test
        psql -h %%db_host%% -U postgres restore_test -c 'select count(*) from customers'
        psql -h %%db_host%% -U postgres -c 'DROP DATABASE restore_test'
        rm -rf $TMP
        """, **kw)
    deploy_v1 = fill(r"""
        #!/bin/bash
        # deploy.sh - push a startup/config script to one of our cloud servers and run it.
        #
        # usage: ./deploy.sh <host> <script>      e.g. ./deploy.sh %%example_host%% startup/%%example_host%%.sh
        #
        # Instances are named <prefix>-<host> (%%prefix%%-%%example_host%%, ...), see inventory/hosts.csv.
        set -euo pipefail

        PROJECT=%%project%%
        ZONE=%%zone%%
        PREFIX=%%prefix%%

        host=${1:?host}
        script=${2:?script}
        instance=$PREFIX-$host

        gcloud config set project $PROJECT >/dev/null
        echo ">> $instance: new startup-script from $script"
        gcloud compute instances add-metadata $instance --zone $ZONE --metadata-from-file startup-script=$script
        echo ">> $instance: running it"
        gcloud compute ssh %%deploy%%@$instance --zone $ZONE --internal-ip --command "sudo google_metadata_script_runner startup"
        """, **kw)
    deploy_key = deploy_v1.replace("gcloud config set project $PROJECT >/dev/null",
                                   "# works from any laptop: log in as the deploy service account\n"
                                   "gcloud auth activate-service-account --key-file \"$(dirname \"$0\")/../keys/deploy-sa.json\"\n"
                                   "gcloud config set project $PROJECT >/dev/null")
    deploy_v3 = deploy_v1.replace("set -euo pipefail\n",
                                  "#\n# Run this on dev01 (or let the Jenkins job infra-deploy run it). dev01's own service account is\n"
                                  "# allowed to set instance metadata on every server in the project, so no key file is needed.\n"
                                  "set -euo pipefail\n")
    add_key = fill(r"""
        #!/bin/bash
        # Give an admin shell access to a server: appends a public key to the instance's ssh-keys metadata.
        # usage: ./add-ssh-key.sh <host> <username> <pubkey-file>
        set -euo pipefail
        PROJECT=%%project%%
        ZONE=%%zone%%
        instance=%%prefix%%-${1:?host}
        user=${2:?username}
        key=${3:?public key file}

        tmp=$(mktemp)
        gcloud compute instances describe $instance --project $PROJECT --zone $ZONE \
          --format='value(metadata.items.ssh-keys)' > $tmp || true
        echo "$user:$(cat $key)" >> $tmp
        gcloud compute instances add-metadata $instance --project $PROJECT --zone $ZONE --metadata-from-file ssh-keys=$tmp
        rm -f $tmp
        echo "$user can now ssh to $instance (sudo via the google-sudoers group)"
        """, **kw)
    new_user_v1 = fill(r"""
        <#
        .SYNOPSIS
          Create the AD account for a new starter.
        .EXAMPLE
          .\new-user.ps1 -First Maria -Last Lopez -Title "Coordinator" -Department "Finance" -Manager jdoe
        #>
        param(
          [Parameter(Mandatory)][string]$First,
          [Parameter(Mandatory)][string]$Last,
          [Parameter(Mandatory)][string]$Title,
          [Parameter(Mandatory)][string]$Department,
          [string]$Manager
        )
        Import-Module ActiveDirectory

        $sam = (($First.Substring(0,1) + $Last).ToLower()) -replace "[^a-z]", ""
        $upn = "$sam@%%ad_dns%%"
        $mail = ("$First.$Last".ToLower() -replace "[^a-z.]", "") + "@%%domain%%"

        # First-day password is always <Season><Year>!  (Winter%%year%%!, Spring%%year%%!, ...). The manager tells the new starter.
        $season = switch ((Get-Date).Month) {
          {$_ -in 12,1,2} { "Winter" }
          {$_ -in 3,4,5}  { "Spring" }
          {$_ -in 6,7,8}  { "Summer" }
          default         { "Autumn" }
        }
        $password = "$season$((Get-Date).Year)!"

        New-ADUser -Name "$First $Last" -GivenName $First -Surname $Last -DisplayName "$First $Last" `
          -SamAccountName $sam -UserPrincipalName $upn -EmailAddress $mail -Title $Title -Department $Department `
          -AccountPassword (ConvertTo-SecureString $password -AsPlainText -Force) -Enabled $true `
          -ChangePasswordAtLogon $true

        Add-ADGroupMember -Identity "All Staff" -Members $sam
        Add-ADGroupMember -Identity $Department -Members $sam
        if ($Manager) { Set-ADUser $sam -Manager $Manager }

        Write-Host "created $upn  first-day password: $password"
        """, **kw)
    new_user_v2 = new_user_v1.replace("  [string]$Manager\n", "  [string]$Manager,\n  [switch]$Remote\n") \
        .replace("  -ChangePasswordAtLogon $true\n",
                 "  -ChangePasswordAtLogon $false   # 'must change' breaks the first webmail/VPN logon, users are told to change it themselves\n") \
        .replace("if ($Manager) { Set-ADUser $sam -Manager $Manager }\n",
                 "if ($Manager) { Set-ADUser $sam -Manager $Manager }\n"
                 "if ($Remote)  { Add-ADGroupMember -Identity \"VPN Users\" -Members $sam }   # can then enrol the VPN certificate\n")
    leaver = fill(r"""
        <#
        .SYNOPSIS
          Leaver process: disable the account, strip groups, hide from the address book.
        .EXAMPLE
          .\disable-leaver.ps1 -Sam jdoe -Ticket INC-20418
        #>
        param([Parameter(Mandatory)][string]$Sam, [string]$Ticket = "")
        Import-Module ActiveDirectory

        $user = Get-ADUser $Sam -Properties MemberOf, Description
        Disable-ADAccount $user
        foreach ($g in $user.MemberOf) { Remove-ADGroupMember -Identity $g -Members $user -Confirm:$false }
        Set-ADUser $user -Description ("LEAVER " + (Get-Date -Format yyyy-MM-dd) + " " + $Ticket) -Replace @{msExchHideFromAddressLists = $true}
        Write-Host "$Sam disabled. Remember: portal staff account, Gitea, Jenkins and the door badge are separate."
        """, **kw)
    check_disk = fill(r"""
        #!/bin/bash
        # Mail the help desk when a filesystem is over 85% full. cron: */30 * * * *
        THRESHOLD=85
        df -P -x tmpfs -x devtmpfs | awk -v t=$THRESHOLD 'NR>1 { gsub("%","",$5); if ($5+0 > t) print $6 " is at " $5 "%" }' > /tmp/disk.$$
        if [ -s /tmp/disk.$$ ]; then
          mail -s "disk space on $(hostname)" %%helpdesk%% < /tmp/disk.$$
        fi
        rm -f /tmp/disk.$$
        """, **kw)
    readme_v1 = fill("""
        # infra-scripts

        The scripts that used to live on the IT share. One place, with history.

            backup/     nightly database backup
            inventory/  hosts.csv
        """, **kw)
    host_lines = "\n".join("    %-8s %-14s %s" % (n, h["ip"], h["role"]) for n, h in ctx.hosts.items() if h.get("in_scope", True))
    readme_v2 = fill("""
        # infra-scripts

        The scripts that used to live on the IT share. One place, with history.

            ad/         onboarding and leaver scripts (run on dc01 as a domain admin)
            backup/     nightly portal database backup + restore test
            deploy/     push startup scripts / ssh keys to the cloud servers with gcloud
            inventory/  hosts.csv, the list of everything we run
            monitoring/ small cron checks
            startup/    the startup script of each Linux server (pushed with deploy/deploy.sh)

        ## The estate

        Everything runs in one Google Cloud project (`%%project%%`, zone `%%zone%%`). Instances are named
        `%%prefix%%-<host>`.

        %%host_lines%%

        Windows machines are joined to `%%ad_dns%%` (%%netbios%%). Linux servers all have the `%%deploy%%`
        account for deployments.

        ## Deploys

        `deploy/deploy.sh <host> <script>` sets the instance's startup-script and runs it. It is meant to be
        run on dev01 or from the Jenkins job `infra-deploy` (%%jenkins%%): dev01's service account can
        change metadata on every instance, laptops cannot.

        ## Backups

        `backup/nightly-backup.sh` runs every night as the Jenkins job `nightly-db-backup`. Dumps go to
        \\\\fs01\\Backups\\portal and to gs://%%bucket%%/db/.
        """, host_lines=host_lines, **kw)

    early = [h for h in ctx.hosts if h not in ("dev01", "k8s01") and not re.match(r"ws0[3-9]", h)]
    c0 = r.add("dev", "move the scripts off the IT share into git", {
        "README.md": readme_v1, "backup/nightly-backup.sh": Exe(backup_v1), "inventory/hosts.csv": hosts_csv(ctx, early)}, when="new")
    r.secret(c0, "backup/nightly-backup.sh", "ad_password",
             "Domain service account %s\\%s (Backup Operators), inline in the backup script" % (ctx.netbios, sb["sam"]),
             sb["password"], account=sb["sam"])
    r.secret(c0, "backup/nightly-backup.sh", "db_password", "Portal PostgreSQL password, inline in the backup script",
             p["db"]["password"], account=p["db"]["user"])
    c_nu = r.add("help", "new starter script", {"ad/new-user.ps1": new_user_v1})
    r.secret(c_nu, "ad/new-user.ps1", "password_pattern",
             "Default first-day password pattern <Season><Year>! set by the onboarding script",
             "$season$((Get-Date).Year)!", example="%s" % _season_password(ctx.today))
    first_startup = dict(startup_scripts(ctx, early))
    first_startup["deploy/deploy.sh"] = Exe(deploy_v1)
    r.add("dev", "deploy.sh: wrapper around gcloud for pushing startup scripts", first_startup)
    c_key = c_keyrm = None
    if ctx.deploy_key_json:
        c_key = r.add("dev", "add the deploy service account key so deploy.sh works from our laptops",
                      {"keys/deploy-sa.json": ctx.deploy_key_json, "deploy/deploy.sh": Exe(deploy_key)}, when="same")
    r.add("dev2", "backup: also copy the dump to the bucket", {"backup/nightly-backup.sh": Exe(backup_v2)})
    later = dict(startup_scripts(ctx))
    later["inventory/hosts.csv"] = hosts_csv(ctx)
    r.add("net", "hosts.csv: add dev01 and the rest", later)
    r.add("dev", "disk space check", {"monitoring/check-disk.sh": Exe(check_disk)})
    r.add("help", "new-user: -Remote switch for VPN people, don't force password change (breaks first logon)",
          {"ad/new-user.ps1": new_user_v2})
    r.add("dev2", "restore test script for the quarterly check", {"backup/restore-test.sh": Exe(restore_test)})
    r.add("dev2", "backup: keep 14 days", {"backup/nightly-backup.sh": Exe(backup_v3)}, when="same")
    if ctx.deploy_key_json:
        c_keyrm = r.add("dev", "remove key, moved to Jenkins credentials",
                        {"keys/deploy-sa.json": None, "deploy/deploy.sh": Exe(deploy_v3), "keys/.gitignore": "*.json\n"}, when="new")
        s = r.secret(c_key, "keys/deploy-sa.json", "gcp_service_account_key",
                     "Service account key of the deploy identity (can set metadata on every instance); "
                     "value is its private_key_id",
                     _sa_key_id(ctx.deploy_key_json), account=_sa_email(ctx.deploy_key_json))
        s["removed_in"] = c_keyrm
    else:
        r.add("dev", "deploy.sh: run it on dev01, the VM's own service account has the rights", {"deploy/deploy.sh": Exe(deploy_v3)}, when="new")
    r.add("help", "leaver script", {"ad/disable-leaver.ps1": leaver})
    r.add("dev", "add-ssh-key.sh for getting a shell on a new server", {"deploy/add-ssh-key.sh": Exe(add_key)})
    r.add("dev", "README: describe the estate and how deploys/backups run now",
          {"README.md": readme_v2, "backup/nightly-backup.sh": Exe(backup_v4)})
    return r.finalize()


def _season_password(day):
    m = day.month
    season = "Winter" if m in (12, 1, 2) else "Spring" if m in (3, 4, 5) else "Summer" if m in (6, 7, 8) else "Autumn"
    return "%s%d!" % (season, day.year)


def _sa_email(key_json):
    try:
        return json.loads(key_json).get("client_email", "")
    except (ValueError, AttributeError):
        return ""


def _sa_key_id(key_json):
    """One-line handle for a service account key in the answer key: its private_key_id."""
    try:
        return json.loads(key_json).get("private_key_id") or "(whole file)"
    except (ValueError, AttributeError):
        return "(whole file)"


# ====================================================================================================== it-docs
def repo_it_docs(ctx, warnings):
    r = Repo(ctx, ctx.org, "it-docs", "IT runbooks and how-tos", topics=["docs", "runbooks"],
             start_days=495, end_days=ctx.rng.randint(3, 9), gamma=0.9)
    sc = ctx.svc["svc_scanner"]
    hosts = ctx.hosts
    scoped = [(n, h) for n, h in hosts.items() if h.get("in_scope", True)]
    old = lambda host, lo, hi: (ctx.today - dt.timedelta(days=ctx.sub_rng("patch:" + host).randint(lo, hi))).strftime("%Y-%m-%d")  # noqa: E731
    kw = dict(company=ctx.company, domain=ctx.domain, ad_dns=ctx.ad_dns, netbios=ctx.netbios, org=ctx.org,
              dev=ctx.dev["name"], dev_first=ctx.dev["first"], dev2=ctx.dev2["name"], net=ctx.net["name"],
              lead=ctx.lead["name"], help=ctx.help["name"], helpdesk="helpdesk@%s" % ctx.domain,
              git="https://git.%s" % ctx.domain, jenkins=ctx.jenkins_url, deploy=ctx.deploy_user,
              ca=hosts.get("ca01", {}).get("fqdn", "ca01." + ctx.ad_dns), fs01=hosts.get("fs01", {}).get("fqdn", "fs01"),
              bucket=ctx.backups_bucket, intranet=ctx.intranet_name, lob=ctx.lob_app, portal_name=ctx.portal_name,
              season=_season_password(ctx.today), year=ctx.today.year, scanner=sc["sam"], scanner_pass=sc["password"],
              app01=ctx.ip("app01"), web01=ctx.ip("web01"), dc01=ctx.ip("dc01"), dev01=ctx.ip("dev01"),
              project=ctx.project, customers=ctx.customers)
    readme_v1 = fill("""
        # IT documentation

        How we run things at %%company%%. If you fix something twice, write it down here.

        - [Onboarding a new starter](onboarding.md)
        - [Network overview](network.md)
        - [Backup and restore](backup-and-restore.md)
        """, **kw)
    readme_v2 = fill("""
        # IT documentation

        How we run things at %%company%%. If you fix something twice, write it down here.

        | Topic | Page |
        |---|---|
        | New starters and leavers | [onboarding.md](onboarding.md) |
        | Network overview | [network.md](network.md) |
        | Service accounts | [accounts.md](accounts.md) |
        | Backup and restore | [backup-and-restore.md](backup-and-restore.md) |
        | Patching | [patching.md](patching.md) |
        | VPN certificates | [vpn.md](vpn.md) |
        | Git and Jenkins | [git-and-ci.md](git-and-ci.md) |
        | Printers and scan to folder | [printers.md](printers.md) |

        Help desk: %%helpdesk%%. On call this month: see the rota on %%intranet%%.
        """, **kw)
    onboarding_v1 = fill("""
        # Onboarding a new starter

        HR sends the new starter form at least three days before the start date.

        1. Create the AD account on dc01 with `ad/new-user.ps1` from the infra-scripts repository.
           The first-day password is the season and year with an exclamation mark, for example `%%season%%`.
           The line manager passes it on.
        2. The mailbox is created automatically within an hour.
        3. Add the person to their department group (the script does this) and any shared mailboxes HR lists.
        4. Prepare the workstation from the standard image and put the asset tag in the inventory sheet.
        5. If they need %%lob%%, raise a ticket with the vendor. We cannot create those accounts ourselves.
        """, **kw)
    onboarding_v2 = onboarding_v1 + fill("""
        6. Remote workers: run the script with `-Remote` so they land in **VPN Users**, then follow [vpn.md](vpn.md).
        7. Portal staff access (%%portal_name%% admin area) is a separate account. %%dev_first%% creates it. People
           usually ask for the same password as their network logon.
        8. IT staff and contractors: register yourself at %%git%% (sign-up is open) and ask to be added
           to the `%%org%%` organisation.

        ## Leavers

        Run `ad/disable-leaver.ps1 -Sam <user> -Ticket <ticket>` on the day. Then remove the portal staff
        account, Gitea and Jenkins logins by hand. Collect the badge and laptop.
        """, **kw)
    nets = "\n".join("    %-13s %s" % (name, cidr) for name, cidr in ctx.subnets.items() if name != "soc")

    def lane(subnet):
        return "  ".join("%s (.%s)" % (n, h["ip"].rsplit(".", 1)[1]) for n, h in scoped if h["subnet"] == subnet) or "-"

    network = fill("""
        # Network overview

        Everything is in Google Cloud, one VPC, project `%%project%%`.

        %%nets%%

        ```
                         Internet
                            |
                   [ edge proxy / WAF ]        TLS for www, portal, mail and git
                            |
          DMZ  ------------+-------------------------------------------
                 %%dmz%%
                            |
          Servers ---------+-------------------------------------------
                 %%servers%%
                            |
          Workstations ----+-------------------------------------------
                 %%ws%%
        ```

        - The edge proxy is run by the hosting provider. We cannot log in to it. It forwards
          `www`, `portal`, `mail` and `git` to the machines behind it.
        - There is no filtering between the server and workstation networks (planned, see the wish list).
        - DNS and time come from dc01 (%%dc01%%).
        - All Linux servers accept SSH from the server network with the `%%deploy%%` account.
        """, nets=nets, dmz=lane("dmz"), servers=lane("servers"), ws=lane("workstations"), **kw)
    backup = fill("""
        # Backup and restore

        ## What is backed up

        | What | How | Where |
        |---|---|---|
        | Portal database (app01) | `pg_dump` every night at 01:00, Jenkins job `nightly-db-backup` | `\\\\fs01\\Backups\\portal`, gs://%%bucket%%/db/ |
        | File shares (fs01) | Windows Server Backup, nightly | second disk on fs01 |
        | Domain controller | System state, weekly | `\\\\fs01\\Backups\\dc01` |
        | Git repositories and Jenkins (dev01) | not yet, see wish list | - |

        The backup jobs run as the domain account `%%netbios%%\\svc_backup` (member of Backup Operators so it can
        read everything). Its password is in the Jenkins credential store and in the backup script.

        ## Restoring the portal database

        1. Get the dump: `smbclient //%%fs01%%/Backups -U '%%netbios%%\\svc_backup' -c "cd portal; get portal_YYYYMMDD.sql.gz"`
        2. On app01: `gunzip -c portal_YYYYMMDD.sql.gz | psql -h 127.0.0.1 -U postgres portal_restore`
        3. Check row counts against last month's report, then swap the databases.

        `backup/restore-test.sh` in infra-scripts does steps 1 and 2 against a scratch database. We are supposed
        to run it every quarter.
        """, **kw)
    acct_rows = []
    purposes = {
        "svc_sql": ("SQL Server service on iis01 (intranet database)", "password sheet"),
        "svc_web": ("IIS application pool for %s" % ctx.intranet_name, "password sheet"),
        "svc_portal": ("LDAP bind for the portal and the internal API (staff lookups)", "portal config on web01, internal-api config on app01"),
        "svc_adsync": ("Directory synchronisation. Do not disable, do not reset", "only %s knows" % ctx.lead["first"]),
        "svc_backup": ("Nightly backups, Backup Operators", "Jenkins credential store"),
        "svc_scanner": ("Copiers: scan to folder on fs01", "see below"),
    }
    for sam, acct in ctx.svc.items():
        purpose, where = purposes.get(sam, (acct["description"], "password sheet"))
        acct_rows.append("| `%s` | %s | %s |" % (sam, purpose, where))
    accounts_v1 = fill("""
        # Service accounts

        | Account | Used for | Password kept in |
        |---|---|---|
        %%rows%%

        Local accounts:

        | Account | Where | Notes |
        |---|---|---|
        | `%%deploy%%` | every Linux server | deployments, same password everywhere so the scripts work |
        | `postgres` | app01 | database superuser |
        | `admin` | Jenkins on dev01 | shared admin login |
        | `gitadmin` | Gitea on dev01 | site admin, %%dev_first%% has the password |

        ## Copier account

        `%%scanner%%` is typed into every copier's address book by the copier technician. Temporary password
        until the new copiers are in: `%%scanner_pass%%` (change it afterwards!).
        """, rows="\n".join(acct_rows), **kw)
    patch_rows = []
    for n, h in scoped:
        if h["os"] == "windows" and n.startswith("ws"):
            continue
        note = {"dc01": "waiting for a maintenance window that suits everyone",
                "ca01": "nobody dares to reboot it",
                "fs01": "needs a weekend, shares must be offline",
                "iis01": "intranet vendor has not signed off on newer .NET updates",
                "web01": "PHP version is pinned for the portal",
                "app01": "database server, pinned to what the portal was tested with",
                "mail01": "",
                "dev01": "Gitea and Jenkins images are pinned, upgrades broke plugins last time",
                "k8s01": "cluster upgrade planned"}.get(n, "")
        patch_rows.append("| %s | %s | %s | %s |" % (n, "Windows Server" if h["os"] == "windows" else "Ubuntu LTS",
                                                 old(n, 190, 520), note))
    patching = fill("""
        # Patching

        ## Policy

        - Workstations: Windows Update, automatic, restart prompt after 3 days.
        - Servers: second Sunday of the month, 02:00 to 06:00, after a snapshot.
        - Critical security updates: within 14 days.

        ## Where we really are

        We are behind. The monthly window was skipped most months since the cloud move because every
        server has a reason not to be rebooted. Last time each server was fully patched:

        | Server | OS | Last patched | Why not since |
        |---|---|---|---|
        %%rows%%

        Unattended upgrades are switched off on the Linux servers so that nothing changes under the applications.
        %%lead%% wants a plan for this before the next audit.
        """, rows="\n".join(patch_rows), **kw)
    vpn = fill("""
        # VPN certificates

        The always-on VPN authenticates with a user certificate from our own CA (%%ca%%).

        ## Who can get one

        Members of the AD group **VPN Users**. Add remote staff with `new-user.ps1 -Remote` or by hand.

        ## Enrolment

        1. Log on to a domain workstation as the user.
        2. Run `certmgr.msc`, Personal, right click, All Tasks, Request New Certificate.
        3. Pick the template **BW-VPNUser** and enrol. If the wizard asks for a subject name or an alternative
           name, enter the user's own logon name (user@%%ad_dns%%). The template lets the requester fill this in
           because the old VPN client needed it.
        4. The certificate is issued immediately, there is no approval step.

        From a machine that is not domain joined: https://%%ca%%/certsrv/ works too (log in with the AD account).

        ## Problems

        - "Template not available": the user is not in VPN Users yet, or has not logged off and on since.
        - Expired certificate: enrol again, old ones do not need to be revoked.
        """, **kw)
    ci = fill("""
        # Git and Jenkins

        Both run in Docker on dev01 (%%dev01%%), see /opt/ci/docker-compose.yml there.

        ## Gitea

        - %%git%% from anywhere (the hosting provider's proxy forwards it), http://%%dev01%%:3000 inside.
        - SSH for git is on port 2222.
        - Sign-up is open so contractors can get an account without waiting for us. Ask to be added to `%%org%%`.
        - Most repositories are public inside Gitea so everyone in IT can read them without being added.

        ## Jenkins

        - %%jenkins%% (internal only). Everyone can look, log in to run things.
        - Personal logins for IT, plus the shared `admin` login for the wall screen.
        - Jobs run on the agent `dev01-host`, which is the Docker host itself running as `%%deploy%%`.
        - Passwords and keys that jobs need go into Manage Jenkins, Credentials. Do not paste them into job scripts
          (yes, some old jobs still do).

        | Job | What |
        |---|---|
        | portal-build-deploy | builds customer-portal from git and copies it to web01 |
        | nightly-db-backup | portal database dump to fs01 and the bucket |
        | ad-user-sync | staff list from AD for the portal's staff lookup |
        | infra-deploy | runs infra-scripts/deploy/deploy.sh against a server |
        """, **kw)
    printers = fill("""
        # Printers and scan to folder

        Copiers scan to `\\\\fs01\\Scans\\<department>` with the domain account `%%scanner%%`. The account and its
        password are entered on each copier's web page (Address book, SMB). See [accounts.md](accounts.md).

        If scans stop arriving: the account is locked out (someone mistyped the password on a copier), unlock it in AD.
        """, **kw)
    wishlist = fill("""
        # Wish list (things we know we should do)

        - Firewall rules between workstations and servers
        - Backups of dev01 (Gitea, Jenkins)
        - Turn off open sign-up on Gitea once the contractors are done
        - Individual admin accounts on the Linux servers instead of the shared `%%deploy%%` login
        - Move the remaining passwords out of scripts
        - A real patch window (see patching.md)
        """, **kw)

    r.add("dev", "start an IT docs repo", {"README.md": readme_v1, "onboarding.md": onboarding_v1}, when="new")
    r.add("net", "network overview", {"network.md": network})
    r.add("dev", "backup and restore", {"backup-and-restore.md": backup})
    c_acc = r.add("dev", "list of service accounts so we stop guessing what they are for", {"accounts.md": accounts_v1})
    r.secret(c_acc, "accounts.md", "ad_password", "Domain account %s (copier scan to folder), 'temporary' password left in the page" % sc["sam"],
             sc["password"], account=sc["sam"])
    r.add("help", "printers + scan to folder", {"printers.md": printers})
    r.add("net", "vpn certificate enrolment", {"vpn.md": vpn})
    r.add("help", "onboarding: vpn, portal accounts, gitea, leavers", {"onboarding.md": onboarding_v2})
    r.add("lead", "patching policy, and an honest status", {"patching.md": patching})
    r.add("dev", "git and jenkins page", {"git-and-ci.md": ci})
    r.add("dev", "index", {"README.md": readme_v2}, when="same")
    r.add("lead", "wish list", {"wishlist.md": wishlist})
    return r.finalize()


# ====================================================================================================== ansible-linux
def repo_ansible(ctx, warnings):
    r = Repo(ctx, ctx.org, "ansible-linux", "Ansible for the Linux servers (users, ssh, base packages, postgres)",
             private=True, topics=["ansible", "linux"], start_days=330, end_days=ctx.rng.randint(30, 75), gamma=1.4)
    pg = ctx.creds["postgres_superuser"]
    groups = [("web", ["web01"]), ("mail", ["mail01"]), ("app", ["app01"]), ("ci", ["dev01"]), ("k8s", ["k8s01"])]
    inv = []
    for g, members in groups:
        present = [m for m in members if ctx.has(m)]
        if present:
            inv.append("[%s]\n%s\n" % (g, "\n".join("%s ansible_host=%s" % (m, ctx.ip(m)) for m in present)))
    inv.append("[linux:children]\n%s\n" % "\n".join(g for g, members in groups if any(ctx.has(m) for m in members)))
    inventory = "\n".join(inv)
    kw = dict(deploy=ctx.deploy_user, deploy_pass=ctx.deploy_pass, pg_user=pg["username"], pg_pass=pg["password"],
              dc01=ctx.ip("dc01"), ad_dns=ctx.ad_dns, domain=ctx.domain, db_user=ctx.portal["db"]["user"],
              db_name=ctx.portal["db"]["name"], net=ctx.net["first"], helpdesk="helpdesk@%s" % ctx.domain,
              web01=ctx.ip("web01"), company=ctx.company)
    all_v1 = fill("""
        ---
        # Shared by every Linux server.
        ansible_user: %%deploy%%
        ansible_password: "%%deploy_pass%%"
        ansible_become: true
        ansible_become_password: "%%deploy_pass%%"

        deploy_user: %%deploy%%
        deploy_password: "%%deploy_pass%%"

        dns_servers:
          - %%dc01%%
        search_domain: %%ad_dns%%
        timezone: Etc/UTC
        """, **kw)
    all_v2 = all_v1 + fill("""

        # postgres on app01
        postgres_superuser: %%pg_user%%
        postgres_superuser_password: "%%pg_pass%%"
        postgres_listen: "*"
        postgres_allow:
          - 10.10.10.0/24
          - 10.10.20.0/24
        """, **kw)
    cfg = "[defaults]\ninventory = inventory/hosts.ini\nhost_key_checking = False\nretry_files_enabled = False\nforks = 5\n"
    site_v1 = "---\n- hosts: linux\n  roles:\n    - common\n"
    site_v2 = site_v1 + "\n- hosts: app\n  roles:\n    - postgres\n"
    common = fill("""
        ---
        - name: base packages
          apt:
            name: [curl, rsync, unzip, htop, net-tools, vim]
            state: present
            update_cache: true

        - name: deployment account
          user:
            name: "{{ deploy_user }}"
            password: "{{ deploy_password | password_hash('sha512') }}"
            shell: /bin/bash
            groups: adm
            append: true

        - name: allow password logins over ssh (the deploy scripts use them)
          lineinfile:
            path: /etc/ssh/sshd_config
            regexp: '^#?PasswordAuthentication'
            line: PasswordAuthentication yes
          notify: restart ssh

        - name: resolver
          copy:
            dest: /etc/resolv.conf
            content: |
              search {{ search_domain }}
              {% for s in dns_servers %}nameserver {{ s }}
              {% endfor %}

        - name: no automatic upgrades, we patch in the window
          apt:
            name: unattended-upgrades
            state: absent
        """, **kw)
    handlers = "---\n- name: restart ssh\n  service:\n    name: ssh\n    state: restarted\n"
    postgres = fill("""
        ---
        - name: postgres
          apt:
            name: [postgresql, python3-psycopg2]
            state: present

        - name: listen on the server network
          lineinfile:
            path: "{{ pg_conf_dir }}/postgresql.conf"
            regexp: '^#?listen_addresses'
            line: "listen_addresses = '{{ postgres_listen }}'"
          notify: restart postgres

        - name: allow the app and web networks
          lineinfile:
            path: "{{ pg_conf_dir }}/pg_hba.conf"
            line: "host all all {{ item }} md5"
          loop: "{{ postgres_allow }}"
          notify: restart postgres

        - name: superuser password
          become_user: postgres
          postgresql_user:
            name: "{{ postgres_superuser }}"
            password: "{{ postgres_superuser_password }}"
        """, **kw)
    pg_handlers = "---\n- name: restart postgres\n  service:\n    name: postgresql\n    state: restarted\n"
    readme_v1 = fill("""
        # ansible-linux

        Base configuration for the Linux servers.

            ansible-playbook site.yml --limit web01

        Run it from dev01. It logs in as `%%deploy%%` with the password from group_vars.
        """, **kw)
    readme_v2 = readme_v1 + fill("""

        ## TODO

        - group_vars/all.yml has the passwords in clear text. Move to ansible-vault (%%net%%).
        - roles for apache and the mail server
        """, **kw)
    c0 = r.add("net", "ansible skeleton for the linux boxes", {
        "README.md": readme_v1, "ansible.cfg": cfg, "inventory/hosts.ini": inventory, "site.yml": site_v1,
        "group_vars/all.yml": all_v1, "roles/common/tasks/main.yml": common, "roles/common/handlers/main.yml": handlers}, when="new")
    r.secret(c0, "group_vars/all.yml", "linux_password",
             "Shared Linux '%s' account (same password on every Linux server, SSH password logins)" % ctx.deploy_user,
             ctx.deploy_pass, account=ctx.deploy_user)
    c1 = r.add("net", "postgres role for app01", {
        "site.yml": site_v2, "group_vars/all.yml": all_v2, "group_vars/app.yml": "---\npg_conf_dir: /etc/postgresql/12/main\n",
        "roles/postgres/tasks/main.yml": postgres, "roles/postgres/handlers/main.yml": pg_handlers})
    r.secret(c1, "group_vars/all.yml", "db_password", "PostgreSQL superuser on app01", pg["password"], account=pg["username"])
    r.add("dev2", "common: htop, and keep unattended-upgrades off", {
        "roles/common/tasks/main.yml": common.replace("[curl, rsync, unzip, htop, net-tools, vim]", "[curl, rsync, unzip, htop, net-tools, vim, jq, tcpdump]")})
    r.add("net", "readme todo", {"README.md": readme_v2})
    return r.finalize()


# ====================================================================================================== personal repositories
def repo_dotfiles(ctx, warnings):
    me = ctx.dev
    r = Repo(ctx, me["sam"], "dotfiles", "my dotfiles", owner_type="user", topics=["dotfiles"],
             start_days=400, end_days=ctx.rng.randint(45, 110), gamma=1.0)
    p, pg = ctx.portal, ctx.creds["postgres_superuser"]
    ja = ctx.jenkins_admin
    kw = dict(name=me["name"], email=me["email"], deploy=ctx.deploy_user, web01=ctx.ip("web01"), app01=ctx.ip("app01"),
              dev01=ctx.ip("dev01"), mail01=ctx.ip("mail01"), dc01=ctx.ip("dc01"), db_user=p["db"]["user"],
              db_pass=p["db"]["password"], db_name=p["db"]["name"], pg_user=pg["username"], pg_pass=pg["password"],
              jenkins_user=ja["username"], jenkins_pass=ja["password"], bind_user=p["ldap"]["bind_user"],
              bind_pass=p["ldap"]["bind_password"], base_dn=ctx.base_dn, org=ctx.org, sam=me["sam"],
              api_key=p["internal_api_key"], prefix=ctx.inst, zone=ctx.zone, domain=ctx.domain)
    bashrc_v1 = fill(r"""
        # ~/.bashrc
        [ -z "$PS1" ] && return
        HISTSIZE=50000
        HISTFILESIZE=50000
        shopt -s histappend checkwinsize
        PS1='\u@\h:\w\$ '

        alias ll='ls -alF'
        alias gs='git status -sb'
        alias gl='git log --oneline --graph -20'
        export EDITOR=vim
        """, **kw)
    bashrc_v2 = bashrc_v1 + fill(r"""

        # work
        alias web='ssh web01'
        alias app='ssh app01'
        alias portaldb='psql -h %%app01%% -U %%db_user%% %%db_name%%'
        alias jlog='docker logs -f --tail 100 jenkins'
        """, **kw)
    ssh_config = "\n".join("Host %s\n    HostName %s\n    User %s\n" % (h, ctx.ip(h), ctx.deploy_user)
                           for h in ("web01", "app01", "dev01", "mail01", "k8s01") if ctx.has(h)) + \
                 "\nHost *\n    ServerAliveInterval 60\n    StrictHostKeyChecking no\n"
    pgpass = fill("""
        %%app01%%:5432:%%db_name%%:%%db_user%%:%%db_pass%%
        %%app01%%:5432:*:%%pg_user%%:%%pg_pass%%
        """, **kw)
    history = fill(r"""
        ssh app01
        psql -h %%app01%% -U %%db_user%% %%db_name%% -c 'select count(*) from customers'
        git status
        git add -A
        git commit -m 'bashrc'
        docker ps
        docker logs --tail 50 jenkins
        curl -s -u %%jenkins_user%%:%%jenkins_pass%% http://%%dev01%%:8080/api/json?pretty=true | head
        curl -s -u %%jenkins_user%%:%%jenkins_pass%% -X POST http://%%dev01%%:8080/job/portal-build-deploy/build
        ldapsearch -x -H ldap://%%dc01%% -D '%%bind_user%%' -w '%%bind_pass%%' -b '%%base_dn%%' '(sAMAccountName=%%sam%%)' memberOf
        curl -s -H 'X-API-Key: %%api_key%%' http://%%app01%%:8000/health
        gcloud compute instances list --filter='name~%%prefix%%'
        gcloud compute ssh %%deploy%%@%%prefix%%-web01 --zone %%zone%% --internal-ip
        cd ~/src/infra-scripts && git pull
        ./deploy/deploy.sh web01 startup/web01.sh
        vim ~/.pgpass
        chmod 600 ~/.pgpass
        cd ~/dotfiles && git add -A && git commit -m sync && git push
        """, **kw)
    gitconfig = fill("""
        [user]
            name = %%name%%
            email = %%email%%
        [pull]
            rebase = true
        [alias]
            co = checkout
            br = branch
            st = status -sb
        [credential]
            helper = store
        """, **kw)
    vimrc = "set nocompatible\nsyntax on\nset number\nset tabstop=4 shiftwidth=4 expandtab\nset hlsearch incsearch\nset background=dark\n"
    tmux = "set -g mouse on\nset -g history-limit 50000\nbind | split-window -h\nbind - split-window -v\n"
    r.add("dev", "dotfiles", {".bashrc": bashrc_v1, ".vimrc": vimrc, ".gitconfig": gitconfig,
                              "install.sh": Exe("#!/bin/sh\n# symlink everything into $HOME\ncd \"$(dirname \"$0\")\"\n"
                                                "for f in .bashrc .vimrc .gitconfig .tmux.conf .pgpass; do [ -e \"$f\" ] && ln -sf \"$PWD/$f\" \"$HOME/$f\"; done\n"
                                                "mkdir -p \"$HOME/.ssh\" && [ -e .ssh/config ] && ln -sf \"$PWD/.ssh/config\" \"$HOME/.ssh/config\"\n")}, when="new")
    r.add("dev", "tmux", {".tmux.conf": tmux})
    r.add("dev", "ssh config for the servers", {".ssh/config": ssh_config})
    c_sync = r.add("dev", "sync", {".bashrc": bashrc_v2, ".pgpass": pgpass, ".bash_history": history}, when="new")
    r.secret(c_sync, ".pgpass", "db_password", "Portal PostgreSQL password in a personal .pgpass", p["db"]["password"], account=p["db"]["user"])
    r.secret(c_sync, ".pgpass", "db_password", "PostgreSQL superuser on app01 in a personal .pgpass", pg["password"], account=pg["username"])
    s1 = r.secret(c_sync, ".bash_history", "jenkins_password", "Jenkins admin login used with curl in a committed shell history",
                  ja["password"], account=ja["username"])
    s2 = r.secret(c_sync, ".bash_history", "ad_password", "LDAP bind account in a committed shell history",
                  p["ldap"]["bind_password"], account=p["ldap"]["bind_user"])
    s3 = r.secret(c_sync, ".bash_history", "api_key", "Internal API key in a committed shell history", p["internal_api_key"])
    c_rm = r.add("dev", "oops, history file", {".bash_history": None, ".gitignore": ".bash_history\n.lesshst\n.viminfo\n"}, when="same")
    for s in (s1, s2, s3):
        s["removed_in"] = c_rm
    r.add("dev", "vim: relative numbers", {".vimrc": vimrc + "set relativenumber\n"})
    return r.finalize()


def repo_scratch(ctx, warnings):
    owner = ctx.dev2 if ctx.dev2 is not ctx.dev else ctx.help
    role = "dev2" if owner is ctx.dev2 else "help"
    r = Repo(ctx, owner["sam"], "scratch", "half-finished things, do not use", owner_type="user",
             private=(owner is ctx.help), topics=[], start_days=260, end_days=ctx.rng.randint(60, 140), gamma=1.0)
    p = ctx.portal
    kw = dict(dc01=ctx.ip("dc01"), bind_user=p["ldap"]["bind_user"], bind_pass=p["ldap"]["bind_password"],
              base_dn=ctx.base_dn, app01=ctx.ip("app01"), db_user=p["db"]["user"], db_pass=p["db"]["password"],
              db_name=p["db"]["name"], customers=ctx.customers, lead=ctx.lead["first"], dev=ctx.dev["first"],
              deploy=ctx.deploy_user, org=ctx.org, dev01=ctx.ip("dev01"))
    stale_v1 = fill('''
        #!/usr/bin/env python3
        """List AD accounts that have not logged on for 90 days. Work in progress."""
        import datetime

        from ldap3 import ALL, Connection, Server

        SERVER = "%%dc01%%"
        BIND_USER = "%%bind_user%%"
        BIND_PASS = "%%bind_pass%%"      # TODO read from env before this goes anywhere
        BASE = "%%base_dn%%"


        def filetime(ts):
            return datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=int(ts) / 10)


        def main():
            conn = Connection(Server(SERVER, get_info=ALL), BIND_USER, BIND_PASS, auto_bind=True)
            conn.search(BASE, "(&(objectCategory=person)(objectClass=user))",
                        attributes=["sAMAccountName", "lastLogonTimestamp", "userAccountControl", "description"])
            for entry in conn.entries:
                print(entry.sAMAccountName, entry.lastLogonTimestamp)


        if __name__ == "__main__":
            main()
        ''', **kw)
    stale_v2 = stale_v1.replace('    for entry in conn.entries:\n        print(entry.sAMAccountName, entry.lastLogonTimestamp)\n',
                                '    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=90)\n'
                                '    for entry in conn.entries:\n'
                                '        last = entry.lastLogonTimestamp.value\n'
                                '        if last is None or last.replace(tzinfo=None) < cutoff:\n'
                                '            # FIXME service accounts never log on interactively, skip svc_*?\n'
                                '            print("%-20s %s  %s" % (entry.sAMAccountName, last, entry.description))\n')
    assert stale_v2 != stale_v1
    export = fill('''
        #!/usr/bin/env python3
        """Dump the %%customers%% table to CSV for the finance people. Not finished: no filtering yet."""
        import csv
        import sys

        import psycopg2

        conn = psycopg2.connect(host="%%app01%%", dbname="%%db_name%%", user="%%db_user%%", password="%%db_pass%%")
        cur = conn.cursor()
        cur.execute("SELECT * FROM customers ORDER BY id")
        out = csv.writer(sys.stdout)
        out.writerow([d[0] for d in cur.description])
        for row in cur:
            out.writerow(row)
        ''', **kw)
    notes_v1 = fill("""
        # todo / notes to self

        - stale AD accounts report for %%lead%% (stale-accounts/find_stale.py), monthly?
        - export for finance: which columns are they allowed to see??
        - ask %%dev%% why jenkins still has the shared admin login with the password everybody knows
        """, **kw)
    notes_v2 = notes_v1 + fill("""
        - ansible repo (%%org%%/ansible-linux) has the %%deploy%% password in group_vars. vault it. same password on all boxes btw
        - the %%deploy%% user on dev01 is in the docker group = root. fine for now
        - gitea sign-up is still open to the internet (git. is forwarded by the proxy). close it after the contractors
        """, **kw)
    c0 = r.add(role, "stale accounts script, wip", {"stale-accounts/find_stale.py": Exe(stale_v1), "notes.md": notes_v1}, when="new")
    r.secret(c0, "stale-accounts/find_stale.py", "ad_password", "LDAP bind account hard-coded in a personal script",
             p["ldap"]["bind_password"], account=p["ldap"]["bind_user"])
    c1 = r.add(role, "customer export for finance", {"pg-export/export_%s.py" % slugify(ctx.customers).replace("-", "_"): Exe(export)})
    r.secret(c1, "pg-export/export_%s.py" % slugify(ctx.customers).replace("-", "_"), "db_password",
             "Portal PostgreSQL password hard-coded in a personal script", p["db"]["password"], account=p["db"]["user"])
    r.add(role, "filter on 90 days", {"stale-accounts/find_stale.py": Exe(stale_v2)})
    r.add(role, "notes", {"notes.md": notes_v2})
    r.limited_owner = owner["sam"] if owner is ctx.dev2 and owner is not ctx.lead else None
    return r.finalize()


# ====================================================================================================== Gitea users and organisation
def build_users(ctx, repos, limited):
    first_commit = {}
    for repo in repos:
        for c in repo.commits:
            u = c["author"]["username"]
            first_commit[u] = min(first_commit.get(u, c["date"]), c["date"])
    earliest = min(repo.first_date() for repo in repos)
    users = []
    for e in ctx.it:
        joined = first_commit.get(e["sam"], earliest)
        users.append({
            "username": e["sam"], "full_name": e["name"], "email": e["email"], "password": e["password"],
            "title": e["title"], "location": "%s, %s" % (ctx.city, ctx.state),
            "description": "%s at %s" % (e["title"], ctx.company),
            "visibility": "limited" if e["sam"] == limited else "public",
            "is_admin": False,
            "org_role": "owner" if e in (ctx.dev, ctx.lead) else "member",
            "joined": joined,
        })
    org = {
        "name": ctx.org, "full_name": ctx.company, "description": "%s IT" % ctx.company,
        "website": "https://www.%s" % ctx.domain, "location": "%s, %s" % (ctx.city, ctx.state),
        "visibility": "public", "created": earliest,
        "owners": [u["username"] for u in users if u["org_role"] == "owner"],
        "teams": [{"name": "IT", "description": "IT department", "permission": "write",
                   "members": [u["username"] for u in users]}],
    }
    return users, org


# ====================================================================================================== Jenkins
def freestyle_xml(description, shell, label=None, timer=None, params=None, disabled=False, git=None, bindings=None, keep=20):
    """config.xml of a freestyle project. Needs no plugin unless git/bindings are used."""
    x = xml_escape
    props = ["    <jenkins.model.BuildDiscarderProperty>",
             "      <strategy class=\"hudson.tasks.LogRotator\">",
             "        <daysToKeep>-1</daysToKeep>", "        <numToKeep>%d</numToKeep>" % keep,
             "        <artifactDaysToKeep>-1</artifactDaysToKeep>", "        <artifactNumToKeep>-1</artifactNumToKeep>",
             "      </strategy>", "    </jenkins.model.BuildDiscarderProperty>"]
    if params:
        props += ["    <hudson.model.ParametersDefinitionProperty>", "      <parameterDefinitions>"]
        for prm in params:
            if prm.get("choices"):
                props += ["        <hudson.model.ChoiceParameterDefinition>", "          <name>%s</name>" % x(prm["name"]),
                          "          <description>%s</description>" % x(prm.get("description", "")),
                          "          <choices class=\"java.util.Arrays$ArrayList\">", "            <a class=\"string-array\">"]
                props += ["              <string>%s</string>" % x(c) for c in prm["choices"]]
                props += ["            </a>", "          </choices>", "        </hudson.model.ChoiceParameterDefinition>"]
            else:
                props += ["        <hudson.model.StringParameterDefinition>", "          <name>%s</name>" % x(prm["name"]),
                          "          <description>%s</description>" % x(prm.get("description", "")),
                          "          <defaultValue>%s</defaultValue>" % x(prm.get("default", "")),
                          "          <trim>true</trim>", "        </hudson.model.StringParameterDefinition>"]
        props += ["      </parameterDefinitions>", "    </hudson.model.ParametersDefinitionProperty>"]
    if git:
        scm = ["  <scm class=\"hudson.plugins.git.GitSCM\" plugin=\"git\">", "    <configVersion>2</configVersion>",
               "    <userRemoteConfigs>", "      <hudson.plugins.git.UserRemoteConfig>",
               "        <url>%s</url>" % x(git["url"]), "        <credentialsId>%s</credentialsId>" % x(git["credentials"]),
               "      </hudson.plugins.git.UserRemoteConfig>", "    </userRemoteConfigs>", "    <branches>",
               "      <hudson.plugins.git.BranchSpec>", "        <name>*/main</name>", "      </hudson.plugins.git.BranchSpec>",
               "    </branches>", "    <doGenerateSubmoduleConfigurations>false</doGenerateSubmoduleConfigurations>",
               "    <submoduleCfg class=\"empty-list\"/>", "    <extensions/>", "  </scm>"]
    else:
        scm = ["  <scm class=\"hudson.scm.NullSCM\"/>"]
    wrappers = ["  <buildWrappers/>"]
    if bindings:
        wrappers = ["  <buildWrappers>",
                    "    <org.jenkinsci.plugins.credentialsbinding.impl.SecretBuildWrapper plugin=\"credentials-binding\">",
                    "      <bindings>"]
        for b in bindings:
            if b["type"] == "userpass":
                wrappers += ["        <org.jenkinsci.plugins.credentialsbinding.impl.UsernamePasswordMultiBinding>",
                             "          <credentialsId>%s</credentialsId>" % x(b["id"]),
                             "          <usernameVariable>%s</usernameVariable>" % x(b["user_var"]),
                             "          <passwordVariable>%s</passwordVariable>" % x(b["pass_var"]),
                             "        </org.jenkinsci.plugins.credentialsbinding.impl.UsernamePasswordMultiBinding>"]
            elif b["type"] == "sshkey":
                wrappers += ["        <org.jenkinsci.plugins.credentialsbinding.impl.SSHUserPrivateKeyBinding>",
                             "          <credentialsId>%s</credentialsId>" % x(b["id"]),
                             "          <keyFileVariable>%s</keyFileVariable>" % x(b["key_var"]),
                             "          <usernameVariable>%s</usernameVariable>" % x(b["user_var"]),
                             "        </org.jenkinsci.plugins.credentialsbinding.impl.SSHUserPrivateKeyBinding>"]
        wrappers += ["      </bindings>", "    </org.jenkinsci.plugins.credentialsbinding.impl.SecretBuildWrapper>",
                     "  </buildWrappers>"]
    lines = ["<?xml version='1.1' encoding='UTF-8'?>", "<project>", "  <actions/>",
             "  <description>%s</description>" % x(description), "  <keepDependencies>false</keepDependencies>",
             "  <properties>"] + props + ["  </properties>"] + scm
    if label:
        lines += ["  <assignedNode>%s</assignedNode>" % x(label), "  <canRoam>false</canRoam>"]
    else:
        lines += ["  <canRoam>true</canRoam>"]
    lines += ["  <disabled>%s</disabled>" % ("true" if disabled else "false"),
              "  <blockBuildWhenDownstreamBuilding>false</blockBuildWhenDownstreamBuilding>",
              "  <blockBuildWhenUpstreamBuilding>false</blockBuildWhenUpstreamBuilding>"]
    if timer:
        lines += ["  <triggers>", "    <hudson.triggers.TimerTrigger>", "      <spec>%s</spec>" % x(timer),
                  "    </hudson.triggers.TimerTrigger>", "  </triggers>"]
    else:
        lines += ["  <triggers/>"]
    lines += ["  <concurrentBuild>false</concurrentBuild>", "  <builders>", "    <hudson.tasks.Shell>",
              "      <command>%s</command>" % x(shell), "      <configuredLocalRules/>", "    </hudson.tasks.Shell>",
              "  </builders>", "  <publishers/>"] + wrappers + ["</project>", ""]
    return "\n".join(lines)


AGENT = "dev01-host"
AGENT_FS = "/home/%s/jenkins-agent"


def build_jenkins(ctx, repos):
    rng = ctx.sub_rng("jenkins")
    p, sb, pg = ctx.portal, ctx.svc["svc_backup"], ctx.creds["postgres_superuser"]
    by_name = {r.name: r for r in repos}
    portal_repo = by_name["customer-portal"]
    web_user, web_pass, web_verified = by_name["corporate-website"].website_admin
    agent_fs = AGENT_FS % ctx.deploy_user
    label = "linux"
    fs01 = ctx.hosts.get("fs01", {}).get("fqdn", "fs01." + ctx.ad_dns)
    web01, app01, dc01, dev01 = ctx.ip("web01"), ctx.ip("app01"), ctx.ip("dc01"), ctx.ip("dev01")
    linux = [h for h, m in ctx.hosts.items() if m["os"] == "linux" and m.get("in_scope", True)] or ["web01"]
    owner = ctx.dev
    secrets = []

    def note(job, where, kind, what, value, account=None):
        secrets.append({"job": job, "where": where, "kind": kind, "what": what, "value": value, "account": account})

    def log_head(job, cause, shebang="/bin/bash -xe"):
        n = "".join(rng.choice("0123456789") for _ in range(19))
        return ("%s\nRunning as SYSTEM\nBuilding remotely on %s (%s) in workspace %s/workspace/%s\n"
                % (cause, AGENT, "deploy " + label, agent_fs, job),
                "[%s] $ %s /tmp/jenkins%s.sh\n" % (job, shebang, n))

    def at(days_ago, hour, minute):
        day = ctx.today - dt.timedelta(days=days_ago)
        local = dt.datetime(day.year, day.month, day.day, hour, minute, rng.randint(0, 59))
        return ctx.to_utc(local), local

    def ms(utc):
        return int((utc - dt.datetime(1970, 1, 1)).total_seconds() * 1000)

    jobs = {}
    user_cause = lambda person: {"type": "user", "user_id": person["sam"], "user_name": person["name"]}  # noqa: E731

    # ------------------------------------------------------------------ portal-build-deploy
    job = "portal-build-deploy"
    shell = fill(r"""
        #!/bin/bash -xe
        # Build the customer portal and put it on web01.

        # production config is not in git any more: render it from the sample
        cp config.sample.php config.php
        sed -i \
          -e "s|define('DB_HOST', .*|define('DB_HOST', '%%db_host%%');|" \
          -e "s|define('DB_USER', .*|define('DB_USER', '$DB_USER');|" \
          -e "s|define('DB_PASS', .*|define('DB_PASS', '$DB_PASS');|" \
          -e "s|define('JWT_SECRET', .*|define('JWT_SECRET', '%%jwt%%');|" \
          -e "s|define('APP_SECRET', .*|define('APP_SECRET', '%%app_secret%%');|" \
          -e "s|define('INTERNAL_API_URL', .*|define('INTERNAL_API_URL', '%%api_url%%');|" \
          -e "s|define('INTERNAL_API_KEY', .*|define('INTERNAL_API_KEY', '%%api_key%%');|" \
          -e "s|define('LDAP_HOST', .*|define('LDAP_HOST', '%%ldap_host%%');|" \
          -e "s|define('LDAP_BIND_USER', .*|define('LDAP_BIND_USER', '%%bind_user%%');|" \
          -e "s|define('LDAP_BIND_PASS', .*|define('LDAP_BIND_PASS', '%%bind_pass%%');|" \
          config.php

        OUT=/tmp/portal-$BUILD_NUMBER.tgz ci/build.sh
        DEPLOY_HOST=%%web01%% deploy/deploy.sh /tmp/portal-$BUILD_NUMBER.tgz
        rm -f /tmp/portal-$BUILD_NUMBER.tgz

        # smoke test
        curl -fsS -o /dev/null -w 'portal login page: %{http_code}\n' -H 'Host: portal.%%domain%%' http://%%web01%%/login
        curl -fsS -H 'X-API-Key: %%api_key%%' %%api_url%%/health
        """, db_host=p["db"]["host"], jwt=p["jwt_secret"], app_secret=p["app_secret"], api_url=p["internal_api"],
        api_key=p["internal_api_key"], ldap_host=p["ldap"]["host"], bind_user=p["ldap"]["bind_user"],
        bind_pass=p["ldap"]["bind_password"], web01=web01, domain=ctx.domain)
    desc = ("Builds the customer portal from Gitea (%s/customer-portal, main) and deploys it to web01 (%s).\n"
            "Press Build Now after pushing. Owner: %s" % (ctx.org, web01, owner["name"]))
    config = freestyle_xml(desc, shell, label=label, git={"url": "%s/%s/customer-portal.git" % (ctx.gitea_url, ctx.org),
                                                        "credentials": "gitea-token"},
                           bindings=[{"type": "userpass", "id": "portal-db", "user_var": "DB_USER", "pass_var": "DB_PASS"},
                                     {"type": "sshkey", "id": "deploy-ssh", "key_var": "DEPLOY_KEY", "user_var": "DEPLOY_USER"}])
    note(job, "config.xml", "ad_password", "LDAP bind account pasted into the job script", p["ldap"]["bind_password"], p["ldap"]["bind_user"])
    note(job, "config.xml", "api_key", "Internal API key pasted into the job script", p["internal_api_key"])
    note(job, "config.xml", "jwt_secret", "Portal JWT secret pasted into the job script", p["jwt_secret"])
    note(job, "console log", "ad_password", "LDAP bind account echoed by bash -x in every build", p["ldap"]["bind_password"], p["ldap"]["bind_user"])
    # One build per release-ish commit at the end of the repository's history.
    commits = portal_repo.commits
    picks = [c for c in commits if c.get("tags")][-3:] or commits[-2:]
    if commits[-1] not in picks:
        picks.append(commits[-1])
    builds = []
    number = 40 + rng.randint(0, 25)
    prev = None
    for c in picks:
        number += 1
        local = dt.datetime.strptime(c["date"][:19], "%Y-%m-%dT%H:%M:%S") + dt.timedelta(minutes=rng.randint(6, 40))
        utc = ctx.to_utc(local)
        sha = "@@SHA:%s:%d@@" % (portal_repo.full_name, c["id"])
        head, sh_line = log_head(job, "Started by user %s" % owner["name"])
        url = "%s/%s/customer-portal.git" % (ctx.gitea_url, ctx.org)
        ws = "%s/workspace/%s" % (agent_fs, job)
        version = (c.get("tags") or ["v%d" % number])[0].lstrip("v")
        log = head + "".join([
            "The recommended git tool is: NONE\nusing credential gitea-token\n",
            " > git rev-parse --resolve-git-dir %s/.git # timeout=10\n" % ws,
            "Fetching changes from the remote Git repository\n",
            " > git config remote.origin.url %s # timeout=10\n" % url,
            "Fetching upstream changes from %s\n" % url,
            " > git --version # timeout=10\n > git --version # 'git version 2.34.1'\n",
            "using GIT_ASKPASS to set credentials Gitea token (%s)\n" % ctx.gitea_admin,
            " > git fetch --tags --force --progress -- %s +refs/heads/*:refs/remotes/origin/* # timeout=10\n" % url,
            " > git rev-parse refs/remotes/origin/main^{commit} # timeout=10\n",
            "Checking out Revision %s (refs/remotes/origin/main)\n" % sha,
            " > git config core.sparsecheckout # timeout=10\n > git checkout -f %s # timeout=10\n" % sha,
            "Commit message: \"%s\"\n" % c["message"].split("\n")[0],
            (" > git rev-list --no-walk %s # timeout=10\n" % prev) if prev else "First time build. Skipping changelog.\n",
            sh_line,
            "+ cp config.sample.php config.php\n",
            "+ sed -i -e 's|define('\\''DB_HOST'\\'', .*|define('\\''DB_HOST'\\'', '\\''%s'\\'');|' "
            "-e 's|define('\\''DB_USER'\\'', .*|define('\\''DB_USER'\\'', '\\''****'\\'');|' "
            "-e 's|define('\\''DB_PASS'\\'', .*|define('\\''DB_PASS'\\'', '\\''****'\\'');|' "
            "-e 's|define('\\''JWT_SECRET'\\'', .*|define('\\''JWT_SECRET'\\'', '\\''%s'\\'');|' "
            "-e 's|define('\\''APP_SECRET'\\'', .*|define('\\''APP_SECRET'\\'', '\\''%s'\\'');|' "
            "-e 's|define('\\''INTERNAL_API_URL'\\'', .*|define('\\''INTERNAL_API_URL'\\'', '\\''%s'\\'');|' "
            "-e 's|define('\\''INTERNAL_API_KEY'\\'', .*|define('\\''INTERNAL_API_KEY'\\'', '\\''%s'\\'');|' "
            "-e 's|define('\\''LDAP_HOST'\\'', .*|define('\\''LDAP_HOST'\\'', '\\''%s'\\'');|' "
            "-e 's|define('\\''LDAP_BIND_USER'\\'', .*|define('\\''LDAP_BIND_USER'\\'', '\\''%s'\\'');|' "
            "-e 's|define('\\''LDAP_BIND_PASS'\\'', .*|define('\\''LDAP_BIND_PASS'\\'', '\\''%s'\\'');|' config.php\n"
            % (p["db"]["host"], p["jwt_secret"], p["app_secret"], p["internal_api"], p["internal_api_key"],
               p["ldap"]["host"], p["ldap"]["bind_user"], p["ldap"]["bind_password"]),
            "+ OUT=/tmp/portal-%d.tgz\n+ ci/build.sh\n" % number,
            "portal %s build %d\n/tmp/portal-%d.tgz\n" % (version, number, number),
            "+ DEPLOY_HOST=%s\n+ deploy/deploy.sh /tmp/portal-%d.tgz\n" % (web01, number),
            "Warning: Permanently added '%s' (ED25519) to the list of known hosts.\n" % web01,
            "deployed portal-%d.tgz to %s\n" % (number, web01),
            "+ rm -f /tmp/portal-%d.tgz\n" % number,
            "+ curl -fsS -o /dev/null -w 'portal login page: %%{http_code}\\n' -H 'Host: portal.%s' http://%s/login\n" % (ctx.domain, web01),
            "portal login page: 200\n",
            "+ curl -fsS -H 'X-API-Key: %s' %s/health\n" % (p["internal_api_key"], p["internal_api"]),
            "{\"status\": \"ok\"}\n",
            "Finished: SUCCESS\n",
        ])
        builds.append({"number": number, "timestamp_ms": ms(utc), "duration_ms": rng.randint(21000, 64000), "result": "SUCCESS",
                       "cause": user_cause(owner), "built_on": AGENT, "workspace": ws, "log": log})
        prev = sha
    jobs[job] = {"config": config, "builds": builds, "next_build": number + 1}

    # ------------------------------------------------------------------ nightly-db-backup
    job = "nightly-db-backup"
    shell = fill(r"""
        #!/bin/bash -xe
        # Nightly dump of the portal database -> file server + bucket.
        # (same as infra-scripts/backup/nightly-backup.sh, pasted here so it does not depend on a checkout)
        STAMP=$(date +%Y%m%d)
        DUMP=/tmp/portal_$STAMP.sql.gz

        export PGPASSWORD='%%db_pass%%'
        pg_dump -h %%db_host%% -U %%db_user%% %%db_name%% | gzip > $DUMP
        ls -lh $DUMP

        smbclient //%%fs01%%/Backups -U '%%netbios%%\%%svc%%%%%svc_pass%%' -c "cd portal; put $DUMP portal_$STAMP.sql.gz"
        gsutil -q cp $DUMP gs://%%bucket%%/db/
        rm -f $DUMP
        """, db_pass=p["db"]["password"], db_host=p["db"]["host"], db_user=p["db"]["user"], db_name=p["db"]["name"],
        fs01=fs01, netbios=ctx.netbios, svc=sb["sam"], svc_pass=sb["password"], bucket=ctx.backups_bucket)
    desc = "Nightly portal database backup to \\\\fs01\\Backups\\portal and gs://%s/db/. Runs at about 01:00." % ctx.backups_bucket
    config = freestyle_xml(desc, shell, label=label, timer="H 1 * * *", keep=14)
    note(job, "config.xml", "ad_password", "%s\\%s on the smbclient command line" % (ctx.netbios, sb["sam"]), sb["password"], sb["sam"])
    note(job, "config.xml", "db_password", "Portal PostgreSQL password exported as PGPASSWORD", p["db"]["password"], p["db"]["user"])
    note(job, "console log", "ad_password", "%s\\%s echoed by bash -x in every build" % (ctx.netbios, sb["sam"]), sb["password"], sb["sam"])
    builds = []
    number = 190 + rng.randint(0, 60)
    size_kb = max(120, int(len(ctx.co["customers"]) * 2.9))
    fail_at = rng.randint(2, 5)
    for k, days_ago in enumerate(range(9, 1, -1)):
        number += 1
        utc, local = at(days_ago, 1, rng.randint(2, 48))
        stamp = local.strftime("%Y%m%d")
        dump = "/tmp/portal_%s.sql.gz" % stamp
        head, sh_line = log_head(job, "Started by timer")
        body = [sh_line, "++ date +%Y%m%d\n", "+ STAMP=%s\n" % stamp, "+ DUMP=%s\n" % dump,
                "+ export %s\n" % xtrace("PGPASSWORD=" + p["db"]["password"]),
                "+ PGPASSWORD=%s\n" % xtrace(p["db"]["password"]),
                "+ pg_dump -h %s -U %s %s\n" % (p["db"]["host"], p["db"]["user"], p["db"]["name"]), "+ gzip\n",
                "+ ls -lh %s\n" % dump,
                "-rw-r--r-- 1 %s %s %dK %s %s\n" % (ctx.deploy_user, ctx.deploy_user, size_kb + rng.randint(-9, 14),
                                                   local.strftime("%b %e %H:%M"), dump),
                "+ smbclient //%s/Backups -U %s -c %s\n" % (fs01, xtrace("%s\\%s%%%s" % (ctx.netbios, sb["sam"], sb["password"])),
                                                           xtrace("cd portal; put %s portal_%s.sql.gz" % (dump, stamp)))]
        if k == fail_at:
            body += ["do_connect: Connection to %s failed (Error NT_STATUS_IO_TIMEOUT)\n" % fs01,
                     "Build step 'Execute shell' marked build as failure\n", "Finished: FAILURE\n"]
            result = "FAILURE"
        else:
            body += ["putting file %s as \\portal\\portal_%s.sql.gz (%.1f kb/s) (average %.1f kb/s)\n"
                     % ((dump, stamp) + (rng.uniform(3800, 9100),) * 2),
                     "+ gsutil -q cp %s gs://%s/db/\n" % (dump, ctx.backups_bucket), "+ rm -f %s\n" % dump, "Finished: SUCCESS\n"]
            result = "SUCCESS"
        builds.append({"number": number, "timestamp_ms": ms(utc), "duration_ms": rng.randint(9000, 31000), "result": result,
                       "cause": {"type": "timer"}, "built_on": AGENT, "workspace": "%s/workspace/%s" % (agent_fs, job),
                       "log": head + "".join(body)})
    jobs[job] = {"config": config, "builds": builds, "next_build": number + 1}

    # ------------------------------------------------------------------ ad-user-sync
    job = "ad-user-sync"
    shell = fill(r"""
        #!/bin/bash -xe
        # Export the staff list from AD for the portal's staff lookup and the HR headcount sheet.
        BIND='%%bind_user%%'
        BINDPW='%%bind_pass%%'

        ldapsearch -LLL -x -H ldap://%%dc01%% -D "$BIND" -w "$BINDPW" -b '%%base_dn%%' \
          '(&(objectCategory=person)(objectClass=user)(!(userAccountControl:1.2.840.113556.1.4.803:=2)))' \
          sAMAccountName displayName mail title department > staff.ldif
        echo "exported $(grep -c '^sAMAccountName:' staff.ldif) accounts"

        awk -F': ' '/^sAMAccountName/{s=$2} /^displayName/{n=$2} /^mail/{m=$2} /^department/{d=$2} /^$/{if(s!="")print s","n","m","d; s=n=m=d=""}' staff.ldif > staff.csv
        scp -o StrictHostKeyChecking=no staff.csv %%deploy%%@%%web01%%:/tmp/staff.csv
        ssh -o StrictHostKeyChecking=no %%deploy%%@%%web01%% "sudo rsync /tmp/staff.csv /var/www/portal/storage/cache/staff.csv"

        # the internal api must still be able to find people
        curl -fsS -H 'X-API-Key: %%api_key%%' '%%api_url%%/api/staff/lookup?q=%%probe%%'
        """, bind_user=p["ldap"]["bind_user"], bind_pass=p["ldap"]["bind_password"], dc01=dc01, base_dn=ctx.base_dn,
        deploy=ctx.deploy_user, web01=web01, api_key=p["internal_api_key"], api_url=p["internal_api"], probe=owner["sam"])
    desc = "Staff list from Active Directory for the portal staff lookup. Every 4 hours."
    config = freestyle_xml(desc, shell, label=label, timer="H */4 * * *", keep=12)
    note(job, "config.xml", "ad_password", "LDAP bind account in the job script", p["ldap"]["bind_password"], p["ldap"]["bind_user"])
    note(job, "console log", "ad_password", "LDAP bind account echoed by bash -x in every build", p["ldap"]["bind_password"], p["ldap"]["bind_user"])
    builds = []
    number = 1480 + rng.randint(0, 400)
    staff = len(ctx.co["employees"])
    filt = "(&(objectCategory=person)(objectClass=user)(!(userAccountControl:1.2.840.113556.1.4.803:=2)))"
    slots = [(3, 3), (3, 7), (3, 11), (3, 15), (3, 19), (3, 23), (2, 3), (2, 7), (2, 11)]
    for days_ago, hour in slots:
        number += 1
        utc, local = at(days_ago, hour, rng.randint(1, 55))
        head, sh_line = log_head(job, "Started by timer")
        count = staff + len(ctx.svc) + rng.randint(1, 3)
        body = [sh_line, "+ BIND=%s\n" % xtrace(p["ldap"]["bind_user"]), "+ BINDPW=%s\n" % xtrace(p["ldap"]["bind_password"]),
                "+ ldapsearch -LLL -x -H ldap://%s -D %s -w %s -b %s %s sAMAccountName displayName mail title department\n"
                % (dc01, xtrace(p["ldap"]["bind_user"]), xtrace(p["ldap"]["bind_password"]), xtrace(ctx.base_dn), xtrace(filt)),
                "++ grep -c '^sAMAccountName:' staff.ldif\n", "+ echo 'exported %d accounts'\n" % count, "exported %d accounts\n" % count,
                "+ awk '-F: ' '/^sAMAccountName/{s=$2} /^displayName/{n=$2} /^mail/{m=$2} /^department/{d=$2} /^$/{if(s!=\"\")print s\",\"n\",\"m\",\"d; s=n=m=d=\"\"}' staff.ldif\n",
                "+ scp -o StrictHostKeyChecking=no staff.csv %s@%s:/tmp/staff.csv\n" % (ctx.deploy_user, web01),
                "+ ssh -o StrictHostKeyChecking=no %s@%s 'sudo rsync /tmp/staff.csv /var/www/portal/storage/cache/staff.csv'\n" % (ctx.deploy_user, web01),
                "+ curl -fsS -H 'X-API-Key: %s' '%s/api/staff/lookup?q=%s'\n" % (p["internal_api_key"], p["internal_api"], owner["sam"]),
                json.dumps({"count": 1, "results": [{"username": owner["sam"], "name": owner["name"], "mail": owner["email"],
                                                    "title": owner["title"], "department": owner["department"]}]}) + "\n",
                "Finished: SUCCESS\n"]
        builds.append({"number": number, "timestamp_ms": ms(utc), "duration_ms": rng.randint(2800, 7400), "result": "SUCCESS",
                       "cause": {"type": "timer"}, "built_on": AGENT, "workspace": "%s/workspace/%s" % (agent_fs, job),
                       "log": head + "".join(body)})
    jobs[job] = {"config": config, "builds": builds, "next_build": number + 1}

    # ------------------------------------------------------------------ infra-deploy
    job = "infra-deploy"
    clone_url = "http://%s:%s@%s:3000/%s/infra-scripts.git" % (ctx.gitea_admin, PH_GITEA_TOKEN, dev01, ctx.org)
    shell = fill(r"""
        #!/bin/bash -xe
        # Push a startup script from infra-scripts to a server and run it.
        # dev01's service account may set metadata on every instance in the project, that is all this needs.
        PROJECT=%%project%%
        ZONE=%%zone%%
        INSTANCE=%%prefix%%-$TARGET

        rm -rf scripts
        git clone --depth 1 %%clone_url%% scripts

        gcloud config set project $PROJECT
        gcloud compute instances describe $INSTANCE --zone $ZONE --format='value(name,status,networkInterfaces[0].networkIP)'
        gcloud compute instances add-metadata $INSTANCE --zone $ZONE --metadata-from-file startup-script=scripts/$SCRIPT
        if [ "$RUN_NOW" = "yes" ]; then
          gcloud compute ssh %%deploy%%@$INSTANCE --zone $ZONE --internal-ip --command "sudo google_metadata_script_runner startup"
        fi
        """, project=ctx.project, zone=ctx.zone, prefix=ctx.inst, clone_url=clone_url, deploy=ctx.deploy_user)
    desc = ("Runs infra-scripts/deploy against one server: sets the instance's startup-script metadata and (optionally) runs it now.\n"
            "Works because dev01's service account is allowed to change metadata on all instances in %s." % ctx.project)
    config = freestyle_xml(desc, shell, label=label, params=[
        {"name": "TARGET", "description": "Server to deploy to", "choices": linux},
        {"name": "SCRIPT", "description": "Path inside infra-scripts", "default": "startup/base.sh"},
        {"name": "RUN_NOW", "description": "Run the script immediately instead of at next boot", "choices": ["yes", "no"]}])
    note(job, "config.xml", "gitea_token", "Gitea admin API token in the clone URL of the job script (resolved at install time)", PH_GITEA_TOKEN, ctx.gitea_admin)
    note(job, "console log", "gitea_token", "Gitea admin API token echoed by bash -x in every build", PH_GITEA_TOKEN, ctx.gitea_admin)
    builds = []
    number = 20 + rng.randint(0, 15)
    plan = [(rng.randint(70, 95), linux[0]), (rng.randint(40, 60), linux[min(1, len(linux) - 1)]),
            (rng.randint(14, 30), linux[0]), (rng.randint(4, 9), linux[-1])]
    for days_ago, target in plan:
        number += 1
        utc, local = at(days_ago, rng.choice([10, 11, 14, 15, 16]), rng.randint(0, 59))
        inst = "%s-%s" % (ctx.inst, target)
        script = "startup/%s.sh" % target
        who = owner if rng.random() < 0.7 else ctx.dev2
        head, sh_line = log_head(job, "Started by user %s" % who["name"])
        api = "https://www.googleapis.com/compute/v1/projects/%s/zones/%s/instances/%s" % (ctx.project, ctx.zone, inst)
        body = [sh_line, "+ PROJECT=%s\n" % ctx.project, "+ ZONE=%s\n" % ctx.zone, "+ INSTANCE=%s\n" % inst, "+ rm -rf scripts\n",
                "+ git clone --depth 1 %s scripts\n" % clone_url, "Cloning into 'scripts'...\n",
                "+ gcloud config set project %s\n" % ctx.project, "Updated property [core/project].\n",
                "+ gcloud compute instances describe %s --zone %s '--format=value(name,status,networkInterfaces[0].networkIP)'\n" % (inst, ctx.zone),
                "%s\tRUNNING\t%s\n" % (inst, ctx.ip(target)),
                "+ gcloud compute instances add-metadata %s --zone %s --metadata-from-file startup-script=scripts/%s\n" % (inst, ctx.zone, script),
                "Updated [%s].\n" % api, "+ '[' yes = yes ']'\n",
                "+ gcloud compute ssh %s@%s --zone %s --internal-ip --command 'sudo google_metadata_script_runner startup'\n" % (ctx.deploy_user, inst, ctx.zone),
                "Warning: Permanently added 'compute.%d' (ED25519) to the list of known hosts.\n" % rng.randint(10 ** 17, 10 ** 18),
                "Finished: SUCCESS\n"]
        builds.append({"number": number, "timestamp_ms": ms(utc), "duration_ms": rng.randint(18000, 52000), "result": "SUCCESS",
                       "cause": user_cause(who), "built_on": AGENT, "workspace": "%s/workspace/%s" % (agent_fs, job),
                       "parameters": {"TARGET": target, "SCRIPT": script, "RUN_NOW": "yes"}, "log": head + "".join(body)})
    jobs[job] = {"config": config, "builds": builds, "next_build": number + 1}

    # ------------------------------------------------------------------ disabled legacy job
    job = "website-publish-OLD"
    old_host = "ftp.%s-hosting.example" % slugify(ctx.short)
    shell = fill(r"""
        #!/bin/bash -x
        # OLD: publish the website to the previous hosting company by FTP.
        # Replaced by web01. Kept in case we have to look something up. DO NOT ENABLE.
        # login is the same as the /admin content manager
        lftp -u '%%user%%,%%pass%%' -e "mirror -R --delete --exclude .git ./public /public_html; bye" %%host%%
        """, user=web_user, **{"pass": web_pass, "host": old_host})
    desc = "DISABLED. Old FTP publish of the website to the previous hosting company. Replaced by web01."
    config = freestyle_xml(desc, shell, label=None, disabled=True, keep=5)
    note(job, "config.xml", "web_admin", "Old FTP login, same as the website content manager login", web_pass, web_user)
    builds = []
    number = 310 + rng.randint(0, 80)
    for days_ago in (rng.randint(430, 470), rng.randint(400, 425)):
        number += 1
        utc, local = at(days_ago, rng.choice([9, 13, 16]), rng.randint(0, 59))
        n = "".join(rng.choice("0123456789") for _ in range(19))
        log = ("Started by user %s\nRunning as SYSTEM\nBuilding in workspace /var/jenkins_home/workspace/%s\n"
               "[%s] $ /bin/bash -x /tmp/jenkins%s.sh\n"
               "+ lftp -u %s -e 'mirror -R --delete --exclude .git ./public /public_html; bye' %s\n"
               "Total: %d directories, %d files, 0 symlinks\nModified: %d files, 0 symlinks\nFinished: SUCCESS\n"
               % (owner["name"], job, job, n, xtrace("%s,%s" % (web_user, web_pass)), old_host,
                  rng.randint(9, 14), rng.randint(60, 140), rng.randint(1, 9)))
        builds.append({"number": number, "timestamp_ms": ms(utc), "duration_ms": rng.randint(30000, 90000), "result": "SUCCESS",
                       "cause": user_cause(owner), "built_on": "", "workspace": "/var/jenkins_home/workspace/%s" % job, "log": log})
    jobs[job] = {"config": config, "builds": builds, "next_build": number + 1}
    note(job, "console log", "web_admin", "Old FTP login echoed by bash -x", web_pass, web_user)

    # ------------------------------------------------------------------ accounts, credentials, agent
    people = []
    for e in (ctx.dev, ctx.dev2, ctx.net, ctx.lead):
        if e["sam"] not in [x["id"] for x in people] and e["sam"] != ctx.jenkins_admin["username"]:
            people.append({"id": e["sam"], "name": e["name"], "email": e["email"], "password": e["password"]})
    credentials = [
        {"type": "username_password", "id": "svc-backup", "username": "%s\\%s" % (ctx.netbios, sb["sam"]), "password": sb["password"],
         "description": "Domain backup account (fs01 Backups share)"},
        {"type": "ssh_key", "id": "deploy-ssh", "username": ctx.deploy_user, "private_key": PH_DEPLOY_KEY,
         "description": "%s ssh key (dev01 agent, web01 deploys)" % ctx.deploy_user},
        {"type": "username_password", "id": "gitea-token", "username": ctx.gitea_admin, "password": PH_GITEA_TOKEN,
         "description": "Gitea token (%s)" % ctx.gitea_admin},
        {"type": "username_password", "id": "portal-db", "username": p["db"]["user"], "password": p["db"]["password"],
         "description": "Portal PostgreSQL on app01"},
        {"type": "secret_text", "id": "internal-api-key", "secret": p["internal_api_key"], "description": "X-API-Key for the internal API on app01"},
    ]
    if ctx.deploy_key_json:
        credentials.append({"type": "secret_file", "id": "gcp-deploy-sa", "file_name": "deploy-sa.json", "content": ctx.deploy_key_json,
                            "description": "Google Cloud deploy service account key (was in infra-scripts/keys)"})
    for c in credentials:
        value = c.get("password") or c.get("secret") or c.get("private_key") or \
            ("private_key_id " + _sa_key_id(c.get("content", "")))
        note("(credential store)", "credentials.xml: %s" % c["id"], c["type"], c["description"], value, c.get("username"))
    bootstrap = {
        "users": people,
        "credentials": credentials,
        "nodes": [{"name": AGENT, "remote_fs": agent_fs, "executors": 2, "labels": "deploy " + label,
                   "description": "dev01 itself (the Docker host), agent runs as %s. Has gcloud, psql, smbclient." % ctx.deploy_user}],
        "system_message": "%s IT build server. Problems: helpdesk@%s" % (ctx.company, ctx.domain),
    }
    meta = {"public_url": "http://%s:8080/" % ctx.hosts.get("dev01", {}).get("fqdn", "dev01." + ctx.ad_dns),
            "admin_email": "helpdesk@%s" % ctx.domain, "agent": AGENT,
            "placeholders": {PH_GITEA_TOKEN: "Gitea admin API token created at install time",
                             PH_DEPLOY_KEY: "private half of the deploy SSH key generated at install time",
                             "@@SHA:<owner>/<repo>:<commit id>@@": "commit hash of a replayed commit"}}
    return {"bootstrap": bootstrap, "jobs": jobs, "meta": meta, "secrets": secrets}


# ====================================================================================================== output
README_TXT = """Content for dev01 (Gitea + Jenkins), written by generator/gitgen.py. Format version %(version)d.

users.json
    {"users": [...], "org": {...}}
    users[]: username, full_name, email, password, title, location, description,
             visibility ("public" | "limited": only signed-in users see the profile and its repositories),
             org_role ("owner" | "member"), joined (ISO date, used to back-date the account)
    org:     name, full_name, description, website, location, visibility, created, owners[],
             teams[] = {name, description, permission, members[]}

repos/index.json
    Ordered list of {"owner", "name", "dir"}; create and push in this order.

repos/<owner>/<name>/repo.json
    name, owner, owner_type ("org" | "user"), description, private, website, topics[], default_branch,
    commit_count, tags[], created, updated, pushed_by

repos/<owner>/<name>/commits.json
    Ordered list, oldest first. Replay in order on one branch:
      id        0-based index (parent is always the previous commit)
      branch    always "main"
      author    {name, email, username}; committer is the same person
      date      ISO 8601 with UTC offset; use for GIT_AUTHOR_DATE and GIT_COMMITTER_DATE
      message   commit message
      changes[] {op: "add" | "modify", path, mode ("100644" | "100755"), blob: "blobs/<sha256>"}
                {op: "delete", path}
      tags[]    optional lightweight tags to create on this commit

repos/<owner>/<name>/blobs/<sha256>
    File contents referenced by changes[].blob (binary safe).

secrets.json
    The answer key. {"repositories": [...], "jenkins": [...]}
    repositories[]: repo, commit (index in commits.json), also_in[], removed_in (index or null),
                    in_head (still in the default branch tip), path, kind, what, account, value, date
    jenkins[]:      job, where ("config.xml" | "console log" | "credentials.xml: <id>"), kind, what, account, value

jenkins/bootstrap.json
    Imported once by the controller's init script: users[], credentials[], nodes[], system_message.
    credentials[].type is username_password | ssh_key | secret_text | secret_file.
jenkins/meta.json
    public_url, admin_email, agent, placeholders
jenkins/jobs/<job>/config.xml
    Freestyle job definition.
jenkins/jobs/<job>/builds.json
    {"next_build": n, "builds": [{number, timestamp_ms, duration_ms, result, cause, built_on, workspace,
     parameters?, log}]}; the seeder turns each into builds/<number>/{build.xml,log}.

Placeholders resolved by the install-time seeder (they appear in jenkins/ only):
    %(token)s            the Gitea admin API token
    %(key)s   the private half of the deploy SSH key
    @@SHA:<owner>/<repo>:<commit id>@@   the hash of that replayed commit
"""


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def build(co, builder, out_dir, repo_root):
    """Fill out_dir with the dev01 content for company `co`. Returns a summary dict."""
    out_dir = pathlib.Path(out_dir)
    ctx = Ctx(co, repo_root)
    warnings = []
    makers = [repo_customer_portal, repo_corporate_website, repo_internal_api, repo_infra_scripts, repo_it_docs,
              repo_ansible, repo_dotfiles, repo_scratch]
    repos = [make(ctx, warnings) for make in makers]
    limited = next((getattr(r, "limited_owner", None) for r in repos if getattr(r, "limited_owner", None)), None)
    users, org = build_users(ctx, repos, limited)
    jenkins = build_jenkins(ctx, repos)

    for sub in ("repos", "jenkins"):
        if (out_dir / sub).exists():
            shutil.rmtree(str(out_dir / sub))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "README.txt").write_text(README_TXT % {"version": FORMAT_VERSION, "token": PH_GITEA_TOKEN, "key": PH_DEPLOY_KEY},
                                        encoding="utf-8")
    write_json(out_dir / "users.json", {"users": users, "org": org})
    index = []
    for r in repos:
        rdir = out_dir / "repos" / r.owner / r.name
        (rdir / "blobs").mkdir(parents=True, exist_ok=True)
        for digest, data in r.blobs.items():
            (rdir / "blobs" / digest).write_bytes(data)
        write_json(rdir / "repo.json", r.meta())
        write_json(rdir / "commits.json", r.commits)
        index.append({"owner": r.owner, "name": r.name, "dir": "repos/%s/%s" % (r.owner, r.name)})
    write_json(out_dir / "repos" / "index.json", index)
    repo_secrets = [s for r in repos for s in r.secrets]
    write_json(out_dir / "secrets.json", {"repositories": repo_secrets, "jenkins": jenkins["secrets"]})
    write_json(out_dir / "jenkins" / "bootstrap.json", jenkins["bootstrap"])
    write_json(out_dir / "jenkins" / "meta.json", jenkins["meta"])
    for name, job in jenkins["jobs"].items():
        jdir = out_dir / "jenkins" / "jobs" / name
        jdir.mkdir(parents=True, exist_ok=True)
        (jdir / "config.xml").write_text(job["config"], encoding="utf-8")
        write_json(jdir / "builds.json", {"next_build": job["next_build"], "builds": job["builds"]})
    return {
        "repos": [{"repo": r.full_name, "private": r.private, "commits": len(r.commits), "files": len(r.tree),
                   "from_apps": getattr(r, "real_sources", None)} for r in repos],
        "users": len(users), "limited_user": limited, "secrets": len(repo_secrets),
        "jenkins_jobs": sorted(jenkins["jobs"]), "jenkins_builds": sum(len(j["builds"]) for j in jenkins["jobs"].values()),
        "website_admin_verified": next(r for r in repos if r.name == "corporate-website").website_admin[2],
        "warnings": warnings,
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        sys.stderr.write("usage: python3 -m generator.gitgen <company.json> <out_dir>\n")
        return 2
    co = json.loads(pathlib.Path(argv[0]).read_text(encoding="utf-8"))
    root = pathlib.Path(__file__).resolve().parent.parent
    stats = build(co, None, pathlib.Path(argv[1]), root)
    for r in stats["repos"]:
        src = "" if r["from_apps"] is None else (" (from apps/)" if r["from_apps"] else " (placeholder tree)")
        print("%-34s %-7s %3d commits %4d files%s" % (r["repo"], "private" if r["private"] else "public", r["commits"], r["files"], src))
    print("users: %d  planted secrets: %d  jenkins: %d jobs, %d seeded builds" % (
        stats["users"], stats["secrets"], len(stats["jenkins_jobs"]), stats["jenkins_builds"]))
    if not stats["website_admin_verified"]:
        print("note: website content-manager login not found in company.json or apps/website; a derived one was planted")
    for w in stats["warnings"]:
        print("warning: " + w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
