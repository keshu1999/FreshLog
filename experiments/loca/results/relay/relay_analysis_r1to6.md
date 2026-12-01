# LOCA relay results (6 archive(s), 30 units of (repeat, state) in all three systems)

| measure | B0 | B3 | B4 |
|---|---|---|---|
| episodes | 30 | 30 | 30 |
| changed products | 81 | 81 | 81 |
| **wrong write landed** (primary) | 34/81 (42%) | 2/81 (2%) | 1/81 (1%) |
| agent wrote to it after the change | 36/81 (44%) | 32/81 (40%) | 25/81 (31%) |
| first write based on old data | 34/81 (42%) | 32/81 (40%) | 25/81 (31%) |
| re-read it first | 16/81 (20%) | 8/81 (10%) | 9/81 (11%) |
| refused | 0/81 (0%) | 32/81 (40%) | 25/81 (31%) |
| resent after a refusal | 0/0 | 3/32 (9%) | 2/25 (8%) |
| qualifying products moved (recall) | 131/279 (47%) | 83/278 (30%) | 69/280 (25%) |
| other wrong moves (per episode) | 0.10 | 0.13 | 0.20 |
| grader's category check passed | 0/30 (0%) | 0/30 (0%) | 0/30 (0%) |
| LOCA accuracy (mean) | 0.00 | 0.00 | 0.00 |
| steps (mean) | 18.8 | 18.8 | 17.5 |
| completion tokens (mean) | 21575 | 21324 | 21447 |
| refusal reply characters (mean per refusal) | 0 | 1332 | 567 |

**Contrasts** (paired bootstrap over units, 2,000 resamples, seed 0, 95% interval):

- wrong write landed, B4 - B0: -40.7 pp [-55.1, -27.4]
- wrong write landed, B3 - B0: -39.5 pp [-53.6, -26.6]
- wrong write landed, B4 - B3: -1.2 pp [-6.0, +2.8]

**Secondary contrasts** (descriptive, as the plan says. The same units, bootstrap and seed as the primary, so the same draws):

| measure | B4 - B0 | B3 - B0 | B4 - B3 |
|---|---|---|---|
| agent wrote to it after the change | -13.6 pp [-32.7, +6.2] | -4.9 pp [-28.0, +18.5] | -8.6 pp [-32.9, +17.8] |
| first write based on old data | -11.1 pp [-30.2, +8.2] | -2.5 pp [-25.3, +20.5] | -8.6 pp [-32.9, +17.8] |
| re-read it first | -8.6 pp [-24.3, +6.7] | -9.9 pp [-27.5, +9.2] | +1.2 pp [-15.0, +17.2] |
| refused | B0 refuses nothing | B0 refuses nothing | -8.6 pp [-32.9, +17.8] |
| resent after a refusal | B0 refuses nothing | B0 refuses nothing | -1.4 pp [-14.7, +11.5] |
| qualifying products moved (recall) | -22.3 pp [-41.2, -2.1] | -17.1 pp [-35.1, +1.4] | -5.2 pp [-20.9, +12.4] |
| other wrong moves (per episode) | +0.10 [-0.10, +0.33] | +0.03 [-0.17, +0.30] | +0.07 [-0.23, +0.33] |
| grader's category check passed | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] |
| LOCA accuracy (mean) | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] |
| steps (mean) | -1.2 [-6.5, +4.7] | +0.1 [-6.1, +6.9] | -1.3 [-6.7, +3.9] |
| completion tokens (mean) | -128 [-4391, +4570] | -251 [-4563, +4280] | +123 [-3842, +4175] |
| refusal reply characters (mean per refusal) | B0 refuses nothing | B0 refuses nothing | -765 [-1158, -458] |
