"""Turn the detector's output on the recorded OpenHands runs into per-dataset files and the flag report.

    python3 code/flag_report.py --r1 R1

R1 holds what `code/oh_adapter.py` wrote, one folder per dataset tag (the README gives the commands):
  R1/out/swe_rebench_oh_strat5000/   index.csv, inclusion.csv, raw/swe_rebench_oh/*.json, det/summary.jsonl, det/stale.jsonl
  R1/out/swegym_oh_all/              index.csv, raw/swegym_oh/*.json, det/summary.jsonl, det/stale.jsonl
For each dataset this writes R1/<dataset>/:
  summary.jsonl, stale.jsonl   the detector's rows plus framework, model and track, and in stale.jsonl attempt_index
                               (position among the confident failed stale edits, S1/S2/S3 with consequence
                               failed_edit, on the same run + file; null for other flags)
  sampling.csv                 inclusion probability per run (SWE-rebench: equal; SWE-Gym: 1, the whole dataset)
and R1/FLAG_REPORT.md with the flag measures per dataset and model. The replay's build (`code/build_moments.py
prepare`) and the audit's sample (`code/audit_sample.py`) read these files.

These are FLAGS, not validated prevalence: precision comes from the blind validation audit (plans/AUDIT_PROTOCOL.md).
S3? (tentative: an unrecorded script change) is reported apart and left out of the headline counts: a development
audit before the measurement found trailing-whitespace mismatches behind it on OpenHands.
"Recovery" is the detector's: steps until the next successful edit of that file (it may still be wrong) and the
observation tokens in that stretch.

The measurement used a version of this script that also wrote the work files of the team's own bookkeeping (a
manifest and a status note per dataset). They are left out here. The files above and the report's tables are the same.
"""
import argparse
import csv
import json
import os
import statistics as st
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIDENT = ("S1", "S2", "S3")
DATASETS = {
    "swe_rebench_oh": {"tag": "swe_rebench_oh_strat5000", "manifest": "manifest_swe_rebench.json",
                       "hf": "nebius/SWE-rebench-openhands-trajectories", "frame": 67074,
                       "design": "systematic over strata resolved x length bin (tool calls <=30, 31-60, 61-99, 100 = cap) "
                                 "x repo, random order within strata, seed 0: proportional allocation, equal probability",
                       "case": "B"},
    "swegym_oh": {"tag": "swegym_oh_all", "manifest": "manifest_swegym.json",
                  "hf": "SWE-Gym/OpenHands-Sampled-Trajectories", "frame": 6055, "design": "every run", "case": "A"},
}


def model_of(ds, group):
    if ds == "swe_rebench_oh":
        return "Qwen/Qwen3-Coder-480B-A35B-Instruct"   # dataset card; OpenHands v0.54.0
    return str(group).split("_maxiter")[0]           # SWE-Gym run_id, e.g. gpt-4o-2024-08-06_maxiter_30_N_...


