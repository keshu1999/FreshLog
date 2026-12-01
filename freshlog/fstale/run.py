"""Pipeline: find trajectories -> parse -> detect -> write JSONL (sharded, resumable)."""
import glob
import hashlib
import json
import os
import sys
import time

from . import parse_openhands, parse_sweagent
from .datasets import DATASETS
from .detect import detect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(ROOT, "out")
PARSERS = {"sweagent": parse_sweagent.parse, "openhands": parse_openhands.parse}


def list_trajs(ds):
    base = os.path.join(RAW, ds)
    fmt = DATASETS[ds]["format"]
    pat = "**/*.traj" if fmt == "sweagent" else "**/*.json"
    out = []
    for p in sorted(glob.glob(os.path.join(base, pat), recursive=True)):
        if os.path.basename(p) == "results.json":
            continue
        tid = os.path.basename(p).rsplit(".", 1)[0]
        out.append((tid, p))
    return out


def in_shard(traj_id, k, n):
    """Stable assignment: the same task lands in the same shard for every dataset."""
    return int(hashlib.md5(traj_id.encode()).hexdigest(), 16) % n == k - 1


def load_resolved(ds):
    p = os.path.join(RAW, ds, "results.json")
    if not os.path.exists(p):
        return None
    with open(p) as fh:
        r = json.load(fh)
    return set(r.get("resolved") or r.get("resolved_ids") or [])


def analyze_one(ds, tid, path, keep_events=False):
    events, meta = PARSERS[DATASETS[ds]["format"]](path)
    res = detect(events, meta, tid, ds)
    if keep_events:
        res["events"] = events
        res["meta"] = meta
    return res


def run(datasets, out_dir, shard=(1, 1), limit=None, ids=None, keep_events=False, quiet=False):
    """Analyze trajectories; append results to out_dir/*.jsonl. Skips trajectories already done."""
    os.makedirs(out_dir, exist_ok=True)
    done_path = os.path.join(out_dir, "done.txt")
    done = set(open(done_path).read().split()) if os.path.exists(done_path) else set()
    files = {k: open(os.path.join(out_dir, f"{k}.jsonl"), "a") for k in ("stale", "rereads", "history", "summary")}
    kept = []
    t0 = time.time()
    try:
        for ds in datasets:
            trajs = list_trajs(ds)
            if not trajs:
                print(f"[{ds}] no trajectories under data/raw/{ds} - run ./run.sh fetch {ds}", file=sys.stderr)
                continue
            resolved = load_resolved(ds)
            trajs = [(t, p) for t, p in trajs if in_shard(t, *shard)]
            if ids:
                trajs = [(t, p) for t, p in trajs if t in ids]
            if limit:
                trajs = trajs[:limit]
            for i, (tid, path) in enumerate(trajs):
                key = f"{ds}/{tid}"
                if key in done and not keep_events:
                    continue
                try:
                    res = analyze_one(ds, tid, path, keep_events)
                except Exception as e:  # never let one bad file kill a long run
                    print(f"  ! {key}: {type(e).__name__}: {e}", file=sys.stderr)
                    continue
                res["summary"]["resolved"] = (tid in resolved) if resolved is not None else None
                if key not in done:
                    for k in ("stale", "rereads", "history"):
                        for rec in res[k]:
                            files[k].write(json.dumps(rec) + "\n")
                    files["summary"].write(json.dumps(res["summary"]) + "\n")
                    with open(done_path, "a") as fh:
                        fh.write(key + "\n")
                    done.add(key)
                if keep_events:
                    kept.append((ds, tid, res))
                if not quiet and (i + 1) % 50 == 0:
                    print(f"  [{ds}] {i + 1}/{len(trajs)}  ({time.time() - t0:.0f}s)")
            if not quiet:
                print(f"[{ds}] analyzed {len(trajs)} trajectories")
    finally:
        for fh in files.values():
            fh.close()
    return kept
