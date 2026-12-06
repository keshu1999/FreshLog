# ANALYSIS PLAN: SWE-agent live runs (A7), Baseline vs R vs FreshLog v2 on SWE-bench Verified

> This copy is the plan as frozen before the A7 jobs, with its three amendments. Only names, account names, file paths and internal commit IDs were changed.

**Status: Frozen on Nov 30, 2026, before the first A7 job.** Written on Nov 28 and checked against the job code on Nov 30. The commit that changed this line is the freeze. After it the plan is not edited. Later changes go in "Amendments" with a date and a reason, and anything decided after seeing A7 results is reported as exploratory.

**Before freezing (all done Nov 30):**
- [x] top_k decided: 20, the model's default, as in every run so far (decided Nov 28)
- [x] Sections 3 and 7 were checked against `freshlog_hook.py`, `pilot_tools.py`, `pilot.sh`, `g03_proxy.py`, `g03_tools.py`'s configuration and `v2.py` at 8bd65c1. They match. Three wording points from that check are written into sections 1, 3 and 6, and none changes what runs.
- [x] the queue files follow section 2: `pipeline/16_pilot/a7_queue_A.txt` and `a7_queue_B.txt` (script `pipeline/16_pilot/a7_queue.py`), 250 tasks each, every image tag v1 by digest, all submitted from one account. A second computer recomputed the order from the pinned parquet (sha256 checked) and got the same 500 lines: half A starts with sphinx-9591, half B with sphinx-10466. The 10 pilot tasks keep the pilot's digests.
- [x] `pipeline/common/VERSION` names the job files' version. No job file changed after the queue files except VERSION itself.
- [x] section 7: `a7_analysis.py` ran once on the pilot's 30 committed freshlog logs (`results/pilot/a7_pilot_logs.md`). All setup checks pass, and every log names v2.py `5d49f8e1…` at 8bd65c1 and recounts to its run's row.

## 1. Questions and metrics
- **Primary question:** in live SWE-agent runs of Qwen3-32B on SWE-bench Verified, does FreshLog v2 lower the number of edits a run bases on an outdated view of a file, compared with the recorded setup (Baseline)?
- **Primary metric: stale write attempts per run.** These are the edit attempts whose v2 verdict is `already_applied`, `clean_merge` or `conflict`: the quoted text is not in the current file but is in an older version of it. They are counted from the run's freshlog log, which every system writes with the same v2 code. Baseline only logs v2's verdicts and never acts on them.
  - Reported as the mean per run, with the total and the number of runs.
  - Why this and not repeats only: it counts every write based on an outdated view, and v2 can lower it in two ways. It stops repeats after its verdict, and it tells the agent what the file now holds, so later edits can quote current text. In the pilot it was 6 attempts in 30 runs, against 1 repeat.
