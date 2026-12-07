# Decision-point analysis (task-level intervals)

- samples: `samples.csv.gz` (104,940 rows in the main analysis, model Qwen/Qwen3-32B); cases: `cases.jsonl`
- main-analysis moments: 446 in 238 tasks, of which 445 have samples; sample split at 15 (halves for cross-fitting)
- bootstrap: 10,000 (contrasts) / 2,000 (subgroups) resamples of tasks, seed 0; 95% percentile intervals

## Rates per condition (each moment weighs the same)

| cond | moments | stale_repeat | refresh | fresh_edit |
|---|---|---|---|---|
| A0 | 445 | 16.9% | 12.5% | 26.8% |
| A1 | 445 | 12.7% | 4.7% | 35.5% |
| A2 | 445 | 15.7% | 13.1% | 26.7% |
| A4 | 414 | 8.9% | 1.5% | 26.0% |
| B0 | 445 | 22.1% | 29.4% | 20.0% |
| B1 | 445 | 12.6% | 48.6% | 16.5% |
| B2 | 414 | 12.8% | 1.5% | 22.9% |
| V2 | 445 | 13.2% | 2.5% | 29.6% |

## Paired contrasts (per moment X minus Y, mean over moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 445 | 237 | -4.3 | [-6.4, -2.2] |
| A1 - A0 | refresh | 445 | 237 | -7.8 | [-9.9, -6.0] |
| A1 - A0 | fresh_edit | 445 | 237 | +8.7 | [+6.0, +11.4] |
| B1 - B0 | stale_repeat | 445 | 237 | -9.6 | [-11.5, -7.7] |
| B1 - B0 | refresh | 445 | 237 | +19.2 | [+15.8, +22.6] |
| B1 - B0 | fresh_edit | 445 | 237 | -3.5 | [-5.6, -1.4] |
| A2 - A0 | stale_repeat | 445 | 237 | -1.2 | [-2.6, +0.1] |
| A2 - A0 | refresh | 445 | 237 | +0.6 | [-0.6, +1.8] |
| A2 - A0 | fresh_edit | 445 | 237 | -0.1 | [-1.8, +1.6] |
| A4 - A0 | stale_repeat | 414 | 224 | -7.3 | [-10.0, -4.7] |
| A4 - A0 | refresh | 414 | 224 | -10.5 | [-12.8, -8.3] |
| A4 - A0 | fresh_edit | 414 | 224 | -1.0 | [-4.5, +2.3] |
| B2 - B0 | stale_repeat | 414 | 224 | -9.4 | [-12.2, -6.7] |
| B2 - B0 | refresh | 414 | 224 | -27.6 | [-31.5, -23.8] |
| B2 - B0 | fresh_edit | 414 | 224 | +2.7 | [-0.8, +6.2] |
| A4 - A1 | stale_repeat | 414 | 224 | -3.2 | [-5.3, -1.1] |
| A4 - A1 | refresh | 414 | 224 | -3.3 | [-4.6, -2.0] |
| A4 - A1 | fresh_edit | 414 | 224 | -9.3 | [-12.7, -6.1] |
| B2 - B1 | stale_repeat | 414 | 224 | +0.2 | [-2.5, +2.8] |
| B2 - B1 | refresh | 414 | 224 | -46.3 | [-50.6, -41.9] |
| B2 - B1 | fresh_edit | 414 | 224 | +6.0 | [+2.9, +9.1] |

## Paired contrasts by `dataset`

### dataset = swe_rebench_oh (50 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 49 | 47 | -1.6 | [-3.8, +0.0] |
| A1 - A0 | refresh | 49 | 47 | -1.1 | [-3.0, +0.8] |
| A1 - A0 | fresh_edit | 49 | 47 | +2.2 | [-0.8, +5.5] |
| B1 - B0 | stale_repeat | 49 | 47 | -12.1 | [-16.3, -8.0] |
| B1 - B0 | refresh | 49 | 47 | +27.9 | [+21.2, +34.6] |
| B1 - B0 | fresh_edit | 49 | 47 | -3.7 | [-6.4, -1.1] |
| A2 - A0 | stale_repeat | 49 | 47 | +0.5 | [-0.4, +1.7] |
| A2 - A0 | refresh | 49 | 47 | -0.2 | [-2.1, +1.7] |
| A2 - A0 | fresh_edit | 49 | 47 | -1.4 | [-4.7, +1.6] |
| A4 - A0 | stale_repeat | 49 | 47 | -2.1 | [-5.9, +0.5] |
| A4 - A0 | refresh | 49 | 47 | -2.4 | [-5.0, +0.1] |
| A4 - A0 | fresh_edit | 49 | 47 | -2.6 | [-8.2, +2.8] |
| B2 - B0 | stale_repeat | 49 | 47 | -15.4 | [-22.0, -8.8] |
| B2 - B0 | refresh | 49 | 47 | -21.4 | [-27.4, -15.8] |
| B2 - B0 | fresh_edit | 49 | 47 | +11.2 | [+4.0, +19.0] |
| A4 - A1 | stale_repeat | 49 | 47 | -0.5 | [-2.4, +1.0] |
| A4 - A1 | refresh | 49 | 47 | -1.3 | [-3.5, +0.6] |
| A4 - A1 | fresh_edit | 49 | 47 | -4.8 | [-10.2, +0.4] |
| B2 - B1 | stale_repeat | 49 | 47 | -3.3 | [-8.5, +2.5] |
| B2 - B1 | refresh | 49 | 47 | -49.3 | [-56.7, -41.8] |
| B2 - B1 | fresh_edit | 49 | 47 | +14.8 | [+7.7, +22.7] |

