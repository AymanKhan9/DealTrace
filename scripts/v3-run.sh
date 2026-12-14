#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${DEALTRACE_GUARDED:-} != 1 ]]; then
  exec bash scripts/resources.sh run bash scripts/v3-run.sh "$@"
fi
mkdir -p .cache
exec 9>.cache/v3-job.lock
flock -n 9 || exit 1
stage() {
  printf '%s %s\n' "$(date -Is)" "$1"
  printf '%s\n' "$1" > .cache/v3-stage.tmp
  mv .cache/v3-stage.tmp .cache/v3-stage
}
trap 'stage failed' ERR
retry() {
  local attempt
  for attempt in 1 2 3; do
    if "$@"; then return 0; fi
    if [ "$attempt" = 3 ]; then return 1; fi
    sleep 20
  done
}
stage setup
make setup v2-db
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
snapshot=$(.venv/bin/python scripts/v2_snapshot.py)
echo "V3 snapshot $snapshot"
cd "$snapshot"
stage validation
retry bash scripts/v3-job.sh dev
stage validation-check
retry .venv/bin/python -um dealtrace.official results/v3-dev
stage test
retry bash scripts/v3-job.sh test
bash scripts/resources.sh release
stage test-check
retry .venv/bin/python -um dealtrace.official results/v3-test
.venv/bin/python -m dealtrace.report v3
stage complete
