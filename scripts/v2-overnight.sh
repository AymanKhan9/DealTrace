#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${DEALTRACE_GUARDED:-} != 1 ]]; then
  exec bash scripts/resources.sh run bash scripts/v2-overnight.sh "$@"
fi
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
mkdir -p .cache
exec 9>.cache/v2-night.lock
flock -n 9 || exit 1
stage() {
  echo "$(date -Is) $*"
  printf '%s\n' "$1" > .cache/v2-stage.tmp
  mv .cache/v2-stage.tmp .cache/v2-stage
}
trap 'stage failed "Check the last error above"' ERR
retry() {
  for attempt in 1 2 3; do
    if "$@"; then return 0; fi
    if [ "$attempt" = 3 ]; then return 1; fi
    echo "Attempt $attempt interrupted, resuming in 20 seconds."
    sleep 20
  done
}
stage setup
make setup v2-db
snapshot=$(.venv/bin/python scripts/v2_snapshot.py)
echo "Running from $snapshot"
cd "$snapshot"
stage validation
retry bash scripts/v2-job.sh evaluate dev
stage validation-check
retry .venv/bin/python -um dealtrace.official results/v2-dev
stage test
retry bash scripts/v2-job.sh evaluate test
bash scripts/resources.sh release
stage test-check
retry .venv/bin/python -um dealtrace.official results/v2-test
stage generative
retry bash scripts/resources.sh generate .venv/bin/python -um dealtrace.generate_v2 --split test --per-category 2
stage complete
