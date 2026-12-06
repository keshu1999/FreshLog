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
- These are detector flags. The detector was checked by hand on OpenHands runs (`../openhands/`). From the SWE-agent flags, 574 stale moments were rebuilt and confirmed one by one for the decision-point experiments (`../decision-points/`).

## Reproduce the table

From `../../freshlog/`:

```bash
./setup.sh                  # a virtual environment, the self-test, and the seven datasets (about 3 GB to download, 20 GB unpacked)
./run.sh full --shard 1/1   # all 3,100 runs -> out/shard_1_of_1/*.jsonl
./run.sh merge              # -> out/merged/headline.md and headline.csv
```

A full re-run at version 8bd65c1 gave the same per-run outputs as the original run, line for line, and `headline.md` and `headline.csv` identical to the files here, byte for byte. It takes about 90 seconds on a laptop once the data is downloaded.

## Known limits
- The detector ignores trailing spaces when it checks whether quoted text is in a file. The agents' editors match exactly, so a whitespace-only mismatch can be counted as stale.
- The detector's OpenHands parser pairs each reply with its call by tool-call id. `oh_claude4` has unique ids, so its column is not affected. A fix for recordings that reuse ids is planned as a separate change.

## Data sources

No recorded run is copied here.
- **The five `ct_` configurations:** the release of *The Complexity Trap* on Hugging Face (`JetBrains-Research/the-complexity-trap`, Apache-2.0).
- **`sa_claude4` and `oh_claude4`:** SWE-bench's public submissions (the `swe-bench-submissions` bucket).

`../../freshlog/setup.sh` downloads all of them.

## Still to add
- Our independent study of 150 recorded runs, with its own parser.
- A blinded human review of 30 of its cases, as a check of the detector on SWE-agent runs.
