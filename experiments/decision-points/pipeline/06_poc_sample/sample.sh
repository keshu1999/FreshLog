#!/bin/bash
# Step 6. GPU job (sample.sub; one job per shard), inside the vLLM container. It runs the POC on Qwen3-32B:
#   vLLM with the settings that passed Step 4's Phase B (the authors' flags, no reasoning parser, thinking off),
#   then poc_sample.py asks for the next action at every valid stale moment in this shard:
#   10 conditions (A0-A4, B0-B2 + controls B3, B4) x POC_N samples (default 50), each with its own seed.
#   sample.sh SHARD NSHARDS
# Returns poc_raw_<SHARD>.tgz (every sampled action), poc_sample_report_<SHARD>.txt, vllm_poc_<SHARD>.log, checkpoints.
set -uo pipefail
export COPYFILE_DISABLE=1   # a Mac tar (local tests) must not add ._ metadata files to archives
SHARD=${1:-1}; NSHARDS=${2:-1}
cd "$(dirname "$0")" || exit 1
. common/versions.env
. common/lib.sh
REPORT="poc_sample_report_$SHARD.txt"; VLOG="vllm_poc_$SHARD.log"; RAW="poc_raw_$SHARD.tgz"
: > checkpoints.txt; touch "$REPORT" "$VLOG"
export HOME="$PWD" XDG_CACHE_HOME="$PWD/.cache" HF_HOME="$PWD/.cache/hf" VLLM_CACHE_ROOT="$PWD/.cache/vllm"
export TRITON_CACHE_DIR="$PWD/.cache/triton" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
export PYTHONPATH="$PWD/common/pyfix${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1

main() {
  job_header "6-poc-sample-$SHARD"
  ckpt "start: shard $SHARD of $NSHARDS, n=${POC_N:-50}, think ${POC_THINK:-off}"
  MODEL_DIR="$PWD/$MODEL_DIRNAME"
  if [ -f "$MODEL_TAR_NAME" ]; then
    tar -xf "$MODEL_TAR_NAME" || die "could not unpack $MODEL_TAR_NAME"; rm -f "$MODEL_TAR_NAME"
  fi
  place_model_files "$MODEL_MANIFEST" "$MODEL_DIR" || die "model files missing or wrong size"
  ckpt "model unpacked and all files present"
  mkdir -p fm poc_in && tar -xf "$PARTNER_TAR" -C fm && tar -xzf poc_inputs.tgz -C poc_in || die "could not unpack the POC inputs"
  [ -f poc_in/poc/build_status.jsonl ] || die "poc_inputs.tgz has no build_status.jsonl"
  ckpt "POC inputs: $(grep -c '"ok": true' poc_in/poc/build_status.jsonl) built cases, $(grep -c '"valid_stale": true' poc_in/poc/build_status.jsonl) valid stale moments"
  check_vllm_gpu || die "vLLM's GPU code does not accept the GPU HTCondor assigned"
  mem=$(gpu_mem_used_mib); [ -n "$mem" ] || die "cannot read GPU memory: $(gpu_mem_reader_error)"
  ckpt "GPU check passed (GPU memory in use: $mem MiB)"
  trap stop_vllm EXIT
  PORT=$(free_port)
  VLLM_REASONING=0 start_vllm "$MODEL_DIR" "$PORT" "$VLOG"
  wait_vllm "$PORT" "${VLLM_START_TIMEOUT:-2400}" "$VLOG" || die "vLLM did not start ($VLOG has the details)"
  ckpt "vLLM ready (Phase B settings; GPU memory in use: $(gpu_mem_used_mib) MiB)"
  (cd fm && "$PY" ../poc_sample.py --base-url "http://127.0.0.1:$PORT/v1" --model "$SERVED_MODEL_NAME" \
        --poc-dir ../poc_in/poc --out ../raw --n "${POC_N:-50}" --shard "$SHARD/$NSHARDS" --think "${POC_THINK:-off}" \
        --workers "${POC_WORKERS:-32}" --only-valid ${POC_ARGS:-}) || die "the sampler failed"
  ckpt "sampling done: $(cat raw/*.jsonl 2>/dev/null | grep -vc '"error"') samples, $(cat raw/*.errors.jsonl 2>/dev/null | wc -l | tr -d ' ') errors"
  grep -E "Avg prompt throughput|KV cache|Prefix cache" "$VLOG" | tail -3
  stop_vllm
  tar -czf "$RAW" raw || die "packing failed"
  ckpt "$RAW: $(file_size "$RAW") bytes"
  ckpt "finished"
}

main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
