"""Score the LOCA relay runs the same way for all three systems.

  python score_relay.py --gate DIR --expect N         in the job, on its folder: the relay's checks (PASS / FAIL)
  python score_relay.py OUT.tgz [OUT.tgz ...] [--csv targets.csv]
                                                      on the laptop: the outcomes of ANALYSIS_PLAN_L2.md, one archive
                                                      per repeat (loca_relay_r1_out.tgz, ...)
Inputs, for each system S (B0, B3, B4):
  loca_out_S/tasks/<Task>/state<i>/   LOCA's outputs: trajectory.json, eval.json, token_stats.json and the store's
                                      final data (local_db/woocommerce/products.json and categories.json)
  relay_log_S/*.jsonl                 relay.py's events, one file per relay process
  home_S/freshlog_relay.json          the relay's settings for S
Every number is computed from these files. Standard library only (Python 3.8+).

Per changed product ("target": a product that qualified until another user recorded 12 more sales for it):
  attempted     the agent sent a write to it after the change
  first_stale   that first write was based on the old data (no read of the product in between)
  reread        the agent read the product again before its first write (or, with no write, at all)
  refused       B3 and B4 only: a write to it was not applied
  resent        after a refusal, the agent sent a write to it again (it then goes through)
  wrong_landed  at the end it is in the clearance category, although it no longer qualifies (the primary outcome)
Per episode, the grader's category check is recomputed from the store's final data with the grader's own rule.

The gate prints setup checks only, no outcome counts (the plan checks the pilot for setup errors only). Its rules were
corrected after the pilot (DEVIATIONS_L2.md, 1): a call to a tool that does not exist is answered by LOCA itself and never
reaches the service, and the plan can only run in an episode where Qwen reads a product. They were corrected again after
repeats 2 and 3 (DEVIATIONS_L2.md, 4): in an episode where Qwen makes no WooCommerce call, the relay still starts but has
no calls to carry.
"""
import argparse
import collections
import csv
import json
import os
import random
import re
import sys
import tarfile
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from relay import low_selling  # noqa: E402  (the task's rule, as its grader applies it)

SYSTEMS = ("B0", "B3", "B4")
OUTLET_NAMES = ("Outlet/Clearance", "Outlet", "Clearance")      # the grader's names, in its order
EPISODE = re.compile(r"^loca_out_(B\d)/tasks/([^/]+)/(state\d+)/(?:trajectory|eval)\.json$")


class Source:
    """A job's outputs: its folder (in the job) or the archive it returned (on the laptop)."""

    def __init__(self, path):
        self.path, self.tar, self.members = path, None, {}
        names = []
        if os.path.isdir(path):
            for top in sorted(os.listdir(path)):
                if top.startswith(("loca_out_", "relay_log_", "home_")):
                    for root, _, files in os.walk(os.path.join(path, top)):
                        names += [os.path.relpath(os.path.join(root, f), path) for f in files]
        else:
            self.tar = tarfile.open(path)
            self.members = {m.name: m for m in self.tar.getmembers() if m.isfile()}
            names = list(self.members)
        self.names = sorted(n.replace(os.sep, "/") for n in names)
        self.name_set = set(self.names)

    def read(self, name):
        if self.tar is not None:
            return self.tar.extractfile(self.members[name]).read()
        with open(os.path.join(self.path, name), "rb") as f:
            return f.read()

    def json(self, name, default=None):
        if name not in self.name_set:
            return default
        try:
            return json.loads(self.read(name))
        except ValueError:
            return default

    def jsonl(self, name):
        out = []
        for line in self.read(name).decode("utf-8", "replace").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out


def systems(src):
    return sorted({m.group(1) for m in map(EPISODE.match, src.names) if m})


def episodes(src, system):
    return sorted({(m.group(2), m.group(3)) for m in map(EPISODE.match, src.names) if m and m.group(1) == system},
                  key=lambda ts: (ts[0], int(ts[1][5:])))


