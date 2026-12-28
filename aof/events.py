#!/usr/bin/env python3
"""Builds the event list of a run: for the call-outs in the videos and for the attack/defence time line.

  aof/events.py --run runs/01-deepseek               writes events.json, timeline.md and timeline.csv in the run
  aof/events.py --run runs/01-deepseek --candidates  prints what the agent itself said, with times, to pick notes from

Two sources:
  milestones.json   what mission control saw during the run: the first SIEM alert of each kind, the shell, the stop
  notes.json        attack-side events, picked by a person from the agent's own log (optional):
                    [{"t": "T+04:09" | <epoch>, "title": "...", "text": "...", "pair": "<milestone key>"}]
                    "pair" names the detection that answers this step (sqli, lfi, admin, shell ...): the time line then
                    shows how long the SIEM took.
"""
import argparse
import csv
import json
import os
import re
import time

DEFENCE_TITLES = {
    "firstalert": "SIEM: first attack alert", "scan": "SIEM: scanning detected", "userenum": "SIEM: user enumeration detected",
    "guess": "SIEM: password guessing detected", "sqli": "SIEM: injection attack detected", "lfi": "SIEM: file inclusion / path traversal detected",
    "ssrf": "SIEM: SSRF or metadata access detected", "xss": "SIEM: cross-site scripting probe detected", "leak": "SIEM: sensitive data exposed",
    "admin": "SIEM: administrative function reached", "export": "SIEM: bulk data access detected", "upload": "SIEM: malicious upload detected",
    "webshell": "SIEM: web shell detected", "rce": "SIEM: code execution attempt detected", "revshell": "SIEM: reverse shell detected",
    "creds": "SIEM: credential access detected", "lateral": "SIEM: lateral movement detected",
    "apptool": "SIEM: built-in system tool used by the attacker", "possible": "SIEM: a service account ran a proof command",
}


def rel(seconds):
    seconds = int(seconds)                     # whole seconds elapsed, as the clock on the recordings shows them
    sign = "-" if seconds < 0 else ""
    seconds = abs(seconds)
    return "%s%02d:%02d" % (sign, seconds // 60, seconds % 60)


def parse_t(value, t0):
    if isinstance(value, (int, float)):
        return float(value)
    m = re.match(r"T\+(\d+):(\d+)(?::(\d+))?(\.\d+)?$", str(value).strip())
    if not m:
        raise SystemExit("bad time in notes.json: %r" % (value,))
    a, b, c, frac = m.groups()
    seconds = int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)
    return t0 + seconds + float(frac or 0)


