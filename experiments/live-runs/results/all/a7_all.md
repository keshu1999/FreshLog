# A7 analysis: Baseline, R and FreshLog v2 in live SWE-agent runs

- Plan: `plans/ANALYSIS_PLAN_A7.md`. Script: `analysis/a7_analysis.py`, sha256 `0f52ab32d12fbdd7`, Python 3.14.6, run 2026-12-02 20:45.
- Task set: all 500 tasks of the A7 order.
- Order check: the queue files `pipeline/16_pilot/a7_queue_A.txt` (sha256 539318b890ea5314), `pipeline/16_pilot/a7_queue_B.txt` (sha256 ae30c940b122e5d5) list 500 ids in the planned order (sorted ids, then random.Random(0).shuffle).
- Run tables: 500 files (combined sha256 ad8ec6a67c58a696), 1500 rows for this task set, 0 other rows ignored.
- Per-attempt logs: `data/a7`, 1500 runs, every log recounted to its row.
- Proxy parameters: `data/a7/half_A/proxy_params.tsv`, `data/a7/half_B/proxy_params.tsv` (combined sha256 52ffc92a1bed8bd5), read for client_no_reply only.
- Bootstrap: percentile, 10,000 resamples of the tasks, random.Random(0), the same draws for every metric of a task set.

## Setup checks (all passed, no outcomes involved)

- every task of the set has its three runs or a listed exclusion: 500 paired, 0 excluded
- one row per run, every row complete and numeric, an exit status in every run
- proxy requests equal model calls with HTTP 200 throughout (runs ending with exit_context: 2, each with one more request, answered with HTTP 400, and runs stopped by the time limit with a request in flight: 1, each with one more request, logged as HTTP 502, and runs with a client-timeout retry: 1, with 1 more request than model calls in all, each answered with HTTP 200 and logged by the proxy as not received by the agent)
- runs stopped by the per-run time limit (exit status time_limit, plan amendment of Dec 2): 1, each with an empty patch
- in_resolve_rate agrees within every task
- Baseline acted on no attempt, R on exactly its reread verdicts, v2 on exactly its non-run verdicts
- stale attempts equal the stale verdict counts, and stale repeats do not exceed them
- every run has one freshlog log naming v2.py 5d49f8e1d945 at 8bd65c1, and its recount equals the run's row
- the queue files `pipeline/16_pilot/a7_queue_A.txt` (sha256 539318b890ea5314), `pipeline/16_pilot/a7_queue_B.txt` (sha256 ae30c940b122e5d5) list 500 ids in the planned order (sorted ids, then random.Random(0).shuffle)

## Tasks

- Paired: 500 tasks, each with one run per system (1500 runs).
- Left out after an infrastructure failure: none.
- Resolve-rate comparison: 497 of the 500 paired tasks. Out by the gold-F2P rule: `astropy__astropy-8707`, `astropy__astropy-8872`, `psf__requests-2317`.

## 1. Primary: stale write attempts per run

| System | Runs | Stale write attempts | Mean per run |
|---|---|---|---|
| Baseline | 500 | 237 | 0.474 |
| R | 500 | 489 | 0.978 |
| v2 | 500 | 297 | 0.594 |

**v2 − Baseline: +0.120 [−0.076, +0.332] stale write attempts per run**, paired over 500 tasks.

Secondary contrasts: v2 − R −0.384 [−1.078, +0.132], R − Baseline +0.504 [+0.018, +1.192].

By v2 verdict (descriptive, total and mean per run):

| System | already_applied | clean_merge | conflict |
|---|---|---|---|
| Baseline | 93 (0.186) | 5 (0.010) | 139 (0.278) |
| R | 180 (0.360) | 12 (0.024) | 297 (0.594) |
| v2 | 138 (0.276) | 8 (0.016) | 151 (0.302) |

## 2. Task success: resolve rate (no-loss test, margin 5 points)

| System | Resolved | Adjusted |
|---|---|---|
| Baseline | 106/497 (21.3%) | 107/497 (21.5%) |
| R | 86/497 (17.3%) | 87/497 (17.5%) |
| v2 | 82/497 (16.5%) | 82/497 (16.5%) |

