# A6 pilot, run 1 (Nov 26-27): NOT VALID for comparing systems

10 tasks x {baseline, reread, v2}, `pipeline/16_pilot/pilot.sub`. All 30 runs finished,
every request logged. Two harness problems found; both fixed for run 2 (same for all systems).

## 1. Fixed seed 0 on every request -> deterministic retry loops
Every request carried `seed 0` (added in G0.3; the recorded runs sent none). SWE-agent re-asks a failed edit
(`_RetryWithOutput`) with the same history plus the latest error, and these re-asks have no limit. When the model sent
the same failed edit, the next prompt was byte-identical, so the reply was too (tool-call ids aside):

| Run | identical request+reply repeats | longest streak |
|---|---|---|
| matplotlib-22865 reread / v2 | 248 / 248 | 249 / 249 |
| astropy-8707 v2 | 235 | 223 |
| django-16082 reread | 208 | 209 |
| sphinx-11510 baseline | 191 | 192 |
| django-16082 v2 | 178 | 179 |
| sphinx-11510 v2 | 129 | 41 |
| astropy-8707 baseline | 45 | 46 |
| sympy-24066 v2 | 6 | 7 |

All systems loop (2 baseline runs), but R and v2 make more failed-edit retries (their replies are failed edits by
design), so 6 of 8 loops are theirs: the comparison is biased. Fix: the logging proxy sets request n's seed to
base + n (`g03_proxy.py --seed-base`, logged), so a retry gets a fresh sample, and the three systems still share
the seed of each call index until they diverge.

## 2. No max_tokens -> runaway generation
The recorded config's `max_output_tokens: 8192` reaches the request only for one provider's models in the fork, so vLLM
let replies run to the full context. sympy-24066 v2: one reply of 20,218 tokens (574 s), one of 13,603, then 10
proxy time-outs (1,800 s each) and the 7,200 s run limit with no patch. Fix: `completion_kwargs.max_tokens 8192`
(`g03_tools.py config --max-tokens`), the recorded config's own value.

## Other observations (kept for run 2)
- astropy-8707: the gold patch fails a FAIL_TO_PASS test in this environment -> out of the resolve-rate comparison.
- Job wall times about 15-130 min; runs that loop take the full 250 calls.
