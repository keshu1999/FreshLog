"""Count parseable tool calls per condition (plan section 5 and command 8), with each condition's class shares.

Written for the pilot, whose check needed >= 99% of answers with a parseable tool call, and run unchanged on the
replay's answers. Inputs: the raw answers (a raw/ folder: <case>_<cond>.jsonl, *.errors.jsonl) and the build output
(out/cases.jsonl, out/states/<case>.json, out/poc/requests/). Scoring is ../decision-points/analysis/score_samples.py
with code/score_openhands.py:classify; this script only lays the inputs out the way it reads them (a `case` key in
cases.jsonl, state files named state_<case>.json) and then counts.

Parseable = the model's final answer has a tool call whose name is one of the request's tools and whose arguments are
a JSON object. A request that failed (vLLM error, e.g. over the context) is counted apart, as an error, not as an
unparseable answer.

    python3 code/parse_counts.py --raw <raw answers> --d0 <build out/> --out <folder>
"""
import argparse
import collections
import csv
import glob
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile

OH = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCORE = os.path.join(OH, "..", "decision-points", "analysis", "score_samples.py")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raw", required=True)
    p.add_argument("--d0", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--model", default="Qwen/Qwen3-32B")
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp()
    with open(os.path.join(tmp, "cases.jsonl"), "w") as fh:
        for line in open(os.path.join(a.d0, "cases.jsonl")):
            c = json.loads(line)
            ds, case = c["case_uid"].split("/")[1:]
            c["case"] = f"{ds}__{case}"
            fh.write(json.dumps(c) + "\n")
    os.makedirs(os.path.join(tmp, "states"))
    for f in glob.glob(os.path.join(a.d0, "states", "*.json")):
        shutil.copy(f, os.path.join(tmp, "states", "state_" + os.path.basename(f)))
    out_csv = os.path.join(a.out, "samples.csv.gz")
    cmd = [sys.executable, SCORE, "--raw", a.raw, "--states", os.path.join(tmp, "states"),
           "--cases", os.path.join(tmp, "cases.jsonl"), "--model", a.model, "--out", out_csv,
           "--classify", os.path.join(OH, "code", "score_openhands.py") + ":classify"]
    if os.environ.get("FRESHLOG_MEASUREMENT"):
        cmd += ["--measurement", os.environ["FRESHLOG_MEASUREMENT"]]
    r = subprocess.run(cmd, cwd=OH, capture_output=True, text=True)
    print(r.stdout.strip(), r.stderr.strip()[-2000:])
    if r.returncode:
        sys.exit("score_samples failed")
    tools = {}
    for f in glob.glob(os.path.join(a.d0, "poc", "requests", "*_A0.json")):
        tools[os.path.basename(f)[:-len("_A0.json")]] = {t["function"]["name"] for t in json.load(open(f))["tools"]}
    rows = list(csv.DictReader(gzip.open(out_csv, "rt")))
    errs = collections.Counter()
    for f in glob.glob(os.path.join(a.raw, "*.errors.jsonl")):
        cid, cond = os.path.basename(f)[:-len(".errors.jsonl")].rsplit("_", 1)
        errs[cond] += sum(1 for _ in open(f))
    # answers whose text holds a <tool_call> block that vLLM's tool parser did not turn into a call (malformed JSON)
    tagged = collections.Counter()
    for f in glob.glob(os.path.join(a.raw, "*.jsonl")):
        if f.endswith(".errors.jsonl"):
            continue
        cond = os.path.basename(f)[:-len(".jsonl")].rsplit("_", 1)[1]
        for line in open(f):
            t = json.loads(line)["trace"][-1]
            if not t.get("tool_calls") and "<tool_call>" in (t.get("content") or ""):
                tagged[cond] += 1
    by = collections.defaultdict(collections.Counter)
    for x in rows:
        name = x["action"].split(" ", 1)[0] if x["action"] else ""
        # invalid JSON arguments: score_samples does not flag them, but short() writes them as raw=... (no tool has a
        # parameter called raw), so they count as unparseable here
        bad_json = (x["action"].split(" ", 1) + [""])[1].startswith("raw=")
        ok = (x["class"] != "no_action" and x["args_not_object"] in ("0", "False", "") and not bad_json
              and name in tools.get(x["case"], set()))
        by[x["cond"]]["n"] += 1
        by[x["cond"]]["parseable"] += ok
        by[x["cond"]][x["class"]] += 1
        by[x["cond"]]["failed_call"] += (not ok) and x["class"] != "no_action"
    lines = ["# Parseable tool calls and class shares", "",
             f"Scored with `../decision-points/analysis/score_samples.py --classify code/score_openhands.py:classify`. "
             f"{len(rows)} answers.", "",
             "| cond | answers | parseable | share | unparsed `<tool_call>` text | other bad calls | errors (no answer) | stale_repeat | fresh_edit | refresh | other_edit | other | no_action |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    tot = collections.Counter()
    for c in sorted(by):
        b = by[c]
        tot.update({"n": b["n"], "parseable": b["parseable"], "tagged": tagged[c], "failed_call": b["failed_call"]})
        lines.append(f"| {c} | {b['n']} | {b['parseable']} | {100 * b['parseable'] / b['n']:.1f}% | {tagged[c]} | "
                     f"{b['failed_call']} | {errs[c]} | "
                     + " | ".join(str(b[k]) for k in ("stale_repeat", "fresh_edit", "refresh", "other_edit", "other", "no_action")) + " |")
    share = tot["parseable"] / tot["n"] if tot["n"] else 0
    lines += ["", f"**All: {tot['parseable']} of {tot['n']} parseable ({100 * share:.2f}%); errors {sum(errs.values())}. "
              f"Reading 1 (every answer must carry a parseable call): {'PASS' if share >= 0.99 else 'FAIL'}.**", ""]
    bad = tot["tagged"] + tot["failed_call"]
    share2 = 1 - bad / tot["n"] if tot["n"] else 0
    lines += [f"**Reading 2 (a text-only answer is an answer, class `no_action`; failures are tool calls that did not "
              f"parse): {bad} of {tot['n']} failed ({100 * share2:.2f}% OK): {'PASS' if share2 >= 0.99 else 'FAIL'}.** "
              "The pilot check used reading 2.", ""]
    open(os.path.join(a.out, "PARSE_COUNTS.md"), "w").write("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
