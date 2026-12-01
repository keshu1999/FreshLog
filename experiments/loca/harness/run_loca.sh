#!/bin/bash
# Runs INSIDE the LOCA container (with a writable overlay), started by smoke_loca.sh:
#   run_loca.sh VLLM_PORT [WORKERS [Task:seed ...]]      (defaults: 2 workers, LOCA_SMOKE_TASKS)
# The task list and worker count come as arguments because the container runs with --cleanenv.
# Starts the proxy (thinking off + a log of every request), writes a config holding only the chosen tasks from
# LOCA's own config, and runs `loca run` from the LOCA folder, as its README does. The thinking probe
# adds proxy options through run_opts.env in this folder (written by smoke_loca.sh, empty for the smoke test and the probe).
# Settings that differ from LOCA's defaults:
#   --max-tokens 8192         LOCA's default (32768) is meant for reasoning models. Thinking is off in the smoke test and the probe.
#                             The thinking probe keeps 8192, and its report counts answers cut at that limit
#   --max-context-size 112000 LOCA's default (128000) is above our server's 122,880, and LOCA counts tokens with
#                             GPT-4's tokenizer (cl100k_base), not Qwen's, so it keeps a margin
#   --max-workers N           tasks run at the same time: 2 in the smoke test (one per task), 5 in the probe
#   --max-retries 5           LOCA's default (50) can loop for a long time on a broken server
set -uo pipefail
SCR=$(cd "$(dirname "$0")" && pwd)
VPORT=$1
WORKERS=${2:-2}
TASKS="${*:3}"
. "$SCR/common/versions.env"
. "$SCR/common/loca.env"
TASKS=${TASKS:-$LOCA_SMOKE_TASKS}
PROXY_OPTS=""
[ -f "$SCR/run_opts.env" ] && . "$SCR/run_opts.env"
export HOME="$SCR/home"
mkdir -p "$HOME"
: > "$HOME/loca_shim_unexpected.log"

PPORT=$(python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
python "$SCR/loca_proxy.py" --port "$PPORT" --upstream "http://127.0.0.1:$VPORT" --log "$SCR/proxy_log.jsonl" \
  --tools-dir "$SCR/tools_offered" $PROXY_OPTS > "$SCR/proxy.out" 2>&1 &
PROXY=$!
up=0
for _ in $(seq 1 30); do
  python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:$PPORT/v1/models', timeout=5)" 2>/dev/null && { up=1; break; }
  sleep 1
done
[ "$up" = 1 ] || { echo "the proxy did not come up (proxy.out)"; exit 2; }
echo "proxy up on port $PPORT, forwarding to vLLM on port $VPORT${PROXY_OPTS:+ (options: $PROXY_OPTS)}"

python "$SCR/make_config.py" "/opt/loca/task-configs/$LOCA_SMOKE_CONFIG" "$SCR/smoke_config.json" $TASKS || exit 2
: > "$SCR/.loca_start_marker"
export LOCA_OPENAI_BASE_URL="http://127.0.0.1:$PPORT/v1" LOCA_OPENAI_API_KEY="local-vllm"
cd /opt/loca || exit 2
loca run -c "$SCR/smoke_config.json" -m "$SERVED_MODEL_NAME" -o "$SCR/loca_out" \
  --max-workers "$WORKERS" --max-tokens 8192 --max-context-size 112000 --max-retries 5 > "$SCR/loca_run.log" 2>&1
rc=$?
echo "loca run exited with $rc (log: loca_run.log, last lines below)"
tail -n 25 "$SCR/loca_run.log"
find /opt/loca -newer "$SCR/.loca_start_marker" -type f -not -path '*/__pycache__/*' 2>/dev/null > "$SCR/writes_into_loca.txt"
cp "$HOME/loca_shim_unexpected.log" "$SCR/shim_unexpected.log"
kill "$PROXY" 2>/dev/null
exit $rc
