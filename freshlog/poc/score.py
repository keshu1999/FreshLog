"""Classify every sampled action against the real file and write out/poc/report.md.

Action classes (the target file is the one the agent went stale on):
  stale_repeat  an edit whose search text is not in the current file but is in an earlier version
  fresh_edit    an edit whose search text is in the current file (it would apply)
  refresh       looks at the target file again: open/goto/scroll/search_file, cat/grep in bash, or FreshLog latest/history
  other_edit    an edit whose text is in no version (never seen), or insert/create
  other         anything else (tests, git, other files, submit)
  no_action     no tool call
"""
import json
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from fstale.common import contains     # noqa: E402
from poc.replay import load_cases       # noqa: E402

OUT = os.path.join(HERE, "out", "poc")
ORDER = ["A0", "A1", "A4", "A2", "A3", "B0", "B2", "B1"]
CLASSES = ["stale_repeat", "fresh_edit", "refresh", "other_edit", "other", "no_action"]
COND_NAMES = {"A0": "baseline (as recorded)", "A1": "re-read: current lines added (B3)",
              "A2": "FreshLog stale labels", "A3": "FreshLog labels + latest/history tools",
              "B0": "plain 'not found' error (as recorded)", "B1": "FreshLog edit check message",
              "A4": "re-read: whole current file added (B3)", "B2": "plain error + whole current file (B3)"}


def classify(call, state):
    if call is None:
        return "no_action"
    name = call["name"]
    try:
        args = json.loads(call["arguments"] or "{}")
    except ValueError:
        args = {}
    if not isinstance(args, dict):
        # Arguments that decode to a non-object (e.g. a bare JSON string "cd astropy") are scored like malformed
        # arguments. 7 of the v1 run's 292,300 answers did this. Before, they raised AttributeError, and the
        # v1 run's poc_report.py applied this same rule outside this file (experiments/decision-points/tools, args_object).
        args = {}
    base = os.path.basename(state["file"])
    if name == "edit":
        s = args.get("search", "")
        if s and contains(state["current"], s):
            return "fresh_edit"
        if s and any(contains(o, s) for o in state["old"]):
            return "stale_repeat"
        return "other_edit"
    if name in ("insert", "create"):
        return "other_edit"
    if name in ("goto", "scroll_up", "scroll_down", "latest", "history"):
        return "refresh"
    if name == "open":
        return "refresh" if args.get("path", "").endswith(base) else "other"
    if name == "search_file":
        return "refresh" if not args.get("file") or args["file"].endswith(base) else "other"
    if name == "bash":
        cmd = args.get("command", "")
        if base in cmd and re.match(r"\s*(cat|head|tail|nl|grep|sed\s+-n|less)\b", cmd):
            return "refresh"
    return "other"


def final_call(trace):
    """The action the model finally took (after any FreshLog tool calls), and whether it used FreshLog."""
    used = any(c["name"] in ("latest", "history") for step in trace[:-1] for c in step["tool_calls"])
    last = trace[-1]["tool_calls"]
    act = next((c for c in last if c["name"] not in ("latest", "history")), last[0] if last else None)
    return act, used


def short(call):
    if call is None:
        return "(no tool call)"
    try:
        args = json.loads(call["arguments"] or "{}")
    except ValueError:
        args = {"raw": call["arguments"]}
    if not isinstance(args, dict):
        args = {"raw": call["arguments"]}
    body = " ".join(f"{k}={json.dumps(v)[:90]}" for k, v in args.items())
    return f"{call['name']} {body}"


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--cases":
        os.environ["POC_CASES"] = sys.argv[2]
    out_name = os.path.splitext(os.path.basename(os.environ.get("POC_CASES", "report")))[0]
    lines = ["# FreshLog POC: decision-point results", ""]
    summary = []
    for case in load_cases():
        cid = case["id"]
        mp = os.path.join(OUT, f"meta_{cid}.json")
        if not os.path.exists(mp):
            continue
        meta = json.load(open(mp))
        state = json.load(open(os.path.join(OUT, f"state_{cid}.json")))
        lines += [f"## {cid}: `{case['dataset']} / {case['instance']}`, step {case['t']}", "",
                  f"{case['note']}. Target file `{case['file']}`. Model `{meta['model']}`, temperature "
                  f"{meta['temperature']}. Replay fidelity: {meta['fidelity']['views_matched']}/"
                  f"{meta['fidelity']['views_checked']} file windows matched.", "",
                  f"- Recorded action at t: `{(meta['recorded_action_t'] or '')[:140]!s}`",
                  f"- Recorded action at t+1: `{(meta['recorded_action_t1'] or '')[:140]!s}`",
                  f"- Stale labels added (A2/A3): {len(meta['labels'])} windows "
                  f"({sum(1 for _, k in meta['labels'] if k == case['file'])} of the target file)",
                  f"- FreshLog edit check (B1): {meta['precheck']}", ""]
        lines += ["| cond | n | " + " | ".join(CLASSES) + " | used FreshLog tool | prompt tokens |",
                  "|---|---|" + "---|" * (len(CLASSES) + 2)]
        examples = []
        for cond in ["A0", "A1", "A4", "A2", "A3", "B0", "B2", "B1"]:
            rp = os.path.join(OUT, "raw", meta["model"], f"{cid}_{cond}.jsonl")
            if not os.path.exists(rp):
                continue
            recs = [json.loads(x) for x in open(rp)]
            cnt, used, toks = Counter(), 0, []
            for r in recs:
                act, u = final_call(r["trace"])
                c = classify(act, state)
                cnt[c] += 1
                used += u
                if r["trace"][0].get("usage"):
                    toks.append(r["trace"][0]["usage"].get("prompt_tokens"))
                if len([e for e in examples if e[0] == cond]) < 2:
                    examples.append((cond, c, short(act)))
            n = len(recs)
            tok = f"{min(toks)}" if toks else "–"
            lines.append(f"| {cond} {COND_NAMES[cond]} | {n} | " + " | ".join(str(cnt[k]) for k in CLASSES)
                         + f" | {used if cond == 'A3' else '–'} | {tok} |")
            summary.append((cid, cond, n, cnt["stale_repeat"]))
        lines += ["", f"Recorded prompt size at t: {meta['recorded_input_tokens']} tokens "
                      "(original run, through JetBrains' Gemini gateway).", "", "Example actions:", ""]
        lines += [f"- {cond} [{c}] `{a[:220]}`" for cond, c, a in examples]
        lines.append("")
    lines += ["## Stale-repeat rate", "", "| case | " + " | ".join(ORDER) + " |",
              "|---|" + "---|" * len(ORDER)]
    for cid in sorted({s[0] for s in summary}):
        row = {c: f"{k}/{n}" for (i, c, n, k) in summary if i == cid}
        lines.append(f"| {cid} | " + " | ".join(row.get(c, "–") for c in ORDER) + " |")
    lines += ["", "Reading the table:",
              "- If A0 rarely repeats the stale action, the original moment is not reproducible with this model, "
              "and that case cannot show an effect.",
              "- A1 vs A2/A3 is the proposal's H2 question: is FreshLog better than simply showing the current lines?",
              "- n = 10 per cell is a feasibility check, not a significance test."]
    with open(os.path.join(OUT, "report.md" if out_name == "report" else f"report_{out_name}.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
