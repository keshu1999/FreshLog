"""OpenHands dataset adapter: HF parquet rows -> fstale's OpenHands input -> detector.

Subcommands (each ran inside an HTCondor CPU job; ../README.md gives the same steps on one computer):
  select   one pass over the parquet files: per row id, messages, tool calls, resolved, repo -> index.csv,
           then the selection (R0: the N longest by message count, ties broken by id) -> selection.txt
  convert  write one JSON list of messages per selected row (the form fstale.parse_openhands.parse reads),
           plus results.json with the resolved ids (the form fstale.run.load_resolved reads)
  run      fstale.run.run on those files, with the dataset registered as format "openhands" in memory only
           (the detector's code is not edited)
  check    the mechanical checks: parse rate, every str_replace_editor call in the raw file mapped to an
           sre_* event, tool-name and parse-error counts -> check.json

Datasets (../README.md):
  swe_rebench_oh  nebius/SWE-rebench-openhands-trajectories: id trajectory_id, messages in `trajectory`
  swegym_oh       SWE-Gym/OpenHands-Sampled-Trajectories: no id column, id = instance_id + "__" + run_id,
                  messages in `messages`
Columns are found by name; a JSON-string message column is decoded as well as a parquet list.
"""
import argparse
import csv
import glob
import hashlib
import json
import os
import random
import re
import sys
from collections import Counter

LAYOUTS = {
    "swe_rebench_oh": {"id": ["trajectory_id"], "msgs": "trajectory", "group": "repo"},
    "swegym_oh": {"id": ["instance_id", "run_id"], "msgs": "messages", "group": "run_id"},
}
SRE_SUBS = ("view", "str_replace", "insert", "create", "undo_edit")
SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_id(s):
    """File-name-safe id (fstale uses the file name as the trajectory id)."""
    return SAFE.sub("_", str(s))


