"""Checks for poc/freshlog/v2.py (FreshLog v2: version-checked writes, the duplicate guard, the re-read control).

Run: python -m poc.tests.test_v2   (or pytest -q poc/tests)
With FRESHLOG_POC_INPUTS set to the v1 build job's poc_inputs/poc folder (meta_*, state_*, build_status.jsonl),
test_v1_moments also checks the 574 main-analysis moments: 339 already applied, 58 clean merge, 177 conflict.
"""
import json
import os
import shlex
import tempfile

from poc.freshlog.engine import FreshLog
from poc.freshlog.v2 import blame, check_edit, classify_stale_edit, reread_check, versions_from_engine


def V(step, text, source="edit_tool"):
    return {"step": step, "text": text, "source": source}


def test_run_when_the_text_is_current():
    vs = [V(1, "a = 1\nb = 2\n", "initial")]
    assert check_edit(vs, "a = 1", "a = 3", "m.py").kind == "run"


def test_already_applied_names_the_step_and_leaves_the_file():
    vs = [V(1, "def f():\n    x = 1\n    return x\n", "initial"), V(5, "def f():\n    x = 2\n    return x\n")]
    v = check_edit(vs, "    x = 1", "    x = 2", "m.py")
    assert v.kind == "already_applied" and v.new_text is None
    assert "already contains this change" in v.reply and "Your edit at step 5 made it" in v.reply
    assert "2:    x = 2" in v.reply and v.region == (2, 2) and v.source_step == 1 and v.changed_steps == [5]


def test_clean_merge_applies_the_change_to_the_current_file():
    old = "def f():\n    x = 1\n    y = 2\n    return x\n"
    cur = "def f():\n    x = 1\n    y = 2\n    return y\n"
    vs = [V(1, old, "initial"), V(3, cur)]
    v = check_edit(vs, "    x = 1\n    y = 2\n    return x", "    x = 10\n    y = 2\n    return x", "m.py", apply_merges=True)
    assert v.kind == "clean_merge"
    assert v.new_text == "def f():\n    x = 10\n    y = 2\n    return y\n"
    assert "Applied to the current version" in v.reply and "step 1" in v.reply and "step 3" in v.reply


def test_clean_merge_keeps_untouched_lines_exactly():
    vs = [V(1, "a = 1   \nb = 2\nkeep\nc = 3\n", "initial"), V(2, "a = 1   \nb = 2\nkeep\nd = 3\n")]
    v = check_edit(vs, "b = 2\nkeep\nc = 3", "b = 20\nkeep\nc = 3", "m.py", apply_merges=True)
    assert v.kind == "clean_merge" and v.new_text == "a = 1   \nb = 20\nkeep\nd = 3\n"


def test_change_touching_a_later_change_is_not_applied():
    # v1 run, S1-django-16100: a line inserted right above a line that a later edit rewrote
    vs = [V(1, "x()\n    if ok:\n        go()\n", "initial"), V(2, "x()\n    if ready:\n        go()\n")]
    v = check_edit(vs, "    if ok:", "    with lock:\n    if ok:", "m.py")
    assert v.kind == "conflict" and v.new_text is None
    assert "more than once" not in v.reply   # the quote occurs once: no repeated-quote reason


def test_as_run_copy_keeps_the_old_reason():
    # the experiments ran v2_as_run.py, which gave the repeated-quote reason after every refused clean merge
    from poc.freshlog import v2_as_run
    vs = [V(1, "x()\n    if ok:\n        go()\n", "initial"), V(2, "x()\n    if ready:\n        go()\n")]
    old = v2_as_run.check_edit(vs, "    if ok:", "    with lock:\n    if ok:", "m.py")
    new = check_edit(vs, "    if ok:", "    with lock:\n    if ok:", "m.py")
    assert old.kind == new.kind == "conflict" and old.region == new.region
    assert old.reply == new.reply + " The quoted text occurs more than once in the version from step 1, so FreshLog did not apply it."


def test_repeated_lines_are_not_merged():
    # v1 run, S1-django-13109: removing one of two identical lines when the file has changed around them
    vs = [V(1, "import a\nimport b\nimport b\nimport c\n", "initial"), V(2, "import a\nimport z\nimport b\nimport c\n")]
    v = check_edit(vs, "import b\nimport b", "import b", "m.py")
    assert v.kind != "clean_merge" and v.new_text is None


def test_clean_merge_skips_the_part_already_in_the_file():
    vs = [V(1, "a\nb\nc\nd\n", "initial"), V(2, "a\nB\nc\nd\n")]
    v = check_edit(vs, "b\nc\nd", "B\nc\nD", "m.py", apply_merges=True)
    assert v.kind == "clean_merge" and v.new_text == "a\nB\nc\nD\n"


def test_clean_merge_is_proposed_by_default():
    vs = [V(1, "a\nb\nc\nd\n", "initial"), V(2, "a\nB\nc\nd\n")]
    v = check_edit(vs, "b\nc\nd", "B\nc\nD", "m.py")
    assert v.kind == "clean_merge" and v.new_text is None and v.proposed_text == "a\nB\nc\nD\n"
    assert v.reply.startswith("Not applied.") and "Proposed result" in v.reply and "open the file" not in v.reply


