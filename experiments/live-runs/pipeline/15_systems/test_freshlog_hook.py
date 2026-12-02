"""Local tests for freshlog_hook.py with a fake SWE-ReX env and a fake DefaultAgent (no SWE-agent, no CHTC).

    FRESHLOG_V2=<repository>/freshlog/poc/freshlog/v2.py python3.11 test_freshlog_hook.py

The fake DefaultAgent.handle_action copies the fork's token handling (agents.py:997-1031): the tool output comes from
env.communicate, and RETRY_WITH_OUTPUT_TOKEN in it is removed and raises _RetryWithOutput.
"""
import json
import os
import shlex
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

TOKEN = "###SWE-AGENT-RETRY-WITH-OUTPUT###"
REG = "/root/.swe-agent-env"


class _RetryWithOutput(Exception):
    pass


class DefaultAgent:
    def __init__(self, env):
        self._env = env
        self.trajectory = []

    def handle_action(self, step):
        step.observation = self._env.communicate(input=step.action.strip(), timeout=5, check="ignore")
        if TOKEN in step.observation:
            step.observation = step.observation.replace(TOKEN, "")
            raise _RetryWithOutput()
        return step


def fake_sweagent():
    pkg, sub, mod = types.ModuleType("sweagent"), types.ModuleType("sweagent.agent"), types.ModuleType("sweagent.agent.agents")
    fresh = type("DefaultAgent", (DefaultAgent,), {"handle_action": DefaultAgent.handle_action})   # unpatched per run
    mod.DefaultAgent, mod.RETRY_WITH_OUTPUT_TOKEN, mod._RetryWithOutput = fresh, TOKEN, _RetryWithOutput
    pkg.agent, sub.agents = sub, mod
    sys.modules.update({"sweagent": pkg, "sweagent.agent": sub, "sweagent.agent.agents": mod})
    return mod


class FakeEnv:
    """Files in a dict. Tools: open/create PATH, edit SEARCH REPLACE (whole open file, like the windowed tool when the
    text is shown), SHELL PATH NEWTEXT (any other command that rewrites a file), and anything else (no change)."""

    def __init__(self, files):
        self.files = dict(files)
        self.files[REG] = "{}"
        self.calls = []

    def read_file(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    def _cur(self):
        return json.loads(self.files[REG]).get("CURRENT_FILE")

    def communicate(self, input, timeout=None, check=None):
        self.calls.append(input)
        p = shlex.split(input)
        if p[0] in ("open", "create"):
            path = p[1] if p[1].startswith("/") else "/testbed/" + p[1]
            if p[0] == "create":
                self.files[path] = ""
            self.files[REG] = json.dumps({"CURRENT_FILE": path})
            return f"[File: {path}]"
        if p[0] == "edit":
            cur = self._cur()
            text = self.files[cur]
            if p[1] not in text:
                return f"Your edit was not applied (file not modified): Text {p[1]!r} not found\n{TOKEN}\n"
            self.files[cur] = text.replace(p[1], p[2], 1)
            return "Text replaced."
        if p[0] == "SHELL":
            self.files[p[1]] = p[2]
            return ""
        return "ok"


class Step:
    def __init__(self, action, tool_calls=None):
        self.action, self.tool_calls, self.observation = action, tool_calls, None


def fc(name, **args):
    return [{"type": "function", "id": "c1", "function": {"name": name, "arguments": json.dumps(args)}}]


F = "/testbed/pkg/mod.py"
ORIG = "def f(x):\n    return x\n\n\ndef g(y):\n    return y\n"


def run(system, actions, files=None):
    """Install a fresh hook, run the actions in order; returns (core, env, outcomes, log records)."""
    mod = fake_sweagent()
    import importlib
    import freshlog_hook
    importlib.reload(freshlog_hook)
    log = tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False).name
    core = freshlog_hook.install(system, log, os.environ["FRESHLOG_V2"])
    env = FakeEnv(files or {F: ORIG})
    agent = mod.DefaultAgent(env)
    outs = []
    for a in actions:
        st = Step(*a) if isinstance(a, tuple) else Step(a)
        try:
            agent.handle_action(st)
            outs.append(("ok", st.observation))
        except _RetryWithOutput:
            outs.append(("retry", st.observation))
        agent.trajectory.append(st)        # SWE-agent adds retried attempts to the trajectory too
    recs = [json.loads(line) for line in open(log)]
    return core, env, outs, recs


def edit(s, r):
    return (f"edit {shlex.quote(s)} {shlex.quote(r)}", fc("edit", search=s, replace=r))


# a stale edit whose change the file already has: step 1 changes `return x` -> `return x + 1`, step 2 (shell) changes
# g, step 3 repeats the step-1 edit with the old text
STALE = ["open pkg/mod.py", edit("    return x\n", "    return 1 + x\n"),
         "SHELL " + F + " " + shlex.quote(ORIG.replace("return x", "return 1 + x").replace("return y", "return 2 * y")),
         edit("    return x\n", "    return 1 + x\n")]


def edits(recs):
    return [r for r in recs if r["event"] == "edit"]


