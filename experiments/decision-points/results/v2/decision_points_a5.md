# Decision-point analysis (task-level intervals)

- samples: `../results/v2/samples_a5.csv.gz` (34,440 rows in the main analysis, model qwen3-32b); cases: `../results/v2/cases_a5.jsonl`
- main-analysis moments: 574 in 313 tasks, of which 574 have samples; sample split at 15 (halves for cross-fitting)
- bootstrap: 10,000 (contrasts) / 2,000 (subgroups) resamples of tasks, seed 0; 95% percentile intervals

## Rates per condition (each moment weighs the same)

| cond | moments | stale_repeat | refresh | fresh_edit |
|---|---|---|---|---|
| B0 | 574 | 3.5% | 83.3% | 5.3% |
| V2 | 574 | 3.9% | 12.5% | 24.7% |

## Paired contrasts (per moment X minus Y, mean over moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 574 | 313 | +0.4 | [-0.8, +1.6] |
| V2 - B0 | refresh | 574 | 313 | -70.9 | [-73.4, -68.3] |
| V2 - B0 | fresh_edit | 574 | 313 | +19.3 | [+16.8, +21.8] |

## Paired contrasts by `v2_verdict`

### v2_verdict = already_applied (339 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 339 | 233 | -1.8 | [-2.9, -0.9] |
| V2 - B0 | refresh | 339 | 233 | -73.2 | [-76.3, -70.1] |
| V2 - B0 | fresh_edit | 339 | 233 | +8.9 | [+6.8, +11.2] |

### v2_verdict = clean_merge (22 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 22 | 22 | +12.6 | [+0.0, +26.2] |
| V2 - B0 | refresh | 22 | 22 | -75.2 | [-86.8, -60.8] |
| V2 - B0 | fresh_edit | 22 | 22 | +55.3 | [+42.4, +67.9] |

### v2_verdict = conflict (213 moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| V2 - B0 | stale_repeat | 213 | 162 | +2.8 | [+0.5, +4.9] |
| V2 - B0 | refresh | 213 | 162 | -66.7 | [-70.6, -62.8] |
| V2 - B0 | fresh_edit | 213 | 162 | +32.1 | [+28.0, +36.3] |


## Cross-fitted subgroups (classified on one sample half, measured on the other, both ways)

| group | fold sizes | mean size | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | re-check diff | current-anchor diff |
|---|---|---|---|---|---|---|---|---|---|

Fold sizes are the moments classified into the group in each fold. They differ, so the group is not one fixed set. Subgroup thresholds used: A0:0.4,B0:0.2 (fix them in ANALYSIS_PLAN.md before looking).

