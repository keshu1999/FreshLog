"""Simulator of SWE-agent 1.0.1's windowed file tools (open, goto, scroll_up/down, edit) on one file.

It mirrors the real tool code line by line. The source is identical in SWE-agent v1.0.1 and the JetBrains fork that
recorded the Complexity Trap runs (checked 2026-11-15):
  tools/defaults/lib/windowed_file.py   (WindowedFile: first_line clamp, line_range, goto, scroll, replace_in_window)
  tools/defaults/bin/{open,goto,scroll_up,scroll_down}
  tools/edit_replace/bin/edit           (edit <search> <replace> [<replace-all>])
  config default_no_demo_N=1_M=10.yaml  (registry: WINDOW=100, OVERLAP=2)

Real behaviours reproduced here (several differ from the older FileSim in rollout.py):
  * Line numbers are 0-based inside, 1-based on screen. first_line is clamped to [0, n_lines - 1 - WINDOW], so with
    more than WINDOW lines the last line of the file is never inside the window (a quirk of the real tool).
  * edit without replace-all: if the search text occurs MORE THAN ONCE in the displayed window, the edit is refused;
    otherwise only the occurrence INSIDE the window is replaced (the old simulator replaced the first occurrence in
    the whole file). If it is not in the window but elsewhere, every occurrence's line is listed.
  * replace-all: the argument is named "replace-all". SWE-agent renders any value it is given as text and the tool
    parses it with argparse type=bool, so ANY value (even JSON false, rendered "False") means True. Only an omitted
    key or an empty string means False. This explains the "Replaced N occurrences" seen in recorded runs.
  * After an edit, the window jumps so the first replaced line sits WINDOW/6 lines below the top (goto "top" mode).
  * goto past the end prints an error and does not move. open clamps the line to [1, n]. open without a line number
    moves to (first_line - 1 - WINDOW/6), i.e. about 18 lines up, because the tool treats the 0-based first_line as a
    1-based line.
  * scroll moves by WINDOW - OVERLAP lines.

Lint check: the real edit runs flake8 before and after and UNDOES an edit that introduces new errors, printing a lint
message. This is simulated when a linter is passed (WindowSim(..., linter=flake8_linter())), using SWE-agent's own
filtering code (see the flake8 block below). Without a linter, "edited" means "applied unless flake8 rejected it". Arguments the real parser rejects (unknown keys) are returned as
kind "unsupported" so the caller can stop and censor the rollout instead of guessing SWE-agent's format-error reply.
An EMPTY search string with replace-all is also "unsupported": the real tool loops forever on it (and grows memory)
until the agent's command timeout, which cannot be simulated.
"""
WINDOW = 100
OVERLAP = 2
OFFSET_MULTIPLIER = 1 / 6

# Message texts as the model saw them in recorded runs (tool output plus the line breaks around it).
REPLACED = ("Text replaced. Please review the changes and make sure they are correct:\n\n"
            "1. The edited file is correctly indented\n2. The edited file does not contain duplicate lines\n"
            "3. The edit does not break existing functionality\n\nEdit the file again if necessary.\n")
REPLACED_ALL = ("Replaced {n} occurrences. Please review the changes and make sure they are correct:\n\n"
                "1. The edited file is correctly indented\n2. The edited file does not contain duplicate lines\n"
                "3. The edit does not break existing functionality\n\nEdit the file again if necessary.\n")
NOT_FOUND = ("Your edit was not applied (file not modified): Text {s!r} not found in displayed lines (or anywhere in "
             "the file).\nPlease modify your search string. Did you forget to properly handle whitespace/indentation?\n"
             "You can also call `open` again to re-display the file with the correct context.\n\n\n")
ELSEWHERE = ("Your edit was not applied (file not modified): Text {s!r} not found in displayed lines.\n\nHowever, we "
             "found the following occurrences of your search string in the file:\n\n{where}\n\nYou can use the `goto` "
             "command to navigate to these locations before running the edit command again.\n\n\n")
MULTIPLE = ("Your edit was not applied (file not modified): Found more than one occurrence of {s!r} in the currently "
            "displayed lines.\nPlease make your search string more specific (for example, by including more lines of "
            "context).\n\n\n")
