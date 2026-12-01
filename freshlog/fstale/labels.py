"""Manual-validation sheet: 50 flagged events (stratified) + 20 unflagged failed edits, for 2 annotators.

Each annotator fills label_A / label_B with: stale / not_stale / unsure, independently, by opening the
trajectory at that step (the pilot report or the raw file). The detector's verdict is in label_key.csv;
don't open it until both have finished.
`./run.sh labels --score` then reports precision of the detector and Cohen's kappa between annotators.
"""
import csv
import json
import os
import random

from .run import OUT, analyze_one, list_trajs

# the sheet is blind: the detector's verdict and its evidence go to a separate answer key
FIELDS = ["id", "dataset", "traj_id", "step", "file", "agent_action", "tool_said", "label_A", "label_B", "notes"]
KEY_FIELDS = ["id", "detector_says", "belief_step", "change_steps", "what_agent_assumed"]


def make(src, n_flag=50, n_unflag=20, seed=0):
    rng = random.Random(seed)
    stale = [json.loads(l) for l in open(os.path.join(src, "stale.jsonl"))]
    stale = [s for s in stale if s["stale_type"] != "S3?"]
    by_type = {}
    for s in stale:
        by_type.setdefault(s["stale_type"] + "/" + s["consequence"], []).append(s)
    picks, k = [], 0
    while len(picks) < n_flag and any(by_type.values()):  # round-robin over strata
        key = sorted(by_type)[k % len(by_type)]
        if by_type[key]:
            picks.append(by_type[key].pop(rng.randrange(len(by_type[key]))))
        k += 1
    rows, paths = [], {}
    for s in picks:
        ds = s["dataset"]
        paths.setdefault(ds, dict(list_trajs(ds)))
        ev = analyze_one(ds, s["traj_id"], paths[ds][s["traj_id"]], keep_events=True)["events"][s["step"]]
        rows.append([s["dataset"], s["traj_id"], s["step"], f"STALE {s['stale_type']} ({s['consequence']})",
                     s["file"], s["last_seen_step"], s["change_steps"], s["believed"], ev["action"][:600], ev["obs"][:400]])
    # unflagged failed edits (never_seen / mismatch) to estimate what the detector misses
    summ = [json.loads(l) for l in open(os.path.join(src, "summary.jsonl"))]
    cand = [s for s in summ if s["never_seen"] or s["mismatch_unchanged"]]
    rng.shuffle(cand)
    for s in cand:
        if len(rows) >= n_flag + n_unflag:
            break
        ds = s["dataset"]
        paths.setdefault(ds, dict(list_trajs(ds)))
        evs = analyze_one(ds, s["traj_id"], paths[ds][s["traj_id"]], keep_events=True)["events"]
        un = [e for e in evs if set(e.get("flags", [])) & {"never_seen", "mismatch_unchanged"}]
        if un:
            e = rng.choice(un)
            rows.append([ds, s["traj_id"], e["step"], "NOT stale (" + e["flags"][0] + ")", e["file"], "", "",
                         (e["edit"] or {}).get("search", "")[:400], e["action"][:600], e["obs"][:400]])
    rng.shuffle(rows)  # so annotators can't infer the label from position
    d = os.path.join(OUT, "labels")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "label_sheet.csv")
    with open(path, "w", newline="") as fh, open(os.path.join(d, "label_key.csv"), "w", newline="") as kh:
        w, k = csv.writer(fh), csv.writer(kh)
        w.writerow(FIELDS)
        k.writerow(KEY_FIELDS)
        for i, (ds, tid, step, says, f, bstep, chs, assumed, action, said) in enumerate(rows, 1):
            w.writerow([i, ds, tid, step, f, action, said, "", "", ""])
            k.writerow([i, says, bstep, chs, assumed])
    return path, len(rows)


def score(path):
    key = {r["id"]: r for r in csv.DictReader(open(os.path.join(os.path.dirname(path), "label_key.csv")))}
    rows = [dict(r, **key[r["id"]]) for r in csv.DictReader(open(path))]
    done = [r for r in rows if r["label_A"] and r["label_B"]]
    if not done:
        print("no rows labelled by both annotators yet")
        return
    agree = sum(r["label_A"] == r["label_B"] for r in done) / len(done)
    cats = sorted({r["label_A"] for r in done} | {r["label_B"] for r in done})
    pe = sum((sum(r["label_A"] == c for r in done) / len(done)) * (sum(r["label_B"] == c for r in done) / len(done))
             for c in cats)
    kappa = (agree - pe) / (1 - pe) if pe < 1 else 1.0
    consensus = [r for r in done if r["label_A"] == r["label_B"] and r["label_A"] != "unsure"]
    flagged = [r for r in consensus if r["detector_says"].startswith("STALE")]
    unflag = [r for r in consensus if not r["detector_says"].startswith("STALE")]
    prec = sum(r["label_A"] == "stale" for r in flagged) / max(1, len(flagged))
    miss = sum(r["label_A"] == "stale" for r in unflag) / max(1, len(unflag))
    print(f"rows labelled by both: {len(done)}   raw agreement {agree:.2f}   Cohen's kappa {kappa:.2f}")
    print(f"detector precision (consensus): {prec:.2f}  on {len(flagged)} flagged events")
    print(f"missed-stale rate among unflagged failed edits: {miss:.2f}  on {len(unflag)} events")
