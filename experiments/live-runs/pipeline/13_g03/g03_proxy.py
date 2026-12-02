"""Logging proxy between SWE-agent and vLLM (standard library only). It changes NOTHING in the traffic, except one
option: --seed-base B sets each chat request's seed to B + n (n = 0, 1, 2, ... in arrival order, one proxy per run).
Why (A6 pilot, Nov 27): with one fixed seed on every request, a re-asked failed edit whose prompt is identical gets an
identical reply, so runs locked into loops of up to 249 identical calls; the recorded runs sent no seed. With B + n a
retry gets a new sample, and runs of different systems still share the seed of each call index until they diverge.
Both the seed received and the seed sent are logged.

  python3 g03_proxy.py --port P --upstream http://127.0.0.1:VPORT --log proxy_log.jsonl

Each /v1/chat/completions call writes one JSON line: time, latency, HTTP status, the FULL request body (messages,
tools, sampling, chat_template_kwargs), the FULL response body and the server's token usage. G0.3's gate needs every
request and response logged; SWE-agent's .traj keeps the prompts but not the raw request (tool schema, kwargs).
Other paths (GET /v1/models, ...) are passed through and not logged.
"""
import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()


def make_handler(upstream, log_path, timeout, seed_base=None):
    counter = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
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
            except Exception as e:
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
                return False

        def do_GET(self):
            self._reply(*self._forward("GET", None))

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._reply(*self._forward("POST", raw))
                return
            seeds = None
            if seed_base is not None:
                try:
                    body = json.loads(raw)
                    with LOCK:
                        n = counter["n"]
                        counter["n"] += 1
                    seeds = {"index": n, "seed_received": body.get("seed"), "seed_sent": seed_base + n}
                    body["seed"] = seed_base + n
                    raw = json.dumps(body).encode()
                except ValueError:
                    pass
            t0 = time.time()
            status, data = self._forward("POST", raw)
            rec = {"t": round(t0, 3), "path": self.path, "status": status, "latency_s": round(time.time() - t0, 3)}
            if seeds is not None:
                rec["seed_rewrite"] = seeds
            try:
                rec["request"] = json.loads(raw)
            except ValueError:
                rec["request_text"] = raw[:5000].decode(errors="replace")
            try:
                rec["response"] = json.loads(data)
            except ValueError:
                rec["response_text"] = data[:5000].decode(errors="replace")
            rec["client_got_reply"] = self._reply(status, data)
            with LOCK:
                with open(log_path, "a") as fh:
                    fh.write(json.dumps(rec) + "\n")

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--upstream", required=True, help="e.g. http://127.0.0.1:8000 (no /v1)")
    ap.add_argument("--log", required=True)
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--seed-base", type=int, default=None, help="set each request's seed to BASE + its index")
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.upstream.rstrip("/"), a.log, a.timeout, a.seed_base))
    srv.daemon_threads = True
    print(f"proxy on 127.0.0.1:{a.port} -> {a.upstream}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
