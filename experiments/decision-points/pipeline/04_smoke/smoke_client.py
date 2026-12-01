#!/usr/bin/env python3
"""Step 4 checks against a running vLLM server (OpenAI-compatible API). Standard library only.

  python3 smoke_client.py --mode full    --base-url http://127.0.0.1:PORT/v1 --model Qwen/Qwen3-32B --fixtures fixtures
  python3 smoke_client.py --mode authors --base-url ...   (server started with the authors' --reasoning-parser deepseek_r1)
  python3 smoke_client.py --mode preflight --base-url ... (server with --load-format dummy: random weights)

--mode preflight: T1 plus two requests that must come back HTTP 200 with a well-formed answer: a plain chat, and the
  recorded step-0 SWE-agent request (12 tools, ~1.5k tokens). With random weights the TEXT is garbage, so only the plumbing
  is checked: server up, chat template and tools accepted, the response is well formed.

--mode authors (Phase A, information only): what the authors' exact server flags do with SWE-agent's real request.
  A1 step0, thinking OFF (what the harness fork sends: chat_template_kwargs.enable_thinking=false)
  A2 step0, thinking ON  (Qwen3's default if the flag never reached the server)
  A3 a one-word answer, thinking OFF
  For each, it records where the text landed (content / reasoning_content), whether valid tool calls came back,
  completion tokens and latency. In vLLM 0.8.5 a reply without "</think>" goes wholly into reasoning_content,
  and tool calls are parsed from content only, so A1 is expected to return NO tool calls. The phase measures that.

--mode full (Phase B: server WITHOUT the reasoning parser; CRITICAL checks decide the exit code):
  T1 models        CRITICAL  the server lists the served model name
  T2 plain_chat    CRITICAL  a short answer with thinking OFF: non-empty content, no <think>, no reasoning_content
  T3 thinking_on   info      with thinking ON and no parser, the thinking text stays inside content
  T4 step0_tools   CRITICAL  the recorded first SWE-agent request (12 tools): valid tool calls come back
  T5 mid_request   info      a recorded ~12k-token mid-run request
  T6 long_request  CRITICAL  the recorded 69k-token request is accepted (YaRN / max-model-len work)
  T7 prompt_tokens info      server-side prompt token counts. The recorded counts were estimated CLIENT-side by
                             litellm.token_counter (custom_tokenizer=None, no tools, no chat template), so they
                             are NOT expected to match. Both are reported side by side.
  T8 throughput    info      N concurrent copies of the mid request: latency and tokens/s
Writes --out (JSON) and prints a readable report.
"""
import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

NO_THINK = {"chat_template_kwargs": {"enable_thinking": False}}
THINK = {"chat_template_kwargs": {"enable_thinking": True}}


def call(base, path, body=None, timeout=600):
    """-> (http_status, parsed_json_or_text, seconds)"""
    url = base.rstrip("/") + path
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                          "Authorization": "Bearer EMPTY"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode(errors="replace"), e.code
    except Exception as e:   # connection refused, timeout, ...
        return 0, f"{type(e).__name__}: {e}", time.time() - t
    try:
        return status, json.loads(raw), time.time() - t
    except ValueError:
        return status, raw, time.time() - t


def message_of(resp):
    return (resp.get("choices") or [{}])[0].get("message") or {}


def check_tool_calls(msg, tools):
    """-> (ok, detail). ok = exactly the kind of answer SWE-agent can execute: >=1 call, known name, JSON args with
    the required parameters."""
    calls = msg.get("tool_calls") or []
    if not calls:
        return False, "no tool call; content=" + repr((msg.get("content") or "")[:120])
    spec = {t["function"]["name"]: t["function"] for t in tools}
    out = []
    for c in calls:
        fn = c.get("function") or {}
        name = fn.get("name")
        if name not in spec:
            return False, f"unknown tool {name!r}"
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            return False, f"arguments are not JSON: {fn.get('arguments')!r:.120}"
        if not isinstance(args, dict):
            return False, f"arguments are not a JSON object: {fn.get('arguments')!r:.120}"
        missing = [p for p in spec[name]["parameters"].get("required", []) if p not in args]
        if missing:
            return False, f"{name} missing required {missing}"
        out.append(f"{name}({', '.join(f'{k}={str(v)[:40]!r}' for k, v in args.items())})")
    return True, "; ".join(out) + ("  [MULTIPLE CALLS]" if len(calls) > 1 else "")


