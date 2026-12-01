#!/bin/bash
# Local correctness tests for everything in pipeline/, run on your own computer before anything goes to the pool.
#   bash tests/run_all.sh            (about 1-2 min; needs internet for the small download test)
#   bash tests/run_all.sh --docker   (also re-runs the job scripts inside a Linux container; Docker must be running)
# Works on copies in a temp folder; never touches /staging or CHTC.
set -u
LT=$(cd "$(dirname "$0")" && pwd)
MT=$(cd "$LT/.." && pwd)
SRC="$MT/pipeline"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/freshlog_localtest.XXXXXX")
PASS=0; FAIL=0; FAILED=""
ok()   { PASS=$((PASS + 1)); printf '  \033[32mPASS\033[0m %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); FAILED="$FAILED\n  - $1"; printf '  \033[31mFAIL\033[0m %s\n' "$1"; }
step() { printf '\n== %s\n' "$1"; }
check() { local name=$1; shift; if "$@" > "$TMP/last.log" 2>&1; then ok "$name"; else bad "$name"; sed 's/^/       | /' "$TMP/last.log" | tail -25; fi; }
export PYTHONPYCACHEPREFIX="$TMP/pycache"
. "$SRC/common/versions.env"

step "1. shell syntax (bash -n)"
for f in $(find "$SRC" "$LT" "$MT/tools" -name '*.sh' -o -path '*/fakebin/*' -type f | sort); do check "bash -n ${f#$MT/}" bash -n "$f"; done

step "2. python syntax"
for f in $(find "$SRC" "$LT" "$MT/tools" -name '*.py' | sort); do check "py_compile ${f#$MT/}" python3 -m py_compile "$f"; done

step "3. site.sub.inc (made on your own computer, nothing runs on the access point)"
check "make_site_inc.sh writes site.sub.inc for a NetID" bash -c "NETID=bbadger OUT='$TMP/site.sub.inc' bash '$MT/tools/make_site_inc.sh' >/dev/null"
check "osdf URL for the vLLM .sif" grep -q "^VLLM_SIF_URL = osdf:///chtc/staging/b/bbadger/$VLLM_SIF_NAME\$" "$TMP/site.sub.inc"
check "file URL for the model tar" grep -q "^MODEL_TAR_URL = file:///staging/b/bbadger/$MODEL_TAR_NAME\$" "$TMP/site.sub.inc"
check "make_site_inc.sh stops when NETID is not set" bash -c "! env -u NETID OUT='$TMP/none.inc' bash '$MT/tools/make_site_inc.sh' 2>/dev/null"

check "common/VERSION matches the current code (stamp_version.sh was run)" bash "$MT/tools/stamp_version.sh" --check

step "4. submit files (offline lint, on a copy that has the test site.sub.inc)"
LINT="$TMP/lint_pipeline"; cp -R "$SRC" "$LINT"; cp "$TMP/site.sub.inc" "$LINT/site.sub.inc"
for f in $(find "$LINT" -name '*.sub' | sort); do check "lint pipeline${f#$LINT}" python3 "$LT/lint_submit.py" "$f"; done
check "lint catches a broken submit file" bash -c "printf 'universe = container\nexecutable = nope.sh\nrequest_gpus = 1\n' > '$TMP/broken.sub'; ! python3 '$LT/lint_submit.py' '$TMP/broken.sub'"
check "lint catches an inline '#' comment" bash -c "printf 'executable = /bin/sh\nlog = a\noutput = b\nerror = c\nrequest_cpus = 1 # one\nrequest_memory = 1GB\nrequest_disk = 1GB\nqueue\n' > '$TMP/inline.sub'; ! python3 '$LT/lint_submit.py' '$TMP/inline.sub'"

step "5. smoke_client.py against the mock vLLM server (which runs vLLM 0.8.5's own parser logic)"
FX="$SRC/04_smoke/fixtures"; SC="$SRC/04_smoke/smoke_client.py"
newport() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
PORT=$(newport); python3 "$LT/mock_openai_server.py" --port "$PORT" > "$TMP/mock.log" 2>&1 & MOCK=$!
PORT_R1=$(newport); python3 "$LT/mock_openai_server.py" --port "$PORT_R1" --reasoning-parser deepseek_r1 > "$TMP/mock_r1.log" 2>&1 & MOCK_R1=$!
sleep 1
check "full mode passes against a server without the reasoning parser" python3 "$SC" --mode full --base-url "http://127.0.0.1:$PORT/v1" \
      --model Qwen/Qwen3-32B --fixtures "$FX" --out "$TMP/smoke_mock.json" --concurrency 4
check "full mode FAILS against the authors' deepseek_r1 parser (the real vLLM 0.8.5 problem is reproduced)" bash -c "! python3 '$SC' --mode full --base-url http://127.0.0.1:$PORT_R1/v1 --model Qwen/Qwen3-32B --fixtures '$FX' --out '$TMP/r1_full.json' --concurrency 2; python3 -c \"import json,sys; c=json.load(open('$TMP/r1_full.json'))['critical_failures']; sys.exit(0 if set(c)=={'T2_plain_chat_no_thinking','T4_step0_tool_calls'} else 1)\""
check "authors mode measures it: thinking off -> 0 tool calls, text in reasoning_content; thinking on -> tool calls" bash -c "python3 '$SC' --mode authors --base-url http://127.0.0.1:$PORT_R1/v1 --model Qwen/Qwen3-32B --fixtures '$FX' --out '$TMP/r1_authors.json' && python3 -c \"import json,sys; v=json.load(open('$TMP/r1_authors.json'))['verdict']; sys.exit(0 if (v['thinking_off_tool_calls_returned'],v['thinking_off_text_in_reasoning_content'],v['thinking_on_tool_calls_returned'])==('0/2','2/2','2/2') else 1)\""
check "smoke_client FAILS on wrong model name" bash -c "! python3 '$SC' --base-url http://127.0.0.1:$PORT/v1 --model wrong/name --fixtures '$FX' --out '$TMP/x.json' --concurrency 2"
kill $MOCK $MOCK_R1 2>/dev/null; wait $MOCK $MOCK_R1 2>/dev/null
check "smoke_client FAILS when no server" bash -c "! python3 '$SC' --base-url http://127.0.0.1:$PORT/v1 --model Qwen/Qwen3-32B --fixtures '$FX' --out '$TMP/y.json' --concurrency 1 --samples 1"

step "6. smoke.sh end-to-end in a fake job folder (fake vllm command, dummy weights packed as the real tar)"
make_smoke_job() {   # make_smoke_job DIR [SKIPFILE]: a folder laid out like HTCondor's scratch dir for smoke.sub
  local J=$1 skip=${2:-} M; mkdir -p "$J"; M="$J/pack/$MODEL_DIRNAME"; mkdir -p "$M"
  cp "$SRC/04_smoke/smoke.sh" "$SRC/04_smoke/smoke_client.py" "$J/"
  cp -R "$SRC/04_smoke/fixtures" "$SRC/common" "$J/"
  { head -1 "$SRC/02_model/$MODEL_MANIFEST"
    grep -v '^#' "$SRC/02_model/$MODEL_MANIFEST" | while IFS="$(printf '\t')" read -r n s h; do
      printf 'dummy %s\n' "$n" > "$M/$n"; printf '%s\t%s\t-\n' "$n" "$(wc -c < "$M/$n" | tr -d ' ')"; done
  } > "$J/$MODEL_MANIFEST"
  [ -n "$skip" ] && rm -f "$M/$skip"
  (. "$SRC/common/lib.sh"; pack_dir "$M" "$J/$MODEL_TAR_NAME") && rm -rf "$J/pack"
}
JOB="$TMP/job_smoke"; make_smoke_job "$JOB"
CHTC_GPU="GPU-8ca65bdc-4208-329a-d93f-6b9a4013e7ef"   # the exact form HTCondor gives a job's GPU
FAKEPY="$LT/fake_vllm"   # vLLM 0.8.5's real device_id_to_physical_device_id + a fake NVML
check "the fake mirrors the vLLM 0.8.5 container: NO top-level pynvml, only vllm.third_party.pynvml (run 3)" bash -c "! PYTHONPATH='$FAKEPY' python3 -c 'import pynvml' 2>/dev/null && PYTHONPATH='$FAKEPY' python3 -c 'from vllm.utils import import_pynvml; import_pynvml()'"
check "nvml_util mem reads the job's GPU via vLLM's NVML copy WITHOUT importing the vllm package" bash -c "[ \"\$(FAKE_VLLM_INIT_FORBIDDEN=1 CUDA_VISIBLE_DEVICES=$CHTC_GPU PYTHONPATH='$FAKEPY' python3 '$SRC/common/nvml_util.py' mem)\" = 0 ]"
check "nvml_util loads vLLM 0.8.5's REAL vendored pynvml.py (run 4's KeyError is fixed); on a Mac it stops only at the missing driver" bash -c "out=\$(PYTHONPATH='$LT/real_vllm085' CUDA_VISIBLE_DEVICES=$CHTC_GPU python3 '$SRC/common/nvml_util.py' mem 2>&1); echo \"\$out\" | tail -1; echo \"\$out\" | grep -q 'NVMLError_LibraryNotFound' && ! echo \"\$out\" | grep -q KeyError"
check "smoke.sh stops in seconds, with the reader's error, if GPU memory cannot be read" bash -c "J='$TMP/job_memfail'; mkdir -p \$J; cp '$SRC/04_smoke/smoke.sh' '$SRC/04_smoke/smoke_client.py' '$SRC/02_model/$MODEL_MANIFEST' \$J/; cp -R '$SRC/04_smoke/fixtures' '$SRC/common' \$J/; ! env PATH='$LT/fakebin:$PATH' PYTHONPATH='$FAKEPY' CUDA_VISIBLE_DEVICES=$CHTC_GPU FAKE_NVML_FAIL_MEM=1 bash \$J/smoke.sh preflight && grep -q 'cannot read this GPU.s memory use: .*NVML_ERROR_NO_PERMISSION' \$J/preflight_report.txt && ! grep -q 'Phase A: starting' \$J/checkpoints.txt"
check "pyfix: without it, vLLM 0.8.5's code crashes on HTCondor's GPU UUID (reproduces run 2)" bash -c "CUDA_VISIBLE_DEVICES=$CHTC_GPU PYTHONPATH='$FAKEPY' python3 -c 'from vllm.platforms import current_platform as p; p.get_device_capability(0)' 2>&1 | grep -q 'invalid literal for int'"
check "pyfix: with it, vLLM's code maps the UUID to the same GPU (index 3 in the fake NVML)" bash -c "[ \"\$(CUDA_VISIBLE_DEVICES=$CHTC_GPU PYTHONPATH='$SRC/common/pyfix:$FAKEPY' python3 -c 'from vllm.platforms.cuda import device_id_to_physical_device_id as d; print(d(0))' 2>/dev/null)\" = 3 ]"
check "pyfix: also active in a spawned child process (how vLLM starts its engine)" env CUDA_VISIBLE_DEVICES=$CHTC_GPU PYTHONPATH="$SRC/common/pyfix:$FAKEPY" python3 "$LT/pyfix_spawn_check.py"
check "pyfix: plain integer CUDA_VISIBLE_DEVICES is unchanged" bash -c "[ \"\$(CUDA_VISIBLE_DEVICES=2 PYTHONPATH='$SRC/common/pyfix:$FAKEPY' python3 -c 'from vllm.platforms.cuda import device_id_to_physical_device_id as d; print(d(0))' 2>/dev/null)\" = 2 ]"
check "pyfix: never changes CUDA_VISIBLE_DEVICES" bash -c "[ \"\$(CUDA_VISIBLE_DEVICES=$CHTC_GPU PYTHONPATH='$SRC/common/pyfix:$FAKEPY' python3 -c 'import os; from vllm.platforms import current_platform as p; p.get_device_name(0); print(os.environ[\"CUDA_VISIBLE_DEVICES\"])' 2>/dev/null)\" = $CHTC_GPU ]"
check "smoke.sh exits 0 with fake vLLM and HTCondor's GPU UUID" env PATH="$LT/fakebin:$PATH" PYTHONPATH="$FAKEPY" CUDA_VISIBLE_DEVICES=$CHTC_GPU VLLM_START_TIMEOUT=60 SMOKE_ARGS="--concurrency 2 --samples 2" bash "$JOB/smoke.sh"
check "GPU check and GPU-memory reader also work with old bytes-only NVML" bash -c ". '$SRC/common/versions.env'; . '$SRC/common/lib.sh'; export PATH=/usr/bin:/bin FAKE_NVML_BYTES=1 CUDA_VISIBLE_DEVICES=$CHTC_GPU PYTHONPATH='$SRC/common/pyfix:$FAKEPY'; check_vllm_gpu && [ \"\$(gpu_mem_used_mib)\" = 0 ]"
check "smoke.sh's GPU check passed and named the assigned GPU" bash -c "grep -q \"vLLM's GPU is the one HTCondor assigned: yes\" '$JOB/smoke_report.txt' && grep -q 'CHECKPOINT.*GPU check passed' '$JOB/checkpoints.txt'"
check "smoke.sh unpacked the tar and deleted it" bash -c "test -f '$JOB/$MODEL_DIRNAME/model-00017-of-00017.safetensors' && test ! -f '$JOB/$MODEL_TAR_NAME'"
check "Phase A used the authors' exact flags (with deepseek_r1)" grep -q -- "--enable-reasoning --reasoning-parser deepseek_r1" "$JOB/vllm_authors_flags.log"
check "Phase B used the same flags minus the reasoning parser" bash -c "grep -q -- '--rope-scaling' '$JOB/vllm.log' && ! grep -q -- '--reasoning-parser' '$JOB/vllm.log'"
check "smoke.sh wrote CHECKPOINT lines for every stage" bash -c "for k in unpacking 'Phase A: vLLM ready' 'Phase A: vLLM stopped' 'Phase B: vLLM ready' 'Phase B: checks done' finished; do grep -q \"CHECKPOINT.*\$k\" '$JOB/checkpoints.txt' || { echo missing \$k; exit 1; }; done"
check "Phase A verdict recorded (thinking off -> no tool calls)" python3 -c "import json,sys; v=json.load(open('$JOB/smoke_authors_flags.json'))['verdict']; sys.exit(0 if v['thinking_off_tool_calls_returned']=='0/2' else 1)"
check "smoke_report.json has no critical failures" python3 -c "import json,sys; r=json.load(open('$JOB/smoke_report.json')); sys.exit(1 if r['critical_failures'] else 0)"
check "no vLLM process left behind" bash -c "! pgrep -f 'mock_openai_server.py --port' >/dev/null"
make_smoke_job "$TMP/job_smoke_missing" model-00005-of-00017.safetensors
check "smoke.sh FAILS when the tar lacks a weight file" bash -c "! env PATH='$LT/fakebin:$PATH' VLLM_START_TIMEOUT=30 bash '$TMP/job_smoke_missing/smoke.sh'"
make_smoke_job "$TMP/job_smoke_nofix"
check "smoke.sh stops at the GPU check (in seconds, before starting vLLM) if the UUID fix is off" bash -c "! env PATH='$LT/fakebin:$PATH' PYTHONPATH='$FAKEPY' CUDA_VISIBLE_DEVICES=$CHTC_GPU FRESHLOG_PYFIX=0 bash '$TMP/job_smoke_nofix/smoke.sh' && grep -q 'invalid literal for int' '$TMP/job_smoke_nofix/smoke_report.txt' && ! grep -q 'Phase A: starting' '$TMP/job_smoke_nofix/checkpoints.txt'"
JP="$TMP/job_preflight"; mkdir -p "$JP"; cp "$SRC/04_smoke/smoke.sh" "$SRC/04_smoke/smoke_client.py" "$SRC/02_model/$MODEL_MANIFEST" "$JP/"; cp -R "$SRC/04_smoke/fixtures" "$SRC/common" "$JP/"
check "preflight mode: real download of the 7 small files (sha256), both phases start with --load-format dummy" env PATH="$LT/fakebin:$PATH" PYTHONPATH="$FAKEPY" CUDA_VISIBLE_DEVICES=$CHTC_GPU VLLM_START_TIMEOUT=60 bash "$JP/smoke.sh" preflight
check "preflight passed P1/P2 in both phases and used dummy weights" bash -c "grep -c 'PREFLIGHT PASSED' '$JP/preflight_report.txt' | grep -q 2 && grep -q -- '--load-format dummy' '$JP/vllm_preflight_A.log' && grep -q -- '--load-format dummy' '$JP/vllm_preflight_B.log' && grep -q 'CHECKPOINT.*finished' '$JP/checkpoints.txt'"

step "7. model.sh: real download of 3 small files, checksum verification, one tar out, nothing written elsewhere"
JM="$TMP/job_model"; mkdir -p "$JM"; cp "$SRC/02_model/model.sh" "$SRC/02_model/$MODEL_MANIFEST" "$JM/"; cp -R "$SRC/common" "$JM/"
FILES=config.json,generation_config.json,tokenizer.json
check "download + verify (TAR=0)" bash -c "cd '$JM' && ONLY=$FILES TAR=0 bash model.sh"
check "tokenizer.json present with the right size" bash -c "[ \$(wc -c < '$JM/model_dl/$MODEL_DIRNAME/tokenizer.json') -eq \$(grep '^tokenizer.json' '$SRC/02_model/$MODEL_MANIFEST' | cut -f2) ]"
python3 -c "p='$JM/model_dl/$MODEL_DIRNAME/tokenizer.json'; b=bytearray(open(p,'rb').read()); b[100]^=1; open(p,'wb').write(b)"
check "corrupted file is detected (non-zero exit)" bash -c "cd '$JM' && ! ONLY=tokenizer.json TAR=0 bash model.sh"
check "re-run repairs it and packs ONE tar" bash -c "cd '$JM' && ONLY=$FILES bash model.sh && tail -1 model_report.txt | grep -q DONE"
check "the tar holds the model folder with VERIFIED.txt" bash -c "tar -tf '$JM/$MODEL_TAR_NAME' | grep -q '^$MODEL_DIRNAME/tokenizer.json\$' && tar -tf '$JM/$MODEL_TAR_NAME' | grep -q VERIFIED.txt"
check "the job folder has only the tar + report as outputs (no .part left)" bash -c "! ls '$JM' | grep -q '\.part\$'"
check "model.sh wrote CHECKPOINT lines (download, pack, finished)" bash -c "[ \$(grep -c CHECKPOINT '$JM/checkpoints.txt') -ge 4 ]"
check "the job header prints the code version" grep -q "code version:   $(cut -d' ' -f1 "$SRC/common/VERSION")" "$JM/model_report.txt"
check "verify mode: the packed tar matches the manifest (one pass, no unpacking)" bash -c "cd '$JM' && ONLY=$FILES bash model.sh verify && grep -q 'ALL FILES OK' verify_report.txt && test ! -f '$JM/$MODEL_TAR_NAME'"
(cd "$JM" && ONLY=$FILES bash model.sh >/dev/null 2>&1)   # pack it again for the corruption test
python3 - "$JM/$MODEL_TAR_NAME" <<'PYEOF'
import sys
p = sys.argv[1]; b = bytearray(open(p, "rb").read()); i = b.find(b'"model_type"'); b[i + 1] ^= 1; open(p, "wb").write(b)
PYEOF
check "verify mode FAILS on a tar with one flipped byte in config.json (all 24 files now carry a sha256)" bash -c "cd '$JM' && ! ONLY=$FILES bash model.sh verify"

step "8. probe.sh runs to the end on this machine (no Apptainer or GPU here)"
mkdir -p "$TMP/job_probe"; cp "$SRC/03_probe/probe.sh" "$TMP/job_probe/"; cp -R "$SRC/common" "$TMP/job_probe/"
check "probe.sh writes a report with a SUMMARY" bash -c "cd '$TMP/job_probe' && bash probe.sh >/dev/null 2>&1; grep -q 'SUMMARY' probe_report.txt && grep -q 'apptainer on the machine' probe_report.txt"
JQ="$TMP/job_probe_apt"; mkdir -p "$JQ/bin" "$JQ/tb"; cp "$SRC/03_probe/probe.sh" "$JQ/"; cp -R "$SRC/common" "$JQ/"
(cd "$JQ/tb" && git init -q && echo x > setup.cfg && git add setup.cfg && git -c user.email=t@t -c user.name=t commit -qm init)
touch "$JQ/$VLLM_SIF_NAME" "$JQ/$SWEB_SIF_NAME"
cat > "$JQ/bin/apptainer" <<APTEOF
#!/bin/bash
# fake: "exec [opts] SIF cmd..." runs cmd here, with /testbed mapped to a small git repo
case "\$1" in
  --version) echo "apptainer version fake" ;;
  overlay) touch "\${@: -1}" ;;
  exec) shift; while [ "\${1#--}" != "\$1" ]; do case "\$1" in --overlay|--bind) shift ;; esac; shift; done; shift
        args=(); for a in "\$@"; do args+=("\${a//\/testbed/$JQ/tb}"); done; exec "\${args[@]}" ;;
