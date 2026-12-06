#!/usr/bin/env python3
"""A7 analysis: Baseline, R and FreshLog v2 in live SWE-agent runs (Qwen3-32B, SWE-bench Verified).

It computes what plans/ANALYSIS_PLAN_A7.md fixes (sections 1, 4, 5, 6 and 8) from the jobs' run tables (one row per
task and system, written in each job by pipeline/16_pilot/pilot_tools.py) and, for the per-attempt metrics, from
the runs' freshlog logs (pipeline/15_systems/freshlog_hook.py, inside each job's pilot_<IID>_out.tgz).

    python3 a7_analysis.py --rows DIR_OR_TSV ... --queue QUEUE_FILE ... --half A|all [--exclusions FILE]
                           [--archives DIR | --logs DIR] [--proxy-params TSV ...] --out PREFIX
    python3 a7_analysis.py --rows TSV --tasks LIST --out PREFIX      (an explicit task list: the pilot test)

Writes PREFIX.md (the tables) and PREFIX_runs.csv (one line per run). Standard library only, Python 3.8+.
--rows takes the per-job tables (a folder is searched for *runs*.tsv) or one combined table, not both: a run with two
rows stops the script. Tests: test_a7_analysis.py (the pilot's 30 committed rows, logs from the real hook and v2).
Exit codes: 0 done, 2 bad input, 3 a setup check failed, 4 the half is not complete. With 3 or 4 the script prints
which checks failed or which tasks are missing, and nothing about outcomes.

Rules, written and committed before any A7 result was read (plan, section 7):
- Task set. --half A is positions 1-250 of the A7 order, --half all is all 500. The order is recomputed from the queue
  files' ids (sorted, then random.Random(0).shuffle) and must equal the order of the queue files, given in submission
  order. A task listed in --exclusions (instance, a tab, the reason: an infrastructure failure that remained after the
  one resubmission) is left out of every paired comparison and listed. Any other task without its three rows stops
  the script, because a part of a half is never analysed (plan, section 2).
- Every number is over the paired tasks: all three runs present and the task not excluded.
- Resolve rate: the paired tasks whose in_resolve_rate is True (the gold-F2P rule). `resolved` decides. An empty value
  means no patch was graded (an empty patch) and counts as not resolved. `adjusted` is reported beside it.
- Stale write attempt: v2 verdict already_applied, clean_merge or conflict. Stale repeat: a stale attempt with the same
  file and quoted text (search_sha) as an earlier stale attempt in the run. These are the rules of
  freshlog_hook.summarize and pilot_tools.freshlog_counts, and the logs are recounted with them.
- Duplicates that ran: attempts with v2 verdict duplicate that were executed (the log's `executed`). Without the logs
  it follows from the code and the setup checks. Baseline acts on no attempt, R acts exactly on its `reread` verdicts
  and v2 exactly on its non-`run` verdicts (all three checked per run). v2.check_edit returns duplicate only when the
  quoted text is in the current file, and there R's check is `run`. So Baseline and R run every duplicate, v2 none.
- Attempts where R's and v2's replies differ: v2 verdict already_applied, clean_merge, conflict or duplicate. The next
  edit attempt on the same file in the run, in log order, is "same quoted text again" (the same search_sha), a
  "current-anchor edit" (verdict run), "another failed edit" (other quoted text with any other verdict: not_stale, a
  stale verdict or duplicate), or "none before the run ends". This needs the logs.
- Input tokens are raw plus cached (SWE-agent's model_stats). Wall time is the run's own, as pilot.sh measures it.
- Contrasts: v2 - Baseline (primary), v2 - R and R - Baseline, each the mean of the per-task differences. Percentile
  bootstrap over tasks: --reps resamples (10,000), random.Random(--seed).randrange (seed 0), tasks in sorted order,
  the same draws for every metric of a task set. That is analysis_v2.estimators.boot_task with one value per task.
  The interval is the sorted estimates at int(0.025 B) and int(0.975 B) - 1. The resolve-rate tasks get their own
  draws from random.Random(seed).
- No loss: the lower end of the v2 - Baseline resolve-rate interval is above -5 points.
- What would count (plan, section 8) is applied as written. A contrast counts as below 0 when its estimate and its
  whole interval are below 0, in all three rules.
- Setup checks, a second line behind the A7 gate: every row complete and numeric. Proxy requests equal model calls,
  all HTTP 200, except that a run ending with exit_context may have one more request with HTTP 400 (the prompt
  outgrew the context, a model outcome). in_resolve_rate agrees within a task. The acted counts follow each system's
  rule. With logs, every run has one log, its recount equals its row, and it names v2.py sha256 5d49f8e1... and
  freshlog-measurement 8bd65c1.
- Added Dec 2 by the plan amendment of that day, before any half-B analysis: a run stopped by
  pilot.sh's per-run time limit has exit status time_limit (set by a7_extract.py) and is kept as a model outcome. It
  has an empty patch, so it counts as not resolved. Its proxy requests may number one more than its model calls, the
  last logged as HTTP 502, because that request was in flight when the run was stopped. An empty exit status still
  stops the script.
- Added Dec 2 by a second plan amendment of that day, before any half-B analysis: a client-timeout retry is not a
  model call. SWE-agent stopped waiting for a reply and sent the same messages again (section 3 counts the retry in the
  seed index), so the agent never saw the first reply. With --proxy-params (a7_extract.py's proxy_params.tsv), a run
  may have as many more requests than model calls as the proxy logged with no client reply (client_no_reply), all
  answered with HTTP 200.
"""
import argparse
import collections
import csv
import datetime
import glob
import hashlib
import json
import os
import platform
import random
import re
import statistics
import sys
import tarfile

