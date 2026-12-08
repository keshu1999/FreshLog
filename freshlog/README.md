# FreshLog measurement study: does stale state happen in real agent runs?

> This folder is FreshLog's code. `fstale/` is the stale-edit detector behind the measurements below. `poc/freshlog/engine.py` is the FreshLog engine (v1), and `poc/freshlog/v2.py` is FreshLog v2, which checks every write against the versions the engine stored. The rest of `poc/` rebuilds recorded stale moments for the decision-point experiments in `../experiments/decision-points/`. `poc/README.md` lists what changed after commit 33dd8b3, the version the first decision-point run used. `poc/freshlog/v2_as_run.py` is v2 as the experiments ran it. `v2.py` has one fix since, in the conflict reply ([main README](../README.md#fixes-after-the-experiments)).

This folder replays **existing public SWE-bench Verified trajectories** and finds the steps where an agent acts on a picture of a file that is no longer true. It needs no GPU, no Docker, and no accounts. A full run over 3,100 trajectories takes about 80 seconds on a laptop.

## Quick start

```bash
./setup.sh                 # venv + self-test + download data (~3 GB download, ~20 GB extracted), checked against the published checksums
./run.sh verify            # check the downloaded data again (fstale/sha256sums.txt)
./run.sh pilot             # Gate 2: out/pilot/report.html  (read it before trusting numbers)
./run.sh full --shard 1/3  # one shard per machine: run 2/3 and 3/3 elsewhere (or --shard 1/1 alone)
./run.sh merge             # out/merged/headline.md (put every out/shard_* folder in out/ first)
./run.sh examples          # out/examples/examples.html (worked examples for the write-up)
./run.sh labels            # out/labels/label_sheet.csv (blind manual check, 2 annotators)
./run.sh labels --score    # precision + Cohen's kappa once both columns are filled
```

## Datasets (`./run.sh list`)

| key | agent / model | context strategy | runs |
|---|---|---|---|
| `ct_raw` | SWE-agent + Gemini 2.5 Flash | full history (B0) | 500 |
| `ct_masking` | SWE-agent + Gemini 2.5 Flash | observation masking, last 10 (B1) | 500 |
| `ct_summary` | SWE-agent + Gemini 2.5 Flash | LLM summary every 21 turns, keep 10 | 500 |
| `ct_qwen_raw` | SWE-agent + Qwen3-32B | full history | 500 |
| `ct_qwen_masking` | SWE-agent + Qwen3-32B | observation masking, last 10 | 500 |
| `oh_claude4` | OpenHands + Claude 4 Sonnet | full history | 500 |
| `sa_claude4` | SWE-agent + Claude 4 Sonnet | full history | 100 (subset: every fifth of 500, sorted by id) |

The `ct_*` runs come from the Complexity Trap release (Lindenbauer et al. [5]: HF `JetBrains-Research/the-complexity-trap`, plus their eval results). Each model ran the same 500 tasks under each strategy, which gives a controlled comparison. `oh_/sa_claude4` are SWE-bench leaderboard submissions (public S3 bucket `swe-bench-submissions`).

## How ground truth is established (and why no replay or Docker is needed)

The environment's own outputs are the ground truth:
* A **view** (`open`/`goto`/`cat -n`/`str_replace_editor view`) shows exactly what the file contained at that step.
* An edit tool that says **"text not found … (or anywhere in the file)"** proves the text is gone at that step.
* **Successful edits** and **shell commands that write a known file** (`sed -i`, `>`, `mv/cp/rm`, `git checkout/restore/stash/reset`, `patch`) mark when a file changed.

The context each step could see is read from the prompt SWE-agent recorded with that step (the `messages` field), not re-derived. Two things the recording shows that a config-based rule gets wrong: failed edit attempts (not found, syntax-rejected, multiple matches, no-op) are dropped from the history after one retry, and summarization keeps more raw turns than 21·⌊(t−10)/21⌋ suggests. The config rule (masking hides step *j* when *j* < *t* − 10; summaries replace turns before 21·⌊(t−10)/21⌋) is only a fallback for steps without a recorded prompt (the first step of each run, and the Claude 4 runs, which use full history).

## What is tracked

**Per stale event (`stale.jsonl`)**

