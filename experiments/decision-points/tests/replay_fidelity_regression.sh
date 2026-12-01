#!/bin/bash
# Replay fidelity, the ORIGINAL FreshLog code vs PATCHED, on real cases. Runs in Docker; all data stays inside the container.
#   SELECTED_RAW=<folder with Q_MASK/ and Q_RAW/ trajectory files> bash tests/replay_fidelity_regression.sh
# Cases: the 7 local Qwen stale moments (60 selected trajectories) + every case in the code's cases.yaml / candidates.yaml
# from ct_masking (downloaded inside the container with fstale fetch, 305 MB). Exit 1 if the patched code is worse on any
# case's target file, or fails to rebuild a target file the original rebuilt.
set -u
LT=$(cd "$(dirname "$0")" && pwd); MT=$(cd "$LT/.." && pwd)
SEL=${SELECTED_RAW:?set SELECTED_RAW to a folder with Q_MASK/ and Q_RAW/ (recorded Qwen3-32B trajectories)}
docker run --rm -v "$MT/pipeline/05_poc:/poc:ro" -v "$SEL/Q_MASK:/qm:ro" -v "$SEL/Q_RAW:/qr:ro" python:3.11-slim bash -c '
set -e
apt-get update -qq >/dev/null && apt-get install -y -qq git >/dev/null 2>&1; pip install -q pyyaml==6.0.3 2>/dev/null
mkdir -p /w/orig /w/fm && tar -xf /poc/freshlog-measurement-33dd8b3.tar -C /w/orig && tar -xf /poc/freshlog-measurement-33dd8b3.tar -C /w/fm
cd /w/fm && for p in /poc/patches/*.patch; do git apply "$p"; done
mkdir -p data/raw/ct_qwen_masking data/raw/ct_qwen_raw && cp /qm/*.traj data/raw/ct_qwen_masking/ && cp /qr/*.traj data/raw/ct_qwen_raw/
python3 -m fstale fetch ct_masking >/dev/null 2>&1
ln -s /w/fm/data /w/orig/data
python3 -m fstale full --shard 1/1 --datasets ct_qwen_masking,ct_qwen_raw >/dev/null 2>&1
python3 /poc/poc_screen.py --datasets ct_qwen_masking,ct_qwen_raw --per-type 0 --max-tokens 60000 --out /w/q.yaml >/dev/null
python3 - <<EOF
import yaml
shipped = [c for f in ("poc/cases.yaml", "poc/candidates.yaml") for c in yaml.safe_load(open(f)) if c["dataset"] == "ct_masking"]
seen, out = set(), []
for c in shipped + yaml.safe_load(open("/w/q.yaml")):
    k = (c["dataset"], c["instance"], c["t"], c["file"])
    if k not in seen: seen.add(k); out.append(c)
yaml.safe_dump(out, open("/w/cases.yaml", "w"), sort_keys=False, width=200)
print(len(out), "cases")
EOF
for cid in $(python3 -c "import yaml; print(\" \".join(c[\"id\"] for c in yaml.safe_load(open(\"/w/cases.yaml\"))))"); do
  for v in orig fm; do
    cd /w/$v
    r=$(POC_CASES=/w/cases.yaml timeout 900 python3 -m poc.replay --check --case "$cid" 2>&1 | grep "views matched" | sed "s/ *views matched: //; s/   target file views matched: / | target /")
    echo "$cid $v ${r:-ERROR}"
    rm -rf /w/fm/data/poc_worktrees/$cid; for d in /w/fm/data/repos/*/; do git -C $d worktree prune 2>/dev/null || true; done
  done
done' > "${OUT:-/tmp/replay_fidelity_raw.txt}" 2>&1
python3 "$LT/replay_fidelity_summary.py" "${OUT:-/tmp/replay_fidelity_raw.txt}"
