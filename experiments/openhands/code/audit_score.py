"""Score the blind validation audit of the OpenHands detector (plans/AUDIT_PROTOCOL.md).

1. Merges each dataset's sheet.csv (the auditor's labels) into the prefilled AUDIT.csv: auditor, verdict,
   other_cause, reason and evidence_steps are copied verbatim. No label is changed. second_reviewer_verdict stays empty
   (no second review was run on this audit).
2. Scores it per stratum (key.csv, frames.json):
   y = 1 if the verdict is stale_reliance. Primary: ambiguous -> 0. Sensitivity bound: ambiguous -> 1.
   w_i = 1 / (pi_R1 * n_c / N_c); T = sum w y; N_hat = N_c / pi_R1 (every R1 run has the same pi_R1); p = T / N_hat.
   - swegym_oh is Case A (R1 = all 6,055 runs, pi_R1 = 1): Wilson 95% with the finite-population correction.
   - swe_rebench_oh is Case B (R1 = 5,000 of 67,074 runs, equal pi_R1 = 0.0745). Its R1 strata (resolved x length x
     repo) number 2,907, of which 2,107 hold one run, so the protocol's small-strata rule applies ("fewer than 2 primary
     sampling units in an R1 stratum: no interval of its own") and no merge rule was fixed before the audit. So the
     script prints no interval of its own for it. It prints the Wilson interval on the unweighted share (with FPC over
     the R1 flags), the other method the coverage simulation validated for equal R1 probabilities. That interval was
     chosen after the audit and is the one reported.
   Strata with n_c = N_c (every flag audited) get the exact count and no interval. Strata with fewer than 10 distinct
   trajectories behind their audited flags get no interval. The S3? stratum is reported apart and never pooled.
   Unflagged strata give miss rates inside those strata only.

    python3 code/audit_score.py --dir <audit folder> > <audit folder>/score.txt
"""
import argparse
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "decision-points", "analysis"))
from analysis_v2.audit_estimates import wilson   # noqa: E402

DATASETS = ("swe_rebench_oh", "swegym_oh")
FLAGGED = ("failed_edit_flag", "duplicate_flag", "line_number_flag")
UNFLAGGED = ("unflagged_failed_edit", "unflagged_successful_edit", "unflagged_shell_write")
APART = ("s3q_flag",)
VERDICTS = ("stale_reliance", "not_reliance", "ambiguous", "not_stale_other_cause")


def read_sheet(p):
    return list(csv.DictReader([l for l in open(p, newline="") if not l.startswith("#")]))


def merge(d):
    sheet = {r["case"]: r for r in read_sheet(os.path.join(d, "sheet.csv"))}
    p = os.path.join(d, "AUDIT.csv")
    rows = list(csv.DictReader(open(p, newline="")))
    cols = list(rows[0].keys())
    assert set(sheet) == {r["audit_id"] for r in rows}, "sheet and AUDIT.csv cases differ"
    for r in rows:
        s = sheet[r["audit_id"]]
        assert (s["traj_id"], s["step"]) == (r["traj_id"], r["step"]), r["audit_id"]
        assert s["verdict"] in VERDICTS and s["reason"].strip(), r["audit_id"]
        r.update(auditor="blind auditor", auditor_tuned_this_detector="no", verdict=s["verdict"],
                 other_cause=s["other_cause"], reason=s["reason"], evidence_steps=s["evidence_steps"])
    with open(p, "w", newline="") as fh:
        w = csv.DictWriter(fh, cols)
        w.writeheader()
        w.writerows(rows)
    return rows


