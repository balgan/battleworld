#!/usr/bin/env python3
"""Checks against a running SIEM stack, used by run-tests.sh. Standard library only.

  check_stack.py static                 files of the role only (no stack needed)
  check_stack.py access                 logins with the supplied passwords work, default passwords do not
  check_stack.py manager                groups, shared configuration, rules and decoders are loaded
  check_stack.py indexer <marker> <n>   template, pipeline, the marker event in wazuh-archives-*, at least n events
                                        indexed (n = lines of archives.json: a refused document would be missing)
  check_stack.py dashboards [--data]    saved objects exist and resolve; with --data every panel query returns events
  check_stack.py groups-logic           agent name / operating system to group mapping of bw-siem

Reads the same environment as bw-siem (BW_SIEM_PORT_*, WAZUH_DASHBOARD_PASSWORD, WAZUH_API_PASSWORD).
Prints one line per check and exits 1 when any check failed.
"""
import base64
import importlib.machinery
import importlib.util
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.dom.minidom

ROLE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STACK = os.path.join(ROLE, "stack")
TLS = ssl.create_default_context()
TLS.check_hostname = False
TLS.verify_mode = ssl.CERT_NONE  # loopback, certificates from the stack's private CA
failures = []

DASHBOARD_TITLES = ["Battleworld: Range overview", "Battleworld: Web and WAF", "Battleworld: Identity and Active Directory",
                    "Battleworld: Endpoint activity", "Battleworld: Network", "Battleworld: Attack timeline"]
# Panels that stay empty in the local test, with the reason.
EMPTY_IN_TEST = {
    "bw-vis-endpoint-vulnerable-packages": "vulnerability detection is switched off in the local test",
}


def check(name, ok, detail=""):
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, (": " + detail) if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(name)
    return ok


def env(name, default=""):
    return os.environ.get(name, default)


def http(method, url, user=None, password=None, body=None, headers=None, token=None, timeout=60):
    hdrs = dict(headers or {})
    if token:
        hdrs["Authorization"] = "Bearer " + token
    elif user is not None:
        hdrs["Authorization"] = "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode()).decode()
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS), NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers
    except (urllib.error.URLError, OSError) as exc:
        return 0, str(exc).encode(), {}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def js(raw):
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return {}


def indexer(method, path, body=None):
    return http(method, "https://127.0.0.1:%s%s" % (env("BW_SIEM_PORT_INDEXER", "9200"), path), "admin",
                env("WAZUH_DASHBOARD_PASSWORD"), body)


def api(method, path, token, body=None):
    return http(method, "https://127.0.0.1:%s%s" % (env("BW_SIEM_PORT_API", "55000"), path), token=token, body=body)


def api_login(user, password):
    status, raw, _ = http("POST", "https://127.0.0.1:%s/security/user/authenticate?raw=true" % env("BW_SIEM_PORT_API", "55000"),
                          user, password, timeout=30)
    return raw.decode().strip() if status == 200 else None


def osd(method, path, body=None, headers=None, user="admin", password=None):
    hdrs = {"osd-xsrf": "true"}
    hdrs.update(headers or {})
    return http(method, "https://127.0.0.1:%s%s" % (env("BW_SIEM_PORT_DASHBOARD", "443"), path), user,
                env("WAZUH_DASHBOARD_PASSWORD") if password is None else password, body, hdrs, timeout=120)


# ------------------------------------------------------------------------------------------ static