SYSTEMS = ("baseline", "reread", "v2")
NAME = {"baseline": "Baseline", "reread": "R", "v2": "v2"}
COLS = ["instance", "system", "exit_status", "steps", "api_calls", "tok_raw_in", "tok_cached_in", "tok_out", "wall_s",
        "patch_chars", "resolved", "adjusted", "in_resolve_rate", "gold_resolved", "proxy_requests", "proxy_statuses",
        "edits", "acted", "stale_attempts", "stale_repeats", "v2_kinds", "reread_kinds"]
INTS = ("steps", "api_calls", "tok_raw_in", "tok_cached_in", "tok_out", "wall_s", "patch_chars", "proxy_requests",
        "edits", "acted", "stale_attempts", "stale_repeats")
STALE = ("already_applied", "clean_merge", "conflict")
DIFFER = STALE + ("duplicate",)
V2_KINDS = ("run", "not_stale", "duplicate") + STALE
RR_KINDS = ("run", "reread")
CONTRASTS = (("v2", "baseline"), ("v2", "reread"), ("reread", "baseline"))
N_TASKS, HALF = 500, 250
MARGIN = 5.0
V2_SHA256 = "5d49f8e1d9452e9014d109909fbab9ebe762dcc5faf5cfcfc13fd472caa5829b"
V2_COMMIT = "8bd65c1"
CT_BASELINE_PCT = 15
NEXT = ("same", "anchor", "other", "none")
NEXT_LABEL = {"same": "Same quoted text again", "anchor": "Current-anchor edit", "other": "Another failed edit",
              "none": "None before the run ends"}
METRICS = (("stale_attempts", "Stale write attempts"), ("stale_repeats", "Stale repeats"),
           ("dup_ran", "Duplicates that ran"), ("steps", "Steps"), ("api_calls", "Model calls"),
           ("tok_in", "Input tokens (raw + cached)"), ("tok_out", "Output tokens"), ("wall_s", "Wall time (s)"),
           ("edits", "Edit attempts"), ("acted", "Attempts the system acted on"))
COUNTS = ("stale_attempts", "stale_repeats", "dup_ran", "edits", "acted")
LOGNAME = re.compile(r"(?:^|/)freshlog_(baseline|reread|v2)\.jsonl$")
MINUS = "−"


class InputError(Exception):
    pass


# ---------------------------------------------------------------- inputs
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_list(path):
    """Ids, one per line. A queue line 'iid, image' gives its iid. Blank lines and # comments are skipped."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line:
                out.append(line.split(",", 1)[0].strip())
    return out


def planned_order(ids):
    order = sorted(ids)
    random.Random(0).shuffle(order)
    return order


def row_files(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            files += sorted(glob.glob(os.path.join(p, "**", "*runs*.tsv"), recursive=True))
        elif os.path.isfile(p):
            files.append(p)
        else:
            raise InputError(f"--rows {p}: no such file or folder")
    if not files:
        raise InputError("--rows: no run table found")
    return files


def read_rows(files):
    rows = []
    for p in files:
        with open(p, encoding="utf-8", newline="") as f:
            lines = f.read().split("\n")
        head = lines[0].rstrip("\r").split("\t")
        if head != COLS:
            raise InputError(f"{p}: the header is not pilot_tools.py's")
        for n, line in enumerate(lines[1:], 2):
            line = line.rstrip("\r")
            if not line.strip():
                continue
            cells = line.split("\t")
            if len(cells) != len(COLS):
                raise InputError(f"{p} line {n}: {len(cells)} cells, not {len(COLS)}")
            r = dict(zip(COLS, cells))
            r["_src"] = f"{p}:{n}"
            rows.append(r)
    return rows


def read_exclusions(path):
    out = {}
    if not path:
        return out
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            iid, _, reason = line.partition("\t")
            if not reason.strip():
                raise InputError(f"{path} line {n}: an exclusion needs its reason after a tab")
            out[iid.strip()] = reason.strip()
    return out


def read_no_reply(paths):
    """{(instance, system): requests the proxy logged with no client reply}, from a7_extract.py's proxy_params.tsv."""
    out = {}
    for p in paths or ():
        with open(p, encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f, delimiter="\t")
            if not {"instance", "system", "client_no_reply"} <= set(rd.fieldnames or ()):
                raise InputError(f"{p}: no instance, system and client_no_reply columns")
            for r in rd:
                k = (r["instance"], r["system"])
                if k in out:
                    raise InputError(f"{p}: two lines for {k[0]} {k[1]}")
                try:
                    out[k] = int(r["client_no_reply"] or 0)
                except ValueError:
                    raise InputError(f"{p}: client_no_reply of {k[0]} {k[1]} is {r['client_no_reply']!r}")
    return out


def parse_log(text, where):
    recs = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.strip():
            try:
                recs.append(json.loads(line))
            except ValueError:
                raise InputError(f"{where} line {n}: not JSON")
    start = next((r for r in recs if r.get("event") == "start"), None)
    if start is None:
        raise InputError(f"{where}: no start record")
    return start, recs


