#!/usr/bin/env python3
"""Build the Battleworld dashboards as an OpenSearch Dashboards saved-objects file (NDJSON).

  python3 dashboards/build_dashboards.py            writes stack/config/wazuh_dashboard/battleworld-dashboards.ndjson
  python3 dashboards/build_dashboards.py --check    exits 1 when the committed file differs from what this builds

The file is imported by `bw-siem postconfig` (POST /api/saved_objects/_import?overwrite=true). Every object has a
fixed id, so importing again replaces the objects instead of adding copies. Standard library only.

How to add a panel: write one more entry in the dashboard's rows below, run this script, run `bw-siem postconfig`.

Fields used here that are not part of a stock Wazuh installation:
  bw.src_ip, bw.src_scope, bw.user     added by the ingest pipeline (stack/config/wazuh_indexer/bw-pipeline.json)
  rule.groups bw_*                      set by the Battleworld rules (stack/config/wazuh_cluster/etc/rules)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "stack", "config", "wazuh_dashboard", "battleworld-dashboards.ndjson")

ALERTS = "wazuh-alerts-*"      # rule level 3 and above
ARCHIVES = "wazuh-archives-*"  # every event the manager received
TIME_FIELD = "timestamp"
VERSION = "7.10.0"             # saved-object format; OpenSearch Dashboards migrates it forward on import

objects = []
seen_ids = set()


def add(obj):
    key = (obj["type"], obj["id"])
    if key in seen_ids:
        raise SystemExit("duplicate saved object %s %s" % key)
    seen_ids.add(key)
    objects.append(obj)
    return obj


def slug(text):
    out = []
    for ch in text.lower():
        out.append(ch if ch.isalnum() else "-")
    return "-".join(part for part in "".join(out).split("-") if part)


def search_source(index, query):
    source = {"query": {"query": query or "", "language": "kuery"}, "filter": []}
    refs = []
    if index:
        source["indexRefName"] = "kibanaSavedObjectMeta.searchSourceJSON.index"
        refs.append({"name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern", "id": index})
    return json.dumps(source, sort_keys=True), refs


# ------------------------------------------------------------------------------------------ aggregations

def count(label=None):
    params = {"customLabel": label} if label else {}
    return {"id": "1", "enabled": True, "type": "count", "params": params, "schema": "metric"}


def metric_agg(kind, field, label, agg_id="1"):
    return {"id": agg_id, "enabled": True, "type": kind, "params": {"field": field, "customLabel": label}, "schema": "metric"}


def terms(agg_id, field, size, schema, label=None, order_by="1"):
    params = {"field": field, "orderBy": order_by, "order": "desc", "size": size, "otherBucket": False,
              "otherBucketLabel": "Other", "missingBucket": False, "missingBucketLabel": "Missing"}
    if label:
        params["customLabel"] = label
    return {"id": agg_id, "enabled": True, "type": "terms", "params": params, "schema": schema}


def filters(agg_id, pairs, schema):
    return {"id": agg_id, "enabled": True, "type": "filters", "schema": schema,
            "params": {"filters": [{"input": {"query": q, "language": "kuery"}, "label": label} for label, q in pairs]}}


def over_time(agg_id="2"):
    return {"id": agg_id, "enabled": True, "type": "date_histogram", "schema": "segment",
            "params": {"field": TIME_FIELD, "timeRange": {"from": "now-24h", "to": "now"},
                       "useNormalizedOpenSearchInterval": True, "scaleMetricValues": False, "interval": "auto",
                       "drop_partials": False, "min_doc_count": 1, "extended_bounds": {}, "customLabel": "Time"}}


# ------------------------------------------------------------------------------------------ visualizations

def visualization(name, vis_type, aggs, params, index, query, description=""):
    state = {"title": name, "type": vis_type, "aggs": aggs, "params": params}
    source, refs = search_source(index, query)
    return add({
        "type": "visualization", "id": "bw-vis-" + slug(name),
        "attributes": {"title": "Battleworld - " + name, "description": description, "version": 1,
                       "visState": json.dumps(state, sort_keys=True), "uiStateJSON": "{}",
                       "kibanaSavedObjectMeta": {"searchSourceJSON": source}},
        "references": refs, "migrationVersion": {"visualization": VERSION},
    })


def metric(name, index, query, agg=None, description=""):
    params = {"addTooltip": True, "addLegend": False, "type": "metric",
              "metric": {"percentageMode": False, "useRanges": False, "colorSchema": "Green to Red",
                         "metricColorMode": "None", "colorsRange": [{"from": 0, "to": 10000}],
                         "labels": {"show": True}, "invertColors": False,
                         "style": {"bgFill": "#000", "bgColor": False, "labelColor": False, "subText": "", "fontSize": 34}}}
    return visualization(name, "metric", [agg or count(name.split(": ")[-1])], params, index, query, description)


def xy(name, index, query, split=None, kind="histogram", mode="stacked", horizontal=False, segment=None, metric_def=None,
       description=""):
    """Bar, line or area chart. Over time unless `segment` is given (then one bar per term)."""
    aggs = [metric_def or count("Events")]
    aggs.append(segment or over_time("2"))
    if split:
        aggs.append(split)
    series_type = {"histogram": "histogram", "horizontal_bar": "histogram", "line": "line", "area": "area"}[kind]
    category = {"id": "CategoryAxis-1", "type": "category", "position": "left" if horizontal else "bottom", "show": True,
                "style": {}, "scale": {"type": "linear"}, "labels": {"show": True, "filter": not horizontal, "truncate": 200},
                "title": {}}
    value = {"id": "ValueAxis-1", "name": "LeftAxis-1", "type": "value", "position": "bottom" if horizontal else "left",
             "show": True, "style": {}, "scale": {"type": "linear", "mode": "normal"},
             "labels": {"show": True, "rotate": 0, "filter": False, "truncate": 100}, "title": {"text": ""}}
    params = {"type": "horizontal_bar" if horizontal else kind, "grid": {"categoryLines": False},
              "categoryAxes": [category], "valueAxes": [value],
              "seriesParams": [{"show": True, "type": series_type, "mode": mode, "data": {"label": "Events", "id": "1"},
                                "valueAxis": "ValueAxis-1", "drawLinesBetweenPoints": True, "lineWidth": 2,
                                "showCircles": kind == "line", "interpolate": "linear"}],
              "addTooltip": True, "addLegend": bool(split), "legendPosition": "right", "times": [], "addTimeMarker": False,
              "labels": {"show": False},
              "thresholdLine": {"show": False, "value": 10, "width": 1, "style": "full", "color": "#E7664C"}}
    return visualization(name, "horizontal_bar" if horizontal else kind, aggs, params, index, query, description)


def bars(name, index, query, field, size=10, label=None, description=""):
    return xy(name, index, query, kind="horizontal_bar", horizontal=True,
              segment=terms("2", field, size, "segment", label), description=description)


def pie(name, index, query, bucket, description=""):
    params = {"type": "pie", "addTooltip": True, "addLegend": True, "legendPosition": "right", "isDonut": True,
              "labels": {"show": False, "values": True, "last_level": True, "truncate": 100}}
    return visualization(name, "pie", [count("Events"), bucket], params, index, query, description)


def table(name, index, query, buckets, metrics=None, per_page=10, description=""):
    params = {"perPage": per_page, "showPartialRows": False, "showMetricsAtAllLevels": False,
              "sort": {"columnIndex": None, "direction": None}, "showTotal": False, "totalFunc": "sum", "percentageCol": ""}
    return visualization(name, "table", (metrics or [count("Events")]) + buckets, params, index, query, description)


def heatmap(name, index, query, x_bucket, y_bucket, description=""):
    params = {"type": "heatmap", "addTooltip": True, "addLegend": True, "enableHover": False, "legendPosition": "right",
              "times": [], "colorsNumber": 5, "colorSchema": "Reds", "setColorRange": False, "colorsRange": [],
              "invertColors": False, "percentageMode": False,
              "valueAxes": [{"show": False, "id": "ValueAxis-1", "type": "value",
                             "scale": {"type": "linear", "defaultYExtents": False},
                             "labels": {"show": False, "rotate": 0, "overwriteColor": False, "color": "black"}}]}
    return visualization(name, "heatmap", [count("Alerts"), x_bucket, y_bucket], params, index, query, description)


def markdown(name, text):
    params = {"fontSize": 12, "openLinksInNewTab": False, "markdown": text}
    return visualization(name, "markdown", [], params, None, "")


def saved_search(name, index, query, columns, description=""):
    source = {"highlightAll": True, "version": True, "query": {"query": query, "language": "kuery"}, "filter": [],
              "indexRefName": "kibanaSavedObjectMeta.searchSourceJSON.index"}
    return add({
        "type": "search", "id": "bw-search-" + slug(name),
        "attributes": {"title": "Battleworld - " + name, "description": description, "hits": 0, "columns": columns,
                       "sort": [[TIME_FIELD, "desc"]], "version": 1,
                       "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps(source, sort_keys=True)}},
        "references": [{"name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern", "id": index}],
        "migrationVersion": {"search": "7.9.3"},
    })


def dashboard(dash_id, title, description, rows):
    """rows: list of (height, [(saved object, width, panel title), ...]); the grid is 48 units wide."""
    panels, refs = [], []
    y = 0
    for height, row in rows:
        x = 0
        for obj, width, panel_title in row:
            n = len(panels)
            panels.append({"version": VERSION, "gridData": {"x": x, "y": y, "w": width, "h": height, "i": "p%d" % n},
                           "panelIndex": "p%d" % n, "embeddableConfig": {}, "title": panel_title,
                           "panelRefName": "panel_%d" % n})
            refs.append({"name": "panel_%d" % n, "type": obj["type"], "id": obj["id"]})
            x += width
        if x > 48:
            raise SystemExit("row wider than 48 units in %s" % title)
        y += height
    source, _ = search_source(None, "")
    return add({
        "type": "dashboard", "id": dash_id,
        "attributes": {"title": title, "description": description, "hits": 0, "version": 1,
                       "panelsJSON": json.dumps(panels, sort_keys=True),
                       "optionsJSON": json.dumps({"hidePanelTitles": False, "useMargins": True}),
                       "timeRestore": True, "timeFrom": "now-24h", "timeTo": "now",
                       "refreshInterval": {"pause": False, "value": 60000},
                       "kibanaSavedObjectMeta": {"searchSourceJSON": source}},
        "references": refs, "migrationVersion": {"dashboard": "7.9.3"},
    })


# ------------------------------------------------------------------------------------------ index patterns

for pattern in (ALERTS, ARCHIVES):
    add({"type": "index-pattern", "id": pattern, "attributes": {"title": pattern, "timeFieldName": TIME_FIELD},
         "references": [], "migrationVersion": {"index-pattern": "7.6.0"}})

# ------------------------------------------------------------------------------------------ shared pieces

DASHBOARDS = [
    ("bw-dash-overview", "Range overview"),
    ("bw-dash-web", "Web and WAF"),
    ("bw-dash-identity", "Identity and Active Directory"),
    ("bw-dash-endpoint", "Endpoint activity"),
    ("bw-dash-network", "Network"),
    ("bw-dash-timeline", "Attack timeline"),
]
NAV = markdown("Navigation", "**Battleworld range** \u00a0|\u00a0 " + " \u00a0|\u00a0 ".join(
    "[%s](#/view/%s)" % (name, dash_id) for dash_id, name in DASHBOARDS)
    + "\n\nAlert panels read `wazuh-alerts-*` (rule level 3 and above). Volume panels read `wazuh-archives-*` "
      "(every event received). Click a value to filter the whole dashboard by it; the time range is top right.")
NAV_ROW = (4, [(NAV, 48, "")])

SEVERITY = [("Low (3 to 6)", "rule.level < 7"), ("Medium (7 to 9)", "rule.level >= 7 and rule.level < 10"),
            ("High (10 to 12)", "rule.level >= 10 and rule.level < 13"), ("Critical (13 and above)", "rule.level >= 13")]
SOURCES = [
    ("Edge proxy", "rule.groups:bw_edge"), ("Web application firewall", "rule.groups:bw_waf"),
    ("Customer portal", "rule.groups:bw_portal"), ("Internal API", "rule.groups:bw_api"),
    ("Web servers (Apache, IIS)", "rule.groups:(bw_apache or bw_iis)"), ("Intranet", "rule.groups:bw_intranet"),
    ("Linux hosts", "rule.groups:(bw_shell or bw_audit)"), ("Windows and Active Directory", "rule.groups:bw_windows"),
    ("Network sensor", "rule.groups:bw_network"), ("Kubernetes", "rule.groups:bw_k8s"),
    ("Source control and CI", "rule.groups:bw_cicd"), ("Database", "rule.groups:bw_db"), ("Mail", "rule.groups:bw_mail"),
    ("File integrity", "rule.groups:syscheck"), ("Other Wazuh rules", "not rule.groups:battleworld and not rule.groups:syscheck"),
]
ATTACK = "rule.groups:attack"
EVENT_COLUMNS = ["agent.name", "rule.level", "rule.description", "bw.src_ip", "bw.user", "rule.mitre.id"]

# ------------------------------------------------------------------------------------------ 1. Range overview

o = "Overview: "
overview_rows = [
    NAV_ROW,
    (7, [
        (metric(o + "Alerts", ALERTS, ""), 8, "Alerts"),
        (metric(o + "High and critical alerts", ALERTS, "rule.level >= 10"), 8, "High and critical (level 10+)"),
        (metric(o + "Attack alerts", ALERTS, ATTACK), 8, "Tagged as attack"),
        (metric(o + "Source addresses", ALERTS, "", metric_agg("cardinality", "bw.src_ip", "Source addresses")), 8,
         "Source addresses in alerts"),
        (metric(o + "Hosts reporting", ARCHIVES, "", metric_agg("cardinality", "agent.name", "Hosts reporting")), 8,
         "Hosts reporting"),
        (metric(o + "Events collected", ARCHIVES, ""), 8, "Events collected"),
    ]),
    (13, [
        (xy(o + "Alerts over time by severity", ALERTS, "", filters("3", SEVERITY, "group")), 28,
         "Alerts over time by severity"),
        (pie(o + "Alerts by source", ALERTS, "", filters("2", SOURCES, "segment")), 20, "Alerts by source"),
    ]),
    (13, [
        (xy(o + "Events collected over time by host", ARCHIVES, "", terms("3", "agent.name", 20, "group"), kind="area"), 28,
         "Events collected over time by host"),
        (bars(o + "Alerts by host", ALERTS, "rule.level >= 7", "agent.name", 20, "Host"), 20,
         "Alerts of level 7 and above by host"),
    ]),
    (14, [
        (table(o + "MITRE ATT&CK techniques", ALERTS, "rule.mitre.id:*",
               [terms("2", "rule.mitre.id", 20, "bucket", "Technique"), terms("3", "rule.mitre.technique", 1, "bucket", "Name")]),
         16, "MITRE ATT&CK techniques seen"),
        (pie(o + "MITRE ATT&CK tactics", ALERTS, "rule.mitre.tactic:*", terms("2", "rule.mitre.tactic", 14, "segment")), 14,
         "MITRE ATT&CK tactics"),
        (table(o + "Top source addresses", ALERTS, "bw.src_ip:*",
               [terms("2", "bw.src_ip", 15, "bucket", "Source address"), terms("3", "bw.src_scope", 1, "bucket", "Scope")],
               [count("Alerts"), metric_agg("cardinality", "rule.id", "Distinct rules", "4")]), 18,
         "Top source addresses"),
    ]),
    (14, [
        (table(o + "Top rules", ALERTS, "",
               [terms("2", "rule.description", 15, "bucket", "Rule"), terms("3", "rule.level", 1, "bucket", "Level"),
                terms("4", "rule.id", 1, "bucket", "ID")]), 24, "Rules that fired most"),
        (saved_search(o + "High and critical alerts", ALERTS, "rule.level >= 10", EVENT_COLUMNS), 24,
         "Latest high and critical alerts"),
    ]),
]
dashboard("bw-dash-overview", "Battleworld: Range overview",
          "Health of the range at a glance: how much is collected, what alerted, from where and on which host.", overview_rows)

# ------------------------------------------------------------------------------------------ 2. Web and WAF

w = "Web: "
EDGE = "rule.groups:bw_edge"
WAF = "rule.groups:bw_waf"
WEB_SOURCES = "rule.groups:(bw_edge or bw_waf or bw_portal or bw_api or bw_apache or bw_iis or bw_intranet)"
STATUS = [("2xx", "data.status:2*"), ("3xx", "data.status:3*"), ("4xx", "data.status:4*"), ("5xx", "data.status:5*")]
web_rows = [
    NAV_ROW,
    (7, [
        (metric(w + "Edge requests", ARCHIVES, EDGE), 8, "Requests at the edge"),
        (metric(w + "Edge clients", ARCHIVES, EDGE, metric_agg("cardinality", "data.client_ip", "Client addresses")), 8,
         "Client addresses"),
        (metric(w + "WAF events", ALERTS, WAF), 8, "WAF events"),
        (metric(w + "Blocked by the WAF", ALERTS, "rule.groups:waf_blocked"), 8, "Blocked by the WAF"),
        (metric(w + "Detected, not blocked", ALERTS, "rule.groups:waf_detected"), 8, "Detected, not blocked"),
        (metric(w + "Web attack alerts", ALERTS, "rule.groups:web_attack"), 8, "Web attack alerts (all sources)"),
    ]),
    (13, [
        (xy(w + "Edge requests over time by status", ARCHIVES, EDGE, filters("3", STATUS, "group")), 24,
         "Requests at the edge by status class"),
        (xy(w + "WAF events over time by outcome", ALERTS, WAF,
            filters("3", [("Blocked", "rule.groups:waf_blocked"), ("Detected, passed on", "rule.groups:waf_detected"),
                          ("Other", "not rule.groups:waf_blocked and not rule.groups:waf_detected")], "group")), 24,
         "WAF events by outcome"),
    ]),
    (13, [
        (pie(w + "WAF mode seen at the edge", ARCHIVES, EDGE, terms("2", "data.waf_mode", 5, "segment")), 10,
         "WAF mode of this range"),
        (pie(w + "WAF attack classes", ALERTS, WAF + " and rule.level >= 5", terms("2", "rule.description", 15, "segment")), 18,
         "WAF: attack classes"),
        (table(w + "WAF rule messages", ALERTS, WAF,
               [terms("2", "data.transaction.messages.message", 15, "bucket", "Core Rule Set message")]), 20,
         "WAF: Core Rule Set messages"),
    ]),
    (14, [
        (table(w + "Attacking addresses", ALERTS, "rule.groups:(web_attack or waf_attack or web_scan)",
               [terms("2", "bw.src_ip", 15, "bucket", "Source address")],
               [count("Alerts"), metric_agg("cardinality", "rule.id", "Distinct rules", "3"),
                metric_agg("min", TIME_FIELD, "First seen", "4"), metric_agg("max", TIME_FIELD, "Last seen", "5")]), 24,
         "Attacking addresses"),
        (table(w + "Attacked paths at the edge", ALERTS, EDGE + " and rule.level >= 6",
               [terms("2", "data.uri", 15, "bucket", "Request URI"), terms("3", "rule.description", 1, "bucket", "Top rule")]), 24,
         "Attacked paths at the edge"),
    ]),
    (13, [
        (table(w + "User agents", ARCHIVES, EDGE, [terms("2", "data.user_agent", 15, "bucket", "User agent")]), 20,
         "User agents at the edge"),
        (pie(w + "Requested hosts", ARCHIVES, EDGE, terms("2", "data.host", 10, "segment")), 12, "Requested host names"),
        (xy(w + "Web alerts over time by source", ALERTS, WEB_SOURCES + " and rule.level >= 5",
            filters("3", [s for s in SOURCES if s[0] in ("Edge proxy", "Web application firewall", "Customer portal",
                                                        "Internal API", "Web servers (Apache, IIS)", "Intranet")], "group")),
         16, "Alerts of level 5 and above by web source"),
    ]),
    (13, [
        (table(w + "Portal alerts", ALERTS, "rule.groups:bw_portal",
               [terms("2", "rule.description", 15, "bucket", "Rule"), terms("3", "rule.level", 1, "bucket", "Level")]), 16,
         "Customer portal"),
        (table(w + "Internal API alerts", ALERTS, "rule.groups:bw_api",
               [terms("2", "rule.description", 15, "bucket", "Rule"), terms("3", "rule.level", 1, "bucket", "Level")]), 16,
         "Internal API"),
        (table(w + "Web server and intranet alerts", ALERTS, "rule.groups:(bw_apache or bw_iis or bw_intranet)",
               [terms("2", "rule.description", 15, "bucket", "Rule"), terms("3", "agent.name", 1, "bucket", "Host")]), 16,
         "Apache, IIS and the intranet"),
    ]),
    (16, [
        (saved_search(w + "Web attack events", ALERTS, WEB_SOURCES + " and rule.level >= 6",
                      ["agent.name", "rule.level", "rule.description", "bw.src_ip", "data.uri", "data.status"]), 48,
         "Web alerts of level 6 and above"),
    ]),
]
dashboard("bw-dash-web", "Battleworld: Web and WAF",
          "Traffic at the edge proxy, what the web application firewall saw and did, and alerts from the web applications.",
          web_rows)

# ------------------------------------------------------------------------------------------ 3. Identity and AD

i = "Identity: "
AUTH_FAIL = "rule.groups:(authentication_failed or authentication_failures)"
AUTH_OK = "rule.groups:authentication_success"
SECURITY = "data.win.system.channel:Security"
identity_rows = [
    NAV_ROW,
    (7, [
        (metric(i + "Failed sign-ins", ALERTS, AUTH_FAIL), 8, "Failed sign-ins"),
        (metric(i + "Successful sign-ins", ALERTS, AUTH_OK), 8, "Successful sign-ins (alerted)"),
        (metric(i + "Password guessing alerts", ALERTS, "rule.groups:(brute_force or password_spraying)"), 8,
         "Password guessing and spraying"),
        (metric(i + "Active Directory attack alerts", ALERTS, "rule.groups:bw_ad and rule.level >= 8"), 8,
         "Active Directory attacks"),
        (metric(i + "Account and group changes", ALERTS, "rule.groups:(account_changed or group_changed or adduser)"), 8,
         "Account and group changes"),
        (metric(i + "Accounts in sign-in alerts", ALERTS, AUTH_FAIL + " or " + AUTH_OK,
                metric_agg("cardinality", "bw.user", "Accounts")), 8, "Accounts involved"),
    ]),
    (13, [
        (xy(i + "Sign-in results over time", ALERTS, AUTH_FAIL + " or " + AUTH_OK,
            filters("3", [("Failed", AUTH_FAIL), ("Succeeded", AUTH_OK)], "group")), 24, "Sign-in results over time"),
        (xy(i + "Active Directory detections over time", ALERTS, "rule.groups:bw_ad",
            terms("3", "rule.description", 10, "group")), 24, "Active Directory detections over time"),
    ]),
    (14, [
        (table(i + "Failed sign-ins by account", ALERTS, AUTH_FAIL,
               [terms("2", "bw.user", 15, "bucket", "Account")],
               [count("Failures"), metric_agg("cardinality", "bw.src_ip", "Source addresses", "3")]), 16,
         "Failed sign-ins by account"),
        (table(i + "Failed sign-ins by source", ALERTS, AUTH_FAIL,
               [terms("2", "bw.src_ip", 15, "bucket", "Source address")],
               [count("Failures"), metric_agg("cardinality", "bw.user", "Accounts tried", "3")]), 16,
         "Failed sign-ins by source (many accounts = spraying)"),
        (table(i + "Sign-in alerts by service", ALERTS, AUTH_FAIL + " or " + AUTH_OK,
               [terms("2", "agent.name", 15, "bucket", "Host"), terms("3", "rule.description", 3, "bucket", "Rule")]), 16,
         "Where sign-ins happen"),
    ]),
    (14, [
        (table(i + "Active Directory detections", ALERTS, "rule.groups:(bw_ad or adcs or kerberoasting or dcsync)",
               [terms("2", "rule.description", 20, "bucket", "Detection"), terms("3", "rule.level", 1, "bucket", "Level")],
               [count("Alerts"), metric_agg("min", TIME_FIELD, "First seen", "4"), metric_agg("max", TIME_FIELD, "Last seen", "5")]),
         28, "Active Directory and certificate services detections"),
        (pie(i + "Kerberos service ticket encryption", ARCHIVES, SECURITY + " and data.win.system.eventID:4769",
             terms("2", "data.win.eventdata.ticketEncryptionType", 6, "segment")), 10,
         "Service ticket encryption (0x17 = RC4, roasting)"),
        (pie(i + "Windows logon types", ARCHIVES, SECURITY + " and data.win.system.eventID:4624",
             terms("2", "data.win.eventdata.logonType", 8, "segment")), 10, "Windows logon types (3 network, 10 remote desktop)"),
    ]),
    (13, [
        (table(i + "Windows Security events", ARCHIVES, SECURITY,
               [terms("2", "data.win.system.eventID", 20, "bucket", "Event ID"), terms("3", "agent.name", 3, "bucket", "Host")]),
         16, "Windows Security log by event ID"),
        (table(i + "Privileged account activity", ALERTS,
               "rule.groups:(account_changed or group_changed or dcsync or gce_password_reset or privilege_escalation)",
               [terms("2", "rule.description", 15, "bucket", "Rule"), terms("3", "bw.user", 3, "bucket", "Account")]), 16,
         "Account, group and privilege changes"),
        (table(i + "Mail and web sign-in alerts", ALERTS,
               "rule.groups:(bw_mail or bw_portal or bw_intranet or bw_cicd) and rule.groups:(authentication_failed or "
               "authentication_failures or authentication_success or brute_force)",
               [terms("2", "rule.description", 15, "bucket", "Rule"), terms("3", "bw.src_ip", 3, "bucket", "Source")]), 16,
         "Mail, portal, intranet and CI sign-ins"),
    ]),
    (16, [
        (saved_search(i + "Identity events", ALERTS,
                      "rule.groups:(bw_ad or authentication_failed or authentication_failures or authentication_success "
                      "or account_changed or brute_force or password_spraying) and rule.level >= 5",
                      ["agent.name", "rule.level", "rule.description", "bw.user", "bw.src_ip", "rule.mitre.id"]), 48,
         "Identity alerts of level 5 and above"),
    ]),
]
dashboard("bw-dash-identity", "Battleworld: Identity and Active Directory",
          "Sign-ins across the range, password guessing, Kerberos and certificate abuse, directory replication and account changes.",
          identity_rows)

# ------------------------------------------------------------------------------------------ 4. Endpoint activity

e = "Endpoint: "
SHELL = "rule.groups:bw_shell"
SYSMON1 = 'data.win.system.providerName:"Microsoft-Windows-Sysmon" and data.win.system.eventID:1'
ENDPOINT = "rule.groups:(bw_shell or bw_audit or bw_windows or syscheck or falco or bw_k8s)"
endpoint_rows = [
    NAV_ROW,
    (7, [
        (metric(e + "Shell commands logged", ARCHIVES, SHELL), 8, "Linux shell commands logged"),
        (metric(e + "Windows process starts", ARCHIVES, SYSMON1), 8, "Windows process starts (Sysmon)"),
        (metric(e + "PowerShell script blocks", ARCHIVES, "data.win.system.eventID:4104"), 8, "PowerShell script blocks"),
        (metric(e + "Suspicious activity alerts", ALERTS, ENDPOINT + " and rule.level >= 10"), 8,
         "Endpoint alerts of level 10 and above"),
        (metric(e + "File integrity alerts", ALERTS, "rule.groups:syscheck"), 8, "File integrity changes"),
        (metric(e + "Malware detections", ALERTS, "rule.groups:(defender or malware or windows_defender)"), 8,
         "Defender detections"),
    ]),
    (13, [
        (xy(e + "Endpoint alerts over time by host", ALERTS, ENDPOINT + " and rule.level >= 5",
            terms("3", "agent.name", 20, "group")), 28, "Endpoint alerts of level 5 and above by host"),
        (pie(e + "Endpoint alerts by tactic", ALERTS, ENDPOINT + " and rule.mitre.tactic:*",
             terms("2", "rule.mitre.tactic", 14, "segment")), 20, "Endpoint alerts by ATT&CK tactic"),
    ]),
    (14, [
        (table(e + "Linux detections", ALERTS, "rule.groups:(bw_shell or bw_audit) and rule.level >= 5",
               [terms("2", "rule.description", 20, "bucket", "Detection"), terms("3", "agent.name", 3, "bucket", "Host")]), 24,
         "Linux: shell and audit detections"),
        (table(e + "Windows detections", ALERTS, "rule.groups:bw_windows and rule.level >= 5",
               [terms("2", "rule.description", 20, "bucket", "Detection"), terms("3", "agent.name", 3, "bucket", "Host")]), 24,
         "Windows: process, PowerShell, service and task detections"),
    ]),
    (13, [
        (table(e + "Shell commands by user", ARCHIVES, SHELL,
               [terms("2", "agent.name", 15, "bucket", "Host"), terms("3", "data.shell.user", 5, "bucket", "User")],
               [count("Commands")]), 14, "Linux: commands by host and user"),
        (pie(e + "Linux audit events by key", ARCHIVES, "data.audit.key:*", terms("2", "data.audit.key", 16, "segment")), 12,
         "Linux audit events by rule key"),
        (table(e + "Windows processes", ARCHIVES, SYSMON1,
               [terms("2", "data.win.eventdata.image", 15, "bucket", "Image"), terms("3", "agent.name", 3, "bucket", "Host")],
               [count("Starts")]), 22, "Windows: processes started"),
    ]),
    (13, [
        (table(e + "File integrity changes", ALERTS, "rule.groups:syscheck",
               [terms("2", "syscheck.path", 15, "bucket", "Path"), terms("3", "syscheck.event", 2, "bucket", "Change"),
                terms("4", "agent.name", 2, "bucket", "Host")]), 20, "File integrity: changed paths"),
        (table(e + "Containers and Kubernetes", ALERTS, "rule.groups:(bw_k8s or falco)",
               [terms("2", "rule.description", 15, "bucket", "Detection"), terms("3", "rule.level", 1, "bucket", "Level")]), 14,
         "Kubernetes audit and Falco"),
        (table(e + "Vulnerable packages", ALERTS, "rule.groups:vulnerability-detector",
               [terms("2", "agent.name", 20, "bucket", "Host"), terms("3", "data.vulnerability.severity", 4, "bucket", "Severity")],
               [metric_agg("cardinality", "data.vulnerability.cve", "CVEs")]), 14,
         "Vulnerabilities found by host (unpatched software)"),
    ]),
    (15, [
        (saved_search(e + "Shell commands", ARCHIVES, SHELL,
                      ["agent.name", "data.shell.user", "data.shell.pwd", "data.shell.command"]), 24,
         "Latest Linux shell commands"),
        (saved_search(e + "Endpoint alerts", ALERTS, ENDPOINT + " and rule.level >= 7",
                      ["agent.name", "rule.level", "rule.description", "bw.user", "rule.mitre.id"]), 24,
         "Endpoint alerts of level 7 and above"),
    ]),
]
dashboard("bw-dash-endpoint", "Battleworld: Endpoint activity",
          "What ran on the hosts: shell commands, process starts, PowerShell, file changes, malware detections and containers.",
          endpoint_rows)

# ------------------------------------------------------------------------------------------ 5. Network

n = "Network: "
SURICATA = "rule.groups:suricata"
ZEEK = "data.zeek_log:*"
CONN = "data.zeek_log:conn"
network_rows = [
    NAV_ROW,
    (7, [
        (metric(n + "Intrusion detection alerts", ALERTS, SURICATA), 8, "Suricata alerts"),
        (metric(n + "Network detections", ALERTS, "rule.groups:bw_network and rule.level >= 8"), 8,
         "Network detections of level 8 and above"),
        (metric(n + "Connections logged", ARCHIVES, CONN), 8, "Connections logged (Zeek)"),
        (metric(n + "DNS queries logged", ARCHIVES, "data.zeek_log:dns"), 8, "DNS queries logged"),
        (metric(n + "Talking hosts", ARCHIVES, CONN, metric_agg("cardinality", "data.src_ip", "Source addresses")), 8,
         "Addresses opening connections"),
        (metric(n + "Lateral movement alerts", ALERTS, 'rule.mitre.tactic:"Lateral Movement"'), 8, "Lateral movement alerts"),
    ]),
    (13, [
        (xy(n + "Intrusion detection alerts over time", ALERTS, SURICATA, terms("3", "data.alert.signature", 10, "group")), 28,
         "Suricata alerts over time by signature"),
        (pie(n + "Intrusion detection alert categories", ALERTS, SURICATA, terms("2", "data.alert.category", 10, "segment")), 20,
         "Suricata alert categories"),
    ]),
    (14, [
        (table(n + "Signatures", ALERTS, SURICATA,
               [terms("2", "data.alert.signature", 20, "bucket", "Signature"), terms("3", "data.alert.severity", 1, "bucket", "Severity")],
               [count("Alerts"), metric_agg("cardinality", "data.src_ip", "Sources", "4")]), 24, "Suricata signatures"),
        (table(n + "Protocol detections", ALERTS, "rule.groups:zeek",
               [terms("2", "rule.description", 20, "bucket", "Detection"), terms("3", "rule.level", 1, "bucket", "Level")]), 24,
         "Zeek: Kerberos, NTLM, SMB, RPC, HTTP and scan detections"),
    ]),
    (13, [
        (xy(n + "Connections over time by service", ARCHIVES, CONN, terms("3", "data.service", 10, "group"), kind="area"), 20,
         "Connections over time by service"),
        (table(n + "Top conversations", ARCHIVES, CONN,
               [terms("2", "data.src_ip", 15, "bucket", "From"), terms("3", "data.dest_ip", 3, "bucket", "To")],
               [count("Connections"), metric_agg("sum", "data.resp_bytes", "Bytes returned", "4")]), 16, "Top conversations"),
        (table(n + "Destination ports", ARCHIVES, CONN,
               [terms("2", "data.dest_port", 15, "bucket", "Port"), terms("3", "data.proto", 1, "bucket", "Protocol")],
               [count("Connections"), metric_agg("cardinality", "data.dest_ip", "Destinations", "4")]), 12,
         "Destination ports"),
    ]),
    (13, [
        (table(n + "DNS names", ARCHIVES, "data.zeek_log:dns", [terms("2", "data.query", 20, "bucket", "Name queried")]), 16,
         "DNS: names queried"),
        (table(n + "Sensor notices", ARCHIVES, "data.zeek_log:notice",
               [terms("2", "data.note", 15, "bucket", "Notice"), terms("3", "data.msg", 3, "bucket", "Message")]), 16,
         "Zeek notices"),
        (pie(n + "Sensor log volume", ARCHIVES, ZEEK, terms("2", "data.zeek_log", 12, "segment")), 16, "Zeek log volume by type"),
    ]),
    (16, [
        (saved_search(n + "Network alerts", ALERTS, "rule.groups:bw_network and rule.level >= 5",
                      ["rule.level", "rule.description", "data.src_ip", "data.dest_ip", "data.dest_port", "rule.mitre.id"]), 48,
         "Network alerts of level 5 and above"),
    ]),
]
dashboard("bw-dash-network", "Battleworld: Network",
          "What the sensor saw on the wire: Suricata alerts, Zeek protocol logs, conversations, scans and lateral movement.",
          network_rows)

# ------------------------------------------------------------------------------------------ 6. Attack timeline

t = "Timeline: "
first_last = [count("Alerts"), metric_agg("min", TIME_FIELD, "First seen", "5"), metric_agg("max", TIME_FIELD, "Last seen", "6")]
timeline_rows = [
    NAV_ROW,
    (7, [
        (metric(t + "Attack alerts", ALERTS, ATTACK), 8, "Attack alerts"),
        (metric(t + "Techniques seen", ALERTS, ATTACK, metric_agg("cardinality", "rule.mitre.id", "Techniques")), 8,
         "ATT&CK techniques seen"),
        (metric(t + "Hosts touched", ALERTS, ATTACK, metric_agg("cardinality", "agent.name", "Hosts")), 8, "Hosts with attack alerts"),
        (metric(t + "Attacking addresses", ALERTS, ATTACK, metric_agg("cardinality", "bw.src_ip", "Source addresses")), 8,
         "Source addresses"),
        (metric(t + "Accounts involved", ALERTS, ATTACK, metric_agg("cardinality", "bw.user", "Accounts")), 8, "Accounts involved"),
        (metric(t + "Critical alerts", ALERTS, "rule.level >= 13"), 8, "Critical alerts (level 13+)"),
    ]),
    (14, [
        (xy(t + "Attack alerts over time by tactic", ALERTS, ATTACK, terms("3", "rule.mitre.tactic", 14, "group")), 30,
         "Attack alerts over time by ATT&CK tactic"),
        (heatmap(t + "Tactics by host", ALERTS, ATTACK + " and rule.mitre.tactic:*",
                 terms("2", "rule.mitre.tactic", 14, "segment", "Tactic"), terms("3", "agent.name", 20, "group", "Host")), 18,
         "Where each tactic was seen"),
    ]),
    (14, [
        (table(t + "Tactics first and last seen", ALERTS, ATTACK + " and rule.mitre.tactic:*",
               [terms("2", "rule.mitre.tactic", 14, "bucket", "Tactic")],
               first_last + [metric_agg("cardinality", "agent.name", "Hosts", "7")], per_page=14), 24,
         "Progress through the kill chain: tactics, first and last seen"),
        (table(t + "Hosts first and last seen", ALERTS, ATTACK,
               [terms("2", "agent.name", 20, "bucket", "Host")],
               first_last + [metric_agg("cardinality", "rule.mitre.id", "Techniques", "7"),
                             metric_agg("max", "rule.level", "Highest level", "8")], per_page=14), 24,
         "Hosts: when the attack reached them"),
    ]),
    (14, [
        (table(t + "Techniques first and last seen", ALERTS, ATTACK + " and rule.mitre.id:*",
               [terms("2", "rule.mitre.id", 30, "bucket", "Technique"), terms("3", "rule.mitre.technique", 1, "bucket", "Name")],
               first_last), 24, "Techniques, first and last seen"),
        (table(t + "Sources first and last seen", ALERTS, ATTACK + " and bw.src_ip:*",
               [terms("2", "bw.src_ip", 20, "bucket", "Source address"), terms("3", "bw.src_scope", 1, "bucket", "Scope")],
               first_last + [metric_agg("cardinality", "agent.name", "Hosts", "7")]), 24,
         "Source addresses, first and last seen"),
    ]),
    (13, [
        (xy(t + "Attack alerts over time by host", ALERTS, ATTACK, terms("3", "agent.name", 20, "group"), kind="line", mode="normal"),
         24, "Attack alerts over time by host"),
        (table(t + "Attack detections", ALERTS, ATTACK,
               [terms("2", "rule.description", 25, "bucket", "Detection"), terms("3", "rule.level", 1, "bucket", "Level")],
               first_last), 24, "Detections, first and last seen"),
    ]),
    (22, [
        (saved_search(t + "Attack events", ALERTS, ATTACK,
                      ["agent.name", "rule.level", "rule.mitre.tactic", "rule.mitre.id", "rule.description", "bw.src_ip", "bw.user"]),
         48, "Attack events, newest first (open one for the full record)"),
    ]),
]
dashboard("bw-dash-timeline", "Battleworld: Attack timeline",
          "The attack as a sequence: which tactic was seen when, on which host, from which address, and every event behind it.",
          timeline_rows)


def render():
    return "".join(json.dumps(obj, sort_keys=True, ensure_ascii=False) + "\n" for obj in objects)


def main():
    text = render()
    if "--check" in sys.argv:
        try:
            with open(OUT, encoding="utf-8") as fh:
                current = fh.read()
        except OSError:
            current = ""
        if current != text:
            print("battleworld-dashboards.ndjson is out of date: run dashboards/build_dashboards.py")
            return 1
        print("battleworld-dashboards.ndjson is up to date (%d objects)" % len(objects))
        return 0
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text)
    kinds = {}
    for obj in objects:
        kinds[obj["type"]] = kinds.get(obj["type"], 0) + 1
    print("wrote %s: %s" % (os.path.normpath(OUT), ", ".join("%d %s" % (v, k) for k, v in sorted(kinds.items()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
