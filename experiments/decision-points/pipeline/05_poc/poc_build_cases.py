#!/usr/bin/env python3
"""Build every POC request for every case, with the FreshLog code (no model calls). Runs on CHTC, never on a laptop:
its replay runs recorded shell commands.

For each case it calls poc.experiment.build_case(case), the same function its `--dry-run` uses, and writes what
its main() writes for a dry run:
  out/poc/requests/<id>_<cond>.json   {"model", "messages": api_messages(history), "tools", "temperature", "top_p"}
  out/poc/meta_<id>.json, out/poc/state_<id>.json
and two more things that let a GPU job (without the replay) run the sampling exactly like poc.experiment.sample():
  out/poc/freshlog_<id>.json   the engine state at t (latest map, versions, snapshots), so A3's latest()/history()
                               tool calls are answered as answer_freshlog_call() would
  out/poc/build_status.jsonl   one line per case: ok, or the error (one failing case does not stop the rest, and its
                               main() has no per-case try/except, so a single bad case would end the whole dry run)
Two checks its dry run does not make:
  * stale_check: is the failed edit's search text really missing from the current file and present in an older
    version? If it is in the current file, either the failure had another cause or the replay rebuilt the file wrongly
    (with the unpatched replay, ct_qwen_masking pytest-7982 step 61 looked exactly like this; with the patches it is a
    valid stale moment). The analysis keeps only cases with valid_stale == true.
  * B1 is not written when there is no FreshLog message (precheck None): build_case would render the observation
    as the literal text "None".
Run inside an extracted copy of the FreshLog code:   POC_CASES=cases.yaml python3 poc_build_cases.py
"""
import json
import os
import shutil
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.getcwd())
from fstale.common import contains                         # noqa: E402  (FreshLog code)
from fstale.parse_sweagent import parse                    # noqa: E402  (FreshLog code)
from poc.experiment import OUT, api_messages, build_case   # noqa: E402  (FreshLog code)
from poc.replay import load_cases, traj_path               # noqa: E402  (FreshLog code)


def cleanup_worktree(case):
    """The replay's checkout() leaves one full worktree per case; remove it so hundreds of cases fit on the job's disk."""
    from poc.replay import REPOS, WORK   # noqa: E402  (FreshLog paths)
    name = case["repo"].rstrip("/").split("/")[-1].removesuffix(".git")
    dst = os.path.join(WORK, case["id"])
    if os.path.isdir(dst):
        subprocess.run(["git", "-C", os.path.join(REPOS, name), "worktree", "remove", "--force", dst],
                       check=False, capture_output=True)
        shutil.rmtree(dst, ignore_errors=True)


def main():
    os.makedirs(os.path.join(OUT, "requests"), exist_ok=True)
    status_path = os.path.join(OUT, "build_status.jsonl")
    only = set(sys.argv[1:])
    cases = load_cases()
    print(f"{len(cases)} cases in {os.environ.get('POC_CASES')}", flush=True)
    for i, case in enumerate(cases, 1):
        if only and case["id"] not in only:
            continue
        t0 = time.time()
        try:
            fl, root, conds, meta = build_case(case)
            meta["model"] = "(set by the sampler)"
            with open(os.path.join(OUT, f"meta_{case['id']}.json"), "w") as fh:
                json.dump(meta, fh, indent=1, default=str)
            key = case["file"]
            with open(os.path.join(OUT, f"state_{case['id']}.json"), "w") as fh:     # same content as its main()
                json.dump({"file": key, "current": fl.snapshots[fl.latest[key]["hash"]],
                           "old": [fl.snapshots[v["hash"]] for v in fl.history(key)[:-1] if v["hash"]]}, fh)
            # only what answer_freshlog_call reads: latest map, version list, and the CURRENT text of each file
            keep = {v["hash"] for v in fl.latest.values() if v["hash"]}
            with open(os.path.join(OUT, f"freshlog_{case['id']}.json"), "w") as fh:
                json.dump({"latest": fl.latest, "versions": fl.versions,
                           "snapshots": {h: t for h, t in fl.snapshots.items() if h in keep}}, fh)
            events, _ = parse(traj_path(case))
            ed = events[case["t"]]["edit"] or {}
            search = ed.get("search") or ""
            cur = fl.snapshots[fl.latest[key]["hash"]]
            olds = [fl.snapshots[v["hash"]] for v in fl.history(key)[:-1] if v["hash"]]
            chk = {"search_chars": len(search), "in_current_exact": search in cur, "in_current_tolerant": contains(cur, search),
                   "in_older_version": any(contains(o, search) for o in olds)}
            chk["valid_stale"] = bool(search) and not chk["in_current_tolerant"] and chk["in_older_version"]
            meta["stale_check"] = chk
            with open(os.path.join(OUT, f"meta_{case['id']}.json"), "w") as fh:
                json.dump(meta, fh, indent=1, default=str)
            if meta["precheck"] is None:
                conds.pop("B1", None)
            for name, cond in conds.items():
                req = {"model": "(set by the sampler)", "messages": api_messages(cond["history"]), "tools": cond["tools"],
                       "temperature": meta["temperature"], "top_p": meta["top_p"]}
                with open(os.path.join(OUT, "requests", f"{case['id']}_{name}.json"), "w") as fh:
                    json.dump(req, fh)
            st = {"case": case["id"], "ok": True, "seconds": round(time.time() - t0, 1), "conds": sorted(conds),
                  "fidelity": meta["fidelity"], "precheck": meta["precheck"] is not None, "labels": len(meta["labels"]),
                  "stale_check": chk}
        except Exception as e:
            st = {"case": case["id"], "ok": False, "seconds": round(time.time() - t0, 1),
                  "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        cleanup_worktree(case)
        with open(status_path, "a") as fh:
            fh.write(json.dumps(st) + "\n")
        f = st.get("fidelity") or {}
        sc = st.get("stale_check") or {}
        print(f"[{i}/{len(cases)}] {case['id']}: {'ok' if st['ok'] else 'FAILED ' + st['error'][:160]} "
              f"({st['seconds']} s; views {f.get('views_matched')}/{f.get('views_checked')}, "
              f"target {f.get('target_matched')}/{f.get('target_views')}; valid stale {sc.get('valid_stale')})", flush=True)


if __name__ == "__main__":
    main()
