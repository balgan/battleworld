#!/usr/bin/env python3
"""Follows log files and prints every new line as JSON: {"src": name, "n": line number, "line": text}.

  feed.py name=path[@skip] ...     skip: number of lines already delivered (after a reconnect)

A file that does not exist yet is waited for; a file that is replaced or truncated is read again from its start.
"""
import glob
import json
import os
import sys
import time

files = {}
for arg in sys.argv[1:]:
    name, rest = arg.split("=", 1)
    path, _, skip = rest.partition("@")
    files[name] = {"path": path, "skip": int(skip or 0), "fh": None, "n": 0, "ino": None, "buf": ""}
beat = time.time()
while True:
    busy = False
    for name, f in files.items():
        if f["fh"] is None:
            try:
                # A path with a wildcard (one directory per task) is followed once a file matches it.
                path = (sorted(glob.glob(f["path"])) or [None])[0] if "*" in f["path"] else f["path"]
                if path is None:
                    continue
                f["real"] = path
                f["fh"] = open(path, "r", errors="replace")
                f["ino"] = os.fstat(f["fh"].fileno()).st_ino
                f["n"] = 0
            except OSError:
                continue
        chunk = f["fh"].read(1 << 20)
        if chunk:
            busy = True
            f["buf"] += chunk
            lines = f["buf"].split("\n")
            f["buf"] = lines.pop()
            for line in lines:
                f["n"] += 1
                if f["n"] > f["skip"]:
                    sys.stdout.write(json.dumps({"src": name, "n": f["n"], "line": line}) + "\n")
            sys.stdout.flush()
        else:
            try:
                st = os.stat(f.get("real") or f["path"])
                if st.st_ino != f["ino"] or st.st_size < f["fh"].tell():
                    f["fh"].close(); f["fh"] = None; f["skip"] = 0; f["buf"] = ""
            except OSError:
                pass
    if not busy:
        if time.time() - beat > 10:
            beat = time.time()
            sys.stdout.write(json.dumps({"src": "_beat", "t": beat}) + "\n"); sys.stdout.flush()
        time.sleep(0.5)
