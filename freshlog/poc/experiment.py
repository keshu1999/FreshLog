"""Decision-point test: does a FreshLog signal change the model's action at a recorded stale moment?

Test A, the query at step t (before the stale action), same rebuilt prompt under four conditions:
  A0 baseline       the prompt exactly as SWE-agent sent it
  A1 reread (B3)    + the current content of the changed region, appended to the last message
  A2 labels         FreshLog stale labels on every file window in the prompt that is out of date
  A3 labels+tools   A2 + FreshLog's latest()/history() tools; a call is answered and the model asked again
  A4 reread whole   + the whole current file (H2 control)
Test B, the query at step t+1 (right after the stale edit failed):
  B0 plain error    the recorded "not found" message
  B1 FreshLog check FreshLog's explanation: which version the text came from and what replaced it
  B2 reread whole   the recorded error + the whole current file (H2 control)

  python -m poc.experiment --dry-run          # build every request, write them to out/poc/requests/
  python -m poc.experiment --n 10             # call the model (GEMINI_API_KEY, or measurement/.env)
"""
import argparse
import concurrent.futures as cf
import copy
import difflib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from fstale.common import contains, parse_view   # noqa: E402
from poc.prompt import _render, _text, build_request, config, kept_steps, to_api   # noqa: E402
from poc.replay import load_cases, replay        # noqa: E402

OUT = os.path.join(HERE, "out", "poc")
MODEL = "gemini-3.8-flash"   # the runs used gemini-2.5-flash, no longer served to new API users
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

FRESHLOG_TOOLS = [
    {"type": "function", "function": {
        "name": "latest", "description": "FreshLog: returns the current content of a file (or a line range), "
                                         "with the step that produced this version",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "file path"},
            "start_line": {"type": "integer", "description": "first line (optional)"},
            "end_line": {"type": "integer", "description": "last line (optional)"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "history", "description": "FreshLog: lists every version of a file: the step that produced it "
                                          "and whether your edit or a shell command made the change",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "file path"}}, "required": ["path"]}}},
]


# ---------------------------------------------------------------------------------------- helpers
def _key(path):
    p = path.strip().strip("'\"")
    return p[len("/testbed/"):] if p.startswith("/testbed/") else p


def changed_region(fl, key, pad=12):
    """Line range in the current version around the last change (diff against the previous version)."""
    vs = fl.history(key)
    cur = fl.snapshots.get(vs[-1]["hash"], "").split("\n")      # a hash of None = the file did not exist
    prev = fl.snapshots.get(vs[-2]["hash"], "").split("\n") if len(vs) > 1 else cur
    sm = difflib.SequenceMatcher(a=prev, b=cur, autojunk=False)
    lines = [j for tag, _, _, j1, j2 in sm.get_opcodes() if tag != "equal" for j in range(j1, max(j2, j1 + 1))]
    mid = (min(lines) + 1) if lines else 1
    return max(1, mid - pad), mid + pad


def align(hist, steps, base_step):
    """Map each (assistant action, tool output) pair in the history to the step it came from."""
    kept = [k for k in kept_steps(steps) if k <= base_step]
    pairs = [i for i, h in enumerate(hist) if h["role"] == "assistant" and "action" in h]
    out = {}
    for i, j in zip(reversed(pairs), reversed(kept)):
        if (hist[i].get("action") or "").strip() != (steps[j].get("action") or "").strip():
            break
        if i + 1 < len(hist) and hist[i + 1]["role"] == "tool":
            out[i + 1] = j
    return out


def label_stale(hist, steps, base_step, fl):
    """FreshLog stale labels: prefix every out-of-date file window in the prompt. Returns (hist, labels)."""
    hist = copy.deepcopy(hist)
    labels = []
    for mi, j in align(hist, steps, base_step).items():
        v = parse_view(_text(hist[mi]["content"]))
        if not v or _key(v["file"]) not in fl.latest:
            continue
        k = _key(v["file"])
        obs = [e for e in fl.log if e["op"] == "observe" and e["by"] == "agent" and e["step"] == j and e["key"] == k]
        if obs and fl.is_stale_obs(obs[-1]["id"]):
            lab = f"[FreshLog: STALE. {fl.stale_label(k, j)}. This output is out of date.]\n"
            hist[mi]["content"] = lab + _text(hist[mi]["content"])
            labels.append((j, k))
    return hist, labels


def append_to_last(hist, text):
    hist = copy.deepcopy(hist)
    hist[-1]["content"] = _text(hist[-1]["content"]) + "\n\n" + text
    return hist