def fixture_body(fx, model, max_tokens, think=NO_THINK):
    return {"model": model, "messages": fx["messages"], "tools": fx["tools"], "temperature": fx["temperature"],
            "top_p": fx["top_p"], "max_tokens": max_tokens, **think}


def where(msg):
    """Short description of where the reply text landed."""
    c, r = msg.get("content") or "", msg.get("reasoning_content") or ""
    return (f"content {len(c)} chars{' (has <think>)' if '<think>' in c else ''}, "
            f"reasoning_content {len(r)} chars, tool_calls {len(msg.get('tool_calls') or [])}")


def run_authors(a, B, M, fx, R, record):
    """Phase A: the authors' exact flags. Information only; never fails the job by itself."""
    rows = []
    for label, think, n in (("A1_step0_thinking_off", NO_THINK, a.samples_authors),
                            ("A2_step0_thinking_on", THINK, a.samples_authors)):
        for i in range(n):
            st, r, s = call(B, "/chat/completions", fixture_body(fx["step0"], M, 8192, think), timeout=900)
            if st != 200 or not isinstance(r, dict):
                rows.append({"case": label, "i": i, "http": st, "error": str(r)[:300]})
                record(f"{label}#{i}", False, False, f"http {st}: {str(r)[:200]}")
                continue
            m = message_of(r)
            good, d = check_tool_calls(m, fx["step0"]["tools"])
            u = r.get("usage") or {}
            row = {"case": label, "i": i, "http": st, "seconds": round(s, 2), "valid_tool_calls": good,
                   "content_chars": len(m.get("content") or ""), "reasoning_chars": len(m.get("reasoning_content") or ""),
                   "n_tool_calls": len(m.get("tool_calls") or []), "completion_tokens": u.get("completion_tokens"),
                   "prompt_tokens": u.get("prompt_tokens"), "finish_reason": (r.get("choices") or [{}])[0].get("finish_reason"),
                   "content_head": (m.get("content") or "")[:300], "reasoning_head": (m.get("reasoning_content") or "")[:300],
                   "tool_detail": d}
            rows.append(row)
            record(f"{label}#{i}", good, False, f"{s:.1f}s, {u.get('completion_tokens')} completion tokens; {where(m)}; {d[:150]}")
    st, r, s = call(B, "/chat/completions", {"model": M, "messages": [{"role": "user", "content": "Reply with exactly one word: ready"}],
                                             "temperature": 0, "max_tokens": 32, **NO_THINK}, timeout=120)
    m = message_of(r) if isinstance(r, dict) else {}
    rows.append({"case": "A3_plain_thinking_off", "http": st, "content": m.get("content"), "reasoning_content": m.get("reasoning_content")})
    record("A3_plain_thinking_off", bool((m.get("content") or "").strip()), False,
           f"http {st}; content={m.get('content')!r:.60}; reasoning_content={m.get('reasoning_content')!r:.60}")
    a1 = [x for x in rows if x["case"] == "A1_step0_thinking_off" and x.get("http") == 200]
    a2 = [x for x in rows if x["case"] == "A2_step0_thinking_on" and x.get("http") == 200]
    R["authors_flags_rows"] = rows
    R["verdict"] = {
        "thinking_off_tool_calls_returned": f"{sum(x['valid_tool_calls'] for x in a1)}/{len(a1)}",
        "thinking_off_text_in_reasoning_content": f"{sum(1 for x in a1 if x['reasoning_chars'] and not x['content_chars'])}/{len(a1)}",
        "thinking_on_tool_calls_returned": f"{sum(x['valid_tool_calls'] for x in a2)}/{len(a2)}",
        "thinking_on_median_completion_tokens": statistics.median([x["completion_tokens"] or 0 for x in a2]) if a2 else None,
    }
    print("\nVERDICT (authors' exact flags):")
    for k, v in R["verdict"].items():
        print(f"  {k}: {v}")


