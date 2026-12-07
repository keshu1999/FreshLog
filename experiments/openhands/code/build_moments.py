"""The replay's build: rebuild the target file and the A0 prompt at OpenHands stale-edit moments.

Runs inside an HTCondor CPU job. Inputs, prepared on a laptop by `prepare`:
  moments.csv   dataset, traj_id, step, file, stale_type, attempt_index, model (--n per dataset at random with seed 0, or --all)
  runs/<dataset>/<traj_id>.json   the recorded runs (adapter output, reused-id fix applied)
In the job, `build`:
  1. task metadata at pinned HF commits: SWE-Gym/SWE-Gym (instance_id is the start of the SWE-Gym run id) and
     nebius/SWE-rebench (test + filtered splits); for SWE-rebench runs, trajectory_id -> instance_id (and the tool
     schema) from nebius/SWE-rebench-openhands-trajectories (columns read: trajectory_id, instance_id, tools)
  2. per repo: git clone --filter=blob:none --no-checkout from GitHub (blobs fetched on demand)
  3. per moment: base text = git show <base_commit>:<file>; oh_rebuild.rebuild with tabs expanded and not, keep the mode
     with more matching checks; the A0 prompt = the recorded messages before the assistant message that makes the edit
  4. out/build_status.jsonl (one row per moment), out/states/<case>.json (scorer state), out/prompts/<case>.json
     ({"messages", "tools"}), out/summary.txt with the share of perfect rebuilds (the pilot needed >= 90%)

    python3 build_moments.py prepare --r1 <detector results> --out <job folder> --n 20                (laptop, pilot)
    python3 build_moments.py prepare --r1 <detector results> --out <job folder> --all --prefix d1    (laptop, replay)
    python3 build_moments.py build --in . --out out                                                  (job)
    python3 build_moments.py build --in . --out out --v2 --b1-wrapper
        (job, the replay's second build: --v2 adds V2, Amendment 2; --b1-wrapper keeps B0's text before "ERROR:\n" in B1, Amendment 3.
         Without either flag the output is exactly the frozen build's)
With --v2 the build also writes out/v2_replies.csv and out/cases_v2.jsonl (cases.jsonl + v2_verdict), and stops if a
main-analysis moment fails the V2 checks 3 or 4 (V2 differs from B0 only in the editor's message, and its
verdict is already_applied, clean_merge or conflict).
"""
import argparse
import csv
import hashlib
import glob
import json
import os
import random
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ENC = None
# K15 (plan section 5): a request over the input budget is not sent. Counted with cl100k on the whole request JSON,
# which overestimates Qwen's prompt tokens (pilot: 94,362 estimated vs 83,582 real for the largest request).
INPUT_BUDGET = 122880 - 8192
TAGS = {"swe_rebench_oh": "swe_rebench_oh_strat5000", "swegym_oh": "swegym_oh_all"}


