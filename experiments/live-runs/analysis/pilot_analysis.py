"""A6 pilot tables from pilot_runs_all.tsv (one row per task x system) and, optionally, the runs' freshlog logs.

    python3 pilot_analysis.py results/pilot/pilot_runs_all.tsv [LOG_ROOT]

LOG_ROOT: a folder holding pilot_<IID>/freshlog_<system>.jsonl (unpacked pilot_<IID>_out.tgz). With it, the R-vs-v2
count asked for in the review of step 15: per run, the edit attempts where v2's reply and R's reply differ, i.e. v2's
verdict is already_applied | clean_merge | conflict | duplicate (on not_stale both give R's reply; on run neither acts).
Standard library only. Prints markdown.
"""
import collections
import glob
import json
import os
import statistics
import sys

SYSTEMS = ("baseline", "reread", "v2")
DIFFER = ("already_applied", "clean_merge", "conflict", "duplicate")


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main():
    rows = list(csv_rows(sys.argv[1]))
    root = sys.argv[2] if len(sys.argv) > 2 else None
    tasks = sorted({r["instance"] for r in rows})
    by = {(r["instance"], r["system"]): r for r in rows}
    missing = [(t, s) for t in tasks for s in SYSTEMS if (t, s) not in by]
    print(f"Runs: {len(rows)} of {len(tasks) * 3} ({len(tasks)} tasks x 3 systems); missing: {missing or 'none'}\n")
    excluded = sorted({r["instance"] for r in rows if r["in_resolve_rate"] == "False"})
    print(f"Out of the resolve-rate comparison (gold fails a FAIL_TO_PASS test here): {excluded or 'none'}\n")

    print("| System | Resolved (of %d) | Adjusted | Submitted a patch | Median steps | Mean steps | Median wall s |"
          " Tokens in (raw+cached), sum | Tokens out, sum | Edit attempts | Acted | Stale attempts | Stale repeats |"
          % (len(tasks) - len(excluded)))
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s in SYSTEMS:
        rs = [by[(t, s)] for t in tasks if (t, s) in by]
        inr = [r for r in rs if r["instance"] not in excluded]
        steps = [num(r["steps"]) for r in rs]
        wall = [num(r["wall_s"]) for r in rs]
        tin = sum((num(r["tok_raw_in"]) or 0) + (num(r["tok_cached_in"]) or 0) for r in rs)
        tout = sum(num(r["tok_out"]) or 0 for r in rs)
        print(f"| {s} | {sum(r['resolved'] == 'True' for r in inr)} | {sum(r['adjusted'] == 'True' for r in inr)} | "
              f"{sum((num(r['patch_chars']) or 0) > 0 for r in rs)}/{len(rs)} | {statistics.median(steps):.0f} | "
              f"{statistics.mean(steps):.1f} | {statistics.median(wall):.0f} | {tin / 1e6:.2f} M | {tout / 1e3:.1f} K | "
              f"{sum(int(r['edits']) for r in rs)} | {sum(int(r['acted']) for r in rs)} | "
              f"{sum(int(r['stale_attempts']) for r in rs)} | {sum(int(r['stale_repeats']) for r in rs)} |")

    print("\nPer task (resolved / steps / exit status):\n")
    print("| Task | " + " | ".join(SYSTEMS) + " |")
    print("|---|---|---|---|")
    for t in tasks:
        cells = []
        for s in SYSTEMS:
            r = by.get((t, s))
            cells.append("missing" if r is None else
                         f"{'**R**' if r['resolved'] == 'True' else '-'} / {r['steps']} / {r['exit_status'] or '(none)'}")
        print(f"| {t}{' (excluded)' if t in excluded else ''} | " + " | ".join(cells) + " |")

    print("\nVerdicts logged in each run (v2 verdict of every edit attempt, all systems):\n")
    tot = {s: collections.Counter() for s in SYSTEMS}
    for r in rows:
        tot[r["system"]].update(json.loads(r["v2_kinds"] or "{}"))
    kinds = sorted({k for c in tot.values() for k in c})
    print("| System | " + " | ".join(kinds) + " |")
    print("|---|" + "---|" * len(kinds))
    for s in SYSTEMS:
        print(f"| {s} | " + " | ".join(str(tot[s][k]) for k in kinds) + " |")

    if root:
        print("\nAttempts where v2's reply and R's reply differ (v2 verdict in %s), per run:\n" % (DIFFER,))
        print("| Task | System | Attempts with differing replies | Steps |")
        print("|---|---|---|---|")
        n_all = 0
        for f in sorted(glob.glob(os.path.join(root, "**", "freshlog_*.jsonl"), recursive=True)):
            sysn = os.path.basename(f)[len("freshlog_"):-len(".jsonl")]
            iid = os.path.basename(os.path.dirname(f)).replace("pilot_", "")
            ed = [json.loads(x) for x in open(f) if '"event": "edit"' in x]
            d = [e for e in ed if e.get("v2_kind") in DIFFER]
            n_all += len(d)
            if d:
                print(f"| {iid} | {sysn} | {len(d)} | {', '.join(str(e['step']) + ':' + e['v2_kind'] for e in d)} |")
        print(f"\nTotal: {n_all}. Every other run has 0.")


def csv_rows(path):
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        for line in f:
            if line.strip():
                yield dict(zip(head, line.rstrip("\n").split("\t")))


if __name__ == "__main__":
    main()