def load_logs(logs_dir, archives_dir):
    """{(instance, system): {"where", "start", "recs"}} from unpacked logs or straight from the jobs' archives (read in
    memory, nothing is extracted). The key comes from the log's own start record. Also returns unreadable archives."""
    found, bad = [], []
    if logs_dir:
        for p in sorted(glob.glob(os.path.join(logs_dir, "**", "freshlog_*.jsonl"), recursive=True)):
            m = LOGNAME.search(p.replace(os.sep, "/"))
            if m:
                with open(p, encoding="utf-8") as f:
                    found.append((p, m.group(1), f.read()))
    if archives_dir:
        for a in sorted(glob.glob(os.path.join(archives_dir, "**", "*_out.tgz"), recursive=True)):
            try:
                with tarfile.open(a, "r:gz") as tf:
                    for mem in tf.getmembers():
                        m = LOGNAME.search(mem.name)
                        if m and mem.isfile():
                            found.append((f"{a}:{mem.name}", m.group(1),
                                          tf.extractfile(mem).read().decode("utf-8")))
            except (tarfile.TarError, OSError, EOFError):
                bad.append(a)
    logs = {}
    for where, sysname, text in found:
        start, recs = parse_log(text, where)
        key = (start.get("instance"), start.get("system"))
        if key[1] != sysname:
            raise InputError(f"{where}: the file name says {sysname}, its start record {key[1]}")
        if key in logs:
            raise InputError(f"two logs for {key[0]} {key[1]}: {logs[key]['where']} and {where}. Pass only the "
                             f"archives or logs of the jobs whose rows are analysed")
        logs[key] = {"where": where, "start": start, "recs": recs}
    return logs, bad


# ---------------------------------------------------------------- per run
def recount(recs):
    """The row's counts from a freshlog log (pilot_tools.freshlog_counts), plus duplicates that ran and the next edit
    after each attempt where R's and v2's replies differ."""
    ed = [r for r in recs if r.get("event") == "edit" and r.get("file")]
    stale = [r for r in ed if r.get("v2_kind") in STALE]
    seen, rep = set(), 0
    for r in stale:
        k = (r["file"], r.get("search_sha"))
        rep += k in seen
        seen.add(k)
    nxt = []
    for i, e in enumerate(ed):
        if e.get("v2_kind") not in DIFFER:
            continue
        x = next((y for y in ed[i + 1:] if y["file"] == e["file"]), None)
        if x is None:
            c = "none"
        elif x.get("search_sha") == e.get("search_sha"):
            c = "same"
        elif x.get("v2_kind") == "run":
            c = "anchor"
        else:
            c = "other"
        nxt.append({"step": e.get("step"), "kind": e["v2_kind"], "next": c, "next_kind": x.get("v2_kind") if x else None})
    return {"edits": len(ed), "acted": sum(1 for r in ed if r.get("acted")), "stale_attempts": len(stale),
            "stale_repeats": rep, "v2_kinds": dict(collections.Counter(r.get("v2_kind") for r in ed)),
            "reread_kinds": dict(collections.Counter(r.get("reread_kind") for r in ed)),
            "dup_ran": sum(1 for r in ed if r.get("v2_kind") == "duplicate" and r.get("executed", not r.get("acted"))),
            "next": nxt}


def parse_row(r, no_reply=0):
    """(problems, parsed) for one run's row. Setup checks only, no outcome is judged. no_reply: the requests the proxy
    logged with no client reply (proxy_params.tsv), 0 when not given."""
    where = f"{r['instance']} {r['system']}"
    p = []
    if not r["exit_status"]:
        p.append(f"{where}: no exit status")
    ints = {}
    for k in INTS:
        try:
            ints[k] = int(r[k])
        except ValueError:
            p.append(f"{where}: {k} is {r[k]!r}, not a whole number")
    js = {}
    for k in ("v2_kinds", "reread_kinds", "proxy_statuses"):
        try:
            v = json.loads(r[k] or "{}")
            if not isinstance(v, dict) or not all(isinstance(x, int) for x in v.values()):
                raise ValueError
            js[k] = v
        except ValueError:
            p.append(f"{where}: {k} is not a JSON object of counts")
    for k in ("resolved", "adjusted"):
        if not (r[k] in ("True", "False") or (r[k] == "" and ints.get("patch_chars") == 0)):
            p.append(f"{where}: {k} is {r[k]!r} with a patch of {r['patch_chars']} characters")
    if r["in_resolve_rate"] not in ("True", "False"):
        p.append(f"{where}: in_resolve_rate is {r['in_resolve_rate']!r}")
    if p:
        return p, None
    v2k, rrk, st = js["v2_kinds"], js["reread_kinds"], js["proxy_statuses"]
    if set(v2k) - set(V2_KINDS) or set(rrk) - set(RR_KINDS):
        p.append(f"{where}: unknown verdicts {sorted(set(v2k) - set(V2_KINDS))} {sorted(set(rrk) - set(RR_KINDS))}")
    if not (sum(v2k.values()) == ints["edits"] == sum(rrk.values())):
        p.append(f"{where}: {ints['edits']} edit attempts but {sum(v2k.values())} v2 and {sum(rrk.values())} R verdicts")
    if ints["stale_attempts"] != sum(v2k.get(k, 0) for k in STALE):
        p.append(f"{where}: stale_attempts {ints['stale_attempts']} is not the stale verdict count")
    if ints["stale_repeats"] > ints["stale_attempts"]:
        p.append(f"{where}: more stale repeats than stale attempts")
    rule = {"baseline": 0, "reread": rrk.get("reread", 0), "v2": ints["edits"] - v2k.get("run", 0)}[r["system"]]
    if ints["acted"] != rule:
        p.append(f"{where}: acted on {ints['acted']} attempts, its rule gives {rule}")
    calls, reqs = ints["api_calls"], ints["proxy_requests"]
    plain = {"200": calls} if calls else {}
    ctx_end = limit_end = False
    retries = 0
    if st == plain and reqs == calls:
        pass
    elif "exit_context" in r["exit_status"] and st == dict(plain, **{"400": 1}) and reqs == calls + 1:
        ctx_end = True
    elif r["exit_status"] == "time_limit" and st == dict(plain, **{"502": 1}) and reqs == calls + 1:
        limit_end = True                     # the plan's Dec 2 amendment: the request in flight when the run was stopped
    elif no_reply and reqs == calls + no_reply and st == {"200": reqs}:
        retries = no_reply                   # plan amendment of Dec 2: client-timeout retries are not model calls
    else:
        p.append(f"{where}: {reqs} proxy requests {st} against {calls} model calls")
    if r["exit_status"] == "time_limit" and ints["patch_chars"] != 0:
        p.append(f"{where}: stopped by the time limit but has a patch of {ints['patch_chars']} characters")
    return p, {"ints": ints, "v2": v2k, "rr": rrk, "ctx_end": ctx_end, "limit_end": limit_end, "retries": retries}


