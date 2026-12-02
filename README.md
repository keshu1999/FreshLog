# FreshLog

Tool-using agents act on what they last saw: a file they viewed, a record they read. When that state changes underneath them, through their own edits, a script or another user, they can act on an outdated view. FreshLog keeps a versioned, lossless log of what the agent observed and of what changed since, so that an action based on an outdated view can be detected and answered with exactly what changed.

This repository holds FreshLog's code and the experiments behind its evaluation. It is being assembled one finished part at a time.

| Part | Folder | Status |
|---|---|---|
| Refusing writes based on outdated reads, on LOCA-bench's mock services | [`experiments/loca/`](experiments/loca/) | added |
| The FreshLog engine (v1 and v2) and the stale-edit detector | [`freshlog/`](freshlog/) | added |
| Recorded SWE-agent and OpenHands runs: how often agents act on outdated views | | to be added |
| Decision points: replaying stale moments with and without FreshLog | [`experiments/decision-points/`](experiments/decision-points/) | added |
| Live SWE-agent runs with FreshLog v2 | [`experiments/live-runs/`](experiments/live-runs/) | added, results after each half's setup check |

## Results so far

**LOCA-bench** ([`experiments/loca/`](experiments/loca/), Qwen3-32B, one task, pre-registered and replicated). Another user changes a product right after the agent reads it. Over all 30 units, the agent's write based on the old data landed for:

| System | Wrong writes that landed |
|---|---|
| B0: LOCA as it is | 34 of 81 changed products (42%) |
| B3: refused, reply gives the current record | 2 of 81 (2%) |
| B4: refused, FreshLog's reply gives only what changed | 1 of 81 (1%) |

In the pre-registered replication (15 new units), B4 − B0 was −35.9 points [−58.3, −13.9]. FreshLog's reply averaged 567 characters against 1,332 for the full record. An exploratory check found one cost: a refused call that moves several products also blocks the unchanged ones in it. This is a mechanism test with one task and one model, not a benchmark result.

**Decision points** ([`experiments/decision-points/`](experiments/decision-points/), Qwen3-32B answering at 574 recorded stale moments from SWE-agent runs). Right after a failed stale edit, FreshLog v1's edit check raised stale repeats compared with the recorded error, by +3.3 points [+2.1, +4.5]. FreshLog v2's reply showed no clear change in stale repeats (+0.4 points [−0.8, +1.6]). It cut re-checks from 83.3% to 12.5% of answers and raised moving on, for example running a test, from 6.2% to 50.2%. Before the stale edit, adding the current lines of the changed region changed stale repeats by −2.7 points [−3.9, −1.4] at 1.6% more prompt tokens, while FreshLog's stale labels changed them by −0.9 [−2.0, +0.1]. Each result is one decision, not a whole run.

**Live SWE-agent runs** ([`experiments/live-runs/`](experiments/live-runs/), Qwen3-32B on all 500 SWE-bench Verified tasks, three systems per task, plan fixed before the first job). The results will be added after each half's setup check. In the 10-task pilot, all 30 runs finished, and stale write attempts were rare: 6 in 30 runs.

## Authors

Keshav Sharma, Maithil Mehta and Sayonika Das.

- **Keshav Sharma:** the FreshLog v2 improvements to the engine, the GPU-cluster pipeline, the decision-point experiments and their analysis, and the LOCA-bench experiment.
- **Maithil Mehta:** the FreshLog engine, the stale-edit detector, the replay and scorer, and the live SWE-agent runs.
- **Sayonika Das:** the OpenHands study, the stale-decision instrumentation and the blinded-review calibration.

## Acknowledgments

The GPU jobs ran on the Center for High Throughput Computing (CHTC) at the University of Wisconsin–Madison.

## License

MIT (`LICENSE`). Third-party code and data keep their own licenses, listed in each experiment's README.
