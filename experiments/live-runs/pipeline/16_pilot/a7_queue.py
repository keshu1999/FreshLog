"""A7 queue files (plans/ANALYSIS_PLAN_A7.md section 2): all 500 SWE-bench Verified instances, in a fixed order.

    python a7_queue.py PARQUET OUT_DIR [--cache CACHE.json]

PARQUET: the Verified test split at rev c104f840 (sha256 a45b1fe4e2f0c839..., the same file as
/opt/data/swebench_verified.parquet in the agent .sif); the script stops if the sha256 differs.
Rule: sort the 500 instance ids, random.Random(0).shuffle them; positions 1-250 are half A, 251-500 half B.
Each queue line is `iid, image` with the SWE-bench image tag v1 pinned by digest (Docker Hub, as in
pipeline/14_images/pilot_images.tsv), so the job builds exactly that image. Writes
  OUT_DIR/a7_queue_A.txt, OUT_DIR/a7_queue_B.txt    (for `condor_submit pilot.sub QFILE=a7_queue_A.txt`)
  OUT_DIR/a7_images.tsv                              (position, half, iid, image, Hub compressed GB, tag date)
It stops if any instance has no v1 tag. The digest lookups (hub.docker.com tag API, no pulls) are cached in --cache.
"""
import argparse
import hashlib
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

import pyarrow.parquet as pq

PARQUET_SHA256 = "a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd"


def repo_of(iid):
    return "sweb.eval.x86_64." + iid.replace("__", "_1776_").lower()


def v1_tag(iid):
    url = f"https://hub.docker.com/v2/repositories/swebench/{repo_of(iid)}/tags/v1"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                t = json.load(r)
            return {"digest": t["digest"], "gb": round(t.get("full_size", 0) / 1e9, 2),
                    "date": (t.get("last_updated") or "")[:10]}
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429:
                time.sleep(30 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{iid}: Docker Hub did not answer")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("parquet")
    ap.add_argument("out_dir")
    ap.add_argument("--cache", default=None)
    a = ap.parse_args()
    sha = hashlib.sha256(open(a.parquet, "rb").read()).hexdigest()
    if sha != PARQUET_SHA256:
        sys.exit(f"parquet sha256 {sha} is not the pinned {PARQUET_SHA256}")
    ids = sorted(pq.read_table(a.parquet, columns=["instance_id"]).column("instance_id").to_pylist())
    if len(ids) != 500 or len(set(ids)) != 500:
        sys.exit(f"expected 500 distinct ids, got {len(ids)}")
    order = list(ids)
    random.Random(0).shuffle(order)

    cache = json.load(open(a.cache)) if a.cache and os.path.exists(a.cache) else {}
    for i, iid in enumerate(order, 1):
        if iid not in cache:
            cache[iid] = v1_tag(iid)
            if a.cache and i % 25 == 0:
                json.dump(cache, open(a.cache, "w"), indent=0)
            time.sleep(0.2)
    if a.cache:
        json.dump(cache, open(a.cache, "w"), indent=0)
    missing = [iid for iid in order if not cache.get(iid)]
    if missing:
        sys.exit(f"{len(missing)} instances have no v1 tag: {missing[:10]}")

    def image(iid):
        return f"docker://swebench/{repo_of(iid)}@{cache[iid]['digest']}"

    os.makedirs(a.out_dir, exist_ok=True)
    halves = {"A": order[:250], "B": order[250:]}
    for h, part in halves.items():
        with open(os.path.join(a.out_dir, f"a7_queue_{h}.txt"), "w") as f:
            for iid in part:
                f.write(f"{iid}, {image(iid)}\n")
    with open(os.path.join(a.out_dir, "a7_images.tsv"), "w") as f:
        f.write(f"# A7 order: sorted Verified ids (parquet sha256 {sha}), random.Random(0).shuffle; "
                f"1-250 half A, 251-500 half B. Images tag v1 by digest (Docker Hub, looked up {time.strftime('%Y-%m-%d')})\n")
        f.write("position\thalf\tinstance\timage\thub_compressed_GB\ttag_date\n")
        for i, iid in enumerate(order, 1):
            f.write(f"{i}\t{'A' if i <= 250 else 'B'}\t{iid}\t{image(iid)}\t{cache[iid]['gb']}\t{cache[iid]['date']}\n")
    gb = [cache[i]["gb"] for i in order]
    print(f"500 instances: half A {len(halves['A'])}, half B {len(halves['B'])}; first of A {order[0]}, first of B "
          f"{order[250]}; Hub compressed size total {sum(gb):.0f} GB, max {max(gb)} GB")


if __name__ == "__main__":
    main()
