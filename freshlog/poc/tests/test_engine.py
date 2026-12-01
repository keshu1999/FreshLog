"""Engine checks on a temp git repo: every way a file can change is detected; a no-op is not."""
import os
import subprocess

import pytest

from poc.freshlog import FreshLog


def sh(cmd, cwd):
    subprocess.run(cmd, cwd=cwd, shell=True, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    d = str(tmp_path)
    sh("git init -q && git config user.email t@t && git config user.name t", d)
    with open(os.path.join(d, "mod.py"), "w") as fh:
        fh.write("a = 1\nb = 2\n")
    sh("git add mod.py && git commit -qm init", d)
    return d


def test_all_change_paths(repo):
    fl = FreshLog(repo)
    v0 = fl.agent_observed("mod.py", 0)
    fl.after_step(0, "edit_tool")
    assert fl.dashboard() == []

    # 1: a Python write (what an edit tool or a script does)
    with open(os.path.join(repo, "mod.py"), "w") as fh:
        fh.write("a = 1\nb = 3\n")
    assert fl.after_step(1, "edit_tool") == ["mod.py"]
    # 2: sed -i
    sh("sed -i.bak 's/a = 1/a = 9/' mod.py && rm mod.py.bak", repo)
    assert fl.after_step(2, "shell") == ["mod.py"]
    # 3: git restore back to the committed version
    sh("git restore mod.py", repo)
    assert fl.after_step(3, "shell") == ["mod.py"]
    # 4: no-op rewrite and touch: same content, nothing recorded
    with open(os.path.join(repo, "mod.py"), "w") as fh:
        fh.write("a = 1\nb = 2\n")
    sh("touch mod.py", repo)
    assert fl.after_step(4, "shell") == []

    assert [v["step"] for v in fl.history("mod.py")] == [0, 1, 2, 3]
    assert [v["source"] for v in fl.history("mod.py")] == ["initial", "edit_tool", "shell", "shell"]
    # content went back to the original, so the step-0 observation is current again (hash-based)
    assert not fl.is_stale_obs(v0)
    assert fl.dashboard() == []


def test_stale_labels_and_tools(repo):
    fl = FreshLog(repo)
    v0 = fl.agent_observed("mod.py", 0)
    sh("sed -i.bak 's/b = 2/b = 5/' mod.py && rm mod.py.bak", repo)
    fl.after_step(1, "shell")
    assert fl.is_stale_obs(v0)
    assert fl.recall(v0).startswith("[STALE: mod.py changed at step 1 (by a shell command) since step 0]")
    assert fl.dashboard() == ['⚠ mod.py changed at step 1 (by a shell command) since step 0, after you last '
                              'read it. Use latest("mod.py").']
    assert "2:b = 5" in fl.latest_text("mod.py")
    fl.agent_observed("mod.py", 2)     # the agent looks again: nothing to warn about
    assert fl.dashboard() == []
    events = [e["op"] for e in fl.log]
    assert events == ["observe", "observe", "mutate", "observe"]
