#!/usr/bin/env python3
"""Export a few recorded Qwen3-32B requests (ct_qwen_masking / Q_MASK) as JSON fixtures for the vLLM smoke test.

Each fixture is the exact request SWE-agent sent at step t (rebuilt with the FreshLog code's poc/prompt.py,
used read-only) plus what was recorded: the prompt token count and the action. On CHTC the smoke test sends the
same request to our vLLM server; if vLLM's prompt_tokens equals the recorded count, our chat template, tool
formatting and tokenizer match the authors' setup.

  python3 make_fixtures.py <selected_raw/Q_MASK dir> <FreshLog code dir> <out dir>
"""
import hashlib
import json
import os
import sys

qdir, partner, out = sys.argv[1:4]
sys.path.insert(0, partner)
from poc.prompt import config, history_at, kept_steps, to_api, tools_from_docs  # noqa: E402


def tokens(step):
    t = (step.get("turn_statistics") or {}).get("tokens") or {}
    return (t.get("raw_input") or 0) + (t.get("cached_input") or 0)


def request(traj, t):
    steps = traj["trajectory"]
    if t == 0:
        msgs = steps[0]["messages"]
        first_asst = next(i for i, m in enumerate(msgs) if m["role"] == "assistant")
        hist, note = msgs[:first_asst], {"base_step": None, "retry_of": None}
    else:
        hist, note = history_at(traj, t)
    cfg = config(traj)
    model = cfg["agent"]["model"]
    return {"messages": to_api(hist), "tools": tools_from_docs(cfg["agent"]["tools"]["command_docs"]),
            "temperature": model["temperature"], "top_p": model["top_p"],
            "max_output_tokens": model["max_output_tokens"], "note": note}


cands = []   # (tokens, file, t) for "normal" queries: the previous step entered the history
trajs = {}
for f in sorted(os.listdir(qdir)):
    if not f.endswith(".traj"):
        continue
    p = os.path.join(qdir, f)
    traj = json.load(open(p))
    trajs[f] = (p, traj)
    steps = traj["trajectory"]
    kept = set(kept_steps(steps))
    for t in range(1, len(steps)):
        if (t - 1) in kept and tokens(steps[t]):
            cands.append((tokens(steps[t]), f, t))

picks = {"step0": ("astropy__astropy-7606.traj", 0)}
mid = min(cands, key=lambda c: abs(c[0] - 12000))
picks["mid"] = (mid[1], mid[2])
longest = max(cands)
picks["long"] = (longest[1], longest[2])

os.makedirs(out, exist_ok=True)
for name, (f, t) in picks.items():
    p, traj = trajs[f]
    req = request(traj, t)
    step = traj["trajectory"][t]
    rec = {"fixture": name, "dataset": "ct_qwen_masking (independent study Q_MASK copy)",
           "instance": f[:-5], "t": t, "traj_sha256": hashlib.sha256(open(p, "rb").read()).hexdigest(),
           "recorded_model": config(traj)["agent"]["model"]["name"],
           "recorded_prompt_tokens": tokens(step), "recorded_action": step.get("action"), **req}
    with open(os.path.join(out, f"{name}.json"), "w") as fh:
        json.dump(rec, fh)
    print(f"{name}: {f[:-5]} t={t} recorded_prompt_tokens={rec['recorded_prompt_tokens']} "
          f"messages={len(req['messages'])} tools={len(req['tools'])} note={req['note']} "
          f"action={str(rec['recorded_action'])[:60]!r}")
