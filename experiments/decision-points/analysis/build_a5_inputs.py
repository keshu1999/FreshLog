"""Build the inputs for check A5: Qwen3-32B's next action after a failed stale edit, recorded error (B0) vs v2's reply (V2).

For each of the 574 main-analysis moments of the v1 run it takes the v1 run's B0 request (the re-query right after the
stale edit failed, as SWE-agent sends it) and makes V2 by replacing only the tool's error message with v2's reply
(check_edit of freshlog/poc/freshlog/v2_as_run.py, the code the v2 run used, with the versions and steps the
build job stored). Where the
error sits in the last message is found by comparing B0 with B1 (FreshLog v1's message, same template): their common
prefix and suffix are the template, and B1's middle must equal the build job's saved v1 message (meta precheck).
Everything else (history, tools, sampling settings) is byte-identical to B0. Checked for every moment, or it stops.

Output: a poc_inputs.tgz the Step 6 sampling job reads (poc/build_status.jsonl with only the main-analysis rows,
poc/freshlog_<case>.json, poc/requests/<case>_B0.json and <case>_V2.json), plus v2_replies.csv (verdict per moment).

  python3 analysis/build_a5_inputs.py --poc data/v1_inputs/poc --out pipeline/07_v2_check
  python3 analysis/build_a5_inputs.py --poc data/v1_inputs/poc --out out/v2_inputs_fixed --v2 fixed   # with v2.py
"""
import argparse
import csv
import importlib
import io
import json
import os
import shlex
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))


def common_affixes(a, b):
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    j = 0
    while j < min(len(a), len(b)) - i and a[-1 - j] == b[-1 - j]:
        j += 1
    return i, j


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--poc", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--measurement", default=os.path.join(REPO, "freshlog"))
    ap.add_argument("--v2", choices=("as_run", "fixed"), default="as_run",
                    help="as_run: poc/freshlog/v2_as_run.py, the code the v2 run used (default). fixed: poc/freshlog/v2.py, "
                         "whose conflict reply names the repeated quote only when the quote repeats")
    a = ap.parse_args()
    sys.path.insert(0, os.path.abspath(a.measurement))
    check_edit = importlib.import_module("poc.freshlog." + ("v2_as_run" if a.v2 == "as_run" else "v2")).check_edit

    rows, members, status_lines = [], {}, []
    for line in open(os.path.join(a.poc, "build_status.jsonl")):
        b = json.loads(line)
        fid = b.get("fidelity") or {}
        if not (b.get("ok") and (b.get("stale_check") or {}).get("valid_stale")
                and fid.get("target_matched") == fid.get("target_views")):
            continue
        cid = b["case"]
        meta = json.load(open(os.path.join(a.poc, f"meta_{cid}.json")))
        case = meta["case"] if isinstance(meta["case"], dict) else __import__("ast").literal_eval(meta["case"])
        fl = json.load(open(os.path.join(a.poc, f"freshlog_{cid}.json")))
        b0 = json.load(open(os.path.join(a.poc, "requests", f"{cid}_B0.json")))
        b1 = json.load(open(os.path.join(a.poc, "requests", f"{cid}_B1.json")))
        if b0["messages"][:-1] != b1["messages"][:-1] or b0.get("tools") != b1.get("tools"):
            sys.exit(f"stop: {cid}: B0 and B1 differ before the last message")
        t0, t1 = b0["messages"][-1]["content"], b1["messages"][-1]["content"]
        pre, suf = common_affixes(t0, t1)
        if t1[pre:len(t1) - suf] != meta["precheck"]:
            # the template's own text can touch the message: widen the middle until B1's middle is the saved message
            k = t1.find(meta["precheck"])
            if k < 0:
                sys.exit(f"stop: {cid}: the saved v1 message is not in the B1 request")
            pre, suf = min(pre, k), min(suf, len(t1) - k - len(meta["precheck"]))
            if t1[pre:len(t1) - suf] != meta["precheck"]:
                sys.exit(f"stop: {cid}: cannot isolate the tool message in the B1 request")
        key = case["file"]
        # steps and sources from the FreshLog file, texts from the state file: the build job saved only the current
        # snapshot in freshlog_<case>.json, and the older texts, in history order, as state["old"] (experiment.py main)
        st = json.load(open(os.path.join(a.poc, f"state_{cid}.json")))
        hist, olds = fl["versions"][key], iter(st["old"])
        vs = [{"step": v["step"], "text": (next(olds) if v["hash"] else ""), "source": v["source"]} for v in hist[:-1]]
        vs.append({"step": hist[-1]["step"], "text": st["current"], "source": hist[-1]["source"]})
        if next(olds, None) is not None:
            sys.exit(f"stop: {cid}: more old texts than stored versions")
        search, replace = shlex.split(meta["recorded_action_t"].split(None, 1)[1])[:2]
        v = check_edit(vs, search, replace, key)
        if v.kind not in ("already_applied", "clean_merge", "conflict") or not v.reply:
            sys.exit(f"stop: {cid}: unexpected verdict {v.kind}")
        v2 = json.loads(json.dumps(b0))
        v2["messages"][-1]["content"] = t0[:pre] + v.reply + t0[len(t0) - suf:]
        members[f"poc/requests/{cid}_B0.json"] = json.dumps(b0).encode()
        members[f"poc/requests/{cid}_V2.json"] = json.dumps(v2).encode()
        members[f"poc/freshlog_{cid}.json"] = open(os.path.join(a.poc, f"freshlog_{cid}.json"), "rb").read()
        status_lines.append(line.rstrip("\n"))
        rows.append({"case": cid, "dataset": case["dataset"], "verdict": v.kind, "source_step": v.source_step,
                     "changed_steps": " ".join(map(str, v.changed_steps)), "recorded_error_chars": len(t0) - pre - suf,
                     "v2_reply_chars": len(v.reply)})
    members["poc/build_status.jsonl"] = ("\n".join(status_lines) + "\n").encode()
    os.makedirs(a.out, exist_ok=True)
    tgz = os.path.join(a.out, "poc_inputs.tgz")
    with tarfile.open(tgz, "w:gz") as tf:
        for name in sorted(members):
            data = members[name]
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode = len(data), 0, 0o644
            tf.addfile(ti, io.BytesIO(data))
    with open(os.path.join(a.out, "v2_replies.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    kinds = {}
    for r in rows:
        kinds[r["verdict"]] = kinds.get(r["verdict"], 0) + 1
    print(f"{len(rows)} moments, verdicts {kinds}. Wrote {tgz} ({os.path.getsize(tgz):,} bytes) and v2_replies.csv")


if __name__ == "__main__":
    main()
