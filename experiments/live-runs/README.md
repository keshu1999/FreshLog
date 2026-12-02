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

The analysis plan was fixed before the first job: `plans/ANALYSIS_PLAN_A7.md`. It has one amendment, written before any analysis.

- **Primary measure:** stale write attempts per run, v2 minus Baseline, paired by task.
- **Safety check:** v2 should not lower the share of solved tasks by more than 5 points.
- **Other comparisons:** v2 minus R (what the version history adds beyond re-reading) and R minus Baseline.
- **Expected in advance:** Qwen spends only 2.8–4.2% of its steps in stale-failure spans, so an effect should show in stale attempts, not in solved tasks.

## Status

All 500 tasks were submitted (1,500 runs), in two halves of 250 in a fixed random order. The results will be added here after the setup check of each half. The pilot below is not part of them.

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
FRESHLOG_V2=../../freshlog/poc/freshlog/v2.py python3.11 pipeline/15_systems/test_freshlog_hook.py   # the hook
```

The regenerated report differs from the stored one only in the script's checksum, the run time, the run tables' combined checksum (it includes their file paths) and the note under the title, which the stored run passed with `--note`.

Running the jobs themselves needs a GPU cluster: see `pipeline/README.md`.

## The FreshLog code the jobs ran

The jobs unpack `pipeline/15_systems/freshlog-measurement-8bd65c1-freshlog.tar`, which holds FreshLog's `poc/freshlog/` package. In this copy, `v2.py` differs from the file the jobs ran only in its docstrings and comments, where file paths and names were changed. The code is the same, and `analysis/test_a7_analysis.py` checks this by comparing the two syntax trees. The jobs' `v2.py` had sha256 `5d49f8e1…`, and `analysis/a7_analysis.py` checks that every A7 log names it. Logs from a new run with this copy name this copy's hash instead, so set `V2_SHA256` in `a7_analysis.py` to that hash before you analyse your own runs.

## Layout

| Folder | What it holds |
|---|---|
| `plans/` | the frozen analysis plan, with its amendment |
| `pipeline/` | the HTCondor job files as they ran (`pipeline/README.md`) |
| `analysis/` | `a7_analysis.py`, which computes everything the plan fixes, and its tests |
| `results/pilot/` | the pilot's run tables, its summary and the analysis script's two reports on it |
| `data/pilot/` | the pilot's per-attempt logs, one per run, written by FreshLog's hook |

## Limits, stated in the plan

- One seed per task, and runs vary a lot from one try to the next.
- Only search-and-replace edits on the open file are checked. Inserts, new files and shell commands are tracked as new file versions but not checked.
- v2's replies name step numbers that SWE-agent never shows the agent.
- A `run` verdict means v2 found the quoted text in the current file, ignoring trailing spaces. It does not mean the tool's edit succeeded.

## Third-party code and data

SWE-bench Verified (only its task ids and image digests appear here, in the queue files), the recorded configurations of *The Complexity Trap* (Apache-2.0, downloaded by each job from Hugging Face, `JetBrains-Research/the-complexity-trap`), and its SWE-agent fork (MIT, `github.com/JetBrains-Research/the-complexity-trap`, built into the agent container by `pipeline/12_agent_build/`). None of their files are copied here.
