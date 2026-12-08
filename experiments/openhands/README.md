# OpenHands: the same detector on a second agent framework

The SWE-agent experiments (`../decision-points/`, `../live-runs/`) use one agent framework. This part runs FreshLog's stale-edit detector (`../../freshlog/fstale/`) on recorded runs of **OpenHands**, a different framework with a different edit tool, and repeats the decision-point test at the stale moments it finds. OpenHands' `str_replace_editor` needs the quoted text to match exactly and only once, so an edit can also fail because of whitespace, a quote that occurs twice, or text the agent never saw. None of these is staleness, and the audit below separates them.

## Datasets

| Key | Source (Hugging Face, pinned commit) | Runs used | Recorded with | License |
|---|---|---|---|---|
| `swe_rebench_oh` | `nebius/SWE-rebench-openhands-trajectories` @ `35455389` | 5,000 of 67,074, a stratified sample (resolved × length × repository) in which every run has the same chance, 0.0745 | OpenHands 0.54.0, Qwen3-Coder-480B-A35B-Instruct | CC-BY-4.0 |
| `swegym_oh` | `SWE-Gym/OpenHands-Sampled-Trajectories` @ `baf3a4e4` | all 6,055 | OpenHands, GPT-4o (5,826 runs) and Claude 3.5 Sonnet (229 runs) | none stated |

No dataset rows are copied here. SWE-Gym states no license, so this repository holds only counts from it. `data/manifest_*.json` give each dataset's files with their sizes and sha256.

## The adapter

`code/oh_adapter.py` turns the parquet rows into the detector's OpenHands input and runs the detector without changing it. It has four steps: `select` picks the runs, `convert` writes one message list per run, `run` calls the detector, and `check` counts parse failures and confirms that every valid `str_replace_editor` call became an edit event.

SWE-Gym's recordings reuse tool-call ids, and pairing replies by id gave some calls another step's reply. The adapter gives each call its own reply, in order, before the detector runs. The results here were produced with the detector at version 8bd65c1, whose OpenHands parser paired replies by id. A later fix makes the parser pair each call with the reply that follows it, the same rule as the adapter's. These runs were not re-run with the fixed parser.

The runs were done as CPU jobs on an HTCondor cluster. The same steps on one computer, for SWE-rebench. For SWE-Gym, use `o=R1/out/swegym_oh_all` and `--dataset swegym_oh`, and leave out `--stratified 5000 --seed 0`. The folder names are the ones the report script, the audit's sample and the replay's build read:

```bash
pip install pyarrow tiktoken             # tiktoken makes the detector count tokens, not characters / 4
o=R1/out/swe_rebench_oh_strat5000
python3 code/oh_adapter.py select  --dataset swe_rebench_oh --parquet <parquet folder> --out $o --stratified 5000 --seed 0
python3 code/oh_adapter.py convert --dataset swe_rebench_oh --parquet <parquet folder> --selection $o/selection.txt --raw $o/raw/swe_rebench_oh
python3 code/oh_adapter.py run     --dataset swe_rebench_oh --raw $o/raw/swe_rebench_oh --out $o/det
python3 code/oh_adapter.py check   --raw $o/raw/swe_rebench_oh --out $o/check.json
python3 code/flag_report.py --r1 R1     # once both datasets are done: R1/<dataset>/ and R1/FLAG_REPORT.md
python3 code/tests/test_oh_adapter.py    # the adapter's tests, on small synthetic files (needs pyarrow)
```

`code/flag_report.py` writes each dataset's flags with their position among a file's failed stale edits, the runs' inclusion probabilities, and the report that `results/R1_SUMMARY.md` summarises. On the measurement's own detector output it gives the same files, byte for byte, and the same tables.

The manifests record the adapter's checksum at the time of the runs. This copy differs from that file only in its docstrings, comments and the path to the detector.

## Results

`results/R1_SUMMARY.md` has the full tables. In short:

| | SWE-rebench, 5,000 runs | SWE-Gym, 6,055 runs |
|---|---|---|
| Flags (the detector's stale-edit flags) | 66 | 539 |
| Runs with at least one flag | 60 (1.2%) | 243 (4.0%) |
| Flags per 100 steps | 0.021 | 0.504 |
| Failed edits / silent duplicates among the flags | 64 / 2 | 447 / 92 |

Flags are much rarer here than in the five recorded SWE-agent configurations of *The Complexity Trap* (`../recorded-runs/`), where 14% to 37% of runs have one.

## A blind check of the flags

One of us labelled 152 cases (67 from SWE-rebench, 85 from SWE-Gym) without seeing the detector's verdicts, before the key was opened.

| Flag type | SWE-Gym | SWE-rebench |
|---|---|---|
| Failed-edit flags that were stale reliance | 30 of 30, 100% [89.3%, 100%] | 27 of 30, 90.0% [79.4%, 95.5%] |
| Duplicate flags that were stale reliance | 0 of 20 | 0 of 2 |
| Unflagged edits that were stale reliance | 0 of 30 | 0 of 30 |

- The intervals are Wilson intervals with a finite-population correction.
- For SWE-rebench, the planned interval method could not be used, because most strata of the sample hold a single run. The interval shown was chosen after the audit.
- The duplicate flags were not stale: in every case the agent had seen the text it repeated. So duplicates are reported apart from stale edits.
- The case pages are not published.

The protocol, written before the measurement and the draw, is `plans/AUDIT_PROTOCOL.md`. The audit's code:

| File | What it does |
|---|---|
| `code/audit_sample.py` | draws the cases per stratum (seed 0, `--scale 0.5` for this audit) and writes the blind sheets, the key and the evidence pages |
| `code/case_pages.py` | builds the evidence pages. Its own command made the sheet of the development audit before the measurement |
| `code/audit_score.py` | merges the auditor's labels into the audit file and scores each stratum. On the audit's files it gives every number of the table above |
| `../decision-points/analysis/analysis_v2/audit_estimates.py` | the estimators and the Wilson interval |
| `../decision-points/analysis/analysis_v2/coverage_sim.py` | the simulation that checked the interval methods before the audit. Rerun for this repository, it gives `validation/coverage_sim.txt` there exactly |

## Replay test

At 445 of the flagged moments, failed stale edits that the build could rebuild exactly, Qwen3-32B answered 30 times under each of eight conditions: 104,940 answers. This repeats the decision-point test of the SWE-agent runs (`../decision-points/`) on a second framework. The plan was fixed before any answer existed: `plans/ANALYSIS_PLAN_REPLAY.md`, with four amendments, all written before the run.

| Condition | What Qwen sees |
|---|---|
| A0 | the recorded prompt before the stale edit |
| A1 | A0 + the 25 current lines around the file's last change |
| A2 | A0 + FreshLog's STALE labels on outdated views of the file |
| A4 | A0 + the whole current file |
| B0 | A0 + the stale edit and OpenHands' recorded error |
| B1 | B0 with the error replaced by FreshLog's edit check (its warning, in OpenHands' wording) |
| B2 | B0 + the whole current file |
| V2 | B0 with only the editor's message replaced by FreshLog v2's reply |

The plan judges each contrast on its 95% task-level interval. A contrast helps if the interval lies below 0, harms if it lies above 0, makes no change if it lies within 1 point of 0, and is otherwise inconclusive. Each dataset comes first, because SWE-Gym holds 396 of the 445 moments.

| Change in stale repeats (points) | SWE-rebench, 49 moments | SWE-Gym, 396 moments | All, 445 moments |
|---|---|---|---|
| A1 − A0 (primary) | −1.6 [−3.8, 0.0], inconclusive | −4.6 [−7.0, −2.3], helps | −4.3 [−6.4, −2.2], helps |
| B1 − B0 (primary) | −12.1 [−16.3, −8.0], helps | −9.2 [−11.3, −7.2], helps | −9.6 [−11.5, −7.7], helps |
| V2 − B0 | −6.2 [−12.7, +0.3], inconclusive | −9.3 [−12.1, −6.5], helps | −8.9 [−11.6, −6.4], helps |
| V2 − B1 | +5.9 [+0.4, +11.6], harms | 0.0 [−2.8, +2.7], inconclusive | +0.6 [−1.9, +3.2], inconclusive |

