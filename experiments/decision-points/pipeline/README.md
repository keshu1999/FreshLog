# Running the decision-point jobs on an HTCondor pool

These are the job files both runs used, on the HTCondor pool of the Center for High Throughput Computing (CHTC) at UW–Madison. For this repository only their header comments, a few paths and log messages, and the documentation inside the FreshLog code snapshot changed. They have not been re-run in this layout. Lines such as `+WantGPULab`, `+GPUJobLength`, `HasCHTCStaging` and the `osdf:///chtc/staging/...` URLs are specific to that pool. Adapt them to yours.

Everything heavy runs inside a job. On the access point you only use `cd`, `ls` and the `condor_*` commands. Every job prints a header (the code version from `common/VERSION`, the machine, its resources) and `CHECKPOINT` lines, so `condor_tail <job id> | grep CHECKPOINT` shows its progress.

## Before the first job, on your own computer

From `experiments/decision-points/`:

1. `bash tests/run_all.sh` checks the job scripts offline in about 2 minutes, with a fake vLLM, a mock server and a submit-file linter. It needs internet for one small download. `--docker` also runs the job scripts inside Linux and the Step 5 build end to end. That part needs Docker, and `SELECTED_RAW` pointing at a folder of recorded Qwen3-32B trajectories (`Q_MASK/` and `Q_RAW/`).
2. `NETID=<your NetID> bash tools/make_site_inc.sh` writes `pipeline/site.sub.inc` (your NetID and /staging paths). Every submit file includes it, and git ignores it.
3. After changing anything in `pipeline/`, `bash tools/stamp_version.sh` updates `common/VERSION`.
4. Copy `experiments/decision-points/` to the access point, and `cd` into its `pipeline/` folder.

## The steps, in order

| Step | Submit file | What it does | Time once started |
|---|---|---|---|
| 1 | `01_build/build.sub` | Interactive build job: `condor_submit -i build.sub`, then `bash build_sifs.sh` at the job's prompt, then `exit`. Builds the vLLM container and a SWE-bench task container from digest-pinned images, checks them and moves them into /staging. | 20-60 min |
| 2 | `02_model/model.sub` | Downloads Qwen3-32B at the pinned revision, checks every file against `qwen3_32b_manifest.tsv` and packs it into one tar, which HTCondor copies to /staging. `verify.sub` re-checks that tar later. | 30-90 min |
| 3 | `03_probe/probe.sub` | What a GPU machine allows: Apptainer, overlays, internet, the GPU. | 5-15 min |
| 4a | `04_smoke/preflight.sub` | vLLM start-up check on the real container with random weights. | 5-10 min |
| 4 | `04_smoke/smoke.sub` | vLLM with Qwen3-32B and three recorded requests, once with the recorded setup's flags (Phase A) and once with the settings both runs used (Phase B). In our runs the first request of a run took 0.6 to 1.8 s with thinking off and 12 to 18 s with thinking on, a mid-run request 3.1 s and a long one 24 s. | 40-75 min |
| 5 | `05_poc/build.sub` | CPU job: downloads the 2,500 recorded runs, finds the stale moments, rebuilds every request and file with the FreshLog code at commit 33dd8b3 (`freshlog-measurement-33dd8b3.tar` plus `patches/`), and returns `poc_inputs.tgz`. | about 5 h |
| 6a | `06_poc_sample/pilot.sub` | One shard of 96 on the real sampler, to measure speed and set `NSHARDS`. | 30-60 min |
| 6 | `06_poc_sample/sample.sub` | The v1 run: 10 conditions x 50 answers per moment, 8 shards. | about 2 h each |
| v2 | `07_v2_check/a5.sub` | The v2 run: B0 and V2 x 30 answers per moment, 2 shards. | about 1 h each |

Step 6 reads `05_poc/poc_inputs.tgz`. To skip Step 5, put the release asset `decision-points-v1-inputs.tgz` there under that name. The v2 run reads `07_v2_check/poc_inputs.tgz`, which is the release asset `decision-points-v2-inputs.tgz`, or the output of `analysis/build_a5_inputs.py`.

Each sampling job returns `poc_raw_<shard>.tgz`, the raw answers that `../data/` keeps from both runs, and a `poc_sample_report_<shard>.txt`.

## Two problems these files work around

- **No tool calls with the recorded setup's flags.** The recorded runs' vLLM command uses the `deepseek_r1` reasoning parser. In vLLM 0.8.5, with thinking off, that parser returns the whole reply as reasoning and no tool calls. The smoke test measures this (Phase A gave 0 of 2 tool calls), so both runs serve the model without the reasoning parser (Phase B, `common/lib.sh`). Phase B passed all checks with 5 of 5 tool calls.
- **HTCondor's GPU name.** HTCondor names the job's GPU by its UUID in `CUDA_VISIBLE_DEVICES`, and vLLM 0.8.5 crashes on that form. `common/pyfix/sitecustomize.py` teaches the one vLLM function involved to map the UUID to the GPU's index. `CUDA_VISIBLE_DEVICES` itself is never changed.

## The pool's rules these files follow

| Rule (CHTC guide) | How the files follow it |
|---|---|
| Build containers only in an interactive build job | Only `01_build` builds, with `condor_submit -i` and `+IsBuildJob = true`. |
| Large outputs reach /staging through `transfer_output_remaps` | The model tar is remapped to `file:///staging/...`. No batch job writes to /staging. |
| Few files in /staging, each with its version in its name | 3 files: the two containers and the model tar. Images are pinned by digest. |
| 1-30 GB inputs use `osdf:///`, larger ones `file:///` | The containers use `osdf:///chtc/staging/...`, the 65.5 GB model tar `file:///staging/...`. |
| GPU jobs ask for a GPU class and length | One GPU with at least 120,000 MB (an H200 on that pool), `+GPUJobLength = "short"`, `+is_resumable = true`. |
| Never set `CUDA_VISIBLE_DEVICES` | No script sets it. |

## Files

| File | What it does |
|---|---|
| `common/versions.env` | every pinned version: image digests, model revision, context length, GPU size, the FreshLog code snapshot and its checksum |
| `common/lib.sh` | shared helpers, including the vLLM server command |
| `common/VERSION` | code version, printed by every job (`tools/stamp_version.sh`) |
| `common/verify_tar.py` | re-checks the model tar in one pass without unpacking |
| `common/nvml_util.py`, `common/pyfix/` | GPU memory through vLLM's NVML copy, and the UUID fix |
| `01_build/` | the build job and `build_sifs.sh` |
| `02_model/` | download, verification and packing of the weights, and the manifest |
| `03_probe/` | the GPU-machine probe |
| `04_smoke/` | preflight and smoke test, `smoke_client.py` and three recorded requests in `fixtures/` |
| `05_poc/` | the build job, the case screen and builder, the FreshLog code snapshot and the patches applied to it |
| `06_poc_sample/` | the sampler (`poc_sample.py`) and the pilot and full-run submit files |
| `07_v2_check/` | the v2 run's submit file and v2's verdict per moment (`v2_replies.csv`) |
