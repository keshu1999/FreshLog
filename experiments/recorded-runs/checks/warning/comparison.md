# The 3,100-run table with and without the .pth warning

`warning_check.py` ran the detector's own `run()` and merge twice on the 3,100 runs: as is, and with the warning removed from the start of every tool reply as each run loads. Nothing else differs, and the detector is not changed.

**The as-is pass equals the published table byte for byte:** headline.md True, headline.csv True (`../../results/`). That table is not changed.

## Table columns, as is → without the warning

| Configuration | Runs | Runs flagged (%) | Flags | Failed stale edits | Silent duplicates | Current visible (%) | Row changes |
|---|---|---|---|---|---|---|---|
| ct_raw | 500 | 32.2 → 32.4 | 1364 → 1366 | 1272 → 1274 | 88 | 99.8 | yes |
| ct_masking | 500 | 29.4 | 1182 | 1062 | 119 | 99.2 | no |
| ct_summary | 500 | 36.8 | 1014 → 1029 | 903 → 918 | 109 | 99.8 | yes |
| ct_qwen_raw | 500 | 14.0 | 363 | 172 | 190 | 99.4 | no |
| ct_qwen_masking | 500 | 15.2 | 417 | 187 | 227 | 98.3 | no |
| sa_claude4 | 100 | 0.0 | 0 | 0 | 0 | 0.0 | no |
| oh_claude4 | 500 | 1.4 | 7 | 4 | 3 | 85.7 | no |

## Where the warning is

Runs with at least one tool reply that starts with the warning: 6 (ct_masking 1, ct_qwen_masking 1, ct_qwen_raw 1, ct_raw 1, ct_summary 1, oh_claude4 1). Runs where it also appears later in a reply: 4.
Tasks: pylint-dev__pylint-8898.

## Runs whose flags change (2)

| Configuration | Run | Replies starting with the warning | Flags as is | Flags without the warning |
|---|---|---|---|---|
| ct_raw | pylint-dev__pylint-8898 | 26 | 0 | 2 |
| ct_summary | pylint-dev__pylint-8898 | 223 | 1 | 16 |

## Edit outcomes the detector reads that change without the warning (runs with the warning)

- error → not_found: 26
- error → ok: 13
- error → noop: 4
- error → multiple: 2
