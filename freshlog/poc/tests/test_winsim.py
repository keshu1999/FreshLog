"""Checks that poc/winsim.py behaves like SWE-agent 1.0.1's windowed tools (WINDOW=100, OVERLAP=2).

Expected values are derived from the real tool code (tools/defaults/lib/windowed_file.py, tools/edit_replace/bin/edit).
Runs under pytest, or without it:  python3 -m poc.tests.test_winsim
"""
import shutil

from poc.winsim import WindowSim, flake8_linter, replace_all_flag


def make(n, special=None):
    """A file of n lines, 'x = <i>' by default, with {1-based line: text} overrides; ends with a newline."""
    special = special or {}
    return "\n".join(special.get(i, f"x = {i}") for i in range(1, n + 1)) + "\n"


def line(sim, i):
    return sim.text.split("\n")[i - 1]


def test_edit_replaces_the_occurrence_inside_the_window_not_the_first_in_file():
    # The bug in the old simulator: anchors at lines 5 and 105, window shows 100-199.
    sim = WindowSim("f.py", make(200, {5: "ANCHOR", 105: "ANCHOR"}), first=100)
    assert sim.line_range() == (99, 198)
    obs, kind = sim.edit({"search": "ANCHOR", "replace": "CHANGED"})
    assert kind == "edited" and obs.startswith("Text replaced.")
    assert line(sim, 5) == "ANCHOR" and line(sim, 105) == "CHANGED"
    assert sim.first0 == 87          # goto(104): int(104 - 100/6) = 87


def test_two_occurrences_in_window_are_refused():
    text = make(200, {120: "dup", 130: "dup"})
    sim = WindowSim("f.py", text, first=100)
    obs, kind = sim.edit({"search": "dup", "replace": "one"})
    assert kind == "failed" and "Found more than one occurrence of 'dup'" in obs
    assert sim.text == text


def test_found_only_outside_window_lists_every_occurrence():
    sim = WindowSim("f.py", make(300, {i: "A" for i in range(1, 8)}), first=100)
    obs, kind = sim.edit({"search": "A", "replace": "B"})
    assert kind == "failed" and "not found in displayed lines.\n" in obs
    assert obs.count("- line ") == 7 and "- line 7" in obs      # the old simulator listed at most 5


def test_nowhere_in_file_is_not_found():
    text = make(50)
    sim = WindowSim("f.py", text, first=1)
    obs, kind = sim.edit({"search": "missing", "replace": "x"})
    assert kind == "not_found" and "(or anywhere in the file)" in obs and sim.text == text


def test_anchor_crossing_the_window_edge_is_not_in_the_window():
    text = make(300)
    sim = WindowSim("f.py", text, first=100)                     # shows lines 100-199
    obs, kind = sim.edit({"search": "x = 199\nx = 200", "replace": "y"})
    assert kind == "failed" and "- line 199" in obs and sim.text == text


def test_multiline_anchor_inside_window():
    sim = WindowSim("f.py", make(200), first=100)
    obs, kind = sim.edit({"search": "x = 120\nx = 121", "replace": "a\nb\nc"})
    assert kind == "edited"
    assert [line(sim, i) for i in (119, 120, 121, 122, 123)] == ["x = 119", "a", "b", "c", "x = 122"]
    assert sim.n_lines == 201


def test_replace_all_any_value_means_true_omitted_or_empty_means_false():
    assert replace_all_flag({}) is False
    assert replace_all_flag({"replace-all": ""}) is False
    for v in (False, True, None, "false", "False", 0):
        assert replace_all_flag({"replace-all": v}) is True, v
    text = make(200, {5: "X", 105: "X", 150: "X"})
    sim = WindowSim("f.py", text, first=100)
    obs, kind = sim.edit({"search": "X", "replace": "Y", "replace-all": False})   # JSON false -> "False" -> True
    assert kind == "edited" and obs.startswith("Replaced 3 occurrences.")
    assert all(line(sim, i) == "Y" for i in (5, 105, 150)) and sim.first0 == 0
    sim2 = WindowSim("f.py", text, first=100)
    obs2, kind2 = sim2.edit({"search": "X", "replace": "Y", "replace-all": ""})
    assert kind2 == "failed" and "more than one occurrence" in obs2              # two of them in the window


def test_same_search_and_replace():
    sim = WindowSim("f.py", make(10), first=1)
    obs, kind = sim.edit({"search": "x = 1", "replace": "x = 1"})
    assert kind == "failed" and obs.startswith("Your search and replace strings are the same")


def test_unknown_or_missing_arguments_are_unsupported():
    sim = WindowSim("f.py", make(10), first=1)
    assert sim.edit({"search": "a", "replace": "b", "replace_all": True})[1] == "unsupported"   # underscore: rejected
    assert sim.edit({"search": "a"})[1] == "unsupported"


def test_scroll_uses_overlap_and_clamps():
    sim = WindowSim("f.py", make(300), first=1)
    sim.scroll(True)
    assert sim.first0 == 98 and "(98 more lines above)" in sim.render() and "\n99:x = 99" in sim.render()
    sim.scroll(True)
    assert sim.first0 == 196
    sim.scroll(True)
    assert sim.first0 == 199                                     # max first line = 300 - 1 - 100
    sim2 = WindowSim("f.py", make(300), first=1)
    sim2.scroll(False)
    assert sim2.first0 == 0


