"""Build cases.jsonl for the frozen decision-point data of the v1 run.

  cd experiments/decision-points/analysis && R=../results/v1
  python3 -m analysis_v2.make_v1_cases $R/build_status.jsonl $R/cases_all.yaml $R/stale.jsonl \
      $R/cases_gemini.yaml $R/cases_qwen.yaml > analysis_v2/validation/v1_cases.jsonl

All five inputs are original files of the v1 run (byte-identical copies). Field choices:
  dataset         "complexity_trap" (the Hugging Face dataset). The v1 label (ct_raw, ct_masking, ct_summary,
                  ct_qwen_raw, ct_qwen_masking) names the recorded context setup and goes to context_config.
  attempt_index   position of the case's step among the confident failed stale edits (S1/S2/S3 with
                  consequence == failed_edit) of its run + file, 1-based, counted BEFORE the prompt filters.
                  This is the definition the later screens use. v1 run: 603 at 1.
  picked_by       "screen" if the moment is in the v1 screen files (cases_gemini.yaml + cases_qwen.yaml,
                  603 moments), else "earlier case file (<source>)" (the 15 hand-picked moments). cases_all.yaml
                  keeps the earlier source label for 10 screened moments, so its `source` is not used for this.
  task_id         swebench_verified/<instance> (the Complexity Trap runs are on SWE-bench Verified).
Fields the v1 run never recorded per case are null: dataset_revision, source_locator, raw_trajectory_sha256,
current_file_sha256, believed_version_sha256, prompt_sha256, prompt_tokens_a0.
"""
import json
import sys

import yaml

MAIN = "in_main_analysis"
CONFIDENT = ("S1", "S2", "S3")


def moment(dataset, traj, file, step):
    return dataset, traj, file, step


def main(status_path, cases_yaml, stale_path, *screen_yamls):
    if not screen_yamls:
        sys.exit("give the screen files (cases_gemini.yaml cases_qwen.yaml) after stale.jsonl")
    meta = {c["id"]: c for c in yaml.safe_load(open(cases_yaml))}
    screen = set()
    for p in screen_yamls:
        for c in yaml.safe_load(open(p)):
            screen.add(moment(c.get("dataset"), c["instance"], c.get("file"), c.get("t")))
    attempts, types = {}, {}
    for line in open(stale_path):
        e = json.loads(line)
        if e["consequence"] == "failed_edit" and e["stale_type"] in CONFIDENT:
            attempts.setdefault((e["dataset"], e["traj_id"], e["file"]), set()).add(e["step"])
            types[moment(e["dataset"], e["traj_id"], e["file"], e["step"])] = e["stale_type"]
    attempts = {k: sorted(v) for k, v in attempts.items()}
    for line in open(status_path):
        s = json.loads(line)
        c = meta.get(s["case"])
        if c is None:
            sys.exit(f"case {s['case']} not in {cases_yaml}")
        mom = moment(c.get("dataset"), c["instance"], c.get("file"), c.get("t"))
        steps = attempts.get(mom[:3], [])
        if c.get("t") not in steps:
            sys.exit(f"case {s['case']}: step {c.get('t')} is not a confident failed stale edit in {stale_path}")
        stale_type = s["case"].split("-")[0]
        if types[mom] != stale_type:
            sys.exit(f"case {s['case']}: name says {stale_type}, detector says {types[mom]}")
        fid, chk = s.get("fidelity") or {}, s.get("stale_check") or {}
        perfect = bool(fid.get("target_views")) and fid.get("target_matched") == fid.get("target_views")
        main_ok = bool(s.get("ok") and chk.get("valid_stale") and perfect)
        print(json.dumps({
            "case_uid": f"swe_agent/complexity_trap/{s['case']}",
            "case": s["case"],
            "track": "swe_agent",
            "dataset": "complexity_trap",
            "dataset_revision": None,
            "task_id": f"swebench_verified/{c['instance']}",
            "traj_id": c["instance"],
            "context_config": c.get("dataset"),
            "recording_model": "qwen3-32b" if "qwen" in (c.get("dataset") or "") else "gemini-2.5-flash",
            "file": c.get("file"),
            "step": c.get("t"),
            "attempt_index": steps.index(c.get("t")) + 1,
            "picked_by": "screen" if mom in screen else f"earlier case file ({c.get('source')})",
            "stale_type": stale_type,
            "source_locator": None,
            "raw_trajectory_sha256": None,
            "current_file_sha256": None,
            "believed_version_sha256": None,
            "prompt_sha256": None,
            "prompt_tokens_a0": None,
            "build_ok": bool(s.get("ok")),
            "valid_stale": bool(chk.get("valid_stale")),
            "target_perfect": perfect,
            MAIN: main_ok,
            "exclusion_reason": None if main_ok else ("build failed" if not s.get("ok") else
                                                       "not a valid stale moment" if not chk.get("valid_stale")
                                                       else "target views not all rebuilt"),
        }))


if __name__ == "__main__":
    main(*sys.argv[1:])
