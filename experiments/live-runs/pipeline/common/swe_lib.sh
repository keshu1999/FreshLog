# SWE-agent job helpers (step 15 onward), the G0.3 setup generalized to any instance and task image.
# Taken from G0.3's job script, 13_g03/g03.sh (not included here). Source after common/lib.sh. Globals the caller sets:
#   SCR (job folder), OUT (outputs), WORK (bound to /work in the task image), APT (apptainer), ASIF (agent .sif),
#   TSIF (task .sif of the current instance), IID (current instance), DATA (Verified parquet inside the agent .sif).
# Every task-image exec uses --no-home (else Apptainer hides the image's /root/.bashrc and conda testbed is not active,
# G0.3) and --cleanenv; every local connection bypasses node proxies (no_proxy).

LOCALS=127.0.0.1,localhost
export no_proxy="$LOCALS${no_proxy:+,$no_proxy}" NO_PROXY="$LOCALS${NO_PROXY:+,$NO_PROXY}"
GATE=()
gate() { GATE+=("$1"); log "GATE $1"; }
AGENT_ENV=()   # extra "--env K=V" pairs for agent runs (FRESHLOG_*)

agent() {   # agent CMD...: run inside the agent .sif (no host env; HOME and the trajectory dir in the job folder)
  "$APT" exec --cleanenv --bind "$SCR" --pwd "$SCR" --home "$SCR/.ahome" \
    --env no_proxy="$no_proxy" --env NO_PROXY="$NO_PROXY" --env SWE_AGENT_TRAJECTORY_DIR="$OUT/sweagent_default_traj" \
    --env PYTHONDONTWRITEBYTECODE=1 "${AGENT_ENV[@]}" "$ASIF" "$@"
}
agent_t() {   # agent_t SECONDS CMD...: agent with a time limit
  local secs=$1; shift
  timeout "$secs" "$APT" exec --cleanenv --bind "$SCR" --pwd "$SCR" --home "$SCR/.ahome" \
    --env no_proxy="$no_proxy" --env NO_PROXY="$NO_PROXY" --env SWE_AGENT_TRAJECTORY_DIR="$OUT/sweagent_default_traj" \
    --env PYTHONDONTWRITEBYTECODE=1 "${AGENT_ENV[@]}" "$ASIF" "$@"
}

ROOTFLAG=""; OVFLAG=""
task() {   # task OVERLAY CMD...: the task image as SWE-ReX's DockerDeployment ran it (root, the image's /root)
  local ov=$1; shift
  # shellcheck disable=SC2086
  "$APT" exec $ROOTFLAG --no-home --overlay "$ov" --cleanenv --env LD_LIBRARY_PATH=/root/python3.11/lib \
    --bind "$SCR/py311:/root/python3.11" --bind "$WORK:/work" --pwd /testbed "$TSIF" "$@"
}

new_overlay() {   # new_overlay FILE: a fresh 4 GB writable layer over the task image (one per run, never reused)
  rm -f "$1"
  # shellcheck disable=SC2086
  "$APT" overlay create --size 4096 $OVFLAG "$1" >/dev/null 2>&1 || "$APT" overlay create --size 4096 "$1"
}

root_mode() {   # root_mode: --fakeroot if it gives uid 0 with a writable /root and /testbed (G0.3), else plain
  local ov="$SCR/ov_probe.img" out
  rm -f "$ov"
  "$APT" overlay create --size 256 --fakeroot "$ov" >/dev/null 2>&1 || "$APT" overlay create --size 256 "$ov" >/dev/null 2>&1
  out=$("$APT" exec --fakeroot --no-home --overlay "$ov" --cleanenv --pwd /testbed "$TSIF" bash -c '
    echo "uid=$(id -u)"; (touch /root/.probe && echo root_writable=yes) 2>/dev/null || echo root_writable=no
    (echo "# probe" >> setup.cfg && echo testbed_writable=yes) 2>/dev/null || echo testbed_writable=no
    echo "bashrc_python=$(bash -c "source /root/.bashrc >/dev/null 2>&1; command -v python" | tail -1)"' 2>&1)
  rm -f "$ov"
  log "$IID root probe: $(printf '%s' "$out" | tr '\n' ' ')"
  case "$out" in
    *uid=0*root_writable=yes*testbed_writable=yes*) ROOTFLAG="--fakeroot"; OVFLAG="--fakeroot" ;;
    *) ROOTFLAG=""; OVFLAG=""; gate "$IID: --fakeroot did not give a root shell (deviation: plain user)" ;;
  esac
  case "$out" in *bashrc_python=*/envs/testbed/bin/python*) ;; *) gate "$IID: /root/.bashrc does NOT activate testbed" ;; esac
}

