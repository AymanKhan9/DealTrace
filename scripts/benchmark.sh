#!/usr/bin/env bash
# For unattended local runs. Retry a partial run, never rerun a completed one.
set -eu
cd "$(dirname "$0")/.."
if [[ ${DEALTRACE_GUARDED:-} != 1 ]]; then
  exec bash scripts/resources.sh run bash scripts/benchmark.sh "$@"
fi
for attempt in 1 2 3; do
  if make eval VERSION=v1; then
    exec make verify
  fi
  if test -f results/test/run.json && grep -q '"finished":' results/test/run.json; then
    echo "Inference finished, check scoring with make replay."
    exit 1
  fi
  if [ "$attempt" -lt 3 ]; then sleep 20; fi
done
exit 1
