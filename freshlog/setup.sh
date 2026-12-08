#!/usr/bin/env bash
# One-time setup for the FreshLog measurement study.
#   ./setup.sh            env + self-test + download the core datasets (~3 GB download, ~20 GB on disk)
#   ./setup.sh --no-data  env + self-test only
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

say "1/4  Python environment"
if command -v uv >/dev/null 2>&1; then
  uv venv -q -p 3.11 .venv
  uv pip install -q --python .venv/bin/python -r requirements.txt
else
  PY=""
  for c in python3.13 python3.12 python3.11; do command -v "$c" >/dev/null 2>&1 && PY="$c" && break; done
  if [ -z "$PY" ]; then
    echo "Need Python >= 3.11 (or uv: curl -LsSf https://astral.sh/uv/install.sh | sh)"; exit 1
  fi
  "$PY" -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
.venv/bin/python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')" >/dev/null  # cache tokenizer

say "2/4  Self-test (Gate 1): synthetic trajectories with known answers"
.venv/bin/python -m fstale selftest

if [ "${1:-}" = "--no-data" ]; then
  say "Done (no data downloaded). Next: ./run.sh fetch"
  exit 0
fi

say "3/4  Disk check"
free_gb=$(df -Pk . | awk 'NR==2 {print int($4/1024/1024)}')
echo "free: ${free_gb} GB"
if [ "$free_gb" -lt 25 ]; then
  echo "Need ~25 GB free for all datasets. Fetch a subset instead, e.g.: ./run.sh fetch ct_masking ct_qwen_raw"
  exit 1
fi

say "4/4  Download public trajectories (no accounts or credentials needed) and check them against the published checksums"
.venv/bin/python -m fstale fetch
.venv/bin/python -m fstale list

say "Setup complete. Next:  ./run.sh full --shard K/N   (K = your number, N = number of laptops)"
