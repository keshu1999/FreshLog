"""Local checks of a7_analysis.py, run before any A7 result exists (plan, section 7).

    python3 test_a7_analysis.py            (FRESHLOG_V2 may point to another v2.py, default the repository's freshlog/poc/freshlog/v2_as_run.py)

1. The pilot's 30 committed rows (results/pilot): the totals must equal those in
   PILOT_TABLES.md, and the combined table must give the same per-run values as the per-job tables in run2/.
2. The bootstrap equals analysis_v2.estimators.boot_task with one value per task.
3. Per-attempt logs written by the real freshlog_hook.py with the real v2.py (the fake SWE-agent from
   test_freshlog_hook.py), one scripted run in all three systems: verdicts, the next-edit classes, duplicates that
   ran, the recount against the row, and the same result from unpacked logs and from a job archive.
4. The A7 order and halves on 500 made-up ids: half A, a missing run, an exclusion, half B missing, a wrong order.
5. Setup checks: each broken row stops the script with exit 3 and writes nothing. A run ending with exit_context
   and one HTTP 400 passes. A run stopped by the time limit (the plan amendment of Dec 2) passes with an empty patch
   and at most one more request, logged as HTTP 502. Without its time_limit status, or with any other extra request
   or a patch, it stops the script. A client-timeout retry (the second plan amendment of Dec 2) passes when the proxy
   logged that many requests with no client reply (proxy_params.tsv), all answered with HTTP 200, and stops the
   script otherwise.
"""
import ast
import contextlib
import csv
import hashlib
import importlib
import importlib.util
import io
import json
import os
import random
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = os.path.dirname(HERE)                         # experiments/live-runs
ROOT = os.path.dirname(os.path.dirname(LIVE))        # the repository
sys.path.insert(0, HERE)
import a7_analysis as A  # noqa: E402

PILOT = os.path.join(LIVE, "results", "pilot")
SYSTEMS_DIR = os.path.join(LIVE, "pipeline", "15_systems")
PILOT_TOOLS = os.path.join(LIVE, "pipeline", "16_pilot")
V2 = os.environ.get("FRESHLOG_V2") or os.path.join(ROOT, "freshlog", "poc", "freshlog", "v2_as_run.py")


