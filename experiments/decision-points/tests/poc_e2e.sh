#!/bin/bash
# End-to-end local test of the POC chain (needs Docker and internet: the replay clones pytest from GitHub).
#   SELECTED_RAW=<folder with Q_MASK/ and Q_RAW/ trajectory files> bash tests/poc_e2e.sh [WORKDIR]
#   1. Step 5 build.sh inside Docker (python:3.11-slim + git), on the local Qwen trajectories (POC_LOCAL_RAW) and only the
#      pytest cases (POC_CASE_GREP); the replay runs recorded shell commands, so it runs only inside the container
#   2. Step 6 sample.sh on this computer with the fake vLLM (it only sends HTTP requests) and HTCondor's GPU UUID
#   3. tools/poc_report.py on the results
# Prints PASS/FAIL lines; exit 1 if anything failed.
set -u
LT=$(cd "$(dirname "$0")" && pwd); MT=$(cd "$LT/.." && pwd); SRC="$MT/pipeline"
W=${1:-$(mktemp -d "${TMPDIR:-/tmp}/poc_e2e.XXXXXX")}
. "$SRC/common/versions.env"
SEL=${SELECTED_RAW:?set SELECTED_RAW to a folder with Q_MASK/ and Q_RAW/ (recorded Qwen3-32B trajectories)}
PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); echo "  PASS $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
t() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1"; fi; }
export PYTHONPYCACHEPREFIX="$W/pyc"

echo "== 1. Step 5 build in Docker"
J5="$W/job5"; RAWD="$W/raw"; mkdir -p "$J5" "$RAWD/ct_qwen_masking" "$RAWD/ct_qwen_raw"
cp "$SRC/05_poc/"*.py "$SRC/05_poc/build.sh" "$SRC/05_poc/$PARTNER_TAR" "$J5/"; cp -R "$SRC/05_poc/patches" "$SRC/common" "$J5/"
cp "$SEL/Q_MASK/"*.traj "$RAWD/ct_qwen_masking/"; cp "$SEL/Q_RAW/"*.traj "$RAWD/ct_qwen_raw/"
docker run --rm -v "$J5:/job" -v "$RAWD:/rawdata:ro" -w /job -e POC_LOCAL_RAW=/rawdata -e POC_CASE_GREP=pytest python:3.11-slim \
  bash -c 'apt-get update -qq >/dev/null && apt-get install -y -qq git >/dev/null 2>&1; bash build.sh >/dev/null 2>&1; echo exit=$?' | tail -1
t "build.sh finished and made poc_inputs.tgz" "test -s '$J5/poc_inputs.tgz' && grep -q 'CHECKPOINT 5-poc-build.*finished' '$J5/checkpoints.txt'"
t "the FreshLog code was unpacked unchanged and both patches applied" "grep -q 'fm (patched: 01_replay_fidelity.patch 02_precheck_older_versions_only.patch' '$J5/build_report.txt'"
t "the detector ran on all 60 local Qwen trajectories" "grep -q 'stale events detected' '$J5/checkpoints.txt'"
t "every build stage left a checkpoint (fetch/copy, detect, screen, fidelity, build, pack)" \
  "for k in 'datasets fetched' 'stale events detected' 'cases picked' 'original-code fidelity' 'requests built' 'poc_inputs.tgz'; do grep -q \"CHECKPOINT.*\$k\" '$J5/checkpoints.txt' || exit 1; done"
mkdir -p "$W/in" && tar -xzf "$J5/poc_inputs.tgz" -C "$W/in"
t "3 pytest cases built, every one ok" "[ \$(grep -c '\"ok\": true' '$W/in/poc/build_status.jsonl') -eq 3 ]"
t "all 3 are valid stale moments (failed text absent from the current file, present in an older version)" \
  "[ \$(grep -c '\"valid_stale\": true' '$W/in/poc/build_status.jsonl') -eq 3 ]"
t "pytest-7982 t=61 (21/28 windows with the unpatched replay) rebuilds 28/28 with the patches" \
  "grep 'pytest-7982' '$W/in/poc/build_status.jsonl' | grep -q '\"target_matched\": 28, \"target_views\": 28'"
t "patched replay rebuilds every target window of the valid cases" \
  "python3 -c \"import json,sys; r=[json.loads(x) for x in open('$W/in/poc/build_status.jsonl')]; v=[x for x in r if x['stale_check']['valid_stale']]; sys.exit(0 if v and all(x['fidelity']['target_matched']==x['fidelity']['target_views'] for x in v) else 1)\""
