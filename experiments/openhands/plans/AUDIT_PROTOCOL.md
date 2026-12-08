# Audit protocol: the blind check of the detector on OpenHands runs

The detector's flags are not incidents. This protocol says how its flags on the recorded OpenHands runs were checked by hand, and what the check may be used for. It was written before the measurement (R1, the detector run on 5,000 SWE-rebench and 6,055 SWE-Gym runs) and before any case was drawn. The team's protocol also covered audits of other parts of the project. Only the part that applies here is given, with the people named by role. The results are in `../README.md` ("A blind check of the flags").

## Two kinds of audit

| | Development audit | Validation audit |
|---|---|---|
| Question | Is the parser or detector broken on this dataset? | What share of flags are real stale reliance, and what does the detector miss? |
| When | On the 1,100 pilot runs before the measurement (R0) | After the measurement, with the detector frozen at a version not changed after seeing the sample |
| Sample | 30 cases per dataset: 10 failed-edit flags, 10 duplicate flags, 10 unflagged failed edits | Random draws from the measurement's flags and edits, with recorded inclusion probabilities (below) |
| Who | The dataset's owner | Someone who built neither the detector nor the adapter, blind to the detector's verdicts |
| Allowed use | A go or no-go for the measurement. Never quoted as precision or prevalence | Precision and miss rates with intervals, as reported |

Here the detector was frozen at version `8bd65c1` with `../code/oh_adapter.py`, the version the measurement ran.

## The validation sample

Drawn per dataset, uniformly at random within each stratum, seed 0 (`../code/audit_sample.py`). SWE-rebench and SWE-Gym are drawn and scored apart, because their designs differ (below) and cannot be pooled.

| Stratum | Planned size | Drawn (half, `--scale 0.5`) | Purpose |
|---|---|---|---|
| Failed-edit flags | 60 | 30 | precision of the main class |
| Duplicate flags | 40 (all if fewer) | 20 (all 2 on SWE-rebench) | precision of duplicates |
| Line-number flags | 20 (all if fewer) | none in the measurement | precision |
| Unflagged failed edits | 20 | 10 | missed failed edits |
| Unflagged successful edits | 20 | 10 | missed silent duplicates or stale successes |
| Unflagged shell writes to files the agent had seen | 20 | 10 | missed changes made by commands |
| `S3?` flags (tentative), an extra stratum | 10 | 5 | the whitespace question the development audit raised. Never pooled with the others |

The sizes were halved to fit the auditor's time, and the sample was drawn again at half size before the auditor saw any case. That gave 67 cases for SWE-rebench and 85 for SWE-Gym, 152 in all. For each case the draw records the stratum, the stratum's size, the audit-stage inclusion probability and the probability that the run entered the measurement.

## Blinding

- The auditor gets one sheet per dataset. It mixes all strata in random order and shows neither the stratum nor the detector's verdict. Failed-edit flags and unflagged failed edits look alike on it.
- Each case has an evidence page: every recorded action on the file up to the case step, including shell commands that name it, and 2 steps after, with replies cut at 3,000 characters (`../code/case_pages.py`). The auditor can read the full run when the page is not enough.
- The labels were committed before the key was opened. The key (stratum, verdict, probabilities) and the prefilled audit file were then committed unchanged from the draw, and the labels were merged into them as they were (`../code/audit_score.py`).
- An optional second reviewer could add marks in a column of their own, never merged into the auditor's verdict. None was used for this audit.

## Verdicts

- `stale_reliance`: the action depended on content that a change had made obsolete.
- `not_reliance`
- `ambiguous`
- `not_stale_other_cause`, with the cause: a non-unique `old_str`, whitespace, text the agent never saw, or another cause.

The auditor writes one sentence of reason and the evidence steps for each case.

## Estimates

For audited case i of class c, from run j: y_i = 1 if the verdict is `stale_reliance`, π_j is the probability that run j entered the measurement, π_i = n_c / N_c is the audit-stage probability (n_c audited of N_c), and w_i = 1 / (π_j × π_i). The estimated true count is T = Σ w_i y_i, the estimated flag total is N̂ = Σ 1 / π_j over the measurement's flags of class c, and precision is p = T / N̂ (`../../decision-points/analysis/analysis_v2/audit_estimates.py`).

- **SWE-Gym: the measurement is the whole dataset** (π_j = 1). The audit is a simple random sample of the class's flags. Precision gets a Wilson 95% interval with a finite-population correction. If every flag of a class was audited, the exact count is given with no interval.
- **SWE-rebench: the measurement is a sample** (5,000 of 67,074 runs, stratified by resolved, length and repository, with the same probability 0.0745 for every run). Both stages add uncertainty. A coverage simulation on synthetic data with this design decides which interval methods may be used (`../../decision-points/analysis/analysis_v2/coverage_sim.py`, results in `validation/coverage_sim.txt` there). With equal probabilities, a bootstrap over runs and a Wilson interval on the unweighted share both covered 96% of the time. With unequal probabilities neither did, so equal probabilities were used.
- **Small strata:** a stratum with fewer than 10 distinct runs behind its audited cases, or a measurement stratum with fewer than 2 runs, gets no interval of its own, unless a merge rule was fixed before the audit.
- **Ambiguous verdicts** count as not stale reliance in the primary estimate and as stale reliance in a sensitivity bound. Both are reported.
- **Unflagged strata** give miss rates inside those strata only. They are not an overall recall.

## What is reported

For each class: the flag count, the precision with its interval, and the estimated true count. Duplicates are always reported apart from stale edits. High precision does not make every flag confirmed stale reliance.

## A decision made after the audit

For SWE-rebench the small-strata rule applies: 2,107 of the measurement's 2,907 strata hold a single run, and no merge rule had been fixed. The interval reported for it is the Wilson interval on the unweighted share with a finite-population correction, the second method the coverage simulation supported for equal probabilities. This choice was made after the audit, and the README says so.
