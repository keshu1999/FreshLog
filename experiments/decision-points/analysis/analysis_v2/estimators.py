"""Estimators for decision-point results: paired contrasts and cross-fitted subgroups, with two bootstraps.

cluster="moment": the v1 run's procedure, kept bit-for-bit so the v1 numbers can be reproduced
  (contrasts: poc_report.boot_ci; subgroups: poc_subgroups.boot). Moments are resampled as if independent.
cluster="task": the procedure of the later analysis plans: whole tasks are resampled with replacement, each with all
  of its moments, because moments from the same task are not independent. The point estimate is the same mean over
  moments; only the interval changes.
Percentile intervals use the v1 run's index rule: sorted[int(0.025 R)], sorted[int(0.975 R) - 1].
"""
import random


def _pct_ci(values):
    """Percentile interval. None, None if no resample produced an estimate (a group too small to resample)."""
    if not values:
        return None, None
    values = sorted(values)
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


# ---------------------------------------------------------------- paired contrasts (all moments)
def contrast_diffs(counts, uids, x, y, k=0):
    """[(uid, rate_x - rate_y)] for moments that have both conditions, in uid order (as the v1 run)."""
    out = []
    for u in uids:
        a, b = counts.rate(u, x, k), counts.rate(u, y, k)
        if a is not None and b is not None:
            out.append((u, a - b))
    return out


def boot_moment_compat(diffs, reps=10000, seed=0):
    """Exactly poc_report.boot_ci: reps means of n draws with rnd.choice."""
    if not diffs:
        return None, None
    rnd = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rnd.choice(diffs) for _ in range(n)) / n for _ in range(reps))
    return means[int(0.025 * reps)], means[int(0.975 * reps) - 1]


def boot_task(pairs, task_of, reps=10000, seed=0):
    """pairs: [(uid, value)]. Resample tasks; estimate = mean over all moments of the chosen tasks."""
    if not pairs:
        return None, None
    by_task = {}
    for u, v in pairs:
        by_task.setdefault(task_of[u], []).append(v)
    groups = [(sum(vs), len(vs)) for _, vs in sorted(by_task.items())]
    rnd = random.Random(seed)
    t = len(groups)
    est = []
    for _ in range(reps):
        s = n = 0
        for _ in range(t):
            gs, gn = groups[rnd.randrange(t)]
            s += gs
            n += gn
        est.append(s / n)
    return _pct_ci(est)


# ---------------------------------------------------------------- cross-fitted subgroups
class CrossFit:
    """Classify each moment on one sample half by its baseline stale rate, measure on the other half, both ways
    (poc_subgroups.py logic, generalised: the halves come from counts.split_at)."""

    def __init__(self, counts, uids):
        self.c, self.uids = counts, list(uids)

    def rows(self, base, cond, thr, k=0):
        out = []
        for u in self.uids:
            per = []
            for s_half, e_half in ((0, 1), (1, 0)):
                r0 = self.c.half_rate(u, base, s_half)
                a, b = self.c.half_rate(u, cond, e_half, k), self.c.half_rate(u, base, e_half, k)
                per.append(None if r0 is None or a is None or b is None else (r0 >= thr, a - b))
            out.append(per)
        return out

    @staticmethod
    def estimate(rows, prone, idx=None):
        idx = range(len(rows)) if idx is None else idx
        folds = []
        for f in (0, 1):
            d = [rows[i][f][1] for i in idx if rows[i][f] is not None and rows[i][f][0] == prone]
            if d:
                folds.append((sum(d) / len(d), len(d)))
        if not folds:
            return None, 0, ()
        return (sum(v for v, _ in folds) / len(folds), round(sum(n for _, n in folds) / len(folds)),
                tuple(n for _, n in folds))

    def level(self, base, cond, thr, prone):
        vals = []
        for s_half, e_half in ((0, 1), (1, 0)):
            xs = []
            for u in self.uids:
                r0, rc = self.c.half_rate(u, base, s_half), self.c.half_rate(u, cond, e_half)
                if r0 is not None and (r0 >= thr) == prone and rc is not None:
                    xs.append(rc)
            if xs:
                vals.append(sum(xs) / len(xs))
        return sum(vals) / len(vals) if vals else None

    def boot_moment_compat(self, rows, prone, reps=2000, seed=0):
        """Exactly poc_subgroups.boot."""
        rnd = random.Random(seed)
        n = len(rows)
        est = []
        for _ in range(reps):
            e = self.estimate(rows, prone, [rnd.randrange(n) for _ in range(n)])[0]
            if e is not None:
                est.append(e)
        return _pct_ci(est)

    def boot_task(self, rows, prone, task_of, reps=2000, seed=0):
        by_task = {}
        for i, u in enumerate(self.uids):
            by_task.setdefault(task_of[u], []).append(i)
        groups = [ix for _, ix in sorted(by_task.items())]
        rnd = random.Random(seed)
        t = len(groups)
        est = []
        for _ in range(reps):
            idx = []
            for _ in range(t):
                idx.extend(groups[rnd.randrange(t)])
            e = self.estimate(rows, prone, idx)[0]
            if e is not None:
                est.append(e)
        return _pct_ci(est)
