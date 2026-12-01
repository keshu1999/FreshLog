#!/bin/bash
# Batch GPU job (../htcondor/smoke.sub): the LOCA smoke test. It also runs directly on a GPU machine (../README.md).
# Two containers in one vanilla-universe job:
#   1. vLLM serves Qwen3-32B on one H200 without a reasoning parser (serve_vllm.sh, in the vLLM .sif);
#   2. LOCA-bench runs two tasks (state seed 42, the 8K environment, the react strategy) against it, through a local
#      proxy that turns thinking off and logs every request (run_loca.sh, in the LOCA .sif with a writable overlay).
# Then check_smoke.py tests the L1 gate. Returns smoke_report.txt, loca_smoke_out.tgz (LOCA's
# outputs, the proxy log, the tools offered, the run log), vllm.log and smoke_checkpoints.txt.
# The same job runs the behaviour probe (../htcondor/probe.sub) when the submit file sets LOCA_RUN=probe:
# all 15 task types (LOCA_PROBE_TASKS in common/loca.env), LOCA_WORKERS tasks at a time. Nothing else changes.
# LOCA_RUN=think is the thinking probe (../htcondor/think.sub): the probe's 15 tasks with Qwen3's thinking
# on and the proxy's keep-alive (loca_proxy.py). The options reach run_loca.sh through run_opts.env in the job's
# folder, because the container runs with --cleanenv. The smoke test and the probe write empty options.
# LOCA_RUN=relay is the relay run (../htcondor/relay.sub): the five FilterLowSellingProducts states (LOCA_RELAY_TASKS) with
# thinking on and the keep-alive, once per system (B0, B3, B4) at the same time, the WooCommerce service under
# FreshLog's relay (../relay/run_relay.sh). LOCA_REPEAT numbers the repeat. Its gate is score_relay.py --gate.
# It changes nothing outside the job's own folder.
set -uo pipefail
export COPYFILE_DISABLE=1
cd "${_CONDOR_SCRATCH_DIR:-$PWD}" || exit 1
SCR=$PWD
. common/versions.env
. common/loca.env
. common/lib.sh
PROXY_OPTS=""
CHECK_OPTS=""
case "${LOCA_RUN:-smoke}" in
  smoke) TASKS=$LOCA_SMOKE_TASKS; STEP="8-loca-smoke" ;;
  probe) TASKS=$LOCA_PROBE_TASKS; STEP="9-loca-probe" ;;
  think) TASKS=$LOCA_PROBE_TASKS; STEP="10-loca-think"
         PROXY_OPTS="--thinking on --keepalive 20"; CHECK_OPTS="--thinking on --client-kept-alive" ;;
  relay) TASKS=$LOCA_RELAY_TASKS; STEP="12-loca-relay-r${LOCA_REPEAT:-1}"
         PROXY_OPTS="--thinking on --keepalive 20"; CHECK_OPTS="--thinking on --client-kept-alive" ;;
  *) echo "unknown LOCA_RUN '$LOCA_RUN' (smoke, probe, think or relay)"; exit 1 ;;
esac
WORKERS=${LOCA_WORKERS:-2}
REPORT="$SCR/smoke_report.txt"
: > checkpoints.txt
touch smoke_report.txt vllm.log loca_smoke_out.tgz      # outputs HTCondor must find, even after a failure
export APPTAINER_CACHEDIR="$SCR/.apt_cache" APPTAINER_TMPDIR="$SCR/.apt_tmp"
mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"