esac
APTEOF
printf '#!/bin/bash\necho "dd: closing output file: No space left on device" >&2\nexit 1\n' > "$JQ/bin/dd"
chmod +x "$JQ/bin/apptainer" "$JQ/bin/dd"
check "probe: a dd failure INSIDE the container's bash is reported as NO (run 2's false 'yes' is fixed)" bash -c "cd '$JQ' && PATH='$JQ/bin:$PATH' bash probe.sh >/dev/null 2>&1; grep -q '300 MB in writable-tmpfs:      NO' probe_report.txt && grep -q 'edit /testbed (writable-tmpfs): yes' probe_report.txt"
check "probe.sh wrote CHECKPOINT lines and a job header" bash -c "[ \$(grep -c CHECKPOINT '$TMP/job_probe/checkpoints.txt') -ge 4 ] && grep -q 'job header: 3-probe' '$TMP/job_probe/probe_report.txt'"

step "9. build_sifs.sh logic with a fake apptainer (no real build here)"
JB="$TMP/job_build"; mkdir -p "$JB/bin" "$TMP/staging/b/bbadger"; cp "$SRC/01_build/build_sifs.sh" "$TMP/site.sub.inc" "$JB/"; cp -R "$SRC/common" "$JB/"
cat > "$JB/bin/apptainer" <<EOF
#!/bin/bash
case "\$1" in
  --version) echo "apptainer version 1.3.fake" ;;
  build) head -c 1100000000 /dev/zero > "\$2" 2>/dev/null || dd if=/dev/zero of="\$2" bs=1m count=1050 2>/dev/null; echo "INFO: Build complete: \$2" ;;
  exec) shift; f=\$1; shift
        case "\$*" in *vllm*) echo "$VLLM_EXPECTED_VERSION 2.6.0+cu124 12.4 4.51.3" ;;
                      *rev-parse*) echo "$SWEB_COMMIT" ;; *) echo "python 3.9 astropy 4.3" ;; esac ;;