REX_PID=""; REX_PORT=""; REX_TOKEN=""
start_rex() {   # start_rex OVERLAY TAG: SWE-ReX server inside the task image (the command DockerDeployment runs)
  REX_PORT=$(free_port); REX_TOKEN=$(cat /proc/sys/kernel/random/uuid)
  task "$1" /root/python3.11/bin/swerex-remote --host 127.0.0.1 --port "$REX_PORT" --auth-token "$REX_TOKEN" \
    > "$OUT/swerex_$2.log" 2>&1 &
  REX_PID=$!
  local i code
  for i in $(seq 1 60); do
    code=$(http_code "http://127.0.0.1:$REX_PORT/is_alive" 3)
    [ "$code" != 000 ] && { log "SWE-ReX server up on port $REX_PORT after ~$((i * 2)) s"; return 0; }
    kill -0 "$REX_PID" 2>/dev/null || break
    sleep 2
  done
  log "SWE-ReX server did not come up. Its log:"; tail -40 "$OUT/swerex_$2.log"
  return 1
}

stop_rex() {
  [ -n "$REX_PID" ] || return 0
  local k; for k in $(descendants "$REX_PID") "$REX_PID"; do kill "$k" 2>/dev/null; done
  wait "$REX_PID" 2>/dev/null; REX_PID=""
}

build_task_image() {   # build_task_image IMAGE_REF: TSIF from docker:// (no cache), with retries on pull limits
  local ref=$1 try t0 rc
  for try in 1 2 3; do
    t0=$(date +%s)
    "$APT" build --disable-cache "$TSIF" "$ref" > "$OUT/build_$IID.log" 2>&1
    rc=$?
    log "$IID: image build try $try: exit $rc after $(( $(date +%s) - t0 )) s"
    [ $rc = 0 ] && [ -s "$TSIF" ] && return 0
    grep -qiE 'toomanyrequests|429|rate limit' "$OUT/build_$IID.log" || break
    log "$IID: Docker Hub pull limit; waiting $((try * 300)) s"; sleep $((try * 300))
  done
  tail -20 "$OUT/build_$IID.log"
  return 1
}

grade_patch() {   # grade_patch LABEL PATCHFILE: apply on a fresh overlay, run SWE-bench's eval.sh, report (gold first)
  local label=$1 patch=$2 ov="$SCR/ov_eval_$1.img" line
  [ -s "$WORK/eval.sh" ] || agent /opt/evalenv/bin/python "$SCR/g03_tools.py" evalprep --dataset "$DATA" \
    --instance "$IID" --out "$WORK/eval.sh" || { gate "$IID grade $label: could not build eval.sh"; return 1; }
  if [ ! -s "$patch" ]; then gate "$IID grade $label: empty patch (not graded)"; return 0; fi
  cp "$patch" "$WORK/$label.diff"
  new_overlay "$ov" || { gate "$IID grade $label: no overlay"; return 1; }
  task "$ov" bash -c "cd /testbed && { git apply --verbose /work/$label.diff || git apply --verbose --reject /work/$label.diff \
    || patch --batch --fuzz=5 -p1 -i /work/$label.diff; } && echo G03_PATCH_APPLIED" > "$OUT/apply_$label.log" 2>&1
  if grep -q G03_PATCH_APPLIED "$OUT/apply_$label.log"; then
    # shellcheck disable=SC2086
    timeout 3600 "$APT" exec $ROOTFLAG --no-home --overlay "$ov" --cleanenv --bind "$WORK:/work" --pwd /testbed "$TSIF" \
      /bin/bash /work/eval.sh > "$OUT/test_$label.log" 2>&1
    log "$IID eval.sh for $label: exit $?"
  else
    echo ">>>>> Patch Apply Failed" > "$OUT/test_$label.log"
  fi
  rm -f "$ov"
  line=$(agent /opt/evalenv/bin/python "$SCR/g03_tools.py" grade --dataset "$DATA" --instance "$IID" \
    --patch "$WORK/$label.diff" --log "$OUT/test_$label.log" --label "$label" --out "$OUT/report_$label.json" \
    --gold-report "$OUT/report_gold.json" 2>&1 | tail -1)
  gate "$IID $line"
}