def call(*argv):
    """(exit code, printed text) of a7_analysis.main(argv)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = A.main(list(argv))
    return code, out.getvalue()


def read_csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def per_system(rows, key, only=None):
    return {s: sum(int(r[key]) for r in rows if r["system"] == s and (only is None or only(r))) for s in A.SYSTEMS}


def load_by_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- synthetic rows
def mkrow(iid, system, **kw):
    r = {"instance": iid, "system": system, "exit_status": "submitted", "steps": 10, "api_calls": 10,
         "tok_raw_in": 1000, "tok_cached_in": 500, "tok_out": 100, "wall_s": 60, "patch_chars": 100,
         "resolved": "False", "adjusted": "False", "in_resolve_rate": "True", "gold_resolved": "True",
         "proxy_requests": 10, "proxy_statuses": '{"200": 10}', "edits": 0, "acted": 0, "stale_attempts": 0,
         "stale_repeats": 0, "v2_kinds": "{}", "reread_kinds": "{}"}
    r.update(kw)
    return "\t".join(str(r[c]) for c in A.COLS)


def write_table(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write("\t".join(A.COLS) + "\n" + "".join(x + "\n" for x in lines))


def write_list(path, ids, image=False):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# test list\n" + "".join((f"{i}, docker://x@sha256:{i}" if image else i) + "\n" for i in ids))


# ---------------------------------------------------------------- 1. the pilot
def test_pilot_rows():
    """Totals as in PILOT_TABLES.md, from the combined and the per-job tables."""
    with tempfile.TemporaryDirectory() as d:
        code, text = call("--rows", os.path.join(PILOT, "pilot_runs_all.tsv"), "--tasks",
                          os.path.join(PILOT, "pilot_tasks.txt"), "--out", os.path.join(d, "all"))
        assert code == 0, text
        rows = read_csv(os.path.join(d, "all_runs.csv"))
        assert len(rows) == 30
        exp = {"stale_attempts": (2, 2, 2), "stale_repeats": (0, 1, 0), "edits": (123, 99, 66), "acted": (0, 24, 20),
               "differ": (3, 2, 3), "duplicate": (1, 0, 1), "dup_ran": (1, 0, 0), "already_applied": (1, 1, 1),
               "conflict": (1, 1, 1), "not_stale": (25, 22, 17), "run": (95, 75, 46)}
        for k, v in exp.items():
            got = per_system(rows, k)
            assert tuple(got[s] for s in A.SYSTEMS) == v, (k, got)
        rr = per_system(rows, "resolved", lambda r: r["in_resolve_rate"] == "1")
        assert tuple(rr[s] for s in A.SYSTEMS) == (2, 2, 2), rr
        assert sum(1 for r in rows if r["in_resolve_rate"] == "1") == 27      # 9 tasks x 3
        tin, tout = per_system(rows, "tok_in"), per_system(rows, "tok_out")
        assert tuple(round(tin[s] / 1e6, 2) for s in A.SYSTEMS) == (6.36, 9.02, 4.55), tin
        assert tuple(round(tout[s] / 1e3, 1) for s in A.SYSTEMS) == (36.5, 49.2, 27.8), tout
        steps = per_system(rows, "steps")
        assert tuple(round(steps[s] / 10, 1) for s in A.SYSTEMS) == (48.8, 56.2, 35.9), steps
        ex = {(r["system"], r["exit_status"]) for r in rows if r["exit_status"] != "submitted"}
        assert ex == {("baseline", "submitted (exit_format)"), ("v2", "exit_format")}, ex
        md = open(os.path.join(d, "all.md"), encoding="utf-8").read()
        assert f"**v2 {A.MINUS} Baseline: +0.000 [" in md
        assert f"v2 {A.MINUS} R +0.0 points [+0.0, +0.0]" in md          # the same 2 of 9 tasks resolved in R and v2
        assert "Out by the gold-F2P rule: `astropy__astropy-8707`." in md
        assert "Resolve-rate comparison: 9 of the 10 paired tasks" in md
        assert ";" not in md.split("## Setup checks")[1]                # no semicolons in report prose
        # the per-job tables (run2/, with the sphinx-11510 first job in run2a_) give the same runs
        code, text = call("--rows", os.path.join(PILOT, "run2"), "--tasks", os.path.join(PILOT, "pilot_tasks.txt"),
                          "--out", os.path.join(d, "jobs"))
        assert code == 0, text
        assert open(os.path.join(d, "jobs_runs.csv")).read() == open(os.path.join(d, "all_runs.csv")).read()


# ---------------------------------------------------------------- 2. the bootstrap
def test_bootstrap_equals_analysis_v2():
    est = load_by_path("estimators", os.path.join(ROOT, "experiments", "decision-points", "analysis", "analysis_v2", "estimators.py"))
    rnd = random.Random(7)
    # small counts (ties between neighbouring estimates) and wide values (no ties, so an index off by one shows)
    for n, pick in ((1, (-2, 0, 1)), (9, (-2, -1, 0, 0, 1, 3)), (40, (-2, -1, 0, 0, 1, 3)), (40, range(-9999, 9999))):
        tasks = sorted(f"t{i:03d}" for i in range(n))
        vals = [rnd.choice(pick) for _ in tasks]
        mine = A.boot({"x": vals, "y": [v * 2 for v in vals]}, 2000, 0)
        ref = est.boot_task([(t, v) for t, v in zip(tasks, vals)], {t: t for t in tasks}, reps=2000, seed=0)
        assert mine["x"] == tuple(ref), (n, mine["x"], ref)
        assert mine["y"] == (2 * ref[0], 2 * ref[1]), (n, mine["y"], ref)    # the same draws serve every column
    assert A.boot({"c": [3] * 25}, 1000, 0)["c"] == (3.0, 3.0)


# ---------------------------------------------------------------- 3. logs from the real hook and v2
F = "/testbed/pkg/mod.py"
ORIG = "def f(x):\n    return x\n\n\ndef g(y):\n    return y\n"
HELPER = 'edit "def g(y):" "def helper_one():\n    return 0\n\n\ndef g(y):"'
ACTIONS = [
    "open pkg/mod.py",
    'edit "return x" "return 2 * x"',          # run
    'edit "return x" "return 2 * x"',          # already_applied, next: the same quoted text again
    'edit "return x" "return 2 * x"',          # already_applied (a stale repeat), next: a current-anchor edit
    'edit "return y" "return y - 1"',          # run
    'edit "nothing like this" "zzz"',          # not_stale
    HELPER,                                    # run
    HELPER,                                    # duplicate, next: none before the run ends
]


def hook_log(system, iid, log_path):
    """Run ACTIONS through the real freshlog_hook with the real v2.py and the fake SWE-agent."""
    sys.path.insert(0, SYSTEMS_DIR)
    try:
        th = importlib.import_module("test_freshlog_hook")
        mod = th.fake_sweagent()
        import freshlog_hook
        importlib.reload(freshlog_hook)
        info = {"v2_path": V2, "v2_sha256": hashlib.sha256(open(V2, "rb").read()).hexdigest(),
                "freshlog_commit": A.V2_COMMIT, "instance": iid}
        freshlog_hook.install(system, log_path, V2, run_info=info)
        env = th.FakeEnv({F: ORIG})
        agent = mod.DefaultAgent(env)
        for a in ACTIONS:
            st = th.Step(a)
            try:
                agent.handle_action(st)
            except th._RetryWithOutput:
                pass
            agent.trajectory.append(st)
        return env
    finally:
        sys.path.remove(SYSTEMS_DIR)


def _canon(node):
    """A text form of a syntax tree: node names and their non-empty fields. It is the same on Python 3.9 to 3.14.
    ast.dump's own text is not, because Python 3.13 began to leave out empty fields."""
    if isinstance(node, ast.AST):
        parts = [f"{k}={_canon(v)}" for k, v in ast.iter_fields(node) if v is not None and v != []]
        return f"{type(node).__name__}({', '.join(parts)})"
    if isinstance(node, list):
        return "[" + ", ".join(_canon(x) for x in node) + "]"
    return repr(node)


