#!/bin/bash
# Step 2. Batch job with two modes:
#   model.sh            (model.sub)   1. download Qwen3-32B at the pinned revision from Hugging Face (public, no account)
#                                     2. check every file's size and sha256 against the manifest
#                                     3. pack the folder into ONE uncompressed tar in the job folder
#                                     HTCondor then copies the tar to /staging (transfer_output_remaps).
#   model.sh verify     (verify.sub)  re-check the tar ALREADY in /staging (HTCondor copies it in) in one pass,
#                                     without unpacking. No download, and nothing is written to /staging.
# This script never writes to /staging itself. The tar is not gzipped: safetensors barely compress, and gunzip on
# every GPU job would waste GPU time.
# Progress: every finished file prints a line as it finishes, and CHECKPOINT lines mark the stages
# (condor_tail <job id> shows them live; checkpoints.txt comes back with the job).
# Env (for local tests): WORK (download folder, default ./model_dl), ONLY=a,b (only these files),
#      PARALLEL (default 4), TAR=0 (stop after verifying), REPORT (default ./model_report.txt or ./verify_report.txt)
set -uo pipefail
MODE=${1:-download}
HERE=$(cd "$(dirname "$0")" && pwd)
COMMON=""
for c in "$HERE/common" "$HERE/../common"; do [ -f "$c/lib.sh" ] && COMMON=$c && break; done
[ -n "$COMMON" ] || { echo "ERROR: common/ folder not found next to $0"; exit 1; }
. "$COMMON/versions.env"
. "$COMMON/lib.sh"

MANIFEST="$HERE/$MODEL_MANIFEST"
[ -f "$MANIFEST" ] || { echo "ERROR: manifest $MANIFEST not found"; exit 1; }
WORK="${WORK:-$PWD/model_dl}/$MODEL_DIRNAME"
OUT_TAR="$PWD/$MODEL_TAR_NAME"
if [ "$MODE" = verify ]; then REPORT="${REPORT:-$PWD/verify_report.txt}"; else REPORT="${REPORT:-$PWD/model_report.txt}"; fi
BASE_URL="https://huggingface.co/$MODEL_REPO/resolve/$MODEL_REV"
export WORK BASE_URL
: > "$PWD/checkpoints.txt"

dl_one() {   # dl_one NAME SIZE SHA  -> prints "OK name" or "FAIL name: reason"
  local name=$1 size=$2 sha=$3 f="$WORK/$1" got t0
  t0=$(date +%s)
  mkdir -p "$(dirname "$f")"
  if [ "$(file_size "$f")" != "$size" ]; then
    if [ "$(file_size "$f.part")" != "$size" ]; then
      curl -fsSL --retry 8 --retry-delay 15 $RETRY_ALL -C - -o "$f.part" "$BASE_URL/$name" \
        || { echo "FAIL $name: curl exit $?"; return 0; }
    fi
    mv -f "$f.part" "$f"
  fi
  got=$(file_size "$f")
  [ "$got" = "$size" ] || { echo "FAIL $name: size $got != $size"; return 0; }
  if [ "$sha" != "-" ]; then
    got=$(sha256_of "$f")
    [ "$got" = "$sha" ] || { echo "FAIL $name: sha256 $got != $sha"; rm -f "$f"; return 0; }
  fi
  echo "OK $name ($size bytes, $(( $(date +%s) - t0 )) s)"
}

verify_main() {
  job_header "2-verify"
  ckpt "verify the model tar that HTCondor copied in from /staging"
  [ -f "$OUT_TAR" ] || die "$MODEL_TAR_NAME is not in the job folder (did the file:/// transfer fail?)"
  log "tar: $(file_size "$OUT_TAR") bytes"
  "$PY" "$COMMON/verify_tar.py" "$OUT_TAR" "$MANIFEST" "$MODEL_DIRNAME" ${ONLY:+--only "$ONLY"} \
    || die "the tar in /staging does NOT match the manifest (see BAD/MISSING lines)"
  rm -f "$OUT_TAR"     # never send 65 GB back to /home
  ckpt "verify done"
  log "DONE: the model tar in /staging matches the manifest"
}

download_main() {
  job_header "2-model"
  log "Step 2: model download ($MODEL_REPO @ $MODEL_REV)"
  log "download folder: $WORK"
  command -v curl >/dev/null 2>&1 || die "curl not found on $(hostname)"
  RETRY_ALL=""
  curl --help all 2>/dev/null | grep -q -- '--retry-all-errors' && RETRY_ALL="--retry-all-errors"
  export RETRY_ALL
  mkdir -p "$WORK" || die "cannot create $WORK"

  list="$PWD/.manifest_todo.$$"
  grep -v '^#' "$MANIFEST" | while IFS="$(printf '\t')" read -r name size sha; do
    [ -n "$name" ] || continue
    if [ -n "${ONLY:-}" ]; then case ",$ONLY," in *",$name,"*) ;; *) continue ;; esac; fi
    printf '%s %s %s\n' "$name" "$size" "$sha"
  done > "$list"
  total=$(wc -l < "$list" | tr -d ' ')
  ckpt "start: $total files to fetch and verify, ${PARALLEL:-4} at a time"

  export -f dl_one file_size sha256_of
  t0=$(date +%s)
  results="$PWD/.results.$$"
  xargs -P "${PARALLEL:-4}" -n 3 bash -c 'dl_one "$1" "$2" "$3"' _ < "$list" | tee "$results"
  rm -f "$list"
  nok=$(grep -c '^OK ' "$results" || true)
  grep '^FAIL ' "$results" && true
  rm -f "$results"
  ckpt "downloads finished: $nok/$total verified in $(( $(date +%s) - t0 )) s"
  [ "$nok" -eq "$total" ] || die "$((total - nok)) of $total files failed (see FAIL lines). Re-submit to retry."
  { echo "verified $(date '+%Y-%m-%d %H:%M:%S') on $(hostname)${ONLY:+ (ONLY=$ONLY)}"; cat "$MANIFEST"; } > "$WORK/VERIFIED.txt"
  du -sh "$WORK" 2>/dev/null

  [ "${TAR:-1}" = 0 ] && { log "DONE (verified; TAR=0 so no tar)"; return 0; }
  ckpt "packing the tar"
  pack_dir "$WORK" "$OUT_TAR" || die "packing the tar failed"
  log "tar: $OUT_TAR, $(file_size "$OUT_TAR") bytes"
  ckpt "tar packed; hashing it"
  log "tar sha256 $(sha256_of "$OUT_TAR")"
  tar -tf "$OUT_TAR" | head -30
  ckpt "job script finished; HTCondor now copies the tar to /staging"
  log "DONE: HTCondor now copies $MODEL_TAR_NAME to /staging"
}

if [ "$MODE" = verify ]; then verify_main 2>&1 | tee "$REPORT"; else download_main 2>&1 | tee "$REPORT"; fi
exit "${PIPESTATUS[0]}"
