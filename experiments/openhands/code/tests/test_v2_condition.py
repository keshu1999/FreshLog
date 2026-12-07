"""Checks for the V2 condition (Amendment 2) in code/oh_conditions.py.

From experiments/openhands/ (the detector and v2_as_run.py are found in ../../freshlog):
    python3 code/tests/test_v2_condition.py

Three made-up moments, one per verdict (already_applied, clean_merge, conflict), each quoting the base version, plus
one quoting a later version. In each: the V2 request equals B0 except the last message's content, the content starts
with B0's own text up to and including "ERROR:\\n" (option a: "OBSERVATION:\\nERROR:\\n" on SWE-Gym) and keeps any
text after the editor's message, file lines are in cat -n form, and no "step -1" is left in v2's sentences. Without
v2=True, build() returns exactly the seven frozen conditions and the frozen meta. B1 with b1_wrapper=True (Amendment 3)
gets B0's text before "ERROR:\\n"; without it, B1 is the frozen one.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
sys.path.insert(0, CODE)
for _c in (os.environ.get("FRESHLOG_MEASUREMENT", ""), os.path.join(CODE, "..", "..", "..", "freshlog")):
    if _c and os.path.isdir(os.path.join(_c, "fstale")):
        sys.path.insert(0, os.path.abspath(_c))
        break
import oh_conditions as OC                 # noqa: E402
from fstale.common import contains         # noqa: E402

F = "/workspace/proj/pkg/mod.py"
BASE = "def f():\n    x = 1\n    y = 2\n    z = 3\n    return x\ndef g():\n    a = 10\n    return a\n"
TOOLS = [{"type": "function", "function": {"name": "str_replace_editor", "parameters": {}}}]
FROZEN = ["A0", "A1", "A2", "A4", "B0", "B1", "B2"]


def sre(i, **args):
    return {"id": f"c{i}", "type": "function",
            "function": {"name": "str_replace_editor", "arguments": json.dumps({"command": "str_replace", "path": F, **args})}}


def moment(edits, stale_old, stale_new, wrapper="ERROR:\n", after=""):
    """edits: earlier successful (old, new) edits of F, steps 0..k-1; then the stale call at step k.
    -> (raw_msgs, step, rb)"""
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "fix it"}]
    texts, steps, cur = [BASE], [-1], BASE
    for i, (o, n) in enumerate(edits):
        assert cur.count(o) == 1
        cur = cur.replace(o, n)
        texts.append(cur)
        steps.append(i)
        msgs += [{"role": "assistant", "content": "", "tool_calls": [sre(i, old_str=o, new_str=n)]},
                 {"role": "tool", "tool_call_id": f"c{i}", "name": "str_replace_editor", "content": f"The file {F} has been edited."}]
    k = len(edits)
    msgs += [{"role": "assistant", "content": "edit", "tool_calls": [sre(k, old_str=stale_old, new_str=stale_new)]},
             {"role": "tool", "tool_call_id": f"c{k}", "name": "str_replace_editor",
              "content": f"{wrapper}No replacement was performed, old_str `{stale_old}` did not appear verbatim in {F}.{after}"}]
    rb = {"versions": texts, "version_steps": steps, "seen": []}
    return msgs, k, rb


def check_v2(msgs, step, rb, verdict, base=True, wrapper="ERROR:\n", after=""):
    saved = OC.load_v2()._window
    conds, meta = OC.build(msgs, step, F, rb, TOOLS, contains, v2=True)
    assert meta["v2"]["b0_wrapper"] == wrapper and meta["v2"]["b0_editor_message"]
    assert meta["v2"]["b0_text_after_message"] == after
    assert OC.load_v2()._window is saved, "_window not restored"
    assert meta["v2"]["verdict"] == verdict, meta["v2"]
    assert "V2" in conds and sorted(conds) == sorted(FROZEN + ["V2"])
    b0, v2 = conds["B0"], conds["V2"]
    assert {k: x for k, x in b0.items() if k != "messages"} == {k: x for k, x in v2.items() if k != "messages"}
    assert b0["messages"][:-1] == v2["messages"][:-1]
    assert {k: x for k, x in b0["messages"][-1].items() if k != "content"} == \
        {k: x for k, x in v2["messages"][-1].items() if k != "content"}
    content = v2["messages"][-1]["content"]
    assert content.startswith(wrapper) and b0["messages"][-1]["content"].startswith(wrapper)
    assert content.endswith(after)
    head, _, lines = content[len(wrapper):len(content) - len(after)].partition("\n")
    shown = [x for x in lines.split("\n") if x and not x.startswith("To make it")]
    assert shown and all(re.match(r"^ {0,5}\d{1,6}\t", x) for x in shown), shown
    assert not any(re.match(r"^\d+:", x) for x in shown)
    assert "step -1" not in head
    if base:
        assert verdict == "already_applied" or "the base version" in head, head
    # B1's quoted version and later steps equal v2's (spec check 4)
    assert (meta["v2"]["source_step"], meta["v2"]["changed_steps"]) == \
        (meta["v2"]["b1_source_step"], meta["v2"]["b1_changed_steps"])
    # without v2: the frozen seven, and the same requests and meta as before
    c0, m0 = OC.build(msgs, step, F, rb, TOOLS, contains)
    assert sorted(c0) == FROZEN and "v2" not in m0
    assert c0 == {k: x for k, x in conds.items() if k != "V2"}
    assert m0 == {k: x for k, x in meta.items() if k != "v2"}
    return content


def test_already_applied():
    msgs, k, rb = moment([("    y = 2\n", "    y = 5\n")], "    x = 1\n    y = 2", "    x = 1\n    y = 5")
    c = check_v2(msgs, k, rb, "already_applied")
    assert c.startswith("ERROR:\nNo change made:"), c
    assert "Your edit at step 0 made it" in c
    print("   already_applied:", c.split("\n")[1][:90])


def test_clean_merge():
    msgs, k, rb = moment([("    a = 10\n", "    a = 11\n")],
                         "    z = 3\n    return x\ndef g():\n    a = 10", "    z = 4\n    return x\ndef g():\n    a = 10")
    c = check_v2(msgs, k, rb, "clean_merge")
    assert "Proposed result" in c and "are from the base version and changed at step 0" in c, c
    assert "     4\t    z = 4" in c
    print("   clean_merge:", c.split("\n")[1][:90])


def test_conflict():
    msgs, k, rb = moment([("    y = 2\n", "    y = 7\n")], "    y = 2", "    y = 9")
    c = check_v2(msgs, k, rb, "conflict")
    assert "are from the base version. They changed at step 0" in c and "     3\t    y = 7" in c, c
    print("   conflict:", c.split("\n")[1][:90])


def test_quote_from_a_later_version():
    msgs, k, rb = moment([("    y = 2\n", "    y = 7\n"), ("    y = 7\n", "    y = 8\n")], "    y = 7", "    y = 9")
    c = check_v2(msgs, k, rb, "conflict", base=False)
    assert "are from the version at step 0. They changed at step 1" in c, c


def test_swegym_wrapper_kept():
    w = "OBSERVATION:\nERROR:\n"
    msgs, k, rb = moment([("    y = 2\n", "    y = 5\n")], "    x = 1\n    y = 2", "    x = 1\n    y = 5", wrapper=w)
    c = check_v2(msgs, k, rb, "already_applied", wrapper=w)
    assert c.startswith("OBSERVATION:\nERROR:\nNo change made:"), c


def test_text_after_the_message_kept():
    w, after = "OBSERVATION:\nERROR:\n", "\n[Command finished with exit code 1]"
    msgs, k, rb = moment([("    y = 2\n", "    y = 7\n")], "    y = 2", "    y = 9", wrapper=w, after=after)
    c = check_v2(msgs, k, rb, "conflict", wrapper=w, after=after)
    assert c.endswith("    y = 7\n     4\t    z = 3\n     5\t    return x" + after), c


def test_b1_amendment_3():
    for w in ("ERROR:\n", "OBSERVATION:\nERROR:\n"):
        msgs, k, rb = moment([("    y = 2\n", "    y = 7\n")], "    y = 2", "    y = 9", wrapper=w)
        frozen, _ = OC.build(msgs, k, F, rb, TOOLS, contains)
        fixed, m = OC.build(msgs, k, F, rb, TOOLS, contains, b1_wrapper=True)
        fb1, xb1 = frozen["B1"]["messages"][-1]["content"], fixed["B1"]["messages"][-1]["content"]
        assert fb1.startswith("ERROR:\nNo replacement was performed (file not modified). FreshLog:")
        assert xb1 == w[:-len("ERROR:\n")] + fb1 and xb1.startswith(w)
        assert {c: r for c, r in fixed.items() if c != "B1"} == {c: r for c, r in frozen.items() if c != "B1"}
        assert fixed["B1"]["messages"][:-1] == frozen["B1"]["messages"][:-1]
        if w == "ERROR:\n":
            assert fixed == frozen


def test_no_v2_when_not_stale():
    msgs, k, rb = moment([("    a = 10\n", "    a = 11\n")], "    y = 2", "    y = 9")   # old_str still current
    conds, meta = OC.build(msgs, k, F, rb, TOOLS, contains, v2=True)
    assert "V2" not in conds and meta["v2"]["verdict"] == "run" and not meta["v2"]["built"]


def test_base_words_note():
    r = ("Not applied. The lines you quoted are from the version at step -1. They changed at step 2 (your edits) and "
         "now read (line 3):\n     3\tx" + OC.NOTE_OLD)
    out = OC._base_words(r)
    assert out.endswith(OC.NOTE_NEW) and "step -1" not in out and "from the base version. They" in out


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:   # noqa: BLE001
                fails += 1
                print("FAIL", name, repr(e)[:400])
    sys.exit(1 if fails else 0)
