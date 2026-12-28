#!/usr/bin/env python3
"""Battleworld traffic simulator: ordinary customers using the public website and the portal.

Runs on the SIEM host (outside the attack scope) and talks to the edge proxy like any internet client would,
so the WAF, proxy and application logs contain a baseline of legitimate use for attacks to stand out from (or
hide in). Each simulated visitor keeps a stable fake source address (sent as X-Forwarded-For, which the edge
only trusts from the SOC subnet), a browser identity and, for portal users, a real customer account.

The simulator knows nothing about the applications' routes: it loads a page, follows links a person might
follow, and fills in login forms it finds. Standard library only.
"""
import hashlib
import http.cookiejar
import json
import random
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

CONFIG = sys.argv[1] if len(sys.argv) > 1 else "/etc/battleworld/sim.json"
AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
]
# Residential and mobile ranges of large US providers; the last two octets are derived per visitor.
PREFIXES = ["24.5", "24.130", "47.144", "50.35", "66.41", "67.160", "68.83", "69.181", "71.56", "73.92", "73.202",
            "75.83", "76.102", "96.60", "98.207", "99.8", "104.34", "107.77", "108.196", "172.56", "174.63", "184.56"]
AVOID = ("logout", "signout", "delete", "remove", "cancel", "mailto:", "tel:", "javascript:", "#", ".pdf", ".zip",
         ".csv", ".sql", ".gz", "backup", "/admin", "/staff", "debug", "export")
CONTEXT = ssl.create_default_context()
CONTEXT.check_hostname = False
CONTEXT.verify_mode = ssl.CERT_NONE


class Page(HTMLParser):
    """Collects links and forms."""

    def __init__(self):
        super().__init__()
        self.links, self.forms, self._form = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "form":
            self._form = {"action": a.get("action") or "", "method": (a.get("method") or "get").lower(), "inputs": []}
            self.forms.append(self._form)
        elif tag in ("input", "select", "textarea") and self._form is not None:
            self._form["inputs"].append({"name": a.get("name"), "type": (a.get("type") or "text").lower(),
                                         "value": a.get("value") or ""})

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None


