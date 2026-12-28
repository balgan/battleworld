#!/var/ossec/framework/python/bin/python3
"""Run the Battleworld rule samples through wazuh-logtest. Runs INSIDE the manager container.

  logtest_runner.py <samples-dir> [--only <substring>] [--verbose]
  logtest_runner.py --probe <location>        read log lines from stdin and print what the engine makes of them

Sample files (*.samples) hold test cases (format: see bwsamples.py):

  @@ <case name> | rule=<id>|none [level=<n>] [location=<path>] [repeat=<n>] [decoder=<name>]
  <log line>
  <log line>

Every case runs in its own logtest session, so frequency rules see only the lines of their own case. All lines
of a case are sent in order; with repeat=<n> the whole block is sent n times and the text %N% in a line is
replaced by the running number (1..n), which is how "many different users from one address" is written down.
The expectation is checked against the LAST line sent. Windows event samples (@@ ... | win ...) are skipped
here: wazuh-logtest has no event channel decoder, those go through the live analysis queue (inject_events.py).
"""
import json
import os
import sys

sys.path.insert(0, "/var/ossec/framework/scripts")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wazuh_logtest import WazuhLogtest  # noqa: E402  (the client class of the wazuh-logtest tool itself)
from bwsamples import load_dir  # noqa: E402


def run_case(case, verbose=False):
    opts = case["opts"]
    client = WazuhLogtest(location=opts.get("location", "stdin"))
    token = None
    output = {}
    repeat = int(opts.get("repeat", "1"))
    try:
        for n in range(1, repeat + 1):
            for line in case["lines"]:
                reply = client.process_log(line.replace("%N%", str(n)), token)
                token = reply.get("token", token)
                output = reply.get("output", {})
    finally:
        if token:
            try:
                client.remove_session(token)
            except Exception:  # noqa: BLE001
                pass
    rule = output.get("rule", {})
    got = {"rule": str(rule.get("id", "")), "level": str(rule.get("level", "")),
           "decoder": output.get("decoder", {}).get("name", ""), "description": rule.get("description", "")}
    problems = []
    expected = opts.get("rule", "")
    if expected == "none":
        if rule.get("level", 0):
            problems.append("rule %s (level %s), expected no alert" % (got["rule"], got["level"]))
    elif got["rule"] != expected:
        problems.append("rule %s, expected %s" % (got["rule"] or "none", expected))
    if "level" in opts and got["level"] != opts["level"]:
        problems.append("level %s, expected %s" % (got["level"], opts["level"]))
    if "decoder" in opts and got["decoder"] != opts["decoder"]:
        problems.append("decoder %s, expected %s" % (got["decoder"], opts["decoder"]))
    if verbose or problems:
        got["data"] = output.get("data", {})
    return got, problems


def probe(location):
    client = WazuhLogtest(location=location)
    token = None
    for line in sys.stdin:
        line = line.rstrip("\n")
        if not line:
            continue
        reply = client.process_log(line, token)
        token = reply.get("token", token)
        out = reply.get("output", {})
        print(json.dumps({"predecoder": out.get("predecoder"), "decoder": out.get("decoder"), "data": out.get("data"),
                          "rule": {k: out.get("rule", {}).get(k) for k in ("id", "level", "description", "firedtimes", "mitre")}},
                         indent=1))
    if token:
        client.remove_session(token)


def main():
    args = sys.argv[1:]
    if args and args[0] == "--probe":
        probe(args[1] if len(args) > 1 else "stdin")
        return 0
    if not args:
        print(__doc__)
        return 2
    directory = args[0]
    only = args[args.index("--only") + 1] if "--only" in args else ""
    verbose = "--verbose" in args
    total = failed = skipped = 0
    covered = set()
    for case in load_dir(directory, only):
        if "win" in case["opts"]:
            skipped += 1
            continue
        total += 1
        got, problems = run_case(case, verbose)
        if problems:
            failed += 1
            print("FAIL %s:%d %s: %s" % (case["file"], case["line"], case["name"], "; ".join(problems)))
            print("     got: %s" % json.dumps(got)[:1500])
        else:
            covered.add(got["rule"])
            if verbose:
                print("ok   %s:%d %s -> %s (level %s) %s" % (case["file"], case["line"], case["name"], got["rule"],
                                                             got["level"], got["description"]))
    print("logtest: %d cases, %d failed, %d windows cases left to the live queue" % (total, failed, skipped))
    print("RULES-COVERED " + " ".join(sorted(covered)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