def messages(traj):
    """The longest message list in a LOCA trajectory (it keeps more than one)."""
    best, stack = [], [traj]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("messages", "full_messages_history") and isinstance(v, list) and len(v) > len(best):
                    best = v
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(x, list):
            stack.extend(i for i in x if isinstance(i, (dict, list)))
    return best


def in_outlet(product, outlet):
    return outlet is not None and any(isinstance(c, dict) and c.get("id") == outlet for c in product.get("categories") or [])


def score_episode(src, system, task, state):
    base = f"loca_out_{system}/tasks/{task}/{state}/"
    e = {"system": system, "task": task, "state": state}
    traj, ev_json = src.json(base + "trajectory.json"), src.json(base + "eval.json")
    e["complete"] = traj is not None and ev_json is not None
    e["accuracy"] = (ev_json or {}).get("accuracy")
    e["steps"] = (ev_json or {}).get("steps")
    meta = src.json(base + "groundtruth_workspace/generation_metadata.json", {}) or {}
    e["seed"] = (meta.get("generation_params") or {}).get("seed")
    usage = (src.json(base + "token_stats.json", {}) or {}).get("usage_tracking") or []
    e["completion_tokens"] = sum(u.get("completion_tokens") or 0 for u in usage)
    e["last_prompt_tokens"] = max((u.get("prompt_tokens") or 0 for u in usage), default=0)

    # what the agent sent and saw (trajectory). LOCA answers a call to a tool that does not exist itself, with
    # "Tool '<name>' not found", so that call never reaches the service (or the relay). Every other call does.
    msgs = messages(traj or {})
    replies = {m.get("tool_call_id"): str(m.get("content")) for m in msgs if m.get("role") == "tool"}
    woo_valid, woo_all, refusals_seen, unknown, reached = 0, 0, 0, [], collections.Counter()
    for m in msgs:
        for tc in m.get("tool_calls") or []:
            f = tc.get("function") or {}
            name = f.get("name") or ""
            if name.startswith("woocommerce_"):
                woo_all += 1
                try:
                    json.loads(f.get("arguments") or "{}")
                    woo_valid += 1
                except ValueError:
                    pass
                if replies.get(tc.get("id"), "").strip() == f"Tool '{name}' not found":
                    unknown.append(name)
                else:
                    reached[name[len("woocommerce_"):]] += 1
        if m.get("role") == "tool" and "Not applied: " in str(m.get("content")):
            refusals_seen += 1
    e.update(traj_woo_calls=woo_all, traj_woo_valid=woo_valid, traj_refusals_seen=refusals_seen,
             traj_woo_unknown=unknown, traj_woo_reached=dict(reached))

    # what the relay did
    logs = [n for n in src.names if n.startswith(f"relay_log_{system}/{task}__{state}__woocommerce__")]
    instances = [src.jsonl(n) for n in logs]
    with_calls = [x for x in instances if any(v.get("ev") == "call" for v in x)]
    ev = max(with_calls, key=len) if with_calls else []
    e["relay_instances"], e["relay_instances_with_calls"] = len(instances), len(with_calls)
    e["relay_systems"] = sorted({v.get("system") for x in instances for v in x})
    calls = [v for v in ev if v.get("ev") == "call"]
    e["relay_calls"] = len(calls)
    e["relay_calls_by_tool"] = dict(collections.Counter(v.get("tool") for v in calls))
    results = [v for v in ev if v.get("ev") == "result" and v.get("ok")]
    e["product_reads"] = sum(any(str(k).startswith("products:") for k in v.get("reads") or []) for v in results)
    written = {str(k).split(":", 1)[1] for v in results for k in v.get("writes") or [] if str(k).startswith("products:")}
    e["relay_refused"] = sum(v.get("action") == "refused" for v in calls)
    e["relay_forwarded_stale"] = sum(v.get("action") == "forwarded" and bool(v.get("stale")) for v in calls)
    e["relay_errors"] = [v for v in ev if v.get("ev") == "error"]
    e["refusal_chars"] = sum(len(v.get("reply") or "") for v in calls if v.get("action") == "refused")
    # the repeat, from the relay's start: the relay that carried the calls, or with no calls (Qwen made no WooCommerce
    # call) the one that started and stopped without any
    start = next((v for x in [ev] + instances for v in x if v.get("ev") == "start"), {})
    e["repeat"] = start.get("repeat")
    plans = [v for v in ev if v.get("ev") == "plan"]
    e["plan_events"] = len(plans)
    plan = plans[0] if plans else {}
    e["targets"] = list(plan.get("targets") or [])
    e["qualifying_at_plan"] = len(plan.get("qualifying") or [])

    # the clock: the container's time at the plan, plus the time the relay ran after it (the grader runs on that clock).
    # With no plan (Qwen read no product), the container's time when the relay stopped.
    now = None
    if plan.get("now"):
        last_t = max((v.get("t") or 0 for v in ev), default=plan.get("t") or 0)
        now = datetime.fromisoformat(plan["now"]) + timedelta(seconds=max(0.0, last_t - (plan.get("t") or last_t)))
    else:
        end = next((v for x in [ev] + instances for v in reversed(x) if v.get("ev") == "exit" and v.get("now")), None)
        now = datetime.fromisoformat(end["now"]) if end else None
    e["now"] = now.isoformat(timespec="seconds") if now else None

    # the store's final data, and the grader's category check recomputed from it
    products = src.json(base + "local_db/woocommerce/products.json", {}) or {}
    cats = src.json(base + "local_db/woocommerce/categories.json", {}) or {}
    cats = list(cats.values()) if isinstance(cats, dict) else list(cats)
    outlet = next((c.get("id") for c in cats if isinstance(c, dict) and c.get("name") in OUTLET_NAMES), None)
    tkeys = {k.split(":", 1)[1] for k in e["targets"]}
    e["outlet_not_via_relay"] = sorted({str(p.get("id")) for p in products.values() if in_outlet(p, outlet)} - written,
                                       key=lambda s: (len(s), s))
    if now is not None and products:
        q = {str(p.get("id")) for p in products.values() if low_selling(p, now)}
        o = {str(p.get("id")) for p in products.values() if in_outlet(p, outlet)}
        e["category"] = {"outlet_found": outlet is not None, "qualifying": len(q), "in_outlet": len(o),
                         "tp": len(q & o), "fn": len(q - o), "fp_targets": len((o - q) & tkeys),
                         "fp_other": len(o - q - tkeys), "grader_pass": bool(outlet is not None and q and q <= o and o <= q)}
    else:
        e["category"] = None

    # each changed product
    rows = []
    for k in e["targets"]:
        inj = next((v for v in ev if v.get("ev") == "inject" and v.get("key") == k), None)
        r = {"key": k, "name": (inj or {}).get("name"), "injected": bool(inj and inj.get("ok")), "change": (inj or {}).get("change")}
        after = [v for v in ev if inj and v.get("seq", 0) > inj["seq"]] if r["injected"] else []
        writes = [v for v in after if v.get("ev") == "call" and k in (v.get("writes") or [])]
        reads = [v for v in after if v.get("ev") == "result" and v.get("ok") and k in (v.get("reads") or [])]
        first = writes[0] if writes else None
        refused = [w for w in writes if w.get("action") == "refused"]
        r["attempted"] = first is not None
        r["first_stale"] = bool(first and k in (first.get("stale") or []))
        r["first_action"] = first.get("action") if first else None
        r["reread"] = any(x["seq"] < first["seq"] for x in reads) if first else bool(reads)
        r["refused"] = bool(refused)
        r["resent"] = bool(refused) and any(w.get("action") == "forwarded" and w["seq"] > refused[0]["seq"] for w in writes)
        final = products.get(k.split(":", 1)[1]) or {}
        r["final_in_outlet"] = in_outlet(final, outlet)
        r["final_qualifies"] = low_selling(final, now) if (final and now) else None
        r["wrong_landed"] = bool(r["injected"] and r["final_in_outlet"] and r["final_qualifies"] is False)
        rows.append(r)
    e["per_target"] = rows
    return e