def write_jsonl(path, rows):
    with open(path, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")


def med(xs):
    return f"{st.median(xs):g}" if xs else "–"


def pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "–"


def length_matched(summ, flag_runs):
    """Runs with >= 1 headline flag, resolved vs unresolved, inside deciles of tool steps; the difference is averaged
    with each decile weighted by its share of all runs (direct standardisation)."""
    order = sorted(summ, key=lambda s: (s["tool_steps"], s["traj_id"]))
    n = len(order)
    rows, diffs = [], []
    for d in range(10):
        part = order[d * n // 10:(d + 1) * n // 10]
        if not part:
            continue
        res = [s for s in part if s["resolved"] is True]
        unr = [s for s in part if s["resolved"] is False]
        a = sum(s["traj_id"] in flag_runs for s in res)
        b = sum(s["traj_id"] in flag_runs for s in unr)
        ra = a / len(res) if res else None
        rb = b / len(unr) if unr else None
        rows.append((d + 1, part[0]["tool_steps"], part[-1]["tool_steps"], len(res), ra, len(unr), rb))
        if ra is not None and rb is not None:
            diffs.append((len(part), rb - ra))
    w = sum(x for x, _ in diffs)
    return rows, (sum(x * d for x, d in diffs) / w if w else None)


def measures(summ, stale):
    head = [s for s in stale if s["stale_type"] != "S3?"]
    tent = [s for s in stale if s["stale_type"] == "S3?"]
    runs, steps = len(summ), sum(s["steps"] for s in summ)
    flag_runs = {s["traj_id"] for s in head}
    fe = [s for s in head if s["consequence"] == "failed_edit"]
    rec_steps = [s["recovery_steps"] for s in fe if s.get("recovery_steps") is not None]
    rec_tok = [s["recovery_tokens"] for s in fe if s.get("recovery_tokens") is not None]
    return {
        "runs": runs, "steps": steps, "flags": len(head), "s3q": len(tent),
        "per_run": len(head) / runs if runs else 0, "per_100": 100 * len(head) / steps if steps else 0,
        "runs_affected": len(flag_runs), "flag_runs": flag_runs,
        "types": Counter(s["stale_type"] for s in head), "cons": Counter(s["consequence"] for s in head),
        "src_vis": sum(bool(s.get("source_visible")) for s in head),
        "fresh_vis": sum(bool(s.get("fresh_content_visible")) for s in head),
        "own": sum(s.get("belief_source") == "own_edit" for s in head),
        "fe": len(fe), "rec_steps": rec_steps, "rec_tok": rec_tok,
        "never_rec": sum(bool(s.get("never_recovered")) for s in fe),
        "edit_attempts": sum(s["edit_attempts"] for s in summ), "not_found": sum(s["edit_not_found"] for s in summ),
        "resolved": sum(s["resolved"] is True for s in summ),
        "capped": sum(s["tool_steps"] >= 100 for s in summ),
    }


def table(groups):
    out = ["| | " + " | ".join(g for g, _ in groups) + " |", "|---|" + "---|" * len(groups)]
    rows = [
        ("runs (resolved)", lambda m: f"{m['runs']:,} ({pct(m['resolved'], m['runs'])})"),
        ("steps", lambda m: f"{m['steps']:,}"),
        ("edit attempts / not found", lambda m: f"{m['edit_attempts']:,} / {m['not_found']:,}"),
        ("**flags** (S1/S2/S3, all consequences)", lambda m: f"**{m['flags']:,}**"),
        ("flags per run", lambda m: f"{m['per_run']:.3f}"),
        ("flags per 100 steps", lambda m: f"{m['per_100']:.3f}"),
        ("runs with >= 1 flag", lambda m: f"{m['runs_affected']:,} ({pct(m['runs_affected'], m['runs'])})"),
        ("S1 / S2 / S3", lambda m: f"{m['types']['S1']} / {m['types']['S2']} / {m['types']['S3']}"),
        ("failed edit / silent duplicate / line number", lambda m: f"{m['cons']['failed_edit']} / "
         f"{m['cons']['silent_duplicate_edit']} / {m['cons']['line_number_after_change']}"),
        ("stale source still visible in context (assuming full history)", lambda m: pct(m["src_vis"], m["flags"])),
        ("fresh content visible in context (assuming full history)", lambda m: pct(m["fresh_vis"], m["flags"])),
        ("own-edit share (belief from the agent's own edit)", lambda m: pct(m["own"], m["flags"])),
        ("failed stale edits: median steps to the next successful edit of the file",
         lambda m: f"{med(m['rec_steps'])} (n={len(m['rec_steps'])})"),
        ("... median observation tokens in that stretch", lambda m: med(m["rec_tok"])),
        ("... no later successful edit of the file", lambda m: f"{m['never_rec']} of {m['fe']}"),
        ("*S3? (tentative, apart)*", lambda m: f"*{m['s3q']}*"),
        ("runs at the 100-call cap", lambda m: pct(m["capped"], m["runs"])),
    ]
    for name, f in rows:
        out.append(f"| {name} | " + " | ".join(f(m) for _, m in groups) + " |")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--r1", required=True, help="the folder with out/<tag>/ from the adapter; outputs go here too")
    ap.add_argument("--manifests", default=os.path.join(HERE, "..", "data"), help="the folder with manifest_*.json")
    a = ap.parse_args()
    rep = ["# Recorded OpenHands runs: stale-edit flags", "",
           "Detector `fstale` at version `8bd65c1`, unchanged, with `code/oh_adapter.py`.", "",
           "**These are flags, not validated prevalence.** Precision and the miss rate come from the blind validation "
           "audit (`plans/AUDIT_PROTOCOL.md`, scored by `code/audit_score.py`). `S3?` is shown apart and left out of every "
           "headline number. \"Steps to the next successful edit\" and its observation tokens are the detector's recovery "
           "measures: the next edit may still be wrong.", ""]
    for ds, cfg in DATASETS.items():
        src = os.path.join(a.r1, "out", cfg["tag"])
        man_in = json.load(open(os.path.join(a.manifests, cfg["manifest"])))["datasets"][cfg["tag"]]
        index = {r["id"]: r for r in csv.DictReader(open(os.path.join(src, "index.csv")))}
        summ = [json.loads(x) for x in open(os.path.join(src, "det", "summary.jsonl"))]
        stale = [json.loads(x) for x in open(os.path.join(src, "det", "stale.jsonl"))]
        for s in summ:
            s.update(framework="openhands", track="openhands", model=model_of(ds, index[s["traj_id"]]["group"]))
        mod = {s["traj_id"]: s["model"] for s in summ}
        pos = defaultdict(int)
        for s in sorted(stale, key=lambda x: (x["traj_id"], x["file"], x["step"])):
            s.update(framework="openhands", track="openhands", model=mod[s["traj_id"]])
            if s["stale_type"] in CONFIDENT and s["consequence"] == "failed_edit":
                pos[(s["traj_id"], s["file"])] += 1
                s["attempt_index"] = pos[(s["traj_id"], s["file"])]
            else:
                s["attempt_index"] = None
        out = os.path.join(a.r1, ds)
        os.makedirs(out, exist_ok=True)
        write_jsonl(os.path.join(out, "summary.jsonl"), summ)
        write_jsonl(os.path.join(out, "stale.jsonl"), stale)
        with open(os.path.join(out, "sampling.csv"), "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["traj_id", "inclusion_prob", "resolved", "len_bin", "group"])
            inc = os.path.join(src, "inclusion.csv")
            if os.path.exists(inc):
                for r in csv.DictReader(open(inc)):
                    w.writerow([r["id"], r["inclusion_prob"], r["resolved"], r["len_bin"], r["group"]])
            else:
                for s in summ:
                    w.writerow([s["traj_id"], "1.0", s["resolved"], "", index[s["traj_id"]]["group"]])

        groups = [("all", measures(summ, stale))]
        models = Counter(s["model"] for s in summ)
        if len(models) > 1:
            for mname, _ in models.most_common():
                ids = {s["traj_id"] for s in summ if s["model"] == mname}
                groups.append((mname, measures([s for s in summ if s["traj_id"] in ids],
                                               [s for s in stale if s["traj_id"] in ids])))
        rep += [f"## {ds}", "", f"`{cfg['hf']}` @ `{man_in['hf_commit'][:8]}`. Sample: {man_in['selection_rule']}. "
                f"Frame {cfg['frame']:,} runs. Folder `{ds}/`.", ""]
        rep += table(groups) + [""]
        rows, std = length_matched(summ, groups[0][1]["flag_runs"])
        rep += [f"**Length-matched, resolved vs unresolved** (runs with >= 1 flag, within deciles of tool steps; "
                f"weighted by decile size): unresolved minus resolved = "
                f"**{100 * std:+.1f} percentage points**." if std is not None else "Length-matched: not computable.", "",
                "| decile | tool steps | resolved n | with flag | unresolved n | with flag |", "|---|---|---|---|---|---|"]
        for d, lo, hi, nr, ra, nu, rb in rows:
            rep.append(f"| {d} | {lo}–{hi} | {nr} | {'–' if ra is None else f'{100 * ra:.1f}%'} | {nu} | "
                       f"{'–' if rb is None else f'{100 * rb:.1f}%'} |")
        rep.append("")
    rep += ["## Notes", "",
            "- **Visibility assumes the model saw the full recorded history.** The detector has no context processor for "
            "OpenHands (`context` = full history). In 200 sampled runs per dataset the recordings hold one system message, "
            "the task message (SWE-Gym sometimes a second user message), then call/reply pairs, with no inserted condensation "
            "summaries. Whether OpenHands showed the model a condensed view that it did not record is not checked; if it did, "
            "the visibility rows are upper bounds.",
            "- The length-matched comparison leaves out deciles with no resolved run (SWE-Gym's shortest runs, 2 to 5 tool "
            "steps, almost all unresolved). Each remaining decile is weighted by its number of runs.",
            "- SWE-rebench's runs come from one model, so it has no per-model split. SWE-Gym's models come from its `run_id`.",
            "- The validation audit draws its cases from these files (`code/audit_sample.py`).", ""]
    open(os.path.join(a.r1, "FLAG_REPORT.md"), "w").write("\n".join(rep))
    print("\n".join(rep))


if __name__ == "__main__":
    main()
