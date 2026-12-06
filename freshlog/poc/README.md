# FreshLog proof of concept

A minimal FreshLog engine and a decision-point test: at three recorded stale moments, rebuild the exact
request the agent sent, rebuild the real files, and ask the same model (Gemini 2.5 Flash) for its next
action with and without a FreshLog signal.

| piece | file | what it does |
|---|---|---|
| engine | `freshlog/engine.py` | append-only event log, latest-state map `(hash, snapshot, step)`, re-hash after every step, `latest / recall / history / revalidate`, dashboard |
| cases | `cases.yaml` | S1 `sympy-15875` step 10, S2 `xarray-7393` step 239, S3 `django-12304` step 94 |
| prompt | `prompt.py` | the request SWE-agent 1.0.1 sent at step t: saved history + the latest failed attempt as a re-query, tools rebuilt from the run's command docs |
| replay | `replay.py` | checks out the repo at the run's base commit, replays edits and file-writing shell commands, feeds the engine, compares every printed file window with the rebuilt file |
| experiment | `experiment.py` | Test A at step t (A0 baseline, A1 re-read, A2 stale labels, A3 labels + tools); Test B at t+1 (B0 plain error, B1 FreshLog edit check) |
| scoring | `score.py` | classifies each action against the real file (stale_repeat, fresh_edit, refresh, ...), writes `out/poc/report.md` |

```bash
.venv/bin/python -m pytest -q poc/tests          # engine
.venv/bin/python -m poc.replay --check           # file rebuild fidelity + dashboard at t
.venv/bin/python -m poc.prompt --check           # rebuilt requests
.venv/bin/python -m poc.experiment --dry-run     # every request, written to out/poc/requests/
echo 'GEMINI_API_KEY=...' > .env                 # gitignored
.venv/bin/python -m poc.experiment --n 10        # model calls; results cached in out/poc/raw/
.venv/bin/python -m poc.score                    # out/poc/report.md
```

