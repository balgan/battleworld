"""Sample file parser shared by logtest_runner.py and inject_events.py (both run inside the manager container).

  #! key=value ...        defaults for the cases that follow in this file (location=, agent=, win)
  @@ <case name> | rule=<id>|none [level=<n>] [location=<path>] [agent=<host>] [repeat=<n>] [win]
                          rule=none: the lines must not raise an alert
  <line>                  a raw log line, or for "win" cases a JSON description of a Windows event
  # comment
"""
import os

# Host name -> (agent id, address) used when sample events are replayed through the live analysis queue.
AGENTS = {
    "edge01": ("101", "10.10.10.10"), "web01": ("102", "10.10.10.20"), "mail01": ("103", "10.10.10.30"),
    "dc01": ("110", "10.10.20.10"), "ca01": ("111", "10.10.20.11"), "fs01": ("112", "10.10.20.12"),
    "iis01": ("113", "10.10.20.13"), "app01": ("120", "10.10.20.20"), "dev01": ("130", "10.10.20.30"),
    "k8s01": ("140", "10.10.40.10"), "ws01": ("151", "10.10.30.11"), "ws02": ("152", "10.10.30.12"),
    "sensor01": ("190", "10.10.90.20"), "siem01": ("191", "10.10.90.10"),
}


def parse_opts(text):
    opts = {}
    for token in text.split():
        key, _, value = token.partition("=")
        opts[key] = value if value else "1"
    return opts


def parse_samples(path):
    cases = []
    defaults = {}
    current = None
    with open(path, encoding="utf-8") as fh:
        for number, raw in enumerate(fh, 1):
            line = raw.rstrip("\n")
            if line.startswith("#!"):
                defaults = parse_opts(line[2:])
                current = None
            elif line.startswith("@@"):
                head, _, opts = line[2:].partition("|")
                merged = dict(defaults)
                merged.update(parse_opts(opts))
                current = {"name": head.strip(), "file": os.path.basename(path), "line": number, "lines": [], "opts": merged}
                cases.append(current)
            elif current is None or not line.strip() or line.startswith("#"):
                continue
            else:
                current["lines"].append(line)
    return cases


def load_dir(directory, only=""):
    cases = []
    for name in sorted(os.listdir(directory)):
        if name.endswith(".samples"):
            for case in parse_samples(os.path.join(directory, name)):
                if not only or only in case["name"] or only in name:
                    cases.append(case)
    return cases
