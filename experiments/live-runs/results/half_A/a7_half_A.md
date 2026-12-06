# A7 analysis: Baseline, R and FreshLog v2 in live SWE-agent runs

- Plan: `plans/ANALYSIS_PLAN_A7.md`. Script: `analysis/a7_analysis.py`, sha256 `6bc0fe0397c59750`, Python 3.14.6, run 2026-12-01 22:27.
- Task set: half A of the A7 order, positions 1−250.
- Order check: the queue files `pipeline/16_pilot/a7_queue_A.txt` (sha256 539318b890ea5314), `pipeline/16_pilot/a7_queue_B.txt` (sha256 ae30c940b122e5d5) list 500 ids in the planned order (sorted ids, then random.Random(0).shuffle).
- Run tables: 250 files (combined sha256 ccfb3acc7307a876), 750 rows for this task set, 0 other rows ignored.
- Per-attempt logs: `data/a7/half_A/logs`, 750 runs, every log recounted to its row.
- Bootstrap: percentile, 10,000 resamples of the tasks, random.Random(0), the same draws for every metric of a task set.

## Setup checks (all passed, no outcomes involved)

- every task of the set has its three runs or a listed exclusion: 250 paired, 0 excluded
- one row per run, every row complete and numeric, an exit status in every run
- proxy requests equal model calls with HTTP 200 throughout (runs ending with exit_context: 1, each with one more request, answered with HTTP 400)
- in_resolve_rate agrees within every task
- Baseline acted on no attempt, R on exactly its reread verdicts, v2 on exactly its non-run verdicts
- stale attempts equal the stale verdict counts, and stale repeats do not exceed them
- every run has one freshlog log naming v2.py 5d49f8e1d945 at 8bd65c1, and its recount equals the run's row
- the queue files `pipeline/16_pilot/a7_queue_A.txt` (sha256 539318b890ea5314), `pipeline/16_pilot/a7_queue_B.txt` (sha256 ae30c940b122e5d5) list 500 ids in the planned order (sorted ids, then random.Random(0).shuffle)

## Tasks

- Paired: 250 tasks, each with one run per system (750 runs).
- Left out after an infrastructure failure: none.
- Resolve-rate comparison: 249 of the 250 paired tasks. Out by the gold-F2P rule: `astropy__astropy-8872`.

## 1. Primary: stale write attempts per run

| System | Runs | Stale write attempts | Mean per run |
|---|---|---|---|
| Baseline | 250 | 99 | 0.396 |
| R | 250 | 226 | 0.904 |
| v2 | 250 | 155 | 0.620 |

**v2 − Baseline: +0.224 [−0.072, +0.584] stale write attempts per run**, paired over 250 tasks.

Secondary contrasts: v2 − R −0.284 [−0.924, +0.280], R − Baseline +0.508 [+0.092, +1.004].

By v2 verdict (descriptive, total and mean per run):

| System | already_applied | clean_merge | conflict |
|---|---|---|---|
| Baseline | 34 (0.136) | 3 (0.012) | 62 (0.248) |
| R | 76 (0.304) | 4 (0.016) | 146 (0.584) |
| v2 | 74 (0.296) | 3 (0.012) | 78 (0.312) |

## 2. Task success: resolve rate (no-loss test, margin 5 points)

| System | Resolved | Adjusted |
|---|---|---|
| Baseline | 57/249 (22.9%) | 57/249 (22.9%) |
| R | 49/249 (19.7%) | 49/249 (19.7%) |
| v2 | 45/249 (18.1%) | 45/249 (18.1%) |

**v2 − Baseline: −4.8 points [−9.6, +0.0]**, paired over 249 tasks. No loss: not shown. The lower end of the interval is −9.64 points, so a loss of up to 9.64 points cannot be ruled out (the margin is 5).

Secondary contrasts: v2 − R −1.6 points [−6.4, +3.2], R − Baseline −3.2 points [−8.0, +2.0].

Sanity check, not a gate: Baseline resolved 22.9% of these tasks, against the Complexity Trap's 15% for this configuration on all 500.

## 3. Secondary metrics (mean per run, contrasts paired by task)

| Metric | Baseline | R | v2 | v2 − Baseline | v2 − R | R − Baseline |
|---|---|---|---|---|---|---|
| Stale repeats | 0.100 | 0.604 | 0.212 | +0.112 [−0.056, +0.344] | −0.392 [−0.928, +0.052] | +0.504 [+0.140, +0.952] |
| Duplicates that ran | 0.236 | 0.768 | 0.000 | −0.236 [−0.376, −0.120] | −0.768 [−1.332, −0.320] | +0.532 [+0.088, +1.096] |
| Steps | 58.7 | 64.9 | 64.9 | +6.2 [−3.6, +16.3] | +0.0 [−9.9, +10.1] | +6.3 [−2.3, +14.9] |
| Model calls | 58.6 | 64.8 | 64.8 | +6.2 [−3.6, +16.3] | +0.0 [−9.9, +10.2] | +6.2 [−2.3, +14.9] |
| Input tokens (raw + cached) | 862,027 | 930,275 | 992,931 | +130,905 [−104,599, +369,628] | +62,656 [−158,650, +292,307] | +68,249 [−125,665, +261,800] |
| Output tokens | 5,701 | 6,737 | 7,279 | +1,578 [−224, +3,698] | +542 [−1,471, +2,924] | +1,036 [−337, +2,457] |
| Wall time (s) | 322.1 | 359.8 | 378.2 | +56.1 [−13.4, +131.2] | +18.4 [−53.0, +96.1] | +37.7 [−17.4, +94.8] |
| Edit attempts | 13.46 | 18.77 | 16.99 | +3.54 [−0.37, +7.68] | −1.78 [−7.33, +3.74] | +5.32 [+1.36, +9.43] |
| Attempts the system acted on | 0.00 | 3.53 | 3.63 | +3.63 [+2.78, +4.57] | +0.10 [−1.19, +1.36] | +3.53 [+2.63, +4.53] |

