"""Gate for analysis_v2: in v1-compatible mode it must reproduce the v1 run's stored numbers exactly.

  cd experiments/decision-points/analysis && python3 -m analysis_v2.validate_v1 [--quick]

Compares against the frozen outputs in results/v1/:
  contrasts.csv  (poc_report.py: all-moment paired contrasts, 10,000 moment resamples) -> exact floats
  subgroups.md   (poc_subgroups.py: cross-fitted subgroups, 2,000 moment resamples)  -> exact table rows
--quick checks 6 contrast rows and 8 subgroup rows instead of all (about 15 s instead of about 2 min).
"""
import argparse
import csv
import os
import re
import sys

from .data import CLASSES, load_cases, load_counts
from .estimators import CrossFit, boot_moment_compat, contrast_diffs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MID = os.path.join(ROOT, "results", "v1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    cases = load_cases(os.path.join(HERE, "validation", "v1_cases.jsonl"))
    main_uids = sorted(u for u, c in cases.items() if c["in_main_analysis"])
    counts = load_counts(os.path.join(MID, "samples.csv.gz"), uid_of=lambda r: "swe_agent/complexity_trap/" + r["case"],
                         keep=set(main_uids), split_at=25)
    print(f"loaded {counts.n_rows:,} samples for {len(main_uids)} main-analysis moments; split at {counts.split_at}")
    fails = 0

    # ---- contrasts.csv
    rows = list(csv.DictReader(open(os.path.join(MID, "contrasts.csv"))))
    if a.quick:
        keep = {("A2 - A0", "stale_repeat"), ("A1 - A0", "stale_repeat"), ("A4 - A0", "stale_repeat"),
                ("B1 - B0", "stale_repeat"), ("B1 - B0", "refresh"), ("B1 - B0", "fresh_edit")}
        rows = [r for r in rows if (r["contrast"], r["class"]) in keep]
    for r in rows:
        x, y = [s.strip() for s in r["contrast"].split("-")]
        diffs = [d for _, d in contrast_diffs(counts, main_uids, x, y, CLASSES.index(r["class"]))]
        mean = sum(diffs) / len(diffs)
        lo, hi = boot_moment_compat(diffs)
        ok = (len(diffs) == int(r["cases"]) and abs(mean - float(r["mean_diff"])) < 1e-12
              and abs(lo - float(r["ci_low"])) < 1e-12 and abs(hi - float(r["ci_high"])) < 1e-12)
        fails += not ok
        print(f"{'OK  ' if ok else 'FAIL'} contrast {r['contrast']:8} {r['class']:12} n={len(diffs)} "
              f"{100 * mean:+.2f} [{100 * lo:+.2f}, {100 * hi:+.2f}]"
              + ("" if ok else f"  expected {r['mean_diff']} [{r['ci_low']}, {r['ci_high']}]"))

    # ---- subgroups.md
    pp = lambda v: "n/a" if v is None else f"{100 * v:+.1f}"      # noqa: E731
    cf = CrossFit(counts, main_uids)
    want = []
    for line in open(os.path.join(MID, "subgroups.md")):
        m = re.match(r"\| (A0|B0) (>=|<) (\d+)% \| \d+ \| [\d.]+ \| (\w+) \|", line)
        if m:
            want.append((m.group(1), m.group(2) == ">=", int(m.group(3)) / 100, m.group(4), line.rstrip("\n")))
    if a.quick:
        want = [w for w in want if (w[0], w[2]) in (("A0", 0.4), ("B0", 0.2))][:8]
    for base, prone, thr, cond, line in want:
        rs = cf.rows(base, cond, thr, 0)
        e, n, _ = cf.estimate(rs, prone)
        lo, hi = cf.boot_moment_compat(rs, prone)
        er = cf.estimate(cf.rows(base, cond, thr, 1), prone)[0]
        ef = cf.estimate(cf.rows(base, cond, thr, 2), prone)[0]
        g = f"{base} >= {int(thr * 100)}%" if prone else f"{base} < {int(thr * 100)}%"
        got = (f"| {g} | {n} | {100 * cf.level(base, base, thr, prone):.1f} | {cond} | "
               f"{100 * cf.level(base, cond, thr, prone):.1f} | {pp(e)} | [{pp(lo)}, {pp(hi)}] | {pp(er)} | {pp(ef)} |")
        ok = got == line
        fails += not ok
        print(f"{'OK  ' if ok else 'FAIL'} subgroup {g:9} {cond}: {got}" + ("" if ok else f"\n     expected {line}"))

    print(f"\n{'PASS' if not fails else 'FAIL'}: {fails} mismatches")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
