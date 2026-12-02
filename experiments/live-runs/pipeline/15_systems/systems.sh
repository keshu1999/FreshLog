#!/bin/bash
# Step 15 (A6 prep): Baseline / R / FreshLog v2 in the SWE-agent harness, tested without a model.
#   systems.sh env   CPU job (env.sub). For each case of env_cases.tsv: build the task image (docker://, by digest),
#                    then replay EVERY recorded attempt (failed edits too: g03_tools.py replay --all-attempts) once per
#                    listed system, with freshlog_hook.py installed (FRESHLOG_SYSTEM). Per run: the step-by-step
#                    comparison with the recorded run, the patch, and the freshlog_log.jsonl summary.
#                    Expected: astropy-7606 baseline = the G0.3 replay (all observations identical ignoring line order,
#                    patch identical, every edit verdict "run"); django-12713 (Qwen masking, a stale edit at step 29,
#                    A5 verdict "conflict"): baseline logs a non-run v2 verdict there without acting, reread and v2 act.
# v2 is freshlog-measurement's poc/freshlog/v2.py from freshlog-measurement-8bd65c1-freshlog.tar (commit recorded).
# The recorded Qwen masking runs: HF JetBrains-Research/the-complexity-trap sweagent/<tar.gz> (694 MB), downloaded here.
# Writes systems_env_report.txt (send it first) and systems_env_out.tgz.
set -uo pipefail
export COPYFILE_DISABLE=1
cd "${_CONDOR_SCRATCH_DIR:-$PWD}" || exit 1
SCR=$PWD
MODE=${1:-env}
. common/versions.env
. common/agent.env
. common/lib.sh
. common/swe_lib.sh
REPORT="$SCR/systems_${MODE}_report.txt"; OUT="$SCR/systems_${MODE}"; WORK="$SCR/work"
mkdir -p "$OUT" "$WORK" "$SCR/.ahome" "$OUT/sweagent_default_traj" "$SCR/recorded"
: > checkpoints.txt
touch "$REPORT" "systems_${MODE}_out.tgz"
export APPTAINER_CACHEDIR="$SCR/.apt_cache" APPTAINER_TMPDIR="$SCR/.apt_tmp"
mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
APT=$(command -v apptainer || command -v singularity || true)
ASIF="$SCR/$AGENT_SIF_NAME"
DATA=/opt/data/swebench_verified.parquet
FM_TAR=freshlog-measurement-8bd65c1-freshlog.tar; FM_COMMIT=8bd65c1
CT_URL="https://huggingface.co/datasets/JetBrains-Research/the-complexity-trap/resolve/main/sweagent/local-qwen3-32b-baseline_N_1_M_10.0-verified-500.tar.gz"

recorded_from_hf() {   # recorded_from_hf IID: <IID>.traj and <IID>.config.yaml of the Qwen masking run into recorded/
  if [ ! -s "$SCR/ct_qwen_masking.tar.gz" ]; then
    ckpt "downloading the recorded Qwen masking runs (694 MB)"
    "$PY" - "$CT_URL" "$SCR/ct_qwen_masking.tar.gz" <<'PYEOF' || return 1
import sys, urllib.request, shutil
with urllib.request.urlopen(sys.argv[1], timeout=120) as r, open(sys.argv[2], "wb") as f:
    shutil.copyfileobj(r, f, 1 << 22)
PYEOF
    log "recorded runs tar: $(file_size "$SCR/ct_qwen_masking.tar.gz") bytes, sha256 $(sha256_of "$SCR/ct_qwen_masking.tar.gz")"
    tar -tzf "$SCR/ct_qwen_masking.tar.gz" > "$OUT/ct_qwen_masking_members.txt" || return 1
  fi
  local m
  for m in $(grep -E "(^|/)$1\.(traj|config\.yaml)$" "$OUT/ct_qwen_masking_members.txt"); do
    tar -xzf "$SCR/ct_qwen_masking.tar.gz" -O "$m" > "$SCR/recorded/$(basename "$m")" || return 1
  done
  [ -s "$SCR/recorded/$1.traj" ] && [ -s "$SCR/recorded/$1.config.yaml" ] || { log "$1 not found in the tar"; return 1; }
}

