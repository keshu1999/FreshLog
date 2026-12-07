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

## Paired contrasts by `attempt_index`

### attempt_index = 1 (253 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 252 | 237 | -1.4 | [-3.3, +0.5] |
| A1 - A0 | refresh | 252 | 237 | -6.8 | [-9.1, -4.6] |
| A1 - A0 | fresh_edit | 252 | 237 | +7.6 | [+4.7, +10.6] |
| B1 - B0 | stale_repeat | 252 | 237 | -9.9 | [-12.3, -7.5] |
| B1 - B0 | refresh | 252 | 237 | +18.6 | [+14.4, +22.6] |
| B1 - B0 | fresh_edit | 252 | 237 | -3.2 | [-5.6, -0.9] |
| A2 - A0 | stale_repeat | 252 | 237 | +0.1 | [-1.3, +1.6] |
| A2 - A0 | refresh | 252 | 237 | +0.2 | [-1.5, +1.9] |
| A2 - A0 | fresh_edit | 252 | 237 | -0.9 | [-2.8, +1.0] |
| A4 - A0 | stale_repeat | 236 | 224 | -3.1 | [-5.6, -0.6] |
| A4 - A0 | refresh | 236 | 224 | -8.1 | [-10.6, -5.9] |
| A4 - A0 | fresh_edit | 236 | 224 | -0.9 | [-4.8, +3.0] |
| B2 - B0 | stale_repeat | 236 | 224 | -11.2 | [-14.5, -8.0] |
| B2 - B0 | refresh | 236 | 224 | -25.8 | [-29.4, -22.2] |
| B2 - B0 | fresh_edit | 236 | 224 | +3.3 | [-0.8, +7.4] |
| A4 - A1 | stale_repeat | 236 | 224 | -1.2 | [-3.1, +0.6] |
| A4 - A1 | refresh | 236 | 224 | -1.9 | [-3.0, -0.9] |
| A4 - A1 | fresh_edit | 236 | 224 | -8.4 | [-12.0, -4.9] |
| B2 - B1 | stale_repeat | 236 | 224 | -1.3 | [-4.2, +1.6] |
| B2 - B1 | refresh | 236 | 224 | -44.2 | [-48.3, -40.0] |
| B2 - B1 | fresh_edit | 236 | 224 | +6.4 | [+2.7, +10.4] |

### attempt_index = 2 (99 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 99 | 94 | -9.0 | [-13.9, -4.4] |
| A1 - A0 | refresh | 99 | 94 | -10.7 | [-15.2, -6.6] |
| A1 - A0 | fresh_edit | 99 | 94 | +10.4 | [+5.2, +15.8] |
| B1 - B0 | stale_repeat | 99 | 94 | -8.7 | [-12.2, -5.0] |
| B1 - B0 | refresh | 99 | 94 | +18.5 | [+12.4, +24.3] |
| B1 - B0 | fresh_edit | 99 | 94 | -2.5 | [-6.1, +1.0] |
| A2 - A0 | stale_repeat | 99 | 94 | -4.5 | [-7.8, -1.5] |
| A2 - A0 | refresh | 99 | 94 | -0.1 | [-2.9, +2.7] |
| A2 - A0 | fresh_edit | 99 | 94 | +3.0 | [-0.5, +6.7] |
| A4 - A0 | stale_repeat | 91 | 88 | -11.7 | [-16.1, -7.6] |
| A4 - A0 | refresh | 91 | 88 | -16.8 | [-22.2, -11.9] |
| A4 - A0 | fresh_edit | 91 | 88 | -1.8 | [-8.7, +4.9] |
| B2 - B0 | stale_repeat | 91 | 88 | -7.3 | [-12.2, -2.7] |
| B2 - B0 | refresh | 91 | 88 | -31.5 | [-37.6, -25.6] |
| B2 - B0 | fresh_edit | 91 | 88 | +4.0 | [-1.7, +10.0] |
| A4 - A1 | stale_repeat | 91 | 88 | -3.2 | [-7.2, +0.9] |
| A4 - A1 | refresh | 91 | 88 | -6.5 | [-10.5, -3.1] |
| A4 - A1 | fresh_edit | 91 | 88 | -11.8 | [-18.8, -4.8] |
| B2 - B1 | stale_repeat | 91 | 88 | +1.3 | [-3.7, +6.1] |
| B2 - B1 | refresh | 91 | 88 | -49.0 | [-56.5, -41.6] |
| B2 - B1 | fresh_edit | 91 | 88 | +6.6 | [+0.9, +12.6] |

