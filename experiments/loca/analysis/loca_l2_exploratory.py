"""Exploratory checks of the LOCA relay runs (L2), written Nov 30 after the planned analysis was read.

    cd experiments/loca && python3 analysis/loca_l2_exploratory.py data/loca_relay_r{1,2,3}_out.tgz

Not in ANALYSIS_PLAN_L2.md. They explain the recall result, which the plan counts as a cost. They are reported as
exploratory and change no planned number. Uses score_relay.py's own episode scoring.
1. Refused calls: how many products each carried, and how many of those had changed (were stale).
2. After the first refusal in an episode: did the agent keep writing products?
3. Recall in the units where B3 or B4 refused something and where it refused nothing, with B0 in the same units. The
   relay differs by system only in its reply to a stale write (relay.py), so without a refusal B3 and B4 act as B0.
4. Steps in the same split, and how episodes ended (claim_done or a final text answer), per system.
5. Episodes that reached a stale write (B0: one forwarded, B3 and B4: one refused). The systems are identical until an
   episode's first stale write, so this share should not differ by system. Within-unit permutation test of the spread
   (most minus fewest), 200,000 shuffles, random.Random(0). ANALYSIS_PLAN_L2R.md (the replication) uses this same check as planned.
"""
import collections
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "relay"))
import score_relay as S  # noqa: E402


def product_writes(v):
    return [k for k in v.get("writes") or [] if str(k).startswith("products:")]


def main(paths):
    eps, calls = {}, collections.defaultdict(list)
    ends = collections.defaultdict(collections.Counter)
    for p in paths:
        src = S.Source(p)
        for s in S.systems(src):
            for t, st in S.episodes(src, s):
                x = S.score_episode(src, s, t, st)
                eps[(s, (x["repeat"], t, st))] = x
                logs = [n for n in src.names if n.startswith(f"relay_log_{s}/{t}__{st}__woocommerce__")]
                inst = [src.jsonl(n) for n in logs]
                withc = [y for y in inst if any(v.get("ev") == "call" for v in y)]
                ev = max(withc, key=len) if withc else []
                x["_pcalls"] = [v for v in ev if v.get("ev") == "call" and product_writes(v)]
                calls[s] += x["_pcalls"]
                msgs = S.messages(src.json(f"loca_out_{s}/tasks/{t}/{st}/trajectory.json") or {})
                last = msgs[-1] if msgs else {}
                names = [(tc.get("function") or {}).get("name") or "" for tc in last.get("tool_calls") or []]
                ends[s]["claim_done" if any("claim_done" in n for n in names) else
                        "final text answer" if last.get("role") == "assistant" and not names else "other"] += 1
    units = sorted({u for (_, u) in eps}, key=str)
    print(f"# Exploratory checks, LOCA relay L2 ({len(paths)} archives, {len(units)} units)\n")

    print("## 1. Refused calls")
    for s in S.SYSTEMS:
        c = calls[s]
        ref = [v for v in c if v.get("action") == "refused"]
        print(f"- {s}: {len(c)} product-write calls ({sum(len(product_writes(v)) > 1 for v in c)} with several products). "
              f"Refused: {len(ref)} calls carrying {sum(len(product_writes(v)) for v in ref)} products, "
              f"{sum(len(v.get('stale') or []) for v in ref)} of them changed")

    print("\n## 2. After the first refusal")
    for s in ("B3", "B4"):
        rows = []
        for u in units:
            pc = eps[(s, u)]["_pcalls"]
            ref = [v for v in pc if v.get("action") == "refused"]
            if ref:
                later = [v for v in pc if v["seq"] > ref[0]["seq"]]
                rows.append((len(later), sum(len(product_writes(v)) for v in later if v.get("action") == "forwarded")))
        print(f"- {s}: {len(rows)} episodes with a refusal. Products written after the first refusal: "
              f"{sum(r[1] for r in rows)}. Episodes that wrote no product after it: {sum(1 for r in rows if r[0] == 0)}")

    print("\n## 3 and 4. Units where the system refused something, and where it refused nothing")

    def recall(sysname, us):
        tp = sum(eps[(sysname, u)]["category"]["tp"] for u in us if eps[(sysname, u)]["category"])
        q = sum(eps[(sysname, u)]["category"]["qualifying"] for u in us if eps[(sysname, u)]["category"])
        return f"{tp}/{q} ({100 * tp / q:.0f}%)" if q else "0/0"

    def steps(sysname, us):
        xs = [eps[(sysname, u)]["steps"] or 0 for u in us]
        return f"mean {sum(xs) / len(xs):.1f}, range {min(xs)}-{max(xs)}" if xs else "none"

    for s in ("B3", "B4"):
        for label, us in (("refused something", [u for u in units if eps[(s, u)]["relay_refused"]]),
                          ("refused nothing", [u for u in units if not eps[(s, u)]["relay_refused"]])):
            print(f"- {s}, {len(us)} units where it {label}: recall {recall(s, us)}, B0 in the same units "
                  f"{recall('B0', us)}. Steps {s} {steps(s, us)}, B0 {steps('B0', us)}")
    print("\nHow episodes ended:")
    for s in S.SYSTEMS:
        print(f"- {s}: " + ", ".join(f"{k} {v}" for k, v in sorted(ends[s].items())))

    print("\n## 5. Episodes that reached a stale write")
    reach_by_unit, k, p = reach_test(eps, units)
    print("- " + ", ".join(f"{s} {k[s]}/{len(units)}" for s in S.SYSTEMS))
    print("- by unit (B0 B3 B4, x = reached): " + " ".join(f"r{u[0]}{u[2][-1]}:{reach_by_unit[u]}" for u in units))
    print(f"- within-unit permutation test of the spread ({max(k.values()) - min(k.values())}): p = {p:.4f} "
          f"({SHUFFLES:,} shuffles, random.Random(0))")


SHUFFLES = 200000


def reach_test(eps, units, shuffles=SHUFFLES, seed=0):
    """Per unit, whether each system's episode reached a stale write. Under "no difference until the first stale
    write", a unit's three outcomes are exchangeable across systems, so they are shuffled within units."""
    reach = {(s, u): bool(eps[(s, u)]["relay_forwarded_stale"] or eps[(s, u)]["relay_refused"])
             for s in S.SYSTEMS for u in units}
    k = {s: sum(reach[(s, u)] for u in units) for s in S.SYSTEMS}
    obs = max(k.values()) - min(k.values())
    cells = [[reach[(s, u)] for s in S.SYSTEMS] for u in units]
    rng = random.Random(seed)
    ge = 0
    for _ in range(shuffles):
        tot = [0, 0, 0]
        for c in cells:
            q = list(c)
            rng.shuffle(q)
            tot[0] += q[0]
            tot[1] += q[1]
            tot[2] += q[2]
        ge += (max(tot) - min(tot)) >= obs
    by_unit = {u: "".join("x" if reach[(s, u)] else "." for s in S.SYSTEMS) for u in units}
    return by_unit, k, ge / shuffles


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("give the three loca_relay_r<k>_out.tgz archives")
    main(sys.argv[1:])
