"""Count FreshLog v2's conflict replies in the live runs, and those that carry the false "occurs more than once" note.

The note is explained in ../decision-points/README.md, under "A wrong reason in the conflict reply, fixed after the
run". This script reads the v2 system's logs (freshlog_v2.jsonl, one per task) inside data/a7_runs.tgz without
unpacking it. The logs keep each reply but not the file versions, so whether those quotes repeat cannot be checked
from them.

  python3 analysis/false_note_count.py data/a7_runs.tgz > results/all/false_note_count.txt
"""
import collections
import json
import sys
import tarfile

NOTE = "occurs more than once"


def main(path):
    conflicts = collections.Counter()
    noted = []
    with tarfile.open(path) as t:
        for m in sorted(t.getmembers(), key=lambda m: m.name):
            if not m.name.endswith("/freshlog_v2.jsonl"):
                continue
            parts = m.name.split("/")          # a7/<half>/logs/<run>/freshlog_v2.jsonl
            half, run = parts[1], parts[-2]
            for line in t.extractfile(m).read().decode().splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("event") != "edit" or d.get("v2_kind") != "conflict":
                    continue
                conflicts[half] += 1
                if NOTE in line:
                    noted.append((half, run, d.get("step"), d.get("acted")))
    print("FreshLog v2's conflict replies in the live runs (v2 system, all 500 tasks)")
    for half in sorted(conflicts):
        print(f"  {half}: {conflicts[half]} conflict replies, {sum(n[0] == half for n in noted)} with the note")
    print(f"  all: {sum(conflicts.values())} conflict replies, {len(noted)} with the note,"
          f" in {len({n[1] for n in noted})} runs")
    for half, run, step, acted in noted:
        print(f"    {half} {run}, step {step}, reply shown to the agent: {acted}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/a7_runs.tgz")