t "original-code fidelity was recorded for comparison" "grep -q 'target file views matched' '$W/in/poc/fidelity_original.txt'"
t "every valid case has a B1 request (FreshLog has a message for it)" "[ \$(ls '$W/in/poc/requests/' | grep -c '_B1.json') -eq 3 ]"
t "the replay left no worktrees behind (disk)" "! ls '$J5/fm/data/poc_worktrees' 2>/dev/null | grep -q ."

echo "== 2. Step 6 sample.sh with the fake vLLM"
J6="$W/job6"; M="$J6/pack/$MODEL_DIRNAME"; mkdir -p "$M"
cp "$SRC/06_poc_sample/sample.sh" "$SRC/06_poc_sample/poc_sample.py" "$J5/poc_inputs.tgz" "$SRC/05_poc/$PARTNER_TAR" "$J6/"; cp -R "$SRC/common" "$J6/"
{ head -1 "$SRC/02_model/$MODEL_MANIFEST"; grep -v '^#' "$SRC/02_model/$MODEL_MANIFEST" | while IFS="$(printf '\t')" read -r n s h; do
  printf 'dummy %s\n' "$n" > "$M/$n"; printf '%s\t%s\t-\n' "$n" "$(wc -c < "$M/$n" | tr -d ' ')"; done; } > "$J6/$MODEL_MANIFEST"
(. "$SRC/common/lib.sh"; pack_dir "$M" "$J6/$MODEL_TAR_NAME") && rm -rf "$J6/pack"
t "sample.sh shard 1/1 exits 0" "env PATH='$LT/fakebin:$PATH' PYTHONPATH='$LT/fake_vllm' CUDA_VISIBLE_DEVICES=GPU-8ca65bdc-4208-329a-d93f-6b9a4013e7ef POC_N=3 POC_WORKERS=8 VLLM_START_TIMEOUT=60 bash '$J6/sample.sh' 1 1"
mkdir -p "$W/raw_out" && tar -xzf "$J6/poc_raw_1.tgz" -C "$W/raw_out" 2>/dev/null
t "all 3 valid cases sampled in all 10 conditions, 3 samples each" \
  "[ \$(ls '$W/raw_out/raw/' | grep -c '\.jsonl\$') -eq 30 ] && [ \$(cat '$W/raw_out/raw/'*.jsonl | wc -l) -eq 90 ]"
t "sample.sh checkpoints cover every stage" "for k in 'model unpacked' 'POC inputs' 'GPU check passed' 'vLLM ready' 'sampling done' finished; do grep -q \"CHECKPOINT.*\$k\" '$J6/checkpoints.txt' || exit 1; done"

echo "== 3. report"
t "poc_report.py scores with the FreshLog score.py and writes the report" \
  "python3 '$MT/tools/poc_report.py' --inputs '$J5/poc_inputs.tgz' --raw '$J6/poc_raw_1.tgz' --out '$W/report' && grep -q 'main analysis: 3' '$W/report/report.md' && [ \$(wc -l < '$W/report/samples.csv') -eq 91 ]"
python3 - "$W" <<'EOF'
import json, os, sys
W = sys.argv[1]
st = json.load(open(f"{W}/in/poc/state_S1-pytest-6197-qwen_raw-22.json"))
cur = next(l for l in st["current"].split("\n") if l.strip())
d = f"{W}/raw_synth/raw"; os.makedirs(d, exist_ok=True)
rec = lambda i, n, a: {"sample": i, "seed": i, "trace": [{"content": "", "tool_calls": [{"name": n, "arguments": json.dumps(a)}], "finish_reason": "tool_calls", "usage": {}}]}
recs = [rec(0, "edit", {"search": "changedir = .", "replace": "x"}), rec(1, "edit", {"search": cur, "replace": cur + " "}),
        rec(2, "open", {"path": "tox.ini"}), rec(3, "submit", {})]
open(f"{d}/S1-pytest-6197-qwen_raw-22_B0.jsonl", "w").write("\n".join(json.dumps(r) for r in recs) + "\n")
EOF
t "scoring: hand-made answers land in stale_repeat / fresh_edit / refresh / other (the FreshLog score.py)" \
  "python3 '$MT/tools/poc_report.py' --inputs '$J5/poc_inputs.tgz' --raw '$W/raw_synth' --out '$W/report_synth' && [ \"\$(awk -F, 'NR>1{print \$5}' '$W/report_synth/samples.csv' | tr '\n' ' ')\" = 'stale_repeat fresh_edit refresh other ' ]"
echo "== POC e2e: $PASS passed, $FAIL failed   (work folder: $W)"
[ "$FAIL" -eq 0 ]
