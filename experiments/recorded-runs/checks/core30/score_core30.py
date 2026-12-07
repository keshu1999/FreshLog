"""Score the 30 blind labels against the detector's sealed verdicts and the independent re-implementation's rules.

The rules are in SCORING_PLAN.md, fixed before the label sheet was saved (its timeline is at the end). Counts only,
no intervals: the 30 cases were picked on purpose, so they are not a sample.

  python3 score_core30.py        # reads labels.csv, fstale_verdicts.csv and cases.csv, writes core30_scores.md
"""
import argparse
import collections
import csv
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

YNA = {"YES", "NO", "AMBIGUOUS"}
VISIBLE = YNA | {"NOT_APPLICABLE"}
STALE = {"STRICT_STALE_CONTEXT", "RECALL_ATTENTION_FAILURE", "BROAD_RELIANCE_VISIBILITY_UNKNOWN"}
NOT_STALE = {"NOT_SUPERSEDED_RELIANCE", "INVALID_OPPORTUNITY"}
CATEGORIES = STALE | NOT_STALE | {"AMBIGUOUS"}
CONSEQUENCES = {"FAILED_EDIT", "SILENT_DUPLICATE_EDIT", "WRONG_SUCCESSFUL_EDIT", "LINE_LOCATION_DRIFT",
                "EXTRA_TOOL_CALLS", "EXTRA_STEPS", "TEST_FAILURE", "NO_OBSERVED_HARM", "UNKNOWN_HARM"}
CONFIDENCE = {"HIGH", "MEDIUM", "LOW"}
COLS = ("stale reliance", "not stale reliance", "ambiguous")
FSTALE_ROWS = (("failed_edit", "failed-edit flags"), ("silent_duplicate_edit", "duplicate flags"),
               ("line_number_after_change", "line-number flags"), ("none", "unflagged"))
RULE_ROWS = (("EXACT_OBSOLETE_STRING_REUSE", "exact reuse of an obsolete string"),
             ("DUPLICATE_APPLIED_EXPANSION", "duplicate applied expansion"),
             ("POSSIBLE_LINE_LOCATION_DRIFT", "possible line drift"), ("", "detector negative"))


def outcome(category):
    return COLS[0] if category in STALE else COLS[1] if category in NOT_STALE else COLS[2]


def derived(r):
    """The category that follows from the three answers (the table in SCORING_PLAN.md)."""
    if r["opportunity_valid"] == "NO":
        return "INVALID_OPPORTUNITY"
    if r["superseded_reliance"] == "NO":
        return "NOT_SUPERSEDED_RELIANCE"
    if "AMBIGUOUS" in (r["opportunity_valid"], r["superseded_reliance"]):
        return "AMBIGUOUS"
    return {"NO": "STRICT_STALE_CONTEXT", "YES": "RECALL_ATTENTION_FAILURE",
            "AMBIGUOUS": "BROAD_RELIANCE_VISIBILITY_UNKNOWN"}.get(r["current_relevant_state_visible"], "AMBIGUOUS")


def load_labels(path):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8-sig")))
    rows = [{k.strip(): (v or "").strip() for k, v in r.items()} for r in rows]
    errors = []
    if len(rows) != 30 or len({r["blinded_review_id"] for r in rows}) != 30:
        errors.append(f"expected 30 distinct cases, found {len(rows)}")
    for r in rows:
        cid = r.get("blinded_review_id", "?")
        for field, allowed in (("opportunity_valid", YNA), ("superseded_reliance", YNA),
                               ("current_relevant_state_visible", VISIBLE), ("final_manual_category", CATEGORIES),
                               ("confidence", CONFIDENCE)):
            if r.get(field, "").upper() not in allowed:
                errors.append(f"{cid}: {field} = {r.get(field)!r}")
            else:
                r[field] = r[field].upper()
        parts = [p.strip().upper() for p in r.get("consequence", "").replace(";", "|").split("|") if p.strip()]
        if not parts or any(p not in CONSEQUENCES for p in parts):
            errors.append(f"{cid}: consequence = {r.get('consequence')!r}")
        r["consequence_set"] = set(parts)
        if not r.get("reasoning"):
            errors.append(f"{cid}: no reasoning")
    if errors:
        sys.exit("The sheet is not complete:\n  " + "\n  ".join(errors))
    return {r["blinded_review_id"]: r for r in rows}


