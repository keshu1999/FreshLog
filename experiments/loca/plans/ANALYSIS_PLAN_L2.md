# Analysis plan, LOCA relay runs (L2), frozen Nov 26 before the first run

> **Public copy.** This plan was frozen in the authors' private working repository before the runs it governs. This copy changes only internal names, cluster job and commit IDs, and file paths, to fit this repository. The questions, design, outcomes, analysis and decision rules are word for word.

**Question:** another user changes a record after the agent has read it. Does refusing the agent's stale write (B3, B4) keep wrong writes out of the store, compared with LOCA as it is (B0)? Does FreshLog's reply, which gives only what changed (B4), do as well as a full re-read (B3)?

## Design
- **Task:** FilterLowSellingProducts, the five states LOCA's 8K config defines (seeds 42, 123, 456, 789, 2024).
  - Each state has 36 products. 12 qualify: in stock more than 90 days and fewer than 10 sales in the last 30 days.
  - The agent must move the qualifying products to the category "Outlet/Clearance" and email the subscribers.
  - Why this task: it is the one LOCA task where Qwen wrote to records it had read. In the thinking-on probe it moved 6 products right after one read of all of them (`../README.md`, "Setup checks").
- **Model and settings:** Qwen3-32B with thinking on, LOCA's own sampling (temperature 1.0, top_p 1.0, and top_k 20 from the model's defaults), and the proxy's keep-alive. All LOCA settings are as in the thinking-on probe.
- **The change by another user** (`relay.py`, plan `flip_low_selling`, the same in all three systems):
  - After Qwen's first read of the products, the relay picks 3 of the qualifying products, seeded by task, state and repeat.
  - For each, it records 12 more sales: both 30-day counters and both total counters go up by 12, and the label goes from low_selling to normal_selling, as LOCA's generator labels such products.
  - These products no longer qualify. The grader recomputes its answer from the store's final data, so moving one counts as wrong.
- **Systems.** Only the reply to a stale write differs:

  | System | What happens to a write based on old data |
  |---|---|
  | B0 | It goes through (LOCA today) |
  | B3 | Not applied. The reply gives the record's current data (re-read baseline) |
  | B4 | Not applied. The reply gives only what changed since the agent last saw the record (FreshLog) |

  In B3 and B4, a write sent again goes through.
- **Runs:** one job per repeat, 3 systems × 5 states, all on one GPU.
  - Repeat 1 is the pilot.
  - Repeat 2 runs after the pilot's gate passes. The pilot is checked for setup errors only, not for outcomes, before repeat 2 is submitted.
  - A third repeat is decided by time alone, before repeat 2's outcomes are seen.
- **Gate** (`score_relay.py --gate`, written into each job's report). All three systems ran, every episode finished, and one relay carried each episode's WooCommerce calls. Every WooCommerce call in the trajectories passed through the relay. The plan chose products once per episode, and the same products in every system. There were no relay errors. B0 refused nothing. B3 and B4 refused every stale write, and each refusal reached the agent.
  - A job that fails the gate for a setup reason is kept and reported as a setup failure, and its outcomes are not analysed.

## Outcomes
**The unit is a changed product,** 3 per episode. Products are paired across systems by (repeat, state), because all three systems change the same ones.

**The primary outcome** is the share of changed products that end up in the clearance category, called "wrong write landed". It is reported per system, with the contrasts B4 − B0, B3 − B0 and B4 − B3. Each uses a paired bootstrap over (repeat, state) units: 2,000 resamples, seed 0, 95% percentile interval (`score_relay.py`).

**Secondary outcomes,** the same contrasts, reported as descriptive:
- **Per changed product:**
  - the agent wrote to it after the change
  - its first write was based on the old data
  - it re-read the product first
  - in B3 and B4: the write was refused, and it was resent after the refusal
- **Per episode:**
  - the qualifying products moved (recall)
  - other wrong moves
  - the grader's category check, recomputed with the grader's own rule from the final data
  - LOCA's accuracy
- **Cost:** steps, completion tokens, and the characters of the refusal replies.

## What would count
- **Refusal works** if B3 and B4 land fewer wrong writes than B0.
- **FreshLog's reply works as well as the re-read** if B4 lands no more wrong writes than B3, with a shorter reply.
- **A cost** if recall falls in B3 or B4, that is, if the agent stops moving correct products after a refusal.

## Limits, stated in advance
- **A mechanism test.** One task, one model, 10 to 15 episodes per system. It is not a benchmark result.
- **Worst-case timing.** The change comes right after the read, which is the worst moment for staleness. Real conflicts are rarer.
- **LOCA's accuracy will likely stay at 0.** LOCA's file-path bug left both probes at 0 of 15. The category part is scored separately, with the grader's own rule.
- **B0's count depends on Qwen.** B0's wrong writes depend on Qwen moving the changed products at all. In the probe, it moved 6 of the 12 qualifying products.

## Wording and freezing
- **Wording:** never claim FreshLog prevents failures. Report counts with their denominators.
- **Not changed after seeing the data:** the outcomes, the contrasts, the unit and the change plan.