def test_last_line_is_never_in_the_window_for_long_files():
    sim = WindowSim("f.py", make(200), first=1)
    obs, kind = sim.open(200)
    assert sim.line_range() == (99, 198) and "(1 more lines below)" in obs and "200:x = 200" not in obs


def test_goto_bounds_and_recorded_offset():
    sim = WindowSim("f.py", make(3000), first=1)
    obs, kind = sim.goto(2851)
    assert kind == "view" and sim.first == 2834                  # as in the recorded run
    obs, kind = sim.goto(3001)
    assert kind == "tool_error" and obs == "Error: <line> must be less than or equal to 3000" and sim.first == 2834


def test_open_without_line_moves_up_and_open_clamps():
    sim = WindowSim("f.py", make(300), first=100)                # first0 = 99
    sim.open()
    assert sim.first0 == 81                                      # goto(98): int(98 - 100/6) = 81
    obs, _ = sim.open(999)
    assert obs.startswith("Warning: <line_number> (999) is greater than the number of lines in the file (300)")
    obs, _ = sim.open(0)
    assert obs.startswith("Warning: <line_number> (0) is less than 1") and sim.first0 == 0


def test_non_numeric_line_numbers_give_the_real_usage_errors():
    sim = WindowSim("f.py", make(300), first=10)          # longer than the window, so first line 10 is kept
    obs, kind = sim.goto("abc")
    assert kind == "tool_error" and obs == "Usage: goto <line>\nError: <line> must be a number" and sim.first == 10
    obs, kind = sim.open("x")
    assert kind == "tool_error" and obs.endswith("Error: <line_number> must be a number")


def test_empty_search_with_replace_all_is_unsupported_and_returns_at_once():
    # The real tool would loop forever here; the simulator must stop instead (and must not hang).
    sim = WindowSim("f.py", make(50), first=1)
    text = sim.text
    assert sim.edit({"search": "", "replace": "x", "replace-all": False}) == (None, "unsupported")
    assert sim.text == text
    obs, kind = sim.edit({"search": "", "replace": "x"})          # without replace-all: real refuses (many matches)
    assert kind == "failed" and "more than one occurrence" in obs


def fake_flake8(text, key):
    """Stands in for flake8: an F821 for every line that mentions zzz (same output format as flake8)."""
    return "".join(f"{key}:{i}:1: F821 undefined name 'zzz'\n"
                   for i, ln in enumerate(text.split("\n"), 1) if "zzz" in ln)


def test_lint_undoes_an_edit_that_adds_an_error():
    text = make(200)
    sim = WindowSim("f.py", text, first=100, linter=fake_flake8)
    obs, kind = sim.edit({"search": "x = 120", "replace": "x = zzz"})
    assert kind == "failed" and obs.startswith("Your proposed edit has introduced new syntax error(s).")
    assert "- F821 undefined name 'zzz'" in obs and "120:x = zzz" in obs and "120:x = 120" in obs
    assert sim.text == text and sim.first0 == 99                 # text and window both restored


def test_lint_ignores_old_errors_away_from_the_edit_even_when_lines_shift():
    sim = WindowSim("f.py", make(200, {10: "zzz = 1", 180: "zzz = 2"}), first=100, linter=fake_flake8)
    obs, kind = sim.edit({"search": "x = 120", "replace": "a = 1\nb = 2"})    # adds a line: zzz on 180 moves to 181
    assert kind == "edited" and line(sim, 181) == "zzz = 2"


def test_lint_off_by_one_is_kept_an_old_error_on_the_line_just_above_blocks_the_edit():
    # Real quirk: the window start passed to the filter is 0-based (119 for line 120), flake8 lines are 1-based, so
    # an old error on line 119 counts as "inside the edit" and is reported as new. One line further up, it is ignored.
    sim = WindowSim("f.py", make(200, {119: "zzz = 1"}), first=100, linter=fake_flake8)
    assert sim.edit({"search": "x = 120", "replace": "y = 1"})[1] == "failed"
    sim2 = WindowSim("f.py", make(200, {118: "zzz = 1"}), first=100, linter=fake_flake8)
    assert sim2.edit({"search": "x = 120", "replace": "y = 1"})[1] == "edited"


def test_lint_with_replace_all_reports_every_error_left_in_the_file():
    sim = WindowSim("f.py", make(200, {5: "zzz = 1", 150: "Q", 160: "Q"}), first=100, linter=fake_flake8)
    obs, kind = sim.edit({"search": "Q", "replace": "R", "replace-all": True})
    assert kind == "failed" and "zzz" in obs and line(sim, 150) == "Q"


def test_flake8_linter_fails_loudly_without_flake8():
    if shutil.which("flake8") is None:
        try:
            flake8_linter()
        except RuntimeError as e:
            assert "flake8" in str(e)
        else:
            raise AssertionError("expected RuntimeError when flake8 is missing")


def test_short_file_shows_everything():
    sim = WindowSim("f.py", make(10), first=5)
    assert sim.first0 == 0 and sim.line_range() == (0, 9)
    out = sim.render()
    assert "more lines" not in out and out.startswith("[File: /testbed/f.py (10 lines total)]")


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
