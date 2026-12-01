# Analysis plan, LOCA relay replication (L2R, repeats 4–6), frozen Nov 30 before the first L2R job

> **Public copy.** This plan was frozen in the authors' private working repository before the runs it governs. This copy changes only internal names, cluster job and commit IDs, and file paths, to fit this repository. The questions, design, outcomes, analysis and decision rules are word for word.

The commit that adds this file comes before the first L2R job is submitted. After that it is not edited. Later changes go in `DEVIATIONS_L2R.md`, with a date and a reason.

## Why a replication
L2 (repeats 1–3, `ANALYSIS_PLAN_L2.md`) left two questions open. Its results are in `../README.md`.
- **Recall.** Recall fell in B3 and B4, which L2's plan counts as a cost: B3 − B0 −29.1 points [−50.4, −6.5], B4 − B0 −27.3 [−51.9, +0.2]. Exploratory checks put most of the fall in episodes where the systems never differed.
- **Reaching a stale write.** B0 reached a stale write in 12 of 15 episodes, and B3 and B4 in 6 of 15 each, although the systems are identical until then (within-unit permutation test, p = 0.12).

A seed-paired rerun was considered and dropped (checked Nov 30 on the L2 archives).
- LOCA builds each episode's store data from the clock, to the microsecond.
- Tool outputs print paths that name the system.
- So the systems' prompts differ from the first product read, before any stale write.

## Design (L2's, unchanged)
- **As in `ANALYSIS_PLAN_L2.md`:**
  - the task: FilterLowSellingProducts, its 5 states
  - Qwen3-32B with thinking on, and LOCA's own sampling
  - the change plan `flip_low_selling`: 3 products get 12 more sales right after Qwen's first product read
  - the systems B0, B3 and B4, and the relay
- **The code is L2's.**
  - `relay.py`, `run_relay.sh`, `relay_shims/`, `relay.sub`, `smoke_loca.sh`, `loca_proxy.py` and `make_config.py` are unchanged since Nov 26, when they ran L2.
  - `score_relay.py` is the committed version, whose gate was corrected in `DEVIATIONS_L2.md` §1, §4 and §5. It is copied to the access point before the first L2R job.
- **Only the repeat number changes.**
  - Repeats 4, 5 and 6 make the relay choose other products, seeded by task, state and repeat.
  - There is one job per repeat: `condor_submit relay.sub -a "REPEAT=4"`, then 5 and 6.
  - All three are submitted together, and no decision depends on another repeat's outcome.

## Gate
- The L2 gate (`score_relay.py --gate`) runs in each job, and again on the laptop on each archive.
- A job that fails the gate for a setup reason is reported as a setup failure, and its outcomes are not analysed. It may be resubmitted once with the same repeat number. It is never resubmitted because of an outcome.

## Analysis (fixed now)
- **Units:** (repeat, state). There are 15 new units, each in all three systems.
- **Interval:** paired bootstrap over units, 2,000 resamples, seed 0, 95% percentile (`score_relay.py`, as in L2).

1. **Replication of L2's primary:** wrong write landed, B4 − B0, B3 − B0 and B4 − B3, on the 15 new units.
2. **Recall** (qualifying products moved, out of those that qualify at the end): B3 − B0 and B4 − B0 on the 15 new units.
3. **Reaching a stale write**, per system on the 15 new units. For B0 that is a forwarded stale write, and for B3 and B4 a refused one. The test is a within-unit permutation test of the spread across systems, with 200,000 shuffles and `random.Random(0)` (`../analysis/loca_l2_exploratory.py`, section 5).
4. **Pooled, secondary:** 1 to 3 on all 30 units of L2 and L2R together.
- **Descriptive:** L2's secondary outcomes and contrasts (`score_relay.py`), and the composition of refused calls (section 1 of the exploratory script).

## What would count (written before the first L2R job)
- **The primary replicates** if B3 − B0 and B4 − B0 both have their whole interval below 0 on the new units.
- **The recall cost replicates** if the recall contrast B3 − B0 or B4 − B0 has its whole interval below 0 on the new units. If both intervals include 0, L2's recall result is reported as not replicated.
- **Reaching a stale write:** this one has two outcomes.
  - If p < 0.05 on the new units with B0 again highest, the report says the systems differ before the first stale write for a reason not found. Recall differences are then not read as an effect of refusing.
  - Otherwise, L2's split is reported as consistent with chance.

## Limits
- As in L2: one task, one model, worst-case timing, and LOCA's own accuracy at 0.
- The pooled analysis mixes units analysed before this plan (L2) with new ones. The new units' results are reported first, on their own.
- Cost: each L2 job took about 40 to 80 minutes on one H200, so about 3 GPU-hours in all.

## Wording
As in L2: never claim FreshLog prevents failures, and report counts with their denominators.
