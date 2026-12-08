"""Audit estimators (experiments/openhands/plans/AUDIT_PROTOCOL.md): precision of detector flags from a hand audit.

Case A, R1 is the whole dataset. The audit is a simple random sample of n flags from the N flags of a class:
  precision = audited share, with an approximate Wilson 95% interval and a finite-population correction.
  If n == N (every flag audited) there is no sampling uncertainty: the exact share is reported with no interval.
Case B, R1 is a stratified sample of trajectories. Two phases: trajectories enter R1 with probability pi1_j, then
  flags are drawn uniformly from ALL R1 flags of the class. The weighted estimate is
      T = sum_audited w_i y_i,   w_i = 1 / (pi1_j * n_c / N_c),
      N = sum_{R1 flags of the class} 1 / pi1_j,   p = T / N.
  Interval: a bootstrap over trajectories (resample R1 trajectories within strata, each with all its flags and
  audit results, then recompute). The audited flags travel with their trajectories, so this one stage already
  carries the audit's sampling error. Resampling the audited flags again (stages=2, the Nov 16 first version)
  counts that error twice and gives intervals that are too wide (Davison & Hinkley 1997, section 3.8).
  Validated only where coverage_sim.py shows about 95% coverage: equal R1 probabilities, not unequal ones.
Ambiguous verdicts: y = 0 for the primary estimate, y = 1 for the sensitivity bound (both reported).
"""
import math
import random

Z = 1.959963984540054


def wilson(k, n, N=None, z=Z):
    """Approximate Wilson interval for k/n. With N (population size) the finite-population correction
    f = (N - n) / (N - 1) is applied through the effective sample size n / f. A complete audit (n >= N) has no
    sampling uncertainty: (p, None, None)."""
    if n == 0:
        return None, None, None
    p = k / n
    if N is not None and n >= N:
        return p, None, None
    f = 1.0 if N is None else (N - n) / (N - 1)
    ne = n / f
    z2 = z * z
    centre = (p + z2 / (2 * ne)) / (1 + z2 / ne)
    half = z / (1 + z2 / ne) * math.sqrt(p * (1 - p) / ne + z2 / (4 * ne * ne))
    return p, max(0.0, centre - half), min(1.0, centre + half)


def case_b_estimate(flags):
    """flags: list of dicts {traj, stratum, pi1, cls, audited (bool), y (0/1 or None)} for ALL R1 flags.
    Returns {cls: (p_hat, T_hat, N_hat, n_audited, N_flags)}."""
    out = {}
    for c in sorted({f["cls"] for f in flags}):
        fc = [f for f in flags if f["cls"] == c]
        aud = [f for f in fc if f["audited"]]
        N_c, n_c = len(fc), len(aud)
        if not n_c:
            continue
        N_hat = sum(1 / f["pi1"] for f in fc)
        T_hat = sum(f["y"] / (f["pi1"] * n_c / N_c) for f in aud)
        out[c] = (T_hat / N_hat, T_hat, N_hat, n_c, N_c)
    return out


def case_b_bootstrap(flags, cls, reps=1000, seed=0, stages=1):
    """Bootstrap interval for class `cls` (AUDIT_PROTOCOL Case B). stages=1: trajectories only (use this).
    stages=2: also resample the audited flags (double counts the audit error; kept only to reproduce the record)."""
    rnd = random.Random(seed)
    by_traj = {}
    for f in flags:
        by_traj.setdefault((f["stratum"], f["traj"]), []).append(f)
    strata = {}
    for (s, t), fl in by_traj.items():
        strata.setdefault(s, []).append(fl)
    est = []
    for _ in range(reps):
        res = []
        for s, trajs in strata.items():                     # stage 1: trajectories within R1 strata
            for _ in range(len(trajs)):
                res.extend(trajs[rnd.randrange(len(trajs))])
        fc = [f for f in res if f["cls"] == cls]
        aud = [f for f in fc if f["audited"]]
        if not aud:
            continue
        draw = aud if stages == 1 else [aud[rnd.randrange(len(aud))] for _ in range(len(aud))]
        N_c, n_c = len(fc), len(draw)
        N_hat = sum(1 / f["pi1"] for f in fc)
        T_hat = sum(f["y"] / (f["pi1"] * n_c / N_c) for f in draw)
        est.append(T_hat / N_hat)
    if not est:
        return None, None
    est.sort()
    return est[int(0.025 * len(est))], est[int(0.975 * len(est)) - 1]
