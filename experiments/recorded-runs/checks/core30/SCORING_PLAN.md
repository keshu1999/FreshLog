# Scoring plan for the 30-case blind review

This plan was written while the review was open, without access to any label. The detector's verdicts were computed and sealed before the label sheet was saved. The timeline is at the end.

## The cases and the labels

An independent re-implementation of stale-edit detection, with its own parser, was run on 150 matched recorded runs from *The Complexity Trap*: 30 tasks, each in all five configurations. Its audit mixed the cases it flagged with some of its negatives. The 30 cases here were picked on purpose from that audit (`cases.csv`), so they are a calibration set, not a sample. They come from 15 of the 150 runs.

One of us labelled the 30 cases blind, from evidence packets that showed the steps of each case and no detector's verdict. For each case the reviewer answered three questions in order:

1. **Opportunity** (`opportunity_valid`): was the file observed, then changed, then acted on again in a related way?
2. **Superseded reliance** (`superseded_reliance`): did the later action depend on content that the change had made obsolete? A failed edit alone is not enough.
3. **Visibility** (`current_relevant_state_visible`): if so, was the current content of the changed region available to the agent before it acted?

The reviewer then gave a category, the observed consequence, a confidence and a short reasoning (`labels.csv`, one row per case).

## What is scored

The labels are scored against two detectors' verdicts on the same later action:

1. **FreshLog's stale-edit detector (primary)**, at version 8bd65c1, the detector behind the 3,100-run table. `fstale_core30.py` ran it on the 15 recorded runs the cases come from (checked by sha256) and wrote one verdict per case to `fstale_verdicts.csv`. A case is flagged when the detector reports a stale event in that run at the step of the case's later action and on the same file. The verdict is that event's consequence (failed edit, silent duplicate or line number after a change), or none.
2. **The independent re-implementation (secondary)**: the automatic rule that put each case in the audit (`cases.csv`, column `independent_rule`). It is exact reuse of an obsolete string, duplicate applied expansion, possible line drift, or empty for a detector negative.

## From a label to "stale reliance"

From `final_manual_category`, as written:

| Category | Counts as |
|---|---|
| STRICT_STALE_CONTEXT, RECALL_ATTENTION_FAILURE, BROAD_RELIANCE_VISIBILITY_UNKNOWN | stale reliance |
| NOT_SUPERSEDED_RELIANCE, INVALID_OPPORTUNITY | not stale reliance |
| AMBIGUOUS | ambiguous |

The categories follow from the three answers: an invalid opportunity gives INVALID_OPPORTUNITY, no reliance gives NOT_SUPERSEDED_RELIANCE, an ambiguous answer to either gives AMBIGUOUS, and otherwise the visibility answer gives STRICT_STALE_CONTEXT (not visible), RECALL_ATTENTION_FAILURE (visible) or BROAD_RELIANCE_VISIBILITY_UNKNOWN (unclear). Ambiguous cases are reported as their own column and never counted as stale reliance. A row whose category does not follow from its own three answers is listed in the output, and its category is used as written. An incomplete or invalid sheet stops the scorer.

## What is reported

Counts only, no intervals.

- **Table A (the detector):** rows failed-edit flags, duplicate flags, unflagged. Columns: stale reliance, not stale reliance, ambiguous.
- **Table B (the independent re-implementation):** the same columns, with a row per automatic rule.
- **Visibility:** for the detector's flags judged stale reliance, its `fresh_content_visible` against the label's `current_relevant_state_visible`. This checks the "current visible" column of the 3,100-run table.
- **Consequence:** for the detector's flags, its consequence against the label's consequence.

Table A and the visibility check are the numbers the paper reports.

## Commands

```bash
# from freshlog/, after ./setup.sh
.venv/bin/python ../experiments/recorded-runs/checks/core30/fstale_core30.py --check   # the verdicts, compared with fstale_verdicts.csv
# from this folder
python3 score_core30.py                                                                # writes core30_scores.md
```

## Timeline

Dec 5, 2026, Central time, from file times and command logs on the reviewer's computer:

- 19:02: the label sheet was still the blank template (623 bytes, last saved Dec 4).
- 19:36: `fstale_core30.py` ran and wrote `fstale_verdicts.csv`.
- 19:37 to 19:40: `score_core30.py` and this plan were finished.
- 20:58: the reviewer saved the finished label sheet, `labels.csv`, sha256 `73712d38c95c39e1cf1a79bec9638bbcbd3408125e79d6c9e98739f30a3c4fde`. The review was done before the reviewer saw this plan or knew the sealed verdicts existed.
- 21:06: the sheet was checked for completeness (30 of 30 rows, every field an allowed value). The check printed no answers. This plan's first paragraph, which had said the plan was fixed "before any label existed", was then reworded. The file times show when the sheet was saved, not when the review began, so that claim could not be checked. The same claim was reworded in the two scripts and in one line of the scorer's output. No rule changed.
