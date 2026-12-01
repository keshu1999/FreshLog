# LOCA-bench: refusing writes based on outdated reads

An agent reads a record, another user changes it, and the agent then writes based on what it read. This experiment asks two questions. Does refusing such a write keep wrong data out of the store? And does FreshLog's reply, which gives only what changed, work as well as handing back the whole current record?

It runs [LOCA-bench](https://github.com/hkust-nlp/LOCA-bench) (commit `8b6fac49`) with Qwen3-32B served by vLLM. A small relay (`relay/relay.py`, standard-library Python) sits on the stdio line between LOCA and its mock WooCommerce service. It versions every record the agent reads or writes, and it can change a record as "another user" through the service's own tools.

## Systems

| System | What happens to a write based on an outdated read |
|---|---|
| B0 | It goes through (LOCA as it is) |
| B3 | Not applied. The reply gives the record's current data (a re-read baseline) |
| B4 | Not applied. The reply gives only what changed since the agent last saw the record (FreshLog) |

The reply starts with `Error: `, as the service's own failures do. In B3 and B4 the agent has now been shown the change, so a write sent again goes through.

## Design

- **Task:** FilterLowSellingProducts, in the five states LOCA's 8K configuration defines (seeds 42, 123, 456, 789 and 2024). Each state has 36 products, and 12 of them qualify for the clearance category. The agent must move those and email the subscribers.
- **The change:** right after Qwen's first read of the products, the relay picks 3 qualifying products and records 12 more sales for each. They no longer qualify, so moving one is a wrong write. The choice is seeded by task, state and repeat, so all three systems change the same products. A chosen product the agent never reads is not changed.
- **Model:** Qwen3-32B (revision `9216db57`) with thinking on and LOCA's own sampling (temperature 1.0), served by vLLM 0.8.5.post1 on one H200.
- **Unit:** (repeat, state). Each unit runs in all three systems. Intervals are paired bootstrap intervals over units (2,000 resamples, seed 0, 95% percentile).
- **Primary outcome:** "wrong write landed", the changed products that end up in the clearance category, out of all changed products.
- **Pre-registered.** The plans were fixed before their runs: `plans/ANALYSIS_PLAN_L2.md` (repeats 1–3, frozen Nov 26, 2026) and `plans/ANALYSIS_PLAN_L2R.md` (the replication, repeats 4–6, frozen Nov 30, 2026). Every later change is recorded with its reason in `plans/DEVIATIONS_L2.md` and `plans/DEVIATIONS_L2R.md`.

The stages are named L1 (setup checks), L2 (the first relay study, repeats 1–3) and L2R (its replication, repeats 4–6).

## Results

**Wrong write landed**, out of the changed products:

| Runs | B0 | B3 | B4 | B4 − B0 | B3 − B0 |
|---|---|---|---|---|---|
| L2: repeats 1–3 (15 units) | 20/42 (48%) | 1/36 (3%) | 1/39 (3%) | −45.1 points [−62.2, −28.9] | −44.8 [−62.2, −28.2] |
| L2R: repeats 4–6 (15 new units) | 14/39 (36%) | 1/45 (2%) | 0/42 (0%) | −35.9 [−58.3, −13.9] | −33.7 [−55.6, −12.8] |
| All 30 units (secondary) | 34/81 (42%) | 2/81 (2%) | 1/81 (1%) | −40.7 [−55.1, −27.4] | −39.5 [−53.6, −26.6] |

- **The primary result replicated.** On the 15 new units, both intervals lie wholly below 0, which is the replication plan's rule.
- **FreshLog's reply did as well as the full re-read, with a shorter reply.** Over all 30 units, B4 − B3 is −1.2 points [−6.0, +2.8], and a refusal averaged 567 characters in B4 against 1,332 in B3.
- **Each wrong write that landed in B3 or B4** was a write sent again after its refusal, which by design goes through.
- **Recall,** the qualifying products moved. L2's drop in B3 and B4 did not replicate under the replication plan's rule. On the new units, B3 − B0 is −4.3 points [−31.2, +22.9] and B4 − B0 is −17.3 [−46.1, +11.9]. Over all 30 units, B4 moved fewer qualifying products than B0: 69/280 (25%) against 131/279 (47%), −22.3 points [−41.2, −2.1].
- **Where the recall gap comes from** (exploratory, written after the results were read). A refused call that moves several products also blocks the unchanged ones in it. 23 qualifying products in B3 and 11 in B4 were blocked this way and never moved. The rest of the gap comes from parts of the runs where the three systems act the same.
- **Reaching a stale write.** The systems are identical until an episode's first stale write, so this share should not differ by system. On the new units it was 7, 9 and 5 of 15 in B0, B3 and B4 (within-unit permutation test, p = 0.48). L2's split (12, 6 and 6 of 15, p = 0.12) is consistent with chance.
- **Task accuracy stayed at 0.** LOCA's accuracy was 0.00 in every system, and the grader's category check, recomputed with the grader's own rule from the store's final data, passed in 0 of 30 episodes per system. So this is a mechanism test, scored from the relay's log.

The full tables are in `results/relay/` and the follow-up checks in `results/relay/relay_followup_r1to6.md`.

## Limits

- One task and one model, with 30 units per system. It is a mechanism test, not a benchmark result.
- Worst-case timing: the change comes right after the read. Real conflicts are rarer.
- Each system's episode is a separate sample, matched to the others only by its starting state. Per-episode outcomes such as recall and steps vary a lot at temperature 1.0.
- The pooled analysis mixes L2's units, analysed before the replication plan was written, with the new ones. The new units are reported first, on their own.

## Setup checks (L1)

Four checks of the stack and the model ran before the relay study, from Nov 17 to Nov 20, 2026. Their archives are in `data/`.

- **Smoke test:** two tasks (state seed 42, the 8K configuration, the react strategy). The stack worked end to end. Both episodes ended after 2 steps, with accuracy 0.
- **Behaviour probe:** all 15 task types with thinking off. Accuracy was 0 on all 15.
- **Thinking probe:** the same with thinking on. LOCA's client gives up after 60 s without a byte, so the proxy (`harness/loca_proxy.py`) keeps the connection alive while long answers are generated. Accuracy stayed at 0 of 15. The analysis plan attributes the zero accuracy in both probes to a file-path bug in LOCA. FilterLowSellingProducts was the task where Qwen wrote to records it had read: it moved 6 products right after one read of all of them. The relay study uses that task.
- **Write audit:** `analysis/loca_write_audit.py` sorts LOCA's 280 tools in 14 services by whether they change state, from the tool lists the proxy saved in the two probes. Across the probes, the agent called tools that write 105 times, tools that read 185 times, and tools whose effect depends on the arguments (SQL, shell or Python) 148 times (`results/write_audit/`).

## Reproduce the numbers

Python 3.8 or newer, standard library only, a few minutes on a laptop. From this folder:

```bash
# Tests (no LOCA code runs)
python3 relay/test_relay.py
python3 relay/test_score_relay.py

# The planned analyses
python3 relay/score_relay.py data/loca_relay_r{1,2,3}_out.tgz --csv results/relay/relay_targets_r123.csv > results/relay/relay_analysis_r123.md
python3 relay/score_relay.py data/loca_relay_r{4,5,6}_out.tgz --csv results/relay/relay_targets_r456.csv > results/relay/relay_analysis_r456.md
python3 relay/score_relay.py data/loca_relay_r{1,2,3,4,5,6}_out.tgz > results/relay/relay_analysis_r1to6.md

# Exploratory checks, written after the results were read
python3 analysis/loca_l2_exploratory.py data/loca_relay_r{1,2,3}_out.tgz > results/relay/relay_exploratory_r123.md
python3 analysis/loca_l2_exploratory.py data/loca_relay_r{4,5,6}_out.tgz > results/relay/relay_exploratory_r456.md
python3 analysis/loca_l2_exploratory.py data/loca_relay_r{1,2,3,4,5,6}_out.tgz > results/relay/relay_exploratory_r1to6.md
python3 analysis/loca_l2r_followup.py data/loca_relay_r{1,2,3,4,5,6}_out.tgz > results/relay/relay_followup_r1to6.md

# Write audit (reads the two probe archives and also writes results/write_audit/tools.csv)
python3 analysis/loca_write_audit.py > results/write_audit/audit.txt

# The relay's setup gate, on one repeat's archive
mkdir -p /tmp/loca_r1 && tar -xzf data/loca_relay_r1_out.tgz -C /tmp/loca_r1
python3 relay/score_relay.py --gate /tmp/loca_r1 --expect 5
```

These commands regenerate every file in `results/` byte for byte, so `git status` stays clean. The gate prints its setup checks and ends with `relay gate: PASS (0 failed checks)` for each of the six repeats.

## Run it again on a GPU

What we used for each job: one NVIDIA H200 (141 GB), 8 CPUs, 96 GB of memory, about 180 GB of disk, Apptainer, and internet access for the builds. We ran the jobs on an HTCondor pool (`htcondor/README.md`). The steps below run the same scripts on a single Linux machine. They follow from the scripts but have not been tested this way.

```bash
LOCA=$PWD                                    # this folder
RUN=$HOME/loca_run && mkdir -p "$RUN" && cd "$RUN"
. "$LOCA/common/versions.env" && . "$LOCA/common/loca.env"

# 1. Containers: vLLM pinned by digest, LOCA-bench from its definition file (add --fakeroot if a plain build fails)
apptainer build "$VLLM_SIF_NAME" "$VLLM_IMAGE"
(cd "$LOCA/container" && apptainer build "$RUN/$LOCA_SIF_NAME" loca.def)

# 2. The model (65.5 GB), every file checked against model/qwen3_32b_manifest.tsv
TAR=0 WORK="$RUN" bash "$LOCA/model/model.sh"

# 3. The job's files, side by side, as the job expects them
cp -r "$LOCA/common" "$LOCA/model/qwen3_32b_manifest.tsv" "$LOCA"/harness/* \
      "$LOCA"/relay/{run_relay.sh,relay.py,score_relay.py,relay_shims} "$RUN"/

# 4. One relay repeat. LOCA_RUN can also be smoke (the default), probe or think.
LOCA_RUN=relay LOCA_REPEAT=1 LOCA_WORKERS=5 LOCA_SMOKE_SECONDS=10800 bash smoke_loca.sh
```

The job writes `smoke_report.txt`, which ends with the gate's result, and `loca_smoke_out.tgz`, the archive the analyses read. `htcondor/build_loca_sif.sh` also runs checks inside the new LOCA container (the pinned commit, imports, servers and launchers), which the plain build above skips.

## Files

| Folder | What it holds |
|---|---|
| `relay/` | the relay (FreshLog for records), its `uv` launcher, the scorer and setup gate (`score_relay.py`), and their tests |
| `harness/` | the job: starts vLLM, runs the proxy between LOCA and vLLM, runs LOCA, checks the run |
| `container/` | the LOCA-bench container definition, its launchers, and the build record of the container we used (`build_info.txt`) |
| `common/` | pinned versions and shared shell helpers |
| `model/` | the model download and its checksum manifest |
| `analysis/` | the exploratory and write-audit scripts |
| `plans/` | the pre-registered analysis plans and their deviation logs |
| `data/` | the archives of the 9 GPU jobs, with `SHA256SUMS` |
| `results/` | every table, regenerated by the commands above |
| `htcondor/` | the submit files for an HTCondor pool |

The job scripts are the ones that ran. For this repository, comments and printed messages lost internal names, paths follow the new layout, and pins that LOCA never used were dropped from `common/versions.env`.

## Data

`data/` holds the outputs of 9 GPU jobs: the 6 relay repeats (`loca_relay_r1_out.tgz` to `loca_relay_r6_out.tgz`), the smoke test and the two probes. Each archive has LOCA's outputs (trajectories, evaluations and the store's final data), the relay's event logs and the proxy's request log. Owner names in the tar headers were blanked for publication, and the files inside are as the jobs wrote them. Check them with `shasum -a 256 -c SHA256SUMS` (or `sha256sum -c SHA256SUMS`) in `data/`.

## Third-party code and data

- **LOCA-bench** (MIT License, Copyright (c) 2025 LOCA-bench Contributors). The container builds it at the pinned commit, and the archives contain task data its environments generated (`data/LICENSE-LOCA-bench.txt`).
- **Qwen3-32B** by the Qwen team, revision `9216db57`. The archives contain its outputs.
- **vLLM** 0.8.5.post1, as the `vllm/vllm-openai` image pinned by digest. The server command in `common/lib.sh` follows `scripts/start_vllm_server.sh` from the Complexity Trap release (JetBrains Research).
