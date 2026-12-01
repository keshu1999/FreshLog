#!/bin/bash
# Runs INSIDE the LOCA container (with a writable overlay) for the relay runs, started by
# ../harness/smoke_loca.sh when LOCA_RUN=relay (../htcondor/relay.sub):
#   run_relay.sh VLLM_PORT WORKERS Task:seed ...
# The three systems (B0, B3, B4) run at the same time against the one vLLM server. Each is its own `loca run` with
#   - its own HOME, holding freshlog_relay.json (system, repeat, the change plan, its log folder). LOCA's services get
#     HOME and PATH from the `loca run` process
#   - relay_shims first on PATH, so its WooCommerce service runs under relay.py. Every other service is unchanged
#   - its own proxy (thinking on and the keep-alive, as in the thinking probe), proxy log and output folder
# LOCA itself runs as in the thinking probe (../harness/run_loca.sh): the same settings, its config entries copied unchanged.
# The repeat number and the systems come from run_opts.env, written by smoke_loca.sh (the container runs with --cleanenv).
set -uo pipefail
SCR=$(cd "$(dirname "$0")" && pwd)
VPORT=$1
WORKERS=${2:-5}
TASKS="${*:3}"
. "$SCR/common/versions.env"
. "$SCR/common/loca.env"
PROXY_OPTS=""
RELAY_REPEAT=1
RELAY_SYSTEMS="B0 B3 B4"
RELAY_PLAN='{"name": "flip_low_selling", "count": 3}'
[ -f "$SCR/run_opts.env" ] && . "$SCR/run_opts.env"
TASKS=${TASKS:-$LOCA_RELAY_TASKS}
chmod 755 "$SCR/relay_shims/uv"

python "$SCR/make_config.py" "/opt/loca/task-configs/$LOCA_SMOKE_CONFIG" "$SCR/relay_config.json" $TASKS || exit 2
: > "$SCR/.loca_start_marker"

free_port() {
  python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}

PROXIES=()
RUNS=()
NAMES=()
trap 'kill "${RUNS[@]}" "${PROXIES[@]}" 2>/dev/null' TERM INT

start_system() {   # start_system B0: its settings, its proxy, then its `loca run` in the background
  local S=$1 H="$SCR/home_$1" PPORT up=0
  mkdir -p "$H" "$SCR/relay_log_$S"
  : > "$H/loca_shim_unexpected.log"
  python - "$H/freshlog_relay.json" "$S" "$RELAY_REPEAT" "$SCR/relay_log_$S" "$RELAY_PLAN" <<'PY' || return 2
import json, sys
path, system, repeat, log_dir, plan = sys.argv[1:]
json.dump({"system": system, "repeat": int(repeat), "log_dir": log_dir, "services": ["woocommerce"],
           "plan": json.loads(plan)}, open(path, "w"), indent=1)
PY
  PPORT=$(free_port)
  python "$SCR/loca_proxy.py" --port "$PPORT" --upstream "http://127.0.0.1:$VPORT" --log "$SCR/proxy_log_$S.jsonl" \
    --tools-dir "$SCR/tools_offered_$S" $PROXY_OPTS > "$SCR/proxy_$S.out" 2>&1 &
  PROXIES+=($!)
  for _ in $(seq 1 30); do
    python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:$PPORT/v1/models', timeout=5)" 2>/dev/null && { up=1; break; }
    sleep 1
  done
  [ "$up" = 1 ] || { echo "$S: the proxy did not come up (proxy_$S.out)"; return 2; }
  echo "$S: proxy on port $PPORT${PROXY_OPTS:+ ($PROXY_OPTS)}, relay settings: $(tr -d '\n' < "$H/freshlog_relay.json")"
  ( export HOME="$H" PATH="$SCR/relay_shims:$PATH" LOCA_OPENAI_BASE_URL="http://127.0.0.1:$PPORT/v1" \
           LOCA_OPENAI_API_KEY="local-vllm"
    cd /opt/loca || exit 2
    exec loca run -c "$SCR/relay_config.json" -m "$SERVED_MODEL_NAME" -o "$SCR/loca_out_$S" \
      --max-workers "$WORKERS" --max-tokens 8192 --max-context-size 112000 --max-retries 5 ) > "$SCR/loca_run_$S.log" 2>&1 &
  RUNS+=($!)
  NAMES+=("$S")
}

for S in $RELAY_SYSTEMS; do
  start_system "$S" || { kill "${RUNS[@]}" "${PROXIES[@]}" 2>/dev/null; exit 2; }
done
echo "started: ${NAMES[*]}, $(echo $TASKS | wc -w) episodes each, $WORKERS at a time, repeat $RELAY_REPEAT"
rc=0
for i in "${!RUNS[@]}"; do
  wait "${RUNS[$i]}"
  r=$?
  S=${NAMES[$i]}
  echo "$S: loca run exited with $r (log: loca_run_$S.log, last lines below)"
  tail -n 10 "$SCR/loca_run_$S.log"
  cp "$SCR/home_$S/loca_shim_unexpected.log" "$SCR/shim_unexpected_$S.log"
  [ "$r" -ne 0 ] && rc=$r
done
find /opt/loca -newer "$SCR/.loca_start_marker" -type f -not -path '*/__pycache__/*' 2>/dev/null > "$SCR/writes_into_loca.txt"
kill "${PROXIES[@]}" 2>/dev/null
exit $rc
