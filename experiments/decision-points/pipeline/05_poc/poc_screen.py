#!/usr/bin/env python3
"""Pick stale moments for the decision-point test, from ANY dataset and any SWE-bench repo. Writes a case file.

This is poc/screen.py of the FreshLog code (commit 33dd8b3) with the SAME selection rules, generalized:
  * same events: out/shard_1_of_1/stale.jsonl, consequence == "failed_edit", stale_type in S1/S2/S3
  * same pick: the FIRST stale failed edit of each (dataset, trajectory, file); or with --loops, the middle event
    of each loop with >= 3 stale edits on one file
  * same exactness rules: recorded prompt size known and <= --max-tokens; step t-1 entered the history or was a failed
    edit; t+1 exists; some kept step precedes t
  * same case fields (id, dataset, instance, t, file, repo, note, recorded_tokens), so its load_cases/replay/
    build_case read our file unchanged
Differences (each is needed, none changes a selection rule):
  * --datasets: any of its datasets (the original script hard-codes the 3 Gemini ones)
  * repo URL from the instance id (owner__repo-N -> github.com/owner/repo), so all 12 SWE-bench repos work
    (the original script knows django, sympy and xarray only)
  * unique ids: dataset name in full ("qwen_masking"). The original id uses ds.split("_")[1], which gives "qwen" for both Qwen
    datasets, so their outputs would overwrite each other
  * --per-type 0 = no cap
Run inside an extracted copy of the FreshLog code (it imports its fstale and poc packages):
  python3 poc_screen.py --datasets ct_qwen_masking,ct_qwen_raw --per-type 0 --out cases_qwen.yaml
"""
import argparse
import json
import os
import sys

import yaml

sys.path.insert(0, os.getcwd())
from fstale.run import list_trajs          # noqa: E402  (FreshLog code)
from poc.prompt import kept_steps           # noqa: E402  (FreshLog code)


def repo_url(iid):
    owner, rest = iid.split("__", 1)
    return f"https://github.com/{owner}/{rest.rsplit('-', 1)[0]}.git"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datasets", required=True, help="comma-separated, e.g. ct_qwen_masking,ct_qwen_raw")
    ap.add_argument("--per-type", type=int, default=6, help="max candidates per stale type (0 = no cap)")
    ap.add_argument("--max-tokens", type=int, default=25000, help="recorded prompt size limit at t (the original default 25000)")
    ap.add_argument("--loops", action="store_true", help="pick from long stale loops instead of first events")
    ap.add_argument("--events", default=os.path.join("out", "shard_1_of_1", "stale.jsonl"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    dsets = tuple(a.datasets.split(","))
    events = [json.loads(x) for x in open(a.events)]
    first, loops = {}, {}
    for r in sorted(events, key=lambda r: r["step"]):
        if r["dataset"] in dsets and r["consequence"] == "failed_edit" and r["stale_type"] in ("S1", "S2", "S3"):
            first.setdefault((r["dataset"], r["traj_id"], r["file"]), r)
            loops.setdefault((r["dataset"], r["traj_id"], r["file"]), []).append(r)
    if a.loops:
        first = {k: v[len(v) // 2] for k, v in loops.items() if len(v) >= 3}
    paths = {ds: dict(list_trajs(ds)) for ds in dsets}
    picked = {"S1": [], "S2": [], "S3": []}
    skipped = {}
    for (ds, iid, f), r in sorted(first.items(), key=lambda kv: (kv[1]["stale_type"] != "S1", kv[0])):
        if a.per_type and len(picked[r["stale_type"]]) >= a.per_type:
            continue
        with open(paths[ds][iid]) as fh:
            steps = json.load(fh)["trajectory"]
        t = r["step"]
        tok = (steps[t].get("turn_statistics") or {}).get("tokens") or {}
        n = (tok.get("raw_input") or 0) + (tok.get("cached_input") or 0)
        kept = kept_steps(steps)
        prev_ok = (t - 1) in kept or (steps[t - 1].get("action") or "").strip().startswith("edit")
        why = ("no recorded prompt size" if not n else f"prompt {n} > {a.max_tokens} tokens" if n > a.max_tokens else
               "prompt not exact (step t-1 neither kept nor a failed edit)" if not prev_ok else
               "no step t+1" if t + 1 >= len(steps) else "no kept step before t" if not any(k < t for k in kept) else None)
        if why:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        picked[r["stale_type"]].append({
            "id": f"{r['stale_type']}-{iid.split('__')[1]}-{ds.removeprefix('ct_')}-{t}", "dataset": ds, "instance": iid,
            "t": t, "file": f, "repo": repo_url(iid),
            "note": f"{r['stale_type']} {r['belief_source']}, belief from step {r['last_seen_step']}, "
                    f"changed at {r['change_steps']} by {'/'.join(r['change_source'])}",
            "recorded_tokens": n})
    cases = [c for k in ("S1", "S2", "S3") for c in picked[k]]
    assert len({c["id"] for c in cases}) == len(cases), "duplicate case ids"
    with open(a.out, "w") as fh:
        yaml.safe_dump(cases, fh, sort_keys=False, width=200)
    print(f"{len(first)} candidate moments in {dsets}; picked {len(cases)} "
          f"({', '.join(f'{k} {len(v)}' for k, v in picked.items())}); skipped: {skipped}")


if __name__ == "__main__":
    main()