| field | meaning |
|---|---|
| `stale_type` | **S1** the belief's source is still in the prompt · **S2** compaction removed every copy of the stale text from the prompt (view, own commands, summaries, issue text) · **S3** the change came from a shell command · **S3?** a script ran in between (possible; kept out of headline totals) |
| `belief_source` | `view` (an earlier view of the file) or `own_edit` (the agent's own earlier edit, e.g. re-applying it) |
| `consequence` | `failed_edit` (tool error) · `silent_duplicate_edit` (re-applied change succeeded and duplicated code; confirmed by the duplicated lines in the result) · `line_number_after_change` |
| `last_seen_step`, `change_steps`, `change_source`, `gap_steps` | when the belief was formed, when and how the file changed, and how long ago |
| `source_visible`, `fresh_content_visible`, `fresh_any_window_visible` | was the stale source in the prompt; was a current-version window showing the changed lines in the prompt; was any current-version window of the file in the prompt |
| `recovery_steps`, `recovery_tokens`, `never_recovered` | cost: steps/tokens until the next successful edit of that file |
| `freshlog_would_warn`, `freshlog_warning` | what FreshLog's latest-state map would have shown before the action |
| `reread_would_catch` | whether B3 (invalidate + re-read) would also have caught it |

**Not counted as staleness** (reported separately): `never_seen` (the agent edits text that never appeared in any view, i.e. hallucination), `mismatch_unchanged` (text was seen and the file is unchanged, but still not found), and `not_in_window` (the text exists elsewhere in the file; a navigation problem).

**Per trajectory (`summary.jsonl`)**: step kinds, edit outcomes, S1/S2/S3 counts, distinct stale episodes, wasted re-reads (`R_visible`: re-reading unchanged content still in the prompt; `R_masked`: re-reading forced by masking) and their tokens, history-recovery commands (`H`: git diff/stash/show, undo_edit), file changes by edit tool vs shell, untracked script runs, parse errors, and whether the task was resolved.

## Validation gates

1. **`./run.sh selftest`**: 17 synthetic trajectories, one per behavior, including negative cases (a no-op edit, text never seen, text outside the window, a same-length change below the insert line) and an OpenHands run that uses one tool-call id for every call, plus a check that the download check flags a changed and a missing file. All must pass.
2. **`./run.sh pilot`**: coverage per dataset (target ≥98% of tool steps classified; any tracked field stuck at 0 is highlighted) plus readable timelines. About half the sampled runs contain flagged events (to check precision) and half are random (to check misses).
3. **`./run.sh labels`**: a blind sheet of 50 stratified flagged events plus 20 unflagged failed edits. The detector's verdict is in `label_key.csv`; don't open it until both annotators finish.

Automatic consistency check (run 2026-10-28 on all 3,610 flagged failed edits): in 3,564 no later view of the file contained the "missing" text before the next successful edit; in 42 it reappeared only after a shell command or script that could restore it; 4 are unexplained.

To check examples by hand: `.venv/bin/python show_steps.py <dataset> <task_id> <from> <to>` prints raw steps, and `... show_steps.py <dataset> <task_id> prompt <step>` prints the prompt the model saw. `WALKTHROUGH.md` walks through the six examples.

## Caveats to state in any write-up

* **"FreshLog would warn" is a counterfactual.** We show the information FreshLog would have surfaced, not that the agent would then have succeeded.
* In most S1 events the **up-to-date content was also in the prompt**. The failure is the agent preferring an older belief, so FreshLog's value here is the explicit *stale* label, not supplying missing content. That is a hypothesis for the live runs to test.
* **Prevalence is strongly model-dependent:** frequent for Gemini 2.5 Flash and Qwen3-32B, rare for Claude 4 Sonnet.
* **Resolved-rate differences are correlational:** harder tasks produce more edits and more chances for staleness.
* Shell writes to files we never saw by name (e.g. a Python script that rewrites a file) are not tracked, so **S3 is a lower bound**.
* The detector reads only the **first 400 characters of an edit's reply** to tell its outcome, so a long warning at the start of a reply can hide a failed edit. In the 3,100 runs this happens in one task and hides 17 failed stale edits (`../experiments/recorded-runs/`).
