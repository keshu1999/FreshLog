#!/bin/bash
# Step 4. Batch GPU job, running inside the vLLM container.
#   smoke.sh preflight   (preflight.sub, ~5-10 min) - NO 65 GB model copy. It downloads the 7 small model files
#                        (config and tokenizer), checks their sha256, and starts vLLM with --load-format dummy (random
#                        weights, but the real model shape and real GPU memory use). It checks that both server settings
#                        start and answer. This catches start-up problems cheaply.
#   smoke.sh             (smoke.sub, ~50-70 min) - the real model:
#     Phase A: vLLM with the authors' EXACT flags, including --reasoning-parser deepseek_r1. It measures what happens to
#              SWE-agent's real request with thinking off and on. Information only.
#     Phase B: the same flags WITHOUT the reasoning parser. It runs the full checks, and its critical ones decide pass/fail.
#     Why both: vLLM 0.8.5's deepseek_r1 parser puts a reply with no "</think>" wholly into reasoning_content, and tool
#     calls are parsed only from content. See the note above start_vllm in common/lib.sh.
# Every Python process gets common/pyfix on PYTHONPATH. It lets vLLM accept the GPU UUID that HTCondor puts in
# CUDA_VISIBLE_DEVICES (see common/pyfix/sitecustomize.py). CUDA_VISIBLE_DEVICES itself is never changed.
# Env knobs: VLLM_START_TIMEOUT (s, default 2400), SMOKE_ARGS (extra flags for Phase B's smoke_client.py),
#            VLLM_EXTRA_ARGS (extra vLLM flags), SKIP_PHASE_A=1
set -uo pipefail
MODE=${1:-full}
cd "$(dirname "$0")" || exit 1
. common/versions.env
. common/lib.sh
if [ "$MODE" = preflight ]; then
  P=preflight; REPORT=preflight_report.txt; LOG_A=vllm_preflight_A.log; LOG_B=vllm_preflight_B.log
  JSON_A=preflight_A.json; JSON_B=preflight_B.json
  export VLLM_EXTRA_ARGS="--load-format dummy ${VLLM_EXTRA_ARGS:-}"
else
  P=smoke; REPORT=smoke_report.txt; LOG_A=vllm_authors_flags.log; LOG_B=vllm.log
  JSON_A=smoke_authors_flags.json; JSON_B=smoke_report.json
fi
: > checkpoints.txt; touch "$REPORT" "$LOG_A" "$LOG_B" "$JSON_A" "$JSON_B"   # so HTCondor can always return them
export HOME="$PWD" XDG_CACHE_HOME="$PWD/.cache" HF_HOME="$PWD/.cache/hf" VLLM_CACHE_ROOT="$PWD/.cache/vllm"
export TRITON_CACHE_DIR="$PWD/.cache/triton" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
export PYTHONPATH="$PWD/common/pyfix${PYTHONPATH:+:$PYTHONPATH}"
GREP_LOG="KV cache|GPU blocks|Maximum concurrency|throughput|model weights took|Loading weights took|rope|max_model_len|generation config|sampling param|reasoning|pyfix|ERROR|Error"

phase() {   # phase LABEL DESCRIPTION REASONING(1|0) LOGFILE -> starts vLLM, waits; returns 1 if it never became ready
  local name=$1 desc=$2 reasoning=$3 logfile=$4
  ckpt "$name: starting vLLM ($desc, VLLM_REASONING=$reasoning)"
  PORT=$(free_port)
  VLLM_REASONING=$reasoning start_vllm "$MODEL_DIR" "$PORT" "$logfile"
  wait_vllm "$PORT" "${VLLM_START_TIMEOUT:-2400}" "$logfile" || { ckpt "$name: vLLM did NOT become ready"; return 1; }
  ckpt "$name: vLLM ready on port $PORT (GPU memory in use: $(gpu_mem_used_mib) MiB)"
}

