#!/var/ossec/framework/python/bin/python3
"""Send sample events through the manager's LIVE analysis queue. Runs INSIDE the manager container.

  inject_events.py <samples-dir> --windows [--only <substring>] [--verbose]
      Windows event channel cases ("win" in the case options). wazuh-logtest cannot decode event channel
      input, so each case is rendered as the XML an agent would forward, pushed into the analysis queue and
      the rule that fired is read back from archives.json. This exercises the real windows_eventchannel
      decoder, including its field naming.

  inject_events.py <samples-dir> --replay [--marker <text>]
      Every case of every file, once, attributed to the hosts of a range. Used to prove the whole pipeline
      (analysisd -> archives.json/alerts.json -> Filebeat -> indexer) and to put data behind the dashboards.
      Prints the number of events sent.

  inject_events.py --raw <location> [--agent <host>]
      Lines from stdin as they are.

A Windows case line is a JSON object:
  {"channel": "Security", "provider": "Microsoft-Windows-Security-Auditing", "id": 4769,
   "data": {"ServiceName": "svc_sql", ...},            named <Data> elements of <EventData>
   "userdata": {"LogFileCleared": {"SubjectUserName": "x"}},   instead of data, for <UserData> events
   "level": 0, "keywords": "0x8020000000000000", "computer": "dc01.corp.battleworld.lan", "message": "..."}
"""
import json
import os
import socket
import sys
import time
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bwsamples import AGENTS, load_dir  # noqa: E402

def quoteattr(value):
    """Windows renders event XML with single-quoted attributes, and analysisd only reads that form."""
    return "'%s'" % escape(str(value), {"'": "&apos;"})


QUEUE = "/var/ossec/queue/sockets/queue"
ARCHIVES = "/var/ossec/logs/archives/archives.json"
RECORD_BASE = int(time.time()) % 100000 * 10000  # unique enough to find our events again


def queue_socket():
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    sock.connect(QUEUE)
    return sock


def source(agent, location):
    """Location prefix exactly as wazuh-remoted writes it for an agent event."""
    if agent in AGENTS:
        agent_id, address = AGENTS[agent]
        return "[%s] (%s) %s->%s" % (agent_id, agent, address, location)
    return location


def windows_event(spec, record_id, default_computer):
    channel = spec.get("channel", "Security")
    provider = spec.get("provider", "Microsoft-Windows-Security-Auditing")
    level = spec.get("level", 0 if channel == "Security" else 4)
    keywords = spec.get("keywords", "0x8020000000000000" if channel == "Security" else "0x8000000000000000")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".%07dZ" % (int(time.time() * 1e7) % 10000000)
    parts = ["<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>",
             "<Provider Name=%s Guid='{54849625-5478-4994-A5BA-3E3B0328C30D}'/>" % quoteattr(provider),
             "<EventID>%s</EventID><Version>%s</Version><Level>%s</Level><Task>%s</Task><Opcode>%s</Opcode>"
             % (spec["id"], spec.get("version", 0), level, spec.get("task", 0), spec.get("opcode", 0)),
             "<Keywords>%s</Keywords><TimeCreated SystemTime='%s'/><EventRecordID>%d</EventRecordID>" % (keywords, stamp, record_id),
             "<Correlation/><Execution ProcessID='624' ThreadID='4016'/><Channel>%s</Channel>" % escape(channel),
             "<Computer>%s</Computer><Security/></System>" % escape(spec.get("computer", default_computer))]
    if "userdata" in spec:
        parts.append("<UserData>")
        for root, fields in spec["userdata"].items():
            parts.append("<%s xmlns='Event_NS'>" % root)
            for key, value in fields.items():
                parts.append("<%s>%s</%s>" % (key, escape(str(value)), key))
            parts.append("</%s>" % root)
        parts.append("</UserData>")
    else:
        parts.append("<EventData>")
        for key, value in spec.get("data", {}).items():
            parts.append("<Data Name=%s>%s</Data>" % (quoteattr(key), escape(str(value))))
        for value in spec.get("datalist", []):
            parts.append("<Data>%s</Data>" % escape(str(value)))
        parts.append("</EventData>")
    parts.append("</Event>")
    return json.dumps({"Message": spec.get("message", "Event %s" % spec["id"]), "Event": "".join(parts)})


def read_archives(offset):
    events = []
    try:
        with open(ARCHIVES, "rb") as fh:
            fh.seek(offset)
            for raw in fh:
                try:
                    events.append(json.loads(raw.decode("utf-8", "replace")))
                except ValueError:
                    continue
    except OSError:
        pass
    return events


def archives_size():
    try:
        return os.path.getsize(ARCHIVES)
    except OSError:
        return 0


