"""Draw the A6 pilot tasks: 10 SWE-bench Verified instances, uniformly at random, seed 0.

    python pilot_draw.py PARQUET [N] [SEED]

PARQUET is the Verified test split at rev c104f840 (sha256 a45b1fe4e2f0c839..., the file in the agent .sif at
/opt/data/swebench_verified.parquet). Rule: sort all instance ids, then random.Random(SEED).sample(ids, N).
Prints the list in draw order; the order is also the order of the image timing job (its first 3).
"""
import hashlib
import random
import sys

import pyarrow.parquet as pq


def main():
    path = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    ids = sorted(pq.read_table(path, columns=["instance_id"]).column("instance_id").to_pylist())
    pick = random.Random(seed).sample(ids, n)
    print(f"# A6 pilot draw: random.Random({seed}).sample(sorted ids, {n}) from {len(ids)} Verified instances")
    print(f"# parquet sha256 {sha}")
    for i in pick:
        print(i)


if __name__ == "__main__":
    main()
