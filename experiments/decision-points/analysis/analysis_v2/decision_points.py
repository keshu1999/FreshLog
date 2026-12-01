"""Decision-point analysis: rates, paired contrasts and cross-fitted subgroups.

  cd experiments/decision-points/analysis
  python3 -m analysis_v2.decision_points --samples <samples.csv[.gz]> --cases <cases.jsonl> \
      [--model <name>] [--by attempt_index] [--cluster task|moment] [--case-prefix swe_agent/<dataset>/] \
      [--out report.md]

Defaults follow the analysis plans: intervals by a TASK-level bootstrap (whole tasks resampled; moments of one
task are not independent), the sample split taken from the data (n/2), conditions read from the data, primary
subgroup thresholds A0 >= 40% and B0 >= 20%, fold sizes reported. --cluster moment gives the v1 run's procedure.
The v1 run's numbers are reproduced exactly by validate_v1.py (the gate this code passed before use).

--model: required when the samples hold more than one model (second-model runs reuse the same moments, and pooling
  them would mix two models in one rate). The analysis stops instead of pooling.
--by FIELD: also report the paired contrasts separately for each value of a cases.jsonl field, e.g. attempt_index
  (the attempt-index subgroups of the analysis plans), dataset or recording_model. Each group gets its own bootstrap.
"""
import argparse
import os
import sys

from .data import CLASSES, load_cases, load_counts
from .estimators import CrossFit, boot_moment_compat, boot_task, contrast_diffs

CHAINS = [("B4", "B3"), ("B1", "B4"), ("B5", "B1"), ("A5", "A1"), ("A5", "A2")]


def default_contrasts(conds):
    out = []
    for fam, base in (("A", "A0"), ("B", "B0")):
        if base in conds:
            out += [(c, base) for c in conds if c.startswith(fam) and c != base]
    out += [(x, y) for x, y in CHAINS if x in conds and y in conds]
    return out


def pp(v):
    return "n/a" if v is None else f"{100 * v:+.1f}"


def pct(v):
    return "n/a" if v is None else f"{100 * v:.1f}"


