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
| V2 - B0 | stale_repeat | 445 | 237 | -8.9 | [-11.6, -6.4] |
| V2 - B0 | refresh | 445 | 237 | -26.9 | [-30.7, -23.2] |
| V2 - B0 | fresh_edit | 445 | 237 | +9.6 | [+5.8, +13.3] |
| V2 - B1 | stale_repeat | 445 | 237 | +0.6 | [-1.9, +3.2] |
| V2 - B1 | refresh | 445 | 237 | -46.1 | [-50.3, -41.8] |
| V2 - B1 | fresh_edit | 445 | 237 | +13.1 | [+9.6, +16.7] |

## Paired contrasts by `dataset`

### dataset = swe_rebench_oh (50 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 49 | 47 | -6.2 | [-12.7, +0.3] |
| V2 - B0 | refresh | 49 | 47 | -21.1 | [-26.4, -16.1] |
| V2 - B0 | fresh_edit | 49 | 47 | +3.7 | [-0.9, +8.4] |
| V2 - B1 | stale_repeat | 49 | 47 | +5.9 | [+0.4, +11.6] |
| V2 - B1 | refresh | 49 | 47 | -49.0 | [-56.0, -41.8] |
| V2 - B1 | fresh_edit | 49 | 47 | +7.4 | [+2.4, +12.7] |

### dataset = swegym_oh (396 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 396 | 190 | -9.3 | [-12.1, -6.5] |
| V2 - B0 | refresh | 396 | 190 | -27.6 | [-31.9, -23.6] |
| V2 - B0 | fresh_edit | 396 | 190 | +10.3 | [+6.2, +14.6] |
| V2 - B1 | stale_repeat | 396 | 190 | -0.0 | [-2.8, +2.7] |
| V2 - B1 | refresh | 396 | 190 | -45.7 | [-50.4, -41.0] |
| V2 - B1 | fresh_edit | 396 | 190 | +13.8 | [+9.9, +17.8] |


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
