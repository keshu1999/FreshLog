"""Pick candidate stale moments for the decision-point test and write them as a case file.

A candidate is the first stale failed edit of a file in a Gemini run whose repo is already cloned, where
the rebuilt prompt is exact (the step before t either entered the history or was a failed edit, which
SWE-agent re-queries with; an empty step would need the format-error template) and the prompt is short.

  python -m poc.screen --per-type 6 > /dev/null   # writes poc/candidates.yaml
  python -m poc.experiment --cases poc/candidates.yaml --cond A0 --n 2 --model gemini-3.1-flash-lite
"""
import argparse
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from fstale.run import list_trajs          # noqa: E402
from poc.prompt import kept_steps           # noqa: E402

REPOS = {"django": "https://github.com/django/django.git", "sympy": "https://github.com/sympy/sympy.git",
         "pydata": "https://github.com/pydata/xarray.git"}
GEMINI = ("ct_masking", "ct_summary", "ct_raw")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-type", type=int, default=6, help="max candidates per stale type (S1/S2/S3)")
    ap.add_argument("--max-tokens", type=int, default=25000, help="recorded prompt size limit at t")
    ap.add_argument("--out", default=os.path.join(HERE, "poc", "candidates.yaml"))
    ap.add_argument("--loops", action="store_true", help="pick from long stale loops instead of first events")
    ap.add_argument("--skip", help="case file whose (instance, file) pairs to leave out")
    a = ap.parse_args()
    events = [json.loads(x) for x in open(os.path.join(HERE, "out", "shard_1_of_1", "stale.jsonl"))]
    first, loops = {}, {}
    for r in sorted(events, key=lambda r: r["step"]):
        if r["dataset"] in GEMINI and r["consequence"] == "failed_edit" and r["stale_type"] in ("S1", "S2", "S3"):
            first.setdefault((r["dataset"], r["traj_id"], r["file"]), r)
            loops.setdefault((r["dataset"], r["traj_id"], r["file"]), []).append(r)
    if a.loops:
        # the middle event of each stale loop with >= 3 stale edits on one file: the agent is stuck there
        first = {k: v[len(v) // 2] for k, v in loops.items() if len(v) >= 3}
    skip = {(c["instance"], c["file"]) for c in yaml.safe_load(open(a.skip))} if a.skip else set()
    paths = {ds: dict(list_trajs(ds)) for ds in GEMINI}
    picked = {"S1": [], "S2": [], "S3": []}
    for (ds, iid, f), r in sorted(first.items(), key=lambda kv: (kv[1]["stale_type"] != "S1", kv[0])):
        if (iid, f) in skip:
            continue
        owner = iid.split("__")[0]
        if owner not in REPOS or len(picked[r["stale_type"]]) >= a.per_type:
            continue
        with open(paths[ds][iid]) as fh:
            steps = json.load(fh)["trajectory"]
        t = r["step"]
        tok = (steps[t].get("turn_statistics") or {}).get("tokens") or {}
        n = (tok.get("raw_input") or 0) + (tok.get("cached_input") or 0)
        kept = kept_steps(steps)
        prev_ok = (t - 1) in kept or (steps[t - 1].get("action") or "").strip().startswith("edit")
        if not n or n > a.max_tokens or not prev_ok or t + 1 >= len(steps) or not any(k < t for k in kept):
            continue
        picked[r["stale_type"]].append({
            "id": f"{r['stale_type']}-{iid.split('__')[1]}-{ds.split('_')[1]}-{t}", "dataset": ds, "instance": iid,
            "t": t, "file": f, "repo": REPOS[owner],
            "note": f"{r['stale_type']} {r['belief_source']}, belief from step {r['last_seen_step']}, "
                    f"changed at {r['change_steps']} by {'/'.join(r['change_source'])}",
            "recorded_tokens": n})
    cases = [c for k in ("S1", "S2", "S3") for c in picked[k]]
    with open(a.out, "w") as fh:
        yaml.safe_dump(cases, fh, sort_keys=False, width=200)
    for c in cases:
        print(c["id"], c["recorded_tokens"], c["note"])


if __name__ == "__main__":
    main()
