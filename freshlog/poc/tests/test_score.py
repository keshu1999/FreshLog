"""Checks for poc/score.py classify() and short() on malformed tool-call arguments.

Run: python -m poc.tests.test_score   (or pytest -q poc/tests)
"""
from poc.score import classify, short

STATE = {"file": "/testbed/pkg/mod.py", "current": "a = 2\n", "old": ["a = 1\n"]}


def call(name, arguments):
    return {"name": name, "arguments": arguments}


def test_bare_json_string_arguments_score_as_other():
    # v1 run, Step 6: 7 answers were bash calls whose arguments were a bare JSON string
    assert classify(call("bash", '"cd astropy/timeseries/tests"'), STATE) == "other"
    assert classify(call("edit", '"a = 1"'), STATE) == "other_edit"     # same as an edit with no search text


def test_bare_json_string_matches_the_v1_rule():
    # the v1 run scored these like arguments {} (poc_report.py args_object)
    for name in ("bash", "edit", "open", "search_file", "goto"):
        assert classify(call(name, '"x"'), STATE) == classify(call(name, "{}"), STATE)
        assert classify(call(name, "[1, 2]"), STATE) == classify(call(name, "{}"), STATE)


def test_invalid_json_unchanged():
    assert classify(call("bash", "not json"), STATE) == "other"


def test_normal_calls_unchanged():
    assert classify(call("edit", '{"search": "a = 2", "replace": "a = 3"}'), STATE) == "fresh_edit"
    assert classify(call("edit", '{"search": "a = 1", "replace": "a = 3"}'), STATE) == "stale_repeat"
    assert classify(call("bash", '{"command": "cat pkg/mod.py"}'), STATE) == "refresh"
    assert classify(None, STATE) == "no_action"


def test_short_does_not_crash():
    assert short(call("bash", '"cd x"')).startswith("bash raw=")
    assert short(call("edit", '{"search": "a"}')) == 'edit search="a"'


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
