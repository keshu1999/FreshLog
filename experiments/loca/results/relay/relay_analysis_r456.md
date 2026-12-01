# LOCA relay results (3 archive(s), 15 units of (repeat, state) in all three systems)

| measure | B0 | B3 | B4 |
|---|---|---|---|
| episodes | 15 | 15 | 15 |
| changed products | 39 | 45 | 42 |
| **wrong write landed** (primary) | 14/39 (36%) | 1/45 (2%) | 0/42 (0%) |
| agent wrote to it after the change | 16/39 (41%) | 18/45 (40%) | 14/42 (33%) |
| first write based on old data | 15/39 (38%) | 18/45 (40%) | 14/42 (33%) |
| re-read it first | 11/39 (28%) | 0/45 (0%) | 5/42 (12%) |
| refused | 0/39 (0%) | 18/45 (40%) | 14/42 (33%) |
| resent after a refusal | 0/0 | 2/18 (11%) | 1/14 (7%) |
| qualifying products moved (recall) | 65/141 (46%) | 56/134 (42%) | 40/139 (29%) |
| other wrong moves (per episode) | 0.00 | 0.07 | 0.20 |
| grader's category check passed | 0/15 (0%) | 0/15 (0%) | 0/15 (0%) |
| LOCA accuracy (mean) | 0.00 | 0.00 | 0.00 |
| steps (mean) | 17.8 | 24.4 | 20.3 |
| completion tokens (mean) | 21049 | 24174 | 23722 |
| refusal reply characters (mean per refusal) | 0 | 1373 | 647 |

**Contrasts** (paired bootstrap over units, 2,000 resamples, seed 0, 95% interval):

- wrong write landed, B4 - B0: -35.9 pp [-58.3, -13.9]
- wrong write landed, B3 - B0: -33.7 pp [-55.6, -12.8]
- wrong write landed, B4 - B3: -2.2 pp [-6.7, +0.0]

**Secondary contrasts** (descriptive, as the plan says. The same units, bootstrap and seed as the primary, so the same draws):

| measure | B4 - B0 | B3 - B0 | B4 - B3 |
|---|---|---|---|
| agent wrote to it after the change | -7.7 pp [-37.6, +26.0] | -1.0 pp [-33.3, +32.9] | -6.7 pp [-37.8, +28.3] |
| first write based on old data | -5.1 pp [-35.6, +27.7] | +1.5 pp [-30.3, +34.4] | -6.7 pp [-37.8, +28.3] |
| re-read it first | -16.3 pp [-43.3, +11.9] | -28.2 pp [-50.0, -8.3] | +11.9 pp [+0.0, +31.0] |
| refused | B0 refuses nothing | B0 refuses nothing | -6.7 pp [-37.8, +28.3] |
| resent after a refusal | B0 refuses nothing | B0 refuses nothing | -4.0 pp [-23.8, +15.5] |
| qualifying products moved (recall) | -17.3 pp [-46.1, +11.9] | -4.3 pp [-31.2, +22.9] | -13.0 pp [-39.4, +15.4] |
| other wrong moves (per episode) | +0.20 [+0.00, +0.40] | +0.07 [+0.00, +0.20] | +0.13 [-0.13, +0.40] |
| grader's category check passed | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] |
| LOCA accuracy (mean) | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] |
| steps (mean) | +2.5 [-5.0, +10.5] | +6.6 [-4.0, +17.9] | -4.1 [-13.1, +4.5] |
| completion tokens (mean) | +2674 [-3759, +10375] | +3125 [-4341, +11177] | -451 [-6911, +6374] |
| refusal reply characters (mean per refusal) | B0 refuses nothing | B0 refuses nothing | -727 [-1288, -148] |

wrote results/relay/relay_targets_r456.csv