def precheck_message(fl, key, search):
    """FreshLog's reply to an edit whose search text is not in the current file."""
    # FreshLog v1-run patch 4: only OLDER versions can explain a failed edit. If the text is in the current version
    # (another cause, or a wrongly rebuilt file), there is no provenance to report: return None instead of a message like
    # "replaced at step  (by )". With the unpatched replay, ct_qwen_masking pytest-7982 step 61 produced exactly that.
    hist = fl.history(key)
    if contains(fl.snapshots.get(hist[-1]["hash"], "") if hist else "", search):
        return None
    old = [v for v in hist[:-1] if contains(fl.snapshots.get(v["hash"], ""), search)]
    if not old:
        return None
    src = old[-1]
    later = fl.changes_since(key, src["step"])
    how = " and ".join(sorted({{"edit_tool": "your edits", "shell": "a shell command"}[c["source"]] for c in later}))
    steps = ", ".join(str(c["step"]) for c in later)
    return (f"Your edit was not applied (file not modified). FreshLog: the text you searched for is not in the "
            f"current version of {key}. It matches the version from step {src['step']}, which was replaced at "
            f"step{'s' if len(later) > 1 else ''} {steps} (by {how}). Open the file to see the current lines "
            f"before editing.")


# ---------------------------------------------------------------------------------------- build
def build_case(case):
    fl, root, events, rep = replay(case)
    req, traj = build_request(case)
    steps = traj["trajectory"]
    t, key, base = case["t"], case["file"], req["note"]["base_step"]
    hist = req["history"]
    a, b = changed_region(fl, key)
    region = fl.latest_text(key, a, b)
    conds = {}
    conds["A0"] = {"history": hist, "tools": req["tools"]}
    conds["A1"] = {"history": append_to_last(hist, f"[Current content of {key}, lines {a}-{b}]\n{region}"),
                   "tools": req["tools"]}
    lab_hist, labels = label_stale(hist, steps, base, fl)
    conds["A2"] = {"history": lab_hist, "tools": req["tools"], "labels": labels}
    conds["A3"] = {"history": lab_hist, "tools": req["tools"] + FRESHLOG_TOOLS, "labels": labels}

    # Test B: the re-query after the stale edit at t failed (SWE-agent appends only that failure)
    st = steps[t].get("state") or {}
    st = json.loads(st) if isinstance(st, str) else st
    tmpl = config(traj)["agent"]["templates"]["next_step_template"]
    # history at t+1 = self.messages (unchanged since base, the failure at t is not added) + the latest failure
    b_hist = copy.deepcopy(steps[base]["messages"])

    def retry(obs):
        return b_hist + [{"role": "assistant", "content": steps[t].get("response") or ""},
                         {"role": "user", "content": _render(tmpl, observation=obs, open_file=st.get("open_file", ""),
                                                             working_dir=st.get("working_dir", ""))}]
    search = events[t]["edit"]["search"] if events[t]["edit"] else ""
    pre = precheck_message(fl, key, search)
    conds["B0"] = {"history": retry(steps[t].get("observation") or ""), "tools": req["tools"]}
    conds["B1"] = {"history": retry(pre), "tools": req["tools"]}
    # H2 controls: invalidate + re-read the whole current file, with no FreshLog version information
    whole = f"[Current content of {key}, whole file]\n{fl.latest_text(key)}"
    conds["A4"] = {"history": append_to_last(hist, whole), "tools": req["tools"]}
    conds["B2"] = {"history": retry((steps[t].get("observation") or "") + "\n\n" + whole), "tools": req["tools"]}
    meta = {"case": case, "fidelity": {k: rep[k] for k in ("views_matched", "views_checked", "target_matched", "target_views")},
            "region": [a, b], "labels": labels, "precheck": pre, "recorded_action_t": steps[t].get("action"),
            "recorded_action_t1": steps[t + 1].get("action") if t + 1 < len(steps) else None,
            "recorded_input_tokens": req["recorded_input_tokens"], "temperature": req["temperature"],
            "top_p": req["top_p"]}
    return fl, root, conds, meta


def api_messages(hist):
    msgs = to_api(hist)
    for m in msgs:   # the OpenAI-compatible endpoint wants the type on every tool call
        for tc in m.get("tool_calls") or []:
            tc.setdefault("type", "function")
            # these calls came from Gemini 2.5, which has no thought signatures; Gemini 3 requires one on
            # every function call, and Google documents this placeholder for history from another model
            tc.setdefault("extra_content", {"google": {"thought_signature": "skip_thought_signature_validator"}})
    return msgs


# ---------------------------------------------------------------------------------------- model calls
def client():
    key = os.environ.get("GEMINI_API_KEY")
    env = os.path.join(HERE, ".env")
    if not key and os.path.exists(env):
        for line in open(env):
            if line.startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("'\"")
    if not key:
        raise SystemExit("Set GEMINI_API_KEY (environment, or a line GEMINI_API_KEY=... in measurement/.env)")
    from openai import OpenAI
    return OpenAI(api_key=key, base_url=BASE_URL)


def answer_freshlog_call(fl, name, args):
    k = _key(args.get("path", ""))
    if k not in fl.latest:
        return f"FreshLog does not track {k}."
    if name == "latest":
        return fl.latest_text(k, args.get("start_line"), args.get("end_line"))
    return "\n".join(f"step {v['step']}: {v['source']} (hash {v['hash']})" for v in fl.history(k))


