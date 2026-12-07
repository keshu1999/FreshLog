"""Do FreshLog v2's verdicts and the detector's silent duplicates agree with what the agents finally submitted?

Reads the five recorded-run archives of The Complexity Trap (the 2,500 SWE-agent runs, as ../../freshlog/setup.sh
downloads them into ../../freshlog/data/raw/, or under their original names), streaming each archive once. From every
run it takes the final patch (<instance>.pred). A run's .traj is extracted, to a temporary folder deleted at the end,
only when the run has a silent duplicate.

1. The 574 moments of the v1 run's main analysis: v2's verdict (the check_edit the decision-point v2 run used,
   ../../freshlog/poc/freshlog/v2_as_run.py) and whether the agent's intended change is in the final patch of that
   file. That is, every line the edit adds (stripped, longer than 3 characters, not already in the search text) is
   among the patch's added lines for that file. Edits that add no such line are counted as not checkable.
2. The 733 silent duplicates the detector flagged in these runs (results/v1/stale.jsonl): whether a line the duplicate
   edit added (the detector's rule: stripped, longer than 8 characters, not in the search text) appears two or more
   times in the final patch's new version of that file (its added and context lines).
Limits: a final patch shows only the changed regions with 3 lines of context, so a duplicate whose second copy is far
away, or a change the agent reverted to the base text, is not seen. Nothing here runs recorded commands.

From experiments/decision-points/, with the release asset decision-points-v1-inputs.tgz unpacked into data/v1_inputs:
  python3 analysis/final_patch_check.py --poc data/v1_inputs/poc > results/v2/final_patch_check.txt
It also writes results/v2/final_patch_check.csv and final_patch_check_duplicates.csv. Standard library only.
"""
import argparse
import ast
import collections
import csv
import json
import os
import shlex
import shutil
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
FRESHLOG = os.path.abspath(os.path.join(EXP, "..", "..", "freshlog"))
# Original archive names (as published) and the detector's dataset keys (its download names, <key>.tar.gz)
DATASETS = [("qwen3-32b-baseline_raw", "ct_qwen_raw"), ("qwen3-32b-baseline_N_1_M_10", "ct_qwen_masking"),
            ("turn-summaries", "ct_summary"), ("gemini_2.5_flash-agent-t_0.8-baseline_raw", "ct_raw"),
            ("gemini_2.5_flash-agent-t_0.8-baseline_N_1_M_10", "ct_masking")]
KEYS = {d for _, d in DATASETS}


def dataset_of(archive):
    name = os.path.basename(archive)[:-len(".tar.gz")]
    if name in KEYS:
        return name
    return next((d for key, d in DATASETS if key in name), None)


def patch_files(patch):
    """{file: {"added": [...], "context": [...], "removed": [...]}} from a unified diff (lines without the marker)."""
    files, cur = {}, None
    for line in (patch or "").split("\n"):
        if line.startswith("@@") and cur is not None:
            files[cur]["hunks"].append([])
            if line.startswith("@@ -0,0 "):
                files[cur]["new_file"] = True
            continue
        if line.startswith("diff --git "):
            cur = None
        elif cur is None and line.startswith("+++ "):
            p = line[4:].strip()
            cur = None if p == "/dev/null" else (p[2:] if p.startswith("b/") else p)
            if cur:
                files.setdefault(cur, {"added": [], "context": [], "removed": [], "hunks": []})
        elif cur is not None:
            if line.startswith(("+", " ")) and files[cur]["hunks"]:
                files[cur]["hunks"][-1].append(line[1:].strip())
            if line.startswith("+"):
                files[cur]["added"].append(line[1:])
            elif line.startswith("-"):
                files[cur]["removed"].append(line[1:])
            elif line.startswith(" "):
                files[cur]["context"].append(line[1:])
    return files


