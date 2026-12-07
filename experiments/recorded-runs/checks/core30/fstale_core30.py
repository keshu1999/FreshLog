"""Record the stale-edit detector's verdict for each of the 30 review cases.

For each case in cases.csv it runs the detector (../../../../freshlog/fstale/) on the recorded run the case comes
from. The run is found in the detector's downloaded data by configuration and instance, and checked by sha256.
Matching rule, fixed before the labels were saved: the case is flagged when the detector reports a stale event in
that run at the same step as the case's later action (the detector's 0-based step) and on the same file (its
repo-relative path). The verdict is that event's consequence: failed_edit, silent_duplicate_edit or
line_number_after_change. With no such event the verdict is none. Events at other steps of the same file are listed
for reference only.

The committed fstale_verdicts.csv was written on Dec 5, 2026, by the detector at version 8bd65c1, before the label
sheet was saved. The detector's SWE-agent code has not changed since (a later fix touched only its OpenHands parser),
so this script writes the same file. --check compares the two.

From freshlog/, after ./setup.sh (which downloads the recorded runs into data/raw):
  .venv/bin/python ../experiments/recorded-runs/checks/core30/fstale_core30.py --check
"""
import argparse
import csv
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FRESHLOG = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "freshlog"))
VERSION = "8bd65c1"
# The independent study's names for the five configurations, kept so the file matches the sealed one
STUDY_CONFIG = {"ct_raw": "G_RAW", "ct_masking": "G_MASK", "ct_summary": "G_SUM",
                "ct_qwen_raw": "Q_RAW", "ct_qwen_masking": "Q_MASK"}

sys.path.insert(0, FRESHLOG)
import fstale.run as R  # noqa: E402


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def verdicts(cases):
    results, rows = {}, []
    for c in cases:
        ds, tid = c["configuration"], c["instance"]
        if (ds, tid) not in results:
            path = dict(R.list_trajs(ds)).get(tid)
            if path is None:
                sys.exit(f"{c['case']}: run {ds}/{tid} not found under {R.RAW}. Run ./setup.sh first, or pass --raw.")
            if sha256(path) != c["run_sha256"]:
                sys.exit(f"{c['case']}: {path} is not the recorded run the case comes from (sha256 differs)")
            results[(ds, tid)] = R.analyze_one(ds, tid, path)["stale"]
        step = int(c["step"])
        same_file = [e for e in results[(ds, tid)] if e["file"] == c["file"]]
        hits = [e for e in same_file if e["step"] == step]
        rows.append({
            "core_review_id": c["case"],
            "config": STUDY_CONFIG[ds],
            "dataset": ds,
            "later_action_index": step,
            "file": c["file"],
            "fstale_verdict": hits[0]["consequence"] if hits else "none",
            "fstale_stale_type": hits[0]["stale_type"] if hits else "",
            "fstale_fresh_content_visible": hits[0]["fresh_content_visible"] if hits else "",
            "fstale_source_visible": hits[0]["source_visible"] if hits else "",
            "n_events_at_step": len(hits),
            "other_steps_same_file": " ".join(str(e["step"]) for e in same_file if e["step"] != step),
            "fstale_commit": VERSION,
        })
    return rows, len(results)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", default=R.RAW, help="the detector's data folder (default: freshlog/data/raw)")
    ap.add_argument("--out", default=os.path.join(HERE, "out", "fstale_verdicts.csv"))
    ap.add_argument("--check", action="store_true", help="compare the output with the committed fstale_verdicts.csv")
    a = ap.parse_args()
    R.RAW = os.path.abspath(a.raw)
    cases = list(csv.DictReader(open(os.path.join(HERE, "cases.csv"))))
    rows, nruns = verdicts(cases)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} verdicts from {nruns} runs to {a.out}")
    if a.check:
        same = open(a.out, "rb").read() == open(os.path.join(HERE, "fstale_verdicts.csv"), "rb").read()
        print("identical to the committed fstale_verdicts.csv" if same else "DIFFERENT from the committed file")
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
