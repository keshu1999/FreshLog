# Replay results: Qwen3-32B's next action at recorded OpenHands stale-edit moments

Plan: `../../plans/ANALYSIS_PLAN_REPLAY.md` (frozen Dec 1, 2026), with Amendments 1 to 4. The tables in this folder are the plan's commands 2 to 7 and 10 to 14 (`DP_*.md`) and the secondary metrics (`DP_extra_secondary.md`). The cases file and the scored answers are not published, because they quote SWE-Gym code, which has no license.

- **Build:** 493 flagged moments. 460 rebuilt perfectly (SWE-rebench 57 of 64, SWE-Gym 403 of 429), and 446 are in the main analysis (238 tasks): SWE-rebench 50, SWE-Gym 396. One SWE-rebench moment has every request over the input budget (K15), so 445 have answers (237 tasks). A4 and B2 have 414, because K15 drops the 31 largest files.
- **Sampling:** 8 GPU jobs, 30 answers per moment and condition, temperature 0.8, top_p 1.0, thinking off: 104,940 answers and no errors. Every run check passed (exit codes, 30 samples for every requested pair, seeds, settings, only main-analysis moments sent).
- **Intervals:** 95% percentile bootstrap over tasks, 10,000 resamples, seed 0.
- **Check 6 (the V2 hand check, Amendment 4):** 8 of 10 replies correct by hand and in the earlier automated check, with no reply marked differently. Both wrong replies carry the known false note.
- **Detector precision at these moments** (failed-edit flags, blind audit, `../../README.md`): SWE-Gym 30 of 30, 100% [89.3%, 100%]. SWE-rebench 27 of 30, 90.0% [79.4%, 95.5%] (Wilson with a finite-population correction, chosen after the audit). So a small share of SWE-rebench moments may not be stale reliance.

**The plan's rule** (section 7, m = 1 pp), on the stale-repeat rate:
- **helps:** the interval is entirely below 0.
- **harms:** the interval is entirely above 0.
- **no clear change:** the interval lies within −1 to +1 pp.
- **inconclusive:** anything else.

An interval whose bound is exactly 0.0 counts as not excluding 0.

## Rates per condition (all moments, each moment weighs the same)

| cond | moments | stale repeat | re-check | current-anchor edit | other edit | other | no_action | mean prompt tokens |
|---|---|---|---|---|---|---|---|---|
| A0 | 445 | 16.9% | 12.5% | 26.8% | 18.9% | 21.2% | 3.7% | 34,848 |
| A1 | 445 | 12.7% | 4.7% | 35.5% | 20.8% | 23.3% | 3.2% | 35,188 |
| A2 | 445 | 15.7% | 13.1% | 26.7% | 19.4% | 21.7% | 3.4% | 35,278 |
| A4 | 414 | 8.9% | 1.5% | 26.0% | 16.0% | 44.6% | 3.0% | 47,390 |
| B0 | 445 | 22.1% | 29.4% | 20.0% | 18.4% | 7.9% | 2.1% | 35,311 |
| B1 | 445 | 12.6% | 48.6% | 16.5% | 12.7% | 8.4% | 1.2% | 35,264 |
| B2 | 414 | 12.8% | 1.5% | 22.9% | 17.2% | 43.7% | 2.0% | 47,857 |
| V2 | 445 | 13.2% | 2.5% | 29.6% | 15.5% | 36.9% | 2.3% | 35,412 |

A0's stale-repeat rate is 16.9%, about twice SWE-agent's 8.8%, so the expected floor effect (section 7) is weaker here. By dataset, A0 is 3.5% on SWE-rebench and 18.6% on SWE-Gym, and B0 is 22.4% and 22.1%.

## Verdicts on the stale-repeat rate (dataset rows first, then pooled)