replay_one() {   # replay_one SYSTEM TRAJ: one replay with the hook; gate lines for comparison, patch, verdicts
  local sys=$1 traj=$2 ov="$SCR/ov_replay.img" tag="${IID}_$1" rc rtraj line
  local rdir="$OUT/replay_$tag" flog="$OUT/freshlog_$tag.jsonl"
  new_overlay "$ov" || { gate "$tag: no overlay"; return 1; }
  start_rex "$ov" "$tag" || { gate "$tag: SWE-ReX server did not start"; return 1; }
  AGENT_ENV=(--env FRESHLOG_SYSTEM="$sys" --env FRESHLOG_LOG="$flog" --env FRESHLOG_V2="$SCR/fm/poc/freshlog/v2.py"
             --env FRESHLOG_COMMIT="$FM_COMMIT" --env FRESHLOG_INSTANCE="$IID")
  ckpt "$tag: replaying every recorded attempt"
  agent_t 3600 /opt/agentenv/bin/python "$SCR/g03_tools.py" replay --all-attempts --traj "$traj" --rex-port "$REX_PORT" \
    --token "$REX_TOKEN" --workdir "$WORK" --output-dir "$rdir" > "$OUT/replay_$tag.log" 2>&1
  rc=$?
  AGENT_ENV=()
  stop_rex; rm -f "$ov"
  log "$tag: replay exit $rc; $(grep -m1 'replay actions from the trajectory' "$OUT/replay_$tag.log")"
  [ $rc = 0 ] || { log "$tag: replay failed. Last 40 lines:"; tail -40 "$OUT/replay_$tag.log"; }
  rtraj=$(find "$rdir" -name "$IID.traj" 2>/dev/null | head -1)
  if [ -z "$rtraj" ]; then gate "$tag: NO trajectory written"; return 1; fi
  line=$(agent /opt/agentenv/bin/python "$SCR/g03_tools.py" compare --recorded "$traj" --replayed "$rtraj" \
    --out "$OUT/compare_$tag.jsonl" 2>&1 | tail -1)
  gate "$tag replay: $line"
  agent /opt/agentenv/bin/python "$SCR/g03_tools.py" patch --traj "$traj" --out "$WORK/recorded_$IID.patch" >/dev/null
  agent /opt/agentenv/bin/python "$SCR/g03_tools.py" patch --traj "$rtraj" --out "$WORK/replayed_$tag.patch" >/dev/null
  if cmp -s "$WORK/recorded_$IID.patch" "$WORK/replayed_$tag.patch"; then gate "$tag: replayed patch == recorded patch: yes"
  else gate "$tag: replayed patch == recorded patch: NO"; fi
  if [ -s "$flog" ]; then
    gate "$tag freshlog: $(agent /opt/agentenv/bin/python "$SCR/freshlog_hook.py" "$flog" 2>&1 | tail -1)"
  else
    gate "$tag freshlog: NO log written"
  fi
}

one_case() {   # one_case IID IMAGE_REF SOURCE SYSTEMS
  local src=$3 systems=$4 traj s
  IID=$1; TSIF="$SCR/task_$IID.sif"
  ckpt "$IID: building the task image"
  build_task_image "$2" || { gate "$IID: image build FAILED"; return 1; }
  root_mode
  if [ "$src" = inputs ]; then traj="$SCR/inputs/$IID.traj"
  else recorded_from_hf "$IID" || { gate "$IID: recorded run not found"; rm -f "$TSIF"; return 1; }; traj="$SCR/recorded/$IID.traj"
  fi
  for s in ${systems//,/ }; do replay_one "$s" "$traj"; done
  rm -f "$TSIF"
}

pack() {
  stop_rex
  tar -czf "systems_${MODE}_out.tgz" -C "$SCR" "systems_${MODE}" recorded 2>/dev/null || tar -czf "systems_${MODE}_out.tgz" -C "$SCR" "systems_${MODE}"
  rm -f "$SCR"/ov_*.img "$SCR"/task_*.sif "$SCR/ct_qwen_masking.tar.gz"
}

main() {
  job_header "15-systems-$MODE"
  trap 'pack' EXIT
  [ -n "$APT" ] || die "apptainer not found on $(hostname)"
  for f in "$ASIF" "$FM_TAR" g03_tools.py freshlog_hook.py env_cases.tsv; do [ -f "$f" ] || die "missing input $f"; done
  log "agent .sif sha256 $(sha256_of "$ASIF")"
  tar -xf "$FM_TAR" || die "could not unpack $FM_TAR"
  log "v2: freshlog-measurement $FM_COMMIT, tar sha256 $(sha256_of "$FM_TAR"), v2.py sha256 $(sha256_of fm/poc/freshlog/v2.py)"
  rm -rf "$SCR/py311"; agent cp -a /opt/standalone/python3.11 "$SCR/py311" || die "could not copy the standalone python out"
  ckpt "start: mode $MODE"
  local iid ref src systems
  while IFS=$'\t' read -r iid ref src systems; do
    one_case "$iid" "$ref" "$src" "$systems"
  done < <(grep -v '^#' env_cases.tsv)
  echo
  echo "################ 15 systems $MODE SUMMARY ################"
  printf '%s\n' "${GATE[@]}"
  echo "finished: $(date)"
}

[ "$MODE" = env ] || { echo "only mode env exists so far"; exit 2; }
main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
