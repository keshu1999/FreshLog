# A7 analysis: Baseline, R and FreshLog v2 in live SWE-agent runs

**The plan's pre-A7 run of the script on the A6 pilot's 30 runs and their committed freshlog logs (data/pilot/run2_logs). Not A7 results.**

- Plan: `plans/ANALYSIS_PLAN_A7.md`. Script: `analysis/a7_analysis.py`, sha256 `6bc0fe0397c59750`, Python 3.14.6, run 2026-11-30 21:09.
- Task set: the explicit list `results/pilot/pilot_tasks.txt` (10 tasks, sha256 23d612c010b1e2d0).
- Order check: none (an explicit task list).
- Run tables: `results/pilot/pilot_runs_all.tsv` (combined sha256 f4711c43a406e7d9), 30 rows for this task set, 0 other rows ignored.
- Per-attempt logs: `data/pilot/run2_logs`, 30 runs, every log recounted to its row.
- Bootstrap: percentile, 10,000 resamples of the tasks, random.Random(0), the same draws for every metric of a task set.

## Setup checks (all passed, no outcomes involved)

- every task of the set has its three runs or a listed exclusion: 10 paired, 0 excluded
- one row per run, every row complete and numeric, an exit status in every run
- proxy requests equal model calls with HTTP 200 throughout
- in_resolve_rate agrees within every task
- Baseline acted on no attempt, R on exactly its reread verdicts, v2 on exactly its non-run verdicts
- stale attempts equal the stale verdict counts, and stale repeats do not exceed them
- every run has one freshlog log naming v2.py 5d49f8e1d945 at 8bd65c1, and its recount equals the run's row
- explicit task list, no order check

## Tasks

- Paired: 10 tasks, each with one run per system (30 runs).
- Left out after an infrastructure failure: none.
- Resolve-rate comparison: 9 of the 10 paired tasks. Out by the gold-F2P rule: `astropy__astropy-8707`.

## 1. Primary: stale write attempts per run

| System | Runs | Stale write attempts | Mean per run |
|---|---|---|---|
| Baseline | 10 | 2 | 0.200 |
| R | 10 | 2 | 0.200 |
| v2 | 10 | 2 | 0.200 |

**v2 − Baseline: +0.000 [−0.400, +0.400] stale write attempts per run**, paired over 10 tasks.

Secondary contrasts: v2 − R +0.000 [−0.300, +0.300], R − Baseline +0.000 [−0.400, +0.500].

By v2 verdict (descriptive, total and mean per run):

| System | already_applied | clean_merge | conflict |
|---|---|---|---|
| Baseline | 1 (0.100) | 0 (0.000) | 1 (0.100) |
| R | 1 (0.100) | 0 (0.000) | 1 (0.100) |
| v2 | 1 (0.100) | 0 (0.000) | 1 (0.100) |

## 2. Task success: resolve rate (no-loss test, margin 5 points)

| System | Resolved | Adjusted |
|---|---|---|
| Baseline | 2/9 (22.2%) | 2/9 (22.2%) |
| R | 2/9 (22.2%) | 2/9 (22.2%) |
| v2 | 2/9 (22.2%) | 2/9 (22.2%) |

**v2 − Baseline: +0.0 points [−33.3, +33.3]**, paired over 9 tasks. No loss: not shown. The lower end of the interval is −33.33 points, so a loss of up to 33.33 points cannot be ruled out (the margin is 5).

Secondary contrasts: v2 − R +0.0 points [+0.0, +0.0], R − Baseline +0.0 points [−33.3, +33.3].

Sanity check, not a gate: Baseline resolved 22.2% of these tasks, against the Complexity Trap's 15% for this configuration on all 500.

## 3. Secondary metrics (mean per run, contrasts paired by task)

| Metric | Baseline | R | v2 | v2 − Baseline | v2 − R | R − Baseline |
|---|---|---|---|---|---|---|
| Stale repeats | 0.000 | 0.100 | 0.000 | +0.000 [+0.000, +0.000] | −0.100 [−0.300, +0.000] | +0.100 [+0.000, +0.300] |
| Duplicates that ran | 0.100 | 0.000 | 0.000 | −0.100 [−0.300, +0.000] | +0.000 [+0.000, +0.000] | −0.100 [−0.300, +0.000] |
| Steps | 48.8 | 56.2 | 35.9 | −12.9 [−36.9, +7.1] | −20.3 [−50.3, +5.6] | +7.4 [−33.2, +51.8] |
| Model calls | 48.7 | 56.2 | 35.8 | −12.9 [−36.9, +7.2] | −20.4 [−50.3, +5.5] | +7.5 [−33.1, +51.9] |
| Input tokens (raw + cached) | 636,286 | 902,457 | 454,891 | −181,395 [−470,942, +69,412] | −447,566 [−948,433, −7,606] | +266,171 [−354,474, +936,088] |
| Output tokens | 3,647 | 4,921 | 2,785 | −862 [−2,173, +647] | −2,136 [−4,912, +380] | +1,274 [−1,886, +4,859] |
| Wall time (s) | 277.5 | 291.3 | 201.7 | −75.8 [−178.0, +26.0] | −89.6 [−220.4, +27.9] | +13.8 [−156.9, +198.1] |
| Edit attempts | 12.30 | 9.90 | 6.60 | −5.70 [−12.90, +1.20] | −3.30 [−8.00, +1.00] | −2.40 [−10.20, +6.70] |
| Attempts the system acted on | 0.00 | 2.40 | 2.00 | +2.00 [+0.90, +3.20] | −0.40 [−2.30, +1.20] | +2.40 [+0.70, +4.70] |

