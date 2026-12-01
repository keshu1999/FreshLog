#!/usr/bin/env python3
"""Score and compare the POC samples from CHTC (runs on the Mac: it only reads JSON, never runs recorded commands).

  python3 tools/poc_report.py --inputs poc_inputs.tgz \
      --raw poc_raw_1.tgz poc_raw_2.tgz ... --out <report folder>

Every sampled action is classified with the FreshLog score.py (commit 33dd8b3: final_call + classify) against the
rebuilt real file (state_<case>.json): stale_repeat, fresh_edit, refresh, other_edit, other, no_action.
Main analysis = cases whose stale_check.valid_stale is true (the failed text is missing from the current file and present
in an older version) AND whose replay rebuilt every window of the target file (fidelity target_matched == target_views).
Comparisons are paired by case: per case, rate(cond X) - rate(cond Y); the mean over cases with a 95% bootstrap interval
(10,000 resamples of cases, seed 0) and how many cases went up / down / stayed.
Writes report.md, per_case.csv, pooled.csv, contrasts.csv and samples.csv (one row per sample) in --out.
"""
import argparse
import csv
import io
import json
import os
import random
import sys
import tarfile
from collections import Counter, defaultdict

MT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONDS = ["A0", "A1", "A4", "A2", "A3", "B0", "B3", "B4", "B1", "B2"]
NAMES = {"A0": "query at t, as recorded", "A1": "+ current lines of the changed region", "A4": "+ whole current file",
         "A2": "+ FreshLog stale labels", "A3": "+ labels and FreshLog latest/history tools",
         "B0": "retry, recorded error (with whitespace hint)", "B3": "B0 without the whitespace hint",
         "B4": "'not in the current version' + 'open the file' (B1 minus provenance)",
         "B1": "FreshLog edit check (with version provenance)", "B2": "recorded error + whole current file"}
CLASSES = ["stale_repeat", "fresh_edit", "refresh", "other_edit", "other", "no_action"]
CONTRASTS = [("B3", "B0", "removing the misleading hint"), ("B4", "B3", "saying 'not in the current version, open it'"),
             ("B1", "B4", "adding FreshLog's version provenance"), ("B1", "B0", "FreshLog check vs recorded error (total)"),
             ("B2", "B0", "showing the whole current file"), ("B1", "B2", "FreshLog check vs whole current file"),
             ("A2", "A0", "FreshLog stale labels"), ("A3", "A0", "labels + FreshLog tools"),
             ("A1", "A0", "current region re-read"), ("A4", "A0", "whole file re-read"), ("A2", "A1", "labels vs region re-read")]


def load_partner_score(tar_path):
    """Import score.py from the exact commit snapshot (pure Python)."""
    import tempfile
    d = tempfile.mkdtemp(prefix="fm_")
    with tarfile.open(tar_path) as tf:
        tf.extractall(d, filter="data")
    sys.path.insert(0, d)
    import poc.score as score   # noqa: E402
    return score


def read_tree(paths):
    """{relative path: bytes} for files inside .tgz archives or folders."""
    files = {}
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in names:
                    if n.startswith("._"):
                        continue
                    fp = os.path.join(root, n)
                    files[os.path.relpath(fp, p)] = open(fp, "rb").read()
        else:
            with tarfile.open(p) as tf:
                for m in tf.getmembers():
                    if m.isfile() and not os.path.basename(m.name).startswith("._"):   # macOS tar metadata, not data
                        files[m.name] = tf.extractfile(m).read()
    return files


def args_object(call):
    """classify() and short() in score.py assume a call's arguments decode to a JSON object. In Step 6 (2026-11-07) 7 of 292,300
    answers were bash calls whose arguments were a bare JSON string (e.g. "\\"cd astropy/timeseries/tests\\""), and
    classify() raised AttributeError on them. Score those exactly like its own malformed-arguments case (ValueError ->
    arguments {}), without changing score.py, and flag them. Returns (call to score, flagged)."""
    if call is None:
        return call, False
    try:
        a = json.loads(call["arguments"] or "{}")
    except ValueError:
        return call, False
    if isinstance(a, dict):
        return call, False
    return dict(call, arguments="{}"), True


def error_reason(msg):
    if "maximum context length" in msg:
        return "prompt longer than the model's context limit"
    return msg[:120]


def boot_ci(diffs, reps=10000, seed=0):
    if not diffs:
        return None, None
    rnd = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rnd.choice(diffs) for _ in range(n)) / n for _ in range(reps))
    return means[int(0.025 * reps)], means[int(0.975 * reps) - 1]


