#!/bin/bash
# Run INSIDE the interactive build job (condor_submit -i build_vllm.sub), never on the access point:
#     bash build_sifs.sh
# Builds two Apptainer .sif files from digest-pinned Docker images, checks that each one really contains what we
# pinned, and moves it into /staging with `mv`, the method CHTC's Apptainer guide gives for build jobs
# ("It is usually easiest to move the container file directly to staging while still in the interactive build job").
#   1. vLLM 0.8.5.post1 (serves Qwen3-32B)      2. one SWE-bench task image (not used by LOCA)
# Safe to re-run: a .sif already in /staging is checked, not rebuilt. Do NOT use FORCE=1 to rebuild under the SAME
# name: osdf:/// caches can keep serving the old copy (CHTC file-transfer guide). Change the name in versions.env instead.
# Writes build_report.txt here; HTCondor returns it to this folder when you type `exit`.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE" || exit 1
. common/versions.env
. common/lib.sh
REPORT="$HERE/build_report.txt"
STAGING_DIR=${STAGING_DIR:-$(sed -n 's/^STAGING_DIR *= *//p' site.sub.inc 2>/dev/null)}
export APPTAINER_CACHEDIR="$HERE/.apt_cache" APPTAINER_TMPDIR="$HERE/.apt_tmp"

cleanup() {   # never leave a multi-GB .sif or cache in the job folder: HTCondor would copy it back to /home
  rm -rf "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR" "$HERE/$VLLM_SIF_NAME" "$HERE/$SWEB_SIF_NAME"
}
trap cleanup EXIT

check_vllm() {   # the .sif has the pinned vLLM (and torch with CUDA)
  local out
  out=$("$APT" exec "$1" python3 -c "import vllm, torch, transformers; print(vllm.__version__, torch.__version__, torch.version.cuda, transformers.__version__)" 2>/dev/null | tail -1)
  log "inside: vllm torch cuda transformers = $out"
  case "$out" in "$VLLM_EXPECTED_VERSION "*) return 0 ;; *) log "expected vllm $VLLM_EXPECTED_VERSION"; return 1 ;; esac
}

check_sweb() {   # the .sif has the task repo at the recorded base commit and a working conda env
  local head
  head=$("$APT" exec "$1" bash -c 'cd /testbed && git rev-parse HEAD' 2>/dev/null | tail -1)
  log "inside: /testbed HEAD = $head (recorded: $SWEB_COMMIT)"
  "$APT" exec "$1" bash -c '/opt/miniconda3/envs/testbed/bin/python -c "import sys, astropy; print(\"python\", sys.version.split()[0], \"astropy\", astropy.__version__)"' 2>&1 | tail -1
  [ "$head" = "$SWEB_COMMIT" ]
}

build_one() {   # build_one NAME DOCKER_URI CHECK_FUNCTION
  local name=$1 uri=$2 check=$3 dest="$STAGING_DIR/$1" t0 size sha
  ckpt "---- $name"
  if [ -f "$dest" ] && [ "${FORCE:-0}" != 1 ]; then
    log "already in /staging ($(file_size "$dest") bytes); checking it instead of rebuilding"
    "$check" "$dest" || { log "FAILED check of the existing file; re-run with FORCE=1 bash build_sifs.sh"; return 1; }
    ckpt "OK (already in /staging and checked): $name"; return 0
  fi
  mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
  t0=$(date +%s)
  "$APT" build "$HERE/$name" "$uri" || { log "FAILED: apptainer build $name"; return 1; }
  rm -rf "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
  size=$(file_size "$HERE/$name")
  ckpt "built $name in $(( $(date +%s) - t0 )) s, $size bytes"
  [ "$size" -ge 1000000000 ] || log "NOTE: under 1 GB, so CHTC's table says it belongs in /home, not /staging. Move it by hand."
  "$check" "$HERE/$name" || { log "FAILED check of the new $name"; return 1; }
  sha=$(sha256_of "$HERE/$name")
  log "sha256 $sha  $name"
  mv "$HERE/$name" "$STAGING_DIR/.$name.part" && mv -f "$STAGING_DIR/.$name.part" "$dest" \
    || { log "FAILED: could not move $name into $STAGING_DIR"; return 1; }
  [ "$(file_size "$dest")" = "$size" ] || { log "FAILED: size changed while moving $name"; return 1; }
  ckpt "OK: moved to $dest"
}

main() {
  : > checkpoints.txt
  job_header "1-build"
  ckpt "start"
  [ -n "$STAGING_DIR" ] && [ -d "$STAGING_DIR" ] || die "cannot see the /staging folder '$STAGING_DIR' from this build job"
  APT=$(command -v apptainer || command -v singularity || true)
  [ -n "$APT" ] || die "apptainer not found on $(hostname)"
  "$APT" --version
  df -h "$HERE" | tail -1
  S1=NO; S2=NO
  build_one "$VLLM_SIF_NAME" "$VLLM_IMAGE" check_vllm && S1=yes
  build_one "$SWEB_SIF_NAME" "$SWEB_IMAGE" check_sweb && S2=yes
  echo
  echo "################ SUMMARY ################"
  echo "vLLM container in /staging:      $S1   ($VLLM_SIF_NAME)"
  echo "SWE-bench container in /staging: $S2   ($SWEB_SIF_NAME)"
  ls -la "$STAGING_DIR"
  echo "Now type:  exit"
  [ "$S1" = yes ] && [ "$S2" = yes ]
}

main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
