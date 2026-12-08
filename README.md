# FreshLog

Tool-using agents act on what they last saw: a file they viewed, a record they read. When that state changes underneath them, through their own edits, a script or another user, they can act on an outdated view. FreshLog keeps a versioned, lossless log of what the agent observed and of what changed since, so that an action based on an outdated view can be detected and answered with exactly what changed.

This repository holds FreshLog's code and the experiments behind the paper *FreshLog: Freshness-Aware Lossless Context Archives for Long-Horizon Tool-Using Agents*.

| Part | Folder |
|---|---|
| Refusing writes based on outdated reads, on LOCA-bench's mock services | [`experiments/loca/`](experiments/loca/) |
| The FreshLog engine (v1 and v2) and the stale-edit detector | [`freshlog/`](freshlog/) |
| Recorded SWE-agent and OpenHands runs: how often agents act on outdated views, with blind checks of the detector on both frameworks | [`experiments/recorded-runs/`](experiments/recorded-runs/), [`experiments/openhands/`](experiments/openhands/) |
| Decision points: replaying stale moments with and without FreshLog, on SWE-agent and on OpenHands | [`experiments/decision-points/`](experiments/decision-points/), [`experiments/openhands/`](experiments/openhands/) |
| Live SWE-agent runs with FreshLog v2 on all 500 tasks | [`experiments/live-runs/`](experiments/live-runs/) |

## Results

**LOCA-bench** ([`experiments/loca/`](experiments/loca/), Qwen3-32B, one task, pre-registered and replicated). Another user changes a product right after the agent reads it. Over all 30 units, the agent's write based on the old data landed for:

| System | Wrong writes that landed |
|---|---|
| B0: LOCA as it is | 34 of 81 changed products (42%) |
| B3: refused, reply gives the current record | 2 of 81 (2%) |
| B4: refused, FreshLog's reply gives only what changed | 1 of 81 (1%) |

In the pre-registered replication (15 new units), B4 − B0 was −35.9 points [−58.3, −13.9]. FreshLog's reply averaged 567 characters against 1,332 for the full record. An exploratory check found one cost: a refused call that moves several products also blocks the unchanged ones in it. This is a mechanism test with one task and one model, not a benchmark result.

**Recorded runs** ([`experiments/recorded-runs/`](experiments/recorded-runs/), 3,100 public runs from seven configurations). In the 2,500 recorded SWE-agent runs of *The Complexity Trap*, about one run in four has a stale flag: 14.0% to 36.8% of runs per configuration. In 98.3% to 99.8% of these flags the current content was still in the agent's context when it acted on the old one. In a blind review of 30 SWE-agent cases, all 20 of the detector's flags were stale reliance. It missed 3 stale cases, hidden by a Python warning at the start of the tool replies in one task.

**OpenHands** ([`experiments/openhands/`](experiments/openhands/), the same detector on a second framework). Flags are rarer: 60 of 5,000 sampled SWE-rebench runs (1.2%) and 243 of 6,055 SWE-Gym runs (4.0%). In a blind check, failed-edit flags were stale in 30 of 30 cases on SWE-Gym [89.3%, 100%] and 27 of 30 on SWE-rebench [79.4%, 95.5%]. Duplicate flags were not stale (0 of 22), so they are reported apart. At 445 of these stale moments, replayed single decisions show the opposite of the SWE-agent result below: right after a failed stale edit, FreshLog v1's edit check changed stale repeats by −9.6 points [−11.5, −7.7] compared with OpenHands' own error, and v2's reply by −8.9 [−11.6, −6.4].

**Decision points** ([`experiments/decision-points/`](experiments/decision-points/), Qwen3-32B answering at 574 recorded stale moments from SWE-agent runs). Right after a failed stale edit, FreshLog v1's edit check raised stale repeats compared with the recorded error, by +3.3 points [+2.1, +4.5]. FreshLog v2's reply showed no clear change in stale repeats (+0.4 points [−0.8, +1.6]). It cut re-checks from 83.3% to 12.5% of answers and raised moving on, for example running a test, from 6.2% to 50.2%. Before the stale edit, adding the current lines of the changed region changed stale repeats by −2.7 points [−3.9, −1.4] at 1.6% more prompt tokens, while FreshLog's stale labels changed them by −0.9 [−2.0, +0.1]. Each result is one decision, not a whole run.

**Live SWE-agent runs** ([`experiments/live-runs/`](experiments/live-runs/), Qwen3-32B on all 500 SWE-bench Verified tasks, three systems per task, plan fixed before the first job). All 1,500 runs finished. v2 did not lower stale write attempts: v2 − Baseline was +0.120 per run [−0.076, +0.332]. It refused every duplicate edit, so none ran (0 in 500 runs, against 240 for Baseline). It also solved fewer tasks: 82 of 497 (16.5%) against 106 (21.3%), a difference of −4.8 points [−8.2, −1.6], so the plan's no-loss margin of 5 points was not shown. Re-reading alone (R) raised stale write attempts by +0.504 per run [+0.018, +1.192]. The single-reply result above did not carry over to whole runs.

## Run the tests