def prepare(a):
    rng = random.Random(a.seed)
    os.makedirs(os.path.join(a.out, "runs"), exist_ok=True)
    rows = []
    for ds, tag in TAGS.items():
        stale = [json.loads(x) for x in open(os.path.join(a.r1, ds, "stale.jsonl"))]
        # ANALYSIS_PLAN §2: confident failed stale edits (S1/S2/S3, not S3?), attempt_index 1..5
        mom = sorted((s for s in stale if s["attempt_index"] is not None and 1 <= s["attempt_index"] <= 5
                      and s["stale_type"] in ("S1", "S2", "S3") and s.get("consequence") == "failed_edit"),
                     key=lambda s: (s["traj_id"], s["step"]))
        pick = mom if a.all else sorted(rng.sample(mom, min(a.n, len(mom))), key=lambda s: (s["traj_id"], s["step"]))
        os.makedirs(os.path.join(a.out, "runs", ds), exist_ok=True)
        for i, s in enumerate(pick, 1):
            shutil.copy(os.path.join(a.r1, "out", tag, "raw", ds, s["traj_id"] + ".json"), os.path.join(a.out, "runs", ds))
            rows.append({"case": f"openhands/{ds}/{a.prefix}-{i:02d}" if a.prefix == "d0" else f"openhands/{ds}/{a.prefix}-{i:03d}", "dataset": ds, "traj_id": s["traj_id"], "step": s["step"],
                         "file": s["file"], "stale_type": s["stale_type"], "attempt_index": s["attempt_index"],
                         "model": s["model"]})
    with open(os.path.join(a.out, "moments.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"[prepare] {len(rows)} moments, runs copied to {a.out}/runs")


def hf_parquet(repo, sha, dest, patterns):
    from huggingface_hub import snapshot_download
    snapshot_download(repo, repo_type="dataset", revision=sha, local_dir=dest, allow_patterns=patterns)
    return sorted(glob.glob(os.path.join(dest, "**", "*.parquet"), recursive=True))


def read_cols(files, cols, keep=None):
    import pyarrow.parquet as pq
    for f in files:
        pf = pq.ParquetFile(f)
        use = [c for c in cols if c in pf.schema_arrow.names]
        for b in pf.iter_batches(batch_size=2048, columns=use):
            for r in b.to_pylist():
                if keep is None or keep(r):
                    yield r


def a0_messages(msgs, step):
    """The recorded messages before the assistant message that holds tool call number `step` (0-based)."""
    k = 0
    for i, m in enumerate(msgs):
        if m.get("role") == "assistant":
            n = len(m.get("tool_calls") or [])
            if k + n > step:
                return msgs[:i], step - k
            k += n
    return msgs, None


def v2_checks(cid, vm, conds, b1_wrapper=False):
    """Spec checks 3 and 4 at a main-analysis moment; the build stops on the first failure."""
    if vm["verdict"] not in ("already_applied", "clean_merge", "conflict") or not vm["built"]:
        sys.exit(f"stop (V2 check 4): {cid}: verdict {vm['verdict']}")
    if (vm["source_step"], vm["changed_steps"]) != (vm.get("b1_source_step"), vm.get("b1_changed_steps")):
        sys.exit(f"stop (V2 check 4): {cid}: v2 steps {vm['source_step']} {vm['changed_steps']} != B1's "
                 f"{vm.get('b1_source_step')} {vm.get('b1_changed_steps')}")
    b0, v2 = conds["B0"], conds["V2"]
    w = vm["b0_wrapper"]
    if not w or not b0["messages"][-1]["content"].startswith(w) or not vm["b0_editor_message"]:
        sys.exit(f"stop (V2 check 3): {cid}: B0's reply has no ERROR:\\n wrapper or no editor's not-found message")
    same = ({k: x for k, x in b0.items() if k != "messages"} == {k: x for k, x in v2.items() if k != "messages"}
            and b0["messages"][:-1] == v2["messages"][:-1]
            and {k: x for k, x in b0["messages"][-1].items() if k != "content"} ==
            {k: x for k, x in v2["messages"][-1].items() if k != "content"}
            and v2["messages"][-1]["content"].startswith(w)
            and v2["messages"][-1]["content"].endswith(vm["b0_text_after_message"] or ""))
    if not same:
        sys.exit(f"stop (V2 check 3): {cid}: V2 differs from B0 outside the editor's message")
    if b1_wrapper and "B1" in conds:
        want = w[:-len("ERROR:\n")]
        b1 = conds["B1"]["messages"][-1]["content"]
        if not b1.startswith(want + "ERROR:\n") or b1[len(want):] != vm["b1_message"]:
            sys.exit(f"stop (Amendment 3): {cid}: B1 is not B0's text before ERROR:\\n + the frozen B1 message")


def build(a):
    global ENC
    import hashlib  # noqa: F401
    import oh_adapter
    import oh_conditions
    import oh_rebuild
    oh_adapter._fstale()
    from fstale.parse_openhands import parse
    from fstale.common import contains
    from huggingface_hub import HfApi
    try:
        import tiktoken
        ENC = tiktoken.get_encoding("cl100k_base")   # an estimate: Qwen's tokenizer differs by a few percent
    except Exception:
        ENC = None
    moments = list(csv.DictReader(open(os.path.join(a.inp, "moments.csv"))))
    shas = {r: HfApi().dataset_info(r).sha for r in ("SWE-Gym/SWE-Gym", "nebius/SWE-rebench",
                                                      "nebius/SWE-rebench-openhands-trajectories")}
    print("[build] HF commits:", shas, flush=True)
    meta = {}
    for r in read_cols(hf_parquet("SWE-Gym/SWE-Gym", shas["SWE-Gym/SWE-Gym"], "hf/swegym", ["*.parquet"]),
                       ["instance_id", "repo", "base_commit"]):
        meta[("swegym_oh", r["instance_id"])] = r
    for r in read_cols(hf_parquet("nebius/SWE-rebench", shas["nebius/SWE-rebench"], "hf/rebench", ["*.parquet"]),
                       ["instance_id", "repo", "base_commit"]):
        meta[("swe_rebench_oh", r["instance_id"])] = r
    want = {m["traj_id"] for m in moments if m["dataset"] == "swe_rebench_oh"}
    tr = {r["trajectory_id"]: r for r in read_cols(
        hf_parquet("nebius/SWE-rebench-openhands-trajectories", shas["nebius/SWE-rebench-openhands-trajectories"],
                   "hf/rebench_oh", ["*.parquet"]), ["trajectory_id", "instance_id", "tools"],
        keep=lambda r: r["trajectory_id"] in want)}
    shas["SWE-Gym/OpenHands-Sampled-Trajectories"] = HfApi().dataset_info("SWE-Gym/OpenHands-Sampled-Trajectories").sha
    gym_tools = {}
    for r in read_cols(hf_parquet("SWE-Gym/OpenHands-Sampled-Trajectories", shas["SWE-Gym/OpenHands-Sampled-Trajectories"],
                                  "hf/swegym_oh", ["*.parquet"]), ["run_id", "tools"]):
        gym_tools.setdefault(r["run_id"], r["tools"])
    print(f"[build] task metadata: {len(meta)} instances; {len(tr)} of {len(want)} SWE-rebench runs mapped; "
          f"SWE-Gym tools for {len(gym_tools)} run_ids", flush=True)
    os.makedirs(os.path.join(a.out, "states"), exist_ok=True)
    os.makedirs(os.path.join(a.out, "prompts"), exist_ok=True)
    rows = []
    k15_all = {}
    for m in moments:
        ds, tid, step, f = m["dataset"], m["traj_id"], int(m["step"]), m["file"]
        row = dict(m)
        inst = tr.get(tid, {}).get("instance_id") if ds == "swe_rebench_oh" else "__".join(tid.split("__")[:2])
        md = meta.get((ds, inst))
        row.update(instance_id=inst, task_id=(f"swe_rebench/{inst}" if ds == "swe_rebench_oh" else f"swe_gym/{inst}"))
        if not md:
            row.update(ok=False, reason="no task metadata for this instance")
            rows.append(row)
            continue
        repo_dir = os.path.join("repos", md["repo"].replace("/", "__"))
        if not os.path.isdir(repo_dir):
            r = subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout",
                                f"https://github.com/{md['repo']}.git", repo_dir], capture_output=True, text=True)
            if r.returncode:
                row.update(ok=False, reason="clone failed: " + r.stderr.strip()[-200:])
                rows.append(row)
                continue
        base = oh_rebuild.git_show(repo_dir, md["base_commit"], f)
        evs = parse(os.path.join(a.inp, "runs", ds, tid + ".json"))[0]
        res = {x: oh_rebuild.rebuild(evs, f, step, base, expand=x) for x in (True, False)}
        score = lambda r: r["target_views_matched"] + r["snippets_matched"] + r["edit_consistent"]
        best = max(res.values(), key=lambda r: (score(r), r["expand_tabs"]))
        msgs = json.load(open(os.path.join(a.inp, "runs", ds, tid + ".json")))
        a0, pos = a0_messages(msgs, step)
        if ds == "swe_rebench_oh":
            tools = tr.get(tid, {}).get("tools")
        else:
            rid = tid.split("__", 2)[2].split("__dup")[0]
            tools = gym_tools.get(rid)
        tools = json.loads(tools) if isinstance(tools, str) else tools
        case = m["case"].split("/")[-1]
        cid = f"{ds}__{case}"
        if not best["versions"]:
            # Amendment 1 (Dec 2, the first build stopped here): the file is not in the base commit and the editor never created it
            # (e.g. written by a shell command), so there is no version to rebuild or to build conditions from
            row.update({k: v for k, v in best.items() if k not in ("state", "versions")}, repo=md["repo"],
                       base_commit=md["base_commit"], ok=False, reason="no version of the target file (K14)")
            rows.append(row)
            print(f"  {m['case']}: no version of the target file", flush=True)
            continue
        json.dump({**best["state"], "case_uid": m["case"]}, open(os.path.join(a.out, "states", f"{cid}.json"), "w"))
        json.dump({"messages": a0, "tools": tools, "call_index_in_message": pos},
                  open(os.path.join(a.out, "prompts", f"{cid}.json"), "w"))
        amend = {k: True for k, on in (("v2", a.v2), ("b1_wrapper", a.b1_wrapper)) if on}
        conds, cmeta = oh_conditions.build(msgs, step, f, best, tools, contains, **amend)
        full = dict(conds)   # before the K15 drops, for the V2 checks
        a0_msgs = conds["A0"]["messages"]
        k15 = {}
        if ENC:
            for c in list(conds):
                n = len(ENC.encode(json.dumps(conds[c]), disallowed_special=()))
                if n > INPUT_BUDGET:
                    k15[c] = n
                    del conds[c]
        k15_all[cid] = k15
        os.makedirs(os.path.join(a.out, "poc", "requests"), exist_ok=True)
        for c, rq in conds.items():
            json.dump(rq, open(os.path.join(a.out, "poc", "requests", f"{cid}_{c}.json"), "w"))
        # the sampler loads a FreshLog engine state per case (only A3 uses it; A3 is not run here)
        json.dump({"latest": {}, "versions": {}, "snapshots": {}}, open(os.path.join(a.out, "poc", f"freshlog_{cid}.json"), "w"))
        call = oh_conditions.step_messages(msgs)[step][1]
        old_str = (json.loads(call["function"]["arguments"] or "{}") or {}).get("old_str") or ""
        cur = best["state"]["current"]
        in_exact, in_tol = old_str in cur, contains(cur, old_str)
        olds = [v for v in best["versions"][:-1] if contains(v, old_str)]
        valid = (not in_tol) and bool(olds)
        a0_tokens = len(ENC.encode(json.dumps(a0_msgs), disallowed_special=())) if ENC else None
        row["poc"] = {"case": cid, "ok": bool(best["perfect"]) and bool(tools), "conds": sorted(conds),
                      "fidelity": {"views_matched": best["target_views_matched"], "views_checked": best["target_views"],
                                   "target_matched": best["target_views_matched"], "target_views": best["target_views"]},
                      "precheck": cmeta["precheck"], "labels": cmeta["labels"],
                      "k15_dropped": {c: f"{n} cl100k tokens > {INPUT_BUDGET:,} input budget" for c, n in k15.items()},
                      "stale_check": {"search_chars": len(old_str), "in_current_exact": in_exact,
                                      "in_current_tolerant": in_tol, "in_older_version": bool(olds), "valid_stale": valid},
                      "case_uid": m["case"], "attempt_index": int(m["attempt_index"]), "track": "openhands"}
        if a.v2:
            vm = cmeta["v2"]
            row["poc"]["v2"] = vm
            if bool(best["perfect"]) and bool(tools) and valid:
                v2_checks(cid, {**vm, "b1_message": cmeta["precheck"]}, full, a.b1_wrapper)
            if vm["built"]:
                row["v2_row"] = {"case": cid, "dataset": ds, "task_id": row["task_id"], "verdict": vm["verdict"],
                                 "source_step": vm["source_step"], "changed_steps": " ".join(map(str, vm["changed_steps"])),
                                 "recorded_error_chars": vm["b0_editor_message_chars"], "v2_reply_chars": vm["reply_chars"],
                                 "v2_k15_dropped": "V2" in k15, "b0_text_after_message": bool(vm["b0_text_after_message"])}
        sha = lambda t: hashlib.sha256(t.encode("utf-8", "surrogateescape")).hexdigest()
        row["cases_row"] = {
            "case_uid": m["case"], "track": "openhands", "dataset": ds,
            "dataset_revision": shas["nebius/SWE-rebench-openhands-trajectories" if ds == "swe_rebench_oh"
                                     else "SWE-Gym/OpenHands-Sampled-Trajectories"],
            "task_id": row["task_id"], "traj_id": tid, "context_config": "full history", "recording_model": m["model"],
            "source_locator": (f"hf:nebius/SWE-rebench-openhands-trajectories@{shas['nebius/SWE-rebench-openhands-trajectories'][:8]}"
                               f"#trajectory_id={tid}" if ds == "swe_rebench_oh" else
                               f"hf:SWE-Gym/OpenHands-Sampled-Trajectories@{shas['SWE-Gym/OpenHands-Sampled-Trajectories'][:8]}"
                               f"#instance_id+run_id={tid}"),
            "raw_trajectory_sha256": sha(json.dumps(msgs, sort_keys=True)),
            "file": f, "step": step, "attempt_index": int(m["attempt_index"]), "stale_type": m["stale_type"],
            "current_file_sha256": sha(cur), "believed_version_sha256": sha(olds[-1]) if olds else None,
            "prompt_sha256": sha(json.dumps(a0_msgs, sort_keys=True)), "prompt_tokens_a0": a0_tokens,
            "build_ok": bool(best["perfect"]) and bool(tools), "valid_stale": valid, "target_perfect": bool(best["perfect"]),
            "in_main_analysis": bool(best["perfect"]) and bool(tools) and valid,
            "exclusion_reason": "" if (best["perfect"] and tools and valid) else
            ("rebuild not perfect" if not best["perfect"] else "no tool schema" if not tools else "not a valid stale moment")}
        row.update({k: v for k, v in best.items() if k not in ("state", "versions")}, repo=md["repo"], base_commit=md["base_commit"],
                   ok=best["perfect"], both_modes_perfect=res[True]["perfect"] and res[False]["perfect"],
                   a0_messages=len(a0), reason="" if best["perfect"] else
                   ("shell write to the target (K14)" if best["shell_write"] else
                    "no check available" if score(best) == 0 and not best["mismatches"] else "rebuild disagrees with the run"))
        rows.append(row)
        print(f"  {m['case']}: perfect={best['perfect']} views {best['target_views_matched']}/{best['target_views']} "
              f"snippets {best['snippets_matched']}/{best['snippets']} edits {best['edit_consistent']}/{best['edit_checks']}"
              f" base={'yes' if base is not None else 'absent'}", flush=True)
    with open(os.path.join(a.out, "build_status.jsonl"), "w") as fh:
        for r in rows:
            fh.write(json.dumps({k: v for k, v in r.items() if k not in ("poc", "cases_row")}) + "\n")
    os.makedirs(os.path.join(a.out, "poc"), exist_ok=True)
    with open(os.path.join(a.out, "poc", "build_status.jsonl"), "w") as fh:
        for r in rows:
            if r.get("poc"):
                fh.write(json.dumps(r["poc"]) + "\n")
    with open(os.path.join(a.out, "cases.jsonl"), "w") as fh:
        for r in rows:
            if r.get("cases_row"):
                fh.write(json.dumps(r["cases_row"]) + "\n")
    json.dump({c: d for c, d in k15_all.items() if d}, open(os.path.join(a.out, "K15_dropped.json"), "w"), indent=1)
    if a.v2:
        v2rows = [r["v2_row"] for r in rows if r.get("v2_row")]
        with open(os.path.join(a.out, "v2_replies.csv"), "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["case", "dataset", "task_id", "verdict", "source_step", "changed_steps",
                                               "recorded_error_chars", "v2_reply_chars", "v2_k15_dropped",
                                               "b0_text_after_message"])
            w.writeheader()
            w.writerows(v2rows)
        with open(os.path.join(a.out, "cases_v2.jsonl"), "w") as fh:
            for r in rows:
                if r.get("cases_row"):
                    sent = r.get("v2_row") and not r["v2_row"]["v2_k15_dropped"]
                    fh.write(json.dumps({**r["cases_row"], "v2_verdict": r["v2_row"]["verdict"] if sent else None}) + "\n")
    lines = ["# Build summary", f"HF commits: {json.dumps(shas)}"]
    for ds in TAGS:
        rs = [r for r in rows if r["dataset"] == ds]
        ok = sum(bool(r.get("ok")) for r in rs)
        lines.append(f"{ds}: {ok} of {len(rs)} perfect rebuilds ({100 * ok / len(rs):.0f}%); the pilot needed >= 90%")
        for r in rs:
            if not r.get("ok"):
                lines.append(f"  not perfect: {r['case']} ({r.get('reason')})")
    allok = sum(bool(r.get("ok")) for r in rows)
    pr = [r["poc"] for r in rows if r.get("poc")]
    lines.append(f"requests: {sum(len(p['conds']) for p in pr)} built for {len(pr)} moments; sampler-ready (ok): "
                 f"{sum(p['ok'] for p in pr)}; valid_stale: {sum(p['stale_check']['valid_stale'] for p in pr)}; "
                 f"B1 built: {sum('B1' in p['conds'] for p in pr)}; A2 with >= 1 label: {sum(bool(p['labels']) for p in pr)}")
    lines.append(f"K15: {sum(bool(d) for d in k15_all.values())} moments with requests over the input budget, "
                 f"{sum(len(d) for d in k15_all.values())} requests not built ({json.dumps({c: sorted(d) for c, d in k15_all.items() if d})})")
    cr = [r["cases_row"] for r in rows if r.get("cases_row")]
    for ds in TAGS:
        lines.append(f"main analysis {ds}: {sum(c['in_main_analysis'] for c in cr if c['dataset'] == ds)}")
    if a.v2:
        lines.append(f"V2: v2 code sha256 {oh_conditions.V2_CODE_SHA256} (the replay's v2.py: sha256 {oh_conditions.V2_SHA256})")
        for ds in TAGS:
            mr = [r for r in rows if r.get("cases_row", {}).get("in_main_analysis") and r["dataset"] == ds]
            vc = {}
            for r in mr:
                if r.get("v2_row") and not r["v2_row"]["v2_k15_dropped"]:
                    vc[r["v2_row"]["verdict"]] = vc.get(r["v2_row"]["verdict"], 0) + 1
            hasb0 = sum("B0" in r["poc"]["conds"] for r in mr)
            after = sum(bool(r.get("v2_row", {}).get("b0_text_after_message")) for r in mr)
            lines.append(f"V2 {ds}: {sum(vc.values())} of {hasb0} main moments with B0 have V2; verdicts {json.dumps(vc, sort_keys=True)}; "
                         f"B0 replies with text after the editor's message: {after}")
    if a.b1_wrapper:
        lines.append("B1: Amendment 3 (--b1-wrapper): B0's text before ERROR:\\n kept in B1")
    lines.append(f"RESULT: BUILD {'PASSED' if allok >= 0.9 * len(rows) else 'BELOW 90%'} ({allok} of {len(rows)})")
    open(os.path.join(a.out, "summary.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def main():
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("prepare"); x.add_argument("--r1", required=True); x.add_argument("--out", required=True)
    x.add_argument("--n", type=int, default=20); x.add_argument("--seed", type=int, default=0)
    x.add_argument("--all", action="store_true", help="every eligible moment (the replay), not a random --n")
    x.add_argument("--prefix", default="d0", help="case id prefix: d0 (pilot) or d1 (replay)")
    x = s.add_parser("build"); x.add_argument("--in", dest="inp", required=True); x.add_argument("--out", required=True)
    x.add_argument("--v2", action="store_true", help="also build V2 (Amendment 2); without it the output is unchanged")
    x.add_argument("--b1-wrapper", action="store_true",
                   help="B1 keeps B0's text before ERROR:\\n (Amendment 3); without it B1 is the frozen one")
    a = p.parse_args()
    {"prepare": prepare, "build": build}[a.cmd](a)


if __name__ == "__main__":
    main()