pack() {   # every small output in one archive
  local f keep=()
  for f in loca_out proxy_log.jsonl tools_offered smoke_config.json loca_run.log proxy.out shim_unexpected.log \
           writes_into_loca.txt vllm_gpu_check.txt check_report.txt run_opts.env \
           relay_config.json loca_out_B* relay_log_B* proxy_log_B*.jsonl tools_offered_B* loca_run_B*.log proxy_B*.out \
           shim_unexpected_B*.log home_B*/freshlog_relay.json; do
    [ -e "$f" ] && keep+=("$f")
  done
  [ ${#keep[@]} -gt 0 ] && tar -czf loca_smoke_out.tgz "${keep[@]}"
  rm -f loca_overlay.img
}

main() {
  job_header "$STEP"
  ckpt "start: run ${LOCA_RUN:-smoke}, $(echo $TASKS | wc -w) tasks ($TASKS) from $LOCA_SMOKE_CONFIG, $WORKERS at a time, LOCA $LOCA_COMMIT${PROXY_OPTS:+, proxy $PROXY_OPTS}"
  printf 'PROXY_OPTS="%s"\n' "$PROXY_OPTS" > "$SCR/run_opts.env"
  SYSTEMS=$(echo "${LOCA_SYSTEMS:-B0,B3,B4}" | tr ',' ' ')
  [ "${LOCA_RUN:-smoke}" = relay ] && printf 'RELAY_REPEAT=%s\nRELAY_SYSTEMS="%s"\n' "${LOCA_REPEAT:-1}" "$SYSTEMS" >> "$SCR/run_opts.env"
  INNER="$SCR/run_loca.sh"
  [ "${LOCA_RUN:-smoke}" = relay ] && INNER="$SCR/run_relay.sh"
  APT=$(command -v apptainer || command -v singularity || true)
  [ -n "$APT" ] || die "apptainer not found on $(hostname)"
  VSIF="$SCR/$VLLM_SIF_NAME"
  LSIF="$SCR/$LOCA_SIF_NAME"
  [ -f "$VSIF" ] || die "missing $VLLM_SIF_NAME (check transfer_input_files)"
  [ -f "$LSIF" ] || die "missing $LOCA_SIF_NAME (build it from container/loca.def, see the README)"
  "$APT" exec "$LSIF" cat /opt/loca-build-info/versions.txt
  MODEL_DIR="$SCR/$MODEL_DIRNAME"
  if [ -f "$MODEL_TAR_NAME" ]; then
    ckpt "unpacking $MODEL_TAR_NAME ($(file_size "$MODEL_TAR_NAME") bytes)"
    tar -xf "$MODEL_TAR_NAME" || die "could not unpack $MODEL_TAR_NAME"
    rm -f "$MODEL_TAR_NAME"
  fi
  place_model_files "$MODEL_MANIFEST" "$MODEL_DIR" || die "model files missing or wrong size (see lines above)"
  ckpt "model unpacked, all files present"

  VPORT=$(free_port)
  "$APT" exec --nv --bind "$SCR" "$VSIF" bash "$SCR/serve_vllm.sh" "$MODEL_DIR" "$VPORT" "$SCR/vllm.log" &
  VLLM_PID=$!
  trap 'stop_vllm; pack' EXIT
  wait_vllm "$VPORT" "${VLLM_START_TIMEOUT:-2400}" "$SCR/vllm.log" \
    || die "vLLM did not start (see vllm.log and vllm_gpu_check.txt)"
  ckpt "vLLM ready on port $VPORT (no reasoning parser; GPU memory in use: $(gpu_mem_used_mib) MiB)"

  "$APT" overlay create --size 4096 "$SCR/loca_overlay.img" || die "could not create the writable overlay"
  ckpt "LOCA run starting (time limit ${LOCA_SMOKE_SECONDS:-5400} s)"
  local t0 rc
  t0=$(date +%s)
  timeout "${LOCA_SMOKE_SECONDS:-5400}" "$APT" exec --cleanenv --overlay "$SCR/loca_overlay.img" --bind "$SCR" \
    "$LSIF" bash "$INNER" "$VPORT" "$WORKERS" $TASKS
  rc=$?
  ckpt "LOCA finished: exit $rc after $(( $(date +%s) - t0 )) s"

  local crc S
  if [ "${LOCA_RUN:-smoke}" = relay ]; then         # the usual checks per system (for information), then the relay's gate
    : > "$SCR/check_report.txt"
    for S in $SYSTEMS; do
      echo "== $S: check_smoke.py (for information)" >> "$SCR/check_report.txt"
      "$APT" exec --cleanenv --bind "$SCR" "$LSIF" python "$SCR/check_smoke.py" --out "$SCR/loca_out_$S" \
        --proxy-log "$SCR/proxy_log_$S.jsonl" --shim-log "$SCR/shim_unexpected_$S.log" --writes "$SCR/writes_into_loca.txt" \
        --expect "$(echo $TASKS | wc -w)" --label "relay-$S" $CHECK_OPTS >> "$SCR/check_report.txt" 2>&1
    done
    echo "== the relay's gate: score_relay.py --gate" >> "$SCR/check_report.txt"
    "$APT" exec --cleanenv --bind "$SCR" "$LSIF" python "$SCR/score_relay.py" --gate "$SCR" \
      --expect "$(echo $TASKS | wc -w)" >> "$SCR/check_report.txt" 2>&1
    crc=$?
  else
    "$APT" exec --cleanenv --bind "$SCR" "$LSIF" python "$SCR/check_smoke.py" --out "$SCR/loca_out" \
      --proxy-log "$SCR/proxy_log.jsonl" --shim-log "$SCR/shim_unexpected.log" --writes "$SCR/writes_into_loca.txt" \
      --expect "$(echo $TASKS | wc -w)" --label "${LOCA_RUN:-smoke}" $CHECK_OPTS > "$SCR/check_report.txt" 2>&1
    crc=$?
  fi
  cat "$SCR/check_report.txt"
  ckpt "gate check done (exit $crc)"
  echo "finished: $(date)"
  return $crc
}

main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
