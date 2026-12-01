#!/usr/bin/env python3
"""Reproducibility of Step 6: the 7-moment trial job (pilot, 3,500 answers) was re-sampled inside the full 8-shard run
with the same per-sample seeds. Counts how often the final tool call is identical.

  python3 tools/repro_check.py <pilot_raw.tgz unpacked>/raw <poc_raw_1..8.tgz unpacked>/raw

Reported result (2026-11-07): 3,079 of 3,500 identical (88.0%). Differences come from batch-dependent GPU arithmetic.
"""
import json
import os
import sys


def load(d):
    out = {}
    for f in os.listdir(d):
        if f.endswith(".jsonl") and not f.endswith(".errors.jsonl"):
            for line in open(os.path.join(d, f)):
                r = json.loads(line)
                out[(f, r["sample"])] = (r["seed"], json.dumps(r["trace"][-1]["tool_calls"], sort_keys=True))
    return out


pilot, full = load(sys.argv[1]), load(sys.argv[2])
both = [k for k in pilot if k in full]
same_seed = sum(pilot[k][0] == full[k][0] for k in both)
same = sum(pilot[k] == full[k] for k in both)
print(f"pilot answers {len(pilot)}, also in the full run {len(both)}, same seed {same_seed}, "
      f"identical final action {same} ({100 * same / len(pilot):.1f}%)")