### dataset = swegym_oh (396 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 396 | 190 | -4.6 | [-7.0, -2.3] |
| A1 - A0 | refresh | 396 | 190 | -8.7 | [-11.0, -6.5] |
| A1 - A0 | fresh_edit | 396 | 190 | +9.5 | [+6.5, +12.5] |
| B1 - B0 | stale_repeat | 396 | 190 | -9.2 | [-11.3, -7.2] |
| B1 - B0 | refresh | 396 | 190 | +18.1 | [+14.3, +21.9] |
| B1 - B0 | fresh_edit | 396 | 190 | -3.5 | [-5.8, -1.1] |
| A2 - A0 | stale_repeat | 396 | 190 | -1.4 | [-3.0, +0.0] |
| A2 - A0 | refresh | 396 | 190 | +0.7 | [-0.6, +2.1] |
| A2 - A0 | fresh_edit | 396 | 190 | +0.0 | [-1.8, +1.9] |
| A4 - A0 | stale_repeat | 365 | 177 | -8.0 | [-10.9, -5.1] |
| A4 - A0 | refresh | 365 | 177 | -11.6 | [-14.2, -9.1] |
| A4 - A0 | fresh_edit | 365 | 177 | -0.8 | [-4.6, +3.0] |
| B2 - B0 | stale_repeat | 365 | 177 | -8.6 | [-11.7, -5.7] |
| B2 - B0 | refresh | 365 | 177 | -28.4 | [-32.8, -24.2] |
| B2 - B0 | fresh_edit | 365 | 177 | +1.6 | [-2.2, +5.4] |
| A4 - A1 | stale_repeat | 365 | 177 | -3.5 | [-5.9, -1.1] |
| A4 - A1 | refresh | 365 | 177 | -3.5 | [-5.1, -2.1] |
| A4 - A1 | fresh_edit | 365 | 177 | -9.9 | [-13.7, -6.3] |
| B2 - B1 | stale_repeat | 365 | 177 | +0.6 | [-2.2, +3.5] |
| B2 - B1 | refresh | 365 | 177 | -45.9 | [-50.6, -41.0] |
| B2 - B1 | fresh_edit | 365 | 177 | +4.8 | [+1.5, +8.2] |


## Cross-fitted subgroups (classified on one sample half, measured on the other, both ways)

| group | fold sizes | mean size | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | re-check diff | current-anchor diff |
|---|---|---|---|---|---|---|---|---|---|
| A0 >= 40% | 77 / 79 | 78 | 57.1 | A1 | 33.3 | -23.7 | [-31.3, -15.9] | -5.3 | +15.9 |
| A0 >= 40% | 77 / 79 | 78 | 57.1 | A2 | 49.9 | -7.2 | [-12.2, -2.0] | +3.0 | +1.5 |
| A0 >= 40% | 69 / 69 | 69 | 57.1 | A4 | 20.3 | -35.3 | [-42.8, -27.1] | -6.9 | +9.4 |
| A0 < 40% | 368 / 366 | 367 | 8.4 | A1 | 8.3 | -0.1 | [-1.5, +1.5] | -8.4 | +7.1 |
| A0 < 40% | 368 / 366 | 367 | 8.4 | A2 | 8.4 | +0.1 | [-0.9, +1.1] | +0.1 | -0.4 |
| A0 < 40% | 345 / 345 | 345 | 8.4 | A4 | 6.6 | -1.7 | [-3.3, +0.0] | -11.2 | -3.1 |
| B0 >= 20% | 209 / 208 | 208 | 38.7 | B1 | 19.8 | -18.9 | [-22.0, -15.9] | +24.1 | -1.8 |
| B0 >= 20% | 195 / 194 | 194 | 38.7 | B2 | 17.3 | -21.7 | [-25.9, -17.5] | -19.1 | +4.2 |
| B0 < 20% | 236 / 237 | 236 | 7.6 | B1 | 6.3 | -1.3 | [-2.8, +0.1] | +14.8 | -5.0 |
| B0 < 20% | 219 / 220 | 220 | 7.6 | B2 | 8.8 | +1.5 | [-0.7, +3.6] | -35.1 | +1.4 |

Fold sizes are the moments classified into the group in each fold. They differ, so the group is not one fixed set. Subgroup thresholds used: A0:0.4,B0:0.2 (fix them in ANALYSIS_PLAN.md before looking).