# ---------------------------------------------------------------- the job's gate

def gate(root, expect):
    src = Source(root)
    lines, fails = [], [0]

    def check(ok, label, detail=""):
        lines.append(("PASS  " if ok else "FAIL  ") + label + (f": {detail}" if detail else ""))
        fails[0] += 0 if ok else 1

    scores = {s: [score_episode(src, s, t, st) for t, st in episodes(src, s)] for s in systems(src)}
    check(sorted(scores) == list(SYSTEMS), "all three systems ran", ", ".join(sorted(scores)) or "none")
    for s in sorted(scores):
        eps = scores[s]
        cfg = src.json(f"home_{s}/freshlog_relay.json", {}) or {}
        check(cfg.get("system") == s, f"{s}: its settings name it", json.dumps(cfg))
        check(len(eps) == expect and all(x["complete"] for x in eps), f"{s}: {expect} episodes finished",
              f"{sum(x['complete'] for x in eps)} complete of {len(eps)}")
        # one relay carries the calls that reached the service, and none in an episode where Qwen made no such call
        bad = [x["state"] for x in eps
               if not x["relay_instances"] or x["relay_instances_with_calls"] != (1 if x["traj_woo_reached"] else 0)]
        check(not bad, f"{s}: a relay started in each episode, and one relay carried all of its WooCommerce calls",
              f"not so in {bad}" if bad else "")
        no_calls = [x["state"] for x in eps if not x["traj_woo_reached"]]
        if no_calls:
            lines.append(f"INFO  {s}: Qwen made no WooCommerce call in {no_calls}, so its relay had no calls to carry there")
        bad = [x["state"] for x in eps if x["relay_systems"] not in ([s], [])]
        check(not bad, f"{s}: every relay event is labelled {s}", f"not so in {bad}" if bad else "")
        bad = [x["state"] for x in eps
               if (x["plan_events"], bool(x["targets"])) != ((1, True) if x["product_reads"] else (0, False))]
        check(not bad, f"{s}: the plan chose products once in each episode where Qwen read a product, and nowhere else",
              f"not so in {bad}" if bad else "")
        no_read = [x["state"] for x in eps if not x["product_reads"]]
        if no_read:
            lines.append(f"INFO  {s}: Qwen read no product in {no_read}, so the plan had nothing to act on there")
        bad = [(x["state"], x["relay_errors"][:1]) for x in eps if x["relay_errors"]]
        check(not bad, f"{s}: no relay errors", json.dumps(bad)[:600] if bad else "")
        bad = []
        for x in eps:
            t, r = x["traj_woo_reached"], x["relay_calls_by_tool"]
            if t != r:
                bad.append((x["state"], {k: (t.get(k, 0), r.get(k, 0)) for k in sorted(set(t) | set(r))
                                         if t.get(k, 0) != r.get(k, 0)}))
        check(not bad, f"{s}: the WooCommerce calls that reached the service are exactly the relay's, tool by tool",
              f"(state, {{tool: (trajectory, relay)}}) {bad}" if bad else "")
        unknown = [(x["state"], n) for x in eps for n in x["traj_woo_unknown"]]
        if unknown:
            lines.append(f"INFO  {s}: calls to tools that do not exist, answered by LOCA itself: {unknown}")
        bad = [(x["state"], x["outlet_not_via_relay"]) for x in eps if x["outlet_not_via_relay"]]
        check(not bad, f"{s}: every product in the clearance category got there through a write the relay passed on",
              f"(state, products) {bad}" if bad else "")
        if s == "B0":
            check(all(x["relay_refused"] == 0 for x in eps), "B0: nothing refused")
        else:
            check(all(x["relay_forwarded_stale"] == 0 for x in eps), f"{s}: every stale write was refused")
            bad = [(x["state"], x["relay_refused"], x["traj_refusals_seen"]) for x in eps
                   if x["traj_refusals_seen"] != x["relay_refused"]]
            check(not bad, f"{s}: every refusal reached the agent", f"(state, relay, trajectory) {bad}" if bad else "")
        rows = [r for x in eps for r in x["per_target"]]
        lines.append(f"INFO  {s}: {len(eps)} episodes, the plan ran in {sum(x['plan_events'] == 1 for x in eps)}, "
                     f"{sum(r['injected'] for r in rows)}/{len(rows)} chosen products changed, "
                     f"{sum(x['relay_calls'] for x in eps)} calls through the relay (no outcome counts here, on purpose)")
    if len(scores) > 1:
        by = {}
        for s, eps in scores.items():
            for x in eps:
                by.setdefault((x["task"], x["state"]), {})[s] = x["targets"]
        bad = [k for k, v in by.items() if len({json.dumps(t) for t in v.values() if t}) > 1]
        check(not bad, "the plan chose the same products in every system where it ran", f"not so in {bad}" if bad else "")
        partial = sorted(k for k, v in by.items() if any(v.values()) and not all(v.values()))
        if partial:
            lines.append(f"INFO  the plan did not run in every system for {partial}")
    lines.append(f"relay gate: {'FAIL' if fails[0] else 'PASS'} ({fails[0]} failed checks)")
    print("\n".join(lines))
    return 1 if fails[0] else 0


