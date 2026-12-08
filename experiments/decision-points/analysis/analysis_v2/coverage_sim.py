"""Coverage simulation for the audit interval methods (the audit protocol requires it before an interval is reported).

  cd experiments/decision-points/analysis && python3 -m analysis_v2.coverage_sim [--sims 200] [--reps 400] [--seed 0]

A synthetic population mimics the real structure:
  * trajectories in 3 strata (short / medium / long) with different numbers of flags (several per trajectory);
  * clustered truth: each trajectory has its own probability that its flags are real stale reliance (Beta),
    so flags from one trajectory are correlated;
  * the true precision is the finite-population share.
Case A: the audit samples n flags from all flags. Wilson (FPC) coverage.
Case B: R1 samples trajectories per stratum (--scenario unequal: 5/10/30%, equal: 10% everywhere), the audit
  samples n flags from the R1 flags. Coverage of the bootstrap over trajectories (B_bootstrap, the method in use),
  of the first version that also resampled the audited flags (B_boot_2stage_old, double counts the audit error), and
  of a Wilson interval on the unweighted share. Also the mean bias of the Case B point estimate, and the Monte Carlo
  error of each coverage (+/- 1.96 * sqrt(c (1 - c) / sims)). The stored results (validation/coverage_sim.txt) used
  --reps 300.
Safety: pure arithmetic on small lists; a total time limit stops it early.
"""
import argparse
import random
import time

from .audit_estimates import case_b_bootstrap, case_b_estimate, wilson


def population(rnd, n_traj=2000):
    trajs = []
    for j in range(n_traj):
        s = rnd.choices(["short", "medium", "long"], weights=[0.5, 0.3, 0.2])[0]
        k = {"short": rnd.randint(0, 2), "medium": rnd.randint(0, 5), "long": rnd.randint(1, 12)}[s]
        pj = rnd.betavariate({"short": 6, "medium": 4, "long": 2}[s], 2)         # long runs: lower precision
        trajs.append({"traj": j, "stratum": s, "flags": [1 if rnd.random() < pj else 0 for _ in range(k)]})
    return trajs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=200)
    ap.add_argument("--reps", type=int, default=400)
    ap.add_argument("--n-audit", type=int, default=60)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-seconds", type=int, default=240)
    ap.add_argument("--scenario", choices=["unequal", "equal"], default="unequal",
                    help="R1 inclusion probabilities: unequal by stratum (5/10/30%%) or equal (10%% everywhere)")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    pi1 = ({"short": 0.05, "medium": 0.10, "long": 0.30} if a.scenario == "unequal"
           else {"short": 0.10, "medium": 0.10, "long": 0.10})
    cover = {"A_wilson_fpc": 0, "B_bootstrap": 0, "B_boot_2stage_old": 0, "B_naive_wilson": 0}
    bias = 0.0
    width = {k: 0.0 for k in cover}
    done = 0
    t0 = time.time()
    for sim in range(a.sims):
        if time.time() - t0 > a.max_seconds:
            print(f"STOP: time limit after {sim} simulations")
            break
        pop = population(rnd)
        allf = [(t["traj"], t["stratum"], y) for t in pop for y in t["flags"]]
        p_true = sum(y for *_, y in allf) / len(allf)
        # Case A
        smp = rnd.sample(allf, a.n_audit)
        p, lo, hi = wilson(sum(y for *_, y in smp), a.n_audit, N=len(allf))
        cover["A_wilson_fpc"] += lo <= p_true <= hi
        width["A_wilson_fpc"] += hi - lo
        # Case B
        r1 = [t for t in pop if rnd.random() < pi1[t["stratum"]]]
        flags = [{"traj": t["traj"], "stratum": t["stratum"], "pi1": pi1[t["stratum"]], "cls": "c", "audited": False,
                  "y": y} for t in r1 for y in t["flags"]]
        for i in rnd.sample(range(len(flags)), min(a.n_audit, len(flags))):
            flags[i]["audited"] = True
        for key, stages in (("B_bootstrap", 1), ("B_boot_2stage_old", 2)):
            lo, hi = case_b_bootstrap(flags, "c", reps=a.reps, seed=sim, stages=stages)
            cover[key] += lo <= p_true <= hi
            width[key] += hi - lo
        aud = [f for f in flags if f["audited"]]
        _, lo, hi = wilson(sum(f["y"] for f in aud), len(aud))
        cover["B_naive_wilson"] += lo <= p_true <= hi
        width["B_naive_wilson"] += hi - lo
        bias += case_b_estimate(flags)["c"][0] - p_true
        done += 1
    print(f"scenario {a.scenario}: {done} simulations (population 2,000 trajectories, R1 probabilities {pi1}, "
          f"audit n = {a.n_audit}, bootstrap reps = {a.reps})")
    for k in cover:
        c = cover[k] / done
        mc = 196 * (c * (1 - c) / done) ** 0.5
        print(f"  {k:18}: coverage {100 * c:.1f}% (+/- {mc:.1f} Monte Carlo)   mean width {100 * width[k] / done:.1f} pp")
    print(f"  Case B point estimate: mean bias {100 * bias / done:+.2f} pp")
    print("A method is usable for reported intervals only if its coverage is close to 95% (AUDIT_PROTOCOL).")


if __name__ == "__main__":
    main()
