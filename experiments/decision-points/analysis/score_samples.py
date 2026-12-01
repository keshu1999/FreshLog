"""Score raw decision-point samples into samples.csv.gz (columns below).

  python3 analysis/score_samples.py --raw <folders or .tgz> --states <folder or .tgz with state_<case>.json> \
      --cases <cases.jsonl> --model qwen3-32b --out samples.csv.gz \
      [--measurement ../../freshlog] [--classify FILE.py:FUNCTION] [--compare <reference samples.csv(.gz)>]

One row per sampled answer, in the v1 run's order: (case, cond) sorted, then each sample file's own order.
Columns: the v1 run's case,cond,sample,seed,class,used_freshlog_tool,action,args_not_object,prompt_tokens,
completion_tokens, then case_uid, model, attempt_index (joined from --cases by `case`).
  class               classify() from the FreshLog code (freshlog/poc/score.py), or the function named by
                      --classify (for example a scorer for another agent's tools)
  used_freshlog_tool  final_call()
  action              short(), cut to 300 characters. Arguments that are not a JSON object are written as the
                      v1 run wrote them ("<name> (arguments not a JSON object) <arguments>"), so old and new files agree
  prompt_tokens, completion_tokens   the first model call's usage
Raw input: files named <case>_<cond>.jsonl (one JSON record per sample, {"sample", "seed", "trace"}). Files ending in
.errors.jsonl and plan_shard*.json are skipped. --compare checks every v1 column against a reference file, row by
row, and exits 1 on any difference. The gate: the v1 run's own results/v1/samples.csv.gz (292,300 rows).
Standard library only, plus the FreshLog code's poc/score.py (imported from --measurement). The gzip header carries
no time, so the same input gives the same bytes.
"""
import argparse
import csv
import gzip
import io
import json
import os
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
V1_COLUMNS = ["case", "cond", "sample", "seed", "class", "used_freshlog_tool", "action", "args_not_object",
                   "prompt_tokens", "completion_tokens"]
NEW_COLUMNS = ["case_uid", "model", "attempt_index"]


def index_files(paths):
    """{basename: loader} for every file in the given folders or .tgz archives (macOS ._ files skipped).
    Files are read only when their loader is called, so large raw folders are never held in memory at once."""
    out = {}
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in names:
                    if not n.startswith("._"):
                        out[n] = (lambda f=os.path.join(root, n): open(f, "rb").read())
        else:
            tf = tarfile.open(p)          # kept open until the process ends
            for m in tf.getmembers():
                n = os.path.basename(m.name)
                if m.isfile() and not n.startswith("._"):
                    out[n] = (lambda m=m, tf=tf: tf.extractfile(m).read())
    return out


def args_not_object(call):
    if call is None:
        return False
    try:
        a = json.loads(call["arguments"] or "{}")
    except ValueError:
        return False
    return not isinstance(a, dict)


def open_text(path, mode):
    if path.endswith(".gz"):
        if "w" in mode:
            return io.TextIOWrapper(gzip.GzipFile(filename="", mode="wb", fileobj=open(path, "wb"), mtime=0),
                                    encoding="utf-8", newline="")
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", newline="")
    return open(path, mode, newline="", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", nargs="+", required=True, help="folders or .tgz archives with <case>_<cond>.jsonl")
    ap.add_argument("--states", nargs="+", required=True, help="folders or .tgz archives with state_<case>.json")
    ap.add_argument("--cases", required=True, help="cases.jsonl: case_uid, attempt_index")
    ap.add_argument("--model", required=True, help="the model that answered, e.g. qwen3-32b")
    ap.add_argument("--out", required=True, help="samples.csv.gz (or .csv)")
    ap.add_argument("--measurement", default=os.path.join(REPO, "freshlog"),
                    help="the FreshLog code folder whose poc/score.py is used")
    ap.add_argument("--classify", help="FILE.py:FUNCTION used instead of poc.score.classify (same arguments: call, state)")
    ap.add_argument("--compare", help="reference samples.csv(.gz): every v1 column must match row by row")
    a = ap.parse_args(argv)

    sys.path.insert(0, os.path.abspath(a.measurement))
    from poc.score import classify, final_call, short   # noqa: E402
    if a.classify:
        import importlib.util
        path, func = a.classify.rsplit(":", 1)
        spec = importlib.util.spec_from_file_location("custom_classify", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        classify = getattr(mod, func)
    try:
        rev = subprocess.run(["git", "-C", a.measurement, "rev-parse", "--short=12", "HEAD"],
                             capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        rev = "unknown"

    cases = {}
    for line in open(a.cases):
        if line.strip():
            c = json.loads(line)
            cases[c["case"]] = c
    states = {n[len("state_"):-len(".json")]: f for n, f in index_files(a.states).items()
              if n.startswith("state_") and n.endswith(".json")}
    blocks = {}
    for n, b in index_files(a.raw).items():
        if not n.endswith(".jsonl") or n.endswith(".errors.jsonl"):
            continue
        cid, cond = n[:-len(".jsonl")].rsplit("_", 1)
        blocks[(cid, cond)] = b

    missing_state = sorted({c for c, _ in blocks if c not in states})
    missing_case = sorted({c for c, _ in blocks if c not in cases})
    if missing_state or missing_case:
        sys.exit(f"stop: no state file for {missing_state[:5]}, not in --cases {missing_case[:5]} "
                 f"({len(missing_state)} and {len(missing_case)} cases)")

    n_rows = n_odd = 0
    with open_text(a.out, "w") as fh:
        w = csv.DictWriter(fh, fieldnames=V1_COLUMNS + NEW_COLUMNS)
        w.writeheader()
        for (cid, cond) in sorted(blocks):
            st = json.loads(states[cid]())
            c = cases[cid]
            for line in blocks[(cid, cond)]().decode().splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                act, used = final_call(r["trace"])
                odd = args_not_object(act)
                n_odd += odd
                action = f"{act['name']} (arguments not a JSON object) {act['arguments']}" if odd else short(act)
                u = r["trace"][0].get("usage") or {}
                w.writerow({"case": cid, "cond": cond, "sample": r["sample"], "seed": r.get("seed"),
                            "class": classify(act, st), "used_freshlog_tool": used, "action": action[:300],
                            "args_not_object": odd, "prompt_tokens": u.get("prompt_tokens"),
                            "completion_tokens": u.get("completion_tokens"),
                            "case_uid": c["case_uid"], "model": a.model, "attempt_index": c.get("attempt_index")})
                n_rows += 1
    print(f"wrote {a.out}: {n_rows} rows from {len(blocks)} case-condition files, {n_odd} with arguments that are not "
          f"a JSON object. Scorer: FreshLog code {rev}{(", classify from " + a.classify) if a.classify else ""}")

    if a.compare:
        with open_text(a.out, "r") as f1, open_text(a.compare, "r") as f2:
            ours, ref = csv.DictReader(f1), csv.DictReader(f2)
            diffs, n = [], 0
            for x, y in zip(ours, ref):
                n += 1
                bad = [k for k in V1_COLUMNS if x.get(k) != y.get(k)]
                if bad:
                    diffs.append((n, bad, {k: (x.get(k), y.get(k)) for k in bad}))
            extra_ours, extra_ref = sum(1 for _ in ours), sum(1 for _ in ref)
        print(f"compare with {a.compare}: {n} rows checked, {len(diffs)} differ, "
              f"{extra_ours} extra rows here, {extra_ref} extra rows in the reference")
        for d in diffs[:5]:
            print("  row", d[0], d[2])
        if diffs or extra_ours or extra_ref:
            return 1
        print("GATE: every v1 column matches the reference exactly")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