### attempt_index = 3 (52 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 52 | 50 | -4.8 | [-10.8, +0.7] |
| A1 - A0 | refresh | 52 | 50 | -9.1 | [-13.9, -5.0] |
| A1 - A0 | fresh_edit | 52 | 50 | +7.8 | [+0.5, +15.4] |
| B1 - B0 | stale_repeat | 52 | 50 | -10.1 | [-14.5, -6.0] |
| B1 - B0 | refresh | 52 | 50 | +21.9 | [+14.6, +29.3] |
| B1 - B0 | fresh_edit | 52 | 50 | -3.3 | [-7.3, +0.5] |
| A2 - A0 | stale_repeat | 52 | 50 | +0.4 | [-3.3, +4.3] |
| A2 - A0 | refresh | 52 | 50 | +2.1 | [-1.0, +5.2] |
| A2 - A0 | fresh_edit | 52 | 50 | -0.4 | [-4.6, +3.7] |
| A4 - A0 | stale_repeat | 48 | 47 | -10.9 | [-18.8, -3.3] |
| A4 - A0 | refresh | 48 | 47 | -12.8 | [-19.0, -7.8] |
| A4 - A0 | fresh_edit | 48 | 47 | -2.5 | [-11.1, +6.0] |
| B2 - B0 | stale_repeat | 48 | 47 | -6.7 | [-14.7, +1.2] |
| B2 - B0 | refresh | 48 | 47 | -27.8 | [-36.2, -20.2] |
| B2 - B0 | fresh_edit | 48 | 47 | +1.4 | [-5.8, +8.5] |
| A4 - A1 | stale_repeat | 48 | 47 | -8.4 | [-16.2, -1.0] |
| A4 - A1 | refresh | 48 | 47 | -4.5 | [-8.8, -1.2] |
| A4 - A1 | fresh_edit | 48 | 47 | -8.1 | [-16.8, +0.6] |
| B2 - B1 | stale_repeat | 48 | 47 | +3.6 | [-4.7, +11.8] |
| B2 - B1 | refresh | 48 | 47 | -48.6 | [-57.6, -39.8] |
| B2 - B1 | fresh_edit | 48 | 47 | +4.0 | [-2.6, +10.9] |

### attempt_index = 4 (27 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 27 | 26 | -7.2 | [-14.3, +0.6] |
| A1 - A0 | refresh | 27 | 26 | -6.4 | [-12.9, +0.2] |
| A1 - A0 | fresh_edit | 27 | 26 | +9.8 | [+2.6, +17.3] |
| B1 - B0 | stale_repeat | 27 | 26 | -10.1 | [-16.8, -4.2] |
| B1 - B0 | refresh | 27 | 26 | +27.7 | [+17.8, +37.7] |
| B1 - B0 | fresh_edit | 27 | 26 | -10.4 | [-19.7, -2.4] |
| A2 - A0 | stale_repeat | 27 | 26 | -4.3 | [-12.2, +3.3] |
| A2 - A0 | refresh | 27 | 26 | +3.5 | [+0.1, +7.1] |
| A2 - A0 | fresh_edit | 27 | 26 | -5.2 | [-12.1, +0.7] |
| A4 - A0 | stale_repeat | 24 | 23 | -11.5 | [-22.3, -0.7] |
| A4 - A0 | refresh | 24 | 23 | -8.9 | [-14.9, -3.5] |
| A4 - A0 | fresh_edit | 24 | 23 | -3.5 | [-12.8, +4.7] |
| B2 - B0 | stale_repeat | 24 | 23 | -6.4 | [-16.4, +3.7] |
| B2 - B0 | refresh | 24 | 23 | -24.6 | [-37.1, -13.8] |
| B2 - B0 | fresh_edit | 24 | 23 | -4.3 | [-16.5, +6.9] |
| A4 - A1 | stale_repeat | 24 | 23 | -5.3 | [-13.0, +3.0] |
| A4 - A1 | refresh | 24 | 23 | -4.3 | [-12.8, +1.5] |
| A4 - A1 | fresh_edit | 24 | 23 | -14.3 | [-25.4, -4.4] |
| B2 - B1 | stale_repeat | 24 | 23 | +4.2 | [-4.3, +13.5] |
| B2 - B1 | refresh | 24 | 23 | -52.6 | [-65.1, -40.1] |
| B2 - B1 | fresh_edit | 24 | 23 | +4.4 | [-2.1, +10.4] |

### attempt_index = 5 (15 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 15 | 15 | -14.2 | [-30.2, +0.9] |
| A1 - A0 | refresh | 15 | 15 | -4.2 | [-7.6, -1.6] |
| A1 - A0 | fresh_edit | 15 | 15 | +16.0 | [+4.4, +29.8] |
| B1 - B0 | stale_repeat | 15 | 15 | -7.1 | [-21.8, +6.2] |
| B1 - B0 | refresh | 15 | 15 | +8.4 | [-4.7, +21.1] |
| B1 - B0 | fresh_edit | 15 | 15 | -3.6 | [-14.9, +9.3] |
| A2 - A0 | stale_repeat | 15 | 15 | -2.9 | [-10.7, +5.8] |
| A2 - A0 | refresh | 15 | 15 | +3.1 | [+0.0, +7.3] |
| A2 - A0 | fresh_edit | 15 | 15 | +2.0 | [-4.9, +8.0] |
| A4 - A0 | stale_repeat | 15 | 15 | -28.0 | [-44.4, -11.3] |
| A4 - A0 | refresh | 15 | 15 | -4.2 | [-7.6, -1.3] |
| A4 - A0 | fresh_edit | 15 | 15 | +10.7 | [+1.6, +22.7] |
| B2 - B0 | stale_repeat | 15 | 15 | -7.6 | [-18.7, +4.4] |
| B2 - B0 | refresh | 15 | 15 | -36.4 | [-54.9, -19.1] |
| B2 - B0 | fresh_edit | 15 | 15 | +1.1 | [-14.4, +15.3] |
| A4 - A1 | stale_repeat | 15 | 15 | -13.8 | [-28.7, -2.0] |
| A4 - A1 | refresh | 15 | 15 | +0.0 | [-0.9, +0.9] |
| A4 - A1 | fresh_edit | 15 | 15 | -5.3 | [-12.4, +1.8] |
| B2 - B1 | stale_repeat | 15 | 15 | -0.4 | [-7.3, +7.1] |
| B2 - B1 | refresh | 15 | 15 | -44.9 | [-58.9, -32.2] |
| B2 - B1 | fresh_edit | 15 | 15 | +4.7 | [-4.4, +13.8] |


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
