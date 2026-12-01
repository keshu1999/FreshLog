"""What could FreshLog's version history do with each stale edit? (the evidence behind FreshLog v2)

For every moment in the v1 run's main analysis (574: built, valid stale, every target-file view rebuilt), take the
recorded stale edit (search S, replace R), the newest older version V of the file that contains S, and the current
file C. Apply S -> R to V (the agent's intended result) and compare it with C by a line-level three-way merge:
  already_applied  every change the edit makes to V is also in C (the change is already in the file)
  clean_merge      the edit's changes and the changes V -> C touch different lines (it would apply to C)
  conflict         they overlap
"(multi)" marks moments where S occurs more than once in V (the first occurrence is used).

Inputs:
  results/v1/build_status.jsonl, stale.jsonl (frozen copies)
  the moment files meta_<id>.json and state_<id>.json from the v1 build job (folder poc/ of the release asset
  decision-points-v1-inputs.tgz, 626 MB unpacked, not in git)

  python3 analysis/rebase_classes.py --poc data/v1_inputs/poc [--results results/v1]
      [--out results/v2/rebase_classes.csv] [--samples results/v1/samples.csv.gz]

With --samples it also prints Qwen3-32B's sampled answers by class and condition (the v1 run's 50 samples).
Standard library only. The merge treats lines with trailing whitespace removed, as the v1 scorer does.
"""
import argparse
import collections
import csv
import difflib
import gzip
import json
import os
import shlex
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..")


def norm(s):
    return "\n".join(line.rstrip() for line in s.split("\n"))


def contains(view, text):
    if not text.strip():
        return False
    return text in view or norm(text).strip("\n") in norm(view)


def hunks(a, b):
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    return [(i1, i2, tuple(b[j1:j2])) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


def merge3(base, ours, theirs):
    """Line-level three-way merge. Returns (class, merged lines or None)."""
    ha, hb = hunks(base, ours), hunks(base, theirs)
    if all(h in hb for h in ha):
        return "already_applied", None

    def overlap(x, y):
        (a1, a2, _), (b1, b2, _) = x, y
        if a1 == a2 and b1 == b2:
            return a1 == b1
        if a1 == a2:
            return b1 < a1 < b2
        if b1 == b2:
            return a1 < b1 < a2
        return a1 < b2 and b1 < a2

    for x in ha:
        for y in hb:
            if x != y and overlap(x, y):
                return "conflict", None
    out, pos = [], 0
    for i1, i2, rep in sorted(set(ha) | set(hb), key=lambda h: (h[0], h[1])):
        out += base[pos:i1]
        out += list(rep)
        pos = max(pos, i2)
    return "clean_merge", out + base[pos:]


def classify(poc, results):
    flags = {}
    for line in open(os.path.join(results, "stale.jsonl")):
        f = json.loads(line)
        flags[(f["traj_id"], f["dataset"], f["step"], f["file"])] = f
    rows, skipped = [], collections.Counter()
    for line in open(os.path.join(results, "build_status.jsonl")):
        b = json.loads(line)
        fid = b.get("fidelity") or {}
        if not (b.get("ok") and (b.get("stale_check") or {}).get("valid_stale")
                and fid.get("target_matched") == fid.get("target_views")):
            continue
        cid = b["case"]
        meta = json.load(open(os.path.join(poc, f"meta_{cid}.json")))
        case = meta["case"] if isinstance(meta["case"], dict) else None
        if case is None:   # the build job wrote the case as a Python repr
            import ast
            case = ast.literal_eval(meta["case"])
        state = json.load(open(os.path.join(poc, f"state_{cid}.json")))
        act = meta.get("recorded_action_t") or ""
        try:
            args = shlex.split(act.split(None, 1)[1]) if act.startswith("edit") else []
        except ValueError:
            args = []
        if len(args) < 2:
            skipped["unparsed"] += 1
            continue
        s, r = args[0], args[1]
        olds = [o for o in state["old"] if contains(o, s)]
        if not olds:
            skipped["no_old_version"] += 1
            continue
        v = norm(olds[-1])
        if norm(s) not in v:
            skipped["tolerant_match_only"] += 1
            continue
        intended = v.replace(norm(s), norm(r), 1)
        kind, _ = merge3(v.split("\n"), intended.split("\n"), norm(state["current"]).split("\n"))
        multi = v.count(norm(s)) > 1
        f = flags.get((case["instance"], case["dataset"], case["t"], case["file"])) or {}
        rows.append({"case": cid, "dataset": case["dataset"], "instance": case["instance"], "t": case["t"],
                     "file": case["file"], "class": kind, "multi": multi,
                     "recorded_model": "qwen" if "qwen" in case["dataset"] else "gemini",
                     "belief_source": f.get("belief_source"), "steps_to_next_ok_edit": f.get("recovery_steps"),
                     "never_followed_by_ok_edit": f.get("never_recovered")})
    return rows, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--poc", required=True, help="the v1 build job's poc_inputs/poc folder")
    ap.add_argument("--results", default=os.path.join(REPO, "results", "v1"))
    ap.add_argument("--out", default=os.path.join(REPO, "results", "v2", "rebase_classes.csv"))
    ap.add_argument("--samples", help="results/v1/samples.csv.gz, for answers by class and condition")
    a = ap.parse_args()
    rows, skipped = classify(a.poc, a.results)
    print(f"moments classified: {len(rows)} (skipped: {dict(skipped) or 'none'})")
    for model in ("all", "gemini", "qwen"):
        sel = [x for x in rows if model == "all" or x["recorded_model"] == model]
        c = collections.Counter(x["class"] for x in sel)
        print(f"  {model:6s} n={len(sel):3d}: " + ", ".join(f"{k} {v} ({100 * v / len(sel):.0f}%)" for k, v in c.most_common()))
    for k in ("already_applied", "clean_merge", "conflict"):
        sel = [x for x in rows if x["class"] == k]
        rec = [x["steps_to_next_ok_edit"] for x in sel if x["steps_to_next_ok_edit"] is not None and not x["never_followed_by_ok_edit"]]
        print(f"  {k:16s} n={len(sel):3d}: own-edit belief {sum(1 for x in sel if x['belief_source'] == 'own_edit')}, "
              f"S more than once in V {sum(x['multi'] for x in sel)}, recorded steps to the next successful edit of the "
              f"file median {st.median(rec)} mean {st.mean(rec):.1f}, never followed by one {sum(1 for x in sel if x['never_followed_by_ok_edit'])}")
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {os.path.relpath(a.out, REPO)}")
    if a.samples:
        kind = {x["case"]: x["class"] for x in rows}
        cnt = collections.defaultdict(collections.Counter)
        for rec in csv.DictReader(gzip.open(a.samples, "rt")):
            if rec["case"] in kind:
                cnt[(kind[rec["case"]], rec["cond"])][rec["class"]] += 1
        print("\nQwen3-32B's sampled answers (v1 run, 50 per moment and condition), share of answers")
        for k in ("already_applied", "clean_merge", "conflict"):
            print(f"  == {k}")
            for c in ("A0", "A1", "A4", "A2", "B0", "B4", "B1", "B2"):
                x = cnt[(k, c)]
                n = sum(x.values())
                if n:
                    p = lambda cl: 100 * x[cl] / n
                    print(f"     {c}: n={n:6d}  stale repeat {p('stale_repeat'):5.1f}%  current-anchor edit {p('fresh_edit'):5.1f}%  "
                          f"re-check {p('refresh'):5.1f}%  other edit {p('other_edit'):5.1f}%  other {p('other') + p('no_action'):5.1f}%")


if __name__ == "__main__":
    main()
