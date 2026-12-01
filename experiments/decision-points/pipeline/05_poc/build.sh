#!/bin/bash
# Step 5. CPU job in a container (build.sub). It builds every POC request with the FreshLog code. No model calls.
#   1. unpack the FreshLog code at commit 33dd8b3 (exact snapshot) and apply our patches (patches/*.patch)
#   2. its pipeline: fstale fetch (full public datasets, 2,500 trajectories) -> fstale full (stale events)
#   3. pick cases: our poc_screen.py (its rules, any dataset/repo) for Qwen and Gemini, plus the case files that come with it
#   4. its replay fidelity check with the ORIGINAL code (for the report: what the patches changed)
#   5. build all requests with the PATCHED code (poc_build_cases.py)
#   6. pack everything the GPU jobs need into poc_inputs.tgz
# The replay runs recorded shell commands; inside this container they only reach the job's own folder.
set -uo pipefail
export COPYFILE_DISABLE=1   # a Mac tar (local tests) must not add ._ metadata files to archives
cd "$(dirname "$0")" || exit 1
: > checkpoints.txt
. common/versions.env
. common/lib.sh
export HOME="$PWD" PYTHONUSERBASE="$PWD/.pyuser" TIKTOKEN_CACHE_DIR="$PWD/.tiktoken" PIP_DISABLE_PIP_VERSION_CHECK=1
export PATH="$PYTHONUSERBASE/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
TOOLS="$PWD"
MAX_TOKENS=${POC_MAX_TOKENS:-50000}

main() {
  job_header "5-poc-build"
  ckpt "start"
  python3 --version; git --version || die "git is missing in this container"
  pip install --user -q pyyaml==6.0.3 tiktoken==0.14.0 || die "pip install failed"
  ckpt "python packages installed (its requirements.txt: pyyaml 6.0.3, tiktoken 0.14.0; boto3 not needed)"

  [ "$(sha256_of "$PARTNER_TAR" | cut -c1-16)" = "$PARTNER_TAR_SHA256_16" ] || die "$PARTNER_TAR checksum differs"
  mkdir -p fm fm_orig && tar -xf "$PARTNER_TAR" -C fm && tar -xf "$PARTNER_TAR" -C fm_orig
  for p in patches/*.patch; do (cd fm && git apply "$TOOLS/$p") || die "patch $p does not apply"; done
  ckpt "FreshLog code @ $PARTNER_COMMIT unpacked twice: fm (patched: $(ls patches | tr '\n' ' ')) and fm_orig (unchanged)"

  cd fm || exit 1
  IFS=, read -r -a DS <<< "$POC_DATASETS"
  if [ -n "${POC_LOCAL_RAW:-}" ]; then   # local tests only: use trajectories already on disk instead of downloading
    mkdir -p data && cp -R "$POC_LOCAL_RAW" data/raw || die "cannot copy $POC_LOCAL_RAW"
  else
    # fstale fetch writes data/raw/<dataset>.tar.gz before it creates any folder: in a fresh copy that fails with
    # "No such file or directory: data/raw/ct_masking.tar.gz.part" (found in a local Docker test, 2026-11-06)
    mkdir -p data/raw
    python3 -m fstale fetch "${DS[@]}" || die "fstale fetch failed"
  fi
  ckpt "datasets fetched: $(for d in "${DS[@]}"; do printf '%s=%s ' "$d" "$(find data/raw/$d -name '*.traj' | wc -l)"; done)"
  python3 -m fstale full --shard 1/1 --datasets "$POC_DATASETS" | tail -8 || die "the detector failed"
  ckpt "stale events detected: $(wc -l < out/shard_1_of_1/stale.jsonl) lines in stale.jsonl"

  python3 "$TOOLS/poc_screen.py" --datasets ct_qwen_masking,ct_qwen_raw --per-type 0 --max-tokens "$MAX_TOKENS" --out "$TOOLS/cases_qwen.yaml"
  python3 "$TOOLS/poc_screen.py" --datasets ct_masking,ct_summary,ct_raw --per-type 0 --max-tokens "$MAX_TOKENS" --out "$TOOLS/cases_gemini.yaml"
  python3 "$TOOLS/poc_merge_cases.py" "$TOOLS/cases_all.yaml" poc/cases.yaml poc/cases_flashlite.yaml poc/candidates.yaml \
          poc/candidates2.yaml "$TOOLS/cases_qwen.yaml" "$TOOLS/cases_gemini.yaml" || die "merging case files failed"
  if [ -n "${POC_CASE_GREP:-}" ]; then   # local tests only: keep the cases whose id matches
    python3 -c "import re,sys,yaml; c=yaml.safe_load(open(sys.argv[1])); yaml.safe_dump([x for x in c if re.search(sys.argv[2], x['id'])], open(sys.argv[1],'w'), sort_keys=False, width=200)" \
      "$TOOLS/cases_all.yaml" "$POC_CASE_GREP"
  fi
  NC=$(grep -c '^- id:' "$TOOLS/cases_all.yaml")
  ckpt "cases picked: $NC (max recorded prompt $MAX_TOKENS tokens)"

  # the replay fidelity check, ORIGINAL code, one case at a time (an error in one case must not stop the rest)
  cd "$TOOLS/fm_orig" && ln -s "$TOOLS/fm/data" data && mkdir -p out
  : > "$TOOLS/fidelity_original.txt"
  grep '^- id:' "$TOOLS/cases_all.yaml" | sed 's/^- id: //' | while read -r cid; do
    POC_CASES="$TOOLS/cases_all.yaml" timeout 600 python3 -m poc.replay --check --case "$cid" >> "$TOOLS/fidelity_original.txt" 2>&1 \
      || echo "== $cid ERROR (exit $?)" >> "$TOOLS/fidelity_original.txt"
    rm -rf "data/poc_worktrees/$cid"
    for r in data/repos/*/; do [ -d "$r" ] && git -C "$r" worktree prune 2>/dev/null; done
  done
  ckpt "original-code fidelity checked for $(grep -c '^== ' "$TOOLS/fidelity_original.txt") cases"

  cd "$TOOLS/fm" || exit 1
  POC_CASES="$TOOLS/cases_all.yaml" python3 "$TOOLS/poc_build_cases.py" | tail -400
  OK=$(grep -c '"ok": true' out/poc/build_status.jsonl); VALID=$(grep -c '"valid_stale": true' out/poc/build_status.jsonl)
  ckpt "requests built with the patched code: $OK of $NC cases ok, $VALID valid stale moments"

  cd "$TOOLS" || exit 1
  cp fm/out/shard_1_of_1/stale.jsonl fm/out/shard_1_of_1/summary.jsonl fm/out/poc/ 2>/dev/null
  cp cases_*.yaml fidelity_original.txt fm/out/poc/
  (cd fm/poc && sha256sum replay.py experiment.py) > fm/out/poc/patched_source_sha256.txt
  tar -czf poc_inputs.tgz -C fm/out poc || die "packing failed"
  ckpt "poc_inputs.tgz: $(file_size poc_inputs.tgz) bytes"
  [ "$(file_size poc_inputs.tgz)" -lt 1000000000 ] || log "WARNING: over 1 GB; CHTC wants such files in /staging."
  rm -rf fm fm_orig .pyuser .tiktoken
  ckpt "finished"
}

main 2>&1 | tee build_report.txt
exit "${PIPESTATUS[0]}"