- **Secondary metrics:**
  1. **Stale repeats per run:** a stale attempt with the same file and quoted text as an earlier stale attempt in the run (`pilot_tools.py`'s rule).
  2. **Duplicates that ran, per run:** attempts with v2 verdict `duplicate` that were run. Baseline and R run them, and v2 refuses them by design. So this is reported as what v2 stops, not as a change in behaviour.
  3. **What the agent did next where R's and v2's replies differ** (v2 verdict `already_applied`, `clean_merge`, `conflict` or `duplicate`): the next edit attempt on the same file in the run quotes the same text again (a stale repeat after a stale verdict), is a current-anchor edit (verdict `run`), is another failed edit (other quoted text with any other verdict: `not_stale`, a stale verdict or `duplicate`), or there is none before the run ends. Per system, descriptive, as in A5. The count of such attempts per run is reported too.
  4. **Cost:** steps, model calls, input tokens (raw plus cached), output tokens and wall time per run.
  5. **Edit attempts per run,** and the attempts each system acted on.
  6. **Exit status** per system (submitted, `exit_format`, `exit_cost`, `exit_context`, as SWE-agent reports them). The 250-call limit is reported as `exit_cost`: the fork raises `InstanceCallLimitExceededError`, a `CostLimitExceededError`. The cost itself is always 0 with vLLM.
- **Task success:** the resolve rate, tested for **no loss** with a margin of 5 points (section 4).

## 2. Units and sample
- **Unit: a run,** one task in one system. **Runs are paired by task.** A task's three systems run in one job, against one vLLM, from the same image, with the same seed for each request number. So a task's runs stay close until their first different reply (django-17029's three pilot runs took the same 10 steps). Tool output is not byte-identical across systems (A6 review), so runs can also drift apart on their own.
- **Model:** Qwen3-32B only.
- **Interval unit: the task.** Each task has one run per system.
- **Sample: all 500 instances of SWE-bench Verified** (the parquet at rev c104f840, sha256 `a45b1fe4…`, as in the pilot). This is the whole benchmark, not a stress test. Claims are about this model, harness and configuration on SWE-bench Verified. The 10 pilot tasks run again. Pilot runs are not pooled with A7.
- **Planned size:** 500 tasks × 3 systems × 1 seed = 1,500 runs.
- **Order and halves, fixed now:**
  - Sort the 500 instance ids, then `random.Random(0).shuffle` them.
  - Positions 1–250 are **half A** and 251–500 **half B**. All of half A is submitted before any of half B.
  - **Slides** (presentation Dec 3, no results freeze): half A, if all of it has finished and passed the gate by Dec 2 at 18:00. Otherwise the slides show the pilot and say A7 is running.
  - **Report** (Dec 8): all 500 if every job has finished by Dec 6 at 23:59, otherwise half A.
  - A part of a half is never analysed as the result, because which tasks finish first depends on how long they run.
  - The pilot's draw used the same seed (`random.Random(0).sample` of the sorted ids), so all 10 pilot tasks fall in half B, at positions 288 and 492–500. Half A holds none of them. The pilot draw was random, so this selects no task by its outcome.
- **Accounts:** every task is submitted from one account. No account reads another account's files.
  - A second account may take the even positions of a half only if it holds its own copies of the files before that half is submitted, each checked by sha256: the agent .sif (`6cc37c91…`), the v2 tar (`7d0d65d3…`) and the model manifest.
  - The account is recorded per run and does not enter the analysis.
- **The fallback is half A, not dropping R.** Halving the tasks halves the GPU time for certain, and it keeps all three contrasts. This replaces an earlier plan to drop R first.

## 3. Systems and settings (the same for all three, as in pilot run 2)
| System | Edit whose quoted text is not in the current file | Duplicate edit |
|---|---|---|
| Baseline | runs as recorded (SWE-agent's own error) | runs (the lines are added again) |
| R (re-read) | not run. The reply shows the current lines around the last change | runs |
| v2 | not run. Found in an older version: v2's verdict reply (`already_applied`, `conflict`, or `clean_merge` with the merge proposed, not applied). Not found in any version (`not_stale`): R's reply | not run. The reply says the lines are already there |

- **"Not in the current file"** is v2's match: trailing whitespace is ignored and the whole file is searched. SWE-agent's edit tool matches exactly, and only in the displayed window. So an edit can pass v2's check (verdict `run`) and still fail in the tool, the same way in all three systems (found in the check of Nov 30).

- **Harness:** the Complexity Trap fork at bf15b5f (SWE-agent 1.0.1), the recorded Qwen3-32B masking configuration, SWE-ReX 1.3.0 with the autosubmission patch, a 250-call limit.
- **Model:** Qwen3-32B (revision 9216db57) on vLLM 0.8.5.post1, Phase B settings, one H200 per job.
- **Sampling:** temperature 0.8, top_p 1.0, thinking off, top_k 20, max_tokens 8192. The seed of a run's request n is n, where n counts from 0 every request that reaches the run's proxy, in arrival order, including SWE-agent's retries after a timeout (set by the logging proxy, `--seed-base 0`).
- **Job:** `pipeline/16_pilot/pilot.sub`, three systems at once with staggered starts. A system that fails within 5 minutes without a trajectory is restarted once automatically.
- **v2:** the FreshLog code at 8bd65c1, `poc/freshlog/v2.py` sha256 `5d49f8e1…`, unchanged since the pilot.
- **Images:** SWE-bench tag v1 by digest, built inside each job.
- **Code:** the version in `pipeline/common/VERSION` at submission, also printed in every job's report.

## 4. Comparisons (fixed in advance)
- **Primary contrast:** v2 − Baseline, mean stale write attempts per run, paired by task.
- **No-loss test:** resolve rate, v2 − Baseline, over the tasks in the resolve-rate comparison (section 6), paired by task.
  - v2 shows **no loss** if the lower end of the 95% interval is above −5 points.
  - Why 5: it is the smallest loss this run can test. Baseline and v2 disagreed on 2 of 9 pilot tasks. At that rate, the 95% interval on a paired difference is about ±4 points with 450 to 490 tasks in the comparison.
  - SWE-bench's `resolved` decides. The job's `adjusted` value is reported beside it.
- **Secondary contrasts,** reported with intervals but not as tests:
  - v2 − R (what versioning adds beyond re-reading) and R − Baseline, for the primary metric and the resolve rate
  - all three contrasts for secondary metrics 1, 2, 4 and 5
- **Interval:** percentile bootstrap, 10,000 resamples over tasks, seed 0, 95%.
- **Multiple comparisons:** one primary contrast and one no-loss test. Everything else is secondary or descriptive.

## 5. Subgroups (fixed in advance, descriptive)
- The primary metric split by v2 verdict (`already_applied`, `clean_merge`, `conflict`).
- No other subgroups and no second model.

## 6. Exclusions and failures
- **Infrastructure failures:** no trajectory, an image that does not build, or vLLM or SWE-ReX not starting.
  - Such a run first gets the job's one automatic restart.
  - If it still fails, the task's job is resubmitted once, with all three systems together.
  - If that fails too, the task is left out of every paired comparison and listed with its reason.
  - A job is never resubmitted because of an outcome.
- **Model outcomes are kept as they are:** `exit_format`, `exit_cost` (which includes the 250-call limit, section 1), `exit_context` (the prompt outgrew the context), empty patches.
- **The gold-F2P rule:** a task whose gold patch fails a FAIL_TO_PASS test in this environment is left out of the resolve rate, as astropy-8707 was in the pilot. It stays in every other metric. The rule is computed in each job, the same way for every task.
- **The A7 gate** (setup only, before any analysis). It prints no outcome counts.
  - every run has a trajectory and an exit status
  - proxy requests equal API calls, all HTTP 200. The one exception: a run that ends with `exit_context` may have one more request, its last, answered with HTTP 400 by vLLM because the prompt outgrew the context
  - a task's three systems used the same image digest
  - every job's settings are as in section 3, and its code version line names the commit in `common/VERSION`
  - the requests carry temperature 0.8, top_p 1.0 and thinking off (from the proxy logs). vLLM would fill in 0.6 and 0.95 if they were missing
  - a hand check of 20 flagged verdicts drawn at random (seed 0) from all runs, each against the edits between the quoted version and the attempt, as in the pilot
- **A sanity check, not a gate:** Baseline's resolve rate against the Complexity Trap's 15% for this configuration on all 500.

## 7. Scoring
- **Per run:** `pipeline/16_pilot/pilot_tools.py` at the commit in `common/VERSION`, from the trajectory, the proxy log, the freshlog log and SWE-bench's report.
- **Per attempt:** the freshlog log's `edit` records (`step`, `file`, `search_sha`, `v2_kind`, `reread_kind`, `acted`), the same rules for every system.
- **Analysis:** `analysis/a7_analysis.py`, committed before the first A7 result is copied back. Its tests (`test_a7_analysis.py`) cover the pilot's 30 committed runs, whose totals it reproduces (`results/pilot/a7_pilot_test.md`), and per-attempt logs written by the real hook with the real v2.py. Before A7 it also runs once on the pilot's own 30 freshlog logs (done Nov 30, `results/pilot/a7_pilot_logs.md`, script sha256 `6bc0fe03…`).
  - Inputs: the jobs' run tables, their freshlog logs (read from the `_out.tgz` archives or unpacked), and a committed exclusions file (instance, reason) for infrastructure failures left after the resubmission.
  - It recomputes the order from the queue files' ids and stops if they differ. It also stops if a task of the half lacks a run and is not in the exclusions file, or if a listed task has all three runs.
  - It recounts every log against its run's row, and every log must name v2.py `5d49f8e1…` at 8bd65c1.
- **Limits, stated in advance:**
  - The stale detector is v2's own logic, run in every system. The pilot's hand check found 8 of 8 flagged verdicts correct.
  - Only `edit` (search and replace) attempts on the open file are checked. Other changes (insert, create, shell commands) are tracked as new file versions but not checked.
  - One seed per task, and runs vary a lot from one try to the next (sympy-13372's Baseline took 18 steps in pilot run 1 and 54 in run 2).
  - v2's replies name step numbers that SWE-agent never shows the agent (flagged in A5 and A6). They are kept as tested.
  - A `run` verdict means v2 found the quoted text in the current file, with trailing whitespace ignored (section 3). It does not mean the tool's edit succeeded. This applies to "current-anchor edit" in secondary metric 3.

## 8. What would count, written before the run
- **v2 helps (primary):** v2 − Baseline stale write attempts per run below 0, with the 95% interval below 0.
- **Versioning adds beyond re-reading:** v2 − R below 0, with its interval below 0.
- **Re-reading is enough** (the negative result for versioning): R − Baseline below 0, with its interval below 0, and the v2 − R interval includes 0.
- **No loss:** the lower end of the v2 − Baseline resolve-rate interval is above −5 points. Otherwise the report says that a loss of up to that many points cannot be ruled out.
- **Expected, said now:**
  - At the pilot's rate (6 stale attempts in 30 runs), each system has about 100 stale attempts in 500 tasks, so the primary interval may include 0.
  - In A5, v2's reply changed what Qwen did next (it moved on after already-applied edits) without lowering stale repeats overall: +0.4 points [−0.8, +1.6].
  - Qwen spends only 2.8–4.2% of its steps in stale-failure spans, so no detectable change in the resolve rate or in steps is expected.
- **Wording:** never claim v2 prevents failures. Give counts with their denominators. Say "current-anchor edit". Duplicates that v2 refuses are reported as what it stops by design.

## Amendments
- **Dec 1, 2026 (before any A7 analysis or outcome was looked at).** `exit_error` from a SWE-agent parser crash on a tool argument that is not an object counts as a model outcome, like those in section 6, and the run is kept. The model sent a `bash` call whose arguments were a bare JSON string, and SWE-agent 1.0.1's `FunctionCallingParser._parse_tool_call` (`parsing.py:398`) raised `AttributeError` instead of a format error, so the agent exited `exit_error` and autosubmitted. The same code runs in every system. Found in the infrastructure check of the first 360 tasks: psf__requests-2931 R and v2, sphinx-doc__sphinx-10466 Baseline and v2 (the gate notes). The gate report lists every such run.
- **Dec 2, 2026: a run stopped by the per-run time limit.** Written before any half-B analysis. A run stopped by pilot.sh's per-run time limit (PILOT_SECONDS, 2 h, the same for every system) is a model outcome, like the call limit, and is kept. Its exit status is time_limit. SWE-agent did not get to submit, so the run has an empty patch and counts as not resolved. Its stale write attempts, duplicates, steps, tokens and cost are counted over the steps it ran. For such a run, the setup check accepts exactly one more proxy request than model calls, logged as HTTP 502: that request was still in flight when the run was stopped, and it got no answer once vLLM shut down. In half B this is one run, pytest-dev__pytest-5787 Baseline (120 calls, 225,490 output tokens, empty patch). Disclosure: while finding the cause, the person running the gate check saw this task's grade lines for R and v2. No other outcome was seen, and the rule does not depend on them.
- **Dec 2, 2026: a client-timeout retry is not a model call.** Written before any half-B analysis. Section 3 counts every request that reaches the proxy in the seed index, including SWE-agent's retries after a timeout. Such a retry is not a model call: SWE-agent stopped waiting for a reply and sent the same messages again, so the agent never saw the first reply. So the proxy check in section 6 also accepts as many extra requests, all answered with HTTP 200, as the proxy logged with no client reply (`client_no_reply` in `proxy_params.tsv`). The run is kept as it is. Its counts come from SWE-agent and cover only the replies the agent received, and by section 3's rule its later requests take seeds shifted by one. In A7 this is one run, sphinx-doc__sphinx-7757 v2 (252 requests for 251 calls, 1 retry). It was found in the gate check of Dec 1 and kept (the gate notes), but section 6 did not cover it. The analysis script stopped on it in its setup check, before computing any outcome.

Checked on Nov 30, 2026: sections 3 and 7 match the code at the version in `common/VERSION` and v2.py at 8bd65c1. Three wording points from the check are in sections 1, 3 and 6, with no change to what runs.
