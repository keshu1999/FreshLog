#!/usr/bin/env python3
"""Ask the served model for its next action at every built stale moment, under every condition (GPU job).

  python3 poc_sample.py --base-url http://127.0.0.1:PORT/v1 --model Qwen/Qwen3-32B --poc-dir fm/out/poc \
      --out raw --n 50 --shard 1/4

Conditions:
  * A0 A1 A2 A3 A4 B0 B1 B2: requests built by build_case (poc_build_cases.py)
  * two controls built here from B0 / B1, so that B0 -> B3 -> B4 -> B1 changes ONE thing at a time:
      B3 = B0 without its misleading hint sentence "Did you forget to properly handle whitespace/indentation?"
      B4 = B1 without FreshLog's version provenance ("It matches the version from step N, which was replaced at step M
           (by ...)"); it keeps "the text you searched for is not in the current version of F" and "Open the file ..."
Sampling = poc.experiment.sample() of the FreshLog code:
  * up to 3 rounds; FreshLog latest()/history() calls (only offered in A3) are answered by answer_freshlog_call on
    the engine state saved at build time
  * each round is retried up to 4 times on an entirely empty reply
Differences, all needed to serve with vLLM instead of the Gemini API:
  * Gemini's extra_content is removed from tool calls
  * chat_template_kwargs.enable_thinking = false (what the SWE-agent fork sends with use_reasoning False); --think on
    turns it on
  * a per-sample seed, so every sample can be reproduced
  * max_tokens 8192 (the recorded max_output_tokens)
Added Nov 20 for the v2 run: --conds may also name a condition that only has request files, such as V2 (FreshLog v2's
reply, ../07_v2_check). Its requests/<case>_V2.json are read like the built ones.
Output: <out>/<case>_<cond>.jsonl in the FreshLog record format {"sample", "trace"} plus "seed" (and "error" on failure),
so its score.py functions read it. A finished sample is never redone (resumable).
"""
import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.getcwd())
from poc.freshlog import FreshLog   # noqa: E402  (the FreshLog engine, pure Python)

try:
    from poc.experiment import answer_freshlog_call   # noqa: E402  (a FreshLog function)
except ImportError:                                   # same code, if that module's imports are unavailable here
    def answer_freshlog_call(fl, name, args):
        p = args.get("path", "").strip().strip("'\"")
        k = p[len("/testbed/"):] if p.startswith("/testbed/") else p
        if k not in fl.latest:
            return f"FreshLog does not track {k}."
        if name == "latest":
            return fl.latest_text(k, args.get("start_line"), args.get("end_line"))
        return "\n".join(f"step {v['step']}: {v['source']} (hash {v['hash']})" for v in fl.history(k))

HINT = "Did you forget to properly handle whitespace/indentation?"
PROVENANCE = re.compile(r"FreshLog: the text you searched for is not in the current version of (?P<f>.+?)\. It matches the "
                        r"version from step \d+, which was replaced at steps? \d+(?:, \d+)* \(by [^)]*\)\. ")
ALL_CONDS = ["A0", "A1", "A2", "A3", "A4", "B0", "B1", "B2", "B3", "B4"]


def last_text(req):
    return req["messages"][-1]["content"]


def with_last_text(req, text):
    out = json.loads(json.dumps(req))
    out["messages"][-1]["content"] = text
    return out


def derive_controls(reqs):
    """B3 from B0, B4 from B1. Returns (dict of new requests, dict of reasons a control is not applicable)."""
    new, why = {}, {}
    if "B0" in reqs:
        t = last_text(reqs["B0"])
        if " " + HINT in t:
            new["B3"] = with_last_text(reqs["B0"], t.replace(" " + HINT, "", 1))
        elif HINT in t:
            new["B3"] = with_last_text(reqs["B0"], t.replace(HINT, "", 1))
        else:
            why["B3"] = "B0 has no whitespace hint (a different error message)"
    else:
        why["B3"] = "no B0"
    if "B1" in reqs:
        t = last_text(reqs["B1"])
        hits = PROVENANCE.findall(t)
        if len(hits) == 1:
            new["B4"] = with_last_text(reqs["B1"], PROVENANCE.sub(
                lambda m: f"The text you searched for is not in the current version of {m.group('f')}. ", t, count=1))
        else:
            why["B4"] = f"B1 provenance clause found {len(hits)} times (need exactly 1)"
    else:
        why["B4"] = "no B1 (no FreshLog message for this case)"
    return new, why


def clean_messages(msgs):
    out = json.loads(json.dumps(msgs))
    for m in out:
        for tc in m.get("tool_calls") or []:
            tc.pop("extra_content", None)
            tc.setdefault("type", "function")
    return out


def seed_for(case, cond, i):
    return int(hashlib.sha256(f"{case}|{cond}|{i}".encode()).hexdigest()[:8], 16)


def post(base, body, timeout=900):
    """-> (status, json-or-text). Retries connection errors and 5xx, not 4xx."""
    data = json.dumps(body).encode()
    for attempt in range(6):
        req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=data,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer EMPTY"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            txt = e.read().decode(errors="replace")
            if e.code < 500 or attempt == 5:
                return e.code, txt
        except Exception as e:
            if attempt == 5:
                return 0, f"{type(e).__name__}: {e}"
        time.sleep(min(60, 2 ** attempt * 2))
    return 0, "unreachable"


