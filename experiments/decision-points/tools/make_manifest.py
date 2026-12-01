#!/usr/bin/env python3
"""Write a download manifest (file, size, sha256) for a pinned Hugging Face model revision.

Runs on your own computer (needs internet). The CHTC download script checks every file against this list.
  python3 make_manifest.py Qwen/Qwen3-32B 9216db5781bf21249d130ec9da846c4624c16137 ../chtc/02_assets/qwen3_32b_manifest.tsv
sha256 is "-" for small non-LFS files (Hugging Face only publishes git sha1 for those); size is still checked.
"""
import json
import sys
import urllib.request

repo, rev, out = sys.argv[1], sys.argv[2], sys.argv[3]
url = f"https://huggingface.co/api/models/{repo}/revision/{rev}?blobs=true"
with urllib.request.urlopen(url, timeout=60) as r:
    info = json.load(r)
if info.get("sha") != rev:
    sys.exit(f"revision mismatch: asked {rev}, got {info.get('sha')}")
rows = []
for s in sorted(info["siblings"], key=lambda x: x["rfilename"]):
    name = s["rfilename"]
    if name in (".gitattributes", "README.md", "LICENSE"):
        continue                                  # not needed to serve the model
    lfs = s.get("lfs") or {}
    size = lfs.get("size", s.get("size"))
    if size is None:
        sys.exit(f"no size for {name}")
    rows.append((name, int(size), lfs.get("sha256", "-")))
with open(out, "w") as fh:
    fh.write(f"# repo={repo} revision={rev} files={len(rows)} bytes={sum(r[1] for r in rows)}\n")
    for name, size, sha in rows:
        fh.write(f"{name}\t{size}\t{sha}\n")
print(f"wrote {out}: {len(rows)} files, {sum(r[1] for r in rows) / 1e9:.1f} GB, "
      f"{sum(1 for r in rows if r[2] != '-')} with sha256")