Why labels and an edit check, not the dashboard: the dashboard flags files that changed after the agent
last read them. In all three cases the agent had read the current file after the change, so the dashboard
is empty at the stale moment. The stale text comes from an older view still in the prompt (labels mark
it) or from memory (the edit check explains the failure using FreshLog's version history).

## Changes after 33dd8b3 (Nov 2026)

33dd8b3 is the version the first decision-point run used (the v1 run in `../../experiments/decision-points/`). These changes sit on top of it:

- **`poc/freshlog/v2.py` (new, Nov 20): FreshLog v2, freshness at the write**. `check_edit(versions, search, replace, path, prior_edits)` returns a verdict before an edit runs: `run`, `duplicate` (the detector's silent-duplicate rule at write time), `already_applied`, `clean_merge` (with the merged file), `conflict` (the quoted lines as they read now) or `not_stale` (the re-read control's reply). `reread_check()` is the re-read control R (same trigger, the 25 current lines around the last change, as in A1). `blame()` gives the step that last changed each line, and `versions_from_engine()` reads the engine. The engine itself is unchanged.
- **`poc/freshlog/v2.py` after the experiments (Dec 5): the conflict reply's reason.** After a refused clean merge, the reply said that the quoted text occurs more than once in the old version, true or not, with no line break before it. It now says so only when the quote repeats, on a line of its own. `poc/freshlog/v2_as_run.py` keeps the code the experiments ran, and `poc/tests/test_v2.py` checks both.
  - **A clean merge is applied only when it is safe:** the quoted text occurs once, no change of the edit touches a later change (git's rule), and no added or removed line repeats inside the quoted lines. Two moments of the v1 run show what goes wrong otherwise (S1-django-16100-qwen_masking-54, S1-django-13109-masking-50).
  - **On the 574 moments of the v1 run:** the classes match the evidence script exactly (339 already applied, 58 clean merge, 177 conflict). The verdicts are 339 already applied, 22 clean merges applied, and 213 conflict replies (the 177 conflicts plus 36 clean merges that were not safe to apply). Three applied merges were checked by hand and are correct.
  - **Clean merges are proposed by default** (`Verdict.proposed_text`, shown in the reply), not written. `apply_merges=True` writes them. Reason: an offline check against the agents' final patches found the merged change in only 5 of 17 checkable final patches.
  - **Checks:** `python -m poc.tests.test_v2` (16). With `FRESHLOG_POC_INPUTS` pointing at the v1 build job's `poc_inputs/poc` (the release asset `decision-points-v1-inputs.tgz`), the last check also runs the 574 moments.
- **`poc/winsim.py` (new) and `poc/rollout.py`: the continuation simulator now follows SWE-agent 1.0.1's windowed tools exactly.** That means `tools/defaults/lib/windowed_file.py` and `tools/edit_replace/bin/edit`, which are identical in v1.0.1 and the JetBrains fork, with WINDOW=100 and OVERLAP=2. The old in-file simulator found the search text in the window but replaced the **first occurrence in the whole file**. Other fixes:
  - an edit is refused when the text appears more than once in the window;
  - `replace-all` is parsed the way the real tool parses it (any value, even `false`, means True);
  - scrolling keeps a 2-line overlap;
  - the window clamp leaves the file's last line off-screen, as in the real tool;
  - `goto`/`open` bounds match, and every match outside the window is listed.

  Actions the simulator can't model end the rollout, and that sample counts as **censored**. That includes an **empty search with `replace-all`**: SWE-agent's `_find_all` never moves forward on an empty string, so the real tool loops forever, growing memory until the agent's command timeout.
- **`poc/tools/diff_vs_sweagent.py` (new):** side-by-side check against the real SWE-agent v1.0.1 tools on random operations: `python3 -m poc.tools.diff_vs_sweagent --sweagent <SWE-agent v1.0.1 checkout>`. It never sends the empty-search hang case to the real code. Backstops: 2 s per operation (10 s with `--lint`), a `--max-seconds` limit (120), and the process stops itself above 1 GB of memory. **Result with the lint step off: 6,000 operations, 0 mismatches (1,000 trials, seed 0, Nov 16; every edit outcome covered).** `--lint` repeats the check with real flake8 on both sides (SWE-agent's own `flake8_utils.py` vs `winsim.flake8_linter`). **Result with lint: 600 operations, 0 mismatches with real flake8 7.1.1 on both sides (100 trials, seed 0, Nov 16; 57 lint rejections and 24 successful edits among the outcomes).**
- **flake8 lint step (Nov 16).** The real `edit` runs `flake8 --isolated --select=F821,F822,F831,E111,E112,E113,E999,E902` before and after an edit, and **undoes** the edit, with a lint message, if new errors appear. The recorded runs did this (lint rejections appear in the evidence). `winsim.py` now does the same when given a linter:
  - the filtering code is copied from SWE-agent `flake8_utils.py`, with its MIT notice;
  - a real off-by-one is kept: an old error on the line just above an edit blocks it;
  - with `replace-all`, every error left in the file counts.

  `rollout.py` turns it on by default (`--no-lint` to skip) and stops at start if flake8 is missing. The pin is `flake8==7.1.1`. The recorded runs installed flake8 unpinned inside each task container, so E999 (syntax error) results can differ with the Python version. Report that as a deviation.
- **`poc/tests/test_winsim.py` (new):** 21 checks (5 for the lint step, using a stand-in linter) with expected values taken from the real tool's code. Run them with `python -m pytest -q poc/tests`, or without pytest: `python -m poc.tests.test_winsim`.
- **`poc/rollout.py`: replies SWE-agent's parser would reject now stop the rollout (Nov 16).** SWE-agent v1.0.1 (`sweagent/tools/parsing.py`, `FunctionCallingParser`) answers a reply with no tool call or with several tool calls, invalid JSON arguments, or missing or unexpected arguments with a format error and a re-query. The rollout used to run the first of several tool calls, and crashed on arguments that were not a JSON object. All of these now end the rollout as censored (`no_action` / `unsupported`). `open` now matches the file by its full path, resolved against `/testbed` like the real tool. Before, any file with the same name counted, so opening a different `__init__.py` showed the target file. Checks: `python -m poc.tests.test_rollout` (8, with scripted model replies, no API).
- **`poc/score.py`: arguments that decode to a non-object no longer crash the scorer (Nov 16).** In the v1 run, 7 of 292,300 answers were bash calls whose arguments were a bare JSON string, and `classify()` raised `AttributeError`. The v1 run worked around it outside this file (`poc_report.py`, `args_object`). The same rule is now inside `classify()` and `short()`: such arguments are scored like malformed ones (`{}`). No other score changes. Checks: `python -m poc.tests.test_score` (5).
- **`poc/replay.py` and `poc/experiment.py`: the two v1-run patches are now part of the code.** They are marked `# FreshLog v1-run patch 1-4`. Before, they were applied at job time from `experiments/decision-points/pipeline/05_poc/patches/`:
  - replay fidelity for `insert`, for edits that replaced every occurrence, and for the window length check;
  - the B1 message cites only an **older** version.

  They were regression-tested on 17 real cases (all rebuilt perfectly, none worse). The "Replaced N occurrences" cases they handle are explained by the `replace-all` parsing above.