def values(r, pr, rc):
    v = dict(pr["ints"])
    v["tok_in"] = v["tok_raw_in"] + v["tok_cached_in"]
    for k in V2_KINDS:
        v[k] = pr["v2"].get(k, 0)
    v["differ"] = sum(v[k] for k in DIFFER)
    v["dup_ran"] = rc["dup_ran"] if rc else (0 if r["system"] == "v2" else v["duplicate"])
    v["resolved"] = int(r["resolved"] == "True")
    v["adjusted"] = int(r["adjusted"] == "True")
    v["in_rr"] = r["in_resolve_rate"] == "True"
    v["exit_status"] = r["exit_status"]
    v["ctx_end"] = int(pr["ctx_end"])
    v["next"] = rc["next"] if rc else None
    return v


# ---------------------------------------------------------------- statistics
def pct_ci(est):
    est = sorted(est)
    return est[int(0.025 * len(est))], est[int(0.975 * len(est)) - 1]


def boot(columns, reps, seed):
    """{name: per-task values, tasks in sorted order} -> {name: (lo, hi)}. Every resample draws as many tasks as there
    are, with replacement, by random.Random(seed).randrange, and the same draws serve every column."""
    names = sorted(columns)
    n = len(columns[names[0]]) if names else 0
    if not n:
        return {k: (None, None) for k in names}
    rnd = random.Random(seed)
    est = {k: [] for k in names}
    get = {k: columns[k].__getitem__ for k in names}
    for _ in range(reps):
        idx = [rnd.randrange(n) for _ in range(n)]
        for k in names:
            est[k].append(sum(map(get[k], idx)) / n)
    return {k: pct_ci(est[k]) for k in names}


def contrasts(tasks, vals, keys, reps, seed):
    """{(key, a, b): (mean difference, lo, hi)} over `tasks` for every key and contrast."""
    cols = {f"{k}|{a}|{b}": [vals[t][a][k] - vals[t][b][k] for t in tasks] for k in keys for a, b in CONTRASTS}
    ci = boot(cols, reps, seed)
    out = {}
    for name, d in cols.items():
        k, a, b = name.split("|")
        out[(k, a, b)] = (sum(d) / len(d) if d else None,) + ci[name]
    return out


# ---------------------------------------------------------------- formatting
DIGITS = {"tok_in": 0, "tok_out": 0, "steps": 1, "api_calls": 1, "wall_s": 1, "edits": 2, "acted": 2, "pts": 1,
          "pts2": 2}


def fnum(key, x, signed=False):
    if x is None:
        return "n/a"
    d = DIGITS.get(key, 3)
    x = round(x, d) + 0.0
    s = f"{x:{'+' if signed else ''},.{d}f}"
    return s.replace("-", MINUS)


def fcon(key, c, scale=1.0, unit=""):
    d, lo, hi = c
    if d is None or lo is None:
        return "n/a (no task)"
    return f"{fnum(key, d * scale, True)}{unit} [{fnum(key, lo * scale, True)}, {fnum(key, hi * scale, True)}]"


def pct(a, n):
    return f"{a}/{n} ({100 * a / n:.1f}%)" if n else f"{a}/0"


def cname(a, b):
    return f"{NAME[a]} {MINUS} {NAME[b]}"


