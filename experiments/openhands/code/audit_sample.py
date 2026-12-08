"""Draw the R1 validation sample (AUDIT_PROTOCOL.md "Validation sample") and build the blind sheets for the auditor.

Frozen detector: fstale @ 8bd65c1 (the one R1 ran with), adapter code/oh_adapter.py. Per dataset, uniformly at
random within each stratum, seed 0:
  failed_edit_flag           60   stale S1/S2/S3, consequence failed_edit
  duplicate_flag             40   consequence silent_duplicate_edit (all if fewer)
  line_number_flag           20   consequence line_number_after_change (all if fewer)
  unflagged_failed_edit      20   str_replace_editor edit that failed, no flag at that step
  unflagged_successful_edit  20   str_replace that succeeded, no flag at that step
  unflagged_shell_write      20   shell command writing a file the agent had seen, no flag at that step
  s3q_flag                   10   EXTRA, not in the protocol: S3? flags (tentative), audited as their own stratum to
                                  settle the whitespace question that the development audit raised. Never pooled with the protocol strata.

Writes to --dest/<dataset>/:
  sheet.csv        blind: case, traj_id, step, file, what_the_agent_did + the auditor's columns. Stratum and detector
                   verdict are NOT in it, and the order is shuffled.
  key.csv          stratum, detector verdict, frame_size, inclusion_prob, r1_inclusion_prob. Do not open before the
                   audit is done.
  AUDIT.csv        the audit's columns, prefilled except the auditor's verdict (merge the sheet in afterwards)
  cases/<case>.md  evidence pages (as in the development audit)
  frames.json      stratum sizes N_c and audited n_c (for the estimators)

    python3 code/audit_sample.py --r1 R1 --dest <audit folder> --scale 0.5     (the audit used --scale 0.5)
"""
import argparse
import csv
import glob
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from case_pages import context_md, events_of   # noqa: E402
from oh_adapter import _fstale   # noqa: E402

R1 = None   # set by --r1: the folder flag_report.py wrote (out/<tag>/raw/ and <dataset>/sampling.csv)
DATASETS = {"swe_rebench_oh": "swe_rebench_oh_strat5000", "swegym_oh": "swegym_oh_all"}
SIZES = {"failed_edit_flag": 60, "duplicate_flag": 40, "line_number_flag": 20, "unflagged_failed_edit": 20,
         "unflagged_successful_edit": 20, "unflagged_shell_write": 20, "s3q_flag": 10}
SHEET = ["case", "traj_id", "step", "file", "what_the_agent_did", "verdict", "other_cause", "reason", "evidence_steps"]
HELP = ("verdict: stale_reliance / not_reliance / ambiguous / not_stale_other_cause (then other_cause: non_unique / "
        "whitespace / never_seen / other). reason: one sentence. evidence_steps: the steps that show it. Judge from "
        "cases/<case>.md and the raw run if needed. Some cases are failed edits, some successful edits, some shell writes: "
        "for those, the question is whether the action relied on text that had changed since the agent saw it.")
AUDIT_COLS = ["audit_id", "audit_type", "detector_tag", "traj_id", "task_id", "step", "file", "r1_stratum",
              "r1_inclusion_prob", "stratum", "frame_size", "inclusion_prob", "detector_verdict", "auditor",
              "auditor_tuned_this_detector", "verdict", "other_cause", "reason", "evidence_steps", "second_reviewer_verdict"]


