"""Gate 1: synthetic trajectories with known answers. Every case must pass before real runs.

Each case is a tiny hand-written trajectory that exercises one behavior the study counts.
The fixtures are also written to tests/synthetic/ so they can be read by a human.
"""
import json
import os

from .common import make_visibility
from .detect import detect
from .parse_openhands import parse as parse_oh
from .parse_sweagent import parse as parse_sa

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(HERE, "tests", "synthetic")
F = "/testbed/pkg/mod.py"
MASK10 = {"agent": {"history_processors": [{"type": "last_n_observations", "n": 10}]}}


def win(lines, start=1, path=F, total=None):
    body = "\n".join(f"{start + i}:{l}" for i, l in enumerate(lines))
    return f"[File: {path} ({total or start + len(lines) - 1} lines total)]\n{body}"


def ok_edit(lines, start=1):
    return "Text replaced. Please review the changes and make sure they are correct:\n\n" + win(lines, start)


def not_found(text):
    return (f"Your edit was not applied (file not modified): Text {text!r} not found in displayed lines "
            f"(or anywhere in the file).\nPlease modify your search string.")


def q(s):  # shell-quote like SWE-agent does
    return "'" + s.replace("'", "'\"'\"'") + "'"


def step(action, obs, open_file=F):
    return {"action": action, "observation": obs, "state": {"open_file": open_file, "working_dir": "/testbed"}}


def filler(n):
    return [step("ls", "pkg\nsetup.py") for _ in range(n)]


