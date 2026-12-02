Runs: 30 of 30 (10 tasks x 3 systems); missing: none

Out of the resolve-rate comparison (gold fails a FAIL_TO_PASS test here): ['astropy__astropy-8707']

| System | Resolved (of 9) | Adjusted | Submitted a patch | Median steps | Mean steps | Median wall s | Tokens in (raw+cached), sum | Tokens out, sum | Edit attempts | Acted | Stale attempts | Stale repeats |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 2 | 2 | 10/10 | 37 | 48.8 | 224 | 6.36 M | 36.5 K | 123 | 0 | 2 | 0 |
| reread | 2 | 2 | 9/10 | 30 | 56.2 | 150 | 9.02 M | 49.2 K | 99 | 24 | 2 | 1 |
| v2 | 2 | 2 | 9/10 | 30 | 35.9 | 122 | 4.55 M | 27.8 K | 66 | 20 | 2 | 0 |

Per task (resolved / steps / exit status):

| Task | baseline | reread | v2 |
|---|---|---|---|
| astropy__astropy-8707 (excluded) | - / 31 / submitted | - / 8 / submitted | - / 29 / submitted |
| django__django-13821 | - / 43 / submitted | **R** / 25 / submitted | **R** / 49 / submitted |
| django__django-15561 | - / 16 / submitted | - / 135 / submitted | - / 30 / submitted |
| django__django-16082 | - / 21 / submitted | - / 153 / submitted | - / 54 / submitted |
| django__django-17029 | **R** / 10 / submitted | **R** / 10 / submitted | **R** / 10 / submitted |
| matplotlib__matplotlib-22865 | - / 124 / submitted | - / 24 / submitted | - / 27 / submitted |
| sphinx-doc__sphinx-11510 | - / 86 / submitted | - / 108 / submitted | - / 64 / submitted |
| sympy__sympy-13372 | **R** / 54 / submitted | - / 40 / submitted | - / 25 / exit_format |
| sympy__sympy-16597 | - / 87 / submitted | - / 25 / submitted | - / 43 / submitted |
| sympy__sympy-24066 | - / 16 / submitted (exit_format) | - / 34 / submitted | - / 28 / submitted |

Verdicts logged in each run (v2 verdict of every edit attempt, all systems):

| System | already_applied | conflict | duplicate | not_stale | run |
|---|---|---|---|---|---|
| baseline | 1 | 1 | 1 | 25 | 95 |
| reread | 1 | 1 | 0 | 22 | 75 |
| v2 | 1 | 1 | 1 | 17 | 46 |

Attempts where v2's reply and R's reply differ (v2 verdict in ('already_applied', 'clean_merge', 'conflict', 'duplicate')), per run:

| Task | System | Attempts with differing replies | Steps |
|---|---|---|---|
| astropy__astropy-8707 | baseline | 1 | 25:conflict |
| django__django-16082 | reread | 2 | 70:conflict, 94:already_applied |
| django__django-16082 | v2 | 1 | 37:conflict |
| sphinx-doc__sphinx-11510 | baseline | 2 | 28:duplicate, 32:already_applied |
| sphinx-doc__sphinx-11510 | v2 | 1 | 35:duplicate |
| sympy__sympy-16597 | v2 | 1 | 28:already_applied |

Total: 8. Every other run has 0.