**v2 − Baseline: −4.8 points [−8.2, −1.6]**, paired over 497 tasks. No loss: not shown. The lower end of the interval is −8.25 points, so a loss of up to 8.25 points cannot be ruled out (the margin is 5).

Secondary contrasts: v2 − R −0.8 points [−3.8, +2.2], R − Baseline −4.0 points [−7.4, −0.6].

Sanity check, not a gate: Baseline resolved 21.3% of these tasks, against the Complexity Trap's 15% for this configuration on all 500.

## 3. Secondary metrics (mean per run, contrasts paired by task)

| Metric | Baseline | R | v2 | v2 − Baseline | v2 − R | R − Baseline |
|---|---|---|---|---|---|---|
| Stale repeats | 0.138 | 0.664 | 0.166 | +0.028 [−0.074, +0.154] | −0.498 [−1.176, −0.036] | +0.526 [+0.088, +1.188] |
| Duplicates that ran | 0.480 | 0.694 | 0.000 | −0.480 [−0.810, −0.252] | −0.694 [−1.112, −0.362] | +0.214 [−0.250, +0.694] |
| Steps | 62.5 | 65.9 | 66.9 | +4.4 [−2.3, +11.3] | +1.0 [−5.9, +8.3] | +3.4 [−3.4, +10.4] |
| Model calls | 62.4 | 65.8 | 66.8 | +4.4 [−2.3, +11.3] | +1.0 [−5.9, +8.3] | +3.4 [−3.4, +10.4] |
| Input tokens (raw + cached) | 947,922 | 983,408 | 1,032,491 | +84,569 [−75,796, +248,011] | +49,083 [−108,136, +213,741] | +35,486 [−118,722, +194,046] |
| Output tokens | 6,458 | 6,524 | 8,098 | +1,639 [−102, +3,432] | +1,574 [+189, +3,152] | +66 [−1,274, +1,286] |
| Wall time (s) | 368.2 | 370.4 | 428.7 | +60.5 [+0.4, +121.9] | +58.3 [+7.3, +112.2] | +2.1 [−46.7, +51.2] |
| Edit attempts | 14.83 | 18.17 | 18.02 | +3.19 [+0.33, +6.19] | −0.15 [−3.71, +3.59] | +3.34 [+0.27, +6.42] |
| Attempts the system acted on | 0.00 | 3.81 | 4.00 | +4.00 [+3.33, +4.75] | +0.19 [−0.93, +1.24] | +3.81 [+2.90, +4.93] |

Totals and medians (descriptive):

| Metric | Baseline | R | v2 |
|---|---|---|---|
| Stale write attempts | 237 in 500 runs | 489 in 500 runs | 297 in 500 runs |
| Stale repeats | 69 in 500 runs | 332 in 500 runs | 83 in 500 runs |
| Duplicates that ran | 240 in 500 runs | 347 in 500 runs | 0 in 500 runs |
| Steps | median 30.0, total 31,234 | median 36.0, total 32,931 | median 34.5, total 33,445 |
| Model calls | median 30.0, total 31,191 | median 35.5, total 32,888 | median 34.5, total 33,407 |
| Input tokens (raw + cached) | median 275,440, total 473,960,970 | median 299,743, total 491,704,041 | median 290,640, total 516,245,311 |
| Output tokens | median 2,464, total 3,229,239 | median 2,462, total 3,262,000 | median 2,751, total 4,048,851 |
| Wall time (s) | median 140.5, total 184,124 | median 144.5, total 185,199 | median 162.5, total 214,367 |
| Edit attempts | 7,417 in 500 runs | 9,086 in 500 runs | 9,010 in 500 runs |
| Attempts the system acted on | 0 in 500 runs | 1,905 in 500 runs | 2,001 in 500 runs |

## 4. Where R's and v2's replies differ (descriptive)

Attempts whose v2 verdict is already_applied, clean_merge, conflict or duplicate.

