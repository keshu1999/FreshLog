"""Checks for the rollout driver (poc/rollout.py) around the simulator: which replies it runs, which it censors.

No model or API is needed: the model's replies are scripted. Run: python -m poc.tests.test_rollout (or pytest).
The expected behaviour comes from SWE-agent v1.0.1 sweagent/tools/parsing.py (FunctionCallingParser) and
tools/defaults/config.yaml (the tools' arguments).
"""
import json
from types import SimpleNamespace as NS

import poc.rollout as R
from poc.winsim import WindowSim

KEY = "pkg/core/mod.py"
TEXT = "\n".join(f"x{i} = {i}" for i in range(1, 31)) + "\n"
TMPL = "{{observation}}"


def reply(*calls, content="thinking"):
    tcs = [NS(id=f"c{i}", function=NS(name=n, arguments=a)) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tcs or None))])


def run(replies, freshlog=False, steps=None, pre=None):
    """Run a rollout on scripted replies. steps defaults to the number of replies, so the script never runs out."""
    steps = len(replies) if steps is None else steps
    it = iter(replies)
    R._create = lambda cli, **kw: next(it)
    R.precheck_message = lambda fl, key, s: pre
    sim = WindowSim(KEY, TEXT)
    return R.rollout(None, None, [{"role": "system", "content": "s"}], [], sim, [], TMPL, freshlog, steps,
                     "m", 0.8, 1.0)


def kinds(log):
    return [e["kind"] for e in log]


def test_on_target_resolves_paths_like_the_tool():
    assert R.on_target("pkg/core/mod.py", KEY)
    assert R.on_target("/testbed/pkg/core/mod.py", KEY)
    assert R.on_target("./pkg/core/../core/mod.py", KEY)
    assert not R.on_target("mod.py", KEY)                     # relative to /testbed: another file
    assert not R.on_target("pkg/mod.py", KEY)
    assert not R.on_target("pkg/__init__.py", "pkg/core/__init__.py")


def test_open_of_another_file_with_the_same_name_is_not_simulated():
    sim = WindowSim("pkg/core/__init__.py", TEXT)
    assert R.step_obs(sim, None, "open", {"path": "pkg/__init__.py"}, False) == (None, "other")
    assert R.step_obs(sim, None, "open", {"path": "pkg/core/__init__.py"}, False)[1] == "view"


def test_arguments_the_parser_rejects_are_censored():
    sim = WindowSim(KEY, TEXT)
    assert R.step_obs(sim, None, "open", {"path": KEY, "line": 3}, False) == (None, "unsupported")   # unexpected
    assert R.step_obs(sim, None, "open", {"line_number": 3}, False) == (None, "unsupported")          # path missing
    assert R.step_obs(sim, None, "goto", {}, False) == (None, "unsupported")
    assert R.step_obs(sim, None, "scroll_down", {"n": 5}, False) == (None, "unsupported")
    assert R.step_obs(sim, None, "scroll_down", {}, False)[1] == "view"
    assert R.step_obs(sim, None, "bash", {"command": "ls"}, False) == (None, "other")


def test_several_tool_calls_stop_the_rollout():
    log = run([reply(("goto", '{"line_number": 5}'), ("scroll_down", "{}"))])
    assert kinds(log) == ["unsupported"] and log[0]["action"] == ["goto", "scroll_down"]


def test_no_tool_call_stops_the_rollout():
    log = run([reply(content="I think I'm done")])
    assert kinds(log) == ["no_action"] and log[0]["kind"] in R.CENSORED


def test_arguments_that_are_not_an_object_or_not_json_are_censored():
    assert kinds(run([reply(("open", '"pkg/core/mod.py"'))])) == ["unsupported"]
    assert kinds(run([reply(("edit", "{not json"))])) == ["unsupported"]


def test_view_then_successful_edit_stops_at_the_edit():
    log = run([reply(("goto", '{"line_number": 5}')),
               reply(("edit", json.dumps({"search": "x5 = 5", "replace": "x5 = 50"})))])
    assert kinds(log) == ["view", "edited"]


def test_failed_edit_is_requeried_and_stale_ones_are_marked():
    edit = ("edit", json.dumps({"search": "x5 = 4", "replace": "x5 = 50"}))     # text in no version of the file
    assert kinds(run([reply(edit), reply(("scroll_down", "{}"))], pre=None))[:1] == ["failed"]
    log = run([reply(edit), reply(("scroll_down", "{}"))], pre="FreshLog: stale", freshlog=True)
    assert kinds(log) == ["failed_stale", "view"] and log[0]["obs"] == "FreshLog: stale"
    log = run([reply(edit)], pre="FreshLog: stale", freshlog=False, steps=1)
    assert kinds(log) == ["failed_stale"] and log[0]["obs"].startswith("Your edit was not applied")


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