SAME = "Your search and replace strings are the same. No changes were made. Please modify your search or replace strings.\n\n"
GOTO_PAST_END = "Error: <line> must be less than or equal to {n}"

EDIT_ARGS = {"search", "replace", "replace-all"}


def _find_all(a_str, sub):
    """Non-overlapping occurrences, exactly as windowed_file._find_all, but refusing an empty `sub`.

    The real function never advances for sub == "" (start += 0) and loops forever while `list()` grows without
    bound, so it would hang and eat memory. edit() never calls this with an empty string (see the guard there).
    """
    if not sub:
        raise ValueError("_find_all with an empty search string would never terminate")
    start = 0
    while True:
        start = a_str.find(sub, start)
        if start == -1:
            return
        yield start
        start += len(sub)


def replace_all_flag(args):
    """The value the real `edit` script receives for replace-all (see module docstring)."""
    if "replace-all" not in args:
        return False
    v = args["replace-all"]
    if isinstance(v, bool) or v is None:
        return True                      # rendered "True"/"False"/"None": all non-empty, so argparse gives True
    return str(v) != ""



# ---------------------------------------------------------------------------------------------------------------------
# flake8 lint check, as tools/edit_replace/bin/edit runs it before and after every edit (it UNDOES an edit that adds
# new errors). Flake8Error, _update_previous_errors and format_flake8_output are copied from SWE-agent v1.0.1
# tools/defaults/lib/flake8_utils.py:
#   MIT License. Copyright (c) 2024 John Yang, Carlos E. Jimenez, Alexander Wettig, Shunyu Yao, Karthik Narasimhan,
#   Ofir Press. Permission is hereby granted, free of charge, to any person obtaining a copy of this software ... (see
#   https://github.com/SWE-agent/SWE-agent/blob/v1.0.1/LICENSE for the full text, which applies to this block).
# The recorded runs installed flake8 unpinned inside each task container (tools/edit_replace/install.sh), so the
# version and the Python running it varied by task. We pin one flake8 (FLAKE8_PIN). F821/F822/F831/E11x behave the
# same across versions; E999 (syntax error) can differ between Python versions. This deviation must be reported.
# ---------------------------------------------------------------------------------------------------------------------
LINT_COMMAND = "flake8 --isolated --select=F821,F822,F831,E111,E112,E113,E999,E902 {file_path}"
FLAKE8_PIN = "flake8==7.1.1"
LINT = ("Your proposed edit has introduced new syntax error(s). Please read this error message carefully and then retry "
        "editing the file.\n\nERRORS:\n\n{errors}\n\nThis is how your edit would have looked if applied\n"
        "------------------------------------------------\n{window_applied}\n"
        "------------------------------------------------\n\nThis is the original code before your edit\n"
        "------------------------------------------------\n{window_original}\n"
        "------------------------------------------------\n\nYour changes have NOT been applied. Please fix your edit "
        "command and try again.\nDO NOT re-run the same failed edit command. Running it again will lead to the same "
        "error.\n\n\n")   # trailing newlines follow the other recorded messages (unverified for this one)


class Flake8Error:
    def __init__(self, filename, line_number, col_number, problem):
        self.filename, self.line_number, self.col_number, self.problem = filename, line_number, col_number, problem

    @classmethod
    def from_line(cls, line):
        try:
            prefix, _sep, problem = line.partition(": ")
            filename, line_number, col_number = prefix.split(":")
        except (ValueError, IndexError) as e:
            raise ValueError(f"Invalid flake8 error line: {line}") from e
        return cls(filename, int(line_number), int(col_number), problem)

    def __eq__(self, other):
        if not isinstance(other, Flake8Error):
            return NotImplemented
        return (self.filename == other.filename and self.line_number == other.line_number
                and self.col_number == other.col_number and self.problem == other.problem)


def _update_previous_errors(previous_errors, replacement_window, replacement_n_lines):
    updated = []
    lines_added = replacement_n_lines - (replacement_window[1] - replacement_window[0] + 1)
    for error in previous_errors:
        if error.line_number < replacement_window[0]:
            updated.append(error)
            continue
        if replacement_window[0] <= error.line_number <= replacement_window[1]:
            continue
        updated.append(Flake8Error(error.filename, error.line_number + lines_added, error.col_number, error.problem))
    return updated