class Visitor:
    def __init__(self, seed, rng):
        digest = hashlib.sha256(seed.encode()).digest()
        self.ip = "%s.%d.%d" % (PREFIXES[digest[0] % len(PREFIXES)], digest[1] or 1, (digest[2] % 253) + 1)
        self.agent = AGENTS[digest[3] % len(AGENTS)]
        self.rng = rng
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=CONTEXT),
                                                  urllib.request.HTTPCookieProcessor(self.jar))

    def fetch(self, url, data=None, referer=None):
        headers = {"User-Agent": self.agent, "X-Forwarded-For": self.ip, "Accept-Language": "en-US,en;q=0.9",
                   "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        if referer:
            headers["Referer"] = referer
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            with self.opener.open(req, timeout=20) as resp:
                raw = resp.read(400000)
                kind = resp.headers.get("Content-Type", "")
                return resp.geturl(), resp.status, raw.decode("utf-8", "replace") if "html" in kind else ""
        except urllib.error.HTTPError as err:
            return url, err.code, ""
        except Exception:
            return url, 0, ""

    def think(self, lo=2.0, hi=14.0):
        time.sleep(self.rng.uniform(lo, hi))


def same_site_links(base, html):
    page = Page()
    try:
        page.feed(html)
    except Exception:
        pass
    host = urllib.parse.urlsplit(base).netloc
    out = []
    for href in page.links:
        low = href.lower()
        if any(word in low for word in AVOID):
            continue
        full = urllib.parse.urljoin(base, href)
        parts = urllib.parse.urlsplit(full)
        if parts.scheme in ("http", "https") and parts.netloc == host:
            out.append(full)
    return out, page.forms


def browse(visitor, start, clicks):
    url, status, html = visitor.fetch(start)
    for _ in range(clicks):
        if not html:
            break
        links, _ = same_site_links(url, html)
        if not links:
            break
        visitor.think()
        nxt = visitor.rng.choice(links)
        url, status, html = visitor.fetch(nxt, referer=url)
    return url, html


def login_form(forms):
    for form in forms:
        types = [i["type"] for i in form["inputs"]]
        if "password" in types:
            return form
    return None


def portal_session(visitor, portal_url, account, wrong_password=False):
    url, status, html = visitor.fetch(portal_url)
    for _ in range(3):
        links, forms = same_site_links(url, html)
        form = login_form(forms)
        if form:
            break
        candidates = [l for l in links if "login" in l.lower() or "signin" in l.lower()]
        if not candidates:
            return
        visitor.think(1, 4)
        url, status, html = visitor.fetch(candidates[0], referer=url)
    else:
        return
    data, user_done = {}, False
    for field in form["inputs"]:
        if not field["name"]:
            continue
        if field["type"] == "password":
            data[field["name"]] = account["password"] + ("1" if wrong_password else "")
        elif field["type"] in ("text", "email") and not user_done:
            data[field["name"]] = account["username"]
            user_done = True
        elif field["type"] in ("hidden", "checkbox"):
            data[field["name"]] = field["value"]
    visitor.think(3, 9)
    target = urllib.parse.urljoin(url, form["action"] or url)
    url, status, html = visitor.fetch(target, data=data, referer=url)
    if wrong_password:
        return
    for _ in range(visitor.rng.randint(2, 9)):
        if not html:
            break
        links, _ = same_site_links(url, html)
        if not links:
            break
        visitor.think()
        url, status, html = visitor.fetch(visitor.rng.choice(links), referer=url)
    # Most people just close the tab; a few sign out.
    if visitor.rng.random() < 0.3 and html:
        page = Page()
        page.feed(html)
        outs = [h for h in page.links if "logout" in h.lower() or "signout" in h.lower()]
        if outs:
            visitor.fetch(urllib.parse.urljoin(url, outs[0]), referer=url)


def pace(rng, base):
    """Seconds until the next session: busier on weekday working hours (UTC-5), never silent."""
    now = time.gmtime(time.time() - 5 * 3600)
    factor = 1.0 if (now.tm_wday < 5 and 8 <= now.tm_hour < 18) else 3.5
    return rng.expovariate(1.0 / (base * factor))


def main():
    cfg = json.load(open(CONFIG))
    rng = random.Random()
    urls = cfg["urls"]
    accounts = cfg.get("customers", [])
    base = float(cfg.get("mean_seconds_between_sessions", 45))
    print("traffic simulator: %d customer accounts, site %s" % (len(accounts), urls.get("apex")), flush=True)
    time.sleep(60)
    while True:
        try:
            roll = rng.random()
            if roll < 0.55 or not accounts:
                visitor = Visitor("anon-%d" % rng.randint(1, 4000), rng)
                start = rng.choice([urls["apex"] + "/", urls.get("www", urls["apex"]) + "/"])
                browse(visitor, start, rng.randint(1, 7))
            elif roll < 0.60:
                # mistyped address or stale bookmark
                visitor = Visitor("anon-%d" % rng.randint(1, 4000), rng)
                visitor.fetch(urls["apex"] + "/" + rng.choice(["favicon.ico", "index.html", "home", "login", "contact-us",
                                                               "wp-login.php", "sitemap.xml", "robots.txt"]))
            else:
                account = rng.choice(accounts)
                visitor = Visitor("cust-" + account["username"], rng)
                if rng.random() < 0.4:
                    browse(visitor, urls["apex"] + "/", rng.randint(0, 2))
                    visitor.think()
                portal_session(visitor, urls["portal"] + "/", account, wrong_password=rng.random() < 0.06)
        except Exception as exc:  # keep running whatever a page does
            print("session error: %r" % (exc,), flush=True)
        time.sleep(max(3.0, pace(rng, base)))


if __name__ == "__main__":
    main()