esac
EOF
chmod +x "$JB/bin/apptainer"
check "build_sifs.sh builds, checks and moves both .sif files" bash -c "cd '$JB' && PATH='$JB/bin:$PATH' STAGING_DIR='$TMP/staging/b/bbadger' bash build_sifs.sh >/dev/null 2>&1; test -f '$TMP/staging/b/bbadger/$VLLM_SIF_NAME' && test -f '$TMP/staging/b/bbadger/$SWEB_SIF_NAME'"
check "no multi-GB file left in the job folder (it would be copied back to /home)" bash -c "! ls '$JB' | grep -q '\.sif'"
check "build_sifs.sh wrote CHECKPOINT lines" bash -c "grep -q 'CHECKPOINT 1-build' '$JB/checkpoints.txt'"
check "a second run checks instead of rebuilding" bash -c "cd '$JB' && PATH='$JB/bin:$PATH' STAGING_DIR='$TMP/staging/b/bbadger' bash build_sifs.sh >/dev/null 2>&1; [ \$(grep -c 'checking it instead of rebuilding' build_report.txt) -eq 2 ]"
rm -f "$TMP/staging/b/bbadger/"*.sif

if [ "${1:-}" = "--docker" ]; then
  step "10. the same job scripts inside Linux (Docker, python:3.11-slim = GNU tools, no curl)"
  if docker info > /dev/null 2>&1; then
    check "probe.sh in Linux" docker run --rm -v "$TMP/job_probe:/job" -w /job python:3.11-slim \
          bash -c "bash probe.sh > /dev/null 2>&1; grep -q SUMMARY probe_report.txt && grep 'internet' probe_report.txt"
    make_smoke_job "$TMP/job_smoke_linux"
    check "smoke.sh in Linux (fake vLLM, GNU tar, HTCondor's GPU UUID)" docker run --rm -v "$TMP/job_smoke_linux:/job" -v "$LT:/lt:ro" -w /job \
          -e PATH="/lt/fakebin:/usr/local/bin:/usr/bin:/bin" -e PYTHONPATH=/lt/fake_vllm -e CUDA_VISIBLE_DEVICES=$CHTC_GPU \
          -e VLLM_START_TIMEOUT=60 -e SMOKE_ARGS="--concurrency 2 --samples 2" python:3.11-slim bash smoke.sh
    JPL="$TMP/job_preflight_linux"; mkdir -p "$JPL"; cp "$SRC/04_smoke/smoke.sh" "$SRC/04_smoke/smoke_client.py" "$SRC/02_model/$MODEL_MANIFEST" "$JPL/"; cp -R "$SRC/04_smoke/fixtures" "$SRC/common" "$JPL/"
    check "preflight in Linux (no procps, no nvidia-smi: like the vLLM container)" docker run --rm -v "$JPL:/job" -v "$LT:/lt:ro" -w /job \
          -e PATH="/lt/fakebin:/usr/local/bin:/usr/bin:/bin" -e PYTHONPATH=/lt/fake_vllm -e CUDA_VISIBLE_DEVICES=$CHTC_GPU \
          -e VLLM_START_TIMEOUT=60 python:3.11-slim bash smoke.sh preflight
    mkdir -p "$TMP/pack_linux/d/$MODEL_DIRNAME"; echo x > "$TMP/pack_linux/d/$MODEL_DIRNAME/a"; cp -R "$SRC/common" "$TMP/pack_linux/"
    check "pack_dir with GNU tar removes files as it packs (disk stays ~1x)" docker run --rm -v "$TMP/pack_linux:/w" -w /w python:3.11-slim \
          bash -c ". common/versions.env; . common/lib.sh; pack_dir d/$MODEL_DIRNAME out.tar && tar -tf out.tar | grep -q '$MODEL_DIRNAME/a' && test ! -e d/$MODEL_DIRNAME"
    step "11. POC chain end to end (build in Docker, sample with the fake vLLM, report)"
    check "poc_e2e.sh: all checks pass" bash "$LT/poc_e2e.sh" "$TMP/poc_e2e"
  else
    bad "Docker is not running (start Docker Desktop, then re-run with --docker)"
  fi
fi

printf '\n== RESULT: %d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ] || printf "failed:$FAILED\n"
echo "(temp files: $TMP)"
[ "$FAIL" -eq 0 ]