Each part has tests that run on a laptop, with no GPU, container or dataset. The detector and engine tests use the environment that `freshlog/setup.sh --no-data` makes.

| Part | From | Command | Tests |
|---|---|---|---|
| Stale-edit detector | `freshlog/` | `.venv/bin/python -m fstale selftest` | 19 |
| FreshLog engine | `freshlog/` | `.venv/bin/python -m poc.tests.<name>` for `test_v2`, `test_winsim`, `test_score` and `test_rollout`, and `test_engine` with pytest | 17, 21, 5, 8 and 2 |
| Decision points | `experiments/decision-points/` | `bash tests/run_all.sh` (about 2 minutes, with one small download) | 103 |
| Live runs | `experiments/live-runs/` | `python3 analysis/test_a7_analysis.py`, then the hook test in that folder's README | 5 and 9 |
| OpenHands adapter and replay | `experiments/openhands/` | `python3 code/tests/test_oh_adapter.py` (needs `pyarrow`), then `test_oh_rebuild.py`, `test_score_openhands.py` and `test_v2_condition.py` in the same folder | 6, 5, 7 and 9 |
| LOCA-bench relay | `experiments/loca/` | `python3 relay/test_relay.py` and `python3 relay/test_score_relay.py` | 9 and 3 |

The checks of the detector on SWE-agent runs re-run it on the downloaded recorded runs. [`experiments/recorded-runs/`](experiments/recorded-runs/) gives their commands.

## What you can rerun, and what it needs

| What | Needs | Where |
|---|---|---|
| Every test | a laptop with Python 3.11 or newer and PyYAML, plus pyarrow for the OpenHands adapter's test | "Run the tests" above |
| The tables and figures from the stored outputs | a laptop | each experiment's README. The OpenHands audit and replay are published as aggregates, so they cannot be recomputed from this repository |
| The 3,100-run table | a laptop and about 3 GB of downloads (20 GB unpacked), which the download step checks against the published checksums | [`experiments/recorded-runs/`](experiments/recorded-runs/) |
| The OpenHands flag counts | a laptop and the two datasets from Hugging Face | [`experiments/openhands/`](experiments/openhands/) |
| The GPU runs again | a GPU machine or cluster, as below | each experiment's `pipeline/` or `htcondor/` folder |

All GPU jobs ran on the HTCondor pool of the Center for High Throughput Computing (CHTC) at the University of Wisconsin–Madison, each on one NVIDIA H200 GPU (141 GB) and inside Apptainer containers. Qwen3-32B was served in bf16 by vLLM 0.8.5.post1, with a context of 122,880 tokens.

| Experiment | GPU jobs | Each job asked for |
|---|---|---|
| Decision points on SWE-agent | 8 jobs of about 2 hours each (the warnings and re-reading), and 2 of about 1 hour (the verdict reply) | one GPU with at least 120,000 MB, 8 CPUs, 96 GB of memory, 160 GB of disk |
| Live SWE-agent runs | 500 jobs, one per task: one GPU serves the task's three runs side by side, each run limited to 2 hours | one such GPU, 12 CPUs, 128 GB of memory, 220 GB of disk |
| OpenHands replay | 8 jobs, about 13.5 GPU-hours in all | as for the decision points |
| LOCA-Bench | 9 jobs: 6 repeats, a smoke test and two probes | one such GPU, 8 CPUs, 96 GB of memory, 180 GB of disk |

The detector, the analyses and the builds of each experiment's inputs need only CPUs. To run the GPU jobs elsewhere you need Linux, an NVIDIA GPU with that much memory, Apptainer, and internet access for the builds and the model download. The job files are HTCondor submit files, and [`experiments/loca/README.md`](experiments/loca/README.md) shows the same scripts on a single machine.

## Fixes after the experiments

The experiments ran a version of FreshLog v2 whose conflict reply could give a wrong reason. After refusing a merge for safety, it said that the quoted text occurs more than once in the old version, even when it occurs once. [`v2.py`](freshlog/poc/freshlog/v2.py) now gives that reason only when it is true, on a line of its own. Nothing else changes: rebuilt with the fixed file, the decision-point v2 run's inputs differ only in the 36 replies that carried the sentence, which was false in 34 of them. The version the experiments ran is kept as [`v2_as_run.py`](freshlog/poc/freshlog/v2_as_run.py), and their scripts and checks use it, so every result here reproduces. The READMEs of [`experiments/decision-points/`](experiments/decision-points/), [`experiments/live-runs/`](experiments/live-runs/) and [`experiments/openhands/`](experiments/openhands/) give the counts.

The detector's OpenHands parser used to pair each tool reply with its call by id, which gives some calls the wrong reply when a recording reuses ids. It now pairs each call with the reply that follows it. The 3,100-run table does not change, because its 500 OpenHands runs have unique ids. The OpenHands study gave every call its own id before it ran the detector, so the old pairing did not affect it either ([`experiments/openhands/`](experiments/openhands/)).

## Acknowledgments

The GPU jobs ran on the Center for High Throughput Computing (CHTC) at the University of Wisconsin–Madison.

## License

MIT (`LICENSE`). Third-party code and data keep their own licenses, listed in each experiment's README.
