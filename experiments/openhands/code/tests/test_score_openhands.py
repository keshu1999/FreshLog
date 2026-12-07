"""Checks for code/score_openhands.py.

From experiments/openhands/ (the detector is found in ../../freshlog):
    python3 code/tests/test_score_openhands.py

1. The hand-label set: 30 recorded oh_claude4 tool calls (fixtures/oh_claude4_labels.json, rebuilt by
   fixtures/make_fixture.py) must all get their label. The scorer check asked for >= 95% agreement. The fixture
   quotes recorded third-party runs, so it is not published here, and this check is skipped without it.
2. Synthetic edge cases that the recorded runs do not cover.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from score_openhands import classify, is_target, occurrences   # noqa: E402

STATE = {"file": "/workspace/proj__proj__1.0/pkg/mod.py", "current": "a = 2\nb = 2\nb = 2\n", "old": ["a = 1\nb = 2\n"]}


def sre(**args):
    return {"name": "str_replace_editor", "arguments": json.dumps(args)}


def bash(cmd):
    return {"name": "execute_bash", "arguments": json.dumps({"command": cmd})}


def test_hand_labels():
    path = os.path.join(HERE, "fixtures", "oh_claude4_labels.json")
    if not os.path.isfile(path):   # the fixture quotes recorded third-party runs, so it is not published
        print("   hand labels: skipped (fixture not published)")
        return
    fx = json.load(open(path))
    wrong = [(a["id"], a["label"], classify(a["call"], fx["states"][a["state"]]), a["why"])
             for a in fx["actions"] if classify(a["call"], fx["states"][a["state"]]) != a["label"]]
    n = len(fx["actions"])
    print(f"   hand labels: {n - len(wrong)}/{n} agree")
    for w in wrong:
        print("   disagree:", w)
    assert n == 30 and not wrong


def test_edits_on_the_target():
    p = "/workspace/proj__proj__1.0/pkg/mod.py"
    assert classify(sre(command="str_replace", path=p, old_str="a = 2", new_str="a = 3"), STATE) == "fresh_edit"
    assert classify(sre(command="str_replace", path=p, old_str="a = 1", new_str="a = 3"), STATE) == "stale_repeat"
    assert classify(sre(command="str_replace", path=p, old_str="zzz", new_str="a = 3"), STATE) == "other_edit"
    assert classify(sre(command="str_replace", path=p, old_str="", new_str="a = 3"), STATE) == "other_edit"
    assert classify(sre(command="str_replace", path=p, new_str="a = 3"), STATE) == "other_edit"
    for cmd in ("insert", "create", "undo_edit"):
        assert classify(sre(command=cmd, path=p, new_str="x", insert_line=1, file_text="x"), STATE) == "other_edit"


def test_text_rules_match_the_detector():
    p = "pkg/mod.py"
    # trailing whitespace is tolerated, as in fstale.common.contains
    assert classify(sre(command="str_replace", path=p, old_str="a = 2   "), STATE) == "fresh_edit"
    # leading indentation is not
    assert classify(sre(command="str_replace", path=p, old_str="  a = 2"), STATE) == "other_edit"
    # in the current file twice: OpenHands would refuse it, but the class is still a current-anchor edit
    assert classify(sre(command="str_replace", path=p, old_str="b = 2"), STATE) == "fresh_edit"
    assert occurrences(STATE["current"], "b = 2") == 2 and occurrences(STATE["current"], "a = 2") == 1


def test_paths():
    t = STATE["file"]
    for p in (t, "pkg/mod.py", "/testbed/pkg/mod.py", "/workspace/other__name__2.0/pkg/mod.py", "./pkg/mod.py"):
        assert is_target(p, t), p
    for p in ("pkg/mod.pyc", "other/mod.py", "pkg/", "/workspace/proj__proj__1.0/pkg", "", None):
        assert not is_target(p, t), p
    assert classify(sre(command="str_replace", path="other/mod.py", old_str="a = 1"), STATE) == "other"
    assert classify(sre(command="view", path="/workspace/proj__proj__1.0/pkg"), STATE) == "other"


def test_reads():
    assert classify(sre(command="view", path="pkg/mod.py", view_range=[1, 5]), STATE) == "refresh"
    assert classify(bash("cat pkg/mod.py"), STATE) == "refresh"
    assert classify(bash("cd /workspace/proj__proj__1.0 && grep -n 'a =' pkg/mod.py"), STATE) == "refresh"
    assert classify(bash("sed -n '1,20p' pkg/mod.py"), STATE) == "refresh"
    assert classify(bash("sed -i 's/a/b/' pkg/mod.py"), STATE) == "other"
    assert classify(bash("python -m pytest pkg/mod.py"), STATE) == "other"
    assert classify(bash("cat pkg/other.py"), STATE) == "other"
    for tool in ("latest", "history", "revalidate"):
        assert classify({"name": tool, "arguments": "{}"}, STATE) == "refresh"


def test_no_action_and_other_tools():
    assert classify(None, STATE) == "no_action"
    for name in ("think", "finish", "task_tracker", "browser"):
        assert classify({"name": name, "arguments": "{}"}, STATE) == "other"


def test_malformed_arguments_match_the_k16_rule():
    # bare JSON strings and lists score like {} (poc/score.py, K16); invalid JSON does not crash
    for name in ("str_replace_editor", "execute_bash", "think"):
        for bad in ('"x"', "[1, 2]", "not json", "", None):
            assert classify({"name": name, "arguments": bad}, STATE) == classify({"name": name, "arguments": "{}"}, STATE)
    # already-decoded dict arguments are accepted too
    assert classify({"name": "str_replace_editor",
                     "arguments": {"command": "view", "path": "pkg/mod.py"}}, STATE) == "refresh"
    # non-string values do not crash
    assert classify(sre(command="str_replace", path="pkg/mod.py", old_str=5), STATE) == "other_edit"
    assert classify({"name": "execute_bash", "arguments": json.dumps({"command": ["cat", "pkg/mod.py"]})},
                    STATE) == "other"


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
