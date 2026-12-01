#!/bin/bash
# Step 3. Batch GPU job (condor_submit probe.sub). It finds out what an H200 machine allows for the harness.
# The harness runs SWE-agent next to vLLM, plus one SWE-bench task container per task.
# It only RUNS the two .sif files from Step 1 and never builds a container.
# It changes nothing outside the job's own folder. Writes probe_report.txt.
# Locally: bash probe.sh (parts that need Apptainer or a GPU are reported as NO).
cd "${_CONDOR_SCRATCH_DIR:-$PWD}" || exit 1
SCR=$PWD
HERE=$(cd "$(dirname "$0")" && pwd)
for c in "$SCR/common" "$HERE/common" "$HERE/../common"; do [ -f "$c/versions.env" ] && . "$c/versions.env" && . "$c/lib.sh" && break; done
command -v ckpt >/dev/null 2>&1 || { ckpt() { echo "== CHECKPOINT $*"; echo "== CHECKPOINT $*" >> checkpoints.txt; }; job_header() { :; }; }
: > "$SCR/checkpoints.txt"
REPORT="$SCR/probe_report.txt"
PYBIN=$(command -v python3 || command -v python || true)
TO=$(command -v timeout || true)
export APPTAINER_CACHEDIR="$SCR/.apt_cache" APPTAINER_TMPDIR="$SCR/.apt_tmp"
mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"

run() {   # run SECONDS "command string" -> prints command, output, exit code; returns the exit code
  local secs=$1; shift
  echo "\$ $*"
  # pipefail: "cmd | tail -1" must fail when cmd fails (on Nov 6, dd hit "No space left" and the pipe still said 0)
  if [ -n "$TO" ]; then timeout "$secs" bash -o pipefail -c "$*"; else bash -o pipefail -c "$*"; fi
  local rc=$?
  echo "[exit $rc]"
  return $rc
}

http() {   # http URL -> "CODE SECONDS" (curl if present, else python)
  if command -v curl >/dev/null 2>&1; then
    curl -s -o /dev/null -w '%{http_code} %{time_total}s' --max-time 20 "$1"
  elif [ -n "$PYBIN" ]; then
    "$PYBIN" - "$1" <<'EOF'
import sys, time, urllib.request, urllib.error
t = time.time()
try:
    code = urllib.request.urlopen(sys.argv[1], timeout=20).status
except urllib.error.HTTPError as e:
    code = e.code
except Exception as e:
    code = "000(" + type(e).__name__ + ")"
print(f"{code} {time.time() - t:.2f}s", end="")
EOF
  else
    echo "000 (no curl/python)"
  fi
}

