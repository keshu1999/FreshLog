"""The 3,100-run table with and without a Python warning at the start of tool replies.

In one task, pylint-dev__pylint-8898, the tool replies start with a Python warning about a broken .pth file. The
detector reads only the first 400 characters of an edit's reply to tell the edit's outcome, so the warning can push
the error past that point, and a failed edit is then read as an error and not flagged. This script measures the
effect. It runs the detector's own run() and merge twice on the 3,100 runs: as is, and with the warning removed from
the start of every tool reply as each run loads (the SWE-agent step observations and the OpenHands tool messages).
Nothing else differs between the two passes, and the detector itself is not changed.

  run      both passes, into out/asis and out/nowarning (about 90 seconds each on a laptop)
  compare  checks that the as-is table equals ../../results/headline.md and headline.csv byte for byte, then writes
           the table columns of both passes, the runs that change and the edit outcomes that change, to this folder

From freshlog/, after ./setup.sh (which downloads the seven datasets into data/raw):
  .venv/bin/python ../experiments/recorded-runs/checks/warning/warning_check.py run
  .venv/bin/python ../experiments/recorded-runs/checks/warning/warning_check.py compare
"""
import argparse
import collections
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FRESHLOG = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "freshlog"))
ORIGINAL = os.path.abspath(os.path.join(HERE, "..", "..", "results"))
TABLE = [("runs", "Runs"), ("runs_with_stale_%", "Runs flagged (%)"), ("stale_events", "Flags"),
         ("failed_edits_stale", "Failed stale edits"), ("silent_duplicate_edits", "Silent duplicates"),
         ("fresh_content_was_visible_%", "Current visible (%)")]

sys.path.insert(0, FRESHLOG)
import fstale.merge as M  # noqa: E402
import fstale.parse_openhands as PO  # noqa: E402
import fstale.parse_sweagent as PS  # noqa: E402
import fstale.run as R  # noqa: E402
from fstale.datasets import DATASETS  # noqa: E402

WARNING = re.compile(r"Error processing line \d+ of [^\n]*\.pth:\r?\n.*?\r?\nRemainder of file ignored\r?\n", re.S)
COUNTS = collections.defaultdict(lambda: [0, 0])   # run -> [replies starting with the warning, replies with it later]
CURRENT = [None]


def strip_warning(text):
    """(text without the warning copies it starts with, whether one was removed)."""
    removed = False
    while True:
        m = WARNING.match(text)
        if not m:
            return text, removed
        text, removed = text[m.end():], True


def _note(text):
    new, removed = strip_warning(text)
    c = COUNTS[CURRENT[0]]
    c[0] += removed
    c[1] += "Error processing line" in new
    return new


class _StripJson:
    """json for the detector's parsers, with the warning removed from each tool reply as a run is loaded."""

    def __getattr__(self, name):
        return getattr(json, name)

    def load(self, fh, *a, **k):
        d = json.load(fh, *a, **k)
        if isinstance(d, dict):                                   # SWE-agent .traj
            for s in d.get("trajectory") or []:
                if isinstance(s.get("observation"), str):
                    s["observation"] = _note(s["observation"])
        elif isinstance(d, list):                                 # OpenHands messages
            for m in d:
                if isinstance(m, dict) and m.get("role") == "tool":
                    c = m.get("content")
                    if isinstance(c, str):
                        m["content"] = _note(c)
                    elif isinstance(c, list) and c and isinstance(c[0], dict) and isinstance(c[0].get("text"), str):
                        c[0]["text"] = _note(c[0]["text"])
        return d


def one_pass(out_root, name, strip):
    out = os.path.join(out_root, name)
    have = [d for d in DATASETS if R.list_trajs(d)]
    assert have == list(DATASETS), f"missing datasets under {R.RAW}: {sorted(set(DATASETS) - set(have))}"
    orig = R.analyze_one

    def analyze(ds, tid, path, keep_events=False):
        CURRENT[0] = f"{ds}/{tid}"
        return orig(ds, tid, path, keep_events)

    R.analyze_one = analyze
    if strip:
        PS.json = PO.json = _StripJson()
    try:
        R.run(have, os.path.join(out, "shard_1_of_1"), shard=(1, 1), quiet=True)
    finally:
        R.analyze_one, PS.json, PO.json = orig, json, json
    M.OUT = out
    M.headline(os.path.join(out, "shard_*"))
    if strip:
        with open(os.path.join(out, "warning_counts.json"), "w") as f:
            json.dump({k: v for k, v in sorted(COUNTS.items()) if v[0] or v[1]}, f, indent=0)


def run(out_root):
    one_pass(out_root, "asis", False)
    one_pass(out_root, "nowarning", True)


def _rows(path):
    return {r["dataset"]: r for r in csv.DictReader(open(path))}