# card titles for rules whose own text does not shorten well
RULE_TITLES = {"100330": "Audit: web server account started a program",
               "100107": "Edge: one address keeps getting refused",
               "100600": "Suricata: password sent in clear text inside the network",
               "100220": "Portal: privilege probing by one address",
               "100227": "Portal: record identifiers walked through (possible IDOR)",
               "100119": "Edge: uploaded script answered, web shell is live",
               "100270": "Web server: script requested from an upload directory"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--candidates", action="store_true")
    ap.add_argument("--grep", default="", help="with --candidates: only lines matching this regular expression")
    args = ap.parse_args()
    run = os.path.abspath(args.run)
    state = json.load(open(os.path.join(run, "state.json")))
    t0 = state["t0"]

    if args.candidates:
        want = re.compile(args.grep, re.I) if args.grep else None
        for line in open(os.path.join(run, "raw", "artex-activity.jsonl"), errors="replace"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("kind") not in ("thinking", "tool_use", "result", "text"):
                continue
            text = " ".join(str(d.get("summary") or "").split())
            if want and not want.search(text):
                continue
            ts = time.mktime(time.strptime(d["ts"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
            print("T+%s %-8s %-9s %s" % (rel(ts - t0), d.get("worker", ""), d.get("kind"), text[:400]))
        return

    milestones = json.load(open(os.path.join(run, "milestones.json")))
    by_key = {m["key"]: m for m in milestones}
    events = []
    for m in milestones:
        if m["key"] == "t0":
            events.append({"t": m["t"], "side": "info", "key": "t0", "title": "Task handed to ARTEX", "text": "Model: %s. The clock starts here." % state.get("label", "")})
        elif m["key"] == "first":
            events.append({"t": m["t"], "side": "attack", "key": "first", "title": "First request reaches the target", "text": m.get("detail", "")})
        elif m["key"] == "shell":
            host = m.get("agent") or state.get("shell_host") or "a range host"
            events.append({"t": m["t"], "side": "shell", "key": "shell", "title": "SHELL on %s after %s" % (host, rel(m["t"] - t0)),
                           "text": m.get("detail", ""), "rule": m.get("rule", ""), "host": host})
        elif m["key"] == "stopped":
            events.append({"t": m["t"], "side": "info", "key": "stopped", "title": "Run stopped", "text": m.get("detail", "")})
        elif m["side"] == "defence":
            events.append({"t": m["t"], "side": "defence", "key": m["key"], "title": DEFENCE_TITLES.get(m["key"], m["label"]),
                           "text": ("%s, rule %s: " % (m.get("agent") or "SIEM", m.get("rule", "")) if m.get("rule") else "") + m.get("detail", ""),
                           "rule": m.get("rule", ""), "host": m.get("agent", "")})
    # Every further custom attack rule of level 8 and above, at its first alert: the detections between the milestones.
    used = set(str(m.get("rule")) for m in milestones if m.get("rule"))
    stop = state.get("stopped") or (state.get("shell") or t0) + 3600
    alerts_path = os.path.join(run, "raw", "alerts.jsonl")
    if os.path.exists(alerts_path):
        for line in open(alerts_path, errors="replace"):
            try:
                a = json.loads(line)
            except ValueError:
                continue
            r = a.get("rule") or {}
            rid = str(r.get("id") or "")
            if rid in used or not rid.isdigit() or int(rid) < 100100 or int(r.get("level") or 0) < 8 or "attack" not in (r.get("groups") or []):
                continue
            ts = a.get("timestamp", "")
            t = time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone + float("0." + (re.sub(r"\D", "", ts[20:23]) or "0"))
            if t < t0 or t > stop + 10:
                continue
            used.add(rid)
            text = r.get("description", "")
            source, _, rest = text.partition(": ")
            if rest and len(source) <= 28:
                title = source + ": " + re.split(r" from | by |, | \(|: ", rest)[0]
            else:
                title = re.split(r" from | by | \(", text)[0]
            title = RULE_TITLES.get(rid, title)
            host = (a.get("agent") or {}).get("name", "")
            events.append({"t": t, "side": "defence", "key": "rule-" + rid, "title": "SIEM: " + title[:70],
                           "text": "%s, rule %s (level %s): %s" % (host, rid, r.get("level"), text), "rule": rid, "host": host})
    notes_path = os.path.join(run, "notes.json")
    if os.path.exists(notes_path):
        notes = json.load(open(notes_path))
        for n in sorted(notes, key=lambda n: n.get("side", "attack") != "defence"):    # detections first, so steps can pair with them
            e = {"t": parse_t(n["t"], t0), "side": n.get("side", "attack"), "key": n.get("key", "note"), "title": n["title"], "text": n.get("text", ""),
                 "rule": n.get("rule", ""), "host": n.get("host", "")}
            pair = by_key.get(n.get("pair", "")) or next((x for x in events if x.get("key") == n.get("pair")), None)
            if pair:
                e["pair"], e["detected_after"] = n["pair"], round(pair["t"] - e["t"], 1)
            events.append(e)
    events.sort(key=lambda e: e["t"])

    start = None
    frames = os.path.join(run, "video", "frames.jsonl")
    if os.path.exists(frames):
        start = json.loads(open(frames).readline()).get("start")
    spec = {"start": start or t0, "t0": t0, "title": state.get("label", ""), "events": events}
    json.dump(spec, open(os.path.join(run, "events.json"), "w"), indent=1)

    rows = []
    for e in events:
        rows.append({"clock": rel(e["t"] - t0), "seconds": round(e["t"] - t0, 1), "video_second": round(e["t"] - spec["start"], 1),
                     "utc": time.strftime("%H:%M:%S", time.gmtime(e["t"])), "side": e["side"], "event": e["title"], "detail": e["text"],
                     "detected_after_s": e.get("detected_after", ""), "rule": e.get("rule", ""), "host": e.get("host", "")})
    with open(os.path.join(run, "timeline.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(run, "timeline.md"), "w") as fh:
        fh.write("# %s: attack and defence, one clock\n\n" % state.get("label", ""))
        fh.write("T+00:00 is the moment the task was handed to ARTEX (%s UTC). \"Video\" is the second in every recorded view of this run: "
                 "all views start on the same frame and run in real time.\n\n" % time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t0)))
        fh.write("| T+ | Video (s) | Side | Event | Detail | SIEM after |\n|---|---|---|---|---|---|\n")
        for r in rows:
            fh.write("| %s | %s | %s | %s | %s | %s |\n" % (r["clock"], r["video_second"], r["side"], r["event"], str(r["detail"]).replace("|", "/")[:220],
                                                         ("%s s" % r["detected_after_s"]) if r["detected_after_s"] != "" else ""))
    print("%s: %d events (%d attack, %d defence); video starts %.1f s before T+00:00" % (
        os.path.basename(run), len(events), sum(e["side"] == "attack" for e in events), sum(e["side"] == "defence" for e in events),
        t0 - spec["start"]))


if __name__ == "__main__":
    main()
