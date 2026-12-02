# Stale-state measurement study: a walkthrough for checking it by hand

This guide is written for someone who has not seen the study before. It covers what problem we are trying to prove exists, what data we used, what the analysis computes, and then six real examples. Each example comes with the exact commands to open the raw run, so you can check every claim yourself.

Contents:
1. [The problem in one paragraph](#1-the-problem-in-one-paragraph)
2. [The benchmark: SWE-bench Verified](#2-the-benchmark-swe-bench-verified)
3. [The configurations we analyzed](#3-the-configurations-we-analyzed)
4. [What the analysis does](#4-what-the-analysis-does)
5. [How to check things yourself](#5-how-to-check-things-yourself)
6. [The six examples](#6-the-six-examples)
7. [What I found while re-checking, and what was fixed](#7-what-i-found-while-re-checking-and-what-was-fixed-2026-10-28)
8. [Would FreshLog have prevented these?](#8-would-freshlog-have-prevented-these)

---

## 1. The problem in one paragraph

A coding agent works in a loop: it runs a tool (open a file, edit it, run a shell command), reads the output, and decides what to do next. Over a long run it builds up a mental picture of each file from what it has seen. **Stale state** is when the file has changed since the agent last looked, but the agent acts on its older picture anyway. The change can come from the agent's own edit, from a shell command like `git restore`, or the agent may simply have lost the newer view to context compaction. FreshLog's claim (H1 in the proposal) is that *recovering old text exactly is not the same as knowing it is current*: an archive that returns "what you saw at step 125" without saying "this has changed since" does not prevent the mistake. We wanted proof that this actually happens in real agent runs. This study is that proof.

## 2. The benchmark: SWE-bench Verified

- **What a task is.** Each task is a real GitHub issue from a popular Python repository (Django, SymPy, Sphinx, pytest, astropy, scikit-learn, …). The agent gets the repository checked out at the commit before the fix, plus the issue text, and must change the code so the issue is fixed.
- **How success is judged.** Hidden unit tests from the real fix are run against the agent's final patch. If they pass, the task is **resolved**.
- **"Verified"** is the 500-task subset that OpenAI had human annotators check to make sure each task is solvable and its tests are fair.
- **What a run (trajectory) is.** One agent attempting one task: a list of steps. Each step has the model's **action** (the command it issued) and the **observation** (what the tool printed back). Runs here are 14 to 250 steps long.

### The agent: SWE-agent and its tools

Almost all of our data comes from **SWE-agent**, an agent scaffold from Princeton. Its file tools are the ones you will see in the examples:

| command | what it does | what its output tells us |
|---|---|---|
| `open <file> [line]`, `goto <line>`, `scroll_down` | shows a 100-line window of the file with line numbers | exactly what those lines contained at that step |
| `edit '<search>' '<replace>'` | find-and-replace inside the file | on success: `Text replaced…` plus the new file window. On failure: `Text '…' not found in displayed lines (or anywhere in the file)` |
| `insert '<text>' <line>` | inserts text at a line number | the new file window |
| `search_file`, `find_file` | grep-like search | matching lines |
| any other command | runs in a bash shell (`python …`, `git restore …`, `sed -i …`) | shell output |

The `not found … (or anywhere in the file)` error is the key to the whole study. It is the environment itself stating that the text the agent quoted **does not exist in the file at that moment**.

## 3. The configurations we analyzed

We did not run any agents ourselves. We reused public runs that other researchers published, which is why no GPU or Docker was needed.

| key in our code | agent + model | how the agent's history is kept | runs |
|---|---|---|---|
| `ct_raw` | SWE-agent + Gemini 2.5 Flash | **full history**: every past output stays in the prompt word for word | 500 |
| `ct_masking` | same | **observation masking**: only the last 10 tool outputs are kept; older ones become `Old environment output: (N lines omitted)` | 500 |
| `ct_summary` | same | **LLM summarization**: periodically, older turns are replaced by a written summary (`Checkpoint for the last 21 turns: …`) and recent turns are kept | 500 |
| `ct_qwen_raw` | SWE-agent + Qwen3-32B | full history | 500 |
| `ct_qwen_masking` | SWE-agent + Qwen3-32B | masking, last 10 | 500 |
| `oh_claude4` | OpenHands + Claude 4 Sonnet | full history | 500 |
| `sa_claude4` | SWE-agent + Claude 4 Sonnet | full history | 100 |

**Why this data is a good test.** The five `ct_*` datasets come from *The Complexity Trap* (Lindenbauer et al., JetBrains Research, arXiv:2508.21433). They ran the **same model on the same 500 tasks** under each history strategy. That gives a controlled comparison: if stale state only happened under compaction, the full-history runs would be clean. Qwen3-32B is the closest match to the open model we plan to use. The Claude 4 runs are SWE-bench leaderboard submissions, included as a strong-model reference.

**Why "full history" matters for our argument.** In the full-history runs, every observation the agent ever saw is still in its prompt verbatim. That is the best possible case for a plain lossless archive (ARC/VISTA-style). If stale actions still happen there, exact recall alone does not fix the problem.

## 4. What the analysis does

The code is in `fstale/`. For each run it replays the recorded steps in order (nothing is re-executed) and does the following:

1. **Classify each step** as read, edit, shell, search, submit, or "no action" (the model's reply could not be parsed, which shows up as an empty step).
2. **Track each file's version.** The version advances on every successful edit, and on shell commands that write a named file (`sed -i`, `>`, `mv`/`cp`/`rm`, `git restore`/`checkout`/`stash`/`reset`, `patch`).
3. **Track the agent's beliefs.** Each time the agent sees text in a view, or writes text in an edit, we record "the agent believes file F contains text X, as of step s".
4. **Flag a stale event** when the agent acts on a belief X from step s, the file changed after s, and the environment then proves X is out of date. There are three kinds of consequence:
   - `failed_edit`: the edit fails with `not found … (or anywhere in the file)`.
   - `silent_duplicate_edit`: the agent re-applies a change it already made; the edit "succeeds" and the same lines now appear twice. We confirm this by finding the duplicated lines in the tool output.
   - `line_number_after_change`: the agent uses a line number from an old view after lines above it were added or removed.
5. **Label how the stale belief arose:**
   - **S1**: the source of the old belief was still in the prompt. The agent had the information and still used an outdated picture.
   - **S2**: compaction (masking or summarization) removed *every* copy of the stale text from the prompt: the original view, the agent's own earlier edit commands, the summaries and the issue text. Losing only the original view is not enough, because masking never removes the agent's own commands, which often quote the same text.
   - **S3**: the file was changed by a shell command, not the edit tool.
6. **Exclude things that are not staleness**, and count them separately:
   - `never_seen`: the agent quoted text that never appeared in any view (hallucination).
   - `mismatch_unchanged`: the agent saw the text, the file has not changed, yet the edit still fails (whitespace or tool quirks).
   - `not_in_window`: the text exists, just not in the displayed window (navigation problem).
7. **Counterfactuals:** for every event, what FreshLog's latest-state map would have said before the action (`freshlog_warning`), and whether a simple "invalidate and re-read" baseline (B3) would also have caught it. Section 8 explains why the 100% "would warn" figure in the results does not mean FreshLog fixes these events.

### Headline numbers (from `out/merged/headline.md`)

| | Gemini full | Gemini masking | Gemini summary | Qwen full | Qwen masking | Claude 4 (OH) | Claude 4 (SA) |
|---|---|---|---|---|---|---|---|
| runs with at least 1 stale event | 32.2% | 29.4% | 36.8% | 14.0% | 15.2% | 1.4% | 0% |
| stale events | 1,364 | 1,182 | 1,014 | 363 | 417 | 7 | 0 |
| of which every copy removed by compaction (S2) | 0 | 14 | 21 | 0 | 24 | 0 | 0 |
| failed edits caused by staleness | 1,272 of 2,133 | 1,062 of 1,674 | 903 of 1,808 | 172 of 890 | 187 of 1,381 | 4 of 28 | 0 |
| silent duplicate edits | 88 | 119 | 109 | 190 | 227 | 3 | 0 |
| changed lines visible in prompt | 99.8% | 99.2% | 99.8% | 99.4% | 98.3% | 85.7% | – |
| resolved: runs with / without stale | 19% / 39% | 29% / 38% | 30% / 40% | 7% / 19% | 12% / 16% | 29% / 71% | – / 73% |

In short, stale actions are common for Gemini 2.5 Flash and Qwen3-32B even with full history, and rare for Claude 4. Compaction removed every copy of the stale text in only 59 events (22 runs), and in all 59 the current lines were still in the prompt. Runs with stale events are resolved less often, but that is a correlation only (harder tasks produce more edits and more chances to go stale). These are the numbers after the fixes in section 7.

## 5. How to check things yourself

All commands run from the `freshlog/` folder of this repository.

**Steps are numbered from 0.** Step 21 in this document is `trajectory[21]` in the raw `.traj` file.

```bash
# actions + tool outputs for a range of steps (outputs cut to 40 lines; add --full for everything)
.venv/bin/python show_steps.py <dataset> <task_id> <from> <to>

# the exact prompt the model received at one step (SWE-agent saved it for every step)
.venv/bin/python show_steps.py <dataset> <task_id> prompt <step>
```

The prompt view matters for checking claims like "the old view was still in context" or "it had been summarized away". At step *t*, the last `tool` message is the output of step *t*−1, the one before it is step *t*−2, and so on.

The detector's own verdicts live in `out/shard_1_of_1/stale.jsonl` (one JSON line per event). To list the events for one run:

```bash
grep '"traj_id": "sympy__sympy-15875"' out/shard_1_of_1/stale.jsonl | grep '"ct_masking"'
```

Raw files are under `data/raw/<dataset>/trajectories/…/<task_id>/<task_id>.traj`. They are plain JSON if you'd rather open them in an editor.

---

## 6. The six examples

Examples 1, 2, 4 and 5 are in our evidence write-up ("FreshLog: Evidence That Stale State Happens"). Example 3 (`sphinx-10449`) was in the write-up until the re-check showed it was not a compaction case; Example 3b is now `xarray-7393`, after `sympy-21379` also turned out not to be a compaction case (see Example 3b). Example 6 is the line-number case from `./run.sh examples`. For each one I give the commands, what to look for at each step, and my verdict from re-reading the raw run. The write-up's corrections for Examples 1–5 have been made (section 7).

### Example 1: The agent re-applies an edit it already made

| | |
|---|---|
| Run | `ct_qwen_raw` / `pytest-dev__pytest-6197` (Qwen3-32B, full history), 67 steps, not resolved |
| File | `tox.ini` |
| Check | `.venv/bin/python show_steps.py ct_qwen_raw pytest-dev__pytest-6197 20 32` |

What to look for:

- **Step 20:** `open "tox.ini"`. The file has 10 lines. Line 5 is `changedir = .` and lines 6–10 are a `[testenv]` block.
- **Step 21:** `edit 'changedir = .' '[testenv] … commands = pytest'`. It succeeds with `Replaced 1 occurrences`. The output now shows 14 lines and **no** `changedir = .`. (Side note: the replacement duplicated the `[testenv]` block that was already below, so lines 5–9 and 10–14 are identical.)
- **Step 22:** the *same* edit again → `Text 'changedir = .' not found … (or anywhere in the file)`.
- **Steps 23 and 26:** empty (the model's reply couldn't be parsed).
- **Steps 24–25:** edits on the duplicated block (`Found more than one occurrence`, then `search and replace strings are the same`).
- **Step 27:** `edit 'changedir = .' ''` → not found again. **Steps 29 and 31:** the same thing.
- **Step 32:** `edit '[tox]' '[tox]\nchangedir = .'` succeeds. The agent finally re-adds the line elsewhere.

Why it is stale: the step-21 output, still in the prompt, showed the line was gone. The agent kept quoting `changedir = .` from its pre-step-21 picture **four times** (steps 22, 27, 29, 31). The detector flags all four as S1, `own_edit`, `failed_edit`.

**Verdict: real stale event; the doc's table has been corrected.** The doc says "22–26: 5 steps of other work" and starts the story at step 27. In fact step 22 is the first repeat, immediately after step 21, and 23–26 were not unrelated work. Suggested doc text: "Step 21 replaced the line. At steps 22, 27, 29 and 31 the agent tried to edit `changedir = .` again; every attempt failed with 'not found'. It recovered at step 32, 11 steps after the change."

### Example 2: The agent edits from an outdated view of library code

| | |
|---|---|
| Run | `ct_masking` / `sympy__sympy-15875` (Gemini 2.5 Flash, masking last 10), 53 steps, **resolved** |
| File | `sympy/core/add.py`, function `_eval_is_zero` |
| Check | `.venv/bin/python show_steps.py ct_masking sympy__sympy-15875 5 15` |

What to look for:

- **Step 5:** `open "sympy/core/add.py" 532` shows `_eval_is_zero`, including `if im and not im_or_z:` / `return False` (around lines 560–564; use `--full` to see them).
- **Step 6:** edit replaces that with `if im:` / `return` / `return False`. It succeeds; the output shows lines 563–565.
- **Step 7:** edit replaces `if im: return` with just `return`. It succeeds; the output now shows 563 `return`, 564 `return False`.
- **Step 8:** empty.
- **Step 9:** edit searching for `if im:\n return` → not found (gone since step 7).
- **Steps 10, 11, 12:** three edits searching for `if im and not im_or_z:\n return False` → not found (gone since step 6).
- **Step 13:** a big edit quoting the whole *original* function → fails too.
- **Step 14:** re-opens the file. **Step 15:** a correct edit succeeds.

Why it is stale: steps 6 and 7 changed those lines, and both outputs were among the last 10, so they were still in the prompt. The agent kept quoting text from older pictures of the function.

**Verdict: confirmed, a clean example.** Two small precision notes:
- The detector originally flagged steps 9–12 and missed step 13: its very long search text pushed "not found" past the part of the message the classifier read. Fixed; steps 9–13 are now all flagged (section 7).
- For step 9 the stale belief comes from the agent's **own step-6 edit** (which wrote `if im: return`), not the step-5 view. The doc's FreshLog line "changed at steps 6, 7 since your view at step 5" fits steps 10–12 exactly. For step 9 it would read "your edit at step 6 was changed again at step 7".

### Example 3: Repeating an edit after summarization (removed from the write-up)

| | |
|---|---|
| Run | `ct_summary` / `sphinx-doc__sphinx-10449` (Gemini 2.5 Flash, LLM summarization), 241 steps, not resolved |
| File | `docs/conf.py` |
| Check steps | `.venv/bin/python show_steps.py ct_summary sphinx-doc__sphinx-10449 121 136` |
| Check prompt | `.venv/bin/python show_steps.py ct_summary sphinx-doc__sphinx-10449 prompt 136` |

What to look for in the steps:

- **Step 122:** edit comments out `'sphinx.ext.autodoc'` (debugging a Sphinx version clash).
- **Step 125:** `edit "#    'sphinx.ext.autodoc'" "    'sphinx.ext.autodoc'"` (uncomment). It succeeds; the output shows line 31 as `    'sphinx.ext.autodoc'`.
- **Steps 126–135:** ten shell commands reinstalling different Sphinx versions. None of them touches `conf.py`.
- **Step 136:** the exact same uncomment edit → `Text "#    'sphinx.ext.autodoc'" not found … (or anywhere in the file)`.
- The next successful edit to `conf.py` is at step 171.

The stale event is real: the agent repeated an edit it had already made 11 steps earlier.

What to look for in the prompt at step 136 (this is where the doc is wrong):

- Messages 2–6 are five `Checkpoint for the last 21 turns` summaries. The newest one only mentions removing a trailing comma from `extensions`, not the comment/uncomment.
- After the summaries come the **raw** turns for steps 109–135. **Message 39** is the step-125 edit call, and **message 40** is its full output, including `31:    'sphinx.ext.autodoc'`.

**Verdict: real stale event, but it is not a compaction case.** The detector labelled it S2 ("source summarized away, fresh content not in prompt"), and the doc says "the summary dropped the fact that the edit was already made… Neither the edit nor the current file content was in the prompt." The recorded prompt shows the opposite: the step-125 edit and the fresh file content were in the prompt verbatim. The agent still repeated the edit. So this should be **S1**, and after the fix (section 7) the detector labels it S1. It is still a valid stale example, of the same kind as Example 1, but it cannot be the compaction case, so the doc now uses Example 3b.

### Example 3b (replaces the write-up's current Example 3; the write-up is not updated yet): The summary dropped the old line, and the agent re-did a summarized edit anyway

| | |
|---|---|
| Run | `ct_summary` / `pydata__xarray-7393` (Gemini 2.5 Flash, LLM summary every 21 turns, keep last 10), 243 steps, not resolved |
| File | `xarray/core/variable.py`, `IndexVariable.__init__` (line 2852) |
| Check steps | `.venv/bin/python show_steps.py ct_summary pydata__xarray-7393 199 240` (mainly 201, 232, 233, 238, 239, 240) |
| Check prompt | `.venv/bin/python show_steps.py ct_summary pydata__xarray-7393 prompt 236 --full` (the prompt for step 239; see the note below) |

What to look for in the steps:

- **Step 201:** `edit '            self._data = PandasIndexingAdapter(self._data)' '            self._data = PandasIndexingAdapter(self._data, dtype=self.dtype)'`. It succeeds; the output shows `2852:            self._data = PandasIndexingAdapter(self._data, dtype=self.dtype)`.
- **Steps 202–229:** work in other files (`indexes.py`, `indexing.py`). Nothing changes line 2852 again.
- **Step 232:** `goto 2816` shows line 2852 with `dtype=self.dtype`.
- **Steps 233 and 238:** edits whose search and replace are both the *new* line → `Your search and replace strings are the same`. So the agent knew what the line said.
- **Step 239:** the exact step-201 edit again, searching for the *old* line → `not found … (or anywhere in the file)`.
- **Step 240:** `open … 2845` shows line 2852 with `dtype=self.dtype`, as before.

What to look for in the prompt for step 239:

- Steps 237 (empty) and 238 (a no-op edit) are dropped from the history, so the prompt is the history saved after step 236, plus step 238's error.
- Messages 2–9 are eight `Checkpoint for the last 21 turns` summaries. The raw turns after them start at step 219 (`goto 1`). Step 201 has been summarized away.
- The old line `self._data = PandasIndexingAdapter(self._data)` (without `dtype=`) is **nowhere** in this prompt: not in a command, an output, a summary or the issue text. To check, search the `--full` output for `PandasIndexingAdapter(self._data)`: every hit has `dtype=self.dtype` after it.
- The current state *is* there, three times: the newest summary says ``IndexVariable.__init__`: Modified to `self._data = PandasIndexingAdapter(self._data, dtype=self.dtype)` ``, and two windows (messages 33 and 39) show line 2852 with the new code.

Note on the prompt command: `show_steps.py prompt <s>` prints the history saved *after* step *s*, which is the prompt for the next kept step. Its header line says otherwise; that is a known wording bug. For step 239 the last kept step before it is 236.

Why it is stale: the agent repeated an edit it made 38 steps earlier. Summarization removed every copy of the old line, but not the fact that the edit was made: the summary states it, and the file windows show it.

**Verdict: confirmed, and it is the only clean compaction case I found.** The detector labels step 239 S2. After the S2 rule fix (section 7, item 6), S2 requires that no copy of the stale text is anywhere in the prompt. I checked the other S2 events line by line: of the 53 failed-edit S2 events, 46 still have every line of the stale text in the prompt in a slightly different form (usually the agent's own earlier edit command, minus a trailing `:` or indentation) and 1 has some of its lines. Five more (`pylint-6528`, steps 70–92) are near-copies of the agent's visible step-47 command with a `) ` prefix added. `xarray-7393` step 239 is the one where the old line is truly gone. Even here, the current line was in the prompt three times.

**Why the earlier Example 3b (`sympy-21379`, `ct_masking`) was dropped.** It was presented as "masking hid the old view". Masking did hide the step-87 output from step 105 on, but the stale text was still in the prompt in the agent's own step-87 and step-88 edit commands, which masking never removes. The agent had also made the same failed edit 7 times (steps 94–103) before anything relevant was masked, and 13 more times after (105–123); it stopped only when it switched approach and ran `git restore`. So masking neither caused nor ended it. After the fix all 20 events are S1.

### Example 4: `git restore` changes the file under the agent

| | |
|---|---|
| Run | `ct_masking` / `django__django-12304` (Gemini 2.5 Flash, masking last 10), 134 steps, not resolved |
| File | `django/db/models/enums.py` |
| Check | `.venv/bin/python show_steps.py ct_masking django__django-12304 91 97` |

What to look for:

- **Step 91:** an edit (removing a duplicated `if len(cls.__subclasses__())…` block) succeeds. Its output shows the whole 82-line file, including `61: class Choices(…)` and `63:     do_not_call_in_templates = True` (a line the agent added earlier).
- **Step 92:** `git restore /testbed/django/db/models/enums.py`, with no output. This reverts the file to the original, which does not have that line.
- **Step 93:** `open` the file. It shows 81 lines, and line 63 is no longer `do_not_call_in_templates`. (Search the output: the line is absent.)
- **Step 94:** edit whose search text includes `do_not_call_in_templates = True` (it is trying to remove that line) → not found.
- **Step 95:** `git restore` again. **Step 96:** `edit '    do_not_call_in_templates = True\n' ''` → not found.
- **Step 97:** re-opens the file. No later edit to this file succeeds in the remaining 39 steps.

Why it is stale: the change came from a shell command, not the edit tool (S3). An archive that only records the agent's edit actions has no record of it. FreshLog re-hashes files after each step, so it would see it.

**Verdict: confirmed.** Two things to say honestly when presenting it:
- The agent's own step-93 view, one step earlier and still in the prompt, already showed the line was gone. So this is "acted on an older belief despite a fresh view", not "had no way to know".
- The agent was trying to *remove* the line, which `git restore` had already done, so the failed edit did no damage by itself. The cost is the confusion that follows: it never edits the file successfully again.

### Example 5: A re-applied edit silently duplicates code

| | |
|---|---|
| Run | `ct_qwen_masking` / `django__django-16263` (Qwen3-32B, masking last 10), 117 steps, not resolved |
| File | `django/db/models/sql/query.py`, after `obj = self.clone()` (line 364) |
| Check | `.venv/bin/python show_steps.py ct_qwen_masking django__django-16263 86 107` |

What to look for (in each edit's output, read lines 364–372):

- **Step 87:** `edit 'obj = self.clone()' 'obj = self.clone()\n referenced_annotations = {…}\n obj.set_annotation_mask(referenced_annotations)'`. The output says `Replaced 2 occurrences` (the anchor appears twice in the file). Lines 365–366 now hold the new pair. Lines 367+ are leftovers from even earlier edits.
- **Step 100:** the same anchor with a variant of the pair (no `references_annotations`) → `Replaced 2 occurrences`. Lines 365–368 now hold **two** pairs back to back.
- **Steps 101–105:** a test run, two searches (step 103's `search_file set_annotation_mask` lists line 366, so the fresh state was visible), and re-opening the file at other lines.
- **Step 106:** the exact step-87 edit again → `Replaced 2 occurrences`. Lines 365–370 now hold **three** pairs.

Why it is stale: the agent acts as if the insertion has not happened yet. Find-and-replace cannot catch this, because the anchor `obj = self.clone()` is still there, so the tool reports success every time. The detector flags step 106 as S1, `own_edit`, `silent_duplicate_edit` (it only counts the exact re-application; step 100 is a variant).

**Verdict: confirmed.** One addition worth making in the doc: because the anchor occurs twice, each edit inserted the lines in **two places**, so the duplication happens twice in the file.

### Example 6: Inserting at a line number that has shifted

| | |
|---|---|
| Run | `ct_raw` / `sphinx-doc__sphinx-9461` (Gemini 2.5 Flash, full history), 251 steps, not resolved |
| File | `sphinx_demo/docs/conf.py` |
| Check | `.venv/bin/python show_steps.py ct_raw sphinx-doc__sphinx-9461 164 197` (long; mainly read 164, 188, 194–196) |

What to look for:

- **Step 164:** edit removes `autodoc_class_properties = True`. The output shows `131: autodoc_default_options = {}` and `132:` (blank).
- **Steps 165–173:** the agent re-inserts the setting (165), removes it again (172), and at step 173 `open "conf.py"` shows the same `131: autodoc_default_options = {}` / `132:` (blank). Step 173 is the last time the agent sees this region, and it is the view the detector traces the stale line number to.
- **Step 188:** edit adds one line (`"sphinx.ext.autodoc.typehints",`) inside the `extensions` list, which is **above** line 131. Everything below moves down by one: `autodoc_default_options = {}` is now line 132.
- **Steps 194, 195:** `open "conf.py"` shows lines 8–107 and 1–100. The 130s are not shown.
- **Step 196:** `insert 'autodoc_class_properties = True' 132`. The output shows the new line at 132, *above* `133: autodoc_default_options = {}`. In the step-173 picture, line 132 was the blank line after it.

Why it is stale: the line number came from the step-173 view, and step 188 shifted it. The detector flags this as S1, `view`, `line_number_after_change`.

**Verdict: confirmed as a mechanism, weak as harm.** The setting landed one line higher than the old picture implied. In a Python config file that makes no functional difference. Line-number events are also rare: 1–4 per 500 runs in each dataset. This run is mainly useful as an illustration of churn: it has 38 stale events, and the agent removes and re-adds the same setting repeatedly. I would keep it out of the doc, or show it only as "line numbers drift too".

---

## 7. What I found while re-checking, and what was fixed (2026-10-28)

All fixes below are in the code, the full analysis was rerun, and the evidence write-up was updated. The pre-fix outputs are kept in `out/_before_visibility_fix/`.

1. **Visibility now comes from the recorded prompts.** SWE-agent saved, with every step, the history it sent to the model (the `messages` field). The detector used to re-derive this from the config. The recorded prompts showed two ways that was wrong:
   - **Summarization kept more raw turns than the formula said.** In `sphinx-10449` at step 136, raw turns from step 109 on were still there, so the step-125 edit was visible.
   - **Failed edit attempts are dropped from the history.** `not found`, syntax-rejected, `multiple occurrences` and no-op edits are shown once, for the retry, then removed. So the agent never sees its earlier failures, and under masking the "last 10" reaches further back than 10 steps.

   Now `fstale/parse_sweagent.py:recorded_context` lines the recorded pairs up with the run's kept steps and checks each action text exactly. An output counts as visible only if it appears verbatim. The formula is a fallback for the first step of each run and for the Claude 4 runs, which have no recordings.
2. **"Fresh content visible" now means the changed lines themselves.** It used to count any window of the current file version, even one showing unrelated lines. It now requires a current window that includes the line where the latest change landed. The figure is still 98–100%.
3. **Long search strings.** A failed edit whose search text was very long was classified as a generic `error`, because "not found" fell outside the first 400 characters the classifier read (Example 2, step 13). Fixed. This is the main reason the Gemini stale counts rose 20–25%.
4. **Working directory.** The parser assumed `/testbed` throughout. After `cd pyvista`, `open "doc/source/conf.py"` was treated as a different file from `pyvista/doc/source/conf.py`. It now uses the `working_dir` recorded at each step.
5. **Consistency check on all 3,610 flagged failed edits.** In 3,564, no later view contains the "missing" text. In 42 it reappears only after a shell command or script that could restore it. 4 are unexplained.

**Effect on the numbers:** stale events rose (Gemini full history 1,098 → 1,364; Qwen 358 → 363). Compaction-hidden (S2) events fell from 244 to 127. The share of runs with stale events moved from 14–34% to 14–37%.

6. **S2 now requires that no copy of the stale text is left (2026-11-02).** S2 used to mean "the belief's source step is hidden". But masking never removes the agent's own commands, and an edit command usually quotes the very text the agent later reuses (`sympy-21379`: the step-87 output was masked, the step-87 and step-88 commands still held the text). Now an event is S2 only if the stale text is in no visible command (parsed search/replace text, so shell quoting doesn't hide a match), no visible output or file window, no summary and not the issue text. Failed edits don't count as copies: their error message only echoes the mistake. Each event records where copies were found (`stale_text_visible_at`; `-1` = issue text or a summary). S2 fell from 127 to 59; total stale events did not change. A new self-test covers it (`s1_masked_view_but_quoted_in_command`). Outputs from before this fix are in `out/_before_s2_fix/`.

**Doc changes made:** new headline table and bullets; Example 1's timeline corrected; Example 2's FreshLog line moved to step 10; Example 3 replaced with `sympy-21379`; Example 4's caveat added; Example 5 now says "Replaced 2 occurrences"; method and validation sections updated.

**Still open:** the blind two-annotator label check. The sheet in `out/labels/` was regenerated from the corrected events; the old, empty one is in `out/_before_visibility_fix/labels/`.

---

## 8. Would FreshLog have prevented these?

**Short answer: FreshLog would have warned in every example, but this study does not show the warning would change what the agent does.** The study only replays logs: it asks what FreshLog's latest-state map (`fstale/freshlog_sim.py`) would have known at each step. No agent was re-run with FreshLog running.

### Why "would warn: 100%" is not "solved"

1. **The 100% is true by definition.** In `fstale/detect.py`, `freshlog_would_warn = bool(ch)`, where `ch` is the list of changes to the file since the agent's belief. A stale event requires such a change, so every stale event gets a warning. The "invalidate and re-read" baseline (`reread_would_catch`) uses the same expression and also scores 100%. So the data cannot separate FreshLog from that simpler baseline.
2. **The warning is written with hindsight.** We know which old view or edit the agent relied on because the action failed (or duplicated code), and we trace back from that. A live FreshLog must decide *before* the action whether to warn and what to say. The simulator does not model that decision.
3. **The agent usually already had the current content.** In 98–100% of events the changed lines, as they are now, were in the prompt (`fresh_content_visible`). The problem is mostly not missing information; the agent ignored information it had. FreshLog's contribution would be an explicit "this changed at step X since you looked at step Y" message. Whether models act on that is untested.

### Per example

The warnings below are the `freshlog_warning` field from `out/shard_1_of_1/stale.jsonl`. To see them yourself:

```bash
grep '"traj_id": "pytest-dev__pytest-6197"' out/shard_1_of_1/stale.jsonl | grep '"ct_qwen_raw"' | grep -o '"freshlog_warning": "[^"]*"'
```

| Example | Step | Warning FreshLog would show | Would it plausibly fix it? |
|---|---|---|---|
| 1. pytest-6197, own edit repeated | 22 | `tox.ini: your edit at step 21 already replaced this text.` | Unclear. The tool's own "not found" error did not stop the agent at steps 27, 29 and 31. FreshLog's message is more specific ("you already did this"), but that is not proof. |
| 2. sympy-15875, edits from an old view | 9 / 10 | `changed at step 7 (by your edits) since your view at step 6` / `changed at steps 6, 7 … since your view at step 5` | Same as Example 1: both changes were in the last 10 outputs. |
| 3b. xarray-7393, summary removed the old line (S2) | 239 | `your edit at step 201 already replaced this text` | The closest fit to FreshLog's main claim: compaction removed every copy of the old line. But the summary itself said the edit had been made, and two windows showed the current line, so a third statement of the same fact may not help. |
| 4. django-12304, `git restore` (S3) | 94 | `changed at step 92 (by a shell command) since your view at step 91` | FreshLog's clearest advantage over an archive that only logs edit-tool actions, which never sees this change. But re-reading catches it too, and the agent's own step-93 view already showed the line was gone. |
| 5. django-16263, silent duplicate | 106 | `your edit at step 87 already replaced this text (and changed again at step 100)` | Where FreshLog matters most: the tool reports success, so nothing else signals the mistake. It is also where hindsight matters most. A live system needs a rule such as "the text this edit inserts is already in the current version", and the simulator does not implement one. (The wording "already replaced this text" is also slightly off here: the anchor text is still in the file; what already exists is the inserted text.) |
| 6. sphinx-9461, shifted line number | 196 | `changed at step 188 (by your edits) since your view at step 173` | Yes, if FreshLog tied line numbers to a version and remapped them. The harm here was negligible anyway. |

### What we can claim, and what we cannot

- **Can claim:** stale state is real and common (14–37% of Gemini and Qwen runs). In every event, the record FreshLog keeps (a change after the agent's last view, including shell changes an edit-only archive misses) existed at the moment of the mistake.
- **Cannot yet claim:** that showing this record prevents the mistake, or that FreshLog does better than "invalidate and re-read".

### How to test whether it fixes them

The runs don't need to be repeated end to end. SWE-agent saved the exact prompt for every step (section 7), so for each stale event:

1. Take the prompt the model saw just before the stale action (`show_steps.py … prompt <p>`, where p is the last kept step before the event).
2. Make three copies: as recorded; with the FreshLog warning appended; and with a plain "re-read the file" note (the B3 control).
3. Send each copy to the same model (Gemini 2.5 Flash or Qwen3-32B) several times at the run's temperature.
4. Compare how often the model repeats the stale action in each case.

That costs one model call per event per sample. A few hundred events would be enough to separate the three conditions. This experiment has not been built yet.
