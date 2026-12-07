# Decision-point analysis (task-level intervals)

- samples: `samples_exact.csv.gz` (104,940 rows in the main analysis, model Qwen/Qwen3-32B); cases: `cases.jsonl`
- main-analysis moments: 446 in 238 tasks, of which 445 have samples; sample split at 15 (halves for cross-fitting)
- bootstrap: 10,000 (contrasts) / 2,000 (subgroups) resamples of tasks, seed 0; 95% percentile intervals

## Rates per condition (each moment weighs the same)

| cond | moments | stale_repeat | refresh | fresh_edit |
|---|---|---|---|---|
| A0 | 445 | 16.8% | 12.5% | 26.6% |
| A1 | 445 | 12.5% | 4.7% | 35.0% |
| A2 | 445 | 15.5% | 13.1% | 26.4% |
| A4 | 414 | 8.8% | 1.5% | 25.6% |
| B0 | 445 | 22.0% | 29.4% | 19.9% |
| B1 | 445 | 12.5% | 48.6% | 16.3% |
| B2 | 414 | 12.6% | 1.5% | 22.6% |
| V2 | 445 | 13.2% | 2.5% | 29.3% |

## Paired contrasts (per moment X minus Y, mean over moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 445 | 237 | -4.2 | [-6.4, -2.2] |
| A1 - A0 | refresh | 445 | 237 | -7.8 | [-9.9, -6.0] |
| A1 - A0 | fresh_edit | 445 | 237 | +8.4 | [+5.8, +11.1] |
| B1 - B0 | stale_repeat | 445 | 237 | -9.5 | [-11.4, -7.6] |
| B1 - B0 | refresh | 445 | 237 | +19.2 | [+15.8, +22.6] |
| B1 - B0 | fresh_edit | 445 | 237 | -3.5 | [-5.6, -1.4] |

## Cross-fitted subgroups (classified on one sample half, measured on the other, both ways)

| group | fold sizes | mean size | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | re-check diff | current-anchor diff |
|---|---|---|---|---|---|---|---|---|---|
| A0 >= 40% | 77 / 77 | 77 | 57.2 | A1 | 33.3 | -23.9 | [-31.6, -15.9] | -5.4 | +15.8 |
| A0 >= 40% | 77 / 77 | 77 | 57.2 | A2 | 49.8 | -7.4 | [-12.5, -2.0] | +3.0 | +1.7 |
| A0 >= 40% | 69 / 67 | 68 | 57.2 | A4 | 20.4 | -35.3 | [-42.8, -27.1] | -7.0 | +9.3 |
| A0 < 40% | 368 / 368 | 368 | 8.3 | A1 | 8.2 | -0.1 | [-1.5, +1.5] | -8.3 | +6.9 |
| A0 < 40% | 368 / 368 | 368 | 8.3 | A2 | 8.4 | +0.1 | [-0.9, +1.1] | +0.1 | -0.6 |
| A0 < 40% | 345 / 347 | 346 | 8.3 | A4 | 6.6 | -1.6 | [-3.3, +0.1] | -11.2 | -3.3 |
| B0 >= 20% | 207 / 206 | 206 | 38.7 | B1 | 19.8 | -19.0 | [-22.1, -15.9] | +24.2 | -1.8 |
| B0 >= 20% | 193 / 192 | 192 | 38.7 | B2 | 16.8 | -22.2 | [-26.2, -18.1] | -19.3 | +4.3 |
| B0 < 20% | 238 / 239 | 238 | 7.6 | B1 | 6.3 | -1.3 | [-2.8, +0.1] | +14.8 | -5.0 |
| B0 < 20% | 221 / 222 | 222 | 7.6 | B2 | 8.9 | +1.6 | [-0.5, +3.7] | -34.8 | +1.1 |

Fold sizes are the moments classified into the group in each fold. They differ, so the group is not one fixed set. Subgroup thresholds used: A0:0.4,B0:0.2 (fix them in ANALYSIS_PLAN.md before looking).
