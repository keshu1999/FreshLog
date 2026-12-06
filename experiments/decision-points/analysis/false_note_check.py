"""FreshLog v2's false conflict reason at the 574 moments of the v2 run, and the main shares without those moments.

The check_edit this run used (../../freshlog/poc/freshlog/v2_as_run.py) adds "The quoted text occurs more than once in
the version from step S, so FreshLog did not apply it." to a conflict reply whenever the line rule says the edit is a
clean merge but v2 answers with a conflict. v2.py, fixed after the run, adds it only when the quote repeats. That reason is true only when the quote repeats in the old version (`multi` in
rebase_classes.csv). When another safety rule refused the merge, it is false. The note also follows the last
numbered line of the reply without a line break.

The moments are those with class clean_merge in results/v2/rebase_classes.csv and v2_verdict conflict in
results/v2/cases_a5.jsonl. With --inputs (the release asset decision-points-v2-inputs.tgz) the script also checks
that exactly these moments' V2 requests carry the note.

The shares are per-moment means, each moment weighted equally, as in results/v2/a5_class_shares.txt. On all 574
moments they give back its +0.4 (stale repeats) and -70.9 (re-checks). This check was made after the fact, so it
has no interval and is not one of the plan's results.

  python3 analysis/false_note_check.py --inputs decision-points-v2-inputs.tgz > results/v2/false_note_check.txt
"""
import argparse
import collections
import csv
import gzip
import json
import os
import tarfile

NOTE = b"occurs more than once"
CLASSES = (("stale_repeat", "stale repeats"), ("refresh", "re-checks"), ("fresh_edit", "current-anchor edits"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cases", default="results/v2/cases_a5.jsonl")
    ap.add_argument("--classes", default="results/v2/rebase_classes.csv")
    ap.add_argument("--samples", default="results/v2/samples_a5.csv.gz")
    ap.add_argument("--inputs", help="decision-points-v2-inputs.tgz, to check the V2 requests themselves")
    a = ap.parse_args()

    count, total = collections.defaultdict(collections.Counter), collections.Counter()
    with gzip.open(a.samples, "rt") as f:
        for r in csv.DictReader(f):
            count[(r["case"], r["cond"])][r["class"]] += 1
            total[(r["case"], r["cond"])] += 1
    moments = sorted({case for case, _ in total})
    verdict = {}
    with open(a.cases) as f:
        for line in f:
            d = json.loads(line)
            verdict[d["case"]] = d.get("v2_verdict")
    with open(a.classes) as f:
        rows = {r["case"]: r for r in csv.DictReader(f)}
    assert len(moments) == 574, len(moments)
    assert all(m in verdict and m in rows for m in moments)

    noted = [m for m in moments if rows[m]["class"] == "clean_merge" and verdict[m] == "conflict"]
    true_note = [m for m in noted if rows[m]["multi"] == "True"]
    conflicts = [m for m in moments if verdict[m] == "conflict"]
    print("FreshLog v2's conflict note \"The quoted text occurs more than once ...\" at the 574 moments")
    print(f"  moments with the note (line rule: clean merge, v2's verdict: conflict): {len(noted)} of {len(moments)},"
          f" all among the {len(conflicts)} conflicts")
    print(f"  the quote repeats in the old version, so the note is true: {len(true_note)} {true_note}")
    print(f"  the quote occurs once, so the note is false: {len(noted) - len(true_note)}")
    if a.inputs:
        carried = set()
        with tarfile.open(a.inputs) as t:
            for m in t.getmembers():
                if m.name.endswith("_V2.json") and NOTE in t.extractfile(m).read():
                    carried.add(os.path.basename(m.name)[:-len("_V2.json")])
        same = "the same moments" if carried == set(noted) else "NOT the same moments"
        print(f"  V2 requests in {os.path.basename(a.inputs)} that carry the note: {len(carried)}, {same}")
    else:
        print("  V2 requests not checked (no --inputs)")

    def mean(cases, cond, cls):
        return sum(100 * count[(c, cond)][cls] / total[(c, cond)] for c in cases) / len(cases)

    groups = [("all moments", moments),
              ("moments without the note", [m for m in moments if m not in noted]),
              ("conflicts with the note", [m for m in conflicts if m in noted]),
              ("conflicts without the note", [m for m in conflicts if m not in noted]),
              ("the false notes only", [m for m in noted if m not in true_note])]
    print()
    print("Shares of answers, B0 -> V2 (V2 - B0 in points), each moment weighted equally. After the fact, no intervals.")
    for name, cases in groups:
        cells = []
        for cls, label in CLASSES:
            b, v = mean(cases, "B0", cls), mean(cases, "V2", cls)
            cells.append(f"{label} {b:.1f}% -> {v:.1f}% ({v - b:+.1f})")
        print(f"  {name} ({len(cases)}): " + ", ".join(cells))


if __name__ == "__main__":
    main()