def v2_code_sha256(path):
    """sha256 of v2.py's syntax tree without docstrings: the same for the A7 jobs' copy and this repository's v2_as_run.py."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(body, list) and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str)):
            node.body = body[1:] or [ast.Pass()]
    return hashlib.sha256(_canon(tree).encode()).hexdigest()


# The A7 jobs ran v2.py with sha256 A.V2_SHA256. This repository's v2_as_run.py differs from it only in docstrings and
# comments, so the logs below are written and checked with this file's own hash, once its code is shown to be the same.
# V2_CODE_SHA256 was taken from the jobs' v2.py, and Python 3.9, 3.12 and 3.14 give the same value.
# (v2.py itself has one fix since the runs, in the conflict reply, so its code hash differs.)
V2_CODE_SHA256 = "8aeb6e787d007dd569c8d3669fa6f1d1f057b887f552bb2eb5d6bab7bd435065"


def test_logs_from_real_hook():
    assert os.path.isfile(V2), f"v2.py not found at {V2} (set FRESHLOG_V2)"
    assert v2_code_sha256(V2) == V2_CODE_SHA256, "this v2.py does not have the A7 code"
    saved = A.V2_SHA256
    A.V2_SHA256 = hashlib.sha256(open(V2, "rb").read()).hexdigest()
    try:
        _logs_from_real_hook()
    finally:
        A.V2_SHA256 = saved


def _logs_from_real_hook():
    pt = load_by_path("pilot_tools", os.path.join(PILOT_TOOLS, "pilot_tools.py"))
    iid = "demo__demo-1"
    with tempfile.TemporaryDirectory() as d:
        logs = os.path.join(d, "logs", f"pilot_{iid}")
        os.makedirs(logs)
        lines, envs = [], {}
        for s in A.SYSTEMS:
            path = os.path.join(logs, f"freshlog_{s}.jsonl")
            envs[s] = hook_log(s, iid, path)
            c = pt.freshlog_counts(path)          # the job's own row writer
            lines.append(mkrow(iid, s, **c))
        recs = [json.loads(x) for x in open(os.path.join(logs, "freshlog_v2.jsonl"))]
        kinds = [r["v2_kind"] for r in recs if r.get("event") == "edit"]
        assert kinds == ["run", "already_applied", "already_applied", "run", "not_stale", "run", "duplicate"], kinds
        # Baseline and R added the helper twice, v2 refused the duplicate
        assert [envs[s].files[F].count("def helper_one") for s in A.SYSTEMS] == [2, 2, 1]
        write_table(os.path.join(d, "rows.tsv"), lines)
        write_list(os.path.join(d, "tasks.txt"), [iid])
        arch = os.path.join(d, "arch")
        os.makedirs(arch)
        with tarfile.open(os.path.join(arch, f"pilot_{iid}_out.tgz"), "w:gz") as tf:
            tf.add(logs, arcname=f"pilot_{iid}")
        base = ["--rows", os.path.join(d, "rows.tsv"), "--tasks", os.path.join(d, "tasks.txt"), "--reps", "200"]
        code, text = call(*base, "--logs", os.path.join(d, "logs"), "--out", os.path.join(d, "a"))
        assert code == 0, text
        code, text = call(*base, "--archives", arch, "--out", os.path.join(d, "b"))
        assert code == 0, text
        ra, rb = read_csv(os.path.join(d, "a_runs.csv")), read_csv(os.path.join(d, "b_runs.csv"))
        assert ra == rb
        for r in ra:
            assert (r["edits"], r["stale_attempts"], r["stale_repeats"], r["differ"]) == ("7", "2", "1", "3"), r
            assert (r["next_same"], r["next_anchor"], r["next_other"], r["next_none"]) == ("1", "1", "0", "1"), r
        assert {r["system"]: (r["acted"], r["dup_ran"]) for r in ra} == {
            "baseline": ("0", "1"), "reread": ("3", "1"), "v2": ("4", "0")}
        md = open(os.path.join(d, "a.md"), encoding="utf-8").read()
        assert "| v2 | already_applied | 2 | 1 | 1 | 0 | 0 |" in md and "| v2 | duplicate | 1 | 0 | 0 | 0 | 1 |" in md
        assert f"every run has one freshlog log naming v2.py {A.V2_SHA256[:12]} at 8bd65c1" in md
        # a row that disagrees with its log stops the script
        bad = [x.replace("\t2\t1\t{", "\t2\t0\t{") if "\tv2\t" in x else x for x in lines]
        assert bad != lines
        write_table(os.path.join(d, "rows.tsv"), bad)
        code, text = call(*base, "--logs", os.path.join(d, "logs"), "--out", os.path.join(d, "c"))
        assert code == 3 and "recount differs from the row in ['stale_repeats']" in text, text
        assert not os.path.exists(os.path.join(d, "c.md"))
        # a log written with another v2.py stops it too
        write_table(os.path.join(d, "rows.tsv"), lines)
        p = os.path.join(logs, "freshlog_reread.jsonl")
        txt = open(p).read()
        open(p, "w").write(txt.replace(A.V2_SHA256, "0" * 64, 1))
        code, text = call(*base, "--logs", os.path.join(d, "logs"), "--out", os.path.join(d, "e"))
        assert code == 3 and "the log names v2.py 000000000000" in text, text


# ---------------------------------------------------------------- 4. order and halves
def test_order_and_halves():
    ids = [f"repo{i % 7}__repo{i % 7}-{1000 + i}" for i in range(500)]
    order = sorted(ids)
    random.Random(0).shuffle(order)
    with tempfile.TemporaryDirectory() as d:
        qa, qb = os.path.join(d, "a7_queue_A.txt"), os.path.join(d, "a7_queue_B.txt")
        write_list(qa, order[:250], image=True)
        write_list(qb, order[250:], image=True)
        rows = [mkrow(t, s) for t in order[:250] for s in A.SYSTEMS]
        write_table(os.path.join(d, "rows.tsv"), rows)
        base = ["--rows", os.path.join(d, "rows.tsv"), "--queue", qa, qb, "--reps", "200"]
        code, text = call(*base, "--half", "A", "--out", os.path.join(d, "ok"))
        assert code == 0, text
        out = read_csv(os.path.join(d, "ok_runs.csv"))
        assert len(out) == 750 and sorted({int(r["position"]) for r in out}) == list(range(1, 251))
        assert "half A of the A7 order" in open(os.path.join(d, "ok.md"), encoding="utf-8").read()
        # half B has no rows: --half all must stop, not analyse a part
        code, text = call(*base, "--half", "all", "--out", os.path.join(d, "all"))
        assert code == 4 and "250 of the 500 tasks lack a run" in text, text[:300]
        assert not os.path.exists(os.path.join(d, "all.md"))
        # one missing run in half A stops it, unless the task is listed as an infrastructure failure
        gone = order[17]
        write_table(os.path.join(d, "rows.tsv"), [x for x in rows if not x.startswith(f"{gone}\tv2\t")])
        code, text = call(*base, "--half", "A", "--out", os.path.join(d, "miss"))
        assert code == 4 and f"{gone}: no row for v2" in text, text
        ex = os.path.join(d, "excl.tsv")
        open(ex, "w").write(f"# infrastructure failures left after the resubmission\n{gone}\tvLLM did not start twice\n")
        code, text = call(*base, "--half", "A", "--exclusions", ex, "--out", os.path.join(d, "ex"))
        assert code == 0, text
        assert len(read_csv(os.path.join(d, "ex_runs.csv"))) == 747
        assert f"`{gone}`: vLLM did not start twice" in open(os.path.join(d, "ex.md"), encoding="utf-8").read()
        # an exclusion for a task whose three runs all exist is refused
        write_table(os.path.join(d, "rows.tsv"), rows)
        code, text = call(*base, "--half", "A", "--exclusions", ex, "--out", os.path.join(d, "ex2"))
        assert code == 3 and "listed as excluded but has all three runs" in text, text
        # a queue that is not the planned order is refused
        swapped = order[:]
        swapped[3], swapped[4] = swapped[4], swapped[3]
        write_list(qa, swapped[:250], image=True)
        code, text = call(*base, "--half", "A", "--out", os.path.join(d, "bad"))
        assert code == 3 and "first difference at position 4" in text, text


# ---------------------------------------------------------------- 5. setup checks
# A run stopped by pilot.sh's time limit with its last request in flight, as pytest-5787 Baseline in half B: an empty
# patch (graded as nothing) and one more request than model calls, logged as HTTP 502.
STOPPED = {"exit_status": "time_limit", "patch_chars": 0, "resolved": "", "adjusted": "", "proxy_requests": 11,
           "proxy_statuses": '{"200": 10, "502": 1}'}


def write_params(path, no_reply):
    """a7_extract.py's proxy_params.tsv with its real columns. The script reads only client_no_reply."""
    cols = ["instance", "system", "requests", "model", "temperature", "top_p", "enable_thinking", "max_tokens",
            "seed_ok", "statuses", "client_no_reply"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\t".join(cols) + "\n")
        for (t, s), n in no_reply.items():
            f.write("\t".join([t, s] + [""] * 8 + [str(n)]) + "\n")


def test_setup_checks():
    t1, t2 = "aa__aa-1", "bb__bb-2"
    good = {(t, s): {} for t in (t1, t2) for s in A.SYSTEMS}
    cases = [
        ("proxy", {(t1, "reread"): {"proxy_requests": 11}}, "11 proxy requests"),
        ("status", {(t1, "v2"): {"proxy_statuses": '{"200": 9, "500": 1}'}}, "proxy requests"),
        ("in_rr", {(t2, "v2"): {"in_resolve_rate": "False"}}, "in_resolve_rate differs"),
        ("acted", {(t1, "baseline"): {"edits": 1, "acted": 1, "v2_kinds": '{"run": 1}', "reread_kinds": '{"run": 1}'}},
         "its rule gives 0"),
        ("resolved", {(t2, "reread"): {"resolved": ""}}, "resolved is ''"),
        ("stale", {(t1, "v2"): {"stale_attempts": 1}}, "is not the stale verdict count"),
        ("kinds", {(t1, "v2"): {"edits": 1, "acted": 1, "v2_kinds": '{"maybe": 1}', "reread_kinds": '{"run": 1}'}},
         "unknown verdicts"),
        ("ctx400", {(t2, "baseline"): {"proxy_requests": 11, "proxy_statuses": '{"200": 10, "400": 1}'}},
         "11 proxy requests"),
        # the time limit (the plan amendment of Dec 2): the row as it was before the amendment, with no exit status
        ("noexit", {(t1, "baseline"): {**STOPPED, "exit_status": ""}}, "no exit status"),
        # an HTTP 502 without the time_limit status, two of them, a 400 instead, or a patch
        ("x502", {(t1, "v2"): {**STOPPED, "exit_status": "submitted"}}, "11 proxy requests"),
        ("limit2", {(t1, "v2"): {**STOPPED, "proxy_requests": 12, "proxy_statuses": '{"200": 10, "502": 2}'}},
         "12 proxy requests"),
        ("limit400", {(t1, "v2"): {**STOPPED, "proxy_statuses": '{"200": 10, "400": 1}'}}, "11 proxy requests"),
        ("limitpatch", {(t1, "v2"): {**STOPPED, "patch_chars": 100, "resolved": "False", "adjusted": "False"}},
         "stopped by the time limit but has a patch of 100 characters"),
    ]
    with tempfile.TemporaryDirectory() as d:
        write_list(os.path.join(d, "tasks.txt"), [t1, t2])
        base = ["--tasks", os.path.join(d, "tasks.txt"), "--reps", "100"]
        for name, change, msg in cases:
            p = os.path.join(d, f"{name}.tsv")
            write_table(p, [mkrow(t, s, **{**good[(t, s)], **change.get((t, s), {})}) for t, s in good])
            code, text = call("--rows", p, *base, "--out", os.path.join(d, name))
            assert code == 3 and msg in text, (name, code, text)
            assert not os.path.exists(os.path.join(d, f"{name}.md")), name
        # an empty patch is graded as nothing: resolved empty, counted as not resolved
        p = os.path.join(d, "empty.tsv")
        write_table(p, [mkrow(t, s, **({"resolved": "", "adjusted": "", "patch_chars": 0} if s == "v2" else {}))
                        for t, s in good])
        code, text = call("--rows", p, *base, "--out", os.path.join(d, "empty"))
        assert code == 0, text
        # a run that ends with exit_context has one more request, its last, answered with HTTP 400
        p = os.path.join(d, "ctx.tsv")
        write_table(p, [mkrow(t, s, **({"exit_status": "submitted (exit_context)", "proxy_requests": 11,
                                         "proxy_statuses": '{"200": 10, "400": 1}'} if (t, s) == (t2, "reread") else {}))
                        for t, s in good])
        code, text = call("--rows", p, *base, "--out", os.path.join(d, "ctx"))
        assert code == 0 and "(runs ending with exit_context: 1, each with one more request" in text, text
        assert "| submitted (exit_context) | 0 | 1 | 0 |" in open(os.path.join(d, "ctx.md"), encoding="utf-8").read()
        # runs stopped by the time limit: t1 Baseline with its last request in flight (logged as HTTP 502), t2 R
        # stopped between requests. Both are kept, and each counts as not resolved.
        p = os.path.join(d, "limit.tsv")
        stop = {(t1, "baseline"): STOPPED, (t2, "reread"): {**STOPPED, "proxy_requests": 10,
                                                          "proxy_statuses": '{"200": 10}'}}
        write_table(p, [mkrow(t, s, **stop.get((t, s), {})) for t, s in good])
        code, text = call("--rows", p, *base, "--out", os.path.join(d, "limit"))
        assert code == 0, text
        assert "(runs stopped by the time limit with a request in flight: 1, each with one more request, logged as " \
               "HTTP 502)" in text, text
        assert "runs stopped by the per-run time limit (exit status time_limit, plan amendment of Dec 2): 2, each " \
               "with an empty patch" in text, text
        md = open(os.path.join(d, "limit.md"), encoding="utf-8").read()
        assert "| time_limit | 1 | 1 | 0 |" in md, md
        assert "per-run time limit (exit status time_limit, plan amendment of Dec 2): Baseline 1, R 1, v2 0." in md
        assert ";" not in md.split("## Setup checks")[1]
        out = {(r["instance"], r["system"]): r for r in read_csv(os.path.join(d, "limit_runs.csv"))}
        assert out[(t1, "baseline")]["resolved"] == "0" and out[(t2, "reread")]["resolved"] == "0"
        assert out[(t1, "baseline")]["exit_status"] == "time_limit"
        # a client-timeout retry, as sphinx-7757 v2 in half B: one more request than model calls, answered with HTTP
        # 200, that the proxy logged as never received by the client
        p = os.path.join(d, "retry.tsv")
        write_table(p, [mkrow(t, s, **({"proxy_requests": 11, "proxy_statuses": '{"200": 11}'}
                                        if (t, s) == (t1, "v2") else {})) for t, s in good])
        pp = os.path.join(d, "params.tsv")
        write_params(pp, {(t, s): int((t, s) == (t1, "v2")) for t, s in good})
        code, text = call("--rows", p, *base, "--proxy-params", pp, "--out", os.path.join(d, "retry"))
        assert code == 0, text
        assert "(runs with a client-timeout retry: 1, with 1 more request than model calls in all, each answered " \
               "with HTTP 200 and logged by the proxy as not received by the agent)" in text, text
        md = open(os.path.join(d, "retry.md"), encoding="utf-8").read()
        assert "- Proxy parameters: `" in md and ";" not in md.split("## Setup checks")[1]
        # without the proxy parameters, or with a count that does not match, it stops the script
        code, text = call("--rows", p, *base, "--out", os.path.join(d, "retry_none"))
        assert code == 3 and "11 proxy requests" in text, text
        write_params(pp, {(t1, "v2"): 2})
        code, text = call("--rows", p, *base, "--proxy-params", pp, "--out", os.path.join(d, "retry_two"))
        assert code == 3 and "11 proxy requests" in text, text
        # an extra request answered with an error is not a retry
        write_table(p, [mkrow(t, s, **({"proxy_requests": 11, "proxy_statuses": '{"200": 10, "500": 1}'}
                                        if (t, s) == (t1, "v2") else {})) for t, s in good])
        write_params(pp, {(t1, "v2"): 1})
        code, text = call("--rows", p, *base, "--proxy-params", pp, "--out", os.path.join(d, "retry_500"))
        assert code == 3 and "11 proxy requests" in text, text
        for name in ("retry_none", "retry_two", "retry_500"):
            assert not os.path.exists(os.path.join(d, f"{name}.md")), name
        # two rows for one run
        p = os.path.join(d, "dup.tsv")
        write_table(p, [mkrow(t, s) for t, s in good] + [mkrow(t1, "v2")])
        code, text = call("--rows", p, *base, "--out", os.path.join(d, "dup"))
        assert code == 3 and "two rows for one run" in text, text


def main():
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]
    bad = 0
    for n, f in tests:
        try:
            f()
            print("PASS", n)
        except AssertionError as e:
            bad += 1
            print("FAIL", n, str(e)[:2000])
    print(f"{len(tests) - bad}/{len(tests)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
