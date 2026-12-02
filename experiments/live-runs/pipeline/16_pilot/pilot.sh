#!/bin/bash
# Step 16 (A6 pilot, then A7): ONE task, three systems (baseline, reread, v2), one vLLM server, one GPU job.
#   pilot.sh IID IMAGE_REF
#   1. in parallel: the model is unpacked and vLLM starts (Qwen3-32B, Phase B); the task image is built from docker://
#      (by digest); the recorded Qwen masking config of IID is taken from HF the-complexity-trap (694 MB tar)
#   2. the gold patch is graded (its failures are the instance's exclusion list; a gold F2P failure takes the instance out
#      of the resolve rate)
#   3. the three systems run AT THE SAME TIME against the one vLLM: each with a fresh overlay of the same task image, its
#      own SWE-ReX server, its own logging proxy, the recorded config (seed 0), and freshlog_hook (FRESHLOG_SYSTEM)
#   4. each submitted patch is graded; one row per system goes to pilot_runs_<IID>.tsv
# Switches (team decisions, the same for all three systems):
#   PILOT_TOPK=model (default: vLLM adds the model's top_k 20, as in every Qwen run so far) | off (--generation-config vllm)
#   PILOT_SECONDS (time limit per run, default 7200), PILOT_SEED (seed of request n = PILOT_SEED + n, default 0),
#   PILOT_MAX_TOKENS (default 8192 = the recorded max_output_tokens), PILOT_SYSTEMS (default baseline,reread,v2),
#   PILOT_STAGGER (seconds between the three starts, default 30)
# Writes pilot_<IID>_report.txt (send it first), pilot_runs_<IID>.tsv, pilot_<IID>_out.tgz, vllm_<IID>.log.
set -uo pipefail
export COPYFILE_DISABLE=1
cd "${_CONDOR_SCRATCH_DIR:-$PWD}" || exit 1
SCR=$PWD
IID=$1; IMAGE_REF=$2
SYSTEMS=${PILOT_SYSTEMS:-baseline,reread,v2}; SYSTEMS=${SYSTEMS//,/ }
. common/versions.env
. common/agent.env
. common/lib.sh
. common/swe_lib.sh
REPORT="$SCR/pilot_${IID}_report.txt"; OUT="$SCR/pilot_$IID"; WORK="$SCR/work"; ROWS="$SCR/pilot_runs_$IID.tsv"
mkdir -p "$OUT" "$WORK" "$SCR/.ahome" "$OUT/sweagent_default_traj" "$SCR/recorded"
: > checkpoints.txt
touch "$REPORT" "pilot_${IID}_out.tgz" "vllm_$IID.log" "$ROWS"
export APPTAINER_CACHEDIR="$SCR/.apt_cache" APPTAINER_TMPDIR="$SCR/.apt_tmp"
mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
APT=$(command -v apptainer || command -v singularity || true)
ASIF="$SCR/$AGENT_SIF_NAME"; VSIF="$SCR/$VLLM_SIF_NAME"; TSIF="$SCR/task_$IID.sif"
DATA=/opt/data/swebench_verified.parquet
FM_TAR=freshlog-measurement-8bd65c1-freshlog.tar; FM_COMMIT=8bd65c1
CT_URL="https://huggingface.co/datasets/JetBrains-Research/the-complexity-trap/resolve/main/sweagent/local-qwen3-32b-baseline_N_1_M_10.0-verified-500.tar.gz"
TOPK=${PILOT_TOPK:-model}; SECONDS_LIMIT=${PILOT_SECONDS:-7200}; SEED=${PILOT_SEED:-0}; MAX_TOKENS=${PILOT_MAX_TOKENS:-8192}
# Seeds: the logging proxy sets request n's seed to SEED + n (a fixed seed made re-asked identical prompts loop).
VLLM_PID=""; declare -A RPID RPORT RTOK PPID_ PPORT_ T0 WALL APID

recorded_config() {   # the recorded per-instance config of the Qwen masking run (N=1, M=10)
  "$PY" - "$CT_URL" "$SCR/ct.tar.gz" <<'PYEOF' || return 1
import sys, urllib.request, shutil
with urllib.request.urlopen(sys.argv[1], timeout=120) as r, open(sys.argv[2], "wb") as f:
    shutil.copyfileobj(r, f, 1 << 22)
PYEOF
  log "recorded runs tar: $(file_size "$SCR/ct.tar.gz") bytes, sha256 $(sha256_of "$SCR/ct.tar.gz")"
  local m
  for m in $(tar -tzf "$SCR/ct.tar.gz" | grep -E "(^|/)$IID\.(traj|config\.yaml)$"); do
    tar -xzf "$SCR/ct.tar.gz" -O "$m" > "$SCR/recorded/$(basename "$m")"
  done
  rm -f "$SCR/ct.tar.gz"
  [ -s "$SCR/recorded/$IID.config.yaml" ]
}

start_system() {   # start_system SYS: overlay, SWE-ReX server, logging proxy, config, then the run in the background
  local s=$1 ov="$SCR/ov_$1.img"
  new_overlay "$ov" || { gate "$IID $s: no overlay"; return 1; }
  start_rex "$ov" "$s" || { gate "$IID $s: SWE-ReX server did not start"; return 1; }
  RPID[$s]=$REX_PID; RPORT[$s]=$REX_PORT; RTOK[$s]=$REX_TOKEN; REX_PID=""
  PPORT_[$s]=$(free_port)
  agent /opt/agentenv/bin/python "$SCR/g03_proxy.py" --port "${PPORT_[$s]}" --upstream "http://127.0.0.1:$VPORT" \
    --log "$OUT/proxy_$s.jsonl" --seed-base "$SEED" > "$OUT/proxy_$s.out" 2>&1 &
  PPID_[$s]=$!
  sleep 3
  [ "$(http_code "http://127.0.0.1:${PPORT_[$s]}/v1/models" 10)" = 200 ] || { gate "$IID $s: logging proxy not answering"; return 1; }
  agent /opt/agentenv/bin/python "$SCR/g03_tools.py" config --recorded "$SCR/recorded/$IID.config.yaml" \
    --out "$WORK/config_$s.yaml" --rex-port "${RPORT[$s]}" --token "${RTOK[$s]}" \
    --api-base "http://127.0.0.1:${PPORT_[$s]}/v1/" --output-dir "$OUT/run_$s" --max-tokens "$MAX_TOKENS" > "$OUT/config_$s.txt" 2>&1 \
    || { gate "$IID $s: could not write the run config"; cat "$OUT/config_$s.txt"; return 1; }
  T0[$s]=$(date +%s)
  (
    AGENT_ENV=(--env FRESHLOG_SYSTEM="$s" --env FRESHLOG_LOG="$OUT/freshlog_$s.jsonl" --env FRESHLOG_V2="$SCR/fm/poc/freshlog/v2.py"
               --env FRESHLOG_COMMIT="$FM_COMMIT" --env FRESHLOG_INSTANCE="$IID")
    agent_t "$SECONDS_LIMIT" /opt/agentenv/bin/python "$SCR/freshlog_run.py" run --config "$WORK/config_$s.yaml" \
      > "$OUT/sweagent_$s.log" 2>&1
    echo $? > "$OUT/exit_$s.txt"
    date +%s > "$OUT/end_$s.txt"
  ) &
  APID[$s]=$!
  log "$IID $s: started (SWE-ReX :${RPORT[$s]}, proxy :${PPORT_[$s]})"
}

stop_system() {
  local s=$1 k
  for k in $(descendants "${RPID[$s]:-0}") ${RPID[$s]:-}; do kill "$k" 2>/dev/null; done
  [ -n "${PPID_[$s]:-}" ] && kill "${PPID_[$s]}" 2>/dev/null
  wait "${RPID[$s]:-0}" 2>/dev/null
  rm -f "$SCR/ov_$s.img"
}

pack() {
  local s
  for s in $SYSTEMS; do stop_system "$s" 2>/dev/null; done
  stop_vllm 2>/dev/null
  cp "$SCR/vllm.log" "$SCR/vllm_$IID.log" 2>/dev/null
  tar -czf "pilot_${IID}_out.tgz" -C "$SCR" "pilot_$IID" work recorded 2>/dev/null || tar -czf "pilot_${IID}_out.tgz" -C "$SCR" "pilot_$IID"
  rm -f "$SCR"/ov_*.img "$TSIF" "$SCR/ct.tar.gz"
}

main() {
  job_header "16-pilot-$IID"
  trap 'pack' EXIT
  [ -n "$APT" ] || die "apptainer not found on $(hostname)"
  for f in "$ASIF" "$VSIF" "$FM_TAR" g03_tools.py g03_proxy.py freshlog_hook.py freshlog_run.py pilot_tools.py serve_vllm.sh; do
    [ -f "$f" ] || die "missing input $f"
  done
  log "instance $IID image $IMAGE_REF; systems: $SYSTEMS (in parallel); top_k: $TOPK; seeds $SEED+n per request; max_tokens $MAX_TOKENS; limit ${SECONDS_LIMIT}s/run"
  log "agent .sif sha256 $(sha256_of "$ASIF")"
  tar -xf "$FM_TAR" || die "could not unpack $FM_TAR"
  log "v2: freshlog-measurement $FM_COMMIT, v2.py sha256 $(sha256_of fm/poc/freshlog/v2.py)"
  rm -rf "$SCR/py311"; agent cp -a /opt/standalone/python3.11 "$SCR/py311" || die "could not copy the standalone python out"
  ckpt "start: $IID"

  # 1. model + vLLM | task image | recorded config, in parallel
  local t_job; t_job=$(date +%s)
  ( build_task_image "$IMAGE_REF" && echo ok > "$OUT/image_ok" ) > "$OUT/image_build.txt" 2>&1 &
  local IMG_PID=$!
  ( recorded_config && echo ok > "$OUT/config_ok" ) > "$OUT/recorded_config.txt" 2>&1 &
  local CFG_PID=$!
  MODEL_DIR="$SCR/$MODEL_DIRNAME"
  if [ -f "$MODEL_TAR_NAME" ]; then
    ckpt "unpacking $MODEL_TAR_NAME"
    tar -xf "$MODEL_TAR_NAME" || die "could not unpack $MODEL_TAR_NAME"
    rm -f "$MODEL_TAR_NAME"
  fi
  place_model_files "$MODEL_MANIFEST" "$MODEL_DIR" || die "model files missing or wrong size"
  [ "$TOPK" = off ] && export VLLM_EXTRA_ARGS="--generation-config vllm"
  VPORT=$(free_port)
  "$APT" exec --nv --bind "$SCR" "$VSIF" bash "$SCR/serve_vllm.sh" "$MODEL_DIR" "$VPORT" "$SCR/vllm.log" &
  VLLM_PID=$!
  wait "$IMG_PID"; cat "$OUT/image_build.txt"
  [ -f "$OUT/image_ok" ] || die "task image build failed"
  log "$IID: task image $(file_size "$TSIF") bytes, sha256 $(sha256_of "$TSIF")"
  wait "$CFG_PID"; cat "$OUT/recorded_config.txt"
  [ -f "$OUT/config_ok" ] || die "recorded config of $IID not found"
  root_mode

  # 2. gold (CPU, while vLLM loads)
  ckpt "$IID: grading the gold patch"
  agent /opt/evalenv/bin/python "$SCR/g03_tools.py" patch --dataset "$DATA" --instance "$IID" --field patch --out "$WORK/gold.patch"
  grade_patch gold "$WORK/gold.patch"

  wait_vllm "$VPORT" "${VLLM_START_TIMEOUT:-2400}" "$SCR/vllm.log" || die "vLLM did not start (see vllm.log)"
  grep -m1 "Using default chat sampling params" "$SCR/vllm.log" && log "(top_k setting: $TOPK)"
  ckpt "vLLM ready on port $VPORT after $(( $(date +%s) - t_job )) s of job time"

  # 3. three systems at once
  # staggered starts: three shells sourcing /root/.bashrc at the same moment can miss SWE-ReX's session start-up
  # window (pilot run 2, sphinx-11510 reread: "pexpect TIMEOUT" at create_session, no step taken)
  local s ok="" first=1
  for s in $SYSTEMS; do
    [ $first = 1 ] || sleep "${PILOT_STAGGER:-30}"; first=0
    start_system "$s" && ok="$ok $s"
  done
  ckpt "runs started:$ok"
  for s in $ok; do
    wait "${APID[$s]}"
    WALL[$s]=$(( $(cat "$OUT/end_$s.txt" 2>/dev/null || date +%s) - ${T0[$s]} ))
    log "$IID $s: finished, exit $(cat "$OUT/exit_$s.txt" 2>/dev/null) after ${WALL[$s]} s"
    stop_system "$s"
    # a start-up failure (no trajectory, under 5 min) used no model call: run that system once more from scratch
    if [ -z "$(find "$OUT/run_$s" -name "$IID.traj" 2>/dev/null | head -1)" ] && [ "${WALL[$s]}" -lt 300 ]; then
      log "$IID $s: no trajectory after ${WALL[$s]} s (start-up failure); one restart. Last lines:"
      tail -5 "$OUT/sweagent_$s.log"
      mv "$OUT/sweagent_$s.log" "$OUT/sweagent_${s}_startfail.log"; mv "$OUT/swerex_$s.log" "$OUT/swerex_${s}_startfail.log" 2>/dev/null
      rm -rf "$OUT/run_$s" "$OUT/proxy_$s.jsonl" "$OUT/freshlog_$s.jsonl"
      gate "$IID $s: restarted once after a start-up failure"
      if start_system "$s"; then
        wait "${APID[$s]}"
        WALL[$s]=$(( $(cat "$OUT/end_$s.txt" 2>/dev/null || date +%s) - ${T0[$s]} ))
        log "$IID $s: restart finished, exit $(cat "$OUT/exit_$s.txt" 2>/dev/null) after ${WALL[$s]} s"
        stop_system "$s"
      fi
    fi
  done
  ckpt "runs finished"
  stop_vllm

  # 4. grading and rows
  "$PY" "$SCR/pilot_tools.py" header > "$ROWS"
  local traj
  for s in $ok; do
    traj=$(find "$OUT/run_$s" -name "$IID.traj" 2>/dev/null | head -1)
    if [ -z "$traj" ]; then gate "$IID $s: NO trajectory written"; tail -30 "$OUT/sweagent_$s.log"; continue; fi
    agent /opt/agentenv/bin/python "$SCR/g03_tools.py" patch --traj "$traj" --out "$WORK/$s.patch" >/dev/null
    grade_patch "$s" "$WORK/$s.patch"
    "$PY" "$SCR/pilot_tools.py" row --instance "$IID" --system "$s" --traj "$traj" --proxy-log "$OUT/proxy_$s.jsonl" \
      --freshlog-log "$OUT/freshlog_$s.jsonl" --report "$OUT/report_$s.json" --gold-report "$OUT/report_gold.json" \
      --wall-s "${WALL[$s]}" >> "$ROWS"
    gate "$IID $s freshlog: $(agent /opt/agentenv/bin/python "$SCR/freshlog_hook.py" "$OUT/freshlog_$s.jsonl" 2>&1 | tail -1)"
  done
  gate "$IID job wall time $(( $(date +%s) - t_job )) s"
  echo
  echo "################ 16 pilot SUMMARY ($IID) ################"
  printf '%s\n' "${GATE[@]}"
  echo "--- pilot_runs_$IID.tsv"
  cat "$ROWS"
  echo "finished: $(date)"
}

[ $# -ge 2 ] || { echo "usage: pilot.sh IID IMAGE_REF"; exit 2; }
main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
