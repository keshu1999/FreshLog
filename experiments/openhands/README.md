# OpenHands: the same detector on a second agent framework

The SWE-agent experiments (`../decision-points/`, `../live-runs/`) use one agent framework. This part runs FreshLog's stale-edit detector (`../../freshlog/fstale/`) on recorded runs of **OpenHands**, a different framework with a different edit tool. OpenHands' `str_replace_editor` needs the quoted text to match exactly and only once, so an edit can also fail because of whitespace, a quote that occurs twice, or text the agent never saw. None of these is staleness, and the audit below separates them.

## Datasets

| Key | Source (Hugging Face, pinned commit) | Runs used | Recorded with | License |
|---|---|---|---|---|
| `swe_rebench_oh` | `nebius/SWE-rebench-openhands-trajectories` @ `35455389` | 5,000 of 67,074, a stratified sample (resolved × length × repository) in which every run has the same chance, 0.0745 | OpenHands 0.54.0, Qwen3-Coder-480B-A35B-Instruct | CC-BY-4.0 |
| `swegym_oh` | `SWE-Gym/OpenHands-Sampled-Trajectories` @ `baf3a4e4` | all 6,055 | OpenHands, GPT-4o (5,826 runs) and Claude 3.5 Sonnet (229 runs) | none stated |

No dataset rows are copied here. SWE-Gym states no license, so this repository holds only counts from it. `data/manifest_*.json` give each dataset's files with their sizes and sha256.

## The adapter

`code/oh_adapter.py` turns the parquet rows into the detector's OpenHands input and runs the detector without changing it. It has four steps: `select` picks the runs, `convert` writes one message list per run, `run` calls the detector, and `check` counts parse failures and confirms that every valid `str_replace_editor` call became an edit event.

SWE-Gym's recordings reuse tool-call ids, and pairing replies by id gave some calls another step's reply. The adapter gives each call its own reply, in order, before the detector runs. The results here were produced with the detector at version 8bd65c1, whose OpenHands parser paired replies by id. A later fix makes the parser pair each call with the reply that follows it, the same rule as the adapter's. These runs were not re-run with the fixed parser.

The runs were done as CPU jobs on an HTCondor cluster. The same steps on one computer, for SWE-rebench (for SWE-Gym, use `--dataset swegym_oh` and leave out `--stratified 5000 --seed 0`):

```bash
pip install pyarrow tiktoken             # tiktoken makes the detector count tokens, not characters / 4
python3 code/oh_adapter.py select  --dataset swe_rebench_oh --parquet <parquet folder> --out sel/swe_rebench_oh --stratified 5000 --seed 0
python3 code/oh_adapter.py convert --dataset swe_rebench_oh --parquet <parquet folder> --selection sel/swe_rebench_oh/selection.txt --raw raw/swe_rebench_oh
python3 code/oh_adapter.py run     --dataset swe_rebench_oh --raw raw/swe_rebench_oh --out out/swe_rebench_oh
python3 code/oh_adapter.py check   --raw raw/swe_rebench_oh --out out/swe_rebench_oh/check.json
python3 code/tests/test_oh_adapter.py    # the adapter's tests, on small synthetic files (needs pyarrow)
```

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

## Next

A replay test at 445 of these stale moments, with FreshLog's replies against OpenHands' own error, runs next. Its plan was fixed before the run, and its results will be added here.
