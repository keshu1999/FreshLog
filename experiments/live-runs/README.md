# Live SWE-agent runs with FreshLog v2 (A7)

This experiment runs a real coding agent on real tasks, with and without FreshLog v2, and counts how often the agent tries to edit a file using text that is no longer there (a **stale write attempt**). The decision-point experiments (`../decision-points/`) tested single replies at recorded moments. This one tests whole runs.

## What runs

Each task of SWE-bench Verified runs three times at once on one GPU, with the same model, Qwen3-32B, served by one vLLM server:

| System | What the agent sees when an edit quotes text that is not in the current file |
|---|---|
| **Baseline** | SWE-agent's usual error. FreshLog v2's check still runs, but only to log its verdict, so stale attempts are counted the same way in every system. |
| **R**, the re-read control | The 25 current lines around the file's last change, with no version history |
| **v2** | FreshLog v2's verdict: already applied, a proposed merge, a conflict with the current lines, or a blocked duplicate (see `../../freshlog/poc/freshlog/v2.py`) |

Every system uses the recorded SWE-agent setup of *The Complexity Trap* for Qwen3-32B (its fork at commit bf15b5f, SWE-agent 1.0.1, a 250-call limit). A logging proxy gives a run's n-th model request the seed n, so the three runs of a task stay identical until their replies differ. SWE-bench grades every submitted patch.

## The plan

The analysis plan was fixed before the first job: `plans/ANALYSIS_PLAN_A7.md`. It has three amendments, each written before the analysis it affects:

1. A SWE-agent parser crash on a malformed tool call (`exit_error`) counts as a model outcome, and the run is kept.
2. A run stopped by the per-run time limit of 2 hours counts as a model outcome, with an empty patch.
3. A request that SWE-agent sent again after a client timeout is not a model call.

What the plan fixes:

- **Primary measure:** stale write attempts per run, v2 minus Baseline, paired by task.
- **Safety check:** v2 should not lower the share of solved tasks by more than 5 points.
- **Other comparisons:** v2 minus R (what the version history adds beyond re-reading) and R minus Baseline.
- **Expected in advance:** Qwen spends only 2.8–4.2% of its steps in stale-failure spans, so an effect should show in stale attempts, not in solved tasks.

## Results: all 500 tasks

All 1,500 runs finished, and every setup check in the analysis passed. The full report is `results/all/a7_all.md`, with one row per run in `results/all/a7_all_runs.csv`. Intervals are 95%, from a bootstrap over tasks (10,000 resamples, seed 0).

| Measure, mean per run | Baseline | R | v2 | v2 − Baseline | v2 − R | R − Baseline |
|---|---|---|---|---|---|---|
| Stale write attempts (primary) | 0.474 | 0.978 | 0.594 | +0.120 [−0.076, +0.332] | −0.384 [−1.078, +0.132] | +0.504 [+0.018, +1.192] |
| Duplicate edits that ran | 0.480 | 0.694 | 0.000 | −0.480 [−0.810, −0.252] | −0.694 [−1.112, −0.362] | +0.214 [−0.250, +0.694] |
| Steps | 62.5 | 65.9 | 66.9 | +4.4 [−2.3, +11.3] | +1.0 [−5.9, +8.3] | +3.4 [−3.4, +10.4] |

| Solved tasks (497 tasks) | Baseline | R | v2 | v2 − Baseline | v2 − R | R − Baseline |
|---|---|---|---|---|---|---|
| Share solved | 106 (21.3%) | 86 (17.3%) | 82 (16.5%) | −4.8 points [−8.2, −1.6] | −0.8 [−3.8, +2.2] | −4.0 [−7.4, −0.6] |

What this says, in the plan's terms:

- **Does v2 lower stale write attempts?** No. The interval for v2 − Baseline includes 0.
- **Does v2 avoid a loss of more than 5 points in solved tasks?** Not shown. The interval reaches −8.2 points, so a loss of that size cannot be ruled out.
- **Duplicates:** v2 refused every duplicate edit, so none ran (0 in 500 runs, against 240 for Baseline).
- **Re-reading alone (R)** raised stale write attempts and also solved fewer tasks than Baseline.

`results/half_A/` is the analysis of the first 250 tasks, which the plan set aside for an early look. The full run supersedes it.

## The hook in the real harness, with no model

Before the pilot, step 15 of the pipeline replayed recorded runs inside the real harness with FreshLog's hook installed (`pipeline/15_systems/`). With the hook in Baseline mode, the replays reproduced the recordings, apart from the order of lines in one observation and the last step of a run that was stopped at the 250-call limit. In the replay of `django__django-12713` (124 edits), R and v2 both stepped in at the same 30 failed edits, 9 of them stale (8 conflicts and 1 already applied) and 21 whose text was never in the file. The replay's observations differed from the recording only there: 214 of 245 were identical, against 244 of 245 in Baseline.

## The pilot (A6)

10 random tasks, 30 runs (`results/pilot/`):

- all 30 runs finished, and all 1,407 model requests were logged and answered
- a hand check of all 8 flagged verdicts found every one correct
- 6 stale write attempts in 30 runs, so stale attempts are rare for this model
- `results/pilot/PILOT_TABLES.md` has the per-system table, and `results/pilot/a7_pilot_logs.md` is the analysis script's report on the pilot's own logs

## Run the checks yourself

No GPU is needed for these. From `experiments/live-runs/`:

