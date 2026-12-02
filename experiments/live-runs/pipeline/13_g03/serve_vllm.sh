#!/bin/bash
# Runs INSIDE the vLLM container, started in the background by the job script:
#   serve_vllm.sh MODEL_DIR PORT LOGFILE
# Checks that vLLM accepts the GPU HTCondor assigned, then serves Qwen3-32B with the v1 run's Phase B settings
# (the authors' flags, no reasoning parser: common/lib.sh start_vllm with VLLM_REASONING=0) and stays in the
# foreground until vLLM exits, so the job can stop it.
set -u
cd "$(dirname "$0")" || exit 1
. common/versions.env
. common/lib.sh
export HOME="$PWD/.vhome" XDG_CACHE_HOME="$PWD/.cache" HF_HOME="$PWD/.cache/hf" VLLM_CACHE_ROOT="$PWD/.cache/vllm"
export TRITON_CACHE_DIR="$PWD/.cache/triton" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
export PYTHONPATH="$PWD/common/pyfix${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
mkdir -p "$HOME"
check_vllm_gpu > vllm_gpu_check.txt 2>&1 || { echo "vLLM's GPU code does not accept the GPU HTCondor assigned" >> vllm_gpu_check.txt; exit 3; }
VLLM_REASONING=0 start_vllm "$1" "$2" "$3"
wait "$VLLM_PID"
