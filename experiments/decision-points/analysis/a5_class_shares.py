"""Check A5: share of answers per scorer class, B0 vs V2, overall and per v2 verdict, plus the "other" contrast with a
task-level bootstrap (2,000 resamples of tasks, seed 0). Secondary outcomes of plans/ANALYSIS_PLAN_A5.md.

  python3 analysis/a5_class_shares.py > results/v2/a5_class_shares.txt
"""
import collections
import csv
import gzip
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
R = os.path.join(REPO, "results", "v2")
verdict = {r["case"]: r["verdict"] for r in csv.DictReader(open(os.path.join(REPO, "pipeline", "07_v2_check", "v2_replies.csv")))}
task = {json.loads(x)["case"]: json.loads(x)["task_id"] for x in open(os.path.join(R, "cases_a5.jsonl"))}
cnt = collections.defaultdict(collections.Counter)
for r in csv.DictReader(gzip.open(os.path.join(R, "samples_a5.csv.gz"), "rt")):
    cnt[(r["case"], r["cond"])][r["class"]] += 1
classes = ["stale_repeat", "refresh", "fresh_edit", "other_edit", "other", "no_action"]


def rate(case, cond, cl):
    c = cnt[(case, cond)]
    return c[cl] / sum(c.values())


print("share of answers per class, each moment weighs the same (refresh = re-check, fresh_edit = current-anchor edit)")
for grp in ("all", "already_applied", "clean_merge", "conflict"):
    cases = [c for c in verdict if grp == "all" or verdict[c] == grp]
    for cond in ("B0", "V2"):
        print(f"  {grp:16s} n={len(cases):3d} {cond}: " +
              "  ".join(f"{cl} {100 * sum(rate(c, cond, cl) for c in cases) / len(cases):4.1f}%" for cl in classes))
rnd = random.Random(0)
for grp in ("all", "already_applied", "clean_merge", "conflict"):
    cases = [c for c in verdict if grp == "all" or verdict[c] == grp]
    by = collections.defaultdict(list)
    for c in cases:
        by[task[c]].append(rate(c, "V2", "other") - rate(c, "B0", "other"))
    tasks = list(by)
    mean = lambda ts: sum(x for t in ts for x in by[t]) / sum(len(by[t]) for t in ts)
    boots = sorted(mean([rnd.choice(tasks) for _ in tasks]) for _ in range(2000))
    print(f"  'other' V2 - B0 [{grp}]: {100 * mean(tasks):+.1f} pp, 95% CI [{100 * boots[50]:+.1f}, {100 * boots[1949]:+.1f}], {len(tasks)} tasks")
