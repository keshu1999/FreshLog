# Shared bash helpers for CHTC jobs. Source it:  . common/lib.sh
# Written for bash 3.2+ (macOS local tests) and bash 5 (CHTC). No GNU-only flags without a fallback.

log() { printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
die() { log "ERROR: $*"; exit 1; }

# ---------------------------------------------------------------- logging for debugging on CHTC
# ckpt prints "== CHECKPOINT <step>.<n> <text>" to the screen (so condor_tail shows it while the job runs) and
# appends it to checkpoints.txt in the job folder (returned with the job's outputs). grep CHECKPOINT shows progress.
CKPT_N=0
CKPT_FILE=${CKPT_FILE:-$PWD/checkpoints.txt}   # fixed now: later cd's (build.sh does several) must not move it
ckpt() {
  CKPT_N=$((CKPT_N + 1))
  local line
  line="[$(date '+%Y-%m-%d %H:%M:%S')] == CHECKPOINT ${CKPT_STEP:-?}.$CKPT_N $*"
  echo "$line"
  echo "$line" >> "$CKPT_FILE" 2>/dev/null || true
}

job_header() {   # job_header STEPNAME: who/where/what ran, printed once at the start of every job
  CKPT_STEP=$1
  local here ad="${_CONDOR_JOB_AD:-}" mad="${_CONDOR_MACHINE_AD:-}"
  here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
  echo "################ job header: $1 ################"
  echo "code version:   $(cat "$here/VERSION" 2>/dev/null || echo 'unknown (common/VERSION missing)')"
  echo "date:           $(date '+%Y-%m-%d %H:%M:%S %Z')"
  echo "host:           $(hostname 2>/dev/null)   user: $(id -un 2>/dev/null)   folder: $PWD"
  if [ -n "$ad" ] && [ -f "$ad" ]; then
    echo "htcondor job:   $(grep -E '^(ClusterId|ProcId|RequestCpus|RequestMemory|RequestDisk|RequestGPUs|JobStatus) ' "$ad" | tr -s ' ' | tr '\n' ' ')"
  else
    echo "htcondor job:   (no job ad: not running under HTCondor, or an interactive shell)"
  fi
  if [ -n "$mad" ] && [ -f "$mad" ]; then
    echo "machine:        $(grep -E '^(Machine|GPUs_DeviceName|CUDADriverVersion|OpSysAndVer|HasCHTCStaging) ' "$mad" | tr -s ' ' | tr '\n' ' ')"
  fi
  echo "cpus visible:   $(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null)"
  echo "disk free here: $(df -h . 2>/dev/null | tail -1 | awk '{print $4 " of " $2}')"
  if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
    echo "gpu:            $(nvidia-smi -L 2>/dev/null | head -2 | tr '\n' ' ')"
  elif [ -n "${CUDA_VISIBLE_DEVICES:-}" ] && [ "$CUDA_VISIBLE_DEVICES" != 10000 ]; then
    echo "gpu:            assigned by HTCondor, CUDA_VISIBLE_DEVICES is $CUDA_VISIBLE_DEVICES (nvidia-smi not usable here)"
  else
    # in jobs that asked for no GPU, HTCondor sets CUDA_VISIBLE_DEVICES to 10000 (it hides the machine's GPUs)
    echo "gpu:            none (normal on build and CPU machines${CUDA_VISIBLE_DEVICES:+; CUDA_VISIBLE_DEVICES is $CUDA_VISIBLE_DEVICES, which hides the GPUs})"
  fi
  # A .sif sets APPTAINER_CONTAINER; a docker:// image run by HTCondor may not, but apptainer always adds /.singularity.d
  local ctr=${APPTAINER_CONTAINER:-${SINGULARITY_CONTAINER:-}}
  [ -z "$ctr" ] && [ -d /.singularity.d ] && ctr="yes (apptainer; image path not exported)"
  [ -z "$ctr" ] && [ -f /.dockerenv ] && ctr="yes (docker)"
  echo "inside a container: ${ctr:-no}"
  echo "##########################################################"
}

LIB_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)   # common/, wherever the job put it

# python interpreter (vLLM image has python3; macOS has python3)
PY=$(command -v python3 || command -v python || true)

file_size() {   # bytes of a file (GNU stat, then BSD stat)
  stat -c %s "$1" 2>/dev/null || stat -f %z "$1" 2>/dev/null || echo -1
}

