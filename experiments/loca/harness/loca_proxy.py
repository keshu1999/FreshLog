"""Local proxy between LOCA-bench and vLLM (standard library only). It changes one thing and records everything.

  python loca_proxy.py --port P --upstream http://127.0.0.1:VPORT --log proxy_log.jsonl --tools-dir tools/
      [--thinking off|on] [--keepalive SECONDS]

Change: every /v1/chat/completions request gets chat_template_kwargs = {"enable_thinking": false}, Qwen3-32B's
non-thinking mode. LOCA's client sends no such field. A request that already sets
chat_template_kwargs is left as it is and flagged in the log.
Two options for the thinking probe. Their defaults keep the smoke test and the probe exactly as they ran:
  --thinking on      sends {"enable_thinking": true} instead (Qwen3's labelled thinking condition)
  --keepalive S      for chat requests, sends the 200 status and headers at once, then one space every S seconds
                     until vLLM answers, then the JSON (leading spaces are valid JSON). LOCA's client uses
                     requests.post(..., timeout=60), and requests applies that limit to the wait between bytes,
                     not to the whole answer. So long thinking answers are not dropped, and LOCA's code is untouched.
                     The status is committed before the answer exists: an upstream error arrives with status 200 and
                     is logged as upstream_status. over_client_timeout still marks every answer of 60 s or more.
Record (one JSON line per request): time, latency, HTTP status, the number of messages and tools, the request's
max_tokens / temperature / top_p, the full response body (small), the server's token usage, and
over_client_timeout: the answer took at least 60 s, so LOCA's client (requests.post(..., timeout=60) in
inference/run_react.py) had already given up and retried. A failed write to the client is logged as client_gone,
but it is not reliable: a write to a closed connection usually succeeds, so use over_client_timeout. The first request with
each distinct tool list is saved in full to --tools-dir (the tools offered: input for the write audit).
Other paths (e.g. GET /v1/models) are passed through unchanged and not logged.
"""
import argparse
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
LOCA_CLIENT_TIMEOUT_S = 60      # inference/run_react.py at LOCA 8b6fac49: requests.post(..., timeout=60)


def make_handler(upstream, log_path, tools_dir, timeout, thinking=False, keepalive=0.0):
    seen_tools = set()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):        # keep stderr quiet; everything goes to the JSONL log
            pass

        def _forward(self, method, body):
            req = urllib.request.Request(upstream + self.path, data=body, method=method,
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": self.headers.get("Authorization", "Bearer x")})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
            except Exception as e:                        # upstream down or timed out
                return 502, json.dumps({"error": f"proxy: {type(e).__name__}: {e}"}).encode()

        def _reply(self, status, data):
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return True
            except (BrokenPipeError, ConnectionResetError):
                return False                              # the client gave up (LOCA: 60 s timeout)

        def _reply_kept_alive(self, raw):
            """--keepalive: headers now, a space every `keepalive` seconds while vLLM works, then the JSON."""
            alive = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                alive = False
            self.close_connection = True                 # no Content-Length: the body ends when the connection closes
            result = {}
            worker = threading.Thread(target=lambda: result.update(r=self._forward("POST", raw)), daemon=True)
            worker.start()
            while True:
                worker.join(keepalive)
                if not worker.is_alive():
                    break
                if alive:
                    try:
                        self.wfile.write(b" ")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        alive = False
            status, data = result["r"]
            if alive:
                try:
                    self.wfile.write(data)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    alive = False
            return status, data, alive

        def do_GET(self):
            status, data = self._forward("GET", None)
            self._reply(status, data)

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if not self.path.rstrip("/").endswith("/chat/completions"):
                status, data = self._forward("POST", raw)
                self._reply(status, data)
                return
            t0 = time.time()
            rec = {"t": round(t0, 3), "path": self.path}
            try:
                body = json.loads(raw)
            except ValueError:
                body = None
            if isinstance(body, dict):
                rec["had_chat_template_kwargs"] = "chat_template_kwargs" in body
                body.setdefault("chat_template_kwargs", {"enable_thinking": thinking})
                rec["enable_thinking"] = (body.get("chat_template_kwargs") or {}).get("enable_thinking")
                msgs, tools = body.get("messages") or [], body.get("tools") or []
                rec.update(model=body.get("model"), n_messages=len(msgs), n_tools=len(tools),
                           chars=len(json.dumps(msgs)), max_tokens=body.get("max_tokens"),
                           temperature=body.get("temperature"), top_p=body.get("top_p"),
                           last_role=(msgs[-1] or {}).get("role") if msgs else None)
                if tools:
                    h = hashlib.sha256(json.dumps(tools, sort_keys=True).encode()).hexdigest()[:12]
                    rec["tools_sha"] = h
                    with LOCK:
                        new = h not in seen_tools
                        seen_tools.add(h)
                    if new and tools_dir:
                        with open(os.path.join(tools_dir, f"request_{h}.json"), "w") as fh:
                            json.dump(body, fh)
                raw = json.dumps(body).encode()
            if keepalive > 0:
                status, data, alive = self._reply_kept_alive(raw)
                rec["kept_alive"], rec["upstream_status"] = True, status
            else:
                status, data = self._forward("POST", raw)
            rec["status"], rec["latency_s"] = status, round(time.time() - t0, 3)
            try:
                rec["response"] = json.loads(data)
            except ValueError:
                rec["response_text"] = data[:2000].decode(errors="replace")
            rec["over_client_timeout"] = rec["latency_s"] >= LOCA_CLIENT_TIMEOUT_S
            rec["client_gone"] = (not alive) if keepalive > 0 else (not self._reply(status, data))
            with LOCK:
                with open(log_path, "a") as fh:
                    fh.write(json.dumps(rec) + "\n")

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--upstream", required=True, help="e.g. http://127.0.0.1:8000 (no /v1)")
    ap.add_argument("--log", required=True)
    ap.add_argument("--tools-dir", default=None)
    ap.add_argument("--timeout", type=float, default=1800, help="seconds to wait for vLLM (the client may give up sooner)")
    ap.add_argument("--thinking", choices=("off", "on"), default="off", help="enable_thinking sent to Qwen3 (default off)")
    ap.add_argument("--keepalive", type=float, default=0.0,
                    help="seconds between keep-alive spaces on chat requests (0 = off, the default)")
    a = ap.parse_args()
    if a.tools_dir:
        os.makedirs(a.tools_dir, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.upstream.rstrip("/"), a.log, a.tools_dir, a.timeout,
                                                                   a.thinking == "on", a.keepalive))
    srv.daemon_threads = True
    print(f"proxy on 127.0.0.1:{a.port} -> {a.upstream} (thinking {a.thinking}, keepalive "
          f"{f'{a.keepalive:g} s' if a.keepalive > 0 else 'off'})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
