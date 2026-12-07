# OpenHands recorded runs: detector flags

The detector is `../../freshlog/fstale/` at version 8bd65c1, before the parser fix described in `../README.md`, run through `code/oh_adapter.py`. **These are flags, not validated prevalence.** The blind check in `../README.md` gives their precision. Tentative `S3?` flags are shown apart and left out of every other number. Context visibility assumes the model saw the full recorded history, because these recordings hold no condensation summaries.

| | SWE-rebench | SWE-Gym, all | SWE-Gym, GPT-4o | SWE-Gym, Claude 3.5 Sonnet |
|---|---|---|---|---|
| Runs (share resolved) | 5,000 (47.9%) | 6,055 (8.1%) | 5,826 (7.3%) | 229 (29.3%) |
| Steps | 321,886 | 106,882 | 100,618 | 6,264 |
| Edit attempts / text not found | 53,209 / 499 | 28,774 / 2,966 | 26,872 / 2,880 | 1,902 / 86 |
| **Flags** (S1, S2, S3, all consequences) | **66** | **539** | **507** | **32** |
| Flags per run | 0.013 | 0.089 | 0.087 | 0.140 |
| Flags per 100 steps | 0.021 | 0.504 | 0.504 | 0.511 |
| Runs with at least one flag | 60 (1.2%) | 243 (4.0%) | 227 (3.9%) | 16 (7.0%) |
| S1 / S2 / S3 | 62 / 0 / 4 | 535 / 0 / 4 | 503 / 0 / 4 | 32 / 0 / 0 |
| Failed edit / silent duplicate / line number | 64 / 2 / 0 | 447 / 92 / 0 | 416 / 91 / 0 | 31 / 1 / 0 |
| The outdated source still in context | 100.0% | 100.0% | 100.0% | 100.0% |
| The current content in context | 90.9% | 94.2% | 94.1% | 96.9% |
| The outdated belief came from the agent's own edit | 68.2% | 63.8% | 62.7% | 81.2% |
| Failed stale edits: median steps to the next successful edit of the file | 3 (n = 64) | 2 (n = 447) | 2 (n = 416) | 4 (n = 31) |
| ... median observation tokens in that stretch | 1,085.5 | 512 | 470 | 1,481 |
| ... no later successful edit of the file | 22 of 64 | 127 of 447 | 123 of 416 | 4 of 31 |
| Tentative `S3?` flags, kept apart | 13 | 79 | 79 | 0 |
| Runs that hit the 100-call limit | 8.8% | 0.0% | 0.0% | 0.0% |

**Flags and outcome, at matched length.** Runs were split into ten groups by their number of tool steps. Within each group the share of runs with a flag was compared between resolved and unresolved runs, and the groups were weighted by size. Unresolved minus resolved was −0.2 points on SWE-rebench and +1.1 points on SWE-Gym. SWE-Gym's three shortest groups have no resolved run and are left out. This is a descriptive comparison: a flag is not shown to cause a failure.
