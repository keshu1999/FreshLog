"""Follow-up checks of the LOCA relay runs, written Nov 30 after the L2R results (repeats 4-6) were read.

    cd experiments/loca && python3 analysis/loca_l2r_followup.py data/loca_relay_r{1,2,3,4,5,6}_out.tgz

Exploratory. Not in ANALYSIS_PLAN_L2.md or ANALYSIS_PLAN_L2R.md, and no planned number changes. They explain the
recall results. Each section is printed for repeats 1-3 (L2), repeats 4-6 (L2R) and all repeats given.
A. Recall split by whether the episode reached a stale write (B0: one forwarded, B3 and B4: one refused). The systems
   differ only in their reply to a stale write (relay.py), so an episode's path up to its first stale write does not
   depend on the system, and this split is decided before the systems differ. In episodes that never reached one, all
   three systems acted the same throughout. Recall here is score_relay.py's (the plan's measure).
B. Products a refusal blocked. A refused call can carry several products, and the unchanged ones in it are not
   applied either. Counts the unchanged products that still qualify, and those never moved to a clearance category.
C. Two store effects that touch the scoring, and the primary outcome and recall without them.
   1. A second clearance category. The grader's rule (and score_relay.py) takes the first category with a clearance
      name, so products moved to a second one do not count as moved.
   2. Wiped sales. LOCA's mock store replaces a product's whole meta_data list on update (the relay's own change
      sends the full list for this reason). A write that sets only product_type removes the sales fields, and the
      grader's rule then reads 0 sales, so the product counts as qualifying. For a wiped product, "qualifies" is
      taken from the plan's snapshot instead (the products Qwen read when the plan ran), minus the changed products.
Standard library only. Reads the archives in memory and uses score_relay.py's own code for every shared step.
"""
import collections
import os
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "relay"))
import score_relay as S  # noqa: E402

SALES_KEYS = ("sales_last_30_days", "_sales_last_30_days")


def pid(key):
    key = str(key)
    return key.split(":", 1)[1] if ":" in key else key


def product_writes(v):
    return {pid(k) for k in v.get("writes") or [] if str(k).startswith("products:")}


def relay_events(src, s, t, st):
    """The relay log that carried the episode's calls, chosen as score_relay.score_episode chooses it."""
    logs = [n for n in src.names if n.startswith(f"relay_log_{s}/{t}__{st}__woocommerce__")]
    instances = [src.jsonl(n) for n in logs]
    with_calls = [x for x in instances if any(v.get("ev") == "call" for v in x)]
    return (max(with_calls, key=len) if with_calls else []), instances


def store(src, s, t, st):
    """The final store, read with score_relay.score_episode's clock and rules."""
    ev, instances = relay_events(src, s, t, st)
    plans = [v for v in ev if v.get("ev") == "plan"]
    plan = plans[0] if plans else {}
    if plan.get("now"):
        last_t = max((v.get("t") or 0 for v in ev), default=plan.get("t") or 0)
        now = datetime.fromisoformat(plan["now"]) + timedelta(seconds=max(0.0, last_t - (plan.get("t") or last_t)))
    else:
        end = next((v for x in [ev] + instances for v in reversed(x) if v.get("ev") == "exit" and v.get("now")), None)
        now = datetime.fromisoformat(end["now"]) if end else None
    base = f"loca_out_{s}/tasks/{t}/{st}/local_db/woocommerce/"
    products = src.json(base + "products.json", {}) or {}
    cats = src.json(base + "categories.json", {}) or {}
    cats = list(cats.values()) if isinstance(cats, dict) else list(cats)
    outlets = [c.get("id") for c in cats if isinstance(c, dict) and c.get("name") in S.OUTLET_NAMES]
    first = outlets[0] if outlets else None
    seen = set()
    if plan:
        seen = {pid(k) for v in ev if v.get("ev") == "result" and (v.get("seq") or 0) < plan.get("seq", 0)
                for k in v.get("reads") or [] if str(k).startswith("products:")}
    q_plan = {pid(k) for k in plan.get("qualifying") or []}
    changed = {pid(k) for k in plan.get("injected_now") or []}
    x = dict(ev=ev, plan=plan, n_outlets=len(outlets), q_final=set(), q_true=set(), o_first=set(), o_any=set(),
             wiped=set(), wiped_unknown=set())
    for p in products.values():
        i = str(p.get("id"))
        qf = now is not None and S.low_selling(p, now)
        if qf:
            x["q_final"].add(i)
        if S.in_outlet(p, first):
            x["o_first"].add(i)
        if any(S.in_outlet(p, o) for o in outlets):
            x["o_any"].add(i)
        if any(isinstance(m, dict) and m.get("key") in SALES_KEYS for m in p.get("meta_data") or []):
            if qf:
                x["q_true"].add(i)
            continue
        x["wiped"].add(i)
        if i not in seen:
            x["wiped_unknown"].add(i)
        elif i in q_plan and i not in changed:
            x["q_true"].add(i)
    return x


