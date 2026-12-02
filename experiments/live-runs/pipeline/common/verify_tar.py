#!/usr/bin/env python3
"""Check a model tar against the manifest in ONE pass, without unpacking it (standard library only).

  python3 verify_tar.py MODEL.tar MANIFEST.tsv TOPDIR [--only a,b]

Every manifest file must be in the tar as TOPDIR/<name> with the manifest size. Where the manifest has a sha256
(all 17 weight shards and tokenizer.json), the hash must match too. Prints one line per file and a final verdict.
Exit code: 0 = all good, 1 = something missing or wrong.
"""
import hashlib
import sys
import tarfile
import time


def main():
    args = sys.argv[1:]
    only = None
    if "--only" in args:
        i = args.index("--only")
        only = set(args[i + 1].split(","))
        del args[i:i + 2]
    tar_path, manifest, top = args
    want = {}
    for line in open(manifest):
        if not line.strip() or line.startswith("#"):
            continue
        name, size, sha = line.rstrip("\n").split("\t")
        if only is None or name in only:
            want[f"{top}/{name}"] = (int(size), sha)
    seen, bad, t0 = set(), 0, time.time()
    with tarfile.open(tar_path, "r|") as tf:          # "r|" = stream: one sequential read of the whole tar
        for m in tf:
            if m.name not in want:
                continue
            size, sha = want[m.name]
            h = hashlib.sha256()
            f = tf.extractfile(m)
            n = 0
            while True:
                b = f.read(16 << 20)
                if not b:
                    break
                n += len(b)
                if sha != "-":
                    h.update(b)
            ok = n == size and (sha == "-" or h.hexdigest() == sha)
            bad += not ok
            seen.add(m.name)
            print(f"{'OK  ' if ok else 'BAD '} {m.name}  {n} bytes" + ("" if sha == "-" else f"  sha256 {'match' if h.hexdigest() == sha else 'MISMATCH ' + h.hexdigest()}"),
                  flush=True)
    missing = sorted(set(want) - seen)
    for name in missing:
        print(f"MISSING {name}")
    print(f"verified {len(seen) - bad}/{len(want)} files in {time.time() - t0:.0f} s; "
          + ("ALL FILES OK" if not bad and not missing else f"{bad} bad, {len(missing)} missing"))
    sys.exit(0 if not bad and not missing else 1)


if __name__ == "__main__":
    main()
