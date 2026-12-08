# Decision points: replaying stale moments with and without FreshLog

An agent that edits from an outdated view of a file fails in a recognizable way. The text its edit searches for is no longer in the file, because the file changed after the agent last read it. This experiment takes real moments like that from recorded SWE-agent runs, rebuilds the exact request the agent sent and the exact file it was editing, and asks Qwen3-32B for its next action many times, with and without a FreshLog signal. It measures one decision, not whole runs.

There are two runs on the same moments:

| Run | FreshLog | Conditions | Answers |
|---|---|---|---|
| v1 run (Nov 2026) | v1: stale labels, FreshLog tools and an edit check after a failed edit, against re-read controls | 10, 50 answers each | 292,300 |
| v2 run, called A5 in the files (Nov 2026) | v2: a reply that says what happened to the edit's text | 2, 30 answers each | 34,440 |

## The moments

- **Recorded runs:** *The Complexity Trap* (Lindenbauer et al., JetBrains Research, arXiv:2508.21433) published SWE-agent runs on the 500 tasks of SWE-bench Verified: Gemini 2.5 Flash with three context strategies and Qwen3-32B with two, 2,500 runs in all.
- **Finding stale moments:** the detector in `../../freshlog/fstale/` flagged the stale failed edits. The screen picked 603 moments, and 15 more came from earlier hand-picked case files, 618 in all (`results/v1/measurement_stats.md`).
- **Rebuilding them:** the build job (Step 5) rebuilt each request and each file: 598 of 618 built, 587 of them valid stale moments, and 574 with every recorded view of the target file rebuilt exactly. These **574 moments from 313 tasks** are the main analysis. Their histories were recorded by Gemini 2.5 Flash (490) and Qwen3-32B (84).
- **The answering model:** Qwen3-32B (revision 9216db57) on vLLM 0.8.5.post1, thinking off, temperature 0.8, top_p 1.0 (vLLM adds top_k 20 from the model's generation config), max_tokens 8192, one seed per answer.

## Conditions

Test A asks at the step where the agent is about to make the stale edit. Test B asks right after the stale edit failed.

| Condition | What the model sees |
|---|---|
| A0 | the request as recorded |
| A1 | A0 plus the current lines of the changed region |
| A2 | A0 plus FreshLog's stale labels on outdated views |
| A3 | A2 plus FreshLog's latest/history tools |
| A4 | A0 plus the whole current file |
| B0 | the recorded error (SWE-agent's message, with its whitespace hint) |
| B3 | B0 without the whitespace hint |
| B4 | "not in the current version" and "open the file" (B1 without the version history) |
| B1 | FreshLog v1's edit check, with the version that last held the text |
| B2 | B0 plus the whole current file |
| V2 (v2 run) | B0 with only the tool message replaced by FreshLog v2's reply |

v2's reply depends on what happened to the text. "Already applied" (339 moments) means every change the edit makes is already in the file. "Proposed merge" (22) means the edit applies cleanly to the current file, and v2 shows the merged result without writing it. "Conflict" (213) means a later change touched the same lines, and v2 shows them as they read now. The 213 include 36 clean merges that were not safe to apply. `../../freshlog/poc/freshlog/v2_as_run.py` is the code this run used and has the rules.

**A wrong reason in the conflict reply, fixed after the run.** In those 36 conflicts, v2's reply also says that the quoted text occurs more than once in the old version, with no line break before the note. That is true in 2 of the 36, where the quote repeats, and false in the other 34, where another safety rule refused the merge. `analysis/false_note_check.py` finds these moments and repeats the main shares without them, after the fact (`results/v2/false_note_check.txt`). Stale repeats V2 − B0 is then +0.3 points instead of +0.4, and re-checks −71.9 instead of −70.9. Within conflicts, stale repeats rose about as much at these 36 moments as at the other 177 (+3.0 and +2.7 points). `../../freshlog/poc/freshlog/v2.py` now gives that reason only when the quote repeats, on a line of its own. Rebuilt with it (`--v2 fixed` below), the run's inputs differ only in these 36 V2 requests: 34 lose the sentence and 2 keep it.

## How answers are scored

Each answer's tool call is classified against the rebuilt file (`../../freshlog/poc/score.py`):

- **stale repeat:** an edit whose search text is not in the current file but is in an older version (the same mistake again)
- **re-check:** the agent looks at the file again
- **current-anchor edit:** an edit whose search text is in the current file. It is not checked for correctness.
- **other:** anything else, for example running a test or moving to another file

## Results

**v1 run, Test A** (574 moments, or 562 where the whole file had to fit, 95% intervals from 10,000 moment resamples):

| Contrast | Stale repeats | Prompt tokens |
|---|---|---|
| A0, as recorded | 8.8% | |
| A1 − A0, current lines of the changed region | −2.7 points [−3.9, −1.4] | +1.6% |
| A2 − A0, FreshLog stale labels | −0.9 [−2.0, +0.1] | +1.5% |
| A3 − A0, labels and FreshLog tools | −0.9 [−1.9, +0.2] | +2.5% |
| A4 − A0, whole current file | −4.3 [−5.6, −3.1] | +61.3% |

Most moments have almost no stale repeats, so most of the information is in the moments where Qwen tends to repeat. Split by A0's rate on one half of the answers and measured on the other half (cross-fitted, exploratory), the 52 moments with A0 at 40% or more give: labels −14.3 points [−22.1, −6.4], current lines −28.2 [−36.3, −19.7], whole file −35.5 [−43.1, −27.5] (51 moments). On the other 522 moments, labels change stale repeats by +0.4 [−0.3, +1.2].

**v1 run, Test B** (574 moments, or 562 for B2):

| Contrast | Stale repeats | Re-checks | Current-anchor edits |
|---|---|---|---|
| B1 − B0, FreshLog's edit check vs the recorded error | **+3.3 [+2.1, +4.5]** | −24.7 [−27.2, −22.1] | +4.9 [+3.6, +6.2] |
| B3 − B0, removing the whitespace hint | −0.2 [−0.9, +0.5] | +0.2 | +0.2 |
| B4 − B3, "not in the current version, open it" | +3.1 [+2.1, +4.2] | −19.6 | +2.2 |
| B1 − B4, adding the version history | +0.4 [−0.6, +1.4] | −5.3 | +2.5 |
| B2 − B0, the whole current file | +6.1 [+4.5, +7.6] | −57.5 | +18.7 |

FreshLog v1's edit check raised stale repeats compared with the recorded error. Almost all of that rise comes from telling the model that the text is not in the current version and to open the file (B4 − B3), not from the version history. On the 27 moments where B0 itself repeats 20% of the time or more, B1 − B0 is −11.5 [−23.9, +1.0] (exploratory).

**v2 run** (574 moments, 30 answers each, 95% intervals from 10,000 resamples of the 313 tasks, 2,000 for "other"):

| | Stale repeats | Re-checks | Current-anchor edits | Other |
|---|---|---|---|---|
| B0, recorded error | 3.5% | 83.3% | 5.3% | 6.2% |
| V2, FreshLog v2's reply | 3.9% | 12.5% | 24.7% | 50.2% |
| V2 − B0 | **+0.4 [−0.8, +1.6]** | −70.9 [−73.4, −68.3] | +19.3 [+16.8, +21.8] | +44.0 [+40.5, +47.6] |

| v2's verdict | Moments | Stale repeats, V2 − B0 | Other, V2 − B0 |
|---|---|---|---|
| already applied | 339 | −1.8 [−2.9, −0.9] | +60.4 [+56.2, +64.6] |
| conflict | 213 | +2.8 [+0.5, +4.9] | +22.8 [+18.5, +27.2] |
| proposed merge | 22 | +12.6 [0.0, +26.2] | −2.9 [−12.1, +3.8] |

What this shows:

- FreshLog v1's labels and tools changed stale repeats little overall. Re-reading the changed lines (A1) helped at a small token cost. The labels helped only on the moments where Qwen tends to repeat.
- FreshLog v1's edit check raised stale repeats by 3.3 points while cutting re-checks by 24.7.
- FreshLog v2's reply shows no clear change in stale repeats (+0.4, the interval includes 0) and turns most re-checks into moving on or editing the current lines. "Already applied" works as intended. The conflict and proposed-merge replies raise stale repeats a little, and the proposed-merge group is small (22 moments).

### What the agents finally submitted

`analysis/final_patch_check.py` compares each moment and each flagged duplicate with the patch the recorded agent finally submitted (`results/v2/final_patch_check.txt`). Of the 22 proposed merges, the agent's intended change was in its final patch in 5 of the 17 that could be checked, so merges are proposed and never written. Of the 417 silent duplicates the detector flagged in Qwen3-32B's runs, the duplicated line was still in the final patch in 304 (73%). For comparison, a line that an ordinary stale edit adds appears twice in one hunk of the final patch in 25 of 405 moments (6%).

## Limits

- **One decision, not whole runs.** Whether fewer re-checks mean fewer steps per run or more solved tasks needs live runs.
- **Off-policy histories.** 490 of the 574 histories were recorded by Gemini 2.5 Flash, and Qwen3-32B answers them.
- **A text-based scorer.** A current-anchor edit is not checked for correctness, and "other" does not mean right. The scorer ignores trailing whitespace, while SWE-agent's edit tool matches exactly.
- **Plans.** The v1 run had no frozen analysis plan, and its subgroup analysis came after the main results, so it is exploratory. The v2 run followed `plans/ANALYSIS_PLAN_A5.md`, frozen before the run.
- **Intervals.** The v1 intervals resample moments as if independent. Resampling whole tasks instead (`analysis/analysis_v2/validation/v1_task_level.md`) widens them slightly and changes no conclusion.
- **Context limit.** For 12 moments the whole file made the A4 and B2 prompts longer than the model's context, so those 1,200 answers were not sampled and A4 and B2 cover 562 moments.

None of this shows that FreshLog prevents failures. It shows how one model's next action changes when the tool's reply changes.

## Reproducing the results

From the files in this repository (Python 3 with PyYAML, rerun here with Python 3.14):

```bash
cd experiments/decision-points
(cd analysis && python3 -m analysis_v2.validate_v1)                 # the v1 contrasts and subgroups, 61 rows exact
(cd analysis && python3 -m analysis_v2.decision_points --samples ../results/v2/samples_a5.csv.gz \
    --cases ../results/v2/cases_a5.jsonl --model qwen3-32b --by v2_verdict --contrasts V2-B0)   # results/v2/decision_points_a5.md
python3 analysis/a5_class_shares.py                                 # results/v2/a5_class_shares.txt
python3 analysis/false_note_check.py                                # results/v2/false_note_check.txt, all but its request check
mkdir -p out && gzip -dc results/v1/samples.csv.gz > out/samples.csv
python3 tools/poc_subgroups.py out/samples.csv results/v1/build_status.jsonl   # results/v1/subgroups.md
bash tests/run_all.sh                                               # the job scripts, offline (about 2 min)
```

Rescoring the raw answers and rebuilding the inputs need the two release assets of this repository: `decision-points-v1-inputs.tgz` (109 MB, the Step 5 build output) and `decision-points-v2-inputs.tgz` (26 MB, the v2 run's requests). Download them from the release [`decision-points-data`](https://github.com/keshu1999/FreshLog/releases/tag/decision-points-data) into `experiments/decision-points/`. Their checksums are in `data/SHA256SUMS`.

```bash
mkdir -p out data/v1_inputs
tar -xzf decision-points-v1-inputs.tgz -C data/v1_inputs
python3 tools/poc_report.py --inputs decision-points-v1-inputs.tgz --raw data/v1/poc_raw_*.tgz --out out/report_v1
python3 analysis/score_samples.py --raw data/v1/poc_raw_*.tgz --states data/v1_inputs/poc \
    --cases analysis/analysis_v2/validation/v1_cases.jsonl --model qwen3-32b --out out/v1.csv.gz --compare results/v1/samples.csv.gz
python3 analysis/score_samples.py --raw data/v2/poc_raw_*.tgz --states data/v1_inputs/poc \
    --cases results/v2/cases_a5.jsonl --model qwen3-32b --out out/samples_a5.csv.gz   # byte-identical to results/v2/
python3 analysis/rebase_classes.py --poc data/v1_inputs/poc --samples results/v1/samples.csv.gz --out out/rebase_classes.csv
python3 analysis/build_a5_inputs.py --poc data/v1_inputs/poc --out out/v2_inputs   # with v2_as_run.py, as the run did
python3 analysis/build_a5_inputs.py --poc data/v1_inputs/poc --out out/v2_inputs_fixed --v2 fixed   # with the fixed v2.py
python3 analysis/false_note_check.py --inputs decision-points-v2-inputs.tgz   # results/v2/false_note_check.txt
python3 analysis/final_patch_check.py --poc data/v1_inputs/poc --out-csv out/final_patch_check.csv > out/final_patch_check.txt   # results/v2/final_patch_check.*, needs the archives ../../freshlog/setup.sh downloads
python3 tools/measurement_stats.py data/v1_inputs/poc
python3 tools/repro_check.py <pilot_raw.tgz unpacked>/raw <poc_raw_1..8.tgz unpacked>/raw   # 3,079 of 3,500 identical
(P=$PWD/data/v1_inputs/poc && cd ../../freshlog && FRESHLOG_POC_INPUTS=$P python3 -m poc.tests.test_v2)   # v2's classes on the 574 moments
```

Each of these was rerun for this repository, and each output matched the stored one exactly. The report, the tables, all 292,300 and 34,440 scored rows, the v2 inputs (1,723 of 1,723 files) and the class counts (339, 58 and 177) all matched. With `--v2 fixed`, 36 of the 1,723 files differ, all of them V2 requests that carried the sentence. The pilot and the full run gave the same final action for 3,079 of 3,500 answers with the same seeds (88.0%). The differences come from batch-dependent GPU arithmetic.

Outputs go to `out/`, which git ignores. Running the jobs again needs a GPU cluster: `pipeline/README.md`. In the smoke tests (its step 4), the first request of a run took 0.6 to 1.8 s with thinking off and 12 to 18 s with thinking on, a mid-run request 3.1 s and a long one 24 s.

## Layout

| Path | What it holds |
|---|---|
| `pipeline/` | the job files, numbered by step. Step 5 uses the FreshLog code snapshot `05_poc/freshlog-measurement-33dd8b3.tar` plus `05_poc/patches/`. |
| `tests/` | offline tests of the job scripts (fake vLLM, mock server, a submit-file linter) |
| `tools/` | site settings, version stamp, model manifest, the v1 report (`poc_report.py`), subgroups, build statistics |
| `analysis/` | scoring (`score_samples.py`), the decision-point analysis (`analysis_v2/`), and the v2 run's scripts. `analysis_v2/audit_estimates.py` and `coverage_sim.py` serve the OpenHands audit (`../openhands/plans/AUDIT_PROTOCOL.md`) |
| `plans/` | the v2 run's analysis plan, frozen before the run |
| `results/v1/`, `results/v2/` | stored outputs, including the scored answers (`samples*.csv.gz`) |
| `data/v1/`, `data/v2/` | raw answers as the jobs returned them (8 shards and the pilot for v1, 2 shards for v2) |

## Third-party data

The recorded runs come from *The Complexity Trap* release on Hugging Face (`JetBrains-Research/the-complexity-trap`), under the Apache License 2.0. Files derived from them keep that license: the release assets, the detector outputs in `results/v1/` and the smoke-test requests in `pipeline/04_smoke/fixtures/`. See `data/LICENSE-the-complexity-trap.txt`. The tasks are from SWE-bench Verified, and the code in the rebuilt files keeps its projects' licenses. `tests/real_vllm085/` holds vLLM 0.8.5's copy of NVIDIA's `pynvml.py`, with its license header, for one test.