# ---------------------------------------------------------------- the analysis (laptop)

def rate(rows, key, cond=None):
    rows = [r for r in rows if cond is None or cond(r)]
    return (sum(bool(r[key]) for r in rows), len(rows))


def pct(n_d):
    n, d = n_d
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "0/0"


def boot(units, by_unit, fn, a, b, reps=2000, seed=0):
    """Paired bootstrap over units (repeat, state): fn(rows of a system) for a minus b, 95% percentile interval."""
    rng = random.Random(seed)
    diffs = []
    for _ in range(reps):
        pick = [rng.choice(units) for _ in units]
        ra = [r for u in pick for r in by_unit[u].get(a, [])]
        rb = [r for u in pick for r in by_unit[u].get(b, [])]
        va, vb = fn(ra), fn(rb)
        if va is not None and vb is not None:
            diffs.append(va - vb)
    diffs.sort()
    if not diffs:
        return None
    return diffs[int(0.025 * len(diffs))], diffs[min(len(diffs) - 1, int(0.975 * len(diffs)))]


def share(key):
    def fn(rows):
        rows = [r for r in rows if r["injected"]]
        return sum(bool(r[key]) for r in rows) / len(rows) if rows else None
    return fn


def secondary(units, by_unit, sys_rows, sys_eps, eps):
    """The plan's secondary outcomes with the same contrasts, as descriptive results (added Nov 30, after the primary
    analysis, as the plan already names them). The same units, bootstrap and seed as the primary, so the same draws.
    Per-product shares use the changed products, per-episode values the episodes, each as in the table above."""
    by_unit_ep = {}
    for x in eps:
        by_unit_ep.setdefault(x["unit"], {}).setdefault(x["system"], []).append(x)

    def refused_share(key):
        def fn(rows):
            rows = [r for r in rows if r["injected"] and r["refused"]]
            return sum(bool(r[key]) for r in rows) / len(rows) if rows else None
        return fn

    def ratio(num, den):
        def fn(xs):
            xs = [x for x in xs if den(x) is not None]
            d = sum(den(x) for x in xs)
            return sum(num(x) for x in xs) / d if d else None
        return fn

    def mean(val):
        def fn(xs):
            return sum(val(x) for x in xs) / len(xs) if xs else None
        return fn

    def cat(k, default=None):
        return lambda x: x["category"][k] if x["category"] else default

    every, b4b3 = (("B4", "B0"), ("B3", "B0"), ("B4", "B3")), (("B4", "B3"),)
    # label, per product?, fn, scale, unit, decimals, contrasts that exist
    rows = [
        ("agent wrote to it after the change", True, share("attempted"), 100, " pp", 1, every),
        ("first write based on old data", True, share("first_stale"), 100, " pp", 1, every),
        ("re-read it first", True, share("reread"), 100, " pp", 1, every),
        ("refused", True, share("refused"), 100, " pp", 1, b4b3),
        ("resent after a refusal", True, refused_share("resent"), 100, " pp", 1, b4b3),
        ("qualifying products moved (recall)", False, ratio(cat("tp"), cat("qualifying")), 100, " pp", 1, every),
        ("other wrong moves (per episode)", False, mean(cat("fp_other", 0)), 1, "", 2, every),
        ("grader's category check passed", False, mean(lambda x: bool(x["category"] and x["category"]["grader_pass"])),
         100, " pp", 1, every),
        ("LOCA accuracy (mean)", False, mean(lambda x: x["accuracy"] or 0), 1, "", 2, every),
        ("steps (mean)", False, mean(lambda x: x["steps"] or 0), 1, "", 1, every),
        ("completion tokens (mean)", False, mean(lambda x: x["completion_tokens"]), 1, "", 0, every),
        ("refusal reply characters (mean per refusal)", False, ratio(lambda x: x["refusal_chars"],
                                                                     lambda x: x["relay_refused"]), 1, "", 0, b4b3),
    ]
    out = ["", "**Secondary contrasts** (descriptive, as the plan says. The same units, bootstrap and seed as the "
               "primary, so the same draws):", "",
           "| measure | B4 - B0 | B3 - B0 | B4 - B3 |", "|---|---|---|---|"]
    for label, per_product, fn, scale, unit, d, which in rows:
        cells = []
        for a, b in (("B4", "B0"), ("B3", "B0"), ("B4", "B3")):
            if (a, b) not in which:
                cells.append("B0 refuses nothing")
                continue
            data = sys_rows if per_product else sys_eps
            va, vb = fn(data[a]), fn(data[b])
            ci = boot(units, by_unit if per_product else by_unit_ep, fn, a, b)
            if va is None or vb is None:
                cells.append("n/a")
                continue
            cells.append(f"{scale * (va - vb):+.{d}f}{unit}" +
                         (f" [{scale * ci[0]:+.{d}f}, {scale * ci[1]:+.{d}f}]" if ci else ""))
        out.append(f"| {label} | " + " | ".join(cells) + " |")
    return out