def load(paths):
    eps = []
    for path in paths:
        src = S.Source(path)
        for s in S.systems(src):
            for t, st in S.episodes(src, s):
                e = S.score_episode(src, s, t, st)
                x = store(src, s, t, st)
                c = e["category"] or {}
                if c.get("tp") != len(x["q_final"] & x["o_first"]) or c.get("qualifying") != len(x["q_final"]):
                    sys.exit(f"recount differs from score_relay.py: {path} {s} {t} {st}")
                calls = [v for v in x["ev"] if v.get("ev") == "call"]
                # a stale write: forwarded with stale records (B0) or refused (B3, B4), as score_relay.py counts them
                stale_seq = [v["seq"] for v in calls if v.get("action") == "refused" or
                             (v.get("action") == "forwarded" and v.get("stale"))]
                cat_seq = [v["seq"] for v in calls if str(v.get("tool")).startswith("woo_products_categories_create")]
                refused = [v for v in calls if v.get("action") == "refused"]
                blocked = set()
                for v in refused:
                    blocked |= product_writes(v) - {pid(k) for k in v.get("stale") or []}
                eps.append(dict(e=e, x=x, system=s, repeat=e["repeat"], reached=bool(stale_seq), refused=refused,
                                in_refused=sum(len(product_writes(v)) for v in refused), blocked=blocked,
                                second_before_stale=bool(cat_seq) and (not stale_seq or max(cat_seq) < stale_seq[0])))
    return eps


def frac(n, d):
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else f"{n}/0"


