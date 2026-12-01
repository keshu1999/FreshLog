# Analysis plan, check A5 (frozen Nov 20, before the run)

> **Public copy.** This plan was frozen in the authors' private working repository on Nov 20, before the run it governs. A5 is the v2 run described in `../README.md`. This copy changes only internal names and file paths (relative to `experiments/decision-points/`). The question, data, outcomes, analysis and decision rules are word for word.

**Question:** right after a failed stale edit, does Qwen3-32B act differently when the tool's reply is FreshLog v2's verdict (V2) instead of SWE-agent's recorded error (B0)?

**Data:** the 574 main-analysis moments of the v1 run. B0 and V2 get 30 samples each, with temperature 0.8, top_p 1.0 and the v1 run's seeds. Both are scored with the v1 scorer through `analysis/score_samples.py`.

**The two prompts differ only in the tool message.** That is checked for every moment by `analysis/build_a5_inputs.py`. V2 is one of three replies, from v2's verdict:

| v2's verdict | Moments | Reply |
|---|---|---|
| already applied | 339 | "No change made …" |
| clean merge | 22 | "Not applied … Proposed result …" |
| conflict | 213 | "Not applied … now read …" (includes the 36 clean merges that were not safe to apply) |

**Primary outcome:** the stale-repeat rate, V2 − B0, over all 574 moments. It uses `analysis/analysis_v2/decision_points.py --contrasts V2-B0`, with the default task-level bootstrap (95% interval, seed 0).

**Secondary outcomes,** the same contrast for each:
- re-check rate
- current-anchor edit rate (scorer label `fresh_edit`)
- the "other" rate (actions that are neither edits nor re-checks, for example running a test)

**Reported by verdict:** the same contrasts within already applied, conflict and clean merge. These are descriptive, and the clean-merge group is small (22).

**What would count as a better reply:**
- for already-applied moments: fewer stale repeats and more "other" (moving on)
- for conflicts and proposed merges: fewer stale repeats and more current-anchor edits

**Wording rules:** no claim that v2 prevents failures. A current-anchor edit is not evaluated for correctness. This is one decision, not whole runs.

**Not changed after seeing the data:** the outcomes, the contrasts and the verdict groups above.
