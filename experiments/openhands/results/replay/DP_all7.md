# Decision-point analysis (task-level intervals)

- samples: `samples.csv.gz` (99,360 rows in the main analysis, model Qwen/Qwen3-32B); cases: `cases_all7.jsonl`
- main-analysis moments: 414 in 224 tasks, of which 414 have samples; sample split at 15 (halves for cross-fitting)
- bootstrap: 10,000 (contrasts) / 2,000 (subgroups) resamples of tasks, seed 0; 95% percentile intervals

## Rates per condition (each moment weighs the same)

| cond | moments | stale_repeat | refresh | fresh_edit |
|---|---|---|---|---|
| A0 | 414 | 16.2% | 12.0% | 27.0% |
| A1 | 414 | 12.0% | 4.7% | 35.3% |
| A2 | 414 | 15.2% | 12.5% | 26.7% |
| A4 | 414 | 8.9% | 1.5% | 26.0% |
| B0 | 414 | 22.2% | 29.1% | 20.1% |
| B1 | 414 | 12.6% | 47.8% | 16.8% |
| B2 | 414 | 12.8% | 1.5% | 22.9% |
| V2 | 414 | 13.0% | 2.4% | 29.1% |

## Paired contrasts (per moment X minus Y, mean over moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 414 | 224 | -4.1 | [-6.3, -2.1] |
| A1 - A0 | refresh | 414 | 224 | -7.2 | [-9.2, -5.3] |
| A1 - A0 | fresh_edit | 414 | 224 | +8.3 | [+5.5, +11.0] |
| B1 - B0 | stale_repeat | 414 | 224 | -9.6 | [-11.7, -7.6] |
| B1 - B0 | refresh | 414 | 224 | +18.7 | [+15.1, +22.3] |
| B1 - B0 | fresh_edit | 414 | 224 | -3.3 | [-5.5, -1.1] |

## Cross-fitted subgroups (classified on one sample half, measured on the other, both ways)

| group | fold sizes | mean size | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | re-check diff | current-anchor diff |
|---|---|---|---|---|---|---|---|---|---|
| A0 >= 40% | 69 / 69 | 69 | 55.6 | A1 | 32.1 | -23.5 | [-32.0, -15.5] | -4.9 | +14.9 |
| A0 >= 40% | 69 / 69 | 69 | 55.6 | A2 | 49.0 | -6.6 | [-11.8, -0.9] | +2.8 | +1.1 |
| A0 >= 40% | 69 / 69 | 69 | 55.6 | A4 | 20.3 | -35.3 | [-42.8, -26.6] | -6.9 | +9.4 |
| A0 < 40% | 345 / 345 | 345 | 8.3 | A1 | 8.0 | -0.2 | [-1.6, +1.3] | -7.7 | +7.0 |
| A0 < 40% | 345 / 345 | 345 | 8.3 | A2 | 8.5 | +0.2 | [-0.7, +1.2] | +0.1 | -0.6 |
| A0 < 40% | 345 / 345 | 345 | 8.3 | A4 | 6.6 | -1.7 | [-3.3, +0.1] | -11.2 | -3.1 |
| B0 >= 20% | 195 / 194 | 194 | 39.0 | B1 | 19.5 | -19.4 | [-22.5, -16.4] | +23.7 | -1.3 |
| B0 >= 20% | 195 / 194 | 194 | 39.0 | B2 | 17.3 | -21.7 | [-26.1, -17.4] | -19.1 | +4.2 |
| B0 < 20% | 219 / 220 | 220 | 7.3 | B1 | 6.4 | -0.9 | [-2.4, +0.8] | +14.2 | -5.1 |
| B0 < 20% | 219 / 220 | 220 | 7.3 | B2 | 8.8 | +1.5 | [-0.6, +3.7] | -35.1 | +1.4 |

Fold sizes are the moments classified into the group in each fold. They differ, so the group is not one fixed set. Subgroup thresholds used: A0:0.4,B0:0.2 (fix them in ANALYSIS_PLAN.md before looking).
