# Running the live jobs on an HTCondor pool

These are the job files the pilot (A6) and the full run (A7) used, on the HTCondor pool of the Center for High Throughput Computing (CHTC) at UW–Madison. For this repository only their header comments, a few paths and account names, and the docstrings of the FreshLog code inside `15_systems/` changed. They have not been re-run in this layout. Lines such as `+WantGPULab`, `+GPUJobLength`, `HasCHTCStaging` and the `osdf:///chtc/staging/...` URLs are specific to that pool. Adapt them to yours.

Everything heavy runs inside a job. On the access point you only use `cd`, `ls` and the `condor_*` commands, plus `16_pilot/a7_extract.py` at low priority when the jobs are done.

## Before the first job

1. **Your account's settings.** The live job (step 16) reads `accounts/<your user name>/site.sub.inc` and `agent.sub.inc`, and `accounts/README.md` says how to make them. Steps 12, 14 and 15 read the same two files from this folder, so copy them here too.
2. **The vLLM container and the model.** The jobs use the same vLLM container and Qwen3-32B tar as the decision-point experiments, with the same pinned versions (`common/versions.env`). Build them with `../../decision-points/pipeline/01_build/` and `02_model/`, as `../../decision-points/pipeline/README.md` describes. This folder's `02_model/` holds the same files, because each job checks the model against `qwen3_32b_manifest.tsv`.
3. **Copy `experiments/live-runs/`** to the access point, and work from its `pipeline/` folder.

## The steps, in order

| Step | Submit file | What it does | Time once started |
|---|---|---|---|
| 12 | `12_agent_build/build.sub` | Interactive build job: `condor_submit -i build.sub`, then `bash build_agent.sh` at the job's prompt, then `exit`. Builds the agent container (the SWE-agent fork, SWE-ReX and the SWE-bench grader, versions in `common/agent.env`) and checks what is inside. | 15–40 min |
| 14 | `14_images/images.sub` | A check: can a job build a SWE-bench task container from Docker Hub, by digest, and how long does it take? Also grades each task's reference patch. | 20–40 min for 3 tasks |
| 15 | `15_systems/env.sub` | Baseline, R and v2 inside the real harness, with no model: recorded runs are replayed with FreshLog's hook installed (`freshlog_hook.py`), and each system must act exactly where expected. | 30–50 min |
| 16 | `16_pilot/pilot.sub` | The live job: one task, three systems at once against one vLLM server, then SWE-bench grading. `QFILE=pilot_queue.txt` for the pilot, `QFILE=a7_queue_A.txt` and then `QFILE=a7_queue_B.txt` for A7. | 30–120 min per task |

Each live job returns `pilot_<task>_report.txt`, a run table `pilot_runs_<task>.tsv` (one row per system), and `pilot_<task>_out.tgz` with the trajectories, the proxy logs and FreshLog's per-attempt logs. `16_pilot/a7_extract.py` pulls the small files out of the archives, and `../analysis/a7_analysis.py` reads them.

## How the queue was made

`16_pilot/a7_queue.py` sorts the 500 SWE-bench Verified ids, shuffles them with `random.Random(0)`, and writes positions 1–250 as half A and 251–500 as half B, each task with its container image pinned by digest (`16_pilot/a7_images.tsv`). Half A was submitted in full before half B.

## Files

| File | What it does |
|---|---|
| `common/versions.env`, `common/agent.env` | every pinned version: images by digest, the model revision, the SWE-agent fork commit, SWE-ReX |
| `common/lib.sh`, `common/swe_lib.sh` | shared helpers: starting vLLM, running the agent and the task container, grading |
| `common/VERSION` | the job files' version, printed by every job |
| `common/nvml_util.py`, `common/pyfix/` | GPU memory through vLLM's NVML copy, and the fix for HTCondor's GPU names (see the decision-point pipeline's README) |
| `common/verify_tar.py` | re-checks the model tar in one pass without unpacking it |
| `02_model/` | the model download and check, and the manifest every job checks |
| `12_agent_build/` | the agent container's definition and build script |
| `13_g03/` | three helpers from G0.3, the first single-task live check, which the live jobs reuse: the logging proxy that sets each request's seed (`g03_proxy.py`), the config and grading tools (`g03_tools.py`) and the vLLM start-up script (`serve_vllm.sh`). G0.3's own job and its recorded inputs are not included. |
| `14_images/` | the container build check |
| `15_systems/` | FreshLog's hook for SWE-agent (`freshlog_hook.py`, `freshlog_run.py`), its local test, the no-model check, and the FreshLog code the jobs unpack |
| `16_pilot/` | the live job, the run-table writer (`pilot_tools.py`), the queue files and the extraction script |
| `accounts/` | per-account settings, one folder per user (not in git) |