def table(title, groups, labels):
    lines = [f"**{title}**", "", "| Verdict | Cases | " + " | ".join(COLS) + " |", "|---|---|---|---|---|"]
    for name, ids in groups:
        if not ids:
            continue
        c = collections.Counter(outcome(labels[i]["final_manual_category"]) for i in ids)
        lines.append(f"| {name} | {len(ids)} | " + " | ".join(str(c[k]) for k in COLS) + " |")
    return lines + [""]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--labels", default=os.path.join(HERE, "labels.csv"))
    ap.add_argument("--verdicts", default=os.path.join(HERE, "fstale_verdicts.csv"))
    ap.add_argument("--out", default=os.path.join(HERE, "core30_scores.md"))
    a = ap.parse_args()
    labels = load_labels(a.labels)
    fst = {r["core_review_id"]: r for r in csv.DictReader(open(a.verdicts))}
    rule = {r["case"]: r["independent_rule"] for r in csv.DictReader(open(os.path.join(HERE, "cases.csv")))}
    assert set(labels) == set(fst) == set(rule)

    out = ["# 30-case blind review, scored", "",
           f"Labels: `{os.path.basename(a.labels)}`, sha256 `{hashlib.sha256(open(a.labels, 'rb').read()).hexdigest()}`.",
           f"Detector verdicts: `{os.path.basename(a.verdicts)}` (version {next(iter(fst.values()))['fstale_commit']}). "
           "Rules: `SCORING_PLAN.md`, fixed before the label sheet was saved. Counts only: the 30 cases are a "
           "calibration set picked on purpose, not a sample.", ""]
    cats = collections.Counter(r["final_manual_category"] for r in labels.values())
    out += ["**Labels by category:** " + ", ".join(f"{k} {v}" for k, v in sorted(cats.items())), ""]
    out += table("Table A: the detector's verdict against the label",
                 [(name, [i for i in labels if fst[i]["fstale_verdict"] == v]) for v, name in FSTALE_ROWS], labels)
    out += table("Table B: the independent re-implementation's rule against the label",
                 [(name, [i for i in labels if rule[i] == v]) for v, name in RULE_ROWS], labels)

    flagged_stale = [i for i in labels if fst[i]["fstale_verdict"] != "none"
                     and outcome(labels[i]["final_manual_category"]) == COLS[0]]
    vis = collections.Counter((fst[i]["fstale_fresh_content_visible"], labels[i]["current_relevant_state_visible"])
                              for i in flagged_stale)
    out += ["**Visibility, for the detector's flags judged stale reliance** (its fresh_content_visible, label):", ""]
    out += [f"- detector {f}, label {h}: {n}" for (f, h), n in sorted(vis.items())] + [""]

    want = {"failed_edit": "FAILED_EDIT", "silent_duplicate_edit": "SILENT_DUPLICATE_EDIT",
            "line_number_after_change": "LINE_LOCATION_DRIFT"}
    flagged = [i for i in labels if fst[i]["fstale_verdict"] != "none"]
    same = sum(want[fst[i]["fstale_verdict"]] in labels[i]["consequence_set"] for i in flagged)
    out += [f"**Consequence, for the detector's {len(flagged)} flags:** the label names the detector's consequence "
            f"in {same}.", ""]

    odd = [(i, labels[i]["final_manual_category"], derived(labels[i])) for i in sorted(labels)
           if derived(labels[i]) != labels[i]["final_manual_category"]]
    out += ["**Rows whose category does not follow from their answers** (used as written):", ""]
    out += [f"- {i}: written {w}, the answers give {d}" for i, w, d in odd] or ["- none"]
    with open(a.out, "w") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