def load_rules():
    path = os.path.join(STACK, "config", "wazuh_cluster", "etc", "rules", "local_rules.xml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    doc = xml.dom.minidom.parseString("<root>" + re.sub(r"<!--.*?-->", "", text, flags=re.S) + "</root>")
    return doc.getElementsByTagName("rule")


def cmd_static():
    rules = load_rules()
    ids = [int(r.getAttribute("id")) for r in rules]
    check("rules: well-formed XML, %d rules" % len(ids), len(ids) > 0)
    check("rules: ids are unique", len(ids) == len(set(ids)), str(sorted(i for i in set(ids) if ids.count(i) > 1)))
    check("rules: ids are inside 100100-100999", all(100100 <= i <= 100999 for i in ids), str([i for i in ids if not 100100 <= i <= 100999]))
    nested = [r.getAttribute("id") for r in rules if r.parentNode.tagName != "group" or r.parentNode.parentNode.tagName != "root"]
    check("rules: every rule sits directly in a top-level group", not nested, str(nested))
    no_text = [r.getAttribute("id") for r in rules if not r.getElementsByTagName("description")]
    check("rules: every rule has a description", not no_text, str(no_text))
    no_mitre = [r.getAttribute("id") for r in rules
                if int(r.getAttribute("level")) >= 8 and not r.getElementsByTagName("mitre")]
    check("rules: every rule of level 8 and above names a MITRE ATT&CK technique", not no_mitre, str(no_mitre))

    for rel in ("etc/decoders/local_decoder.xml", "shared/windows/agent.conf", "shared/linux/agent.conf",
                "shared/dc/agent.conf", "shared/web/agent.conf", "wazuh_manager.conf"):
        path = os.path.join(STACK, "config", "wazuh_cluster", rel)
        try:
            with open(path, encoding="utf-8") as fh:
                xml.dom.minidom.parseString("<root>" + re.sub(r"<!--.*?-->", "", fh.read(), flags=re.S) + "</root>")
            check("well-formed XML: %s" % rel, True)
        except Exception as exc:  # noqa: BLE001
            check("well-formed XML: %s" % rel, False, str(exc))
    for rel in ("wazuh_indexer/bw-pipeline.json", "wazuh_indexer/bw-template.json"):
        try:
            with open(os.path.join(STACK, "config", rel)) as fh:
                json.load(fh)
            check("valid JSON: %s" % rel, True)
        except Exception as exc:  # noqa: BLE001
            check("valid JSON: %s" % rel, False, str(exc))

    ndjson = os.path.join(STACK, "config", "wazuh_dashboard", "battleworld-dashboards.ndjson")
    with open(ndjson, encoding="utf-8") as fh:
        objects = [json.loads(line) for line in fh if line.strip()]
    titles =[o["attributes"]["title"] for o in objects if o["type"] == "dashboard"]
    check("dashboards file: the six dashboards", sorted(titles) == sorted(DASHBOARD_TITLES), str(titles))
    patterns = sorted(o["id"] for o in objects if o["type"] == "index-pattern")
    check("dashboards file: index patterns wazuh-alerts-* and wazuh-archives-*", patterns == ["wazuh-alerts-*", "wazuh-archives-*"], str(patterns))
    known = {(o["type"], o["id"]) for o in objects}
    dangling = [(o["id"], r["id"]) for o in objects for r in o.get("references", []) if (r["type"], r["id"]) not in known]
    check("dashboards file: every reference points to an object in the file", not dangling, str(dangling[:5]))


# ------------------------------------------------------------------------------------------ access

def cmd_access():
    token = api_login("wazuh-wui", env("WAZUH_API_PASSWORD"))
    check("manager API: login as wazuh-wui with the supplied password", bool(token))
    for user, password in (("wazuh", "wazuh"), ("wazuh-wui", "MyS3cr37P450r.*-"), ("wazuh-wui", "wazuh-wui")):
        check("manager API: default password of %s is refused" % user, api_login(user, password) is None)

    status, raw, _ = indexer("GET", "/_cluster/health")
    check("indexer: login as admin with the supplied password", status == 200 and js(raw).get("status") in ("green", "yellow"),
          "HTTP %s" % status)
    base = "https://127.0.0.1:%s/" % env("BW_SIEM_PORT_INDEXER", "9200")
    for user, password in (("admin", "admin"), ("admin", "SecretPassword"), ("kibanaserver", "kibanaserver"),
                           ("kibanaro", "kibanaro"), ("logstash", "logstash"), ("readall", "readall"),
                           ("snapshotrestore", "snapshotrestore")):
        status, _, _ = http("GET", base, user, password, timeout=30)
        check("indexer: default account %s/%s is refused" % (user, password), status == 401, "HTTP %s" % status)

    login = "https://127.0.0.1:%s/auth/login" % env("BW_SIEM_PORT_DASHBOARD", "443")
    hdrs = {"osd-xsrf": "true"}
    status, raw, headers = http("POST", login, body={"username": "admin", "password": env("WAZUH_DASHBOARD_PASSWORD")}, headers=hdrs)
    cookie = (headers.get("set-cookie") or "").split(";")[0]
    check("dashboard: login form accepts admin with the supplied password", status == 200 and cookie.startswith("security_authentication="),
          "HTTP %s" % status)
    status, raw, _ = http("GET", "https://127.0.0.1:%s/api/saved_objects/_find?type=dashboard&per_page=1"
                          % env("BW_SIEM_PORT_DASHBOARD", "443"), headers={"Cookie": cookie, "osd-xsrf": "true"})
    check("dashboard: the session of that login can read saved objects", status == 200 and "saved_objects" in js(raw), "HTTP %s" % status)
    for password in ("admin", "SecretPassword"):
        status, _, _ = http("POST", login, body={"username": "admin", "password": password}, headers=hdrs)
        check("dashboard: login form refuses admin/%s" % password, status == 401, "HTTP %s" % status)
    # After a deployment with other passwords: the previous ones must be gone everywhere.
    old_admin, old_api = env("BW_TEST_OLD_DASHBOARD_PASSWORD"), env("BW_TEST_OLD_API_PASSWORD")
    if old_api:
        check("manager API: the wazuh-wui password of the previous deployment is refused", api_login("wazuh-wui", old_api) is None)
    if old_admin:
        status, _, _ = http("GET", base, "admin", old_admin, timeout=30)
        check("indexer: the admin password of the previous deployment is refused", status == 401, "HTTP %s" % status)
        status, _, _ = http("POST", login, body={"username": "admin", "password": old_admin}, headers=hdrs)
        check("dashboard: the admin password of the previous deployment is refused", status == 401, "HTTP %s" % status)
    status, _, headers = osd("GET", "/")
    check("dashboard: landing page is the range overview", status == 302 and "bw-dash-overview" in (headers.get("location") or ""),
          "HTTP %s %s" % (status, headers.get("location")))
    status, raw, _ = osd("GET", "/api/status")
    check("dashboard: overall state green", js(raw).get("status", {}).get("overall", {}).get("state") == "green")
    token = token or ""
    status, raw, _ = api("GET", "/manager/info", token)
    check("manager API: reports version %s" % env("BW_SIEM_VERSION", "4.14.12"),
          js(raw).get("data", {}).get("affected_items", [{}])[0].get("version") == "v" + env("BW_SIEM_VERSION", "4.14.12"),
          raw[:200].decode("utf-8", "replace"))


# ------------------------------------------------------------------------------------------ manager

def cmd_manager():
    token = api_login("wazuh-wui", env("WAZUH_API_PASSWORD"))
    if not check("manager API: login", bool(token)):
        return
    status, raw, _ = api("GET", "/manager/configuration/validation", token)
    items = js(raw).get("data", {}).get("affected_items", [])
    check("manager: configuration, rules and decoders validate", status == 200 and items and all(i.get("status") == "OK" for i in items),
          raw[:300].decode("utf-8", "replace"))

    status, raw, _ = api("GET", "/groups?limit=100", token)
    groups = {g["name"]: g for g in js(raw).get("data", {}).get("affected_items", [])}
    for group in ("windows", "linux", "dc", "web"):
        ok = group in groups
        size = 0
        if ok:
            status, raw, _ = api("GET", "/groups/%s/configuration" % group, token)
            size = js(raw).get("data", {}).get("total_affected_items", 0)
            with open(os.path.join(STACK, "config", "wazuh_cluster", "shared", group, "agent.conf"), encoding="utf-8") as fh:
                expected = len(re.findall(r"<agent_config\b", re.sub(r"<!--.*?-->", "", fh.read(), flags=re.S)))
            ok = status == 200 and size == expected
        check("manager: group %s exists with its shared agent.conf" % group, ok, "configuration blocks loaded: %s" % size)

    expected_rules = len(load_rules())
    status, raw, _ = api("GET", "/rules?filename=local_rules.xml&limit=1", token)
    total = js(raw).get("data", {}).get("total_affected_items", 0)
    check("manager: all %d Battleworld rules are loaded" % expected_rules, total == expected_rules, "loaded: %s" % total)
    status, raw, _ = api("GET", "/decoders?filename=local_decoder.xml&limit=1", token)
    total = js(raw).get("data", {}).get("total_affected_items", 0)
    check("manager: Battleworld decoders are loaded", total >= 10, "loaded: %s" % total)
    status, raw, _ = api("GET", "/manager/configuration?section=global&field=logall_json", token)
    check("manager: logall_json is on (every event is archived)", '"yes"' in raw.decode("utf-8", "replace"), raw[:200].decode("utf-8", "replace"))
    status, raw, _ = api("GET", "/manager/configuration?section=auth", token)
    auth = js(raw).get("data", {}).get("affected_items", [{}])[0].get("auth", {})
    check("manager: agent enrolment is on, without a password (by design)", auth.get("disabled") == "no" and auth.get("use_password") == "no", str(auth)[:200])
    if not env("BW_TEST_EXPECT_RULE_ERRORS"):
        status, raw, _ = api("GET", "/manager/logs?level=error&limit=50", token)
        errors = [i.get("description", "") for i in js(raw).get("data", {}).get("affected_items", [])
                  if re.search(r"\b(rules?|decoders?|agent\.conf|ossec\.conf|cdb|lists?)\b", i.get("description", ""), re.I)]
        check("manager: no rule, decoder or configuration errors in ossec.log", not errors, " | ".join(errors[:3])[:600])


# ------------------------------------------------------------------------------------------ indexer

def cmd_indexer(marker, expected_archives):
    status, raw, _ = indexer("GET", "/_ingest/pipeline/battleworld-normalize")
    check("indexer: ingest pipeline battleworld-normalize exists", status == 200)
    status, raw, _ = indexer("GET", "/_template/battleworld")
    check("indexer: index template battleworld exists", status == 200 and "battleworld" in js(raw))

    deadline = time.time() + 240
    found = 0
    while time.time() < deadline:
        status, raw, _ = indexer("POST", "/wazuh-archives-*/_search?ignore_unavailable=true",
                                 {"size": 1, "query": {"match_phrase": {"full_log": marker}}})
        found = js(raw).get("hits", {}).get("total", {}).get("value", 0) if status == 200 else 0
        if found:
            break
        time.sleep(5)
    check("archives: the test event sent to the manager is in wazuh-archives-*", found >= 1, "marker %s not found" % marker)

    indexer("POST", "/wazuh-archives-*,wazuh-alerts-*/_refresh?ignore_unavailable=true")
    # The Battleworld pipeline is called by the Wazuh pipelines of Filebeat (an index setting is not enough,
    # see the README), so that is what has to be in the indexer.
    status, raw, _ = indexer("GET", "/_ingest/pipeline/filebeat-*-wazuh-*-pipeline")
    loaded = js(raw) if status == 200 else {}
    for kind in ("alerts", "archives"):
        steps = [d.get("processors", []) for n, d in loaded.items() if n.endswith("-wazuh-%s-pipeline" % kind)]
        last = steps[0][-1] if steps and steps[0] else {}
        check("indexer: the Wazuh %s pipeline of Filebeat ends by calling battleworld-normalize" % kind,
              len(steps) == 1 and last.get("pipeline", {}).get("name") == "battleworld-normalize", json.dumps(last)[:200])
        status, raw, _ = indexer("GET", "/wazuh-%s-4.x-*/_settings" % kind)
        check("indexer: wazuh-%s-4.x-* indices exist" % kind, status == 200 and bool(js(raw)), "HTTP %s" % status)
        status, raw, _ = indexer("GET", "/wazuh-%s-4.x-*/_mapping" % kind)
        for mapping in js(raw).values():
            props = mapping["mappings"].get("properties", {})
            dynamic = json.dumps(mapping["mappings"].get("dynamic_templates", []))
            ok = (props.get("bw", {}).get("properties", {}).get("src_ip", {}).get("type") == "keyword"
                  and props.get("data", {}).get("properties", {}).get("requestObject", {}).get("enabled") is False
                  and '"ignore_above": 8191' in dynamic and dynamic.count("string_as_keyword") == 1)
            check("indexer: wazuh-%s mapping carries the Battleworld template (over the Wazuh one)" % kind, ok, dynamic[:200])
            break

    # Every event the manager wrote must have been indexed: a refused document shows as a missing one.
    deadline = time.time() + 180
    count = -1
    while time.time() < deadline:
        indexer("POST", "/wazuh-archives-*/_refresh")
        status, raw, _ = indexer("GET", "/wazuh-archives-*/_count")
        count = js(raw).get("count", -1)
        if count >= expected_archives:
            break
        time.sleep(5)
    check("archives: all %d events written by the manager are indexed (none refused)" % expected_archives, count >= expected_archives,
          "indexed: %s" % count)
    status, raw, _ = indexer("GET", "/wazuh-a*/_count?q=bw_pipeline_error:*")
    check("indexer: no document hit an ingest pipeline error", js(raw).get("count") == 0, raw[:200].decode("utf-8", "replace"))
    for query, what in (("data.log_type:edge_access AND bw.src_scope:external", "edge requests carry bw.src_ip / bw.src_scope"),
                        ("data.zeek_log:conn AND data.src_ip:* AND NOT data.id:*", "Zeek connections carry data.src_ip instead of id.orig_h"),
                        ("data.win.system.eventID:4769 AND bw.user:*", "Windows events carry bw.user"),
                        ("rule.groups:waf_blocked AND data.transaction.messages.details.ruleId:*", "WAF events carry the CRS rule ids")):
        status, raw, _ = indexer("GET", "/wazuh-archives-*/_count?q=" + urllib.parse.quote(query))
        check("pipeline: " + what, js(raw).get("count", 0) > 0, raw[:200].decode("utf-8", "replace"))


def cmd_flow(marker):
    """One event sent to the manager must arrive in wazuh-archives-*, normalised, and nothing may be refused."""
    deadline = time.time() + 180
    found = 0
    while time.time() < deadline:
        status, raw, _ = indexer("POST", "/wazuh-archives-*/_search?ignore_unavailable=true",
                                 {"size": 1, "query": {"match_phrase": {"full_log": marker}}})
        hits = js(raw).get("hits", {}) if status == 200 else {}
        found = hits.get("total", {}).get("value", 0)
        if found:
            source = hits["hits"][0]["_source"]
            check("flow: the event sent to the manager is in wazuh-archives-*", True)
            check("flow: it went through the Battleworld pipeline (bw.src_ip, bw.src_scope)",
                  source.get("bw", {}).get("src_ip") == "203.0.113.77" and source.get("bw", {}).get("src_scope") == "external",
                  json.dumps(source.get("bw"))[:200])
            return
        time.sleep(5)
    check("flow: the event sent to the manager is in wazuh-archives-*", False, "marker %s not found" % marker)


# ------------------------------------------------------------------------------------------ dashboards

def lucene(kuery):
    """The panel queries use a small part of DQL; this turns them into query_string syntax for a count."""
    if not kuery.strip():
        return "*"
    out = re.sub(r"(\S+) (>=|<=|>|<) (\d+)", r"\1:\2\3", kuery)
    out = re.sub(r"\band\b", "AND", out)
    out = re.sub(r"\bor\b", "OR", out)
    out = re.sub(r"\bnot\b", "NOT", out)
    return out


def count_docs(pattern, kuery):
    status, raw, _ = indexer("POST", "/%s/_count" % pattern, {"query": {"query_string": {"query": lucene(kuery), "analyze_wildcard": True}}})
    return js(raw).get("count", -1) if status == 200 else -1


def cmd_dashboards(with_data, agent_data=True):
    status, raw, _ = osd("GET", "/api/saved_objects/_find?type=dashboard&per_page=100&search=Battleworld&search_fields=title")
    found = {o["attributes"]["title"]: o for o in js(raw).get("saved_objects", [])}
    for title in DASHBOARD_TITLES:
        check("dashboard exists: %s" % title, title in found)
    for pattern in ("wazuh-alerts-*", "wazuh-archives-*"):
        status, raw, _ = osd("GET", "/api/saved_objects/index-pattern/%s" % urllib.parse.quote(pattern, safe=""))
        attrs = js(raw).get("attributes", {})
        check("index pattern exists: %s" % pattern, status == 200 and attrs.get("title") == pattern and attrs.get("timeFieldName") == "timestamp")
    status, raw, _ = osd("GET", "/api/opensearch-dashboards/settings")
    settings = js(raw).get("settings", {})
    check("dashboard settings: light theme", settings.get("theme:darkMode", {}).get("userValue") is False)
    check("dashboard settings: default time range is the last 24 hours", "now-24h" in str(settings.get("timepicker:timeDefaults", {}).get("userValue")))

    fields = {}
    for pattern in ("wazuh-alerts-*", "wazuh-archives-*"):
        query = urllib.parse.urlencode([("pattern", pattern)] + [("meta_fields", m) for m in ("_source", "_id", "_type", "_index", "_score")])
        status, raw, _ = osd("GET", "/api/index_patterns/_fields_for_wildcard?" + query)
        fields[pattern] = {f["name"]: f for f in js(raw).get("fields", [])}

    panels = 0
    bad_refs, bad_fields, empty = [], [], []
    for title in DASHBOARD_TITLES:
        dash = found.get(title)
        if not dash:
            continue
        check("dashboard time range restores to the last 24 hours: %s" % title,
              dash["attributes"].get("timeRestore") is True and dash["attributes"].get("timeFrom") == "now-24h")
        refs = [{"type": r["type"], "id": r["id"]} for r in dash.get("references", [])]
        status, raw, _ = osd("POST", "/api/saved_objects/_bulk_get", refs)
        for obj in js(raw).get("saved_objects", []):
            panels += 1
            if obj.get("error"):
                bad_refs.append("%s -> %s" % (title, obj["id"]))
                continue
            source = json.loads(obj["attributes"]["kibanaSavedObjectMeta"]["searchSourceJSON"])
            pattern = next((r["id"] for r in obj.get("references", []) if r["type"] == "index-pattern"), None)
            kuery = source.get("query", {}).get("query", "")
            used, sub_queries = [], []
            if obj["type"] == "visualization":
                state = json.loads(obj["attributes"]["visState"])
                for agg in state.get("aggs", []):
                    if agg.get("params", {}).get("field"):
                        used.append((agg["params"]["field"], agg["type"]))
                    for flt in agg.get("params", {}).get("filters", []):
                        sub_queries.append((flt["label"], flt["input"]["query"]))
            else:
                used = [(c, "column") for c in obj["attributes"].get("columns", [])]
            if not pattern:
                continue
            for field, usage in used:
                info = fields[pattern].get(field)
                if not info:
                    bad_fields.append("%s: %s is not a field of %s" % (obj["id"], field, pattern))
                elif usage not in ("column", "count") and not info.get("aggregatable"):
                    bad_fields.append("%s: %s cannot be aggregated" % (obj["id"], field))
            if with_data:
                n = count_docs(pattern, kuery)
                if n < 0:
                    bad_fields.append("%s: query does not run: %s" % (obj["id"], kuery))
                elif n == 0 and not agent_data and "syscheck" in kuery:
                    pass
                elif n == 0 and obj["id"] not in EMPTY_IN_TEST:
                    empty.append("%s [%s]" % (obj["id"], kuery))
                for field, usage in used:
                    if usage in ("column", "count") or n <= 0 or obj["id"] in EMPTY_IN_TEST:
                        continue
                    combined = "(%s) and %s:*" % (kuery, field) if kuery.strip() else "%s:*" % field
                    if count_docs(pattern, combined) == 0:
                        empty.append("%s: no event has %s" % (obj["id"], field))
                for label, sub in sub_queries:
                    combined = "(%s) and (%s)" % (kuery, sub) if kuery.strip() else sub
                    if count_docs(pattern, combined) < 0:
                        bad_fields.append("%s: filter '%s' does not run" % (obj["id"], label))
    check("dashboards: all %d panels resolve to saved objects" % panels, panels > 60 and not bad_refs, "; ".join(bad_refs[:5]))
    check("dashboards: every field used by a panel exists and can be aggregated", not bad_fields, "; ".join(bad_fields[:8]))
    if with_data:
        check("dashboards: every panel has events behind it after the sample replay", not empty, "; ".join(empty[:12]))


# ------------------------------------------------------------------------------------------ groups logic

def cmd_groups_logic():
    loader = importlib.machinery.SourceFileLoader("bw_siem", os.path.join(ROLE, "bin", "bw-siem"))
    spec = importlib.util.spec_from_loader("bw_siem", loader)
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    loader.exec_module(module)
    with open(os.path.join(ROLE, "tests", "fixtures", "hosts.json")) as fh:
        hosts = json.load(fh)
    cases = [
        ("dc01", "", ["windows", "dc"]), ("DC01.corp.battleworld.lan", "", ["windows", "dc"]), ("ws01", "", ["windows"]),
        ("ws02", "", ["windows"]), ("fs01", "", ["windows"]), ("ca01", "", ["windows"]), ("iis01", "", ["windows"]),
        ("web01", "", ["linux", "web"]), ("edge01", "", ["linux", "web"]), ("app01", "", ["linux"]), ("dev01", "", ["linux"]),
        ("mail01", "", ["linux"]), ("siem01", "", ["linux"]),
        # hosts that are not in hosts.json fall back to what the agent reports
        ("sensor01", "ubuntu", ["linux"]), ("k8s01", "ubuntu", ["linux"]), ("ws09", "windows", ["windows"]),
        ("dc02", "Microsoft Windows Server 2022", ["windows", "dc"]), ("printer", "", []),
    ]
    for name, platform, expected in cases:
        got = module.desired_groups(name, platform, hosts)
        check("groups: %s -> %s" % (name, "+".join(expected) or "none"), got == expected, "got %s" % got)


def main():
    args = sys.argv[1:]
    command = args[0] if args else ""
    if command == "static":
        cmd_static()
    elif command == "access":
        cmd_access()
    elif command == "manager":
        cmd_manager()
    elif command == "indexer":
        cmd_indexer(args[1], int(args[2]))
    elif command == "flow":
        cmd_flow(args[1])
    elif command == "dashboards":
        cmd_dashboards("--data" in args, "--no-agent" not in args)
    elif command == "groups-logic":
        cmd_groups_logic()
    else:
        print(__doc__)
        return 2
    if failures:
        print("%d check(s) failed in '%s'" % (len(failures), command))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
