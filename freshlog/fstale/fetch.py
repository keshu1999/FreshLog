"""Download public trajectories into data/raw/<dataset>/ (no credentials needed)."""
import os
import tarfile
import urllib.request

from .datasets import CT_EVAL, DATASETS, S3_BUCKET
from .run import RAW

KEEP = (".traj", ".config.yaml", ".json")


def _download(url, dest):
    tmp = dest + ".part"
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as fh:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
            got += len(chunk)
            if total:
                print(f"\r  {got / 1e6:,.0f} / {total / 1e6:,.0f} MB", end="", flush=True)
    print()
    os.replace(tmp, dest)


def fetch_hf(ds, cfg):
    out = os.path.join(RAW, ds)
    tgz = out + ".tar.gz"
    if not os.path.exists(tgz):
        print(f"[{ds}] downloading {cfg['url'].rsplit('/', 1)[-1]}")
        _download(cfg["url"], tgz)
    os.makedirs(out, exist_ok=True)
    with tarfile.open(tgz) as tf:
        members = [m for m in tf.getmembers() if m.isfile() and m.name.endswith(KEEP)]
        print(f"[{ds}] extracting {len(members)} files")
        tf.extractall(out, members=members, filter="data")
    if cfg.get("eval"):
        ev = os.path.join(RAW, "ct_eval.tar")
        if not os.path.exists(ev):
            _download(CT_EVAL, ev)
        with tarfile.open(ev) as tf:
            data = tf.extractfile(cfg["eval"]).read()
        with open(os.path.join(out, "results.json"), "wb") as fh:
            fh.write(data)


def fetch_s3(ds, cfg, limit=None):
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config
    s3 = boto3.client("s3", config=Config(signature_version=UNSIGNED))
    out = os.path.join(RAW, ds)
    os.makedirs(out, exist_ok=True)
    keys = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=S3_BUCKET, Prefix=cfg["prefix"]):
        keys += [o["Key"] for o in page.get("Contents", []) if o["Key"].endswith(cfg["suffixes"])]
    # one instance = all files sharing an instance id; keep a deterministic subset if limited
    inst = sorted({k[len(cfg["prefix"]):].split("/")[0].split(".")[0] for k in keys})
    if limit:
        inst = inst[:: max(1, len(inst) // limit)][:limit]
    want = set(inst)
    keys = [k for k in keys if k[len(cfg["prefix"]):].split("/")[0].split(".")[0] in want]
    print(f"[{ds}] {len(want)} instances, {len(keys)} files")
    for i, k in enumerate(keys):
        dest = os.path.join(out, k[len(cfg["prefix"]):])
        if os.path.exists(dest):
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        s3.download_file(S3_BUCKET, k, dest)
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{len(keys)}")
    if cfg.get("results"):
        try:
            _download(cfg["results"], os.path.join(out, "results.json"))
        except Exception as e:
            print(f"  (could not fetch results.json: {e})")


def fetch(names, limit=None, verify=True):
    for ds in names:
        cfg = DATASETS[ds]
        if cfg["source"] == "hf":
            fetch_hf(ds, cfg)
        else:
            fetch_s3(ds, cfg, limit or cfg.get("limit"))
    if verify:   # against the files the published table was computed from (checksums.py)
        from .checksums import report
        if not report(names, allow_missing=bool(limit)):
            raise SystemExit(1)