sha256_of() {   # sha256 hex of a file
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

free_port() {   # an unused local TCP port
  "$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()'
}

http_code() {   # http_code URL [timeout_s] -> prints status code (000 on failure); works without curl
  "$PY" - "$1" "${2:-10}" <<'PYEOF'
import sys, urllib.request, urllib.error
try:
    with urllib.request.urlopen(sys.argv[1], timeout=float(sys.argv[2])) as r:
        print(r.status)
except urllib.error.HTTPError as e:
    print(e.code)
except Exception:
    print("000")
PYEOF
}

# ---------------------------------------------------------------- vLLM
# The authors' server command (the-complexity-trap/scripts/start_vllm_server.sh), with two changes:
#   tensor parallel 1 (one H200 instead of two GPUs) and a free local port instead of a random public one.
# VLLM_REASONING=0 drops "--enable-reasoning --reasoning-parser deepseek_r1". Why it exists: in vLLM 0.8.5 (read in
#   vllm/reasoning/deepseek_r1_reasoning_parser.py), a reply with no "</think>" goes ENTIRELY into reasoning_content
#   and tool calls are parsed only from content. With thinking off, Qwen3's template puts "<think></think>" in the
#   PROMPT, so the reply has no "</think>" and tool calls come back empty. Step 4 measures both settings.
# Extra flags can be appended with VLLM_EXTRA_ARGS="--foo bar" (word-split on spaces).
start_vllm() {  # start_vllm MODEL_DIR PORT LOGFILE  -> sets VLLM_PID
  local model_dir=$1 port=$2 logfile=$3
  local rope='{"factor": 4.0, "original_max_position_embeddings": 32768, "rope_type": "yarn"}'
  if command -v vllm >/dev/null 2>&1; then
    set -- vllm serve "$model_dir"
  else
    set -- "$PY" -m vllm.entrypoints.openai.api_server --model "$model_dir"
  fi
  # shellcheck disable=SC2086
  set -- "$@" \
    --served-model-name "$SERVED_MODEL_NAME" \
    --host 127.0.0.1 --port "$port" \
    --tensor-parallel-size "${VLLM_TP:-1}" \
    --enforce-eager \
    --gpu-memory-utilization "${VLLM_GPU_UTIL:-0.95}" \
    --enable-auto-tool-choice --tool-call-parser hermes \
    --enable-prefix-caching \
    --max-num-seqs "${VLLM_MAX_NUM_SEQS:-23}" \
    --max-model-len "$MAX_MODEL_LEN" \
    --seed 41 \
    --disable-log-requests
  if [ "${VLLM_REASONING:-1}" = 1 ]; then set -- "$@" --enable-reasoning --reasoning-parser deepseek_r1; fi
  set -- "$@" --rope-scaling "$rope" ${VLLM_EXTRA_ARGS:-}
  log "starting vLLM: $*"
  echo "COMMAND: $*" > "$logfile"
  "$@" >> "$logfile" 2>&1 &
  VLLM_PID=$!
  export VLLM_PID
}

wait_vllm() {   # wait_vllm PORT TIMEOUT_S LOGFILE -> 0 when /v1/models answers 200
  local port=$1 timeout=$2 logfile=$3 start now code
  start=$(date +%s)
  while :; do
    if ! kill -0 "$VLLM_PID" 2>/dev/null; then
      log "vLLM process exited before it was ready. Last 60 log lines:"
      tail -n 60 "$logfile"
      return 1
    fi
    code=$(http_code "http://127.0.0.1:$port/v1/models" 5)
    if [ "$code" = "200" ]; then
      now=$(date +%s); log "vLLM ready after $((now - start)) s"
      return 0
    fi
    now=$(date +%s)
    if [ $((now - start)) -ge "$timeout" ]; then
      log "vLLM not ready after $timeout s. Last 60 log lines:"
      tail -n 60 "$logfile"
      return 1
    fi
    sleep 10
  done
}

gpu_mem_used_mib() {   # MiB used on THIS job's GPU; empty if unknown. nvidia-smi is NOT inside the vLLM container,
                       # so fall back to NVML (vLLM's own copy; see common/nvml_util.py). Reads CUDA_VISIBLE_DEVICES only.
  if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
    nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
    return 0
  fi
  "$PY" "$LIB_DIR/nvml_util.py" mem 2>/dev/null || true
}

gpu_mem_reader_error() {   # why gpu_mem_used_mib printed nothing (last line of the reader's error), for the logs
  "$PY" "$LIB_DIR/nvml_util.py" mem 2>&1 >/dev/null | tail -1
}

check_vllm_gpu() {   # before starting vLLM: does vLLM's own GPU code accept the GPU HTCondor assigned? (2 s check)
  "$PY" - <<'PYEOF'
import os
import sys
cvd = os.environ.get("CUDA_VISIBLE_DEVICES")
print("CUDA_VISIBLE_DEVICES (set by HTCondor, not changed by us):", cvd)
from vllm.platforms import current_platform as p
print("vLLM platform:", type(p).__name__)
name, cap = p.get_device_name(0), p.get_device_capability(0)
uuid = p.get_device_uuid(0) if hasattr(p, "get_device_uuid") else None
uuid = uuid.decode() if isinstance(uuid, bytes) else uuid
print("vLLM sees GPU 0 as:", name, "| capability", cap, "| uuid", uuid)
try:
    import torch
    print("torch sees:", torch.cuda.device_count(), "GPU(s):", torch.cuda.get_device_name(0))
except ImportError:
    print("torch: not importable here")
first = (cvd or "").split(",")[0].strip()
same = (not first) or first.isdigit() or (uuid is not None and (uuid == first or uuid.startswith(first)))
print("vLLM's GPU is the one HTCondor assigned:", "yes" if same else "NO")
sys.exit(0 if same else 3)
PYEOF
}

descendants() {   # descendants PID -> all child/grandchild PIDs (vLLM's engine runs in child processes)
  local kids k
  if command -v pgrep >/dev/null 2>&1; then
    kids=$(pgrep -P "$1" 2>/dev/null) || return 0
    for k in $kids; do echo "$k"; descendants "$k"; done
  else   # minimal images may lack procps; vLLM itself depends on psutil
    "$PY" -c "import psutil, sys; [print(c.pid) for c in psutil.Process(int(sys.argv[1])).children(recursive=True)]" "$1" 2>/dev/null || true
  fi
}

stop_vllm() {   # stop the server AND its child processes, then wait until the GPU memory is free again
  if [ -n "${VLLM_PID:-}" ] && kill -0 "$VLLM_PID" 2>/dev/null; then
    local kids i=0 used
    kids=$(descendants "$VLLM_PID")
    log "stopping vLLM (pid $VLLM_PID, children: $(echo $kids))"
    kill "$VLLM_PID" 2>/dev/null
    while kill -0 "$VLLM_PID" 2>/dev/null && [ $i -lt 60 ]; do sleep 1; i=$((i + 1)); done
    # shellcheck disable=SC2086
    kill -9 "$VLLM_PID" $kids 2>/dev/null || true
    wait "$VLLM_PID" 2>/dev/null || true
    used=$(gpu_mem_used_mib)
    if [ -n "$used" ]; then
      i=0
      while [ "$used" -ge 2000 ] && [ $i -lt 120 ]; do sleep 2; i=$((i + 2)); used=$(gpu_mem_used_mib); used=${used:-0}; done
      log "GPU memory in use after stop: $used MiB (waited $i s)"
    else
      log "GPU memory after stop: UNKNOWN, so the job did not wait for it. Reader said: $(gpu_mem_reader_error)"
    fi
  fi
  VLLM_PID=""
}
# ---------------------------------------------------------------- model files
# The model travels as ONE tar (CHTC: "as few files as possible"). pack_dir writes DIR as TARFILE (top folder =
# basename of DIR), via a .part name so a half-written tar is never transferred. With GNU tar it deletes each file
# once it is in the tar, so the job needs ~1x the model size of disk, not 2x.
pack_dir() {   # pack_dir DIR TARFILE
  local dir=$1 out=$2 rmflag=""
  tar --help 2>&1 | grep -q -- '--remove-files' && rmflag="--remove-files"
  # shellcheck disable=SC2086
  tar -cf "$out.part" -C "$(dirname "$dir")" $rmflag "$(basename "$dir")" && mv -f "$out.part" "$out"
}

# Check every file of the manifest is in MODEL_DIR with the right size. Files HTCondor dropped flat into the job
# folder are moved in first. Prints a line per problem; returns 1 if anything is missing or the wrong size.
place_model_files() {   # place_model_files MANIFEST MODEL_DIR
  local manifest=$1 dest=$2 bad=0 name size sha got
  mkdir -p "$dest"
  while IFS="$(printf '\t')" read -r name size sha; do
    case "$name" in ''|'#'*) continue ;; esac
    if [ -f "$name" ] && [ ! -f "$dest/$name" ]; then mv "$name" "$dest/$name"; fi
    if [ ! -f "$dest/$name" ]; then log "MISSING model file: $name"; bad=1; continue; fi
    got=$(file_size "$dest/$name")
    if [ "$got" != "$size" ]; then log "WRONG SIZE: $name has $got bytes, manifest says $size"; bad=1; fi
  done < "$manifest"
  return $bad
}