def run_preflight(a, B, M, fx, R, record):
    for name, body in (("P1_plain_chat", {"model": M, "messages": [{"role": "user", "content": "Reply with one word: ready"}],
                                          "temperature": 0, "max_tokens": 8, **NO_THINK}),
                       ("P2_step0_with_tools", fixture_body(fx["step0"], M, 16))):
        st, r, s = call(B, "/chat/completions", body, timeout=300)
        ok = st == 200 and isinstance(r, dict) and bool(r.get("choices"))
        u = (r.get("usage") or {}) if isinstance(r, dict) else {}
        record(name, ok, True, f"http {st}, {s:.1f}s, prompt_tokens {u.get('prompt_tokens')}, completion_tokens "
                               f"{u.get('completion_tokens')}" + ("" if ok else f", body={str(r)[:300]}"))


def run_full(a, B, M, fx, R, record):
    # T2
    body = {"model": M, "messages": [{"role": "user", "content": "Reply with exactly one word: ready"}],
            "temperature": 0, "max_tokens": 32, **NO_THINK}
    st, r, s = call(B, "/chat/completions", body, timeout=120)
    m = message_of(r) if isinstance(r, dict) else {}
    content = m.get("content") or ""
    ok = st == 200 and content.strip() != "" and "<think>" not in content and not m.get("reasoning_content")
    record("T2_plain_chat_no_thinking", ok, True,
           f"http {st}, {s:.1f}s, content={content.strip()[:60]!r}, reasoning_content={bool(m.get('reasoning_content'))}"
           + ("" if isinstance(r, dict) else f", body={str(r)[:200]}"))

    # T3
    body = {"model": M, "messages": [{"role": "user", "content": "What is 17*23? Answer with the number."}],
            "temperature": 0.6, "max_tokens": 2048, **THINK}
    st, r, s = call(B, "/chat/completions", body, timeout=300)
    m = message_of(r) if isinstance(r, dict) else {}
    c = m.get("content") or ""
    record("T3_thinking_on_no_parser", st == 200 and "</think>" in c, False,
           f"http {st}, {s:.1f}s, {where(m)}; tail={c.strip()[-40:]!r}")

    # T4 + prompt tokens for step0
    tok = {}
    oks, details = 0, []
    for i in range(a.samples):
        st, r, s = call(B, "/chat/completions", fixture_body(fx["step0"], M, a.max_tokens), timeout=600)
        if st != 200 or not isinstance(r, dict):
            details.append(f"#{i} http {st}: {str(r)[:200]}")
            continue
        tok["step0"] = (r.get("usage") or {}).get("prompt_tokens")
        good, d = check_tool_calls(message_of(r), fx["step0"]["tools"])
        oks += good
        details.append(f"#{i} {'ok' if good else 'BAD'} {s:.1f}s {(r.get('usage') or {}).get('completion_tokens')} tok; {d}")
    record("T4_step0_tool_calls", oks >= max(1, a.samples - 1), True,
           f"{oks}/{a.samples} valid tool calls (recorded action: {fx['step0']['recorded_action']!r})",
           samples=details)
    for d in details:
        print("       " + d)

    # T5
    st, r, s = call(B, "/chat/completions", fixture_body(fx["mid"], M, a.max_tokens), timeout=900)
    if st == 200 and isinstance(r, dict):
        tok["mid"] = (r.get("usage") or {}).get("prompt_tokens")
        good, d = check_tool_calls(message_of(r), fx["mid"]["tools"])
        record("T5_mid_request", good, False, f"{s:.1f}s {d}")
    else:
        record("T5_mid_request", False, False, f"http {st}: {str(r)[:200]}")

    # T6
    if a.skip_long:
        record("T6_long_request", True, False, "skipped (--skip-long)")
    else:
        st, r, s = call(B, "/chat/completions", fixture_body(fx["long"], M, a.max_tokens), timeout=1800)
        if st == 200 and isinstance(r, dict):
            tok["long"] = (r.get("usage") or {}).get("prompt_tokens")
            good, d = check_tool_calls(message_of(r), fx["long"]["tools"])
            record("T6_long_request", True, True, f"accepted, {s:.1f}s; tool call {'ok' if good else 'not valid'}: {d}")
        else:
            record("T6_long_request", False, True, f"http {st}: {str(r)[:300]}")

    # T7 (information: the recorded numbers are client-side litellm estimates, not server counts)
    rows = []
    for n, got in tok.items():
        want = fx[n]["recorded_prompt_tokens"]
        rows.append({"fixture": n, "recorded_litellm_estimate": want, "vllm_prompt_tokens": got,
                     "ratio": None if not got or not want else round(got / want, 3)})
    record("T7_prompt_tokens", bool(rows) and all(x["vllm_prompt_tokens"] for x in rows), False,
           "; ".join(f"{x['fixture']}: vLLM {x['vllm_prompt_tokens']} vs recorded estimate {x['recorded_litellm_estimate']} "
                     f"(x{x['ratio']})" for x in rows) + "  [not expected to match: see header]" if rows else "no data",
           rows=rows)

    # T8
    n = a.concurrency
    body = fixture_body(fx["mid"], M, 256)
    t0 = time.time()
    with ThreadPoolExecutor(n) as ex:
        res = list(ex.map(lambda _: call(B, "/chat/completions", body, timeout=1800), range(n)))
    wall = time.time() - t0
    good = [(r, s) for st, r, s in res if st == 200 and isinstance(r, dict)]
    out_tok = sum((r.get("usage") or {}).get("completion_tokens") or 0 for r, _ in good)
    lats = sorted(s for _, s in good)
    if lats:
        detail = (f"{len(good)}/{n} ok in {wall:.1f}s wall; latency p50 {statistics.median(lats):.1f}s "
                  f"max {lats[-1]:.1f}s; {out_tok / wall:.0f} output tokens/s overall")
    else:
        detail = f"0/{n} ok: {str(res[0][1])[:200]}"
    record("T8_throughput", len(good) == n, False, detail, wall_s=wall, latencies=lats, output_tokens=out_tok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("full", "authors", "preflight"), default="full")
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--fixtures", required=True)
    ap.add_argument("--out", default="smoke_report.json")
    ap.add_argument("--samples", type=int, default=5, help="samples of the step-0 request (full mode)")
    ap.add_argument("--samples-authors", type=int, default=2, help="samples per case (authors mode)")
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--skip-long", action="store_true")
    a = ap.parse_args()
    B, M = a.base_url, a.model
    fx = {n: json.load(open(f"{a.fixtures}/{n}.json")) for n in ("step0", "mid", "long")}
    R = {"mode": a.mode, "base_url": B, "model": M, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "tests": {}}

    def record(name, ok, critical, detail, **extra):
        R["tests"][name] = {"ok": ok, "critical": critical, "detail": detail, **extra}
        tag = ("PASS" if ok else "FAIL") if critical else ("ok  " if ok else "warn")
        print(f"[{tag}] {name}: {detail}", flush=True)

    st, r, s = call(B, "/models", timeout=30)
    ids = [m.get("id") for m in r.get("data", [])] if isinstance(r, dict) else []
    record("T1_models", st == 200 and M in ids, True, f"http {st}, served models {ids}")
    if R["tests"]["T1_models"]["ok"]:
        {"authors": run_authors, "full": run_full, "preflight": run_preflight}[a.mode](a, B, M, fx, R, record)

    crit = [k for k, v in R["tests"].items() if v["critical"] and not v["ok"]]
    R["critical_failures"] = crit
    R["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    json.dump(R, open(a.out, "w"), indent=1)
    label = {"authors": "PHASE A (authors' flags) DONE", "preflight": "PREFLIGHT PASSED"}.get(a.mode, "ALL CRITICAL CHECKS PASSED")
    print("\nRESULT:", label if not crit else f"CRITICAL FAILURES: {crit}")
    sys.exit(1 if crit else 0)


if __name__ == "__main__":
    main()