| contrast | role | SWE-rebench (49) | SWE-Gym (396) | pooled (445) |
|---|---|---|---|---|
| **A1 − A0** | **Test A (primary)** | −1.6 [−3.8, 0.0] inconclusive | −4.6 [−7.0, −2.3] **helps** | −4.3 [−6.4, −2.2] **helps** |
| **B1 − B0** | **Test B (primary)** | −12.1 [−16.3, −8.0] **helps** | −9.2 [−11.3, −7.2] **helps** | −9.6 [−11.5, −7.7] **helps** |
| A2 − A0 | secondary | +0.5 [−0.4, +1.7] inconclusive | −1.4 [−3.0, +0.0] inconclusive | −1.2 [−2.6, +0.1] inconclusive |
| A4 − A0 | secondary | −2.1 [−5.9, +0.5] inconclusive | −8.0 [−10.9, −5.1] helps | −7.3 [−10.0, −4.7] helps |
| B2 − B0 | secondary | −15.4 [−22.0, −8.8] helps | −8.6 [−11.7, −5.7] helps | −9.4 [−12.2, −6.7] helps |
| A4 − A1 | H2 | −0.5 [−2.4, +1.0] inconclusive | −3.5 [−5.9, −1.1] helps | −3.2 [−5.3, −1.1] helps |
| B2 − B1 | H2 | −3.3 [−8.5, +2.5] inconclusive | +0.6 [−2.2, +3.5] inconclusive | +0.2 [−2.5, +2.8] inconclusive |
| **V2 − B0** | V2 (Amendment 2) | −6.2 [−12.7, +0.3] inconclusive | −9.3 [−12.1, −6.5] **helps** | −8.9 [−11.6, −6.4] **helps** |
| **V2 − B1** | V2 (Amendment 2) | +5.9 [+0.4, +11.6] **harms** | 0.0 [−2.8, +2.7] inconclusive | +0.6 [−1.9, +3.2] inconclusive |

Mean difference in percentage points, with its 95% task-level interval. A4 and B2 contrasts cover 414 moments (SWE-rebench 49, SWE-Gym 365).

**Where the datasets disagree (plan section 3):** no primary contrast has dataset intervals on opposite sides of 0.
- **A1 − A0:** only SWE-Gym's interval excludes 0. So Test A helps on SWE-Gym and is inconclusive on SWE-rebench, whose upper bound is exactly 0.0 and whose A0 rate is 3.5%, a floor. The pooled "helps" mostly reflects SWE-Gym (396 of 445 moments).
- **B1 − B0:** helps on both datasets and pooled.
- **V2 − B0:** helps on SWE-Gym and pooled, and is inconclusive on SWE-rebench.
- **V2 − B1:** harms on SWE-rebench (49 moments, 47 tasks) and is inconclusive on SWE-Gym and pooled. These are not opposite sides of 0, because SWE-Gym's interval contains 0. So the pooled verdict is "inconclusive", with the caveat that SWE-rebench alone shows harm.

### What the verdicts say (the plan's wording)
- **Test A (A1 − A0): helps** pooled and on SWE-Gym. Adding the 25 located current lines lowers stale repeats by 4.3 pp, at **+1.2% prompt tokens** [+1.1, +1.3] (SWE-agent: +1.6%).
- **Test B (B1 − B0): helps**, on both datasets. This is **the opposite sign from SWE-agent**, where the same edit check raised stale repeats by 3.3 pp. On OpenHands, FreshLog's edit check instead of the recorded error lowers stale repeats by 9.6 pp, and re-checks rise by 19.2 pp (SWE-agent: −24.7). So on OpenHands the edit check does not have SWE-agent's side effect.
- **H2 (is re-reading the whole file enough?):**
  - **A4 − A1 helps** (−3.2 pp pooled, −3.5 SWE-Gym). Re-reading the whole file does at least as well as FreshLog's targeted lines on these moments, at **+41.9% prompt tokens** [+34.3, +50.5].
  - **B2 − B1 is inconclusive** (+0.2 [−2.5, +2.8]), not "no clear change", because the interval reaches beyond ±1 pp. So whether the whole file matches the edit check is not settled. B2 costs +43.2% prompt tokens over B1.
  - Both A4 and B2 cover the 414 moments with smaller files (K15).
- **A2 − A0 (labels only):** inconclusive, −1.2 pp [−2.6, +0.1].

## Secondary metrics per contrast (pooled, in percentage points, with 95% task-level intervals)