def _create(cli, **kw):
    """One request, retried with backoff on overload / rate limit / server errors."""
    from openai import APIStatusError
    for attempt in range(8):
        try:
            return cli.chat.completions.create(**kw)
        except APIStatusError as e:
            # an exhausted quota is not temporary: fail at once instead of waiting
            if e.status_code not in (429, 500, 502, 503, 504) or "quota" in str(e).lower() or attempt == 7:
                raise
            wait = min(60, 2 ** attempt * 2)
            print(f"   {e.status_code} from the API, retry {attempt + 1}/7 in {wait}s", flush=True)
            time.sleep(wait)


def sample(cli, fl, cond, temperature, top_p, model):
    msgs = api_messages(cond["history"])
    trace = []
    for _ in range(3):   # at most two FreshLog tool calls before the action
        for _attempt in range(4):   # an entirely empty reply (0 output tokens) is an API failure, not a choice
            r = _create(cli, model=model, messages=msgs, tools=cond["tools"], temperature=temperature, top_p=top_p)
            m = r.choices[0].message
            calls = m.tool_calls or []
            if calls or (m.content or "").strip():
                break
        trace.append({"content": m.content, "tool_calls": [{"name": c.function.name, "arguments": c.function.arguments}
                                                           for c in calls],
                      "finish_reason": r.choices[0].finish_reason,
                      "usage": r.usage.model_dump() if r.usage else None})
        fl_calls = [c for c in calls if c.function.name in ("latest", "history")]
        if not fl_calls:
            break
        msgs.append({"role": "assistant", "content": m.content or "",
                     "tool_calls": [{"id": c.id, "type": "function",
                                     "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                    for c in fl_calls]})
        for c in fl_calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except ValueError:
                args = {}
            msgs.append({"role": "tool", "tool_call_id": c.id, "content": answer_freshlog_call(fl, c.function.name, args)})
    return trace


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--case")
    ap.add_argument("--cond", help="comma-separated, e.g. A0,B0")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cases", help="case file (default poc/cases.yaml)")
    a = ap.parse_args()
    if a.cases:
        os.environ["POC_CASES"] = a.cases
    os.makedirs(os.path.join(OUT, "raw", a.model), exist_ok=True)
    os.makedirs(os.path.join(OUT, "requests"), exist_ok=True)
    cli = None if a.dry_run else client()
    for case in load_cases():
        if a.case and case["id"] != a.case:
            continue
        fl, root, conds, meta = build_case(case)
        meta["model"] = a.model
        with open(os.path.join(OUT, f"meta_{case['id']}.json"), "w") as fh:
            json.dump(meta, fh, indent=1, default=str)
        # the target file now and every earlier version, for scoring without re-running the replay
        key = case["file"]
        with open(os.path.join(OUT, f"state_{case['id']}.json"), "w") as fh:
            json.dump({"file": key, "current": fl.snapshots[fl.latest[key]["hash"]],
                       "old": [fl.snapshots[v["hash"]] for v in fl.history(key)[:-1] if v["hash"]]}, fh)
        print(f"\n== {case['id']}  labels: {meta['labels']}\n   precheck: {meta['precheck']}")
        for name, cond in conds.items():
            if a.cond and name not in a.cond.split(","):
                continue
            req = {"model": a.model, "messages": api_messages(cond["history"]), "tools": cond["tools"],
                   "temperature": meta["temperature"], "top_p": meta["top_p"]}
            with open(os.path.join(OUT, "requests", f"{case['id']}_{name}.json"), "w") as fh:
                json.dump(req, fh)
            size = sum(len(m.get("content") or "") for m in req["messages"])
            print(f"   {name}: {len(req['messages'])} messages, {size} chars, {len(req['tools'])} tools")
            if a.dry_run:
                continue
            path = os.path.join(OUT, "raw", a.model, f"{case['id']}_{name}.jsonl")
            done = sum(1 for _ in open(path)) if os.path.exists(path) else 0
            todo = range(done, a.n)
            with cf.ThreadPoolExecutor(a.workers) as ex:
                futs = {ex.submit(sample, cli, fl, cond, meta["temperature"], meta["top_p"], a.model): i for i in todo}
                for fut in cf.as_completed(futs):
                    try:
                        rec = {"sample": futs[fut], "trace": fut.result()}
                    except Exception as e:   # keep going; the error is recorded and the sample can be re-run
                        print(f"   {name} sample {futs[fut]} failed: {type(e).__name__}: {str(e)[:200]}")
                        continue
                    with open(path, "a") as fh:
                        fh.write(json.dumps(rec) + "\n")
            print(f"   {name}: {sum(1 for _ in open(path)) if os.path.exists(path) else 0} samples in {path}")


if __name__ == "__main__":
    main()