def format_flake8_output(input_string, show_line_numbers=False, *, previous_errors_string="",
                         replacement_window=None, replacement_n_lines=None):
    errors = [Flake8Error.from_line(line.strip()) for line in input_string.split("\n") if line.strip()]
    lines = []
    if previous_errors_string:
        assert replacement_window is not None
        assert replacement_n_lines is not None
        previous_errors = [Flake8Error.from_line(line.strip()) for line in previous_errors_string.split("\n")
                           if line.strip()]
        previous_errors = _update_previous_errors(previous_errors, replacement_window, replacement_n_lines)
        errors = [error for error in errors if error not in previous_errors]
        errors = [error for error in errors if error.line_number >= replacement_window[0]]
    for error in errors:
        if not show_line_numbers:
            lines.append(f"- {error.problem}")
        else:
            lines.append(f"- line {error.line_number} col {error.col_number}: {error.problem}")
    return "\n".join(lines)


def flake8_linter(command=LINT_COMMAND, timeout=60):
    """A linter for WindowSim: writes the text to a temp file named like the real one and runs flake8 on it.

    Fails loudly when flake8 is missing. The recorded runs HAD flake8 (lint rejections appear in the evidence), so a
    silent "no errors" would make the simulator less faithful, not more.
    """
    import os
    import shutil
    import subprocess
    import tempfile
    if shutil.which(command.split()[0]) is None:
        raise RuntimeError(f"{command.split()[0]} not found: install {FLAKE8_PIN} or run without the lint check")

    def lint(text, key):
        if not key.endswith(".py"):
            return ""                                  # the real flake8() returns "" for non-.py files
        name = os.path.basename(key)
        # A fresh folder per call is safe with parallel rollouts. The temp path in flake8's output is replaced by the
        # file's name, so the errors from before and after an edit name the same file, as they do in the real tool
        # (its filtering compares error lines including the file name).
        with tempfile.TemporaryDirectory(prefix="winsim_lint_") as d:
            path = os.path.join(d, name)
            with open(path, "w") as fh:
                fh.write(text)
            out = subprocess.run(command.format(file_path=path), shell=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=timeout)
        return out.stdout.decode().replace(path, name)
    return lint