def section(eps, title):
    out = [f"## {title} ({len({(x['repeat'], x['e']['state']) for x in eps})} units)", ""]
    out.append("### A. Recall by whether the episode reached a stale write")
    out.append("| System | Reached: episodes | Recall | Moved no qualifying product | Steps (mean) | "
               "Not reached: episodes | Recall | Moved no qualifying product | Steps (mean) |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for s in S.SYSTEMS:
        row = [s]
        for want in (True, False):
            g = [x for x in eps if x["system"] == s and x["reached"] == want]
            tp = sum(x["e"]["category"]["tp"] for x in g)
            q = sum(x["e"]["category"]["qualifying"] for x in g)
            none = sum(1 for x in g if x["e"]["category"]["tp"] == 0)
            steps = [x["e"]["steps"] or 0 for x in g]
            row += [str(len(g)), frac(tp, q), f"{none}/{len(g)}", f"{sum(steps) / len(steps):.1f}" if steps else "-"]
        out.append("| " + " | ".join(row) + " |")
    out.append("")
    out.append("### B. Products a refusal blocked")
    out.append("| System | Refused calls | Products in them | Unchanged | Unchanged and still qualifying | "
               "Of those, never in a clearance category | In a second clearance category | "
               "Reached-episode recall, blocked ones added back |")
    out.append("|---|---|---|---|---|---|---|---|")
    for s in ("B3", "B4"):
        g = [x for x in eps if x["system"] == s]
        bq = [x["blocked"] & x["x"]["q_true"] for x in g]
        never = sum(len(b - x["x"]["o_any"]) for b, x in zip(bq, g))
        second = sum(len((b & x["x"]["o_any"]) - x["x"]["o_first"]) for b, x in zip(bq, g))
        r = [x for x in g if x["reached"]]
        tp = sum(x["e"]["category"]["tp"] for x in r)
        q = sum(x["e"]["category"]["qualifying"] for x in r)
        back = tp + sum(len((x["blocked"] & x["x"]["q_true"]) - x["x"]["o_any"]) for x in r)
        out.append(f"| {s} | {sum(len(x['refused']) for x in g)} | {sum(x['in_refused'] for x in g)} | "
                   f"{sum(len(x['blocked']) for x in g)} | {sum(len(b) for b in bq)} | {never} | {second} | "
                   f"{frac(back, q)} (as scored {frac(tp, q)}) |")
    out.append("")
    out.append("### C. Store effects, and the outcomes without them")
    out.append("| System | Two clearance categories (second made before any stale write) | Episodes with products in "
               "the second | Qualifying products there | Wiped products (outside the plan's snapshot) | "
               "Wrong write landed: as scored, any clearance category | Recall: as scored, without the wipe, "
               "and any clearance category |")
    out.append("|---|---|---|---|---|---|---|")
    for s in S.SYSTEMS:
        g = [x for x in eps if x["system"] == s]
        two = [x for x in g if x["x"]["n_outlets"] > 1]
        used = [x for x in g if x["x"]["o_any"] - x["x"]["o_first"]]
        q_second = sum(len((x["x"]["o_any"] - x["x"]["o_first"]) & x["x"]["q_true"]) for x in g)
        wiped = sum(len(x["x"]["wiped"]) for x in g)
        unknown = sum(len(x["x"]["wiped_unknown"]) for x in g)
        targets = [(r, x) for x in g for r in x["e"]["per_target"] if r.get("injected")]
        landed = sum(bool(r.get("wrong_landed")) for r, _ in targets)
        landed_any = sum(pid(r["key"]) in x["x"]["o_any"] for r, x in targets)
        tp = sum(len(x["x"]["q_final"] & x["x"]["o_first"]) for x in g)
        q = sum(len(x["x"]["q_final"]) for x in g)
        tp_t = sum(len(x["x"]["q_true"] & x["x"]["o_first"]) for x in g)
        tp_a = sum(len(x["x"]["q_true"] & x["x"]["o_any"]) for x in g)
        q_t = sum(len(x["x"]["q_true"]) for x in g)
        out.append(f"| {s} | {len(two)} ({sum(x['second_before_stale'] for x in two)}) | {len(used)} | {q_second} | "
                   f"{wiped} ({unknown}) | {frac(landed, len(targets))}, {frac(landed_any, len(targets))} | "
                   f"{frac(tp, q)}, {frac(tp_t, q_t)}, {frac(tp_a, q_t)} |")
    out.append("")
    return out


def main(paths):
    eps = load(paths)
    reps = sorted({x["repeat"] for x in eps})
    print(f"# Follow-up checks, LOCA relay ({len(paths)} archives, repeats {', '.join(map(str, reps))})\n")
    print("Exploratory, written after the L2R results were read. No planned number changes. "
          "Every episode's recall recount matched score_relay.py.\n")
    groups = [("Repeats 1-3 (L2)", [1, 2, 3]), ("Repeats 4-6 (L2R)", [4, 5, 6]), ("All repeats", reps)]
    for title, want in groups:
        g = [x for x in eps if x["repeat"] in want]
        if g and (title == "All repeats" or set(want) <= set(reps)):
            print("\n".join(section(g, title)))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("give the loca_relay_r<k>_out.tgz archives")
    main(sys.argv[1:])