Totals and medians (descriptive):

| Metric | Baseline | R | v2 |
|---|---|---|---|
| Stale write attempts | 99 in 250 runs | 226 in 250 runs | 155 in 250 runs |
| Stale repeats | 25 in 250 runs | 151 in 250 runs | 53 in 250 runs |
| Duplicates that ran | 59 in 250 runs | 192 in 250 runs | 0 in 250 runs |
| Steps | median 29.5, total 14,666 | median 33.0, total 16,231 | median 34.0, total 16,221 |
| Model calls | median 29.5, total 14,644 | median 33.0, total 16,206 | median 33.5, total 16,206 |
| Input tokens (raw + cached) | median 252,164, total 215,506,700 | median 249,302, total 232,568,861 | median 277,335, total 248,232,857 |
| Output tokens | median 2,134, total 1,425,145 | median 2,462, total 1,684,202 | median 2,262, total 1,819,679 |
| Wall time (s) | median 125.5, total 80,527 | median 130.0, total 89,956 | median 147.5, total 94,550 |
| Edit attempts | 3,364 in 250 runs | 4,693 in 250 runs | 4,248 in 250 runs |
| Attempts the system acted on | 0 in 250 runs | 883 in 250 runs | 907 in 250 runs |

## 4. Where R's and v2's replies differ (descriptive)

Attempts whose v2 verdict is already_applied, clean_merge, conflict or duplicate.

| System | Attempts | Runs with any | Mean per run |
|---|---|---|---|
| Baseline | 158 | 46/250 (18.4%) | 0.632 |
| R | 418 | 53/250 (21.2%) | 1.672 |
| v2 | 294 | 62/250 (24.8%) | 1.176 |

The next edit attempt on the same file in the run:

| System | Attempts | Same quoted text again | Current-anchor edit | Another failed edit | None before the run ends |
|---|---|---|---|---|---|
| Baseline | 158 | 23/158 (14.6%) | 101/158 (63.9%) | 27/158 (17.1%) | 7/158 (4.4%) |
| R | 418 | 156/418 (37.3%) | 204/418 (48.8%) | 48/418 (11.5%) | 10/418 (2.4%) |
| v2 | 294 | 60/294 (20.4%) | 180/294 (61.2%) | 39/294 (13.3%) | 15/294 (5.1%) |

By the attempt's verdict:

| System | Verdict | Attempts | Same quoted text again | Current-anchor edit | Another failed edit | None before the run ends |
|---|---|---|---|---|---|---|
| Baseline | already_applied | 34 | 2 | 22 | 7 | 3 |
| Baseline | clean_merge | 3 | 0 | 1 | 2 | 0 |
| Baseline | conflict | 62 | 9 | 36 | 14 | 3 |
| Baseline | duplicate | 59 | 12 | 42 | 4 | 1 |
| R | already_applied | 76 | 24 | 35 | 13 | 4 |
| R | clean_merge | 4 | 1 | 1 | 2 | 0 |
| R | conflict | 146 | 63 | 70 | 11 | 2 |
| R | duplicate | 192 | 68 | 98 | 22 | 4 |
| v2 | already_applied | 74 | 19 | 41 | 9 | 5 |
| v2 | clean_merge | 3 | 1 | 2 | 0 | 0 |
| v2 | conflict | 78 | 9 | 54 | 12 | 3 |
| v2 | duplicate | 139 | 31 | 83 | 18 | 7 |

Verdicts of the attempts counted as another failed edit: Baseline already_applied 6, Baseline conflict 7, Baseline duplicate 1, Baseline not_stale 13, R already_applied 4, R conflict 5, R duplicate 16, R not_stale 23, v2 already_applied 6, v2 conflict 2, v2 duplicate 4, v2 not_stale 27.

## 5. Exit status (runs per system)

| Exit status | Baseline | R | v2 |
|---|---|---|---|
| exit_command | 0 | 1 | 1 |
| exit_cost | 0 | 0 | 1 |
| exit_format | 8 | 8 | 4 |
| submitted | 206 | 204 | 212 |
| submitted (exit_command_timeout) | 9 | 2 | 4 |
| submitted (exit_context) | 0 | 1 | 1 |
| submitted (exit_cost) | 13 | 17 | 16 |
| submitted (exit_error) | 0 | 1 | 1 |
| submitted (exit_format) | 14 | 16 | 10 |

Runs whose last request got HTTP 400 because the prompt outgrew the context: Baseline 0, R 1, v2 0.

## 6. What would count (plan, section 8, applied as written)

- **v2 helps (primary):** no. v2 − Baseline +0.224 [−0.072, +0.584] stale write attempts per run. It needs the estimate and the whole interval below 0.
- **Versioning adds beyond re-reading:** no. v2 − R −0.284 [−0.924, +0.280]. It needs the estimate and the whole interval below 0.
- **Re-reading is enough:** no. R − Baseline +0.508 [+0.092, +1.004], which needs the estimate and the whole interval below 0, and the v2 − R interval includes 0.
- **No loss:** not shown. The lower end of the interval is −9.64 points, so a loss of up to 9.64 points cannot be ruled out (the margin is 5).
