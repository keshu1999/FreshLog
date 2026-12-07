"""Checks for code/oh_rebuild.py: a local git repo + a synthetic OpenHands run.

    python3 code/tests/test_oh_rebuild.py      (needs pyyaml for the detector's parser)
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import oh_adapter            # noqa: E402
import oh_rebuild            # noqa: E402
from test_oh_adapter import P, tc   # noqa: E402

oh_adapter._fstale()
from fstale.parse_openhands import parse   # noqa: E402


def view(lines, start=1):
    return f"Here's the result of running `cat -n` on {P}:\n" + "".join(f"{i:6d}\t{x}\n" for i, x in enumerate(lines, start))


def run(calls):
    msgs = [{"role": "user", "content": "fix"}]
    for c, o in calls:
        msgs += [{"role": "assistant", "content": "", "tool_calls": [c]}, {"role": "tool", "content": o, "tool_call_id": c["id"]}]
    d = tempfile.mkdtemp()
    json.dump(msgs, open(f"{d}/r.json", "w"))
    return parse(f"{d}/r.json")[0]


def repo(text):
    d = tempfile.mkdtemp()
    os.makedirs(f"{d}/pkg")
    open(f"{d}/pkg/mod.py", "w").write(text)
    for cmd in (["init", "-q"], ["add", "."], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", d] + cmd, check=True)
    sha = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return d, sha


OK = f"The file {P} has been edited. Here's the result of running `cat -n` on a snippet of {P}:\n"
FAIL = f"ERROR:\nNo replacement was performed, old_str `a = 1` did not appear verbatim in {P}."


def test_perfect_rebuild_of_a_stale_moment():
    d, sha = repo("a = 1\nb = 2\n")
    base = oh_rebuild.git_show(d, sha, "pkg/mod.py")
    evs = run([(tc(1, "str_replace_editor", command="view", path=P), view(["a = 1", "b = 2", ""])),
               (tc(2, "str_replace_editor", command="str_replace", path=P, old_str="a = 1", new_str="a = 2"), OK),
               (tc(3, "str_replace_editor", command="view", path=P, view_range=[2, 2]), view(["b = 2"], 2)),
               (tc(4, "str_replace_editor", command="str_replace", path=P, old_str="a = 1", new_str="a = 3"), FAIL)])
    r = oh_rebuild.rebuild(evs, "pkg/mod.py", 3, base)          # the moment is the failed edit at step 3
    assert r["perfect"] and r["target_views"] == 2 and r["edit_checks"] == 1, r
    assert r["state"] == {"file": "pkg/mod.py", "current": "a = 2\nb = 2\n", "old": ["a = 1\nb = 2\n"]}, r["state"]


def test_a_wrong_base_is_caught():
    d, sha = repo("a = 0\nb = 2\n")                              # not what the run saw
    evs = run([(tc(1, "str_replace_editor", command="view", path=P), view(["a = 1", "b = 2", ""])),
               (tc(2, "str_replace_editor", command="str_replace", path=P, old_str="a = 1", new_str="a = 2"), OK)])
    r = oh_rebuild.rebuild(evs, "pkg/mod.py", 2, oh_rebuild.git_show(d, sha, "pkg/mod.py"))
    assert not r["perfect"] and r["target_matched"] == 0 and r["edit_consistent"] == 0, r


def test_created_file_needs_no_repo_and_tabs_follow_the_switch():
    evs = run([(tc(1, "str_replace_editor", command="create", path=P, file_text="def f():\n\treturn 1\n"),
                f"File created successfully at: {P}"),
               (tc(2, "str_replace_editor", command="view", path=P), view(["def f():", "        return 1", ""]))])
    r = oh_rebuild.rebuild(evs, "pkg/mod.py", 2, None, expand=True)
    assert r["perfect"] and not r["base_exists"], r
    r = oh_rebuild.rebuild(evs, "pkg/mod.py", 2, None, expand=False)
    assert not r["perfect"], r                                   # the view shows spaces, so tabs were expanded


def test_a_clipped_view_line_is_not_compared():
    long = [f"x{i} = {i}" for i in range(1, 6)]
    clipped = view(long[:3]) + "     4\tx4 <response clipped><NOTE>To save on context only part of this file has been shown"
    evs = run([(tc(1, "str_replace_editor", command="view", path=P), clipped)])
    r = oh_rebuild.rebuild(evs, "pkg/mod.py", 1, "\n".join(long) + "\n")
    assert r["perfect"] and r["target_views"] == 1, r


def test_shell_write_is_not_perfect():
    evs = run([(tc(1, "str_replace_editor", command="view", path=P), view(["a = 1", ""])),
               (tc(2, "execute_bash", command=f"sed -i 's/a/b/' {P}"), ""),
               (tc(3, "str_replace_editor", command="view", path=P), view(["b = 1", ""]))])
    r = oh_rebuild.rebuild(evs, "pkg/mod.py", 3, "a = 1\n")
    assert r["shell_write"] and not r["perfect"], r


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
