"""Per-run row for the A6 pilot (one row per task x system), from the run's own files.

    python pilot_tools.py row --instance IID --system S --traj T --proxy-log P --freshlog-log F --report R \
                              --gold-report G --wall-s N >> pilot_runs.tsv
    python pilot_tools.py header

Columns: steps (trajectory entries), api_calls, tokens raw/cached/out (SWE-agent's model_stats), wall time, exit status,
SWE-bench resolved / adjusted / in_resolve_rate (the gold-F2P rule), proxy requests and HTTP statuses, edit attempts,
verdicts by kind (v2 and R, logged in every system), acted, stale attempts and stale repeats (freshlog_hook.summarize
rule: v2 found the search text only in an older version; a repeat has the same file and search as an earlier one).
Standard library only (runs under any python 3.8+).
"""
import argparse
import collections
import json
import os
import sys

COLS = ["instance", "system", "exit_status", "steps", "api_calls", "tok_raw_in", "tok_cached_in", "tok_out", "wall_s",
        "patch_chars", "resolved", "adjusted", "in_resolve_rate", "gold_resolved", "proxy_requests", "proxy_statuses",
        "edits", "acted", "stale_attempts", "stale_repeats", "v2_kinds", "reread_kinds"]


def _load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _jsonl(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except OSError:
        return []


def freshlog_counts(path):
    recs = _jsonl(path)
    ed = [r for r in recs if r.get("event") == "edit" and r.get("file")]
    stale = [r for r in ed if r.get("v2_kind") in ("already_applied", "clean_merge", "conflict")]
    seen, rep = set(), 0
    for r in stale:
        k = (r["file"], r["search_sha"])
        rep += k in seen
        seen.add(k)
    return {"edits": len(ed), "acted": sum(1 for r in ed if r.get("acted")), "stale_attempts": len(stale),
            "stale_repeats": rep,
            "v2_kinds": json.dumps(dict(collections.Counter(r["v2_kind"] for r in ed)), sort_keys=True),
            "reread_kinds": json.dumps(dict(collections.Counter(r["reread_kind"] for r in ed)), sort_keys=True)}


def row(a):
    t = _load(a.traj, {}) or {}
    info = t.get("info") or {}
    st = info.get("model_stats") or {}
    tok = st.get("tokens") or {}
    rep = (_load(a.report, {}) or {}).get(a.instance, {})
    gold = (_load(a.gold_report, {}) or {}).get(a.instance, {})
    px = _jsonl(a.proxy_log)
    out = {"instance": a.instance, "system": a.system, "exit_status": info.get("exit_status"),
           "steps": len(t.get("trajectory") or []), "api_calls": st.get("api_calls"),
           "tok_raw_in": tok.get("raw_input"), "tok_cached_in": tok.get("cached_input"), "tok_out": tok.get("output"),
           "wall_s": a.wall_s, "patch_chars": len(info.get("submission") or ""),
           "resolved": rep.get("resolved"), "adjusted": rep.get("resolved_excluding_gold_failures"),
           "in_resolve_rate": gold.get("instance_in_resolve_rate"), "gold_resolved": gold.get("resolved"),
           "proxy_requests": len(px),
           "proxy_statuses": json.dumps(dict(collections.Counter(str(r.get("status")) for r in px)), sort_keys=True)}
    out.update(freshlog_counts(a.freshlog_log))
    return "\t".join("" if out.get(c) is None else str(out[c]) for c in COLS)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("header")
    p = sp.add_parser("row")
    for k in ("--instance", "--system", "--traj", "--proxy-log", "--freshlog-log", "--report", "--gold-report",
              "--wall-s"):
        p.add_argument(k, required=True)
    a = ap.parse_args()
    print("\t".join(COLS) if a.cmd == "header" else row(a))


if __name__ == "__main__":
    main()