def _plain(x):
    """numpy / pyarrow leftovers -> plain JSON values."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if hasattr(x, "tolist"):
        return _plain(x.tolist())
    return x


def decode_messages(v):
    if v is None:
        return []
    if isinstance(v, (str, bytes)):
        v = json.loads(v)
    msgs = _plain(v)
    for m in msgs:
        # parquet structs give every message every key; drop empty tool_calls so fstale sees what OpenHands wrote
        if m.get("tool_calls") is None:
            m.pop("tool_calls", None)
    return unique_call_ids(msgs)


def unique_call_ids(msgs):
    """Give every tool call an id used once in the run, and the same id to the reply that answers it.

    fstale.parse_openhands at 8bd65c1, which the experiments ran, matched replies to calls by tool_call_id through a
    dict, so when a run reused an id the later reply won for every call with that id. SWE-Gym does this: R0 found 49
    of 75 runs with reused ids and 93 calls (63 str_replace_editor) that got another step's reply. The parser now
    pairs each call with the reply that follows it, so this step matters only for the version the experiments ran.
    The reply that answers a call is the first unused tool message with its id after the call and before the next
    assistant message. Unique ids are kept as they are; a call with no reply keeps its id (the parser then sees no
    reply, as before)."""
    uses = Counter(tc.get("id") for m in msgs if m.get("role") == "assistant" for tc in m.get("tool_calls") or [])
    if all(n == 1 for n in uses.values()):
        return msgs
    seen = Counter()
    for i, m in enumerate(msgs):
        if m.get("role") != "assistant":
            continue
        block = []
        for y in msgs[i + 1:]:
            if y.get("role") == "assistant":
                break
            if y.get("role") == "tool":
                block.append(y)
        for tc in m.get("tool_calls") or []:
            old = tc.get("id")
            if uses[old] <= 1:
                continue
            seen[old] += 1
            new = f"{old}#{seen[old]}"
            reply = next((y for y in block if y.get("tool_call_id") == old and not y.get("_paired")), None)
            tc["id"] = new
            if reply is not None:
                reply["tool_call_id"], reply["_paired"] = new, True
    for m in msgs:
        m.pop("_paired", None)
    return msgs


def row_id(row, layout):
    return safe_id("__".join(str(row[c]) for c in layout["id"]))


def iter_ids(rows, layout):
    """(id, row) in file order. A repeated id gets __dup<k> (k = 2, 3, ...) in order of appearance: SWE-Gym has the
    same instance more than once in one run_id. select and convert read the files in the same order, so ids agree."""
    count = Counter()
    for r in rows:
        base = row_id(r, layout)
        count[base] += 1
        yield (base if count[base] == 1 else f"{base}__dup{count[base]}"), r


def n_tool_calls(msgs):
    return sum(len(m.get("tool_calls") or []) for m in msgs if m.get("role") == "assistant")


def iter_rows(parquet_dir, columns, batch_size=128):
    import pyarrow.parquet as pq
    files = sorted(glob.glob(os.path.join(parquet_dir, "**", "*.parquet"), recursive=True))
    if not files:
        sys.exit(f"no .parquet files under {parquet_dir}")
    for f in files:
        pf = pq.ParquetFile(f)
        cols = [c for c in columns if c in pf.schema_arrow.names]
        missing = set(columns) - set(cols)
        if missing - {"resolved", "repo", "run_id"}:
            sys.exit(f"{f}: missing columns {sorted(missing)}; has {pf.schema_arrow.names}")
        for b in pf.iter_batches(batch_size=batch_size, columns=cols):
            yield from b.to_pylist()


LEN_BINS = ((30, "le30"), (60, "31-60"), (99, "61-99"), (10 ** 9, "cap100+"))   # tool calls; 100 = OpenHands' cap


def len_bin(n_tool_calls):
    return next(name for top, name in LEN_BINS if int(n_tool_calls) <= top)


def systematic_stratified(rows, n, seed):
    """R1 sample: proportional allocation over strata resolved x length bin x repo, with EQUAL inclusion
    probability n/N for every row (AUDIT_PROTOCOL: the only design with a validated audit interval).
    Rows are ordered by stratum (random order inside each stratum), then every k-th row is taken, k = N/n, from a
    random start in [0, k). Each stratum gets floor or ceil of its proportional share; each row has probability n/N."""
    rng = random.Random(seed)
    strata = {}
    for r in sorted(rows, key=lambda x: x["id"]):
        strata.setdefault((str(r["resolved"]), len_bin(r["n_tool_calls"]), str(r["group"])), []).append(r)
    order = []
    for key in sorted(strata):
        block = strata[key][:]
        rng.shuffle(block)
        order += block
    N = len(order)
    n = min(n, N)
    k = N / n
    start = rng.uniform(0, k)
    return [order[int(start + i * k)] for i in range(n)], n / N


def cmd_select(a):
    lay = LAYOUTS[a.dataset]
    cols = lay["id"] + [lay["msgs"], "resolved", lay["group"]]
    rows = []
    for rid, r in iter_ids(iter_rows(a.parquet, list(dict.fromkeys(cols))), lay):
        msgs = decode_messages(r[lay["msgs"]])
        rows.append({"id": rid, "n_messages": len(msgs), "n_tool_calls": n_tool_calls(msgs),
                     "resolved": r.get("resolved"), "group": r.get(lay["group"]),
                     "msgs_sha1": hashlib.sha1(json.dumps(msgs, sort_keys=True).encode()).hexdigest()[:16]})
    dups = [r for r in rows if "__dup" in r["id"]]
    if dups:
        first = {r["id"]: r["msgs_sha1"] for r in rows}
        same = sum(first[r["id"].rsplit("__dup", 1)[0]] == r["msgs_sha1"] for r in dups)
        print(f"[select] {len(dups)} repeated ids renamed __dup<k>; {same} of them have messages identical to the first")
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "index.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(sorted(rows, key=lambda x: x["id"]))
    prob = None
    if a.stratified:
        pick, prob = systematic_stratified(rows, a.stratified, a.seed)
    elif a.random:   # equal inclusion probability for every row (AUDIT_PROTOCOL: the only validated design)
        pick = random.Random(a.seed).sample(sorted(rows, key=lambda x: x["id"]), min(a.random, len(rows)))
    elif a.longest:
        if a.per_group:   # SWE-Gym R0: the N longest per run_id, for the K largest runs
            big = [g for g, _ in sorted(Counter(r["group"] for r in rows).items(), key=lambda x: (-x[1], str(x[0])))[:a.per_group]]
            pick = []
            for g in big:
                pick += sorted([r for r in rows if r["group"] == g], key=lambda x: (-x["n_messages"], x["id"]))[:a.longest]
        else:
            pick = sorted(rows, key=lambda x: (-x["n_messages"], x["id"]))[:a.longest]
    else:
        pick = rows
    with open(os.path.join(a.out, "selection.txt"), "w") as fh:
        fh.write("".join(r["id"] + "\n" for r in sorted(pick, key=lambda x: x["id"])))
    if a.random and not a.stratified:
        prob = min(a.random, len(rows)) / len(rows)
    elif not (a.longest or a.random or a.stratified):
        prob = 1.0
    if prob is not None:   # inclusion probability per selected row (SCHEMA.md section 2: store it in the manifest)
        with open(os.path.join(a.out, "inclusion.csv"), "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["id", "inclusion_prob", "resolved", "len_bin", "group"])
            for r in sorted(pick, key=lambda x: x["id"]):
                w.writerow([r["id"], f"{prob:.10f}", r["resolved"], len_bin(r["n_tool_calls"]), r["group"]])
    print(f"[select] {len(rows)} rows indexed, {len(pick)} selected "
          f"(rule: {('systematic stratified %d (resolved x length x %s), seed %d, inclusion prob %.6f each' % (a.stratified, lay['group'], a.seed, prob)) if a.stratified else ('random %d, seed %d, from ids sorted' % (a.random, a.seed)) if a.random else ('%d longest by message count, ties by id' % a.longest if a.longest else 'all')}"
          f"{', per %s for the %d largest' % (lay['group'], a.per_group) if a.per_group else ''})")


def cmd_convert(a):
    lay = LAYOUTS[a.dataset]
    want = set(open(a.selection).read().split())
    os.makedirs(a.raw, exist_ok=True)
    resolved, n = [], 0
    for rid, r in iter_ids(iter_rows(a.parquet, list(dict.fromkeys(lay["id"] + [lay["msgs"], "resolved"]))), lay):
        if rid not in want:
            continue
        with open(os.path.join(a.raw, rid + ".json"), "w") as fh:
            json.dump(decode_messages(r[lay["msgs"]]), fh)
        if r.get("resolved") in (1, True):
            resolved.append(rid)
        n += 1
    with open(os.path.join(a.raw, "results.json"), "w") as fh:
        json.dump({"resolved": sorted(resolved)}, fh)
    if n != len(want):
        sys.exit(f"[convert] wrote {n} files but {len(want)} were selected")
    print(f"[convert] {n} trajectories -> {a.raw} ({len(resolved)} resolved)")


def _fstale():
    for cand in (os.environ.get("FRESHLOG_MEASUREMENT", ""),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "freshlog")):
        if cand and os.path.isdir(os.path.join(cand, "fstale")):
            sys.path.insert(0, os.path.abspath(cand))
            break
    import fstale.run as frun
    from fstale.datasets import DATASETS
    return frun, DATASETS


def cmd_run(a):
    frun, DATASETS = _fstale()
    DATASETS.setdefault(a.dataset, {"format": "openhands"})   # in memory only
    frun.RAW = os.path.abspath(os.path.dirname(a.raw.rstrip("/")))
    if os.path.basename(a.raw.rstrip("/")) != a.dataset:
        sys.exit("--raw must end in /<dataset>")
    frun.run([a.dataset], a.out)


def _args_of(tc):
    raw = (tc.get("function") or {}).get("arguments")
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "")
    except (ValueError, TypeError):
        return None
    return v if isinstance(v, dict) else None


def cmd_check(a):
    frun, _ = _fstale()
    from fstale import parse_openhands
    files = sorted(p for p in glob.glob(os.path.join(a.raw, "*.json")) if not p.endswith("results.json"))
    tools, sub, errs, invalid = Counter(), Counter(), Counter(), Counter()
    bad, unmapped = [], []
    for p in files:
        tid = os.path.basename(p)[:-5]
        msgs = json.load(open(p))
        raw_sre = [tc for m in msgs if m.get("role") == "assistant" for tc in m.get("tool_calls") or []
                   if (tc.get("function") or {}).get("name") == "str_replace_editor"]
        # a call the MODEL got wrong (arguments not a JSON object, or a subcommand str_replace_editor does not have,
        # e.g. "search", "UNDO_EDIT" or a whole grep command) is not a parser failure: OpenHands rejects it too, and
        # the parser keeps it as an event with an error. Counted apart; the check needs every valid call mapped.
        valid = []
        for tc in raw_sre:
            args = _args_of(tc)
            if args is None or args.get("command") not in SRE_SUBS:
                invalid[tid] += 1
            else:
                valid.append(tc)
        for m in msgs:
            for tc in m.get("tool_calls") or []:
                tools[(tc.get("function") or {}).get("name", "")] += 1
        try:
            events, _ = parse_openhands.parse(p)
        except Exception as e:   # noqa: BLE001  (counted as a parse failure)
            bad.append((tid, f"{type(e).__name__}: {e}"))
            continue
        ev_sre = [e for e in events if e["cmd"].startswith("sre_")]
        for e in ev_sre:
            sub[e["cmd"]] += 1
        # mapped = a known subcommand with no parse error. Broken JSON arguments give cmd "sre_" and a parse error
        # (at 8bd65c1 the parser overwrote its "bad arguments json" error with "unknown str_replace_editor subcommand")
        ev_ok = [e for e in ev_sre if e["cmd"][4:] in SRE_SUBS and not e["parse_error"]]
        for e in events:
            if e["parse_error"]:
                errs[re.sub(r"[:{].*", "", e["parse_error"])] += 1
        if len(ev_ok) != len(valid):
            unmapped.append((tid, len(valid), len(ev_ok)))
    n = len(files)
    out = {"trajectories": n, "parsed": n - len(bad), "parse_rate": round((n - len(bad)) / n, 4) if n else None,
           "parse_failures": bad, "sre_calls_unmapped": unmapped,
           "sre_calls_invalid_by_model": sum(invalid.values()), "trajectories_with_invalid_calls": len(invalid),
           "tool_calls_by_name": dict(tools.most_common()),
           "sre_events_by_subcommand": dict(sub.most_common()), "parse_errors_by_type": dict(errs.most_common()),
           "gate": {"parse_rate_ge_99": n > 0 and (n - len(bad)) / n >= 0.99, "every_sre_mapped": not unmapped}}
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1)
    print(f"[check] parsed {out['parsed']}/{n}, unmapped valid str_replace_editor calls in {len(unmapped)} trajectories, "
          f"{out['sre_calls_invalid_by_model']} invalid calls from the model in {len(invalid)}, "
          f"tools {dict(tools.most_common(8))}, parse errors {dict(errs)}")
    return 0 if all(out["gate"].values()) else 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("select"); x.add_argument("--dataset", choices=LAYOUTS, required=True)
    x.add_argument("--parquet", required=True); x.add_argument("--out", required=True)
    x.add_argument("--longest", type=int, default=0, help="keep the N longest (0 = all)")
    x.add_argument("--per-group", type=int, default=0, help="N longest per group, for the K largest groups")
    x.add_argument("--random", type=int, default=0, help="a simple random sample of N rows (overrides --longest)")
    x.add_argument("--stratified", type=int, default=0,
                   help="R1: N rows, systematic over strata resolved x length x group, equal probability N/total")
    x.add_argument("--seed", type=int, default=0)
    x = s.add_parser("convert"); x.add_argument("--dataset", choices=LAYOUTS, required=True)
    x.add_argument("--parquet", required=True); x.add_argument("--selection", required=True)
    x.add_argument("--raw", required=True, help="output folder, ending in /<dataset>")
    x = s.add_parser("run"); x.add_argument("--dataset", required=True)
    x.add_argument("--raw", required=True); x.add_argument("--out", required=True)
    x = s.add_parser("check"); x.add_argument("--raw", required=True); x.add_argument("--out", required=True)
    a = p.parse_args(argv)
    return {"select": cmd_select, "convert": cmd_convert, "run": cmd_run, "check": cmd_check}[a.cmd](a) or 0


if __name__ == "__main__":
    sys.exit(main())