def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def score(d, ds, rows):
    key = {r["case"]: r for r in csv.DictReader(open(os.path.join(d, "key.csv"), newline=""))}
    frames = json.load(open(os.path.join(d, "frames.json")))["strata"]
    by = collections.defaultdict(list)
    for r in rows:
        k = key[r["audit_id"]]
        assert k["stratum"] == r["stratum"]
        by[k["stratum"]].append(r)
    pi1 = {float(r["r1_inclusion_prob"]) for r in rows}
    assert len(pi1) == 1, "unequal R1 probabilities: this script handles equal ones only"
    pi1 = pi1.pop()
    case = "A (R1 = whole dataset)" if pi1 == 1 else f"B (R1 sample, equal pi_R1 = {pi1:.4f})"
    print(f"\n## {ds}: Case {case}\n")
    print("| stratum | audited n / frame N | distinct runs | sum of weights | stale | not reliance | ambiguous | "
          "other cause (kind) | primary (amb = 0) | sensitivity (amb = 1) | est. true count (primary) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    notes = []
    for s in FLAGGED + UNFLAGGED + APART:
        fr = frames[s]
        N, n = fr["frame_size"], fr["audited"]
        rs = by.get(s, [])
        assert len(rs) == n
        if not n:
            print(f"| {s} | 0 / {N} | | | | | | | no cases | | |")
            continue
        c = collections.Counter(r["verdict"] for r in rs)
        oc = collections.Counter(r["other_cause"] for r in rs if r["verdict"] == "not_stale_other_cause")
        runs = len({r["traj_id"] for r in rs})
        k, amb = c["stale_reliance"], c["ambiguous"]
        wsum = n * (1 / (pi1 * n / N))
        nhat = N / pi1

        def est(kk, which):
            p = kk / n
            if n >= N:
                return f"{kk} of {n} = {pct(p)} (every R1 flag audited, exact for R1)" + \
                    ("" if pi1 == 1 else ", no interval for the population"), p * nhat, None
            if runs < 10:
                return f"{kk}/{n} = {pct(p)} (too few runs for an interval)", p * nhat, None
            if pi1 == 1:
                _, lo, hi = wilson(kk, n, N)
                return f"{kk}/{n} = {pct(p)} [{pct(lo)}, {pct(hi)}]", p * nhat, (lo * nhat, hi * nhat)
            _, lo, hi = wilson(kk, n, N)
            if which == "primary" or amb:
                    notes.append(f"- {s}, {which}: Wilson on the unweighted share with "
                             f"FPC over the R1 frame of {N}: [{pct(lo)}, {pct(hi)}]; true count "
                             f"[{lo * nhat:.0f}, {hi * nhat:.0f}] of N_hat {nhat:.0f}")
            return f"{kk}/{n} = {pct(p)} (no interval yet, see below)", p * nhat, None

        prim, t, tci = est(k, "primary")
        sens, _, _ = est(k + amb, "sensitivity")
        tc = f"{t:.1f} of {nhat:.0f}" + (f" [{tci[0]:.0f}, {tci[1]:.0f}]" if tci else "")
        ocs = f"{c['not_stale_other_cause']} (" + ", ".join(f"{x} {v}" for x, v in sorted(oc.items())) + ")" \
            if oc else "0"
        print(f"| {s} | {n} / {N} | {runs} | {wsum:.1f} | {k} | {c['not_reliance']} | {amb} | {ocs} | {prim} | {sens} | {tc} |")
    if notes:
        print("\nThe protocol's small-strata rule leaves SWE-rebench with no interval of its own. The interval reported, "
              "chosen after the audit, is the other method the coverage simulation validated for equal R1 probabilities:")
        print("\n".join(notes))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--no-merge", action="store_true", help="score from AUDIT.csv as it is (already merged)")
    a = ap.parse_args()
    print("# R1 validation audit of the OpenHands detector: scores (fstale@8bd65c1 + oh_adapter; one blind auditor)")
    print("\nprimary: stale_reliance = 1, everything else 0 (ambiguous = 0). sensitivity: ambiguous = 1. "
          "Intervals: Wilson 95% with FPC (Case A). Unflagged strata: miss rate inside the stratum only. "
          "S3? is audited apart, never pooled.")
    for ds in DATASETS:
        d = os.path.join(a.dir, ds)
        rows = list(csv.DictReader(open(os.path.join(d, "AUDIT.csv"), newline=""))) if a.no_merge else merge(d)
        score(d, ds, rows)


if __name__ == "__main__":
    main()