CASES = {
    "s1_reapply_own_edit": dict(
        doc="view -> edit A->B -> edit A again: text gone because of the agent's own edit (S1)",
        steps=[step('open "pkg/mod.py"', win(["x = 1", "y = 2"])),
               step(f"edit {q('x = 1')} {q('x = 99')}", ok_edit(["x = 99", "y = 2"])),
               step(f"edit {q('x = 1')} {q('x = 77')}", not_found("x = 1"))],
        expect={"S1": 1, "stale_total": 1, "never_seen": 0}),
    "s2_masked_view": dict(
        doc="view shows 'b = 2'; an edit that does not quote it changes it; 12 steps later (view masked, "
            "no copy left in the prompt) agent edits 'b = 2' (S2)",
        config=MASK10,
        steps=[step('open "pkg/mod.py"', win(["a = 1", "b = 2"])),
               step(f"edit {q('b =')} {q('b = 3 +')}", ok_edit(["a = 1", "b = 3 + 2"]))]
              + filler(11)
              + [step(f"edit {q('b = 2')} {q('b = 4')}", not_found("b = 2"))],
        expect={"S2": 1, "S1": 0, "stale_total": 1}),
    "s1_masked_view_but_quoted_in_command": dict(
        doc="as above, but the edit that changed it quoted 'b = 2' in its search text: commands are never "
            "masked, so a copy is still in the prompt (S1, not S2)",
        config=MASK10,
        steps=[step('open "pkg/mod.py"', win(["a = 1", "b = 2"])),
               step(f"edit {q('a = 1' + chr(10) + 'b = 2')} {q('a = 1' + chr(10) + 'b = 3')}", ok_edit(["a = 1", "b = 3"]))]
              + filler(11)
              + [step(f"edit {q('b = 2')} {q('b = 4')}", not_found("b = 2"))],
        expect={"S2": 0, "S1": 1, "stale_total": 1}),
    "s2_not_flagged_without_masking": dict(
        doc="same as above but full history: the same event is S1, not S2",
        steps=[step('open "pkg/mod.py"', win(["a = 1", "b = 2"])),
               step(f"edit {q('a = 1' + chr(10) + 'b = 2')} {q('a = 1' + chr(10) + 'b = 3')}", ok_edit(["a = 1", "b = 3"]))]
              + filler(11)
              + [step(f"edit {q('b = 2')} {q('b = 4')}", not_found("b = 2"))],
        expect={"S1": 1, "S2": 0}),
    "s3_shell_write": dict(
        doc="view 'foo = 1'; sed -i renames it; agent edits from memory (S3, change_source=shell)",
        steps=[step('open "pkg/mod.py"', win(["foo = 1"])),
               step("sed -i 's/foo/bar/' pkg/mod.py", ""),
               step(f"edit {q('foo = 1')} {q('foo = 2')}", not_found("foo = 1"))],
        expect={"S3": 1, "changes_shell": 1}),
    "line_shift_insert": dict(
        doc="view lines 1-5; insert at line 2 grows the file (output shows lines 1-3 only); insert at line 4 uses stale numbering",
        steps=[step('open "pkg/mod.py"', win(["l1", "l2", "l3", "l4", "l5"])),
               step(f"insert {q('new')} 2", win(["l1", "l2", "new"], total=6)),
               step(f"insert {q('more')} 4", win(["more"], 5, total=7))],
        expect={"line_shift": 1}),
    "no_line_shift_when_change_is_below": dict(
        doc="same-length edit far below line 3, then insert at line 3: numbering is still valid (not flagged)",
        steps=[step('open "pkg/mod.py"', win(["l1", "l2", "l3"] + [f"x{i}" for i in range(4, 101)])),
               step(f"edit {q('x90')} {q('y90')}", ok_edit([f"x{i}" for i in range(80, 90)] + ["y90"], 80)
                    .replace("(90 lines total)", "(100 lines total)")),
               step(f"insert {q('print(1)')} 3", win(["l1", "l2", "print(1)"], total=101))],
        expect={"line_shift": 0, "stale_total": 0}),
    "silent_duplicate": dict(
        doc="the same insertion edit applied twice succeeds and duplicates code (silent)",
        steps=[step('open "pkg/mod.py"', win(["def f():", "    return 1"])),
               step(f"edit {q('    return 1')} {q('    log_call_here()' + chr(10) + '    return 1')}",
                    ok_edit(["def f():", "    log_call_here()", "    return 1"])),
               step(f"edit {q('    return 1')} {q('    log_call_here()' + chr(10) + '    return 1')}",
                    ok_edit(["def f():", "    log_call_here()", "    log_call_here()", "    return 1"]))],
        expect={"silent_duplicates": 1, "stale_total": 1}),
    "reread_visible_and_masked": dict(
        doc="re-open unchanged file right away (R_visible) and again 12 steps later under masking (R_masked)",
        config=MASK10,
        steps=[step('open "pkg/mod.py"', win(["a", "b", "c"])),
               step('open "pkg/mod.py"', win(["a", "b", "c"]))]
              + filler(11)
              + [step('open "pkg/mod.py"', win(["a", "b", "c"]))],
        expect={"R_visible": 1, "R_masked": 1}),
    "reread_after_change_is_not_wasted": dict(
        doc="re-open after an edit is a legitimate refresh, not a wasted re-read",
        steps=[step('open "pkg/mod.py"', win(["a = 1"])),
               step(f"edit {q('a = 1')} {q('a = 2')}", "Text replaced."),
               step('open "pkg/mod.py"', win(["a = 2"]))],
        expect={"R_visible": 0, "R_masked": 0, "stale_total": 0}),
    "history_commands": dict(
        doc="git stash / git show HEAD:file / git diff are history-recovery commands (H)",
        steps=[step("git diff", ""), step("git show HEAD:pkg/mod.py", "x = 1"), step("git stash", "Saved")],
        expect={"H": 3}),
    "noop_and_never_seen": dict(
        doc="search==replace is a no-op; editing text never shown is a hallucination, NOT staleness",
        steps=[step('open "pkg/mod.py"', win(["a = 1"])),
               step(f"edit {q('a = 1')} {q('a = 1')}", "Your search and replace strings are the same. No changes were made."),
               step(f"edit {q('zzz = 9')} {q('zzz = 8')}", not_found("zzz = 9"))],
        expect={"stale_total": 0, "never_seen": 1}),
    "not_in_window_is_not_stale": dict(
        doc="text outside the displayed window ('However, we found ...') is navigation, not staleness",
        steps=[step('open "pkg/mod.py"', win(["a = 1", "b = 2"])),
               step(f"edit {q('a = 1')} {q('a = 2')}", ok_edit(["a = 2", "b = 2"])),
               step(f"edit {q('b = 2')} {q('b = 3')}",
                    "Your edit was not applied (file not modified): Text 'b = 2' not found in displayed lines.\n\n"
                    "However, we found the following occurrences of your search string in the file:\n\n- line 2\n")],
        expect={"stale_total": 0, "edit_not_in_window": 1}),
    "clean": dict(
        doc="read, single successful edit, submit: nothing to report",
        steps=[step('open "pkg/mod.py"', win(["a = 1"])),
               step(f"edit {q('a = 1')} {q('a = 2')}", ok_edit(["a = 2"])),
               step("submit", "diff --git a/pkg/mod.py b/pkg/mod.py")],
        expect={"stale_total": 0, "never_seen": 0, "R_visible": 0, "H": 0, "unclassified": 0}),
    "str_replace_editor_format": dict(
        doc="SWE-agent 1.x str_replace_editor: re-applying an applied str_replace (S1)",
        steps=[step(f"str_replace_editor view {F}",
                    f"Here's the result of running `cat -n` on {F}:\n     1\tx = 1\n     2\ty = 2\n"),
               step(f"str_replace_editor str_replace {F} --old_str {q('x = 1')} --new_str {q('x = 99')}",
                    f"The file {F} has been edited. Here's the result of running `cat -n` on a snippet of {F}:\n     1\tx = 99\n"),
               step(f"str_replace_editor str_replace {F} --old_str {q('x = 1')} --new_str {q('x = 77')}",
                    f"No replacement was performed, old_str `x = 1` did not appear verbatim in {F}.")],
        expect={"S1": 1}),
}


