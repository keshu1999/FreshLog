"""CLI.  ./run.sh <command> ...

  fetch [DATASET ...] [--limit N]     download public trajectories and check them (default: all seven datasets)
  verify [DATASET ...]                check downloaded data against the published table's checksums
  selftest                            Gate 1: synthetic trajectories with known answers
  pilot [--n 10] [--datasets a,b]     Gate 2: coverage + readable timelines -> out/pilot/report.html
  full --shard K/N [--datasets a,b]   analyze this laptop's shard -> out/shard_K_of_N/*.jsonl (resumable)
  merge                               combine all out/shard_* -> out/merged/headline.md
  examples [--pick ds/traj/step ...]  render worked examples -> out/examples/examples.{md,html}
  labels [--score]                    manual-validation sheet -> out/labels/label_sheet.csv (2 annotators)
  list                                show datasets and how many trajectories are downloaded
"""
import argparse
import os
import random
import sys

from .datasets import DATASETS
from .run import OUT, list_trajs, run

CORE = ["ct_raw", "ct_masking", "ct_summary", "ct_qwen_raw", "ct_qwen_masking", "oh_claude4", "sa_claude4"]


def _concat_shards(dest):
    """Examples/labels can draw from any shard: concatenate every shard's jsonl into dest/."""
    import glob
    os.makedirs(dest, exist_ok=True)
    for name in ("stale.jsonl", "summary.jsonl"):
        with open(os.path.join(dest, name), "w") as fh:
            for d in sorted(glob.glob(os.path.join(OUT, "shard_*"))):
                p = os.path.join(d, name)
                if os.path.exists(p):
                    fh.write(open(p).read())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run.sh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["fetch", "verify", "selftest", "pilot", "full", "merge", "examples", "labels",
                                        "list"])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--datasets", default=None, help="comma-separated (default: everything downloaded)")
    ap.add_argument("--shard", default="1/1")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--pick", nargs="*", default=None)
    ap.add_argument("--per-cat", type=int, default=1)
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--no-verify", action="store_true", help="fetch without the checksum check")
    a = ap.parse_args(argv)
    have = [d for d in DATASETS if list_trajs(d)]
    sel = a.datasets.split(",") if a.datasets else have

    if a.command == "list":
        for d, cfg in DATASETS.items():
            print(f"  {d:16s} {len(list_trajs(d)):4d} downloaded   {cfg['desc']}")
        return 0
    if a.command == "fetch":
        from .fetch import fetch
        fetch(a.names or CORE, a.limit, verify=not a.no_verify)
        return 0
    if a.command == "verify":
        from .checksums import report
        names = a.names or have
        if not names:
            print("Nothing downloaded yet: ./run.sh fetch")
            return 1
        return 0 if report(names) else 1
    if a.command == "selftest":
        from .selftest import main as st
        return 1 if st() else 0
    if a.command == "pilot":
        from .report import write
        rng = random.Random(0)
        results = []
        per = max(1, a.n // max(1, len(sel)))
        for ds in sel:
            ids = [t for t, _ in list_trajs(ds)]
            # half the sample has flagged events (to check precision), half is random (to check misses)
            scan = run([ds], os.path.join(OUT, "pilot", "_scan"), keep_events=True, quiet=True)
            flagged = [tid for _, tid, r in scan if r["stale"]]
            pick = rng.sample(flagged, min(len(flagged), (per + 1) // 2))
            rest = [t for t in ids if t not in pick]
            pick += rng.sample(rest, min(len(rest), per - len(pick)))
            results += [(d, tid, r) for d, tid, r in scan if tid in pick]
        cov = write(results, os.path.join(OUT, "pilot", "report.html"))
        for c in cov:
            print(f"  {c['ds']:16s} classified {c['classified']:.1f}%  parse errors {len(c['parse_errors'])}  "
                  f"zero-count fields: {[k for k, v in c['fields'].items() if v == 0] or 'none'}")
        print(f"\nOpen {os.path.join(OUT, 'pilot', 'report.html')} and read every timeline.")
        return 0
    if a.command == "full":
        k, n = map(int, a.shard.split("/"))
        out = os.path.join(OUT, f"shard_{k}_of_{n}")
        run(sel, out, shard=(k, n), limit=a.limit)
        print(f"\nDone. Results in {out}/  (upload this folder to the shared drive)")
        return 0
    if a.command == "merge":
        from .merge import headline
        headline()
        print(f"\nWrote {os.path.join(OUT, 'merged', 'headline.md')}")
        return 0
    if a.command == "labels":
        from .labels import make, score
        sheet = os.path.join(OUT, "labels", "label_sheet.csv")
        if a.score:
            score(sheet)
            return 0
        if os.path.exists(sheet):
            print(f"{sheet} already exists (not overwriting labels). Delete it to regenerate.")
            return 1
        src = os.path.join(OUT, "examples", "_stale")
        _concat_shards(src)
        path, n = make(src)
        print(f"Wrote {path} ({n} rows). Two people fill label_A / label_B independently, then: ./run.sh labels --score")
        return 0
    if a.command == "examples":
        from .examples import render
        import glob
        src = sorted(glob.glob(os.path.join(OUT, "shard_*")))
        if not src:
            print("run `./run.sh full` first", file=sys.stderr)
            return 1
        merged = os.path.join(OUT, "examples", "_stale")
        _concat_shards(merged)
        cards = render(merged, a.pick, a.per_cat)
        for c in cards:
            print(f"  {c['category']:26s} {c['dataset']}/{c['traj_id']} step {c['step']}")
        print(f"\nWrote {os.path.join(OUT, 'examples', 'examples.html')} and examples.md")
        return 0


if __name__ == "__main__":
    sys.exit(main())