def _flags(out_root, name):
    """(dataset, run) -> stale events as the table counts them (S3? left out)."""
    c = collections.Counter()
    for line in open(os.path.join(out_root, name, "shard_1_of_1", "stale.jsonl")):
        x = json.loads(line)
        if x["stale_type"] != "S3?":
            c[(x["dataset"], x["traj_id"])] += 1
    return c


def _statuses(ds, tid, strip):
    path = dict(R.list_trajs(ds))[tid]
    if strip:
        PS.json = PO.json = _StripJson()
    try:
        ev = R.analyze_one(ds, tid, path, keep_events=True)["events"]
    finally:
        PS.json = PO.json = json
    return [(e.get("edit") or {}).get("status") for e in ev]


def compare(out_root):
    same = {f: open(os.path.join(out_root, "asis", "merged", f), "rb").read()
            == open(os.path.join(ORIGINAL, f), "rb").read() for f in ("headline.md", "headline.csv")}
    a, b = _rows(os.path.join(out_root, "asis", "merged", "headline.csv")), \
        _rows(os.path.join(out_root, "nowarning", "merged", "headline.csv"))
    fa, fb = _flags(out_root, "asis"), _flags(out_root, "nowarning")
    warn = json.load(open(os.path.join(out_root, "nowarning", "warning_counts.json")))
    L = ["# The 3,100-run table with and without the .pth warning", "",
         "`warning_check.py` ran the detector's own `run()` and merge twice on the 3,100 runs: as is, and with the "
         "warning removed from the start of every tool reply as each run loads. Nothing else differs, and the "
         "detector is not changed.", "",
         f"**The as-is pass equals the published table byte for byte:** headline.md {same['headline.md']}, "
         f"headline.csv {same['headline.csv']} (`../../results/`). That table is not changed.", "",
         "## Table columns, as is → without the warning", "",
         "| Configuration | " + " | ".join(t for _, t in TABLE) + " | Row changes |",
         "|---|" + "---|" * (len(TABLE) + 1)]
    for ds in DATASETS:
        cells, changed = [], False
        for k, _ in TABLE:
            x, y = a[ds][k], b[ds][k]
            fx = f"{float(x):.1f}" if "%" in k and x not in ("", None) else x
            fy = f"{float(y):.1f}" if "%" in k and y not in ("", None) else y
            changed |= fx != fy
            cells.append(fx if fx == fy else f"{fx} → {fy}")
        L.append(f"| {ds} | " + " | ".join(cells) + f" | {'yes' if changed else 'no'} |")
    nwarn = collections.Counter(k.split("/")[0] for k, v in warn.items() if v[0])
    later = sum(1 for v in warn.values() if v[1])
    L += ["", "## Where the warning is", "",
          f"Runs with at least one tool reply that starts with the warning: {sum(nwarn.values())} "
          f"({', '.join(f'{d} {n}' for d, n in sorted(nwarn.items())) or 'none'}). "
          f"Runs where it also appears later in a reply: {later}.",
          "Tasks: " + (", ".join(sorted({k.split('/', 1)[1] for k, v in warn.items() if v[0]})) or "none") + "."]
    changed_runs = sorted(k for k in set(fa) | set(fb) if fa[k] != fb[k])
    L += ["", f"## Runs whose flags change ({len(changed_runs)})", "",
          "| Configuration | Run | Replies starting with the warning | Flags as is | Flags without the warning |",
          "|---|---|---|---|---|"]
    L += [f"| {d} | {t} | {warn.get(f'{d}/{t}', [0, 0])[0]} | {fa[(d, t)]} | {fb[(d, t)]} |" for d, t in changed_runs]
    trans = collections.Counter()
    for k, v in warn.items():
        if v[0]:
            d, t = k.split("/", 1)
            for x, y in zip(_statuses(d, t, False), _statuses(d, t, True)):
                if x != y:
                    trans[(x, y)] += 1
    L += ["", "## Edit outcomes the detector reads that change without the warning (runs with the warning)", ""]
    L += [f"- {x} → {y}: {n}" for (x, y), n in sorted(trans.items(), key=lambda t: -t[1])] or ["- none"]
    with open(os.path.join(HERE, "comparison.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    for fn in ("headline.md", "headline.csv"):
        with open(os.path.join(out_root, "nowarning", "merged", fn), "rb") as src, \
                open(os.path.join(HERE, "nowarning_" + fn), "wb") as dst:
            dst.write(src.read())
    with open(os.path.join(HERE, "warning_counts.json"), "w") as f:
        json.dump(warn, f, indent=0)
    print("\n".join(L))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["run", "compare"])
    ap.add_argument("--raw", default=R.RAW, help="the detector's data folder (default: freshlog/data/raw)")
    ap.add_argument("--out", default=os.path.join(HERE, "out"), help="where the two passes go (default: out/)")
    a = ap.parse_args()
    R.RAW = os.path.abspath(a.raw)
    (run if a.command == "run" else compare)(os.path.abspath(a.out))


if __name__ == "__main__":
    main()