class WindowSim:
    """One file in SWE-agent's windowed editor. `first` is the 1-based first line on screen, as in the recordings."""

    def __init__(self, key, text, first=1, window=WINDOW, overlap=OVERLAP, linter=None):
        """linter: None (no lint check) or a callable (text, key) -> flake8 output, e.g. flake8_linter()."""
        self.key, self.text, self.window, self.overlap, self.linter = key, text, window, overlap, linter
        self._first0 = 0
        self.first0 = first - 1

    # ---- WindowedFile internals
    @property
    def n_lines(self):
        return len(self.text.splitlines())

    @property
    def first0(self):
        return self._first0

    @first0.setter
    def first0(self, value):
        self._first0 = max(0, min(int(value), self.n_lines - 1 - self.window))

    @property
    def first(self):
        """1-based first line on screen (kept for callers of the old FileSim)."""
        return self.first0 + 1

    def line_range(self):
        return self.first0, min(self.first0 + self.window - 1, self.n_lines - 1)

    def window_text(self):
        start, end = self.line_range()
        return "\n".join(self.text.split("\n")[start:end + 1])

    def goto0(self, line0):
        self.first0 = line0 - self.window * OFFSET_MULTIPLIER

    def render(self, label=None):
        """print_window(): status line, lines above/below, numbered lines."""
        start, end = self.line_range()
        n = self.n_lines
        out = [f"[File: {label or '/testbed/' + self.key} ({n} lines total)]"]
        if start > 0:
            out.append(f"({start} more lines above)")
        out += [f"{i + start + 1}:{line}" for i, line in enumerate(self.text.split("\n")[start:end + 1])]
        if end < n - 1:
            out.append(f"({n - end - 1} more lines below)")
        return "\n".join(out)

    # ---- tools
    def open(self, line_number=None, label=None):
        warn = ""
        if line_number is not None:
            try:
                line = int(line_number)
            except (TypeError, ValueError):
                return 'Usage: open "<file>" [<line_number>]\nError: <line_number> must be a number', "tool_error"
            if line > self.n_lines:
                warn = (f"Warning: <line_number> ({line}) is greater than the number of lines in the file "
                        f"({self.n_lines})\nWarning: Setting <line_number> to {self.n_lines}\n")
                line = self.n_lines
            elif line < 1:
                warn = f"Warning: <line_number> ({line}) is less than 1\nWarning: Setting <line_number> to 1\n"
                line = 1
        else:
            line = self.first0          # the real tool passes the 0-based first_line as if it were 1-based
        self.goto0(line - 1)
        return warn + self.render(label), "view"

    def goto(self, line_number):
        try:
            line = int(line_number)
        except (TypeError, ValueError):
            return "Usage: goto <line>\nError: <line> must be a number", "tool_error"
        if line > self.n_lines:
            return GOTO_PAST_END.format(n=self.n_lines), "tool_error"
        self.goto0(line - 1)
        return self.render(), "view"

    def scroll(self, down):
        if down:
            self.first0 = self.first0 + self.window - self.overlap
        else:
            self.first0 = self.first0 - self.window + self.overlap
        return self.render(), "view"

    def _lint(self, text):
        return self.linter(text, self.key) if self.linter is not None else ""

    def _undo_with_lint(self, errors, before_text, before_first0):
        """The real tool shows the window with the edit, undoes it (text and window position) and shows it again."""
        with_edits = self.render()
        self.text = before_text
        self.first0 = before_first0
        return LINT.format(errors=errors, window_applied=with_edits, window_original=self.render()), "failed"

    def edit(self, args):
        """(observation, kind). kind: edited / failed / not_found (text nowhere in the file) / unsupported."""
        if set(args) - EDIT_ARGS or not {"search", "replace"} <= set(args):
            return None, "unsupported"
        s, r = str(args["search"]), str(args["replace"])
        if s == r:
            return SAME, "failed"
        before_text, before_first0 = self.text, self.first0
        pre_lint = self._lint(self.text)
        if not replace_all_flag(args):
            wt = self.window_text()
            if wt.count(s) > 1:
                return MULTIPLE.format(s=s), "failed"
            index = wt.find(s)
            if index != -1:
                start, end = self.line_range()
                replace_start0 = start + len(wt[:index].split("\n")) - 1
                new_wt = wt.replace(s, r)
                lines = self.text.split("\n")
                lines[start:end + 1] = new_wt.split("\n") if new_wt else []
                self.text = "\n".join(lines)
                self.goto0(replace_start0)
                if self.linter is not None:
                    # The real tool passes the 0-based first replaced line as the window start while flake8 counts
                    # from 1. That off-by-one is real behaviour and is kept on purpose.
                    new_errors = format_flake8_output(
                        self._lint(self.text), previous_errors_string=pre_lint,
                        replacement_window=(replace_start0, replace_start0 + len(s.split("\n")) - 1),
                        replacement_n_lines=len(r.split("\n")))
                    if new_errors:
                        return self._undo_with_lint(new_errors, before_text, before_first0)
                return REPLACED + self.render(), "edited"
        else:
            if s == "":
                # The real tool loops forever here (SWE-agent's _find_all never advances on an empty string) until
                # the agent's command timeout. A hang can't be simulated, so the rollout stops and is censored.
                return None, "unsupported"
            idx = list(_find_all(self.text, s))
            if idx:
                replace_start = len(self.text[:idx[0]].split("\n"))   # the real tool does not subtract 1 here
                self.text = self.text.replace(s, r)
                self.goto0(replace_start)
                if self.linter is not None:
                    new_errors = format_flake8_output(self._lint(self.text))   # replace-all: every error counts
                    if new_errors:
                        return self._undo_with_lint(new_errors, before_text, before_first0)
                return REPLACED_ALL.format(n=len(idx)) + self.render(), "edited"
        where = [len(self.text[:i].split("\n")) for i in _find_all(self.text, s)] if s else []
        if where:
            return ELSEWHERE.format(s=s, where="\n".join(f"- line {w}" for w in where)), "failed"
        return NOT_FOUND.format(s=s), "not_found"
