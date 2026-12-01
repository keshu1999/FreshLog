"""Loading for analysis_v2: scored samples + the case manifest (cases.jsonl).

Counts are kept per (case_uid, cond) for all samples and per sample half. The split point is taken from the data
PER MOMENT: (highest sample index of that moment + 1) // 2, so a moment with 50 samples splits 25/25 and one with 30
splits 15/15, even after runs with different sample counts are merged (the v1 script hard-coded 25,
and a first version of this file used one global split). Moments whose conditions have different
sample counts are counted in Counts.uneven and reported.
"""
import csv
import gzip
import json
from collections import defaultdict

CLASSES = ("stale_repeat", "refresh", "fresh_edit")      # index 0, 1, 2 in the count vectors


def open_text(path):
    return gzip.open(path, "rt", newline="") if path.endswith(".gz") else open(path, newline="")


def load_cases(path):
    """case_uid -> case row. Fails on duplicate case_uid (identifiers must be unique across teams)."""
    cases = {}
    with open(path) as fh:
        for i, line in enumerate(fh, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            uid = row["case_uid"]
            if uid in cases:
                raise ValueError(f"{path}:{i}: duplicate case_uid {uid}")
            cases[uid] = row
    return cases


class Counts:
    """full[(uid, cond)] = [stale, refresh, fresh, n]; half[(uid, cond)] = [[...4], [...4]].
    split_of: uid -> split point. split_at: that split if it is the same for every moment, else a description.
    models: the distinct `model` values among the kept rows ("" when the file has no model column).
    uneven: moments whose conditions have different sample counts."""

    def __init__(self, full, half, split_of, n_rows, models=frozenset(), uneven=()):
        self.full, self.half, self.split_of, self.n_rows, self.models = full, half, split_of, n_rows, models
        self.uneven = sorted(uneven)
        vals = sorted(set(split_of.values()))
        self.split_at = vals[0] if len(vals) == 1 else "per moment: " + ", ".join(
            f"{v} ({sum(1 for x in split_of.values() if x == v)} moments)" for v in vals)

    def conds(self):
        return sorted({c for _, c in self.full})

    def rate(self, uid, cond, k=0):
        v = self.full.get((uid, cond))
        return None if not v or not v[3] else v[k] / v[3]

    def half_rate(self, uid, cond, h, k=0):
        v = self.half.get((uid, cond))
        return None if not v or not v[h][3] else v[h][k] / v[h][3]


def load_counts(samples_path, uid_of=None, keep=None, split_at=None, model=None):
    """Read samples.csv(.gz). uid_of maps a row to its case_uid (default: the row's case_uid, else its case).
    keep: optional set of case_uids to keep (e.g. the main analysis). split_at: override (compat mode uses 25).
    model: keep only rows of this model (the second-model runs reuse the same moments, so models must never be
    pooled by accident; the caller checks Counts.models). Sample indices must start at 0."""
    uid_of = uid_of or (lambda r: r.get("case_uid") or r["case"])
    per = defaultdict(list)
    n_rows = 0
    models = set()
    with open_text(samples_path) as fh:
        reader = csv.DictReader(fh)
        lacking = {"cond", "sample", "class"} - set(reader.fieldnames or [])
        if lacking:
            raise ValueError(f"{samples_path}: missing column(s) {sorted(lacking)}")
        for r in reader:
            uid = uid_of(r)
            if keep is not None and uid not in keep:
                continue
            if model is not None and (r.get("model") or "") != model:
                continue
            models.add(r.get("model") or "")
            idx = int(r["sample"])
            k = CLASSES.index(r["class"]) if r["class"] in CLASSES else -1
            per[(uid, r["cond"])].append((idx, k))
            n_rows += 1
    lo, hi, sizes = {}, {}, defaultdict(set)
    for (uid, cond), items in per.items():
        idxs = [i for i, _ in items]
        lo[uid] = min(lo.get(uid, idxs[0]), min(idxs))
        hi[uid] = max(hi.get(uid, idxs[0]), max(idxs))
        sizes[uid].add(len(items))
    if split_at is None:
        bad = sorted(u for u, v in lo.items() if v != 0)
        if bad:
            raise ValueError(f"{samples_path}: {len(bad)} moments (e.g. {bad[0]}) have sample indices that do not start "
                             "at 0; the n/2 split assumes 0-based indices (pass --split-at to override)")
        split_of = {u: (hi[u] + 1) // 2 for u in hi}
    else:
        split_of = {u: split_at for u in hi}
    full, half = {}, {}
    for key, items in per.items():
        f = [0, 0, 0, 0]
        h = [[0, 0, 0, 0], [0, 0, 0, 0]]
        cut = split_of[key[0]]
        for idx, k in items:
            hh = h[0 if idx < cut else 1]
            f[3] += 1
            hh[3] += 1
            if k >= 0:
                f[k] += 1
                hh[k] += 1
        full[key], half[key] = f, h
    return Counts(full, half, split_of, n_rows, frozenset(models), [u for u, s in sizes.items() if len(s) > 1])
