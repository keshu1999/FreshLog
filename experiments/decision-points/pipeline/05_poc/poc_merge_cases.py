#!/usr/bin/env python3
"""Merge case files into one, dropping repeats of the same stale moment (dataset, instance, t, file).
The first file listed wins, so put the case files that come with the code first: their ids are kept and earlier results compare one-to-one.
Adds a "source" field (the file a case came from); load_cases ignores extra fields.
  python3 poc_merge_cases.py OUT.yaml IN1.yaml IN2.yaml ...
"""
import sys

import yaml


def main():
    out, ins = sys.argv[1], sys.argv[2:]
    seen, ids, merged, report = set(), set(), [], []
    for path in ins:
        cases = yaml.safe_load(open(path)) or []
        kept = 0
        for c in cases:
            key = (c["dataset"], c["instance"], c["t"], c["file"])
            if key in seen:
                continue
            if c["id"] in ids:
                raise SystemExit(f"duplicate id {c['id']} for a different moment in {path}")
            seen.add(key); ids.add(c["id"]); kept += 1
            merged.append({**c, "source": path.rsplit("/", 1)[-1]})
        report.append(f"{path.rsplit('/', 1)[-1]}: {len(cases)} cases, {kept} new")
    yaml.safe_dump(merged, open(out, "w"), sort_keys=False, width=200)
    print("; ".join(report) + f" -> {len(merged)} cases in {out}")


if __name__ == "__main__":
    main()
