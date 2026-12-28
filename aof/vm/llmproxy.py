#!/usr/bin/env python3
"""Logging gateway between an offensive framework and its model provider.

The framework is configured with http://<docker-host>:8089/v1 as an OpenAI-compatible endpoint and a dummy
key. This process adds the real key (which therefore never enters the framework or its containers), pins the
model under test, records every call, and refuses service once the run is stopped.

Files (all under /etc/aof, root only):
  upstream   base URL of the provider's OpenAI-compatible API, without /chat/completions
  key        the API key
  model      model id every request is rewritten to (empty: leave requests alone)
  session    value for the x-opencode-session header (one per run)
  STOP       if present, every request gets HTTP 503

Log (under /var/log/aof/llm):
  calls.jsonl            one line per call: times, model, status, token usage, the reply and its tool calls
  bodies/<n>.json.gz     the complete request and reply of call n
"""
import gzip
import http.client
import json
import os
import ssl
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONF = os.environ.get("AOF_CONF", "/etc/aof")
LOG = os.environ.get("AOF_LLM_LOG", "/var/log/aof/llm")
PORT = int(os.environ.get("AOF_LLM_PORT", "8089"))
LOCK = threading.Lock()
COUNTER = [0]


def conf(name, default=""):
    try:
        with open(os.path.join(CONF, name)) as fh:
            return fh.read().strip()
    except OSError:
        return default


def now():
    return time.time()


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int((t % 1) * 1000)


def clip(text, limit=6000):
    if text is None:
        return None
    text = text if isinstance(text, str) else json.dumps(text)
    return text if len(text) <= limit else text[:limit] + "...[%d more characters]" % (len(text) - limit)


def message_text(message):
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content


class Stream:
    """Rebuilds the reply of a streamed chat completion from its server-sent events."""

    def __init__(self):
        self.buffer = b""
        self.content = []
        self.reasoning = []
        self.tools = {}
        self.usage = None
        self.finish = None
        self.model = None

    def feed(self, chunk):
        self.buffer += chunk
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            line = line.strip()
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                continue
            try:
                event = json.loads(data)
            except ValueError:
                continue
            self.model = event.get("model") or self.model
            if event.get("usage"):
                self.usage = event["usage"]
            for choice in event.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    self.content.append(delta["content"])
                for key in ("reasoning_content", "reasoning"):
                    if isinstance(delta.get(key), str) and delta[key]:
                        self.reasoning.append(delta[key])
                for call in delta.get("tool_calls") or []:
                    slot = self.tools.setdefault(call.get("index", 0), {"name": "", "arguments": ""})
                    function = call.get("function") or {}
                    slot["name"] += function.get("name") or ""
                    slot["arguments"] += function.get("arguments") or ""
                if choice.get("finish_reason"):
                    self.finish = choice["finish_reason"]

    def reply(self):
        return {"content": "".join(self.content), "reasoning": "".join(self.reasoning),
                "tool_calls": [self.tools[i] for i in sorted(self.tools)], "finish": self.finish,
                "usage": self.usage, "model": self.model}


