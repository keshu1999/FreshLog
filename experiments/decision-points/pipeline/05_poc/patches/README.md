# Patches to the FreshLog code at commit 33dd8b3 (the snapshot itself is never changed)

`build.sh` unpacks `freshlog-measurement-33dd8b3.tar` (= `git archive 33dd8b3`) and applies these with `git apply`.
For this repository a few documentation lines in the tar were reworded (in README.md, WALKTHROUGH.md, stale_examples.html
and the first line of fstale/examples.py), so its sha256 differs from the one the v1 run checked (336f5f43...).
Every other file is byte-identical to commit 33dd8b3.
Each change is marked in the code with `# FreshLog v1-run patch N`.

| File | Marker | What and why |
|---|---|---|
| `01_replay_fidelity.patch` (`poc/replay.py`) | patch 1 | `insert`: the tool did not always do what its docs say. The patch tries the possible results and keeps the one matching the printed window (the code's own rule for edits). (a) the text lands AT line N, not after it; (b) the trailing newlines of the text add no empty lines (one, or all of them) |
| | patch 2 | `edit` with replace-all False sometimes replaced every occurrence ("Replaced 18 occurrences"), so that is tried last |
| | patch 3 | the window check also compares the file's total length from the window header ("(20 lines total)"); before this, extra blank lines passed unnoticed |
| `02_precheck_older_versions_only.patch` (`poc/experiment.py`) | patch 4 | the B1 message cites only an OLDER version. If the failed text is in the current version there is no message (no "replaced at step  (by )") |

Regression check (`tests/replay_fidelity_regression.sh`, 2026-11-07): 17 real cases (7 Qwen + all 10 ct_masking cases that come with the code), patched worse on 0.
Target-file windows matched, original → patched:
- every case now rebuilds perfectly;
- `S1-django-11099-masking-59` goes 17/22 → 22/22;
- the Qwen cases go 2/31 → 31/31, 2/37 → 37/37, 5/53 → 53/53, 21/28 → 28/28, 14/15 → 15/15, 2/5 → 5/5;
- the other 9 of those cases stay perfect.
