"""Secondary metrics decision_points does not print (other, other_edit, no_action) and prompt tokens per condition,
with analysis_v2's own task-level bootstrap (estimators.boot_task, 10,000 resamples, seed 0). Pooled and by dataset.

    python3 code/extra_secondary.py <samples.csv.gz> <cases.jsonl> > results/replay/DP_extra_secondary.md
"""
import csv, gzip, json, os, sys
from collections import defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "decision-points", "analysis"))
from analysis_v2.estimators import boot_task

SAMPLES, CASES = sys.argv[1:3]
cases = {json.loads(l)["case_uid"]: json.loads(l) for l in open(CASES)}
main = {u for u, c in cases.items() if c.get("in_main_analysis")}
task_of = {u: c["task_id"] for u, c in cases.items()}
ds_of = {u: c["dataset"] for u, c in cases.items()}

cnt = defaultdict(lambda: defaultdict(int))   # (uid, cond) -> class -> n
tok = defaultdict(list)
for r in csv.DictReader(gzip.open(SAMPLES, "rt")):
    if r["case_uid"] not in main or r["model"] != "Qwen/Qwen3-32B":
        continue
    k = (r["case_uid"], r["cond"])
    cnt[k][r["class"]] += 1
    cnt[k]["_n"] += 1
    tok[k].append(int(r["prompt_tokens"] or 0))

classes = sorted({c for v in cnt.values() for c in v if c != "_n"})
conds = ["A0", "A1", "A2", "A4", "B0", "B1", "B2", "V2"]
contrasts = [("A1", "A0"), ("B1", "B0"), ("A2", "A0"), ("A4", "A0"), ("B2", "B0"), ("A4", "A1"), ("B2", "B1"),
             ("V2", "B0"), ("V2", "B1")]
rate = lambda u, c, cl: cnt[(u, c)][cl] / cnt[(u, c)]["_n"] if cnt[(u, c)]["_n"] else None
mtok = lambda u, c: sum(tok[(u, c)]) / len(tok[(u, c)]) if tok[(u, c)] else None
pp = lambda v: f"{100 * v:+.1f}"

print("# Replay: secondary metrics\n")
print("Classes in samples.csv.gz:", ", ".join(classes), "\n")
for label, keep in [("all", lambda u: True), ("swe_rebench_oh", lambda u: ds_of[u] == "swe_rebench_oh"),
                    ("swegym_oh", lambda u: ds_of[u] == "swegym_oh")]:
    uids = sorted(u for u in main if keep(u))
    print(f"## {label}\n\n| cond | moments | " + " | ".join(classes) + " | mean prompt tokens |")
    print("|---|---|" + "---|" * (len(classes) + 1))
    for c in conds:
        us = [u for u in uids if cnt[(u, c)]["_n"]]
        if not us:
            continue
        print(f"| {c} | {len(us)} | " + " | ".join(f"{100 * sum(rate(u, c, cl) for u in us) / len(us):.1f}%" for cl in classes)
              + f" | {sum(mtok(u, c) for u in us) / len(us):,.0f} |")
    print(f"\n| X - Y | metric | moments | tasks | mean diff | 95% CI |\n|---|---|---|---|---|---|")
    for x, y in contrasts:
        for cl in ["other", "other_edit", "no_action"]:
            ds = [(u, rate(u, x, cl) - rate(u, y, cl)) for u in uids if cnt[(u, x)]["_n"] and cnt[(u, y)]["_n"]]
            if not ds:
                continue
            lo, hi = boot_task(ds, task_of, reps=10000, seed=0)
            print(f"| {x} - {y} | {cl} | {len(ds)} | {len({task_of[u] for u, _ in ds})} | {pp(sum(d for _, d in ds) / len(ds))} pp | [{pp(lo)}, {pp(hi)}] |")
        ds = [(u, mtok(u, x) / mtok(u, y) - 1) for u in uids if tok[(u, x)] and tok[(u, y)]]
        if ds:
            lo, hi = boot_task(ds, task_of, reps=10000, seed=0)
            print(f"| {x} - {y} | prompt tokens (relative) | {len(ds)} | {len({task_of[u] for u, _ in ds})} | {pp(sum(d for _, d in ds) / len(ds))}% | [{pp(lo)}, {pp(hi)}] |")
    print()
