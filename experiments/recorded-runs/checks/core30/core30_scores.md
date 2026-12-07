# 30-case blind review, scored

Labels: `labels.csv`, sha256 `73712d38c95c39e1cf1a79bec9638bbcbd3408125e79d6c9e98739f30a3c4fde`.
Detector verdicts: `fstale_verdicts.csv` (version 8bd65c1). Rules: `SCORING_PLAN.md`, fixed before the label sheet was saved. Counts only: the 30 cases are a calibration set picked on purpose, not a sample.

**Labels by category:** AMBIGUOUS 1, NOT_SUPERSEDED_RELIANCE 6, RECALL_ATTENTION_FAILURE 23

**Table A: the detector's verdict against the label**

| Verdict | Cases | stale reliance | not stale reliance | ambiguous |
|---|---|---|---|---|
| failed-edit flags | 18 | 18 | 0 | 0 |
| duplicate flags | 2 | 2 | 0 | 0 |
| unflagged | 10 | 3 | 6 | 1 |

**Table B: the independent re-implementation's rule against the label**

| Verdict | Cases | stale reliance | not stale reliance | ambiguous |
|---|---|---|---|---|
| exact reuse of an obsolete string | 21 | 21 | 0 | 0 |
| duplicate applied expansion | 2 | 2 | 0 | 0 |
| possible line drift | 3 | 0 | 2 | 1 |
| detector negative | 4 | 0 | 4 | 0 |

**Visibility, for the detector's flags judged stale reliance** (its fresh_content_visible, label):

- detector True, label YES: 20

**Consequence, for the detector's 20 flags:** the label names the detector's consequence in 20.

**Rows whose category does not follow from their answers** (used as written):

- none