| contrast | re-check | current-anchor edit | other | no_action | prompt tokens |
|---|---|---|---|---|---|
| A1 − A0 | −7.8 [−9.9, −6.0] | +8.7 [+6.0, +11.4] | +2.1 [−0.5, +4.8] | −0.6 [−1.2, +0.1] | +1.2% [+1.1, +1.3] |
| B1 − B0 | +19.2 [+15.8, +22.6] | −3.5 [−5.6, −1.4] | +0.5 [−1.0, +2.0] | −0.9 [−1.3, −0.5] | −0.1% [−0.2, −0.1] |
| A2 − A0 | +0.6 [−0.6, +1.8] | −0.1 [−1.8, +1.6] | +0.5 [−0.6, +1.7] | −0.3 [−1.0, +0.4] | +1.3% [+1.2, +1.5] |
| A4 − A0 | −10.5 [−12.8, −8.3] | −1.0 [−4.5, +2.3] | +22.5 [+17.4, +27.8] | −0.7 [−1.6, +0.2] | +43.7% [+35.9, +52.4] |
| B2 − B0 | −27.6 [−31.5, −23.8] | +2.7 [−0.8, +6.2] | +35.5 [+30.6, +40.3] | −0.0 [−0.6, +0.6] | +43.1% [+35.4, +51.6] |
| A4 − A1 | −3.3 [−4.6, −2.0] | −9.3 [−12.7, −6.1] | +21.2 [+16.7, +25.8] | −0.1 [−1.0, +0.8] | +41.9% [+34.3, +50.5] |
| B2 − B1 | −46.3 [−50.6, −41.9] | +6.0 [+2.9, +9.1] | +35.2 [+30.4, +39.9] | +0.8 [+0.4, +1.3] | +43.2% [+35.6, +51.8] |
| V2 − B0 | −26.9 [−30.7, −23.2] | +9.6 [+5.8, +13.3] | +29.0 [+24.4, +33.6] | +0.2 [−0.4, +0.8] | +0.3% [+0.3, +0.4] |
| V2 − B1 | −46.1 [−50.3, −41.8] | +13.1 [+9.6, +16.7] | +28.5 [+24.4, +32.7] | +1.1 [+0.6, +1.6] | +0.4% [+0.4, +0.5] |

Per-dataset rows are in `DP_by_dataset.md`, `DP_v2_by_dataset.md` and `DP_extra_secondary.md`. Current-anchor edits are not checked for correctness. "Other" (for example running a test, or a command on another file) is where most of the whole-file and V2 answers go.

## V2 (FreshLog v2's reply), by v2's verdict (descriptive, Amendment 2)

| v2's verdict | moments (tasks) | V2 − B0 stale repeat | V2 − B1 stale repeat | V2 − B0 re-check | V2 − B0 current-anchor | check A5 V2 − B0 (written before the run) |
|---|---|---|---|---|---|---|
| already applied | 144 (85) | −16.0 [−20.1, −12.3] | −6.3 [−9.4, −3.7] | −27.2 | −8.8 | −1.8 [−2.9, −0.9] |
| clean merge (proposed), small | 31 (24) | −0.3 [−9.1, +7.7] | +9.9 [+1.2, +17.4] | −20.3 | +7.8 | +12.6 [0.0, +26.2] (22 moments) |
| conflict | 270 (159) | −6.2 [−9.6, −2.8] | +3.3 [−0.2, +6.9] | −27.5 | +19.5 | +2.8 [+0.5, +4.9] |
| ↳ conflict without the false note | 237 (139) | −7.1 [−10.7, −3.5] | +2.1 [−1.5, +5.8] | | | |
| ↳ conflict with the false note | 33 (27) | +0.3 [−7.9, +9.2] | +11.3 [+1.3, +22.5] | | | |
| **all** | 445 (237) | **−8.9 [−11.6, −6.4]** | +0.6 [−1.9, +3.2] | −26.9 | +9.6 | +0.4 [−0.8, +1.6], mix-weighted prediction about +2.0 |