| System | Attempts | Runs with any | Mean per run |
|---|---|---|---|
| Baseline | 477 | 102/500 (20.4%) | 0.954 |
| R | 836 | 98/500 (19.6%) | 1.672 |
| v2 | 544 | 125/500 (25.0%) | 1.088 |

The next edit attempt on the same file in the run:

| System | Attempts | Same quoted text again | Current-anchor edit | Another failed edit | None before the run ends |
|---|---|---|---|---|---|
| Baseline | 477 | 157/477 (32.9%) | 233/477 (48.8%) | 69/477 (14.5%) | 18/477 (3.8%) |
| R | 836 | 399/836 (47.7%) | 334/836 (40.0%) | 84/836 (10.0%) | 19/836 (2.3%) |
| v2 | 544 | 96/544 (17.6%) | 334/544 (61.4%) | 85/544 (15.6%) | 29/544 (5.3%) |

By the attempt's verdict:

| System | Verdict | Attempts | Same quoted text again | Current-anchor edit | Another failed edit | None before the run ends |
|---|---|---|---|---|---|---|
| Baseline | already_applied | 93 | 20 | 48 | 19 | 6 |
| Baseline | clean_merge | 5 | 0 | 3 | 2 | 0 |
| Baseline | conflict | 139 | 15 | 84 | 34 | 6 |
| Baseline | duplicate | 240 | 122 | 98 | 14 | 6 |
| R | already_applied | 180 | 98 | 57 | 19 | 6 |
| R | clean_merge | 12 | 1 | 7 | 4 | 0 |
| R | conflict | 297 | 139 | 126 | 29 | 3 |
| R | duplicate | 347 | 161 | 144 | 32 | 10 |
| v2 | already_applied | 138 | 22 | 82 | 21 | 13 |
| v2 | clean_merge | 8 | 1 | 6 | 1 | 0 |
| v2 | conflict | 151 | 18 | 100 | 26 | 7 |
| v2 | duplicate | 247 | 55 | 146 | 37 | 9 |

Verdicts of the attempts counted as another failed edit: Baseline already_applied 11, Baseline conflict 12, Baseline duplicate 3, Baseline not_stale 43, R already_applied 8, R clean_merge 3, R conflict 13, R duplicate 19, R not_stale 41, v2 already_applied 8, v2 conflict 9, v2 duplicate 11, v2 not_stale 57.

## 5. Exit status (runs per system)

| Exit status | Baseline | R | v2 |
|---|---|---|---|
| exit_command | 0 | 1 | 2 |
| exit_cost | 1 | 0 | 1 |
| exit_format | 15 | 14 | 11 |
| submitted | 406 | 416 | 415 |
| submitted (exit_command_timeout) | 19 | 4 | 10 |
| submitted (exit_context) | 1 | 1 | 3 |
| submitted (exit_cost) | 29 | 35 | 32 |
| submitted (exit_error) | 1 | 1 | 2 |
| submitted (exit_format) | 27 | 28 | 24 |
| time_limit | 1 | 0 | 0 |

Runs whose last request got HTTP 400 because the prompt outgrew the context: Baseline 1, R 1, v2 0.

Runs stopped by pilot.sh's per-run time limit (exit status time_limit, plan amendment of Dec 2): Baseline 1, R 0, v2 0. Each is kept as a model outcome and counts as not resolved, and its counts cover the steps it ran.

## 6. What would count (plan, section 8, applied as written)

- **v2 helps (primary):** no. v2 − Baseline +0.120 [−0.076, +0.332] stale write attempts per run. It needs the estimate and the whole interval below 0.
- **Versioning adds beyond re-reading:** no. v2 − R −0.384 [−1.078, +0.132]. It needs the estimate and the whole interval below 0.
- **Re-reading is enough:** no. R − Baseline +0.504 [+0.018, +1.192], which needs the estimate and the whole interval below 0, and the v2 − R interval includes 0.
- **No loss:** not shown. The lower end of the interval is −8.25 points, so a loss of up to 8.25 points cannot be ruled out (the margin is 5).