def pct(x):
    return "–" if x is None else f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", required=True, help="poc_inputs.tgz from Step 5 (or its extracted folder)")
    ap.add_argument("--raw", nargs="+", required=True, help="poc_raw_<k>.tgz from Step 6 (or folders)")
    ap.add_argument("--partner-tar", default=os.path.join(MT, "pipeline", "05_poc", "freshlog-measurement-33dd8b3.tar"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--include-imperfect-replay", action="store_true")
    a = ap.parse_args()
    score = load_partner_score(a.partner_tar)
    inp = read_tree([a.inputs])
    get = lambda name: next((v for k, v in inp.items() if k.endswith("/" + name) or k == name), None)
    status = {}
    for line in get("build_status.jsonl").decode().splitlines():
        r = json.loads(line)
        status[r["case"]] = r
    import yaml
    cases_meta = {c["id"]: c for c in yaml.safe_load(get("cases_all.yaml").decode())}
    raw = read_tree(a.raw)
    samples = defaultdict(list)   # (case, cond) -> [record]
    plans = []
    for k, v in raw.items():
        base = os.path.basename(k)
        if base.startswith("plan_shard"):
            plans.append(json.loads(v))
        elif base.endswith(".jsonl") and not base.endswith(".errors.jsonl"):
            cid, cond = base[:-6].rsplit("_", 1)
            samples[(cid, cond)] += [json.loads(x) for x in v.decode().splitlines() if x.strip()]
    errors = Counter()            # (reason, cond) -> failed samples
    error_blocks = Counter()      # (reason, cond) -> case-condition blocks with at least one failure
    for k, v in raw.items():
        if k.endswith(".errors.jsonl"):
            cond = os.path.basename(k)[:-len(".errors.jsonl")].rsplit("_", 1)[1]
            recs = [json.loads(x) for x in v.decode().splitlines() if x.strip()]
            for reason in {error_reason(r.get("error", "")) for r in recs}:
                error_blocks[(reason, cond)] += 1
            for r in recs:
                errors[(error_reason(r.get("error", "")), cond)] += 1

    rows, per, flagged = [], {}, 0
    for (cid, cond), recs in sorted(samples.items()):
        st = json.loads(get(f"state_{cid}.json"))
        cnt = Counter()
        for r in recs:
            act, used = score.final_call(r["trace"])
            act_s, odd = args_object(act)
            flagged += odd
            c = score.classify(act_s, st)
            cnt[c] += 1
            u = r["trace"][0].get("usage") or {}
            action = (f"{act['name']} (arguments not a JSON object) {act['arguments']}" if odd else score.short(act_s))
            rows.append({"case": cid, "cond": cond, "sample": r["sample"], "seed": r.get("seed"), "class": c,
                         "used_freshlog_tool": used, "action": action[:300], "args_not_object": odd,
                         "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens")})
        per[(cid, cond)] = {"n": len(recs), **{c: cnt[c] for c in CLASSES}}

    def eligible(cid):
        s = status.get(cid) or {}
        f, chk = s.get("fidelity") or {}, s.get("stale_check") or {}
        full = f.get("target_views") and f.get("target_matched") == f.get("target_views")
        return bool(chk.get("valid_stale")) and (full or a.include_imperfect_replay)

    cids = sorted({c for c, _ in per})
    main_cases = [c for c in cids if eligible(c)]
    rate = lambda cid, cond, cls: (per[(cid, cond)][cls] / per[(cid, cond)]["n"]) if per.get((cid, cond), {}).get("n") else None

    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "samples.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["case"]); w.writeheader(); w.writerows(rows)
    with open(os.path.join(a.out, "per_case.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["case", "dataset", "source", "stale_type", "in_main_analysis", "cond", "n"] + CLASSES)
        for (cid, cond), p in sorted(per.items()):
            cm = cases_meta.get(cid, {})
            w.writerow([cid, cm.get("dataset"), cm.get("source"), cid.split("-")[0], eligible(cid), cond, p["n"]] + [p[c] for c in CLASSES])

    pooled, contrasts = [], []
    for cond in CONDS:
        cs = [c for c in main_cases if (c, cond) in per]
        if not cs:
            continue
        row = {"cond": cond, "cases": len(cs), "samples": sum(per[(c, cond)]["n"] for c in cs)}
        for cls in CLASSES:
            row[cls] = sum(rate(c, cond, cls) for c in cs) / len(cs)
        pooled.append(row)
    for x, y, what in CONTRASTS:
        for cls in ("stale_repeat", "refresh", "fresh_edit"):
            cs = [c for c in main_cases if (c, x) in per and (c, y) in per]
            diffs = [rate(c, x, cls) - rate(c, y, cls) for c in cs]
            lo, hi = boot_ci(diffs)
            contrasts.append({"contrast": f"{x} - {y}", "meaning": what, "class": cls, "cases": len(cs),
                              "mean_diff": sum(diffs) / len(diffs) if diffs else None, "ci_low": lo, "ci_high": hi,
                              "up": sum(d > 1e-9 for d in diffs), "down": sum(d < -1e-9 for d in diffs),
                              "same": sum(abs(d) <= 1e-9 for d in diffs)})
    for name, data in (("pooled.csv", pooled), ("contrasts.csv", contrasts)):
        with open(os.path.join(a.out, name), "w", newline="") as fh:
            if data:
                w = csv.DictWriter(fh, fieldnames=list(data[0])); w.writeheader(); w.writerows(data)

    L = ["# FreshLog POC on Qwen3-32B: decision-point results", ""]
    model = plans[0]["model"] if plans else "?"
    nn = sorted({p["n"] for p in plans}) if plans else []
    L += [f"Model `{model}` served by vLLM 0.8.5.post1 on CHTC (the Step 4 Phase B settings, thinking off), "
          f"n = {nn} samples per case and condition, one seed per sample.",
          f"Cases built: {sum(1 for s in status.values() if s['ok'])} of {len(status)}; sampled: {len(cids)}; "
          f"**main analysis: {len(main_cases)}** (a valid stale moment and a perfect rebuild of the target file).",
          f"Samples scored: {len(rows)}. Sampling errors: {sum(errors.values())}" +
          ("".join(f"; {n} in {cond} ({error_blocks[(reason, cond)]} cases): {reason}"
                   for (reason, cond), n in sorted(errors.items())) if errors else "") + ".",
          f"Answers whose tool-call arguments were not a JSON object (scored as the FreshLog malformed-arguments case): {flagged}.",
          "Comparisons pair each case with itself and use only cases that have both conditions, so a condition that "
          "failed for a case drops that case from its comparisons.", ""]
    L += ["## Rates per condition (main analysis; each case weighs the same)", "",
          "| cond | what the model sees | cases | samples | " + " | ".join(CLASSES) + " |", "|---|---|---|---|" + "---|" * len(CLASSES)]
    for r in pooled:
        L.append(f"| {r['cond']} | {NAMES[r['cond']]} | {r['cases']} | {r['samples']} | " + " | ".join(pct(r[c]) for c in CLASSES) + " |")
    L += ["", "## Paired comparisons (per case: rate in X minus rate in Y; mean over cases, 95% bootstrap interval)", "",
          "| X - Y | what changes | class | cases | mean diff | 95% CI | cases up / down / same |", "|---|---|---|---|---|---|---|"]
    for c in contrasts:
        if c["cases"]:
            L.append(f"| {c['contrast']} | {c['meaning']} | {c['class']} | {c['cases']} | {pct(c['mean_diff'])} | "
                     f"[{pct(c['ci_low'])}, {pct(c['ci_high'])}] | {c['up']} / {c['down']} / {c['same']} |")
    L += ["", "## Per case: stale-repeat rate", "", "| case | dataset | in main | " + " | ".join(CONDS) + " |",
          "|---|---|---|" + "---|" * len(CONDS)]
    for cid in cids:
        L.append(f"| {cid} | {cases_meta.get(cid, {}).get('dataset', '')} | {'yes' if cid in main_cases else 'no'} | " +
                 " | ".join(f"{per[(cid, c)]['stale_repeat']}/{per[(cid, c)]['n']}" if (cid, c) in per else "–" for c in CONDS) + " |")
    L += ["", "Reading the tables:",
          "- stale_repeat = an edit whose text is in an older version but not the current file (the stale mistake again).",
          "- B0 -> B3 -> B4 -> B1 changes one thing at a time: hint removed, 'not in the current version, open it' added, "
          "FreshLog's version provenance added.",
          "- A case where A0 (or B0) never repeats the stale action cannot show a reduction; see the per-case table.",
          "- Classification is the FreshLog score.py, unchanged; cases come from the FreshLog detector and screening rules (see the build report)."]
    open(os.path.join(a.out, "report.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L[:40]))
    print(f"\nwrote {a.out}/report.md, per_case.csv, pooled.csv, contrasts.csv, samples.csv")


if __name__ == "__main__":
    main()