def sample_one(a, fl, req, seed):
    """The sample() loop of poc.experiment, against vLLM. Returns the trace (list of rounds)."""
    msgs = clean_messages(req["messages"])
    trace = []
    for _ in range(3):
        for attempt in range(4):
            body = {"model": a.model, "messages": msgs, "tools": req["tools"], "temperature": req["temperature"],
                    "top_p": req["top_p"], "max_tokens": a.max_tokens, "seed": seed + attempt,
                    "chat_template_kwargs": {"enable_thinking": a.think == "on"}}
            st, r = post(a.base_url, body)
            if st != 200 or not isinstance(r, dict):
                raise RuntimeError(f"http {st}: {str(r)[:300]}")
            m = (r.get("choices") or [{}])[0].get("message") or {}
            calls = m.get("tool_calls") or []
            if calls or (m.get("content") or "").strip():
                break
        trace.append({"content": m.get("content"), "reasoning_content": m.get("reasoning_content"),
                      "tool_calls": [{"name": c["function"]["name"], "arguments": c["function"]["arguments"]} for c in calls],
                      "finish_reason": r["choices"][0].get("finish_reason"), "usage": r.get("usage")})
        fl_calls = [c for c in calls if c["function"]["name"] in ("latest", "history")]
        if not fl_calls:
            break
        msgs.append({"role": "assistant", "content": m.get("content") or "",
                     "tool_calls": [{"id": c["id"], "type": "function", "function": c["function"]} for c in fl_calls]})
        for c in fl_calls:
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except ValueError:
                args = {}
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": answer_freshlog_call(fl, c["function"]["name"], args)})
    return trace


def load_fl(path):
    d = json.load(open(path))
    fl = FreshLog(root="/nonexistent")
    fl.latest, fl.versions, fl.snapshots = d["latest"], d["versions"], d["snapshots"]
    return fl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--poc-dir", required=True, help="the out/poc folder from the build job")
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--conds", default=",".join(ALL_CONDS))
    ap.add_argument("--shard", default="1/1", help="K/N: this job takes cases k, k+N, ... (1-based)")
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--think", choices=("off", "on"), default="off")
    ap.add_argument("--only-valid", action="store_true", help="skip cases whose stale_check.valid_stale is false")
    a = ap.parse_args()
    k, n_shards = (int(x) for x in a.shard.split("/"))
    status = {}
    for line in open(os.path.join(a.poc_dir, "build_status.jsonl")):
        r = json.loads(line)
        status[r["case"]] = r
    cases = sorted(c for c, r in status.items() if r["ok"])
    cases = [c for i, c in enumerate(cases) if i % n_shards == k - 1]
    if a.only_valid:
        cases = [c for c in cases if (status[c].get("stale_check") or {}).get("valid_stale")]
    conds = a.conds.split(",")
    os.makedirs(a.out, exist_ok=True)
    plan = {"model": a.model, "n": a.n, "conds": conds, "shard": a.shard, "think": a.think, "cases": cases,
            "max_tokens": a.max_tokens, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "not_applicable": {}}
    print(f"shard {a.shard}: {len(cases)} cases x {len(conds)} conditions x n={a.n}, think {a.think}", flush=True)
    t_all = time.time()
    for ci, cid in enumerate(cases, 1):
        t0 = time.time()
        reqs = {}
        # the built conditions, plus any other requested condition that has request files (V2 for check A5)
        for c in dict.fromkeys(["A0", "A1", "A2", "A3", "A4", "B0", "B1", "B2"] + [x for x in conds if x not in ("B3", "B4")]):
            p = os.path.join(a.poc_dir, "requests", f"{cid}_{c}.json")
            if os.path.exists(p):
                reqs[c] = json.load(open(p))
        new, why = derive_controls(reqs)
        reqs.update(new)
        plan["not_applicable"][cid] = why
        fl = load_fl(os.path.join(a.poc_dir, f"freshlog_{cid}.json"))
        tasks, locks, done = [], {}, {}
        for c in conds:
            if c not in reqs:
                continue
            path = os.path.join(a.out, f"{cid}_{c}.jsonl")
            have = {json.loads(x)["sample"] for x in open(path)} if os.path.exists(path) else set()
            locks[c] = threading.Lock()
            tasks += [(c, i) for i in range(a.n) if i not in have]
            done[c] = len(have)
        errors = [0]

        def run(task):
            c, i = task
            seed = seed_for(cid, c, i)
            rec = {"sample": i, "seed": seed}
            try:
                rec["trace"] = sample_one(a, fl, reqs[c], seed)
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {str(e)[:400]}"
                errors[0] += 1
            if "trace" in rec:
                with locks[c]:
                    with open(os.path.join(a.out, f"{cid}_{c}.jsonl"), "a") as fh:
                        fh.write(json.dumps(rec) + "\n")
            else:
                with locks[c]:
                    with open(os.path.join(a.out, f"{cid}_{c}.errors.jsonl"), "a") as fh:
                        fh.write(json.dumps(rec) + "\n")

        with ThreadPoolExecutor(a.workers) as ex:
            list(ex.map(run, tasks))
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] == CHECKPOINT poc case {ci}/{len(cases)} {cid}: "
              f"{len(tasks)} samples in {time.time() - t0:.0f} s, {errors[0]} errors; "
              f"conditions {sorted(c for c in conds if c in reqs)}; not applicable {why or '-'}", flush=True)
    plan["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    plan["seconds"] = round(time.time() - t_all)
    json.dump(plan, open(os.path.join(a.out, f"plan_shard{k}of{n_shards}.json"), "w"), indent=1)
    print(f"shard {a.shard} finished in {plan['seconds']} s", flush=True)


if __name__ == "__main__":
    main()
