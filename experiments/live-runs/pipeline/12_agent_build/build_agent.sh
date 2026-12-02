#!/bin/bash
# Step 12 (G0.3). Run INSIDE the interactive build job (condor_submit -i build.sub), never on the access point:
#     bash build_agent.sh
# Builds the agent .sif from agent.def with the versions pinned in common/agent.env, checks what is inside, and moves
# it into /staging (the method CHTC's Apptainer guide gives for build jobs). 15-40 min (it compiles Python once).
# Safe to re-run: a .sif already in /staging is checked, not rebuilt. To rebuild, change AGENT_SIF_NAME in agent.env.
# Writes build_agent_report.txt here; HTCondor returns it to 12_agent_build/ when you type `exit`.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE" || exit 1
. common/versions.env
. common/agent.env
. common/lib.sh
REPORT="$HERE/build_agent_report.txt"
STAGING_DIR=${STAGING_DIR:-$(sed -n 's/^STAGING_DIR *= *//p' site.sub.inc 2>/dev/null)}
export APPTAINER_CACHEDIR="$HERE/.apt_cache" APPTAINER_TMPDIR="$HERE/.apt_tmp"
SIF="$HERE/$AGENT_SIF_NAME"
cleanup() { rm -rf "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR" "$SIF" "$HERE/py311"; }
trap cleanup EXIT

check_agent() {   # check_agent SIF -> 0 when every pinned piece is inside and runs
  local s=$1 ok=0 out
  out=$("$APT" exec "$s" cat /opt/build-info/fork_commit.txt 2>&1 | tail -1)
  log "fork commit: $out (pinned $FORK_COMMIT)"; [ "$out" = "$FORK_COMMIT" ] || ok=1
  out=$("$APT" exec --cleanenv "$s" /opt/agentenv/bin/python -c "import sweagent, swerex; print(sweagent.__version__, swerex.__version__)" 2>&1 | tail -1)
  log "agent side: sweagent swerex = $out (want 1.0.1 $SWEREX_VERSION)"; [ "$out" = "1.0.1 $SWEREX_VERSION" ] || ok=1
  # information only (the G0.3 env job runs sweagent for real): show what the CLI prints
  out=$("$APT" exec --cleanenv --env HOME=/tmp "$s" /opt/agentenv/bin/sweagent run --help 2>&1)
  log "sweagent run --help (exit-insensitive, info only): $(printf '%s\n' "$out" | grep -c -- '--config') line(s) mention --config; last lines:"
  printf '%s\n' "$out" | tail -8
  out=$("$APT" exec --cleanenv --env HOME=/tmp "$s" /opt/agentenv/bin/python -c "from sweagent.run.run_single import RunSingleConfig; from sweagent.run.run_replay import RunReplay; print('imports ok')" 2>&1 | tail -1)
  log "run_single + run_replay import: $out"; [ "$out" = "imports ok" ] || ok=1
  out=$("$APT" exec --cleanenv "$s" env PYTHONHOME=/opt/standalone/python3.11 LD_LIBRARY_PATH=/opt/standalone/python3.11/lib \
        /opt/standalone/python3.11/bin/python3.11 -c "import sys, swerex; print(sys.version.split()[0], swerex.__version__)" 2>&1 | tail -1)
  log "server side: python swerex = $out (want $STANDALONE_PY_VERSION $SWEREX_VERSION)"; [ "$out" = "$STANDALONE_PY_VERSION $SWEREX_VERSION" ] || ok=1
  out=$("$APT" exec --cleanenv "$s" head -1 /opt/standalone/python3.11/bin/swerex-remote 2>&1)
  log "swerex-remote shebang: $out (want #!/root/python3.11/bin/python3.11)"; [ "$out" = "#!/root/python3.11/bin/python3.11" ] || ok=1
  out=$("$APT" exec --cleanenv "$s" /opt/evalenv/bin/python - <<'EOF' 2>&1 | tail -1
import pandas as pd, swebench
from swebench.harness.test_spec.test_spec import make_test_spec
df = pd.read_parquet("/opt/data/swebench_verified.parquet")
row = df[df.instance_id == "astropy__astropy-7606"].iloc[0].to_dict()
spec = make_test_spec(row)
print(swebench.__version__, len(df), len(spec.eval_script) > 100)
EOF
)
  log "eval side: swebench rows eval_script = $out (want $SWEBENCH_VERSION 500 True)"; [ "$out" = "$SWEBENCH_VERSION 500 True" ] || ok=1
  "$APT" exec "$s" cat /opt/build-info/versions.txt /opt/build-info/data_sha256.txt
  return $ok
}

