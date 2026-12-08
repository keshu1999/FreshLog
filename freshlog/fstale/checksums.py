"""Check downloaded recorded runs against the files the published 3,100-run table was computed from.

sha256sums.txt, next to this file, lists the sha256 of every extracted run and results file of the seven datasets
and of the Complexity Trap evaluation archive, as paths under data/raw/. The downloads follow the current files on
Hugging Face, GitHub and the SWE-bench S3 bucket, with no pinned revision, so a file that does not match means its
source has changed since the table was made.

`./run.sh fetch` checks the datasets it downloads (`--no-verify` skips the check), and `./run.sh verify [DATASET ...]`
checks what is on disk.
"""
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor

from .run import RAW

SUMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sha256sums.txt")
EVAL = "ct_eval.tar"


def load(sums=SUMS):
    """{path under data/raw: sha256}"""
    want = {}
    with open(sums, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if line:
                digest, rel = line.split("  ", 1)
                want[rel] = digest
    return want


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def check(names, raw=RAW, sums=SUMS):
    """{group: (matching, missing, changed)} for the named datasets. The evaluation archive is its own group, checked
    when a ct_* dataset is named (their results come from it)."""
    want = load(sums)
    picked = {}
    for rel in want:
        top = rel.split("/", 1)[0]
        if top in names:
            picked[rel] = top
        elif rel == EVAL and any(n.startswith("ct_") for n in names):
            picked[rel] = EVAL

    def one(rel):
        p = os.path.join(raw, rel)
        if not os.path.exists(p):
            return rel, "missing"
        return rel, "ok" if sha256(p) == want[rel] else "changed"

    groups = {g: [0, [], []] for g in set(picked.values())}
    with ThreadPoolExecutor(8) as ex:
        for rel, state in ex.map(one, sorted(picked)):
            g = groups[picked[rel]]
            if state == "ok":
                g[0] += 1
            else:
                g[1 if state == "missing" else 2].append(rel)
    return {g: tuple(v) for g, v in groups.items()}


def report(names, allow_missing=False, raw=RAW, sums=SUMS):
    """Print one line per dataset. True when every listed file is there and matches. With allow_missing (a subset was
    downloaded with --limit) missing files are only reported."""
    groups = check(names, raw, sums)
    ok, any_changed = True, False
    print("Checksums (the files the published table was computed from):")
    for ds in names:
        if ds not in groups:
            print(f"  {ds:16s} no checksums listed")
    for g in sorted(groups):
        n, missing, changed = groups[g]
        bad = bool(changed) or (bool(missing) and not allow_missing)
        ok = ok and not bad
        any_changed = any_changed or bool(changed)
        line = f"  {g:16s} {'OK  ' if not bad else 'FAIL'} {n} files match"
        if missing:
            line += f", {len(missing)} missing" + (" (subset download)" if allow_missing else f", e.g. {missing[0]}")
        if changed:
            line += f", {len(changed)} changed, e.g. {changed[0]}"
        print(line)
    if any_changed:
        print("Some files differ from the ones the published table used, so a source has changed since. The analysis "
              "still runs, but its counts can differ. `./run.sh fetch --no-verify` skips this check.")
    elif not ok:
        print("Some listed files are not downloaded, so the published table cannot be reproduced exactly. "
              "`./run.sh fetch` gets all seven datasets.")
    return ok