def _oh_case():
    W = "/workspace/pkg__pkg__1.0/pkg/mod.py"

    def call(i, args):
        return {"role": "assistant", "content": [], "tool_calls": [
            {"id": f"c{i}", "type": "function",
             "function": {"name": "str_replace_editor", "arguments": json.dumps(args)}}]}

    def res(i, text):
        return {"role": "tool", "tool_call_id": f"c{i}", "name": "str_replace_editor",
                "content": [{"type": "text", "text": text}]}
    return [
        {"role": "system", "content": "sys"}, {"role": "user", "content": "task"},
        call(0, {"command": "view", "path": W}),
        res(0, f"Here's the result of running `cat -n` on {W}:\n     1\tx = 1\n"),
        call(1, {"command": "str_replace", "path": W, "old_str": "x = 1", "new_str": "x = 99"}),
        res(1, f"The file {W} has been edited. Here's the result of running `cat -n` on a snippet of {W}:\n     1\tx = 99\n"),
        call(2, {"command": "str_replace", "path": W, "old_str": "x = 1", "new_str": "x = 77"}),
        res(2, f"ERROR:\nNo replacement was performed, old_str `x = 1` did not appear verbatim in {W}."),
    ]


def _oh_reused_ids():
    """The same run as _oh_case, but every call has the id "dup" (as in SWE-Gym). Each call must get its own reply:
    with replies keyed by id, the step-1 edit got step 2's error and the S1 at step 2 was lost."""
    msgs = _oh_case()
    for m in msgs:
        for tc in m.get("tool_calls") or []:
            tc["id"] = "dup"
        if m.get("role") == "tool":
            m["tool_call_id"] = "dup"
    bad = {"role": "assistant", "content": [], "tool_calls": [
        {"id": "dup", "type": "function", "function": {"name": "str_replace_editor", "arguments": "{not json"}}]}
    return msgs + [bad, {"role": "tool", "tool_call_id": "dup", "content": "ERROR: bad arguments"}]