check_in_task_image() {   # the real use: standalone python bound to /root/python3.11 inside the SWE-bench image
  local tsif="$STAGING_DIR/$SWEB_SIF_NAME" out mode
  [ -f "$tsif" ] || { log "no $SWEB_SIF_NAME in /staging; skipping the in-task-image check"; return 0; }
  rm -rf "$HERE/py311"; "$APT" exec "$1" cp -a /opt/standalone/python3.11 "$HERE/py311" || return 1
  for mode in "--fakeroot" ""; do
    out=$("$APT" exec $mode --cleanenv --env LD_LIBRARY_PATH=/root/python3.11/lib --bind "$HERE/py311:/root/python3.11" \
          "$tsif" /root/python3.11/bin/swerex-remote --version 2>&1 | tail -1)
    log "in the task image (${mode:-no --fakeroot}): swerex-remote --version -> $out"
  done
  return 0   # information only: the G0.3 env job decides which mode the runs use
}

main() {
  : > checkpoints.txt
  job_header "12-agent-build"
  ckpt "start"
  [ -n "$STAGING_DIR" ] && [ -d "$STAGING_DIR" ] || die "cannot see the /staging folder '$STAGING_DIR' from this build job"
  APT=$(command -v apptainer || command -v singularity || true)
  [ -n "$APT" ] || die "apptainer not found on $(hostname)"
  "$APT" --version
  df -h "$HERE" | tail -1
  local dest="$STAGING_DIR/$AGENT_SIF_NAME" t0 size sha
  if [ -f "$dest" ]; then
    log "already in /staging ($(file_size "$dest") bytes); checking it instead of rebuilding"
    check_agent "$dest" || die "FAILED check of the existing $AGENT_SIF_NAME (change AGENT_SIF_NAME in agent.env to rebuild)"
    check_in_task_image "$dest"
    ckpt "OK (already in /staging and checked): $AGENT_SIF_NAME"
  else
    mkdir -p "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
    t0=$(date +%s)
    "$APT" build \
      --build-arg AGENT_BASE_IMAGE="${AGENT_BASE_IMAGE#docker://}" \
      --build-arg FORK_URL="$FORK_URL" --build-arg FORK_COMMIT="$FORK_COMMIT" \
      --build-arg SWEREX_VERSION="$SWEREX_VERSION" --build-arg SWEBENCH_VERSION="$SWEBENCH_VERSION" \
      --build-arg SWEB_VERIFIED_REPO="$SWEB_VERIFIED_REPO" --build-arg SWEB_VERIFIED_REV="$SWEB_VERIFIED_REV" \
      --build-arg STANDALONE_PY_VERSION="$STANDALONE_PY_VERSION" \
      "$SIF" agent.def || die "apptainer build failed (the lines above show which step)"
    rm -rf "$APPTAINER_CACHEDIR" "$APPTAINER_TMPDIR"
    size=$(file_size "$SIF")
    ckpt "built $AGENT_SIF_NAME in $(( $(date +%s) - t0 )) s, $size bytes"
    check_agent "$SIF" || die "FAILED check of the new $AGENT_SIF_NAME"
    check_in_task_image "$SIF"
    sha=$(sha256_of "$SIF")
    log "sha256 $sha  $AGENT_SIF_NAME"
    mv "$SIF" "$STAGING_DIR/.$AGENT_SIF_NAME.part" && mv -f "$STAGING_DIR/.$AGENT_SIF_NAME.part" "$dest" \
      || die "could not move $AGENT_SIF_NAME into $STAGING_DIR"
    [ "$(file_size "$dest")" = "$size" ] || die "size changed while moving $AGENT_SIF_NAME"
    ckpt "OK: moved to $dest"
  fi
  echo
  echo "################ SUMMARY ################"
  echo "agent container in /staging: yes   ($AGENT_SIF_NAME)"
  ls -la "$STAGING_DIR"
  echo "Now type:  exit"
}

main 2>&1 | tee "$REPORT"
exit "${PIPESTATUS[0]}"
