#!/usr/bin/env python3
"""Summarize replay_fidelity_regression.sh output: one row per case, original vs patched. Exit 1 if patched is worse."""
import re
import sys

rows, order = {}, []
for line in open(sys.argv[1]):
    m = re.match(r"^(\S+) (orig|fm) (.*)$", line.strip())
    if not m:
        continue
    cid, v, r = m.groups()
    rows.setdefault(cid, {})[v] = r
    if cid not in order:
        order.append(cid)


def target(s):
    m = re.search(r"target (\d+)/(\d+)", s)
    return (int(m.group(1)), int(m.group(2))) if m else None


bad = 0
print(f"{'case':42s} {'original: all | target':28s} {'patched: all | target':28s} verdict")
for cid in order:
    o, p = rows[cid].get("orig", "?"), rows[cid].get("fm", "?")
    to, tp = target(o), target(p)
    worse = tp is None or (to is not None and tp[0] * max(to[1], 1) < to[0] * max(tp[1], 1))
    verdict = "WORSE" if worse else ("perfect" if tp[0] == tp[1] else "imperfect")
    bad += worse
    print(f"{cid:42s} {o:28s} {p:28s} {verdict}")
print(f"\n{len(order)} cases; patched worse on {bad}")
sys.exit(1 if bad else 0)