def added_lines(search, replace, min_len):
    s = {x.strip() for x in (search or "").split("\n")}
    return [x.strip() for x in (replace or "").split("\n") if len(x.strip()) > min_len and x.strip() not in s]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--archives", default=os.path.join(FRESHLOG, "data", "raw"),
                    help="folder with the five .tar.gz archives (default: the detector's download folder)")
    ap.add_argument("--poc", required=True, help="the v1 build job's poc/ folder (from decision-points-v1-inputs.tgz)")
    ap.add_argument("--results", default=os.path.join(EXP, "results", "v1"),
                    help="build_status.jsonl, stale.jsonl and summary.jsonl of the v1 run")
    ap.add_argument("--out-csv", default=os.path.join(EXP, "results", "v2", "final_patch_check.csv"))
    a = ap.parse_args()
    sys.path.insert(0, FRESHLOG)
    from fstale.parse_sweagent import parse                  # noqa: E402
    from poc.freshlog.v2_as_run import check_edit            # noqa: E402

    flags = [json.loads(x) for x in open(os.path.join(a.results, "stale.jsonl"))]
    runs = {(r["dataset"], r["traj_id"]): r for r in map(json.loads, open(os.path.join(a.results, "summary.jsonl")))}
    dups = [f for f in flags if f["consequence"] == "silent_duplicate_edit"]
    need_traj = {(f["dataset"], f["traj_id"]) for f in dups}

    archives = sorted(f for f in os.listdir(a.archives) if f.endswith(".tar.gz") and dataset_of(f))
    if sorted(dataset_of(f) for f in archives) != sorted(KEYS):
        sys.exit(f"expected the five Complexity Trap archives in {a.archives}, found {archives}")
    patches, tmp = {}, tempfile.mkdtemp(prefix="v2_traj_")
    try:
        for arc in archives:
            ds = dataset_of(arc)
            with tarfile.open(os.path.join(a.archives, arc), "r|gz") as tf:
                for m in tf:
                    if not m.isfile():
                        continue
                    base = os.path.basename(m.name)
                    inst = base.rsplit(".", 1)[0]
                    if base.endswith(".pred"):
                        patches[(ds, inst)] = json.load(tf.extractfile(m)).get("model_patch") or ""
                    elif base.endswith(".traj") and (ds, inst) in need_traj:
                        with open(os.path.join(tmp, f"{ds}__{base}"), "wb") as fh:
                            shutil.copyfileobj(tf.extractfile(m), fh)
            print(f"read {ds}: {sum(1 for d, _ in patches if d == ds)} final patches", flush=True)

        # 1. the 574 moments
        rows = []
        for line in open(os.path.join(a.results, "build_status.jsonl")):
            b = json.loads(line)
            fid = b.get("fidelity") or {}
            if not (b.get("ok") and (b.get("stale_check") or {}).get("valid_stale")
                    and fid.get("target_matched") == fid.get("target_views")):
                continue
            meta = json.load(open(os.path.join(a.poc, f"meta_{b['case']}.json")))
            case = meta["case"] if isinstance(meta["case"], dict) else ast.literal_eval(meta["case"])
            st = json.load(open(os.path.join(a.poc, f"state_{b['case']}.json")))
            search, replace = shlex.split(meta["recorded_action_t"].split(None, 1)[1])[:2]
            vs = [{"step": i, "text": t, "source": "edit_tool"} for i, t in enumerate(st["old"])]
            vs.append({"step": len(st["old"]), "text": st["current"], "source": "edit_tool"})
            verdict = check_edit(vs, search, replace, st["file"]).kind
            pf = patch_files(patches.get((case["dataset"], case["instance"]))).get(case["file"])
            want = added_lines(search, replace, 3)
            final_added = {x.strip() for x in (pf or {}).get("added", [])}
            kept = None if not want else bool(pf) and all(w in final_added for w in want)
            ctl = added_lines(search, replace, 8)   # control: an ordinary added line repeated within one hunk
            twice = bool(ctl) and any(h.count(x) >= 2 for h in (pf or {}).get("hunks", []) for x in ctl)
            rows.append({"case": b["case"], "dataset": case["dataset"], "verdict": verdict,
                         "recorded_model": "qwen" if "qwen" in case["dataset"] else "gemini",
                         "file_in_final_patch": bool(pf), "change_checkable": bool(want),
                         "change_in_final_patch": kept, "control_line_twice_in_one_hunk": twice if ctl else None,
                         "resolved": runs.get((case["dataset"], case["instance"]), {}).get("resolved")})
        print("\n== 1. v2's verdict at the 574 moments, and the agent's intended change in its final patch")
        for model in ("all", "gemini", "qwen"):
            print(f"  -- recorded by {model}")
            for k in ("already_applied", "clean_merge", "conflict"):
                sel = [r for r in rows if r["verdict"] == k and (model == "all" or r["recorded_model"] == model)]
                chk = [r for r in sel if r["change_checkable"]]
                print(f"     {k:16s} n={len(sel):3d}  file in final patch {sum(r['file_in_final_patch'] for r in sel):3d}  "
                      f"checkable {len(chk):3d}  change in final patch {sum(1 for r in chk if r['change_in_final_patch']):3d}"
                      f" ({100 * sum(1 for r in chk if r['change_in_final_patch']) / max(len(chk), 1):.0f}%)")

        # 2. the silent duplicates
        parsed, drows = {}, []
        for f in dups:
            key = (f["dataset"], f["traj_id"])
            if key not in parsed:
                p = os.path.join(tmp, f"{f['dataset']}__{f['traj_id']}.traj")
                parsed[key] = parse(p)[0] if os.path.exists(p) else None
            evs = parsed[key]
            ev = next((e for e in evs or [] if e["step"] == f["step"]), None)
            e = (ev or {}).get("edit") or {}
            add = added_lines(e.get("search"), e.get("replace"), 8)
            pf = patch_files(patches.get(key)).get(f["file"])
            new_lines = [x.strip() for x in (pf or {}).get("added", []) + (pf or {}).get("context", [])]
            survived = bool(add) and any(new_lines.count(x) >= 2 for x in add)
            in_hunk = bool(add) and any(h.count(x) >= 2 for h in (pf or {}).get("hunks", []) for x in add)
            drows.append({"dataset": f["dataset"], "traj_id": f["traj_id"], "step": f["step"], "file": f["file"],
                          "edit_found": bool(ev and e and ev.get("file") == f["file"]), "added_lines": len(add),
                          "file_in_final_patch": bool(pf), "duplicate_in_final_patch": survived,
                          "duplicate_within_one_hunk": in_hunk, "file_created_by_agent": bool((pf or {}).get("new_file")),
                          "resolved": runs.get(key, {}).get("resolved")})
        ctl = [r for r in rows if r["control_line_twice_in_one_hunk"] is not None]
        print(f"\n   control for part 2: lines the 574 stale edits add (not duplicates) appear twice within one hunk of the final "
              f"patch in {sum(r['control_line_twice_in_one_hunk'] for r in ctl)} of {len(ctl)} moments")
        print("\n== 2. silent duplicates: does the duplicated line survive into the final patch?")
        for model in ("all", "gemini", "qwen"):
            sel = [r for r in drows if model == "all" or ("qwen" in r["dataset"]) == (model == "qwen")]
            surv = [r for r in sel if r["duplicate_in_final_patch"]]
            runs_s = {(r["dataset"], r["traj_id"]) for r in surv}
            print(f"  {model:6s} flags {len(sel):3d}  edit found {sum(r['edit_found'] for r in sel):3d}  "
                  f"file in final patch {sum(r['file_in_final_patch'] for r in sel):3d}  duplicate in final patch "
                  f"{len(surv):3d} ({100 * len(surv) / max(len(sel), 1):.0f}%), within one hunk "
                  f"{sum(r['duplicate_within_one_hunk'] for r in sel):3d}, in {len(runs_s)} runs, "
                  f"{sum(1 for k in runs_s if runs.get(k, {}).get('resolved'))} of them resolved")
            src = [r for r in surv if not r["file_created_by_agent"]]
            src_runs = {(r["dataset"], r["traj_id"]) for r in src}
            print(f"         of these, in files that existed before the run (repository code): {len(src)} flags in {len(src_runs)} runs "
                  f"({sum(1 for k in src_runs if runs.get(k, {}).get('resolved'))} resolved). In files the agent created: {len(surv) - len(src)} flags")

        os.makedirs(os.path.dirname(os.path.abspath(a.out_csv)), exist_ok=True)
        with open(a.out_csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        dup_csv = a.out_csv.replace(".csv", "_duplicates.csv")
        with open(dup_csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(drows[0]))
            w.writeheader()
            w.writerows(drows)
        print(f"\nwrote {os.path.basename(a.out_csv)} and {os.path.basename(dup_csv)}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