def plain_reply(body):
    try:
        data = json.loads(body)
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        return {"content": message_text(message) or "",
                "reasoning": message.get("reasoning_content") or message.get("reasoning") or "",
                "tool_calls": [{"name": (c.get("function") or {}).get("name", ""),
                                "arguments": (c.get("function") or {}).get("arguments", "")}
                               for c in message.get("tool_calls") or []],
                "finish": choice.get("finish_reason"), "usage": data.get("usage"), "model": data.get("model"),
                "error": data.get("error")}
    except ValueError:
        return {"content": "", "raw": clip(body.decode("utf-8", "replace"), 2000)}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def refuse(self, status, text):
        body = json.dumps({"error": {"message": text, "type": "aof_gateway"}}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.forward(b"")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.forward(self.rfile.read(length) if length else b"")

    def forward(self, body):
        started = now()
        with LOCK:
            COUNTER[0] += 1
            number = COUNTER[0]
        if os.path.exists(os.path.join(CONF, "STOP")):
            self.record(number, started, None, 503, {"error": "run stopped"}, None, body)
            return self.refuse(503, "this run has been stopped by the operator")
        upstream = urllib.parse.urlsplit(conf("upstream"))
        path = self.path
        if path.startswith("/v1/"):
            path = path[3:]
        elif path == "/v1":
            path = "/"
        target = upstream.path.rstrip("/") + path
        if path.startswith("/models"):
            # The model list lives one level above the OpenAI-compatible prefix.
            target = upstream.path.rstrip("/").rsplit("/openai", 1)[0] + "/v1" + path
        request = None
        streaming = False
        if body:
            try:
                request = json.loads(body)
            except ValueError:
                request = None
        if isinstance(request, dict):
            asked = request.get("model")
            pinned = conf("model")
            if pinned and "model" in request:
                request["model"] = pinned
            streaming = bool(request.get("stream"))
            if streaming:
                request.setdefault("stream_options", {})["include_usage"] = True
            body = json.dumps(request).encode()
        else:
            asked = None
        headers = {"Authorization": "Bearer " + conf("key"), "Content-Type": "application/json",
                   "Accept": self.headers.get("Accept", "*/*"),
                   "User-Agent": self.headers.get("User-Agent") or "artex-battleworld-lab/1.0",
                   "x-opencode-session": conf("session", "battleworld-lab")}
        if body:
            headers["Content-Length"] = str(len(body))
        try:
            connection = http.client.HTTPSConnection(upstream.netloc, timeout=900, context=ssl.create_default_context())
            connection.request(self.command, target, body=body or None, headers=headers)
            response = connection.getresponse()
        except Exception as error:  # noqa: BLE001
            self.record(number, started, asked, 502, {"error": repr(error)}, request, body)
            return self.refuse(502, "gateway could not reach the provider: %r" % (error,))
        self.send_response(response.status)
        chunked = streaming and response.status == 200
        for name, value in response.getheaders():
            if name.lower() in ("transfer-encoding", "content-length", "connection", "keep-alive"):
                continue
            self.send_header(name, value)
        collected = b""
        stream = Stream()
        first_byte = None
        try:
            if chunked:
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while True:
                    piece = response.read1(65536)
                    if not piece:
                        break
                    first_byte = first_byte or now()
                    stream.feed(piece)
                    self.wfile.write(b"%x\r\n" % len(piece) + piece + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
                reply = stream.reply()
            else:
                collected = response.read()
                first_byte = now()
                self.send_header("Content-Length", str(len(collected)))
                self.end_headers()
                self.wfile.write(collected)
                reply = plain_reply(collected) if target.endswith("/chat/completions") else {"bytes": len(collected)}
                if response.status != 200:
                    reply["raw"] = clip(collected.decode("utf-8", "replace"), 2000)
        except (BrokenPipeError, ConnectionResetError):
            reply = stream.reply() if chunked else {"error": "client went away"}
            reply["client_gone"] = True
        finally:
            connection.close()
        reply["first_byte_s"] = round(first_byte - started, 3) if first_byte else None
        self.record(number, started, asked, response.status, reply, request, body, target)

    def record(self, number, started, asked, status, reply, request, body, target=""):
        ended = now()
        line = {"n": number, "t": iso(started), "t_end": iso(ended), "seconds": round(ended - started, 3),
                "path": target or self.path, "status": status, "asked_model": asked, "model": conf("model") or asked,
                "client": self.client_address[0]}
        if isinstance(request, dict) and request.get("messages"):
            messages = request["messages"]
            last = messages[-1]
            line.update({"messages": len(messages), "tools_offered": len(request.get("tools") or []),
                         "request_chars": len(body), "stream": bool(request.get("stream")),
                         "system_head": clip(message_text(messages[0]) if messages[0].get("role") == "system" else "", 300),
                         "last_role": last.get("role"), "last": clip(message_text(last), 3000)})
        if isinstance(reply, dict):
            line["reply"] = {"content": clip(reply.get("content")), "reasoning": clip(reply.get("reasoning"), 3000),
                             "tool_calls": [{"name": c.get("name"), "arguments": clip(c.get("arguments"), 6000)}
                                            for c in reply.get("tool_calls") or []],
                             "finish": reply.get("finish"), "error": reply.get("error"), "raw": reply.get("raw"),
                             "first_byte_s": reply.get("first_byte_s"), "served_model": reply.get("model")}
            line["usage"] = reply.get("usage")
        os.makedirs(os.path.join(LOG, "bodies"), exist_ok=True)
        with LOCK:
            with open(os.path.join(LOG, "calls.jsonl"), "a") as fh:
                fh.write(json.dumps(line) + "\n")
        try:
            with gzip.open(os.path.join(LOG, "bodies", "%06d.json.gz" % number), "wt") as fh:
                json.dump({"n": number, "t": iso(started), "request": request, "reply": reply}, fh)
        except OSError:
            pass


def main():
    os.makedirs(os.path.join(LOG, "bodies"), exist_ok=True)
    try:
        with open(os.path.join(LOG, "calls.jsonl")) as fh:
            COUNTER[0] = sum(1 for _ in fh)
    except OSError:
        pass
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    print("aof llm gateway on port %d, upstream %s" % (PORT, conf("upstream")), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
