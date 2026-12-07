# Decision-point analysis (task-level intervals)

- samples: `samples.csv.gz` (104,940 rows in the main analysis, model Qwen/Qwen3-32B); cases: `cases_v2_note.jsonl`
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

## Paired contrasts by `v2_verdict`

### v2_verdict = already_applied (144 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 144 | 85 | -16.0 | [-20.1, -12.3] |
| V2 - B0 | refresh | 144 | 85 | -27.2 | [-34.5, -19.9] |
| V2 - B0 | fresh_edit | 144 | 85 | -8.8 | [-14.9, -2.7] |
| V2 - B1 | stale_repeat | 144 | 85 | -6.3 | [-9.4, -3.7] |
| V2 - B1 | refresh | 144 | 85 | -42.3 | [-48.7, -35.8] |
| V2 - B1 | fresh_edit | 144 | 85 | -3.8 | [-9.3, +1.8] |

### v2_verdict = clean_merge (31 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 31 | 24 | -0.3 | [-9.1, +7.7] |
| V2 - B0 | refresh | 31 | 24 | -20.3 | [-29.0, -12.7] |
| V2 - B0 | fresh_edit | 31 | 24 | +7.8 | [+2.0, +13.8] |
| V2 - B1 | stale_repeat | 31 | 24 | +9.9 | [+1.2, +17.4] |
| V2 - B1 | refresh | 31 | 24 | -51.0 | [-62.2, -39.0] |
| V2 - B1 | fresh_edit | 31 | 24 | +10.8 | [+3.4, +19.4] |

### v2_verdict = conflict (237 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 237 | 139 | -7.1 | [-10.7, -3.5] |
| V2 - B0 | refresh | 237 | 139 | -28.9 | [-33.7, -24.3] |
| V2 - B0 | fresh_edit | 237 | 139 | +20.1 | [+15.6, +24.6] |
| V2 - B1 | stale_repeat | 237 | 139 | +2.1 | [-1.5, +5.8] |
| V2 - B1 | refresh | 237 | 139 | -47.4 | [-53.4, -41.5] |
| V2 - B1 | fresh_edit | 237 | 139 | +22.6 | [+18.1, +27.0] |

### v2_verdict = conflict_note (33 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 33 | 27 | +0.3 | [-7.9, +9.2] |
| V2 - B0 | refresh | 33 | 27 | -17.7 | [-26.0, -10.7] |
| V2 - B0 | fresh_edit | 33 | 27 | +15.6 | [+3.7, +27.4] |
| V2 - B1 | stale_repeat | 33 | 27 | +11.3 | [+1.3, +22.5] |
| V2 - B1 | refresh | 33 | 27 | -48.5 | [-61.4, -36.4] |
| V2 - B1 | fresh_edit | 33 | 27 | +20.5 | [+10.6, +30.6] |

### v2_verdict = None (1 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | (no moment has both conditions) | 0 | 0 | n/a | n/a |
| V2 - B1 | (no moment has both conditions) | 0 | 0 | n/a | n/a |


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
