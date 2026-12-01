# LOCA relay results (3 archive(s), 15 units of (repeat, state) in all three systems)

| measure | B0 | B3 | B4 |
|---|---|---|---|
| episodes | 15 | 15 | 15 |
| changed products | 42 | 36 | 39 |
| **wrong write landed** (primary) | 20/42 (48%) | 1/36 (3%) | 1/39 (3%) |
| agent wrote to it after the change | 20/42 (48%) | 14/36 (39%) | 11/39 (28%) |
| first write based on old data | 19/42 (45%) | 14/36 (39%) | 11/39 (28%) |
| re-read it first | 5/42 (12%) | 8/36 (22%) | 4/39 (10%) |
| refused | 0/42 (0%) | 14/36 (39%) | 11/39 (28%) |
| resent after a refusal | 0/0 | 1/14 (7%) | 1/11 (9%) |
| qualifying products moved (recall) | 66/138 (48%) | 27/144 (19%) | 29/141 (21%) |
| other wrong moves (per episode) | 0.20 | 0.20 | 0.20 |
| grader's category check passed | 0/15 (0%) | 0/15 (0%) | 0/15 (0%) |
| LOCA accuracy (mean) | 0.00 | 0.00 | 0.00 |
| steps (mean) | 19.7 | 13.3 | 14.8 |
| completion tokens (mean) | 22101 | 18475 | 19172 |
| refusal reply characters (mean per refusal) | 0 | 1282 | 496 |

**Contrasts** (paired bootstrap over units, 2,000 resamples, seed 0, 95% interval):

- wrong write landed, B4 - B0: -45.1 pp [-62.2, -28.9]
- wrong write landed, B3 - B0: -44.8 pp [-62.2, -28.2]
- wrong write landed, B4 - B3: -0.2 pp [-7.7, +7.4]

**Secondary contrasts** (descriptive, as the plan says. The same units, bootstrap and seed as the primary, so the same draws):

| measure | B4 - B0 | B3 - B0 | B4 - B3 |
|---|---|---|---|
| agent wrote to it after the change | -19.4 pp [-41.9, +1.1] | -8.7 pp [-40.2, +22.2] | -10.7 pp [-46.2, +27.6] |
| first write based on old data | -17.0 pp [-39.3, +3.5] | -6.3 pp [-37.8, +24.0] | -10.7 pp [-46.2, +27.6] |
| re-read it first | -1.6 pp [-20.0, +11.7] | +10.3 pp [-19.8, +40.5] | -12.0 pp [-40.5, +15.2] |
| refused | B0 refuses nothing | B0 refuses nothing | -10.7 pp [-46.2, +27.6] |
| resent after a refusal | B0 refuses nothing | B0 refuses nothing | +1.9 pp [-16.7, +22.2] |
| qualifying products moved (recall) | -27.3 pp [-51.9, +0.2] | -29.1 pp [-50.4, -6.5] | +1.8 pp [-16.1, +20.8] |
| other wrong moves (per episode) | +0.00 [-0.33, +0.40] | +0.00 [-0.40, +0.53] | +0.00 [-0.53, +0.40] |
| grader's category check passed | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] |
| LOCA accuracy (mean) | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] |
| steps (mean) | -4.9 [-12.3, +3.0] | -6.5 [-11.8, -1.3] | +1.5 [-3.8, +7.6] |
| completion tokens (mean) | -2929 [-7990, +2175] | -3626 [-7365, -82] | +697 [-4439, +6241] |
| refusal reply characters (mean per refusal) | B0 refuses nothing | B0 refuses nothing | -786 [-1541, -388] |

wrote results/relay/relay_targets_r123.csv