def test_baseline_logs_the_verdict_and_runs_the_edit():
    core, env, outs, recs = run("baseline", STALE)
    e = edits(recs)
    assert [x["step"] for x in e] == [1, 3], e
    assert e[0]["v2_kind"] == "run" and e[0]["success"] and not e[0]["acted"]
    assert e[1]["v2_kind"] == "already_applied" and e[1]["reread_kind"] == "reread", e[1]
    assert e[1]["executed"] and not e[1]["acted"] and not e[1]["success"]
    assert e[1]["v2_source_step"] == 0 and e[1]["v2_changed_steps"] == [1, 2], e[1]
    assert outs[3][0] == "retry" and "not applied" in outs[3][1]      # the tool's own error, as recorded
    assert env.calls[-1].startswith("edit")                             # the edit really ran


def test_v2_replies_instead_of_running_the_stale_edit():
    core, env, outs, recs = run("v2", STALE)
    e = edits(recs)
    assert e[1]["v2_kind"] == "already_applied" and e[1]["acted"] and not e[1]["executed"]
    assert outs[3][0] == "retry", outs[3]                               # SWE-agent treats it as a failed edit
    assert outs[3][1].startswith("No change made:") and TOKEN not in outs[3][1], outs[3]
    assert "Your edit at step 1 made it" in outs[3][1], outs[3][1]
    assert not env.calls[-1].startswith("edit")                         # the tool was never called


def test_reread_replies_with_the_current_lines():
    core, env, outs, recs = run("reread", STALE)
    e = edits(recs)
    assert e[1]["acted"] and e[1]["reread_kind"] == "reread"
    assert outs[3][0] == "retry" and outs[3][1].startswith("Your edit was not applied: the text you searched for")


def test_fresh_edit_runs_in_every_system():
    for system in ("baseline", "reread", "v2"):
        core, env, outs, recs = run(system, ["open pkg/mod.py", edit("    return y\n", "    return y * 3\n")])
        e = edits(recs)
        assert e[0]["v2_kind"] == "run" and not e[0]["acted"] and e[0]["success"], (system, e)
        assert "return y * 3" in env.files[F]


def test_versions_and_sources():
    core, env, outs, recs = run("baseline", STALE)
    v = [(r["step"], r["source"]) for r in recs if r["event"] == "version"]
    assert v == [(0, "initial"), (1, "edit_tool"), (2, "shell")], v


def test_duplicate_guard_only_acts_in_v2():
    ins = edit("def g(y):\n", "def helper_one():\n    return 'helper value'\n\n\ndef g(y):\n")
    for system, acted in (("baseline", False), ("reread", False), ("v2", True)):
        core, env, outs, recs = run(system, ["open pkg/mod.py", ins, ins])
        e = edits(recs)
        assert e[1]["v2_kind"] == "duplicate" and e[1]["acted"] is acted, (system, e[1])
        assert env.files[F].count("def helper_one():") == (1 if acted else 2), (system, env.files[F])


def test_create_then_edit_and_shell_action_fallback():
    core, env, outs, recs = run("v2", ["create new.py", edit("", "x = 1\n"), "SHELL /testbed/new.py 'x = 2\n'"])
    v = [(r["step"], r["source"]) for r in recs if r["event"] == "version"]
    assert v[0] == (0, "edit_tool"), v
    # edit with an empty search is not stale (no text): v2 says not_stale -> R's reply, so v2 does act
    e = edits(recs)
    assert e[0]["v2_kind"] == "not_stale" and e[0]["acted"], e


def test_edit_parsed_from_the_shell_action_without_tool_calls():
    core, env, outs, recs = run("v2", ["open pkg/mod.py", "edit '    return x\n' '    return 1 + x\n'",
                                       "SHELL " + F + " " + shlex.quote(ORIG.replace("return x", "return 1 + x")),
                                       "edit '    return x\n' '    return 1 + x\n'"])
    e = edits(recs)
    assert e[1]["v2_kind"] == "already_applied" and e[1]["acted"], e


def test_patch_swerex_lets_autosubmission_pass_a_timeout():
    """swe-rex 1.3.0's RemoteDeployment.is_alive() takes no timeout; the fork calls is_alive(timeout=10)."""
    import asyncio
    import importlib
    import freshlog_hook
    importlib.reload(freshlog_hook)
    seen = {}

    class Runtime:
        async def is_alive(self, *, timeout=None):
            seen["timeout"] = timeout
            return "alive"

    class RemoteDeployment:          # the 1.3.0 signature
        runtime = Runtime()

        async def is_alive(self):
            return await self.runtime.is_alive()

    mods = {n: types.ModuleType(n) for n in ("swerex", "swerex.deployment", "swerex.deployment.remote")}
    mods["swerex.deployment.remote"].RemoteDeployment = RemoteDeployment
    old = {n: sys.modules.get(n) for n in mods}
    sys.modules.update(mods)
    try:
        try:
            asyncio.run(RemoteDeployment().is_alive(timeout=10))
            raise AssertionError("the unpatched call should fail like on CHTC")
        except TypeError:
            pass
        assert freshlog_hook.patch_swerex() is True
        assert asyncio.run(RemoteDeployment().is_alive(timeout=10)) == "alive" and seen["timeout"] == 10, seen
        assert freshlog_hook.patch_swerex() is False      # already accepts a timeout: left alone
    finally:
        for n, m in old.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m


def main():
    if not os.environ.get("FRESHLOG_V2"):
        sys.exit("set FRESHLOG_V2 to the repository's freshlog/poc/freshlog/v2.py")
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]
    bad = 0
    for n, f in tests:
        try:
            f()
            print("PASS", n)
        except AssertionError as e:
            bad += 1
            print("FAIL", n, e)
    print(f"{len(tests) - bad}/{len(tests)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
