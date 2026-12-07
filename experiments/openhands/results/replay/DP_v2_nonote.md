# Decision-point analysis (task-level intervals)

- samples: `samples.csv.gz` (97,080 rows in the main analysis, model Qwen/Qwen3-32B); cases: `cases_v2_nonote.jsonl`
- main-analysis moments: 413 in 219 tasks, of which 412 have samples; sample split at 15 (halves for cross-fitting)
- bootstrap: 10,000 (contrasts) / 2,000 (subgroups) resamples of tasks, seed 0; 95% percentile intervals

## Rates per condition (each moment weighs the same)

| cond | moments | stale_repeat | refresh | fresh_edit |
|---|---|---|---|---|
| A0 | 412 | 17.1% | 12.7% | 26.1% |
| A1 | 412 | 12.9% | 4.7% | 35.0% |
| A2 | 412 | 15.4% | 13.4% | 26.8% |
| A4 | 382 | 8.8% | 1.5% | 25.9% |
| B0 | 412 | 22.2% | 30.1% | 20.0% |
| B1 | 412 | 12.8% | 48.4% | 16.6% |
| B2 | 382 | 12.6% | 1.5% | 22.6% |
| V2 | 412 | 12.5% | 2.5% | 29.1% |

## Paired contrasts (per moment X minus Y, mean over moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 412 | 218 | -9.7 | [-12.4, -7.0] |
| V2 - B0 | refresh | 412 | 218 | -27.6 | [-31.5, -23.8] |
| V2 - B0 | fresh_edit | 412 | 218 | +9.1 | [+5.3, +13.0] |
| V2 - B1 | stale_repeat | 412 | 218 | -0.2 | [-2.7, +2.4] |
| V2 - B1 | refresh | 412 | 218 | -45.9 | [-50.2, -41.5] |
| V2 - B1 | fresh_edit | 412 | 218 | +12.5 | [+8.7, +16.3] |

## Cross-fitted subgroups (classified on one sample half, measured on the other, both ways)

| group | fold sizes | mean size | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | re-check diff | current-anchor diff |
|---|---|---|---|---|---|---|---|---|---|
| A0 >= 40% | 72 / 75 | 74 | 57.7 | A1 | 34.0 | -23.7 | [-31.6, -15.6] | -5.1 | +15.8 |
| A0 >= 40% | 72 / 75 | 74 | 57.7 | A2 | 49.7 | -8.0 | [-12.8, -2.8] | +3.3 | +1.7 |
| A0 >= 40% | 64 / 65 | 64 | 57.7 | A4 | 19.1 | -37.1 | [-45.2, -28.1] | -6.8 | +9.9 |
| A0 < 40% | 340 / 337 | 338 | 8.3 | A1 | 8.3 | +0.1 | [-1.4, +1.6] | -8.6 | +7.4 |
| A0 < 40% | 340 / 337 | 338 | 8.3 | A2 | 8.0 | -0.3 | [-1.3, +0.8] | +0.2 | +0.5 |
| A0 < 40% | 318 / 317 | 318 | 8.3 | A4 | 6.7 | -1.4 | [-3.1, +0.4] | -11.4 | -2.7 |
| B0 >= 20% | 193 / 193 | 193 | 38.9 | B1 | 20.2 | -18.7 | [-21.9, -15.4] | +22.6 | -1.4 |
| B0 >= 20% | 179 / 180 | 180 | 38.9 | B2 | 17.0 | -22.2 | [-26.7, -17.9] | -19.2 | +3.7 |
| B0 < 20% | 219 / 219 | 219 | 7.5 | B1 | 6.2 | -1.3 | [-2.8, +0.3] | +14.4 | -5.2 |
| B0 < 20% | 203 / 202 | 202 | 7.5 | B2 | 8.6 | +1.4 | [-0.9, +4.0] | -36.3 | +1.2 |

Fold sizes are the moments classified into the group in each fold. They differ, so the group is not one fixed set. Subgroup thresholds used: A0:0.4,B0:0.2 (fix them in ANALYSIS_PLAN.md before looking).