- After the failed edit, FreshLog's warning (B1) lowered stale repeats on both datasets. On SWE-agent the same warning raised them by 3.3 points. After OpenHands' error Qwen repeated the stale edit in 22.1% of answers and re-checked the file in 29.4%, against 3.4% and 83.5% after SWE-agent's.
- v2's reply lowered stale repeats by 8.9 points against the recorded error, where check A5's per-verdict results predicted about +2.0 for OpenHands' mix of verdicts. It cut re-checks by 26.9 points and raised moving on, for example running a test, from 7.9% to 36.9% of answers. "Already applied" did best (−16.0 points at 144 moments). After the 31 proposed merges, v2's reply had more stale repeats than the warning (+9.9).
- 33 of the 445 V2 replies carry v2's false conflict note (`../../README.md`, "Fixes after the experiments"). Without them, V2 − B0 is −9.7 [−12.4, −7.0].
- Each result is one decision, on a history recorded by another model, at flagged moments whose audited precision is 90% (SWE-rebench) and 100% (SWE-Gym). A current-anchor edit is not checked for correctness.

`results/replay/RESULTS.md` has every table, the secondary metrics, the cross-fitted subgroup, the sensitivity lines and the deviations from the plan.

### The replay's code

| File | What it does |
|---|---|
| `code/build_moments.py` | `prepare` picks the flagged moments from the detector's results. `build`, a CPU job, fetches each task's base commit, rebuilds the target file and writes every condition's request |
| `code/oh_rebuild.py` | replays a run's recorded editor commands on the base file and checks the rebuild against every recorded view and edit outcome |
| `code/oh_conditions.py` | the eight conditions, phrased for OpenHands' editor. V2 loads `../../freshlog/poc/freshlog/v2_as_run.py` and checks that its code is the code the replay ran |
| `code/score_openhands.py` | the scorer: the six classes of the SWE-agent decision points, mapped to OpenHands' tools |
| `code/extra_secondary.py` | the secondary metrics that `decision_points` does not print |
| `code/parse_counts.py` | counts the answers with no usable tool call per condition (plan section 5, command 8) |
| `code/v2_build_checks.py` | checks 1 to 5 of the second build against the first (Amendments 2 and 3), and draws the 10 replies of check 6 |
| `code/v2_hand_check.py` | lays out check 6's sheets and counts the checkers' marks |

The build ran as an HTCondor CPU job and needs network access (Hugging Face for task metadata, GitHub for the repositories). Sampling ran as 8 GPU jobs with the decision-points sampler (`../decision-points/pipeline/06_poc_sample/`), 30 answers per moment and condition. Scoring and analysis use `../decision-points/analysis/score_samples.py` and `analysis_v2`, with the commands in section 8 of the plan. On the scored answers these commands give the tables in `results/replay/`, which was checked again for this repository on `DP_all.md`, `DP_v2_by_verdict.md` and `DP_extra_secondary.md`. The copies here differ from the ones that ran only in docstrings, comments, messages and paths, and in how V2 finds and checks `v2_as_run.py`.

Not published: the cases file, the requests, the raw and scored answers (they quote SWE-Gym code, which has no license), the scorer's 30 hand labels (they quote recorded third-party runs), the hand-check sheets and the job logs.

The tests run on small synthetic files. The detector's parser needs PyYAML, which `../../freshlog/setup.sh` installs:

```bash
python3 code/tests/test_oh_rebuild.py        # 5 tests, with a local git repository
python3 code/tests/test_score_openhands.py   # 7 tests, and the hand-label test skips itself without its fixture
python3 code/tests/test_v2_condition.py      # 9 tests
```
