#!/bin/bash
# Step 14 (before the A6 pilot): can a job build its own task image from Docker Hub, and how long does it take?
#   images.sh [N]   CPU job (images.sub). For the first N (default 3) instances of pilot_images.tsv (the A6 pilot list,
#                   tag v1 pinned by digest), one after another:
#                     1. Docker Hub pull limit before the pull (HEAD on the manifest; a HEAD does not count as a pull)
#                     2. apptainer build of the .sif from docker:// with no cache (a cold build, as in a pilot job)
#                     3. checks: /testbed exists, its HEAD is the dataset's base_commit, /root/.bashrc activates testbed
#                     4. SWE-bench grading of the GOLD patch with --fakeroot --no-home (the G0.3 setup). This gold run is
#                        also the instance's exclusion list (gold-failing tests; F2P failures leave the resolve rate)
#                   Records per instance: build time, .sif size, pull errors / rate-limit replies, grading time.
# Writes images_report.txt (send it first), images_timing.tsv and images_out.tgz. Each .sif is deleted after its
# instance (only its size and sha256 are kept), so the job never holds more than one image.
set -uo pipefail
export COPYFILE_DISABLE=1
cd "${_CONDOR_SCRATCH_DIR:-$PWD}" || exit 1
SCR=$PWD
N=${1:-3}
. common/versions.env
. common/agent.env
. common/lib.sh
REPORT="$SCR/images_report.txt"; OUT="$SCR/images"; WORK="$SCR/work"; TIMING="$SCR/images_timing.tsv"
mkdir -p "$OUT" "$WORK" "$SCR/.ahome"
: > checkpoints.txt
touch "$REPORT" images_out.tgz "$TIMING"
export APPTAINER_CACHEDIR="$SCR/.apt_cache" APPTAINER_TMPDIR="$SCR/.apt_tmp"
mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
APT=$(command -v apptainer || command -v singularity || true)
ASIF="$SCR/$AGENT_SIF_NAME"
DATA=/opt/data/swebench_verified.parquet
LOCALS=127.0.0.1,localhost
export no_proxy="$LOCALS${no_proxy:+,$no_proxy}" NO_PROXY="$LOCALS${NO_PROXY:+,$NO_PROXY}"
GATE=()
gate() { GATE+=("$1"); log "GATE $1"; }

agent() {   # agent CMD...: run inside the agent .sif (no host env)
  "$APT" exec --cleanenv --bind "$SCR" --pwd "$SCR" --home "$SCR/.ahome" \
    --env no_proxy="$no_proxy" --env NO_PROXY="$NO_PROXY" --env PYTHONDONTWRITEBYTECODE=1 "$ASIF" "$@"
}
ROOTFLAG="--fakeroot"
tsk() {   # tsk SIF OVERLAY CMD...: the task image as in G0.3 (root, the image's own /root, no host env)
  local sif=$1 ov=$2; shift 2
  # shellcheck disable=SC2086
  "$APT" exec $ROOTFLAG --no-home --overlay "$ov" --cleanenv --bind "$WORK:/work" --pwd /testbed "$sif" "$@"
}
new_overlay() {
  rm -f "$1"
  # shellcheck disable=SC2086
  "$APT" overlay create --size 4096 $ROOTFLAG "$1" >/dev/null 2>&1 || "$APT" overlay create --size 4096 "$1"
}