# ---------------------------------------------------------------- report
def report(ctx, tasks, vals, rr_tasks, con, rcon, logs_used):
    n, m = len(tasks), len(rr_tasks)
    L = ["# A7 analysis: Baseline, R and FreshLog v2 in live SWE-agent runs", ""]
    if ctx.get("note"):
        L += [f"**{ctx['note']}**", ""]
    L += [f"- Plan: `plans/ANALYSIS_PLAN_A7.md`. Script: `analysis/a7_analysis.py`, sha256 `{ctx['script_sha'][:16]}`, "
          f"Python {platform.python_version()}, run {ctx['when']}.",
          f"- Task set: {ctx['task_label']}.",
          f"- Order check: {ctx['order_line']}.",
          f"- Run tables: {ctx['rows_line']}.",
          f"- Per-attempt logs: {ctx['logs_line']}."] + ([f"- Proxy parameters: {ctx['proxy_line']}."]
                                                        if ctx.get("proxy_line") else []) + [
          f"- Bootstrap: percentile, {ctx['reps']:,} resamples of the tasks, random.Random({ctx['seed']}), the same "
          f"draws for every metric of a task set.", ""]
    L += ["## Setup checks (all passed, no outcomes involved)", ""] + [f"- {x}" for x in ctx["checks"]] + [""]
    L += ["## Tasks", "",
          f"- Paired: {n} tasks, each with one run per system ({3 * n} runs).",
          "- Left out after an infrastructure failure: " + ("none." if not ctx["excluded"] else
                                                           f"{len(ctx['excluded'])}, listed below.")]
    L += [f"  - `{t}`: {why}" for t, why in sorted(ctx["excluded"].items())]
    out_rr = [t for t in tasks if t not in set(rr_tasks)]
    L += [f"- Resolve-rate comparison: {m} of the {n} paired tasks. Out by the gold-F2P rule: "
          + (", ".join(f"`{t}`" for t in out_rr) if out_rr else "none") + ".", ""]

    # 1. primary
    L += ["## 1. Primary: stale write attempts per run", "",
          "| System | Runs | Stale write attempts | Mean per run |", "|---|---|---|---|"]
    for s in SYSTEMS:
        tot = sum(vals[t][s]["stale_attempts"] for t in tasks)
        L.append(f"| {NAME[s]} | {n} | {tot} | {fnum('stale_attempts', tot / n)} |")
    L += ["", f"**{cname('v2', 'baseline')}: {fcon('stale_attempts', con[('stale_attempts', 'v2', 'baseline')])} "
              f"stale write attempts per run**, paired over {n} tasks.", "",
          f"Secondary contrasts: {cname('v2', 'reread')} {fcon('stale_attempts', con[('stale_attempts', 'v2', 'reread')])}, "
          f"{cname('reread', 'baseline')} {fcon('stale_attempts', con[('stale_attempts', 'reread', 'baseline')])}.", "",
          "By v2 verdict (descriptive, total and mean per run):", "",
          "| System | already_applied | clean_merge | conflict |", "|---|---|---|---|"]
    for s in SYSTEMS:
        cells = []
        for k in STALE:
            tot = sum(vals[t][s][k] for t in tasks)
            cells.append(f"{tot} ({fnum(k, tot / n)})")
        L.append(f"| {NAME[s]} | " + " | ".join(cells) + " |")

    # 2. resolve rate
    L += ["", f"## 2. Task success: resolve rate (no-loss test, margin {MARGIN:.0f} points)", "",
          "| System | Resolved | Adjusted |", "|---|---|---|"]
    for s in SYSTEMS:
        L.append(f"| {NAME[s]} | {pct(sum(vals[t][s]['resolved'] for t in rr_tasks), m)} | "
                 f"{pct(sum(vals[t][s]['adjusted'] for t in rr_tasks), m)} |")
    lo = rcon[("resolved", "v2", "baseline")][1]
    if lo is None:
        noloss = "not tested, because no task is in the resolve-rate comparison."
    elif lo * 100 > -MARGIN:
        noloss = f"shown. The lower end of the interval, {fnum('pts2', lo * 100, True)} points, is above {MINUS}{MARGIN:.0f}."
    else:
        noloss = (f"not shown. The lower end of the interval is {fnum('pts2', lo * 100, True)} points, so a loss of up "
                  f"to {fnum('pts2', -lo * 100)} points cannot be ruled out (the margin is {MARGIN:.0f}).")
    L += ["", f"**{cname('v2', 'baseline')}: {fcon('pts', rcon[('resolved', 'v2', 'baseline')], 100, ' points')}**, "
              f"paired over {m} tasks. No loss: {noloss}", "",
          f"Secondary contrasts: {cname('v2', 'reread')} {fcon('pts', rcon[('resolved', 'v2', 'reread')], 100, ' points')}, "
          f"{cname('reread', 'baseline')} {fcon('pts', rcon[('resolved', 'reread', 'baseline')], 100, ' points')}.", "",
          f"Sanity check, not a gate: Baseline resolved "
          f"{100 * sum(vals[t]['baseline']['resolved'] for t in rr_tasks) / m if m else 0:.1f}% of these tasks, "
          f"against the Complexity Trap's {CT_BASELINE_PCT}% for this configuration on all 500."]

    # 3. secondary metrics
    L += ["", "## 3. Secondary metrics (mean per run, contrasts paired by task)", "",
          "| Metric | Baseline | R | v2 | " + " | ".join(cname(a, b) for a, b in CONTRASTS) + " |",
          "|---|---|---|---|---|---|---|"]
    for k, label in METRICS[1:]:
        cells = [fnum(k, sum(vals[t][s][k] for t in tasks) / n) for s in SYSTEMS]
        cells += [fcon(k, con[(k, a, b)]) for a, b in CONTRASTS]
        L.append(f"| {label} | " + " | ".join(cells) + " |")
    L += ["", "Totals and medians (descriptive):", "", "| Metric | Baseline | R | v2 |", "|---|---|---|---|"]
    for k, label in METRICS:
        cells = []
        for s in SYSTEMS:
            xs = [vals[t][s][k] for t in tasks]
            cells.append(f"{sum(xs):,} in {n} runs" if k in COUNTS else
                         f"median {fnum(k, statistics.median(xs))}, total {sum(xs):,}")
        L.append(f"| {label} | " + " | ".join(cells) + " |")
    if not logs_used:
        L += ["", "Duplicates that ran come from the run table here: Baseline and R run every duplicate and v2 none "
                  "(the module docstring gives why). The logs would count them directly."]

    # 4. differing replies
    L += ["", "## 4. Where R's and v2's replies differ (descriptive)", "",
          "Attempts whose v2 verdict is already_applied, clean_merge, conflict or duplicate.", "",
          "| System | Attempts | Runs with any | Mean per run |", "|---|---|---|---|"]
    for s in SYSTEMS:
        xs = [vals[t][s]["differ"] for t in tasks]
        L.append(f"| {NAME[s]} | {sum(xs)} | {pct(sum(1 for x in xs if x), n)} | {fnum('differ', sum(xs) / n)} |")
    L += [""]
    if logs_used:
        L += ["The next edit attempt on the same file in the run:", "",
              "| System | Attempts | " + " | ".join(NEXT_LABEL[c] for c in NEXT) + " |", "|---|---|---|---|---|---|"]
        for s in SYSTEMS:
            nx = [x for t in tasks for x in vals[t][s]["next"]]
            L.append(f"| {NAME[s]} | {len(nx)} | " +
                     " | ".join(pct(sum(1 for x in nx if x["next"] == c), len(nx)) for c in NEXT) + " |")
        L += ["", "By the attempt's verdict:", "",
              "| System | Verdict | Attempts | " + " | ".join(NEXT_LABEL[c] for c in NEXT) + " |",
              "|---|---|---|---|---|---|---|"]
        for s in SYSTEMS:
            nx = [x for t in tasks for x in vals[t][s]["next"]]
            for k in DIFFER:
                g = [x for x in nx if x["kind"] == k]
                if g:
                    L.append(f"| {NAME[s]} | {k} | {len(g)} | " +
                             " | ".join(str(sum(1 for x in g if x["next"] == c)) for c in NEXT) + " |")
        other = collections.Counter((s, x["next_kind"]) for s in SYSTEMS for t in tasks for x in vals[t][s]["next"]
                                    if x["next"] == "other")
        if other:
            L += ["", "Verdicts of the attempts counted as another failed edit: " +
                  ", ".join(f"{NAME[s]} {k} {c}" for (s, k), c in sorted(other.items())) + "."]
    else:
        L += ["The next-edit table needs the per-attempt logs (`--archives` or `--logs`), not given here."]

    # 5. exit status
    st = sorted({vals[t][s]["exit_status"] for t in tasks for s in SYSTEMS})
    L += ["", "## 5. Exit status (runs per system)", "", "| Exit status | Baseline | R | v2 |", "|---|---|---|---|"]
    for e in st:
        L.append(f"| {e} | " + " | ".join(str(sum(1 for t in tasks if vals[t][s]['exit_status'] == e))
                                          for s in SYSTEMS) + " |")
    ctxn = {s: sum(vals[t][s]["ctx_end"] for t in tasks) for s in SYSTEMS}
    if any(ctxn.values()):
        L += ["", "Runs whose last request got HTTP 400 because the prompt outgrew the context: " +
              ", ".join(f"{NAME[s]} {ctxn[s]}" for s in SYSTEMS) + "."]
    tln = {s: sum(vals[t][s]["exit_status"] == "time_limit" for t in tasks) for s in SYSTEMS}
    if any(tln.values()):
        L += ["", "Runs stopped by pilot.sh's per-run time limit (exit status time_limit, plan amendment of Dec 2): " +
              ", ".join(f"{NAME[s]} {tln[s]}" for s in SYSTEMS) + ". Each is kept as a model outcome and counts as "
              "not resolved, and its counts cover the steps it ran."]

    # 6. what would count
    def below(c):
        return c[0] is not None and c[0] < 0 and c[2] is not None and c[2] < 0

    p = con[("stale_attempts", "v2", "baseline")]
    q = con[("stale_attempts", "v2", "reread")]
    r_ = con[("stale_attempts", "reread", "baseline")]
    inc = q[1] is not None and q[1] <= 0 <= q[2]
    yes = {True: "yes", False: "no"}
    L += ["", "## 6. What would count (plan, section 8, applied as written)", "",
          f"- **v2 helps (primary):** {yes[below(p)]}. {cname('v2', 'baseline')} {fcon('stale_attempts', p)} stale "
          f"write attempts per run. It needs the estimate and the whole interval below 0.",
          f"- **Versioning adds beyond re-reading:** {yes[below(q)]}. {cname('v2', 'reread')} {fcon('stale_attempts', q)}. "
          f"It needs the estimate and the whole interval below 0.",
          f"- **Re-reading is enough:** {yes[below(r_) and inc]}. {cname('reread', 'baseline')} "
          f"{fcon('stale_attempts', r_)}, which needs the estimate and the whole interval below 0, and the "
          f"{cname('v2', 'reread')} interval {'includes' if inc else 'does not include'} 0.",
          f"- **No loss:** {noloss}", ""]
    if ctx.get("note"):
        L += [f"*{ctx['note']}*", ""]
    return "\n".join(L)