Totals and medians (descriptive):

| Metric | Baseline | R | v2 |
|---|---|---|---|
| Stale write attempts | 2 in 10 runs | 2 in 10 runs | 2 in 10 runs |
| Stale repeats | 0 in 10 runs | 1 in 10 runs | 0 in 10 runs |
| Duplicates that ran | 1 in 10 runs | 0 in 10 runs | 0 in 10 runs |
| Steps | median 37.0, total 488 | median 29.5, total 562 | median 29.5, total 359 |
| Model calls | median 37.0, total 487 | median 29.5, total 562 | median 29.5, total 358 |
| Input tokens (raw + cached) | median 430,078, total 6,362,858 | median 375,344, total 9,024,569 | median 238,296, total 4,548,912 |
| Output tokens | median 3,428, total 36,466 | median 2,012, total 49,210 | median 2,342, total 27,847 |
| Wall time (s) | median 224.5, total 2,775 | median 150.5, total 2,913 | median 122.0, total 2,017 |
| Edit attempts | 123 in 10 runs | 99 in 10 runs | 66 in 10 runs |
| Attempts the system acted on | 0 in 10 runs | 24 in 10 runs | 20 in 10 runs |

## 4. Where R's and v2's replies differ (descriptive)

Attempts whose v2 verdict is already_applied, clean_merge, conflict or duplicate.

| System | Attempts | Runs with any | Mean per run |
|---|---|---|---|
| Baseline | 3 | 2/10 (20.0%) | 0.300 |
| R | 2 | 1/10 (10.0%) | 0.200 |
| v2 | 3 | 3/10 (30.0%) | 0.300 |

The next edit attempt on the same file in the run:

| System | Attempts | Same quoted text again | Current-anchor edit | Another failed edit | None before the run ends |
|---|---|---|---|---|---|
| Baseline | 3 | 0/3 (0.0%) | 3/3 (100.0%) | 0/3 (0.0%) | 0/3 (0.0%) |
| R | 2 | 0/2 (0.0%) | 2/2 (100.0%) | 0/2 (0.0%) | 0/2 (0.0%) |
| v2 | 3 | 0/3 (0.0%) | 3/3 (100.0%) | 0/3 (0.0%) | 0/3 (0.0%) |

By the attempt's verdict:

| System | Verdict | Attempts | Same quoted text again | Current-anchor edit | Another failed edit | None before the run ends |
|---|---|---|---|---|---|---|
| Baseline | already_applied | 1 | 0 | 1 | 0 | 0 |
| Baseline | conflict | 1 | 0 | 1 | 0 | 0 |
| Baseline | duplicate | 1 | 0 | 1 | 0 | 0 |
| R | already_applied | 1 | 0 | 1 | 0 | 0 |
| R | conflict | 1 | 0 | 1 | 0 | 0 |
| v2 | already_applied | 1 | 0 | 1 | 0 | 0 |
| v2 | conflict | 1 | 0 | 1 | 0 | 0 |
| v2 | duplicate | 1 | 0 | 1 | 0 | 0 |

## 5. Exit status (runs per system)

| Exit status | Baseline | R | v2 |
|---|---|---|---|
| exit_format | 0 | 0 | 1 |
| submitted | 9 | 10 | 9 |
| submitted (exit_format) | 1 | 0 | 0 |

## 6. What would count (plan, section 8, applied as written)

- **v2 helps (primary):** no. v2 − Baseline +0.000 [−0.400, +0.400] stale write attempts per run. It needs the estimate and the whole interval below 0.
- **Versioning adds beyond re-reading:** no. v2 − R +0.000 [−0.300, +0.300]. It needs the estimate and the whole interval below 0.
- **Re-reading is enough:** no. R − Baseline +0.000 [−0.400, +0.500], which needs the estimate and the whole interval below 0, and the v2 − R interval includes 0.
- **No loss:** not shown. The lower end of the interval is −33.33 points, so a loss of up to 33.33 points cannot be ruled out (the margin is 5).

*The plan's pre-A7 run of the script on the A6 pilot's 30 runs and their committed freshlog logs (data/pilot/run2_logs). Not A7 results.*