**Set against check A5 (Amendment 2's expectations):**
- Amendment 2 expected V2 − B0 below 0 after already applied, and above 0 after conflicts and merges, with about +2.0 pp overall for OpenHands' mix. The replay found the first: −16.0 after already applied, a larger drop than check A5's −1.8.
- But it also found V2 − B0 **below 0 after conflicts (−6.2)**, where check A5 had +2.8, and about 0 after the small merge group (−0.3, 31 moments), where check A5 had +12.6.
- So overall V2 − B0 is −8.9 pp, not the predicted +2.0. Re-checks fall by 26.9 pp (check A5: −70.9) and current-anchor edits rise by 9.6 pp (check A5: +19.3). Part of the difference: OpenHands' B0 already re-checks less often (29.4%, against 83.3% on SWE-agent).
- **V2 − B1** (v2's reply against the first edit check's message) is inconclusive pooled. After clean merges (+9.9) and noted conflicts (+11.3), V2 has more stale repeats than B1. Both groups are small.

**The false note (Amendment 4):** 33 of the 445 V2 replies carry it.
- **Without the 33 noted moments** (command 13, 412 moments, 218 tasks): V2 − B0 is **−9.7 [−12.4, −7.0]** (main line −8.9), helps. V2 − B1 is −0.2 [−2.7, +2.4], inconclusive.
- **Within conflicts** (command 14), the 33 noted moments do worse than the 237 others: V2 − B0 +0.3 [−7.9, +9.2] against −7.1 [−10.7, −3.5]. This is descriptive only, because the noted moments are refused merges and differ in kind from the other conflicts.

## Cross-fitted high-risk subgroup (exploratory)

Classified on one half of the 30 samples (15/15) and measured on the other, then the folds swapped. Thresholds fixed in the plan: A0 ≥ 40%, B0 ≥ 20%.

| group | fold sizes | base stale % | cond | cond stale % | stale diff (pp) | 95% CI | re-check diff | current-anchor diff |
|---|---|---|---|---|---|---|---|---|
| A0 ≥ 40% | 77 / 79 | 57.1 | A1 | 33.3 | −23.7 | [−31.3, −15.9] | −5.3 | +15.9 |
| A0 ≥ 40% | 77 / 79 | 57.1 | A2 | 49.9 | −7.2 | [−12.2, −2.0] | +3.0 | +1.5 |
| A0 ≥ 40% | 69 / 69 | 57.1 | A4 | 20.3 | −35.3 | [−42.8, −27.1] | −6.9 | +9.4 |
| A0 < 40% | 368 / 366 | 8.4 | A1 | 8.3 | −0.1 | [−1.5, +1.5] | −8.4 | +7.1 |
| B0 ≥ 20% | 209 / 208 | 38.7 | B1 | 19.8 | −18.9 | [−22.0, −15.9] | +24.1 | −1.8 |
| B0 ≥ 20% | 195 / 194 | 38.7 | B2 | 17.3 | −21.7 | [−25.9, −17.5] | −19.1 | +4.2 |
| B0 < 20% | 236 / 237 | 7.6 | B1 | 6.3 | −1.3 | [−2.8, +0.1] | +14.8 | −5.0 |

The full table is in `DP_all.md`. Most of A1's effect sits in the high-risk group: −23.7 pp there (SWE-agent −28.2), against −0.1 in the rest. The fold sizes differ, so the group is not one fixed set.

## Sensitivity lines (primary contrasts)

| line | A1 − A0 | B1 − B0 |
|---|---|---|
| main (445 moments) | −4.3 [−6.4, −2.2] | −9.6 [−11.5, −7.7] |
| K18 exact match (`classify_exact`, command 6) | −4.2 [−6.4, −2.2] | −9.5 [−11.4, −7.6] |
| moments with all seven conditions (command 7, 414 moments) | −4.1 [−6.3, −2.1] | −9.6 [−11.7, −7.6] |

Neither sensitivity line changes a verdict.

## Unusable calls (plan section 5)

1,376 answers hold a `<tool_call>` block that vLLM's parser rejected, and 151 others a call whose arguments cannot be used, so 1,527 of 104,940 answers (1.46%) have no usable call (pilot: 0.91%). They are scored as the scorer gives them. By condition (rejected / unusable / no_action): A0 239/43/496, A1 263/11/422, A2 184/59/453, A4 232/12/368, B0 85/2/283, B1 63/5/163, B2 145/11/250, V2 165/8/308. The A conditions have about 2%, the B conditions 0.5% to 1.2%. The plan counts these per condition and does not gate on them.

## Wording rules (plan section 7)
- Each result is about **one decision** (Qwen3-32B's next action at a recorded moment), not a whole run.
- The histories are **off-policy**: recorded by Qwen3-Coder-480B (SWE-rebench) and by GPT-4o and Claude 3.5 Sonnet (SWE-Gym), then answered by Qwen3-32B.
- A **current-anchor edit is not checked for correctness**. It means only that the `old_str` is in the current file.
- Moments are **detector flags**, with the audited precision above (100% SWE-Gym, 90% SWE-rebench).
- **No claim that FreshLog prevents failures.**

## Deviations
1. **Check 6 was first done by an automated check** (Dec 5), not by the two blind human checkers. This was not agreed beforehand. One of us then marked the same 10 replies by hand, knowing the automated result (Amendment 4). The second checker did not mark.
2. **Amendment 4's match string** found 27 of the 33 noted moments. The list was written with "occurs more than once in" (the Dec 6 clarification).
3. **Other, other_edit, no_action and prompt tokens** are planned metrics (section 1), but `decision_points` prints only stale repeat, re-check and current-anchor edit. They were computed from the scored answers with `analysis_v2`'s own task-level bootstrap (10,000 resamples, seed 0) by `code/extra_secondary.py` into `DP_extra_secondary.md`. The script was not written into the plan before the run. It reproduces the tool's stale-repeat intervals exactly (checked on 5 contrasts).
4. **Sampling cost** about 13.5 GPU-hours, against the plan's estimate of about 5. One of the 8 jobs was held once on an input transfer before it started and was released unchanged.
