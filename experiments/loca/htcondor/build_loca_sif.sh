#!/bin/bash
# Run INSIDE the interactive build job (condor_submit -i build_loca.sub), never on the access point:
#     bash build_loca_sif.sh
# Builds the LOCA-bench container from loca.def, checks inside it that every piece LOCA needs is there and pinned,
# and moves it into /staging with `mv`, the method CHTC's Apptainer guide gives for build jobs.
# Safe to re-run: a .sif already in /staging is checked, not rebuilt. To rebuild, change LOCA_SIF_NAME (common/loca.env
# AND loca.sub.inc): osdf:/// caches can keep serving an old file under the same name (CHTC file-transfer guide).
# Writes loca_build_report.txt and loca_build_info.txt (versions, pip freeze, npm list) here; they come back on `exit`.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE" || exit 1
. common/versions.env
. common/loca.env
. common/lib.sh
REPORT="$HERE/loca_build_report.txt"
INFO="$HERE/loca_build_info.txt"
STAGING_DIR=${STAGING_DIR:-$(sed -n 's/^STAGING_DIR *= *//p' site.sub.inc 2>/dev/null)}
export APPTAINER_CACHEDIR="$HERE/.apt_cache" APPTAINER_TMPDIR="$HERE/.apt_tmp"

cleanup() {   # never leave a multi-GB .sif or cache in the job folder: HTCondor would copy it back to /home
  rm -rf "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR" "$HERE/$LOCA_SIF_NAME"
}
trap cleanup EXIT

inside() {   # inside SIF COMMAND...: run a command in the container, with a throwaway HOME
  "$APT" exec --cleanenv --env HOME=/tmp "$@"
}

check_loca() {   # check_loca SIF -> 0 if every piece is present and pinned
  local sif=$1 bad=0 got
  got=$(inside "$sif" bash -c 'cd /opt/loca && git rev-parse HEAD' 2>/dev/null | tail -1)
  log "LOCA commit inside: $got (pinned: $LOCA_COMMIT)"
  [ "$got" = "$LOCA_COMMIT" ] || { log "FAIL: wrong LOCA commit"; bad=1; }
  inside "$sif" loca --help > /dev/null 2>&1 && log "loca --help: ok" || { log "FAIL: loca --help"; bad=1; }
  inside "$sif" python -c "import gem, fastmcp, tiktoken, mcp; print('main env imports ok, python', __import__('sys').version.split()[0], 'fastmcp', fastmcp.__version__, 'mcp', getattr(mcp, '__version__', '?'))" \
    || { log "FAIL: main environment imports"; bad=1; }
  inside "$sif" /opt/loca/mcp_convert/.venv/bin/python -c "import sys, mcp, pandas; print('mcp_convert env ok, python', sys.version.split()[0])" \
    || { log "FAIL: mcp_convert environment"; bad=1; }
  for b in /opt/node/bin/node /opt/node/bin/mcp-server-filesystem /opt/node/bin/mcp-server-memory \
           /opt/uv-tools/bin/cli-mcp-server /opt/uv-tools/bin/pdf-tools-mcp; do
    inside "$sif" test -x "$b" && log "present: $b" || { log "FAIL: missing $b"; bad=1; }
  done
  for s in npx uvx uv; do   # the launchers must be first on PATH
    got=$(inside "$sif" bash -c "command -v $s" 2>/dev/null | tail -1)
    [ "$got" = "/opt/loca-shims/$s" ] && log "PATH: $s -> $got" || { log "FAIL: $s resolves to '$got', not /opt/loca-shims/$s"; bad=1; }
  done
  inside "$sif" bash -c 'ls /opt/tiktoken-cache | grep -q .' && log "tiktoken encoding cached" || { log "FAIL: tiktoken cache empty"; bad=1; }
  return $bad
}

main() {
  : > checkpoints.txt
  job_header "7-loca-build"
  ckpt "start"
  [ -n "$STAGING_DIR" ] && [ -d "$STAGING_DIR" ] || die "cannot see the /staging folder '$STAGING_DIR' from this build job"
  grep -q "LOCA_COMMIT=$LOCA_COMMIT" loca.def || die "loca.def and common/loca.env name different LOCA commits"
  APT=$(command -v apptainer || command -v singularity || true)
  [ -n "$APT" ] || die "apptainer not found on $(hostname)"
  "$APT" --version
  df -h "$HERE" | tail -1
  local dest="$STAGING_DIR/$LOCA_SIF_NAME" t0 size sha
  if [ -f "$dest" ]; then
    log "already in /staging ($(file_size "$dest") bytes): checking it instead of rebuilding"
    check_loca "$dest" || die "the existing $LOCA_SIF_NAME failed its checks. Give the container a new name and rebuild"
    ckpt "OK (already in /staging and checked): $LOCA_SIF_NAME"
  else
    mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
    t0=$(date +%s)
    ckpt "building $LOCA_SIF_NAME from loca.def"
    if ! "$APT" build "$HERE/$LOCA_SIF_NAME" loca.def; then
      log "plain build failed; trying again with --fakeroot"
      "$APT" build --fakeroot "$HERE/$LOCA_SIF_NAME" loca.def || die "apptainer build failed (see the lines above)"
    fi
    size=$(file_size "$HERE/$LOCA_SIF_NAME")
    ckpt "built in $(( $(date +%s) - t0 )) s, $size bytes"
    [ "$size" -ge 1000000000 ] || log "NOTE: under 1 GB, so CHTC's table says /home instead of /staging. Move it by hand (loca.sub.inc)."
    check_loca "$HERE/$LOCA_SIF_NAME" || die "the new container failed its checks (it was NOT moved to /staging)"
    sha=$(sha256_of "$HERE/$LOCA_SIF_NAME")
    log "sha256 $sha  $LOCA_SIF_NAME"
    mv "$HERE/$LOCA_SIF_NAME" "$STAGING_DIR/.$LOCA_SIF_NAME.part" && mv -f "$STAGING_DIR/.$LOCA_SIF_NAME.part" "$dest" \
      || die "could not move the container into $STAGING_DIR"
    [ "$(file_size "$dest")" = "$size" ] || die "size changed while moving the container"
    ckpt "OK: moved to $dest"
  fi
  {
    echo "# LOCA container build record: $LOCA_SIF_NAME ($(date '+%Y-%m-%d %H:%M %Z'))"
    for f in versions.txt npm_global.txt uv_tools.txt freeze_main.txt freeze_mcp_convert.txt; do
      echo; echo "## $f"; inside "$dest" cat "/opt/loca-build-info/$f"
    done
  } > "$INFO" 2>&1
  ckpt "build record written to loca_build_info.txt ($(wc -l < "$INFO") lines)"
  echo
  echo "################ SUMMARY ################"
  echo "LOCA container in /staging: yes   ($LOCA_SIF_NAME, $(file_size "$dest") bytes)"
  head -8 "$INFO"
  echo "RESULT: LOCA BUILD PASSED"
  echo "Now type:  exit"
}

main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