fetch_small_files() {   # preflight only: the 7 non-weight files, straight from Hugging Face, sha256-checked
  mkdir -p "$MODEL_DIR"
  "$PY" - "$MODEL_MANIFEST" "$MODEL_DIR" "https://huggingface.co/$MODEL_REPO/resolve/$MODEL_REV" <<'PYEOF'
import hashlib, os, sys, time, urllib.request
manifest, dest, base = sys.argv[1:4]
bad = 0
for line in open(manifest):
    if line.startswith("#") or not line.strip():
        continue
    name, size, sha = line.rstrip("\n").split("\t")
    if name.startswith("model-") and name.endswith(".safetensors"):
        continue
    for attempt in range(5):
        try:
            data = urllib.request.urlopen(f"{base}/{name}", timeout=120).read()
            break
        except Exception as e:
            print(f"retry {name}: {e}"); time.sleep(10)
    else:
        print(f"FAIL {name}: could not download"); bad += 1; continue
    ok = len(data) == int(size) and (sha == "-" or hashlib.sha256(data).hexdigest() == sha)
    if ok:
        open(os.path.join(dest, name), "wb").write(data)
    print(f"{'OK  ' if ok else 'BAD '} {name} {len(data)} bytes")
    bad += not ok
sys.exit(1 if bad else 0)
PYEOF
}

main() {
  job_header "4-$P"
  ckpt "start ($MODE mode)"
  "$PY" -c "import vllm, torch; print('vllm', vllm.__version__, '| torch', torch.__version__, '| cuda', torch.version.cuda, '| gpus', torch.cuda.device_count())" 2>&1 | tail -1
  MODEL_DIR="$PWD/$MODEL_DIRNAME"
  if [ "$MODE" = preflight ]; then
    fetch_small_files || die "could not fetch or verify the small model files"
    ckpt "7 small model files downloaded and sha256-checked (weights: random, --load-format dummy)"
  else
    if [ -f "$MODEL_TAR_NAME" ]; then
      ckpt "unpacking $MODEL_TAR_NAME ($(file_size "$MODEL_TAR_NAME") bytes)"
      t0=$(date +%s)
      tar -xf "$MODEL_TAR_NAME" || die "could not unpack $MODEL_TAR_NAME"
      rm -f "$MODEL_TAR_NAME"
      ckpt "unpacked in $(( $(date +%s) - t0 )) s"
    fi
    place_model_files "$MODEL_MANIFEST" "$MODEL_DIR" || die "model files missing or wrong size (see lines above)"
    du -sh "$MODEL_DIR" 2>/dev/null
    ckpt "all $(grep -vc '^#' "$MODEL_MANIFEST") model files present with the right sizes"
  fi
  check_vllm_gpu || die "vLLM's GPU code does not accept the GPU HTCondor assigned (see lines above)"
  mem=$(gpu_mem_used_mib)
  [ -n "$mem" ] || die "cannot read this GPU's memory use: $(gpu_mem_reader_error) (needed to wait between Phase A and B)"
  ckpt "GPU check passed: vLLM sees the GPU HTCondor assigned (GPU memory in use: $mem MiB)"
  trap stop_vllm EXIT

  if [ "${SKIP_PHASE_A:-0}" != 1 ]; then
    if phase "Phase A" "the authors' exact flags" 1 "$LOG_A"; then
      if [ "$MODE" = preflight ]; then cmode=preflight; else cmode=authors; fi
      "$PY" smoke_client.py --mode "$cmode" --base-url "http://127.0.0.1:$PORT/v1" --model "$SERVED_MODEL_NAME" \
            --fixtures fixtures --out "$JSON_A" || log "Phase A: client reported a problem"
      ckpt "Phase A: requests done"
    else
      log "Phase A: vLLM with the authors' flags did not start (continuing with Phase B)"
    fi
    grep -E "$GREP_LOG" "$LOG_A" | grep -v "POST /v1" | tail -8
    stop_vllm
    ckpt "Phase A: vLLM stopped (GPU memory in use: $(gpu_mem_used_mib) MiB)"
  fi

  phase "Phase B" "authors' flags without the reasoning parser" 0 "$LOG_B" || die "vLLM did not start ($LOG_B has the details)"
  if [ "$MODE" = preflight ]; then
    "$PY" smoke_client.py --mode preflight --base-url "http://127.0.0.1:$PORT/v1" --model "$SERVED_MODEL_NAME" \
          --fixtures fixtures --out "$JSON_B"
  else
    # shellcheck disable=SC2086
    "$PY" smoke_client.py --mode full --base-url "http://127.0.0.1:$PORT/v1" --model "$SERVED_MODEL_NAME" \
          --fixtures fixtures --out "$JSON_B" ${SMOKE_ARGS:-}
  fi
  rc=$?
  ckpt "Phase B: checks done (exit $rc)"
  log "vLLM log lines about memory, throughput and defaults:"
  grep -E "$GREP_LOG" "$LOG_B" | grep -v "POST /v1" | tail -15
  stop_vllm
  ckpt "finished"
  return $rc
}

main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
