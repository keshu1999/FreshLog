#!/bin/bash
# Run after changing anything in pipeline/, before copying it to the access point:  bash tools/stamp_version.sh
# Writes pipeline/common/VERSION = "<hash of every file in pipeline/> <date>" (site.sub.inc and .tgz inputs
# are left out of the hash). Every job prints it in its header, so
# each log tells us exactly which code produced it.  --check: exit 1 if VERSION is out of date (used by run_all.sh).
set -eu
MT=$(cd "$(dirname "$0")/.." && pwd)
cd "$MT/pipeline"
hash=$( (find . -type f ! -path ./common/VERSION ! -name site.sub.inc ! -name '*.tgz' ! -name '.DS_Store' ! -path '*/__pycache__/*' ! -name '*.pyc' | LC_ALL=C sort | while read -r f; do
          printf '%s  %s\n' "$(shasum -a 256 "$f" 2>/dev/null | cut -d' ' -f1 || sha256sum "$f" | cut -d' ' -f1)" "$f"; done) \
        | (shasum -a 256 2>/dev/null || sha256sum) | cut -c1-12)
if [ "${1:-}" = "--check" ]; then
  have=$(cut -d' ' -f1 common/VERSION 2>/dev/null || true)
  [ "$have" = "$hash" ] || { echo "common/VERSION is stale ($have != $hash): run bash tools/stamp_version.sh"; exit 1; }
  echo "VERSION up to date: $hash"; exit 0
fi
echo "$hash $(date '+%Y-%m-%d %H:%M')" > common/VERSION
echo "pipeline/common/VERSION = $(cat common/VERSION)"