def frames_for(ds, tag, parse):
    src = os.path.join(R1, "out", tag)
    raw = os.path.join(src, "raw", ds)
    stale = [json.loads(x) for x in open(os.path.join(src, "det", "stale.jsonl"))]
    flagged_steps = {(s["traj_id"], s["step"]) for s in stale}
    fr = {k: [] for k in SIZES}
    for s in stale:
        k = ("s3q_flag" if s["stale_type"] == "S3?" else
             {"failed_edit": "failed_edit_flag", "silent_duplicate_edit": "duplicate_flag",
              "line_number_after_change": "line_number_flag"}.get(s["consequence"]))
        if k:
            fr[k].append((s["traj_id"], s["step"], s["file"], s))
    files = sorted(f for f in glob.glob(os.path.join(raw, "*.json")) if not f.endswith("results.json"))
    for i, f in enumerate(files):
        tid = os.path.basename(f)[:-5]
        for e in events_of(parse, raw, tid):
            if (tid, e["step"]) in flagged_steps:
                continue
            ed = e.get("edit")
            if e["cmd"].startswith("sre_") and ed and ed.get("op") in ("replace", "insert", "create", "undo"):
                if ed.get("status") != "ok":
                    fr["unflagged_failed_edit"].append((tid, e["step"], e["file"], None))
                elif ed.get("op") == "replace":
                    fr["unflagged_successful_edit"].append((tid, e["step"], e["file"], None))
            sh = e.get("shell") or {}
            if sh.get("targets"):
                fr["unflagged_shell_write"].append((tid, e["step"], sh["targets"][0], None))
        if (i + 1) % 1000 == 0:
            print(f"  [{ds}] {i + 1}/{len(files)} runs scanned", file=sys.stderr)
        events_of.__defaults__[0].clear()   # the memo would hold every run; keep memory flat
    return raw, fr


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--dest", required=True)
    p.add_argument("--r1", required=True, help="the folder flag_report.py wrote")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--scale", type=float, default=1.0, help="multiply every stratum size (e.g. 0.5 if the team halves it)")
    a = p.parse_args(argv)
    global R1
    R1 = a.r1
    _fstale()
    from fstale.parse_openhands import parse
    for ds, tag in DATASETS.items():
        r1p = {r["traj_id"]: r for r in csv.DictReader(open(os.path.join(R1, ds, "sampling.csv")))}
        raw, fr = frames_for(ds, tag, parse)
        rng = random.Random(a.seed)
        picks, frames = [], {}
        for k, size in SIZES.items():
            pool = sorted(fr[k], key=lambda x: (x[0], x[1]))
            n = min(len(pool), max(1, round(size * a.scale)) if pool else 0)
            take = rng.sample(pool, n)
            frames[k] = {"frame_size": len(pool), "audited": n, "target": round(size * a.scale)}
            picks += [(k, len(pool), n) + t for t in take]
        rng.shuffle(picks)
        out = os.path.join(a.dest, ds)
        os.makedirs(os.path.join(out, "cases"), exist_ok=True)
        with open(os.path.join(out, "sheet.csv"), "w", newline="") as sh, \
                open(os.path.join(out, "key.csv"), "w", newline="") as kh, \
                open(os.path.join(out, "AUDIT.csv"), "w", newline="") as ah:
            ws, wk, wa = csv.writer(sh), csv.writer(kh), csv.writer(ah)
            sh.write(f"# {HELP}\n")
            ws.writerow(SHEET)
            wk.writerow(["case", "stratum", "detector_verdict", "stale_type", "consequence", "frame_size", "inclusion_prob",
                         "r1_inclusion_prob", "r1_stratum"])
            wa.writerow(AUDIT_COLS)
            for i, (k, N, n, tid, step, file, s) in enumerate(picks, 1):
                case = f"{ds}-v{i:03d}"
                evs = events_of(parse, raw, tid)
                ev = next(e for e in evs if e["step"] == step)
                ws.writerow([case, tid, step, file, ev["action"][:300].replace("\n", "\\n"), "", "", "", ""])
                r = r1p[tid]
                r1_stratum = f"{r['resolved']}|{r['len_bin']}|{r['group']}" if r["len_bin"] else "whole dataset"
                verdict = (f"stale {s['stale_type']} {s['consequence']}" if s else
                           "not_flagged " + ",".join(ev.get("flags") or []))
                wk.writerow([case, k, verdict, (s or {}).get("stale_type", ""), (s or {}).get("consequence", ""), N,
                             f"{n / N:.6f}", r["inclusion_prob"], r1_stratum])
                wa.writerow([case, "validation", "fstale@8bd65c1+oh_adapter", tid, "", step, file, r1_stratum,
                             r["inclusion_prob"], k, N, f"{n / N:.6f}", verdict, "", "", "", "", "", "", ""])
                with open(os.path.join(out, "cases", case + ".md"), "w") as fh:
                    fh.write(context_md(case, tid, evs, step, file))
                events_of.__defaults__[0].clear()
        json.dump({"dataset": ds, "seed": a.seed, "scale": a.scale, "detector": "fstale@8bd65c1", "strata": frames},
                  open(os.path.join(out, "frames.json"), "w"), indent=1)
        print(f"[{ds}] {len(picks)} cases: " + ", ".join(f"{k} {v['audited']}/{v['frame_size']}" for k, v in frames.items()))


if __name__ == "__main__":
    main()