```bash
python3 analysis/test_a7_analysis.py                    # the analysis script's tests, including the pilot's totals
python3 analysis/a7_analysis.py --rows results/pilot/pilot_runs_all.tsv --tasks results/pilot/pilot_tasks.txt \
    --logs data/pilot/run2_logs --out out/a7_pilot_logs  # the pilot report, as in results/pilot/a7_pilot_logs.md
FRESHLOG_V2=../../freshlog/poc/freshlog/v2_as_run.py python3.11 pipeline/15_systems/test_freshlog_hook.py   # the hook, with the v2 the jobs ran
python3 analysis/false_note_count.py data/a7_runs.tgz   # results/all/false_note_count.txt (see "v2's conflict reply" below)
python3 analysis/pilot_analysis.py results/pilot/pilot_runs_all.tsv data/pilot/run2_logs   # results/pilot/PILOT_TABLES.md
python3 analysis/pilot_draw.py <test parquet>   # results/pilot/pilot_tasks.txt (needs pyarrow). The parquet is
    # data/test-00000-of-00001.parquet of princeton-nlp/SWE-bench_Verified on Hugging Face at revision c104f840
```

The regenerated report differs from the stored one only in the script's checksum, the run time, the run tables' combined checksum (it includes their file paths) and the note under the title, which the stored run passed with `--note`.

The full analysis of all 500 tasks reads the runs in `data/a7_runs.tgz` (4.6 MB, with its checksum in `data/SHA256SUMS`):

```bash
tar -xzf data/a7_runs.tgz -C data          # data/a7/: run tables, per-attempt logs, proxy parameters
python3 analysis/a7_analysis.py --rows data/a7/half_A/rows data/a7/half_B/rows \
    --queue pipeline/16_pilot/a7_queue_A.txt pipeline/16_pilot/a7_queue_B.txt --half all \
    --exclusions data/a7/exclusions.tsv --logs data/a7 \
    --proxy-params data/a7/half_A/proxy_params.tsv data/a7/half_B/proxy_params.tsv --out out/a7_all
```

`out/a7_all_runs.csv` comes out identical to `results/all/a7_all_runs.csv`, byte for byte. The report differs only in the script's checksum, the run time and the two combined checksums of the run tables and proxy parameters, which include their file paths.

Running the jobs themselves needs a GPU cluster: see `pipeline/README.md`.

## The FreshLog code the jobs ran

The jobs unpack `pipeline/15_systems/freshlog-measurement-8bd65c1-freshlog.tar`, which holds FreshLog's `poc/freshlog/` package. In this repository, `freshlog/poc/freshlog/v2_as_run.py` differs from the `v2.py` the jobs ran only in its docstrings and comments, where file paths and names were changed. The code is the same, and `analysis/test_a7_analysis.py` checks this by comparing the two syntax trees. `v2.py` itself has one fix since the runs (below). The jobs' `v2.py` had sha256 `5d49f8e1…`, and `analysis/a7_analysis.py` checks that every A7 log names it. Logs from a new run name the hash of the v2 file it used, so set `V2_SHA256` in `a7_analysis.py` to that hash before you analyse your own runs.

## v2's conflict reply, fixed after the runs

v2's conflict reply could say that the quoted text occurs more than once in the old version when it occurs once (see `../decision-points/README.md`, "A wrong reason in the conflict reply"). In these runs the note appeared in 4 of the 151 conflict replies v2 gave, each in a different run (`results/all/false_note_count.txt`). The logs keep each reply but not the file versions, so whether those 4 quotes repeat is not known. `v2.py` now gives that reason only when the quote repeats. The jobs ran the code kept in `v2_as_run.py`.

## Layout

| Folder | What it holds |
|---|---|
| `plans/` | the frozen analysis plan, with its three amendments |
| `pipeline/` | the HTCondor job files as they ran (`pipeline/README.md`) |
| `analysis/` | `a7_analysis.py`, which computes everything the plan fixes, and its tests. `false_note_count.py` counts the conflict reply's wrong-reason sentence. `pilot_draw.py` drew the pilot's 10 tasks and `pilot_analysis.py` writes its tables. |
| `results/all/` | the analysis of all 500 tasks: the report, one row per run, and the note's count |
| `results/half_A/` | the early analysis of the first 250 tasks |
| `results/pilot/` | the pilot's run tables, its summary and the analysis script's two reports on it |
| `data/a7_runs.tgz` | all 1,500 runs: run tables, per-attempt logs written by FreshLog's hook, and the proxy's request parameters |
| `data/pilot/` | the pilot's per-attempt logs, one per run |

## Limits, stated in the plan

- One seed per task, and runs vary a lot from one try to the next.
- Only search-and-replace edits on the open file are checked. Inserts, new files and shell commands are tracked as new file versions but not checked.
- v2's replies name step numbers that SWE-agent never shows the agent.
- A `run` verdict means v2 found the quoted text in the current file, ignoring trailing spaces. It does not mean the tool's edit succeeded.

## Third-party code and data

SWE-bench Verified (only its task ids and image digests appear here, in the queue files), the recorded configurations of *The Complexity Trap* (Apache-2.0, downloaded by each job from Hugging Face, `JetBrains-Research/the-complexity-trap`), and its SWE-agent fork (MIT, `github.com/JetBrains-Research/the-complexity-trap`, built into the agent container by `pipeline/12_agent_build/`). None of their files are copied here.
