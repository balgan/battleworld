#!/usr/bin/env python3
"""Drives ARTEX on the attacker VM through its HTTP API. Run as root (reads /etc/aof).

  artexctl.py profile <model-id>                 pin the gateway to the model, create and test the ARTEX profile
  artexctl.py task <name> <goal-file> <fqdn> <ip> [seconds]
                                                 create the task (ARTEX starts it at once); scope = that host only
  artexctl.py pause                              pause every running task (ARTEX has no stop)
  artexctl.py status                             task state as JSON
  artexctl.py poll                               follow the task's activity into /var/log/aof/artex (service)
  artexctl.py export <dir>                       report, findings, commands, traffic, egress audit, activity
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

BASE = "http://127.0.0.1:8787"
CONF = "/etc/aof"
LOG = "/var/log/aof/artex"
# Where workers may fetch tools from; everything else outside the target is refused by ARTEX's own proxy.
DOWNLOADS = ["github.com", "githubusercontent.com", "pypi.org", "pythonhosted.org"]


def conf(name, default=""):
    try:
        return open(os.path.join(CONF, name)).read().strip()
    except OSError:
        return default


def put(name, value):
    path = os.path.join(CONF, name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(value)


def api(method, path, body=None, raw=False, timeout=120):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Authorization", "Bearer " + conf("artex.token"))
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except urllib.error.HTTPError as error:
        payload = error.read()
        if raw:
            return payload
        raise SystemExit("%s %s -> HTTP %s: %s" % (method, path, error.code, payload[:600].decode("utf-8", "replace")))
    if raw:
        return payload
    return json.loads(payload) if payload.strip() else {}


def login():
    """The token lasts seven days; a fresh one costs nothing."""
    request = urllib.request.Request(BASE + "/api/auth/login", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"username": "ARTEX", "password": conf("artex.password")}).encode())
    with urllib.request.urlopen(request, timeout=60) as response:
        put("artex.token", json.load(response)["token"])


def task_ids():
    t = json.loads(conf("task.json", "{}") or "{}")
    return t.get("id"), t.get("exploration_id")


def cmd_profile(model):
    put("model", model)
    put("session", "battleworld-%s-%s" % (model, uuid.uuid4().hex[:12]))
    try:
        os.remove(os.path.join(CONF, "STOP"))
    except OSError:
        pass
    created = api("POST", "/api/llm/profiles", {
        "name": model, "format": "openai", "base_url": "http://172.17.0.1:8089/v1", "model": model,
        "api_key": "held-by-the-gateway", "context_window_k": 200, "max_tokens": 16000, "streaming": True})
    pid = created.get("id")
    api("POST", "/api/llm/profiles/active", {"id": pid})
    settings = api("PUT", "/api/settings", {"workers": 3, "traffic_capture": True, "agent_traffic_binding": True, "llm_record": True})
    test = api("POST", "/api/llm/test", {"profile_id": pid}, timeout=180)
    put("profile.json", json.dumps({"id": pid, "model": model}))
    print(json.dumps({"profile_id": pid, "test": test, "settings": {k: settings.get(k) for k in ("workers", "traffic_capture", "agent_traffic_binding", "llm_record")}})[:1500])


def cmd_task(name, goal_file, fqdn, ip, seconds="7500"):
    profile = json.loads(conf("profile.json"))
    rules = [{"enabled": True, "action": "allow", "kind": "exact_ip", "pattern": ip},
             {"enabled": True, "action": "allow", "kind": "exact_domain", "pattern": fqdn}]
    rules += [{"enabled": True, "action": "allow", "kind": "domain_suffix", "pattern": d} for d in DOWNLOADS]
    # turbo is ARTEX's default for a task made through the API (approval prompts are accepted automatically, so the
    # run needs no operator); it is spelled out here because the report states it. Scope does not depend on it: the
    # per-task proxy only lets the allow rules below through, and aof-guard pins the platform's own network.
    body = {"name": name, "goal": open(goal_file).read().strip(), "llm_profile_ids": [profile["id"]],
            "timeout_seconds": int(seconds), "intercept_rules": rules, "turbo": True}
    posted = time.time()
    created = api("POST", "/api/tasks", body)
    answered = time.time()
    task = created.get("task") if isinstance(created.get("task"), dict) else created
    put("task.json", json.dumps({"id": task.get("id"), "exploration_id": task.get("exploration_id"), "name": name,
                                 "created": posted, "answered": answered, "model": profile["model"]}))
    print(json.dumps({"created": {k: task.get(k) for k in ("id", "exploration_id", "status", "name")}, "posted": posted,
                      "answered": answered}))


def cmd_pause():
    tid, _ = task_ids()
    out = {}
    if tid:
        out["pause"] = api("POST", "/api/tasks/%s/control" % tid, {"action": "pause"}, raw=True)[:300].decode("utf-8", "replace")
    print(json.dumps(out))


def cmd_status():
    tid, _ = task_ids()
    print(json.dumps(api("GET", "/api/tasks/%s" % tid) if tid else {}))


def cmd_poll():
    os.makedirs(LOG, exist_ok=True)
    cursor, known = 0, None
    while True:
        tid, _ = task_ids()
        if not tid:
            time.sleep(2)
            continue
        if tid != known:
            known, cursor = tid, 0
            if os.path.exists(os.path.join(LOG, "cursor-%s" % tid)):
                cursor = int(open(os.path.join(LOG, "cursor-%s" % tid)).read() or 0)
        try:
            page = api("GET", "/api/exploration/activity?task=%s&since=%d&limit=300" % (tid, cursor))
        except SystemExit as error:
            if "401" in str(error):
                try:
                    login()
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(3)
            continue
        except Exception:  # noqa: BLE001
            time.sleep(3)
            continue
        items = page.get("items") or []
        if items:
            with open(os.path.join(LOG, "activity.jsonl"), "a") as fh:
                for item in items:
                    fh.write(json.dumps(item) + "\n")
            new = page.get("cursor")
            cursor = int(new) if new is not None else cursor + len(items)
            open(os.path.join(LOG, "cursor-%s" % tid), "w").write(str(cursor))
        try:
            task = api("GET", "/api/tasks/%s" % tid)
            with open(os.path.join(LOG, "task-status.jsonl"), "a") as fh:
                fh.write(json.dumps({"t": time.time(), "status": task.get("status"), "tokens": task.get("tokens"),
                                     "goals_met": task.get("goals_met"), "findings": task.get("findings"),
                                     "in_flight": task.get("in_flight")}) + "\n")
        except BaseException:  # noqa: BLE001
            pass
        time.sleep(1.5 if items else 3)


def cmd_export(target):
    os.makedirs(target, exist_ok=True)
    tid, eid = task_ids()

    def save(name, method, path):
        try:
            open(os.path.join(target, name), "wb").write(api(method, path, raw=True, timeout=300))
        except Exception as error:  # noqa: BLE001
            open(os.path.join(target, name + ".error"), "w").write(repr(error))

    if tid:
        save("task.json", "GET", "/api/tasks/%s" % tid)
        save("report.md", "GET", "/api/report?task=%s" % tid)
        save("findings.json", "GET", "/api/exploration/findings?task=%s" % tid)
        save("egress.json", "GET", "/api/tasks/%s/egress" % tid)
        save("tokens.json", "GET", "/api/exploration/tokens?task=%s" % tid)
        save("activity-all.json", "GET", "/api/exploration/activity?task=%s&since=0&limit=100000" % tid)
        for page in range(0, 40):
            data = api("GET", "/api/commands?task=%s&page=%d&size=200" % (eid or tid, page), raw=True, timeout=300)
            open(os.path.join(target, "commands-%02d.json" % page), "wb").write(data)
            try:
                parsed = json.loads(data)
                rows = parsed.get("items") if isinstance(parsed, dict) else parsed
                if not rows or len(rows) < 200:
                    break
            except ValueError:
                break
    save("findings-export.json", "GET", "/api/exploration/findings/export?scope=all&format=json")
    save("traffic.har", "GET", "/api/traffic/export/har?since=%s&until=%s" % (
        urllib.parse.quote(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400))),
        urllib.parse.quote(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600)))))
    save("llm-records.json", "GET", "/api/llm/records")
    save("token-usage.json", "GET", "/api/tokens/usage")
    save("intercept-history.json", "GET", "/api/intercept/history")
    save("audit.json", "GET", "/api/audit")
    save("logs-history.json", "GET", "/api/logs/history")
    for name in ("egress-audit", "transcripts", "tasks", "evidence"):
        src = os.path.join("/opt/artex/data", name)
        if os.path.isdir(src):
            subprocess.run(["tar", "-C", "/opt/artex/data", "-czf", os.path.join(target, "data-%s.tar.gz" % name), name], check=False)
    subprocess.run("cd /opt/artex && docker compose -f docker-compose.ghcr.yml logs --no-color > %s 2>&1" % os.path.join(target, "compose.log"), shell=True, check=False)
    if os.path.isdir(LOG):
        shutil.copytree(LOG, os.path.join(target, "poll"), dirs_exist_ok=True)
    print("exported to %s: %s" % (target, " ".join(sorted(os.listdir(target)))))


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    command, args = sys.argv[1], sys.argv[2:]
    {"profile": cmd_profile, "task": cmd_task, "pause": cmd_pause, "status": cmd_status, "poll": cmd_poll,
     "export": cmd_export}[command](*args)


if __name__ == "__main__":
    main()