def write_csv(path, tasks, pos, vals):
    head = (["instance", "system", "position", "in_resolve_rate", "resolved", "adjusted", "exit_status", "steps",
             "api_calls", "tok_raw_in", "tok_cached_in", "tok_in", "tok_out", "wall_s", "patch_chars", "edits", "acted",
             "stale_attempts", "stale_repeats"] + list(V2_KINDS) + ["differ", "dup_ran", "ctx_end"]
            + [f"next_{c}" for c in NEXT])
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        for t in tasks:
            for s in SYSTEMS:
                v = vals[t][s]
                nx = v["next"]
                w.writerow([t, s, pos.get(t, "")] + [int(v["in_rr"])] + [v[k] for k in head[4:-4]]
                           + ([sum(1 for x in nx if x["next"] == c) for c in NEXT] if nx is not None else [""] * 4))


# ---------------------------------------------------------------- main
def run(a):
    ctx = {"reps": a.reps, "seed": a.seed, "when": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "script_sha": sha256_file(os.path.abspath(__file__)), "note": a.note}
    problems = []
    files = row_files(a.rows)
    rows = read_rows(files)

    if a.tasks:
        tasks_all = read_list(a.tasks)
        ctx["task_label"] = f"the explicit list `{a.tasks}` ({len(tasks_all)} tasks, sha256 {sha256_file(a.tasks)[:16]})"
        ctx["order_line"] = "none (an explicit task list)"
        if len(set(tasks_all)) != len(tasks_all):
            problems.append("the task list repeats an id")
    else:
        ids = [i for q in a.queue for i in read_list(q)]
        qdesc = ", ".join(f"`{q}` (sha256 {sha256_file(q)[:16]})" for q in a.queue)
        if len(set(ids)) != len(ids):
            problems.append(f"the queue files repeat {len(ids) - len(set(ids))} ids")
        if len(set(ids)) != N_TASKS:
            problems.append(f"the queue files hold {len(set(ids))} distinct ids, not {N_TASKS}")
        if ids != planned_order(ids):
            first = next((i for i, (x, y) in enumerate(zip(ids, planned_order(ids))) if x != y), None)
            problems.append(f"the queue order is not sorted ids then random.Random(0).shuffle (first difference at "
                            f"position {None if first is None else first + 1})")
        tasks_all = ids[:HALF] if a.half == "A" else ids
        ctx["task_label"] = (f"half A of the A7 order, positions 1{MINUS}{HALF}" if a.half == "A"
                             else f"all {len(ids)} tasks of the A7 order")
        ctx["order_line"] = (f"the queue files {qdesc} list {len(ids)} ids in the planned order (sorted ids, then "
                             f"random.Random(0).shuffle)")
    pos = {t: i + 1 for i, t in enumerate(tasks_all)}
    in_set = set(tasks_all)

    excl = read_exclusions(a.exclusions)
    ctx["excluded"] = {t: why for t, why in excl.items() if t in in_set}

    by, dup = {}, []
    ignored = 0
    for r in rows:
        if r["instance"] not in in_set:
            ignored += 1
            continue
        if r["system"] not in SYSTEMS:
            problems.append(f"{r['_src']}: unknown system {r['system']!r}")
            continue
        k = (r["instance"], r["system"])
        if k in by:
            dup.append(f"{r['instance']} {r['system']} ({by[k]['_src']} and {r['_src']})")
        by[k] = r
    if dup:
        problems.append("two rows for one run: " + "; ".join(dup[:10]))
    for t in ctx["excluded"]:
        if all((t, s) in by for s in SYSTEMS):
            problems.append(f"{t} is listed as excluded but has all three runs (exclusions are for runs that failed "
                            f"to start or finish)")
    digest = hashlib.sha256("".join(f"{p}\t{sha256_file(p)}\n" for p in sorted(files)).encode()).hexdigest()
    shown = ", ".join(f"`{p}`" for p in files) if len(files) <= 3 else f"{len(files)} files"
    ctx["rows_line"] = (f"{shown} (combined sha256 {digest[:16]}), {len(by)} rows for this task set, "
                        f"{ignored} other rows ignored")

    missing = [t for t in tasks_all if t not in ctx["excluded"] and any((t, s) not in by for s in SYSTEMS)]
    if missing and not problems:
        print(f"NOT COMPLETE: {len(missing)} of the {len(tasks_all)} tasks lack a run and are not listed as excluded. "
              f"A part of a half is never analysed (plan, section 2). Missing:")
        for t in missing[:50]:
            print(f"  {t}: no row for " + ", ".join(s for s in SYSTEMS if (t, s) not in by))
        if len(missing) > 50:
            print(f"  ... and {len(missing) - 50} more")
        return 4
    if missing:
        problems.append(f"{len(missing)} tasks lack a run and are not listed as excluded (first: {missing[0]})")
    tasks = sorted(t for t in tasks_all if t not in ctx["excluded"] and t not in set(missing))
    if not tasks and not problems:
        raise InputError("no paired task to analyse")

    noreply = read_no_reply(a.proxy_params)
    if a.proxy_params:
        pdig = hashlib.sha256("".join(f"{p}\t{sha256_file(p)}\n" for p in sorted(a.proxy_params)).encode()).hexdigest()
        ctx["proxy_line"] = (", ".join(f"`{p}`" for p in a.proxy_params) +
                             f" (combined sha256 {pdig[:16]}), read for client_no_reply only")
    parsed, ctx_runs, lim_runs, tl_runs, rt_runs, rt_reqs = {}, 0, 0, 0, 0, 0
    for t in tasks:
        for s in SYSTEMS:
            pr_problems, pr = parse_row(by[(t, s)], noreply.get((t, s), 0))
            problems += pr_problems
            parsed[(t, s)] = pr
            ctx_runs += bool(pr and pr["ctx_end"])
            lim_runs += bool(pr and pr["limit_end"])
            tl_runs += by[(t, s)]["exit_status"] == "time_limit"
            rt_runs += bool(pr and pr["retries"])
            rt_reqs += pr["retries"] if pr else 0
        flags = {by[(t, s)]["in_resolve_rate"] for s in SYSTEMS}
        if len(flags) > 1:
            problems.append(f"{t}: in_resolve_rate differs between its runs ({sorted(flags)})")

    rcs = {}
    logs_used = bool(a.logs or a.archives)
    if logs_used:
        logs, bad = load_logs(a.logs, a.archives)
        n_found = 0
        for t in tasks:
            for s in SYSTEMS:
                lg = logs.get((t, s))
                if lg is None:
                    problems.append(f"{t} {s}: no freshlog log")
                    continue
                n_found += 1
                st = lg["start"]
                if st.get("v2_sha256") != V2_SHA256 or st.get("freshlog_commit") != V2_COMMIT:
                    problems.append(f"{t} {s}: the log names v2.py {str(st.get('v2_sha256'))[:12]} at "
                                    f"{st.get('freshlog_commit')}, not {V2_SHA256[:12]} at {V2_COMMIT}")
                rc = recount(lg["recs"])
                pr = parsed.get((t, s))
                if pr:
                    row = dict(pr["ints"], v2_kinds=pr["v2"], reread_kinds=pr["rr"])
                    diff = [k for k in ("edits", "acted", "stale_attempts", "stale_repeats", "v2_kinds", "reread_kinds")
                            if row[k] != rc[k]]
                    if diff:
                        problems.append(f"{t} {s}: the log's recount differs from the row in {diff}")
                rcs[(t, s)] = rc
        src = a.archives or a.logs
        ctx["logs_line"] = (f"`{src}`, {n_found} runs, every log recounted to its row" +
                            (f". Unreadable archives, none of them needed: {', '.join(os.path.basename(b) for b in bad)}"
                             if bad else ""))
        if bad and problems:
            problems.append("unreadable archives (a run without its log is listed above): " +
                            ", ".join(os.path.basename(b) for b in bad))
    else:
        ctx["logs_line"] = "not given, so the next-edit table is not computed"

    if problems:
        print(f"SETUP CHECKS FAILED ({len(problems)}). Nothing about outcomes is computed:")
        for x in problems[:60]:
            print(f"  {x}")
        if len(problems) > 60:
            print(f"  ... and {len(problems) - 60} more")
        return 3

    exc = []
    if ctx_runs:
        exc.append(f"runs ending with exit_context: {ctx_runs}, each with one more request, answered with HTTP 400")
    if lim_runs:
        exc.append(f"runs stopped by the time limit with a request in flight: {lim_runs}, each with one more "
                   f"request, logged as HTTP 502")
    if rt_runs:
        exc.append(f"runs with a client-timeout retry: {rt_runs}, with {rt_reqs} more "
                   f"request{'' if rt_reqs == 1 else 's'} than model calls in all, each answered with HTTP 200 and "
                   f"logged by the proxy as not received by the agent")
    ctx["checks"] = [
        f"every task of the set has its three runs or a listed exclusion: {len(tasks)} paired, "
        f"{len(ctx['excluded'])} excluded",
        "one row per run, every row complete and numeric, an exit status in every run",
        "proxy requests equal model calls with HTTP 200 throughout" + (f" ({', and '.join(exc)})" if exc else "")]
    if tl_runs:
        ctx["checks"].append(f"runs stopped by the per-run time limit (exit status time_limit, plan amendment "
                             f"of Dec 2): {tl_runs}, each with an empty patch")
    ctx["checks"] += [
        "in_resolve_rate agrees within every task",
        "Baseline acted on no attempt, R on exactly its reread verdicts, v2 on exactly its non-run verdicts",
        "stale attempts equal the stale verdict counts, and stale repeats do not exceed them",
        ("every run has one freshlog log naming v2.py " + V2_SHA256[:12] + " at " + V2_COMMIT +
         ", and its recount equals the run's row") if logs_used else "logs not given",
        ctx["order_line"] if not a.tasks else "explicit task list, no order check"]

    vals = {t: {s: values(by[(t, s)], parsed[(t, s)], rcs.get((t, s))) for s in SYSTEMS} for t in tasks}
    rr_tasks = [t for t in tasks if vals[t]["baseline"]["in_rr"]]
    con = contrasts(tasks, vals, [k for k, _ in METRICS], a.reps, a.seed)
    rcon = contrasts(rr_tasks, vals, ["resolved"], a.reps, a.seed)
    md = report(ctx, tasks, vals, rr_tasks, con, rcon, logs_used)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out + ".md", "w", encoding="utf-8") as f:
        f.write(md)
    write_csv(a.out + "_runs.csv", tasks, pos, vals)
    print("setup checks passed:")
    for x in ctx["checks"]:
        print(f"  {x}")
    print(f"wrote {a.out}.md and {a.out}_runs.csv ({len(tasks)} paired tasks, {len(rr_tasks)} in the resolve rate)")
    return 0


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rows", nargs="+", required=True, help="run tables (pilot_runs_<IID>.tsv) or folders holding them")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tasks", help="an explicit task list (the pilot test)")
    g.add_argument("--queue", nargs="+", help="the A7 queue files, in submission order (half A first)")
    ap.add_argument("--half", choices=("A", "all"), help="with --queue: positions 1-250, or all 500")
    ap.add_argument("--exclusions", help="instance<TAB>reason per line: infrastructure failures left after resubmission")
    lg = ap.add_mutually_exclusive_group()
    lg.add_argument("--archives", help="folder holding the jobs' pilot_<IID>_out.tgz (read in memory)")
    lg.add_argument("--logs", help="folder holding unpacked pilot_<IID>/freshlog_<system>.jsonl")
    ap.add_argument("--proxy-params", nargs="+", help="a7_extract.py's proxy_params.tsv files, read for "
                                                      "client_no_reply (client-timeout retries)")
    ap.add_argument("--out", required=True, help="output prefix: writes PREFIX.md and PREFIX_runs.csv")
    ap.add_argument("--note", help="a line printed under the title (e.g. that a run is a test, not A7 results)")
    ap.add_argument("--reps", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    if a.queue and not a.half:
        ap.error("--queue needs --half A or --half all")
    if a.tasks and a.half:
        ap.error("--half goes with --queue, not with --tasks")
    return a


def main(argv=None):
    a = parse_args(argv)
    try:
        return run(a)
    except InputError as e:
        print(f"a7_analysis: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