def contrast_rows(counts, uids, pairs, task_of, boot):
    """Rows of the contrast table. A pair with no moment that has both conditions gets an explicit "no data" row, so a
    requested contrast (or a typo in --contrasts) never disappears silently."""
    out = []
    for x, y in pairs:
        if not contrast_diffs(counts, uids, x, y, 0):
            out.append(f"| {x} - {y} | (no moment has both conditions) | 0 | 0 | n/a | n/a |")
            continue
        for k, cls in enumerate(CLASSES):
            ds = contrast_diffs(counts, uids, x, y, k)
            if not ds:
                continue
            lo, hi = boot(ds)
            mean = sum(d for _, d in ds) / len(ds)
            out.append(f"| {x} - {y} | {cls} | {len(ds)} | {len({task_of[u] for u, _ in ds})} | {pp(mean)} | "
                       f"[{pp(lo)}, {pp(hi)}] |")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--cases", required=True)
    ap.add_argument("--model", default=None, help="analyse only this model's samples (required if several)")
    ap.add_argument("--by", default=None, help="cases.jsonl field to split the contrasts by, e.g. attempt_index")
    ap.add_argument("--cluster", choices=["task", "moment"], default="task")
    ap.add_argument("--case-prefix", default="", help="prefix that turns a samples.csv `case` into a case_uid")
    ap.add_argument("--contrasts", default="", help="e.g. A1-A0,A5-A0 (default: every A*-A0, B*-B0, chains)")
    ap.add_argument("--thresholds", default="A0:0.4,B0:0.2")
    ap.add_argument("--reps-contrast", type=int, default=10000)
    ap.add_argument("--reps-subgroup", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--split-at", type=int, default=None, help="override the data-derived split (v1 run: 25)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    cases = load_cases(a.cases)
    main_uids = sorted(u for u, c in cases.items() if c.get("in_main_analysis"))
    task_of = {u: cases[u]["task_id"] for u in main_uids}
    uid_of = (lambda r: r.get("case_uid") or a.case_prefix + r["case"])
    counts = load_counts(a.samples, uid_of=uid_of, keep=set(main_uids), split_at=a.split_at, model=a.model)
    if not counts.n_rows:
        sys.exit("STOP: no samples joined a main-analysis case (check --case-prefix and --model)")
    if len(counts.models) > 1:
        sys.exit(f"STOP: the samples hold {len(counts.models)} models {sorted(counts.models)}; pick one with --model "
                 "(models are never pooled)")
    with_samples = sorted({u for u, _ in counts.full})
    conds = counts.conds()
    pairs = ([tuple(s.strip() for s in c.split("-")) for c in a.contrasts.split(",")] if a.contrasts
             else default_contrasts(conds))
    boot = ((lambda ds: boot_task(ds, task_of, a.reps_contrast, a.seed)) if a.cluster == "task"
            else (lambda ds: boot_moment_compat([d for _, d in ds], a.reps_contrast, a.seed)))
    model = next(iter(counts.models)) or "(no model column)"
    L = [f"# Decision-point analysis ({a.cluster}-level intervals)", "",
         f"- samples: `{a.samples}` ({counts.n_rows:,} rows in the main analysis, model {model}); cases: `{a.cases}`",
         f"- main-analysis moments: {len(main_uids)} in {len(set(task_of.values()))} tasks, of which "
         f"{len(with_samples)} have samples; sample split at {counts.split_at} (halves for cross-fitting)"
         + (f"; **{len(counts.uneven)} moments have different sample counts across conditions**" if counts.uneven
            else ""),
         f"- bootstrap: {a.reps_contrast:,} (contrasts) / {a.reps_subgroup:,} (subgroups) resamples of "
         f"{'tasks' if a.cluster == 'task' else 'moments'}, seed {a.seed}; 95% percentile intervals", ""]

    L += ["## Rates per condition (each moment weighs the same)", "", "| cond | moments | " +
          " | ".join(CLASSES) + " |", "|---|---|" + "---|" * len(CLASSES)]
    for c in conds:
        us = [u for u in main_uids if counts.rate(u, c) is not None]
        L.append(f"| {c} | {len(us)} | " + " | ".join(
            f"{100 * sum(counts.rate(u, c, k) for u in us) / len(us):.1f}%" for k in range(3)) + " |")

    head = ["| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |", "|---|---|---|---|---|---|"]
    L += ["", "## Paired contrasts (per moment X minus Y, mean over moments)", ""] + head
    L += contrast_rows(counts, main_uids, pairs, task_of, boot)

    if a.by:
        groups = {}
        for u in main_uids:
            groups.setdefault(cases[u].get(a.by), []).append(u)
        L += ["", f"## Paired contrasts by `{a.by}`", ""]
        for g in sorted(groups, key=lambda v: (v is None, str(v).zfill(6))):
            L += [f"### {a.by} = {g} ({len(groups[g])} moments)", ""] + head
            L += contrast_rows(counts, groups[g], pairs, task_of, boot) + [""]

    cf = CrossFit(counts, main_uids)
    L += ["", "## Cross-fitted subgroups (classified on one sample half, measured on the other, both ways)", "",
          "| group | fold sizes | mean size | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | "
          "re-check diff | current-anchor diff |", "|---|---|---|---|---|---|---|---|---|---|"]
    for spec in a.thresholds.split(","):
        base, thr = spec.split(":")
        thr = float(thr)
        fam = base[0]
        for prone in (True, False):
            g = f"{base} >= {thr * 100:g}%" if prone else f"{base} < {thr * 100:g}%"
            for cond in [c for c in conds if c.startswith(fam) and c != base]:
                rs = cf.rows(base, cond, thr, 0)
                e, n, folds = cf.estimate(rs, prone)
                if e is None:
                    continue
                lo, hi = (cf.boot_task(rs, prone, task_of, a.reps_subgroup, a.seed) if a.cluster == "task"
                          else cf.boot_moment_compat(rs, prone, a.reps_subgroup, a.seed))
                er = cf.estimate(cf.rows(base, cond, thr, 1), prone)[0]
                ef = cf.estimate(cf.rows(base, cond, thr, 2), prone)[0]
                lb, lc = cf.level(base, base, thr, prone), cf.level(base, cond, thr, prone)
                L.append(f"| {g} | {' / '.join(map(str, folds))} | {n} | {pct(lb)} | {cond} | {pct(lc)} | "
                         f"{pp(e)} | [{pp(lo)}, {pp(hi)}] | {pp(er)} | {pp(ef)} |")
    L += ["", "Fold sizes are the moments classified into the group in each fold. They differ, so the group is not one "
          f"fixed set. Subgroup thresholds used: {a.thresholds} (fix them in ANALYSIS_PLAN.md before looking)."]
    text = "\n".join(L) + "\n"
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        open(a.out, "w").write(text)
    print(text)


if __name__ == "__main__":
    main()