hub_limit() {   # hub_limit IMAGE_REF -> "limit=... remaining=... source=..." from a HEAD on the manifest (not a pull)
  "$PY" - "$1" <<'PYEOF'
import json, sys, urllib.request, urllib.error
ref = sys.argv[1].replace("docker://", "")
repo, digest = ref.split("@")
try:
    tok = json.load(urllib.request.urlopen(
        f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull", timeout=30))["token"]
    req = urllib.request.Request(f"https://registry-1.docker.io/v2/{repo}/manifests/{digest}", method="HEAD", headers={
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json, "
                  "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.index.v1+json"})
    try:
        r = urllib.request.urlopen(req, timeout=30); code, h = r.status, r.headers
    except urllib.error.HTTPError as e:
        code, h = e.code, e.headers
    print(f"HTTP {code} limit={h.get('ratelimit-limit')} remaining={h.get('ratelimit-remaining')} "
          f"source={h.get('docker-ratelimit-source')}")
except Exception as e:
    print(f"could not query Docker Hub: {type(e).__name__}: {e}")
PYEOF
}

one_instance() {   # one_instance IID IMAGE_REF COMPRESSED_GB
  local iid=$1 ref=$2 gb=$3 sif="$SCR/task_$1.sif" ov="$SCR/ov_gold.img" t0 t_build rc size sha base head bashrc
  local t_apply t_eval t_grade line lim_before lim_after
  ckpt "$iid: build from $ref"
  lim_before=$(hub_limit "$ref"); log "$iid: Docker Hub before pull: $lim_before"
  t0=$(date +%s)
  "$APT" build --disable-cache "$sif" "$ref" > "$OUT/build_$iid.log" 2>&1
  rc=$?; t_build=$(( $(date +%s) - t0 ))
  lim_after=$(hub_limit "$ref"); log "$iid: Docker Hub after pull: $lim_after"
  if [ $rc != 0 ] || [ ! -s "$sif" ]; then
    gate "$iid: BUILD FAILED (exit $rc after ${t_build}s); rate-limit/pull errors: $(grep -ciE 'toomanyrequests|429|rate limit' "$OUT/build_$iid.log")"
    tail -30 "$OUT/build_$iid.log"
    printf '%s\t%s\t%s\tFAILED\t\t\t\t\t\t\n' "$iid" "$gb" "$t_build" >> "$TIMING"
    rm -f "$sif"; return 1
  fi
  size=$(file_size "$sif"); sha=$(sha256_of "$sif")
  log "$iid: built in ${t_build}s, .sif $size bytes, sha256 $sha"
  # checks: /testbed at the dataset's base commit, conda testbed active after /root/.bashrc (no overlay needed)
  base=$(agent /opt/evalenv/bin/python -c "import pandas as pd,sys; d=pd.read_parquet(sys.argv[1]); print(d[d.instance_id==sys.argv[2]].iloc[0].base_commit)" "$DATA" "$iid")
  head=$("$APT" exec --no-home --cleanenv "$sif" git -C /testbed rev-parse HEAD 2>/dev/null)
  bashrc=$("$APT" exec --no-home --cleanenv "$sif" bash -c 'source /root/.bashrc >/dev/null 2>&1; command -v python' 2>/dev/null | tail -1)
  [ "$base" = "$head" ] && log "$iid: /testbed HEAD = base_commit $base" || log "$iid: /testbed HEAD $head != base_commit $base"
  # gold grading, the G0.3 way
  rm -f "$WORK/eval.sh"
  agent /opt/evalenv/bin/python "$SCR/g03_tools.py" evalprep --dataset "$DATA" --instance "$iid" --out "$WORK/eval.sh"
  agent /opt/evalenv/bin/python "$SCR/g03_tools.py" patch --dataset "$DATA" --instance "$iid" --field patch --out "$WORK/gold.diff"
  ckpt "$iid: grading the gold patch"
  t0=$(date +%s)
  new_overlay "$ov" || { gate "$iid: no overlay"; rm -f "$sif"; return 1; }
  tsk "$sif" "$ov" bash -c "cd /testbed && { git apply --verbose /work/gold.diff || git apply --verbose --reject /work/gold.diff \
    || patch --batch --fuzz=5 -p1 -i /work/gold.diff; } && echo G03_PATCH_APPLIED" > "$OUT/apply_gold_$iid.log" 2>&1
  t_apply=$(( $(date +%s) - t0 )); t0=$(date +%s)
  if grep -q G03_PATCH_APPLIED "$OUT/apply_gold_$iid.log"; then
    timeout 3600 "$APT" exec $ROOTFLAG --no-home --overlay "$ov" --cleanenv --bind "$WORK:/work" --pwd /testbed "$sif" \
      /bin/bash /work/eval.sh > "$OUT/test_gold_$iid.log" 2>&1
    log "$iid: eval.sh exit $?"
  else
    echo ">>>>> Patch Apply Failed" > "$OUT/test_gold_$iid.log"
  fi
  t_eval=$(( $(date +%s) - t0 )); t0=$(date +%s)
  rm -f "$ov"
  line=$(agent /opt/evalenv/bin/python "$SCR/g03_tools.py" grade --dataset "$DATA" --instance "$iid" \
    --patch "$WORK/gold.diff" --log "$OUT/test_gold_$iid.log" --label gold --out "$OUT/report_gold_$iid.json" 2>&1 | tail -1)
  t_grade=$(( $(date +%s) - t0 ))
  gate "$iid: build ${t_build}s, .sif $((size / 1000000)) MB (Hub compressed ${gb} GB), HEAD=base_commit $([ "$base" = "$head" ] && echo yes || echo NO), bashrc python $bashrc"
  gate "$iid: gold apply ${t_apply}s, eval ${t_eval}s, grade ${t_grade}s: ${line#grade gold: }"
  gate "$iid: Docker Hub before: $lim_before | after: $lim_after"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$iid" "$gb" "$t_build" "$size" "$sha" "$t_apply" "$t_eval" "$t_grade" \
    "$([ "$base" = "$head" ] && echo yes || echo no)" "$line" >> "$TIMING"
  rm -f "$sif"   # one image at a time
}

pack() {
  rm -f "$SCR"/ov_*.img "$SCR"/task_*.sif
  tar -czf images_out.tgz -C "$SCR" images "$(basename "$TIMING")" 2>/dev/null || true
}

main() {
  job_header "14-images"
  trap 'pack' EXIT
  [ -n "$APT" ] || die "apptainer not found on $(hostname)"
  [ -f "$ASIF" ] || die "missing $ASIF (check transfer_input_files)"
  log "apptainer: $("$APT" --version 2>&1)"
  log "proxy env on this node: $(env | grep -i _proxy= | tr '\n' ' ')"
  log "public IP (Docker Hub limits count per IP): $("$PY" -c 'import urllib.request; print(urllib.request.urlopen("https://api.ipify.org", timeout=15).read().decode())' 2>/dev/null || echo unknown)"
  printf 'instance\thub_compressed_GB\tbuild_s\tsif_bytes\tsif_sha256\tgold_apply_s\tgold_eval_s\tgold_grade_s\thead_is_base_commit\tgold_grade_line\n' > "$TIMING"
  ckpt "start: first $N instances of pilot_images.tsv"
  local t_all iid ref gb
  t_all=$(date +%s)
  while IFS=$'\t' read -r iid ref gb; do
    one_instance "$iid" "$ref" "$gb"
  done < <(grep -v '^#' pilot_images.tsv | head -n "$N")
  gate "total for $N instances: $(( $(date +%s) - t_all ))s"
  echo
  echo "################ 14 images SUMMARY ################"
  printf '%s\n' "${GATE[@]}"
  echo "finished: $(date)"
}

main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
