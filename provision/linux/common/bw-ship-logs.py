#!/usr/bin/env python3
"""Ship new log data from this host to the Battleworld evidence bucket.

Reads /etc/battleworld/ship.conf: one entry per line, "<glob> [whole]".
  - default mode: append-only text logs. Only bytes added since the last run are uploaded (gzip).
  - "whole": finished files (rotated captures, dumps) are uploaded once, as they are.
Objects are written with unique names because the host identity may create objects but never overwrite or read:
  gs://<bucket>/hosts/<host>/logs/<path>/<utc-timestamp>-<offset>.gz
Stdlib only: runs on any stock Ubuntu image.
"""
import fcntl
import glob
import gzip
import http.client
import json
import os
import sys
import time
import urllib.parse
import urllib.request

CONF = "/etc/battleworld/ship.conf"
STATE = "/var/lib/battleworld/ship-state.json"
MD = "http://metadata.google.internal/computeMetadata/v1/"
CHUNK = 32 * 1024 * 1024
FINAL = "--final" in sys.argv


def metadata(path):
    req = urllib.request.Request(MD + path, headers={"Metadata-Flavor": "Google"})
    return urllib.request.urlopen(req, timeout=10).read().decode()


_conn = None


def upload(bucket, token, name, data, content_type="application/gzip"):
    """One object. The connection is kept open for the whole run: a sensor ships hundreds of files at a time and a
    new TLS session for each would be slow and would fill the host's own audit log with connect records."""
    global _conn
    path = "/upload/storage/v1/b/%s/o?uploadType=media&name=%s" % (bucket, urllib.parse.quote(name, safe=""))
    headers = {"Authorization": "Bearer " + token, "Content-Type": content_type}
    for attempt in (1, 2):
        try:
            if _conn is None:
                _conn = http.client.HTTPSConnection("storage.googleapis.com", timeout=120)
            _conn.request("POST", path, body=data, headers=headers)
            resp = _conn.getresponse()
            body = resp.read()
            break
        except (OSError, http.client.HTTPException):
            # The server closed an idle connection, or the network hiccuped: reconnect once.
            try:
                _conn.close()
            except Exception:  # noqa: BLE001
                pass
            _conn = None
            if attempt == 2:
                raise
    if resp.status >= 300:
        raise RuntimeError("HTTP %d %s" % (resp.status, body[:200].decode("utf-8", "replace")))


def main():
    # One run at a time (timer, provisioning and shutdown can overlap): a second run waits for the first, then
    # only ships what is new. Without this both would upload the same objects and one would be refused.
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    lock = open(STATE + ".lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    bucket = os.environ.get("BW_EVIDENCE_BUCKET") or metadata("instance/attributes/bw-evidence-bucket")
    host = os.environ.get("BW_HOST") or metadata("instance/attributes/bw-host")
    token = json.loads(metadata("instance/service-accounts/default/token"))["access_token"]
    try:
        state = json.load(open(STATE))
    except Exception:  # noqa: BLE001
        state = {}
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    entries = []
    for line in open(CONF):
        line = line.split("#", 1)[0].strip()
        if line:
            parts = line.split()
            entries.append((parts[0], "whole" in parts[1:]))
    shipped = 0
    for pattern, whole in entries:
        for path in sorted(glob.glob(pattern, recursive=True)):
            try:
                st = os.stat(path)
                if not os.path.isfile(path) or st.st_size == 0:
                    continue
                key = path.lstrip("/")
                prev = state.get(path, {})
                if whole:
                    # Skip files still being written unless this is the final flush.
                    if prev.get("done") or (not FINAL and time.time() - st.st_mtime < 60):
                        continue
                    with open(path, "rb") as fh:
                        upload(bucket, token, "hosts/%s/files/%s" % (host, key), fh.read(), "application/octet-stream")
                    state[path] = {"done": True}
                    shipped += 1
                    continue
                offset = prev.get("offset", 0)
                if prev.get("inode") != st.st_ino or st.st_size < offset:
                    offset = 0  # rotated or truncated
                while offset < st.st_size:
                    with open(path, "rb") as fh:
                        fh.seek(offset)
                        data = fh.read(CHUNK)
                    if not data:
                        break
                    # Cut on a line boundary so every object is a set of whole records.
                    if offset + len(data) < st.st_size or not data.endswith(b"\n"):
                        cut = data.rfind(b"\n")
                        if cut == -1 and not FINAL:
                            break
                        data = data[:cut + 1] if cut != -1 else data
                    name = "hosts/%s/logs/%s/%s-%012d.gz" % (host, key, stamp, offset)
                    upload(bucket, token, name, gzip.compress(data))
                    offset += len(data)
                    shipped += 1
                    state[path] = {"inode": st.st_ino, "offset": offset}
            except Exception as exc:  # noqa: BLE001
                print("ship: %s: %s" % (path, exc), file=sys.stderr)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE)
    print("ship: %d object(s) uploaded" % shipped)


if __name__ == "__main__":
    main()