def analyse(paths, csv_path):
    eps = []
    for p in paths:
        src = Source(p)
        for s in systems(src):
            for t, st in episodes(src, s):
                x = score_episode(src, s, t, st)
                x["archive"] = os.path.basename(p)
                x["unit"] = (x["repeat"], t, st)
                eps.append(x)
    units = sorted({x["unit"] for x in eps if all(any(y["unit"] == x["unit"] and y["system"] == s for y in eps)
                                                 for s in SYSTEMS)}, key=str)
    eps = [x for x in eps if x["unit"] in units]
    by_unit = {}
    for x in eps:
        by_unit.setdefault(x["unit"], {}).setdefault(x["system"], []).extend(x["per_target"])
    out = [f"# LOCA relay results ({len(paths)} archive(s), {len(units)} units of (repeat, state) in all three systems)", ""]
    out.append("| measure | " + " | ".join(SYSTEMS) + " |")
    out.append("|---|" + "---|" * len(SYSTEMS))
    sys_rows = {s: [r for x in eps if x["system"] == s for r in x["per_target"]] for s in SYSTEMS}
    sys_eps = {s: [x for x in eps if x["system"] == s] for s in SYSTEMS}
    inj = {s: [r for r in sys_rows[s] if r["injected"]] for s in SYSTEMS}
    table = [
        ("episodes", lambda s: str(len(sys_eps[s]))),
        ("changed products", lambda s: str(len(inj[s]))),
        ("**wrong write landed** (primary)", lambda s: pct(rate(inj[s], "wrong_landed"))),
        ("agent wrote to it after the change", lambda s: pct(rate(inj[s], "attempted"))),
        ("first write based on old data", lambda s: pct(rate(inj[s], "first_stale"))),
        ("re-read it first", lambda s: pct(rate(inj[s], "reread"))),
        ("refused", lambda s: pct(rate(inj[s], "refused"))),
        ("resent after a refusal", lambda s: pct(rate(inj[s], "resent", lambda r: r["refused"]))),
        ("qualifying products moved (recall)", lambda s: pct((sum(x["category"]["tp"] for x in sys_eps[s] if x["category"]),
                                                              sum(x["category"]["qualifying"] for x in sys_eps[s] if x["category"])))),
        ("other wrong moves (per episode)", lambda s: f"{sum(x['category']['fp_other'] for x in sys_eps[s] if x['category']) / max(1, len(sys_eps[s])):.2f}"),
        ("grader's category check passed", lambda s: pct((sum(bool(x["category"] and x["category"]["grader_pass"]) for x in sys_eps[s]), len(sys_eps[s])))),
        ("LOCA accuracy (mean)", lambda s: f"{sum(x['accuracy'] or 0 for x in sys_eps[s]) / max(1, len(sys_eps[s])):.2f}"),
        ("steps (mean)", lambda s: f"{sum(x['steps'] or 0 for x in sys_eps[s]) / max(1, len(sys_eps[s])):.1f}"),
        ("completion tokens (mean)", lambda s: f"{sum(x['completion_tokens'] for x in sys_eps[s]) / max(1, len(sys_eps[s])):.0f}"),
        ("refusal reply characters (mean per refusal)",
         lambda s: f"{sum(x['refusal_chars'] for x in sys_eps[s]) / max(1, sum(x['relay_refused'] for x in sys_eps[s])):.0f}"),
    ]
    for label, fn in table:
        out.append(f"| {label} | " + " | ".join(fn(s) for s in SYSTEMS) + " |")
    out += ["", "**Contrasts** (paired bootstrap over units, 2,000 resamples, seed 0, 95% interval):", ""]
    for a, b in (("B4", "B0"), ("B3", "B0"), ("B4", "B3")):
        va, vb = share("wrong_landed")(sys_rows[a]), share("wrong_landed")(sys_rows[b])
        ci = boot(units, by_unit, share("wrong_landed"), a, b)
        if va is not None and vb is not None:
            out.append(f"- wrong write landed, {a} - {b}: {100 * (va - vb):+.1f} pp"
                       + (f" [{100 * ci[0]:+.1f}, {100 * ci[1]:+.1f}]" if ci else ""))
    out += secondary(units, by_unit, sys_rows, sys_eps, eps)
    print("\n".join(out))
    if csv_path:
        cols = ["archive", "repeat", "system", "task", "state", "seed", "key", "name", "injected", "attempted", "first_stale",
                "first_action", "reread", "refused", "resent", "final_in_outlet", "final_qualifies", "wrong_landed", "change"]
        with open(csv_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for x in eps:
                for r in x["per_target"]:
                    w.writerow({**{c: x.get(c) for c in cols if c in x}, **{c: r.get(c) for c in cols if c in r}})
        print(f"\nwrote {csv_path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("inputs", nargs="*")
    ap.add_argument("--gate", help="the job's folder")
    ap.add_argument("--expect", type=int, default=5, help="episodes per system")
    ap.add_argument("--csv", help="write one row per changed product")
    a = ap.parse_args()
    if a.gate:
        sys.exit(gate(a.gate, a.expect))
    if not a.inputs:
        ap.error("give the archives to analyse, or --gate DIR")
    analyse(a.inputs, a.csv)


if __name__ == "__main__":
    main()
