"""Combine shard outputs into the headline table (out/merged/headline.md + .csv)."""
import csv
import glob
import json
import os

from .datasets import DATASETS
from .run import OUT


def _load(pattern):
    seen, rows = set(), []
    for p in sorted(glob.glob(pattern)):
        for line in open(p):
            r = json.loads(line)
            key = (r.get("dataset"), r.get("traj_id"), r.get("step"), r.get("stale_type"), r.get("type"))
            if key not in seen:
                seen.add(key)
                rows.append(r)
    return rows


def _wasted(failed):
    """Steps between a stale failed edit and the next successful edit of that file, counted once per run
    even when several failures share the same recovery window."""
    spans = {}
    for x in failed:
        spans.setdefault(x["traj_id"], set()).update(range(x["step"], x["step"] + (x.get("recovery_steps") or 0)))
    return sum(len(v) for v in spans.values())


def headline(src_glob=None):
    src_glob = src_glob or os.path.join(OUT, "shard_*")
    S = _load(os.path.join(src_glob, "summary.jsonl"))
    ST = _load(os.path.join(src_glob, "stale.jsonl"))
    out = []
    for ds in [d for d in DATASETS if any(s["dataset"] == d for s in S)]:
        ss = [s for s in S if s["dataset"] == ds]
        st = [x for x in ST if x["dataset"] == ds and x["stale_type"] != "S3?"]
        n = len(ss)
        tool = sum(s.get("tool_steps", s["steps"]) for s in ss)
        failed = [x for x in st if x["consequence"] == "failed_edit"]
        notfound = sum(s["edit_not_found"] for s in ss)
        res = [s for s in ss if s.get("resolved") is not None]
        with_st = [s for s in res if s["stale_total"]]
        without = [s for s in res if not s["stale_total"]]
        obs_tok = sum(s["obs_tokens"] for s in ss)
        row = {
            "dataset": ds, "setup": DATASETS[ds]["desc"], "runs": n,
            "runs_with_stale_%": 100 * sum(1 for s in ss if s["stale_total"]) / n,
            "stale_events": len(st),
            "stale_episodes": sum(s["stale_episodes"] for s in ss),
            "stale_per_100_steps": 100 * len(st) / max(1, tool),
            "S1": sum(1 for x in st if x["stale_type"] == "S1"),
            "S2": sum(1 for x in st if x["stale_type"] == "S2"),
            "S3": sum(1 for x in st if x["stale_type"] == "S3"),
            "possible_S3": sum(1 for x in ST if x["dataset"] == ds and x["stale_type"] == "S3?"),
            "failed_edits_stale": len(failed),
            "failed_edits_all_not_found": notfound,
            "stale_share_of_not_found_%": 100 * len(failed) / max(1, notfound),
            "never_seen_(hallucinated)": sum(s["never_seen"] for s in ss),
            "silent_duplicate_edits": sum(1 for x in st if x["consequence"] == "silent_duplicate_edit"),
            "line_number_after_change": sum(1 for x in st if x["consequence"] == "line_number_after_change"),
            "wasted_steps_after_failure": _wasted(failed),
            "fresh_content_was_visible_%": 100 * sum(x["fresh_content_visible"] for x in st) / max(1, len(st)),
            "fresh_any_window_visible_%": 100 * sum(x.get("fresh_any_window_visible", x["fresh_content_visible"])
                                                    for x in st) / max(1, len(st)),
            "freshlog_would_warn_%": 100 * sum(x["freshlog_would_warn"] for x in st) / max(1, len(st)),
            "rereads_visible": sum(s["R_visible"] for s in ss),
            "rereads_masked": sum(s["R_masked"] for s in ss),
            "reread_tokens_%_of_obs": 100 * sum(s["R_tokens"] for s in ss) / max(1, obs_tok),
            "history_cmds_per_run": sum(s["H"] for s in ss) / n,
            "shell_share_of_file_changes_%": 100 * sum(s["changes_shell"] for s in ss)
                                            / max(1, sum(s["changes_shell"] + s["changes_edit_tool"] for s in ss)),
            "resolved_%_with_stale": (100 * sum(s["resolved"] for s in with_st) / len(with_st)) if with_st else None,
            "resolved_%_without_stale": (100 * sum(s["resolved"] for s in without) / len(without)) if without else None,
        }
        out.append(row)
    d = os.path.join(OUT, "merged")
    os.makedirs(d, exist_ok=True)
    if out:
        with open(os.path.join(d, "headline.csv"), "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(out[0]))
            w.writeheader()
            w.writerows(out)
        keys = list(out[0])[1:]
        fmt = lambda v: "–" if v is None else (f"{v:.1f}" if isinstance(v, float) else str(v))
        md = ["| metric | " + " | ".join(r["dataset"] for r in out) + " |",
              "|---|" + "---|" * len(out)]
        md += [f"| {k} | " + " | ".join(fmt(r[k]) for r in out) + " |" for k in keys]
        with open(os.path.join(d, "headline.md"), "w") as fh:
            fh.write("\n".join(md) + "\n")
        print("\n".join(md))
    return out