def _visibility_checks():
    errs = []
    ov, av, _ = make_visibility({"type": "last_n_observations", "n": 10})
    if not (ov(5, 15) and not ov(4, 15) and av(0, 100)):
        errs.append("masking visibility rule")
    ov, av, _ = make_visibility({"type": "summarize_every_n_turns", "n": 21, "keep_last_m_turns": 10})
    if not (ov(0, 30) and not ov(0, 31) and ov(21, 31) and not av(0, 31)):
        errs.append("summary visibility rule")
    return errs


def _checksum_check():
    """checksums.check on a made-up data/raw: two listed files match, then one is changed, and a third is missing."""
    import tempfile
    from .checksums import check, sha256
    with tempfile.TemporaryDirectory() as d:
        raw = os.path.join(d, "raw")
        os.makedirs(os.path.join(raw, "ds"))
        for name, text in (("a.json", "{}"), ("b.json", "[]")):
            with open(os.path.join(raw, "ds", name), "w") as fh:
                fh.write(text)
        sums = os.path.join(d, "sums.txt")
        with open(sums, "w") as fh:
            for name in ("a.json", "b.json"):
                fh.write(f"{sha256(os.path.join(raw, 'ds', name))}  ds/{name}\n")
            fh.write(f"{'0' * 64}  ds/c.json\n")
        first = check(["ds"], raw, sums)["ds"]
        with open(os.path.join(raw, "ds", "b.json"), "w") as fh:
            fh.write("[1]")
        second = check(["ds"], raw, sums)["ds"]
    return first == (2, ["ds/c.json"], []) and second == (1, ["ds/c.json"], ["ds/b.json"])


def main():
    os.makedirs(FIX, exist_ok=True)
    failed = 0
    for name, case in CASES.items():
        path = os.path.join(FIX, name + ".traj")
        traj = {"trajectory": case["steps"], "info": {}}
        if case.get("config"):
            traj["replay_config"] = json.dumps(case["config"])
        with open(path, "w") as fh:
            json.dump(traj, fh, indent=1)
        events, meta = parse_sa(path)
        got = detect(events, meta, name, "selftest")["summary"]
        bad = {k: (v, got.get(k)) for k, v in case["expect"].items() if got.get(k) != v}
        failed += bool(bad)
        print(f"  {'PASS' if not bad else 'FAIL'}  {name:36s} {case['doc']}")
        for k, (want, have) in bad.items():
            print(f"        {k}: expected {want}, got {have}")
    path = os.path.join(FIX, "openhands_format.json")
    with open(path, "w") as fh:
        json.dump(_oh_case(), fh, indent=1)
    events, meta = parse_oh(path)
    got = detect(events, meta, "oh", "selftest")["summary"]
    ok = got["S1"] == 1
    failed += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {'openhands_format':36s} OpenHands tool-call format: re-applied str_replace (S1)")
    path = os.path.join(FIX, "openhands_reused_ids.json")
    with open(path, "w") as fh:
        json.dump(_oh_reused_ids(), fh, indent=1)
    events, meta = parse_oh(path)
    got = detect(events, meta, "oh_dup", "selftest")["summary"]
    status = [e["edit"]["status"] for e in events if e["edit"]]
    ok = got["S1"] == 1 and status == ["ok", "not_found"] and events[-1]["parse_error"].startswith("bad arguments json")
    failed += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {'openhands_reused_ids':36s} OpenHands run reusing one tool_call_id: each call "
          f"gets its own reply; bad JSON keeps its error")
    for e in _visibility_checks():
        failed += 1
        print(f"  FAIL  {e}")
    if not _visibility_checks():
        print(f"  PASS  {'visibility_rules':36s} masking/summary visibility match the SWE-agent source")
    ok = _checksum_check()
    failed += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {'download_checksums':36s} the download check flags a changed and a missing file")
    print(f"\n{'ALL PASSED' if not failed else f'{failed} FAILED'} ({len(CASES) + 4} checks)")
    return failed
