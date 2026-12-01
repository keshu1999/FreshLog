# Decision-point analysis (task-level intervals)

- samples: `../results/v1/samples.csv.gz` (285,800 rows in the main analysis, model (no model column)); cases: `analysis_v2/validation/v1_cases.jsonl`
- main-analysis moments: 574 in 313 tasks, of which 574 have samples; sample split at 25 (halves for cross-fitting)
- bootstrap: 10,000 (contrasts) / 2,000 (subgroups) resamples of tasks, seed 0; 95% percentile intervals

## Rates per condition (each moment weighs the same)

| cond | moments | stale_repeat | refresh | fresh_edit |
|---|---|---|---|---|
| A0 | 574 | 8.8% | 18.6% | 20.5% |
| A1 | 574 | 6.1% | 13.6% | 27.5% |
| A2 | 574 | 7.9% | 18.3% | 19.8% |
| A3 | 574 | 7.9% | 18.5% | 19.2% |
| A4 | 562 | 4.5% | 10.1% | 20.7% |
| B0 | 574 | 3.4% | 83.5% | 5.5% |
| B1 | 574 | 6.7% | 58.8% | 10.4% |
| B2 | 562 | 9.5% | 25.7% | 24.2% |
| B3 | 574 | 3.2% | 83.6% | 5.7% |
| B4 | 574 | 6.3% | 64.1% | 7.8% |

## Paired contrasts (per moment X minus Y, mean over moments)

| X - Y | class | moments | tasks | mean diff (pp) | 95% CI |
|---|---|---|---|---|---|
| A1 - A0 | stale_repeat | 574 | 313 | -2.7 | [-4.0, -1.4] |
| A1 - A0 | refresh | 574 | 313 | -5.0 | [-6.8, -3.4] |
| A1 - A0 | fresh_edit | 574 | 313 | +7.0 | [+5.3, +8.8] |
| A2 - A0 | stale_repeat | 574 | 313 | -0.9 | [-2.0, +0.2] |
| A2 - A0 | refresh | 574 | 313 | -0.3 | [-1.6, +1.0] |
| A2 - A0 | fresh_edit | 574 | 313 | -0.7 | [-1.9, +0.6] |
| A3 - A0 | stale_repeat | 574 | 313 | -0.9 | [-1.9, +0.2] |
| A3 - A0 | refresh | 574 | 313 | -0.1 | [-1.5, +1.2] |
| A3 - A0 | fresh_edit | 574 | 313 | -1.3 | [-2.6, +0.1] |
| A4 - A0 | stale_repeat | 562 | 305 | -4.3 | [-5.7, -3.1] |
| A4 - A0 | refresh | 562 | 305 | -8.6 | [-10.6, -6.7] |
| A4 - A0 | fresh_edit | 562 | 305 | -0.1 | [-2.0, +1.8] |
| B1 - B0 | stale_repeat | 574 | 313 | +3.3 | [+2.2, +4.5] |
| B1 - B0 | refresh | 574 | 313 | -24.7 | [-27.1, -22.2] |
| B1 - B0 | fresh_edit | 574 | 313 | +4.9 | [+3.5, +6.3] |
| B2 - B0 | stale_repeat | 562 | 305 | +6.1 | [+4.5, +7.6] |
| B2 - B0 | refresh | 562 | 305 | -57.5 | [-60.0, -55.0] |
| B2 - B0 | fresh_edit | 562 | 305 | +18.7 | [+16.8, +20.6] |
| B3 - B0 | stale_repeat | 574 | 313 | -0.2 | [-0.9, +0.5] |
| B3 - B0 | refresh | 574 | 313 | +0.2 | [-1.0, +1.4] |
| B3 - B0 | fresh_edit | 574 | 313 | +0.2 | [-0.5, +0.9] |
| B4 - B0 | stale_repeat | 574 | 313 | +2.9 | [+1.8, +4.0] |
| B4 - B0 | refresh | 574 | 313 | -19.4 | [-21.8, -16.9] |
| B4 - B0 | fresh_edit | 574 | 313 | +2.4 | [+1.3, +3.5] |
| B4 - B3 | stale_repeat | 574 | 313 | +3.1 | [+2.0, +4.3] |
| B4 - B3 | refresh | 574 | 313 | -19.6 | [-22.0, -17.1] |
| B4 - B3 | fresh_edit | 574 | 313 | +2.2 | [+0.9, +3.5] |
| B1 - B4 | stale_repeat | 574 | 313 | +0.4 | [-0.6, +1.4] |
| B1 - B4 | refresh | 574 | 313 | -5.3 | [-7.4, -3.2] |
| B1 - B4 | fresh_edit | 574 | 313 | +2.5 | [+1.3, +3.7] |

