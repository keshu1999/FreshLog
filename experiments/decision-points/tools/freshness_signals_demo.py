#!/usr/bin/env python3
"""Why FreshLog decides "changed?" by content hash, not by modification time + size. Runs anywhere in a few seconds.

  python3 tools/freshness_signals_demo.py

Part 1 replays three things agents really do to a file and asks two detectors whether the agent's last view is stale:
  * stat  : (mtime_ns, size) differ from what they were when the agent read the file  (what `ls -l`, make, rsync's
            default quick check, and Apache/nginx-style ETags are built from)
  * hash  : sha256 of the bytes differs (FreshLog's engine: hashlib.sha256(data).hexdigest()[:16])
Part 2 measures what each costs per agent step, for a typical set of tracked files and for a whole repo.
Everything happens in a fresh temporary folder that is deleted at the end.
"""
import hashlib
import os
import shutil
import tempfile
import time


def stat_sig(p):
    st = os.stat(p)
    return (st.st_mtime_ns, st.st_size)


def hash_sig(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def verdict(before, after):
    return "CHANGED" if before != after else "same"


def scenario(title, truth, setup, act, d):
    p = os.path.join(d, "auth.py")
    setup(p)
    s0, h0 = stat_sig(p), hash_sig(p)          # the agent reads the file here
    time.sleep(0.02)                            # the next agent step comes later (in reality: seconds)
    act(p)
    s1, h1 = stat_sig(p), hash_sig(p)          # FreshLog checks at the next harness step
    print(f"  {title}")
    print(f"      truth: {truth:9}  stat says: {verdict(s0, s1):8} hash says: {verdict(h0, h1)}")


def part1(d):
    print("Part 1. Is the agent's last view of auth.py stale?\n")
    v1 = b"def check(user):\n    return user.age < 18\n"
    v2 = b"def check(user):\n    return user.age > 18\n"      # one character, same size

    def write(p, data):
        with open(p, "wb") as fh:
            fh.write(data)

    # (a) content changes, timestamp restored: what `cp -p`, `tar -x`, `rsync -a` and `unzip` do when they put back
    #     a saved copy (they keep the copy's stored timestamp). Same size, so (mtime, size) is identical.
    #     (git checkout/stash are different: they set mtime to "now", which is case (c) below.)
    def a_act(p):
        st = os.stat(p)
        write(p, v2)
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))   # the tool copies the old timestamp back
    scenario("(a) a script swaps in a same-size version and keeps the old timestamp", "CHANGED",
             lambda p: write(p, v1), a_act, d)

    # (b) no-op write: formatter with nothing to fix, `sed -i` with no match, `touch`, re-saving: new mtime, same bytes.
    scenario("(b) `sed -i` with no match / formatter / touch rewrites identical bytes", "same",
             lambda p: write(p, v1), lambda p: write(p, v1), d)

    # (c) revert: edit, then undo (git checkout / restore from .bak). The agent's ORIGINAL view is current again.
    #     The hash recognizes "this is version v1 again"; a timestamp can only say "touched".
    def c_setup(p):
        write(p, v1)
    def c_act(p):
        write(p, v2)
        time.sleep(0.01)
        write(p, v1)
    scenario("(c) edit, then revert (git checkout -- auth.py) before the next step", "same",
             c_setup, c_act, d)
    print("\n  (a) stat misses a real change    -> the agent acts on stale text (the failure FreshLog exists to catch)")
    print("  (b),(c) stat flags non-changes  -> false-stale labels, needless re-reads (the proposal's false-stale metric)")
    print("  The hash is also the version id: FreshLog stores one snapshot per hash and can say WHICH version the\n"
          "  agent saw (\"matches the version from step 1, replaced at steps 6, 7\"). A timestamp cannot.\n")


def make_files(d, n, size):
    os.makedirs(d, exist_ok=True)
    line = b"    x = compute(value, other_value)  # some typical python source line\n"
    body = (line * (size // len(line) + 1))[:size]
    paths = []
    for i in range(n):
        p = os.path.join(d, f"f{i:05d}.py")
        with open(p, "wb") as fh:
            fh.write(body)
        paths.append(p)
    return paths


def bench(paths, fn, reps=5):
    best = float("inf")
    for _ in range(reps):
        t = time.perf_counter()
        for p in paths:
            fn(p)
        best = min(best, time.perf_counter() - t)
    return best


def part2(d):
    print("Part 2. Cost per agent step (best of 5, warm file cache, this machine)\n")
    cases = [("tracked set: 30 files x 40 KB (what an agent has opened)", 30, 40_000),
             ("whole repo: 3,000 files x 15 KB (about 45 MB, django-sized)", 3000, 15_000)]
    for title, n, size in cases:
        paths = make_files(os.path.join(d, f"bench_{n}"), n, size)
        ts, th = bench(paths, stat_sig), bench(paths, hash_sig)
        print(f"  {title}")
        print(f"      stat: {1000 * ts:8.2f} ms     sha256: {1000 * th:8.2f} ms")
    print("\n  For comparison, one Qwen3-32B step on the H200 took 0.6-18 s in our smoke tests. FreshLog re-hashes only\n"
          "  TRACKED files, so the hash cost per step is well under 1% of a step. A stat pre-filter (hash only\n"
          "  when (mtime, size, inode) moved, as git does) can cut it further without giving up content truth.")


if __name__ == "__main__":
    d = tempfile.mkdtemp(prefix="freshness_demo_")
    try:
        part1(d)
        part2(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)