def test_conflict_shows_the_quoted_lines_as_they_read_now():
    vs = [V(1, "def f():\n    x = 1\n    return x\n", "initial"), V(4, "def f():\n    x = 5\n    return x\n", "shell")]
    v = check_edit(vs, "    x = 1", "    x = 2", "m.py")
    assert v.kind == "conflict" and v.new_text is None
    assert "Not applied" in v.reply and "2:    x = 5" in v.reply and v.region == (2, 2)
    assert "a shell command" in v.reply and "step 4" in v.reply


def test_ambiguous_clean_merge_is_not_applied():
    vs = [V(1, "a\nb\nc\na\nb\nc\n", "initial"), V(2, "a\nb\nC\na\nb\nC\n")]
    assert classify_stale_edit(vs[0]["text"], vs[1]["text"], "b\nc", "B\nc") == ("clean_merge", True)
    v = check_edit(vs, "b\nc", "B\nc", "m.py")
    assert v.kind == "conflict" and v.new_text is None
    assert v.reply.endswith("\nThe quoted text occurs more than once in the version from step 1, so FreshLog did not apply it.")


def test_not_stale_gets_the_reread_reply():
    vs = [V(1, "a\n", "initial"), V(2, "b\n")]
    v = check_edit(vs, "zzz", "y", "m.py")
    assert v.kind == "not_stale" and v.reply == reread_check(vs, "zzz", "m.py").reply


def test_duplicate_guard_needs_the_same_earlier_edit():
    vs = [V(1, "import os\n\ndef f():\n    pass\n", "initial"), V(4, "import os\nimport sys\n\ndef f():\n    pass\n")]
    prior = [{"step": 4, "search": "import os", "replace": "import os\nimport sys"}]
    v = check_edit(vs, "import os", "import os\nimport sys", "m.py", prior)
    assert v.kind == "duplicate" and v.region == (2, 2)
    assert "Your edit at step 4 added them" in v.reply
    assert check_edit(vs, "import os", "import os\nimport sys", "m.py").kind == "run"    # no matching earlier edit


def test_blame_tracks_the_step_of_each_line():
    vs = [V(1, "l1\nl2\nl3\n", "initial"), V(3, "l1\nL2\nl3\n"), V(7, "l1\nL2\nnew\nl3\n")]
    assert blame(vs) == [1, 3, 7, 1, 1]


def test_reread_control_shows_lines_around_the_last_change_without_versions():
    old = "".join(f"line {i}\n" for i in range(1, 31))
    cur = old.replace("line 20\n", "line twenty\n")
    vs = [V(1, old, "initial"), V(2, cur)]
    r = reread_check(vs, "line 20", "m.py")
    assert r.kind == "reread" and r.region == (8, 30) and "Current lines 8-30" in r.reply and "step" not in r.reply
    assert reread_check(vs, "line 21", "m.py").kind == "run"


def test_versions_from_the_engine():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "m.py")
        open(p, "w").write("a = 1\n")
        fl = FreshLog(d)
        fl.track("m.py", 1)
        open(p, "w").write("a = 2\n")
        fl.after_step(2, "edit_tool")
        vs = versions_from_engine(fl, "m.py")
        assert [(v["step"], v["text"], v["source"]) for v in vs] == [(1, "a = 1\n", "initial"), (2, "a = 2\n", "edit_tool")]
        assert check_edit(vs, "a = 1", "a = 2", "m.py").kind == "already_applied"


def test_v1_moments():
    poc = os.environ.get("FRESHLOG_POC_INPUTS")
    if not poc:
        print("   (skipped: set FRESHLOG_POC_INPUTS to the v1 build job's poc_inputs/poc folder)")
        return
    counts, verdicts = {}, {}
    for line in open(os.path.join(poc, "build_status.jsonl")):
        b = json.loads(line)
        fid = b.get("fidelity") or {}
        if not (b.get("ok") and (b.get("stale_check") or {}).get("valid_stale")
                and fid.get("target_matched") == fid.get("target_views")):
            continue
        meta = json.load(open(os.path.join(poc, f"meta_{b['case']}.json")))
        state = json.load(open(os.path.join(poc, f"state_{b['case']}.json")))
        search, replace = shlex.split(meta["recorded_action_t"].split(None, 1)[1])[:2]
        old = [o for o in state["old"] if search.strip() and (search in o or "\n".join(x.rstrip() for x in search.split("\n")).strip("\n")
                                                               in "\n".join(x.rstrip() for x in o.split("\n")))][-1]
        kind, _ = classify_stale_edit(old, state["current"], search, replace)
        counts[kind] = counts.get(kind, 0) + 1
        vs = [V(i, t) for i, t in enumerate(state["old"])] + [V(len(state["old"]), state["current"])]
        k = check_edit(vs, search, replace, state["file"]).kind
        verdicts[k] = verdicts.get(k, 0) + 1
    print(f"   classes {counts}, verdicts {verdicts}")
    assert counts == {"already_applied": 339, "clean_merge": 58, "conflict": 177}
    assert verdicts.get("already_applied") == 339 and sum(verdicts.values()) == 574


if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except AssertionError as e:
            failed += 1
            print("FAIL", name, e)
    print(f"{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(1 if failed else 0)