## Cross-fitted subgroups (classified on one sample half, measured on the other, both ways)

| group | fold sizes | mean size | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | re-check diff | current-anchor diff |
|---|---|---|---|---|---|---|---|---|---|
| A0 >= 40% | 55 / 48 | 52 | 61.5 | A1 | 33.3 | -28.2 | [-36.4, -19.9] | +0.2 | +20.9 |
| A0 >= 40% | 55 / 48 | 52 | 61.5 | A2 | 47.3 | -14.3 | [-22.4, -6.2] | +3.4 | +8.0 |
| A0 >= 40% | 55 / 48 | 52 | 61.5 | A3 | 49.0 | -12.5 | [-20.7, -4.2] | +4.3 | +4.4 |
| A0 >= 40% | 54 / 48 | 51 | 61.5 | A4 | 26.5 | -35.5 | [-44.0, -27.7] | +1.6 | +13.5 |
| A0 < 40% | 519 / 526 | 522 | 3.6 | A1 | 3.5 | -0.1 | [-0.9, +0.6] | -5.5 | +5.6 |
| A0 < 40% | 519 / 526 | 522 | 3.6 | A2 | 4.0 | +0.4 | [-0.3, +1.2] | -0.7 | -1.5 |
| A0 < 40% | 519 / 526 | 522 | 3.6 | A3 | 3.9 | +0.3 | [-0.4, +1.0] | -0.6 | -1.8 |
| A0 < 40% | 508 / 514 | 511 | 3.6 | A4 | 2.3 | -1.2 | [-1.9, -0.6] | -9.6 | -1.4 |
| B0 >= 20% | 28 / 26 | 27 | 37.3 | B1 | 25.8 | -11.5 | [-23.1, +1.5] | -3.1 | +4.7 |
| B0 >= 20% | 28 / 25 | 26 | 37.3 | B2 | 14.8 | -23.1 | [-34.3, -11.8] | -24.4 | +26.6 |
| B0 >= 20% | 28 / 26 | 27 | 37.3 | B3 | 22.9 | -14.4 | [-22.9, -6.1] | +14.8 | -0.6 |
| B0 >= 20% | 28 / 26 | 27 | 37.3 | B4 | 27.8 | -9.5 | [-21.5, +2.6] | +2.6 | -2.5 |
| B0 < 20% | 546 / 548 | 547 | 1.8 | B1 | 5.8 | +4.0 | [+3.0, +5.1] | -25.8 | +4.9 |
| B0 < 20% | 534 / 537 | 536 | 1.8 | B2 | 9.2 | +7.5 | [+6.0, +8.9] | -59.1 | +18.3 |
| B0 < 20% | 546 / 548 | 547 | 1.8 | B3 | 2.2 | +0.5 | [-0.0, +1.0] | -0.5 | +0.2 |
| B0 < 20% | 546 / 548 | 547 | 1.8 | B4 | 5.3 | +3.5 | [+2.6, +4.5] | -20.5 | +2.6 |

Fold sizes are the moments classified into the group in each fold. They differ, so the group is not one fixed set. Subgroup thresholds used: A0:0.4,B0:0.2 (fix them in ANALYSIS_PLAN.md before looking).