free_port() { "$PYBIN" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
yes_no() { if [ "$1" -eq 0 ]; then echo yes; else echo NO; fi; }

main() {
  job_header "3-probe"
  ckpt "start"
  echo "################ FreshLog CHTC probe ################"
  echo "=== 1. identity";  date; hostname; id; echo "job folder: $SCR"
  cat /etc/os-release 2>/dev/null | head -3; uname -r

  echo "=== 2. resources given to this job"
  echo "cpus visible: $(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null)"
  free -g 2>/dev/null | head -2
  df -h "$SCR" 2>/dev/null | tail -1
  env | grep -E '^(_CONDOR_SCRATCH|CUDA_VISIBLE|OMP_NUM|NVIDIA_VISIBLE|GPU_DEVICE)' | sort
  if [ -n "${_CONDOR_MACHINE_AD:-}" ] && [ -f "$_CONDOR_MACHINE_AD" ]; then
    grep -E '^(Machine|GPUs_DeviceName|GPUs_GlobalMemoryMb|CUDADriverVersion|HasCHTCStaging|OpSysAndVer|IsBackfill|Arch) ' "$_CONDOR_MACHINE_AD"
  fi

  ckpt "identity and resources done"
  echo "=== 3. GPU"
  S_GPU=1
  if command -v nvidia-smi >/dev/null 2>&1; then
    run 60 "nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv" && S_GPU=0
  else
    echo "nvidia-smi not found"
  fi

  echo "=== 4. internet from the job (the harness pip-installs SWE-agent; Step 2 downloads from Hugging Face)"
  S_HF=1; S_PYPI=1; S_GH=1
  for u in https://huggingface.co/api/models/Qwen/Qwen3-32B https://pypi.org/simple/pip/ https://github.com; do
    r=$(http "$u"); printf '%-50s %s\n' "$u" "$r"
    case "$u:$r" in *huggingface*:200*) S_HF=0 ;; *pypi*:200*) S_PYPI=0 ;; *github*:200*) S_GH=0 ;; esac
  done

  ckpt "GPU and internet checks done"
  echo "=== 5. tools on the machine"
  for t in bash git curl python3 tar apptainer singularity docker podman; do
    printf '%-12s %s\n' "$t" "$(command -v "$t" 2>/dev/null || echo '(not found)')"
  done
  python3 --version 2>/dev/null; git --version 2>/dev/null

  APT=$(command -v apptainer || command -v singularity || true)
  VSIF="$SCR/${VLLM_SIF_NAME:-none}"; SSIF="$SCR/${SWEB_SIF_NAME:-none}"
  S_APT=1; S_NV=1; S_SWEB=1; S_TMPFS=1; S_BIG=1; S_OVL=1; S_NET=1
  if [ -n "$APT" ]; then
    S_APT=0
    echo "=== 6. Apptainer ($APT): running the Step 1 containers"
    run 30 "$APT --version"
    ls -la "$VSIF" "$SSIF" 2>&1
    if [ -f "$VSIF" ]; then
      echo "--- 6a. GPU inside the vLLM container (--nv)"
      run 300 "$APT exec --nv '$VSIF' python3 -c 'import torch, vllm; print(\"vllm\", vllm.__version__, \"cuda ok:\", torch.cuda.is_available(), torch.cuda.get_device_name(0))'" && S_NV=0
    fi
    if [ -f "$SSIF" ]; then
      ckpt "vLLM container checked"
      echo "--- 6b. SWE-bench task container: repo at the recorded commit"
      head=$("$APT" exec "$SSIF" bash -c 'cd /testbed && git rev-parse HEAD' 2>/dev/null | tail -1)
      echo "/testbed HEAD $head (recorded $SWEB_COMMIT)"
      [ "$head" = "${SWEB_COMMIT:-x}" ] && S_SWEB=0
      echo "--- 6c. edit a file in /testbed with --writable-tmpfs (the agent edits files there)"
      run 120 "$APT exec --writable-tmpfs '$SSIF' bash -o pipefail -c 'cd /testbed && echo probe >> setup.cfg && git status --short | head -3'" && S_TMPFS=0
      echo "--- 6d. --writable-tmpfs with 300 MB written (the default limit is often 64 MB; run 1+2 showed it is smaller)"
      # pipefail must be set in the container's bash: the dd | tail pipe runs there (run 2 showed a false 'yes' otherwise)
      run 120 "$APT exec --writable-tmpfs '$SSIF' bash -o pipefail -c 'dd if=/dev/zero of=/testbed/big bs=1M count=300 2>&1 | tail -1'" && S_BIG=0
      echo "--- 6e. a writable overlay file (keeps changes between commands, like a docker container)"
      if run 120 "$APT overlay create --size 1024 '$SCR/overlay.img'"; then
        run 120 "$APT exec --overlay '$SCR/overlay.img' '$SSIF' bash -c 'cd /testbed && echo probe2 >> setup.cfg'" &&
        run 120 "$APT exec --overlay '$SCR/overlay.img' '$SSIF' bash -c 'cd /testbed && tail -1 setup.cfg | grep -q probe2 && echo change persisted'" && S_OVL=0
      fi
      echo "--- 6f. can the job reach a server running inside the task container? (SWE-ReX talks to one)"
      port=$(free_port)
      "$APT" exec "$SSIF" /opt/miniconda3/envs/testbed/bin/python -m http.server "$port" --bind 127.0.0.1 > "$SCR/http.log" 2>&1 &
      hp=$!
      sleep 8
      code=$(http "http://127.0.0.1:$port/")
      echo "server inside container on port $port -> $code"
      case "$code" in 200*) S_NET=0 ;; esac
      kill "$hp" 2>/dev/null; wait "$hp" 2>/dev/null
    fi
  else
    echo "=== 6. Apptainer: not available here"
  fi
  rm -rf "$SCR/overlay.img" "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
  ckpt "container checks done"

  echo
  echo "################ SUMMARY ################"
  echo "host:                            $(hostname)"
  echo "GPU visible (nvidia-smi):        $(yes_no $S_GPU)"
  echo "internet: Hugging Face / PyPI / GitHub:  $(yes_no $S_HF) / $(yes_no $S_PYPI) / $(yes_no $S_GH)"
  echo "apptainer on the machine:        $(yes_no $S_APT)"
  echo "  GPU inside vLLM container:     $(yes_no $S_NV)"
  echo "  SWE-bench repo at commit:      $(yes_no $S_SWEB)"
  echo "  edit /testbed (writable-tmpfs): $(yes_no $S_TMPFS)"
  echo "  300 MB in writable-tmpfs:      $(yes_no $S_BIG)"
  echo "  overlay keeps changes:         $(yes_no $S_OVL)"
  echo "  server inside reachable:       $(yes_no $S_NET)"
  echo "finished: $(date)"
}

main 2>&1 | tee "$REPORT"
exit 0