def run_windows(directory, only, verbose):
    cases = [c for c in load_dir(directory, only) if "win" in c["opts"]]
    sock = queue_socket()
    offset = archives_size()
    counter = 0
    for case in cases:
        agent = case["opts"].get("agent", "ws01")
        computer = "%s.corp.battleworld.lan" % agent
        case["records"] = []
        repeat = int(case["opts"].get("repeat", "1"))
        for n in range(1, repeat + 1):
            for line in case["lines"]:
                counter += 1
                record = RECORD_BASE + counter
                spec = json.loads(line.replace("%N%", str(n)))
                payload = windows_event(spec, record, computer)
                sock.send(("f:%s:%s" % (source(agent, "EventChannel"), payload)).encode())
                case["records"].append(str(record))
                # keep the order of the events of one case: the decoder is multi-threaded
                time.sleep(0.03 if (repeat > 1 or len(case["lines"]) > 1) else 0.005)
    last = str(RECORD_BASE + counter)
    seen = {}
    deadline = time.time() + 90
    while time.time() < deadline:
        for event in read_archives(offset):
            record = str(event.get("data", {}).get("win", {}).get("system", {}).get("eventRecordID", ""))
            if record:
                seen[record] = event
        if last in seen and all(r in seen for c in cases for r in c["records"]):
            break
        time.sleep(1)
    failed = 0
    covered = set()
    for case in cases:
        expected = case["opts"].get("rule", "")
        if expected == "none":  # the event must not raise an alert
            expected = ""
        fired = [str(seen.get(r, {}).get("rule", {}).get("id", "")) for r in case["records"]]
        missing = [r for r in case["records"] if r not in seen]
        ok = bool(fired) and (fired[-1] == expected or (len(fired) > 1 and expected in fired))
        if ok and "level" in case["opts"]:
            levels = [str(seen[r].get("rule", {}).get("level", "")) for r in case["records"]
                      if r in seen and str(seen[r].get("rule", {}).get("id", "")) == expected]
            ok = case["opts"]["level"] in levels
        if ok:
            covered.add(expected)
            if verbose:
                event = seen[case["records"][-1]]
                print("ok   %s:%d %s -> %s %s" % (case["file"], case["line"], case["name"], expected,
                                                  event.get("rule", {}).get("description", "")))
        else:
            failed += 1
            print("FAIL %s:%d %s: fired %s, expected %s%s" % (case["file"], case["line"], case["name"],
                                                             sorted(set(fired)) or "nothing", expected,
                                                             " (%d events never seen in archives)" % len(missing) if missing else ""))
            event = seen.get(case["records"][-1])
            if event:
                print("     decoded: %s" % json.dumps(event.get("data", {}).get("win", {}))[:1800])
    print("live queue: %d windows cases, %d failed" % (len(cases), failed))
    print("RULES-COVERED " + " ".join(sorted(covered)))
    return 1 if failed else 0


def run_replay(directory, marker):
    sock = queue_socket()
    counter = 0
    sent = 0
    for case in load_dir(directory):
        opts = case["opts"]
        repeat = int(opts.get("repeat", "1"))
        for n in range(1, repeat + 1):
            for line in case["lines"]:
                line = line.replace("%N%", str(n))
                if "win" in opts:
                    agent = opts.get("agent", "ws01")
                    counter += 1
                    payload = windows_event(json.loads(line), RECORD_BASE + 500000 + counter, "%s.corp.battleworld.lan" % agent)
                    message = "f:%s:%s" % (source(agent, "EventChannel"), payload)
                else:
                    message = "1:%s:%s" % (source(opts.get("agent", ""), opts.get("location", "stdin")), line)
                try:
                    sock.send(message.encode())
                    sent += 1
                except OSError:
                    time.sleep(0.5)
                    sock.send(message.encode())
                    sent += 1
                time.sleep(0.004)
    if marker:
        sock.send(("1:%s:%s" % (source("siem01", "/var/log/battleworld-test.log"), marker)).encode())
        sent += 1
    print("REPLAYED %d" % sent)
    return 0


def run_raw(location, agent):
    sock = queue_socket()
    for line in sys.stdin:
        line = line.rstrip("\n")
        if line:
            sock.send(("1:%s:%s" % (source(agent, location), line)).encode())
    return 0


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    if args[0] == "--raw":
        return run_raw(args[1], args[args.index("--agent") + 1] if "--agent" in args else "")
    only = args[args.index("--only") + 1] if "--only" in args else ""
    if "--windows" in args:
        return run_windows(args[0], only, "--verbose" in args)
    if "--replay" in args:
        return run_replay(args[0], args[args.index("--marker") + 1] if "--marker" in args else "")
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
