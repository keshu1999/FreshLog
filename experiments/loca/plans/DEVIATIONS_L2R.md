# Deviations from ANALYSIS_PLAN_L2R.md (LOCA relay replication, repeats 4–6)

> **Public copy.** This copy changes only internal names, cluster job and commit IDs, and file paths. The job reports and gate outputs it mentions are not included in this repository. The gate can be run again on the archives in `../data/` (`../README.md`).

Written Nov 30, after the three L2R jobs.

## Deviations
None.
- The plan was committed on Nov 30 at 14:49, before the first L2R job was submitted (14:53).
- All three jobs exited normally and passed the gate in the job. The gate run again on the laptop on each archive gave output identical to the job's. No job was resubmitted.
- The analysis ran as the plan says, with the committed scripts `score_relay.py` and `../analysis/loca_l2_exploratory.py`. Neither was edited after the plan was frozen.

## Added after the L2R results were read (Nov 30, not deviations)
- **Follow-up checks:** `../analysis/loca_l2r_followup.py`, with output in `../results/relay/relay_followup_r1to6.md`. They are exploratory and change no planned number. They cover three things:
  - recall split by whether an episode reached a stale write
  - the products a refusal blocked
  - two store effects and the outcomes without them
- **Why the follow-up was written:**
  - L2's write-up split recall by whether B3 or B4 refused anything, and compared those episodes with all of B0's episodes in the same units. That compares unlike episodes.
  - Whether an episode reaches a stale write is decided before the systems differ, so splitting on it compares like with like.
- **A store detail found while reading one episode** (repeat 5, B4 state0, which has a changed product that still qualified at the end):
  - LOCA's mock store replaces a product's whole `meta_data` list when an update sets it. The relay's own change sends the full list for this reason (`relay.py`, `FlipLowSelling.change`).
  - In that episode, Qwen's batch update set only the product type, so 7 products lost their sales fields. The grader's rule, which `score_relay.py` copies, then reads 0 sales, so they count as qualifying.
  - No other episode in the six repeats is affected.
  - The planned outcomes are reported as scored. Section C of the follow-up gives them with this effect removed. The only changes are B4's wrong writes on the new units, 1 of 42 instead of 0 of 42 if any clearance category counts, and one product in B4's recall denominator.
- **A cosmetic point:** the exploratory script prints "LOCA relay L2" in its title for any archives. So `relay_exploratory_r456.md` and `relay_exploratory_r1to6.md` carry that title. The script was left unchanged.
