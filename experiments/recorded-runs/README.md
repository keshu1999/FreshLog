# Recorded runs: how often agents act on outdated views

FreshLog's stale-edit detector (`../../freshlog/fstale/`, described in `../../freshlog/README.md`) replays recorded agent runs. It flags the steps where the agent acts on a view of a file that has changed since it was shown. This folder holds the detector's results on 3,100 public recorded runs from seven configurations.

## The 3,100 runs

| Configuration | Agent and model | Context management | Runs | Runs with a stale flag | Stale events | Failed stale edits | Silent duplicate edits |
|---|---|---|---|---|---|---|---|
| `ct_raw` | SWE-agent + Gemini 2.5 Flash | none | 500 | 32.2% | 1,364 | 1,272 | 88 |
| `ct_masking` | SWE-agent + Gemini 2.5 Flash | observation masking | 500 | 29.4% | 1,182 | 1,062 | 119 |
| `ct_summary` | SWE-agent + Gemini 2.5 Flash | LLM summaries | 500 | 36.8% | 1,014 | 903 | 109 |
| `ct_qwen_raw` | SWE-agent + Qwen3-32B | none | 500 | 14.0% | 363 | 172 | 190 |
| `ct_qwen_masking` | SWE-agent + Qwen3-32B | observation masking | 500 | 15.2% | 417 | 187 | 227 |
| `sa_claude4` | SWE-agent + Claude 4 Sonnet | full history | 100 | 0.0% | 0 | 0 | 0 |
| `oh_claude4` | OpenHands + Claude 4 Sonnet | full history | 500 | 1.4% | 7 | 4 | 3 |

- `results/headline.md` and `results/headline.csv` hold every measure, for example how often the current content was still visible when the agent acted on the old one (98.3% to 99.8% in the five `ct_` configurations).
- In the five configurations from *The Complexity Trap*, about one run in four has a stale flag (2,500 runs).
- These are detector flags. The detector was checked by hand on SWE-agent runs (below) and on OpenHands runs (`../openhands/`). From the SWE-agent flags, 574 stale moments were rebuilt and confirmed one by one for the decision-point experiments (`../decision-points/`).

## Reproduce the table

From `../../freshlog/`:

```bash
./setup.sh                  # a virtual environment, the self-test, and the seven datasets, each checked (about 3 GB to download, 20 GB unpacked)
./run.sh full --shard 1/1   # all 3,100 runs -> out/shard_1_of_1/*.jsonl
./run.sh merge              # -> out/merged/headline.md and headline.csv
```

The download takes the current files from Hugging Face, GitHub and the SWE-bench S3 bucket, with no pinned revision. `../../freshlog/fstale/sha256sums.txt` lists the sha256 of the 5,729 files the table was computed from: every extracted run and results file of the seven datasets, and the evaluation archive. The download step checks every file against it and stops if one differs, which would mean its source has changed since. `./run.sh verify` checks again at any time, in a few seconds. On the copy the table was made from, every file matches. For `sa_claude4` the download takes the subset the table used, 100 of its 500 runs (every fifth, sorted by id).

A full re-run at version 8bd65c1 gave the same per-run outputs as the original run, line for line, and `headline.md` and `headline.csv` identical to the files here, byte for byte. It takes about 90 seconds on a laptop once the data is downloaded.

## Checks of the detector on SWE-agent runs

### A blind review of 30 cases

One of us labelled 30 cases from SWE-agent runs without seeing any detector's verdict ([`checks/core30/`](checks/core30/)). The cases were picked on purpose from the audit of an independent re-implementation of stale-edit detection, run on 150 matched runs (30 tasks in each of the five `ct_` configurations). The re-implementation is not included here, but `cases.csv` gives the rule it applied to each case. Because the cases were picked on purpose, the results are counts, not rates.

| Detector verdict | Cases | Stale reliance | Not stale reliance | Ambiguous |
|---|---|---|---|---|
| Failed-edit flags | 18 | 18 | 0 | 0 |
| Duplicate flags | 2 | 2 | 0 | 0 |
| Unflagged | 10 | 3 | 6 | 1 |

All 20 flags were stale reliance, and in all 20 the current content was visible, as the table's "current visible" measure counts it. The 3 stale cases the detector missed are three failed edits in a row in one run, hidden by the warning described next.

- `cases.csv`: the 30 cases, with configuration, instance, step, file, the sha256 of the recorded run and the re-implementation's rule.
- `labels.csv`: the labels, as saved.
- `fstale_verdicts.csv`: the detector's verdicts, computed and sealed before the labels were saved.
- `SCORING_PLAN.md`: the rules and the timeline. `fstale_core30.py` and `score_core30.py`: the two scripts. `core30_scores.md`: the result.

### A Python warning that hides failed edits

The detector reads only the first 400 characters of an edit's reply to tell whether the edit failed. In one task, `pylint-dev__pylint-8898`, a Python warning about a broken `.pth` file starts the tool replies and pushes the error past that point. Across the 3,100 runs, the warning starts tool replies in this task only, in 6 runs. [`checks/warning/warning_check.py`](checks/warning/) runs the detector on all 3,100 runs twice, as is and with the warning removed. Without the warning, the detector finds 17 more failed stale edits, 2 in `ct_raw` (1,272 to 1,274) and 15 in `ct_summary` (903 to 918), and loses none. The other five rows do not change. The table above keeps the detector's output as it is. `comparison.md` has the details.

### Reproduce the checks

From `../../freshlog/`, after `./setup.sh`:

```bash
.venv/bin/python ../experiments/recorded-runs/checks/core30/fstale_core30.py --check   # the same verdicts as fstale_verdicts.csv
python3 ../experiments/recorded-runs/checks/core30/score_core30.py                     # -> core30_scores.md
.venv/bin/python ../experiments/recorded-runs/checks/warning/warning_check.py run      # two passes, about 3 minutes
.venv/bin/python ../experiments/recorded-runs/checks/warning/warning_check.py compare  # -> comparison.md
```

## Known limits
- The detector ignores trailing spaces when it checks whether quoted text is in a file. The agents' editors match exactly, so a whitespace-only mismatch can be counted as stale.
- The detector reads only the first 400 characters of an edit's reply to tell whether the edit failed, so a long warning at the start of a reply can hide a failure. In the 3,100 runs this happens in one task, and it hides 17 failed stale edits (above).
- The detector's OpenHands parser used to pair each reply with its call by tool-call id, so a recording that reuses ids gave some calls another step's reply. A fix made after these measurements pairs each call with the reply that follows it. It does not change the table: `oh_claude4` has no reused ids and gives the same per-run outputs before and after the fix, byte for byte, and the SWE-agent configurations do not use this parser.

## Data sources

No recorded run is copied here.
- **The five `ct_` configurations:** the release of *The Complexity Trap* on Hugging Face (`JetBrains-Research/the-complexity-trap`, Apache-2.0).
- **`sa_claude4` and `oh_claude4`:** SWE-bench's public submissions (the `swe-bench-submissions` bucket).

`../../freshlog/setup.sh` downloads all of them.
