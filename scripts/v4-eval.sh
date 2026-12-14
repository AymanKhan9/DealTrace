#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${DEALTRACE_GUARDED:-} != 1 ]]; then
    exec bash scripts/resources.sh run bash scripts/v4-eval.sh "$@"
fi
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
mkdir -p .cache/v4
stage() {
    echo "$(date -Is) $1"
    echo "$1" > .cache/v4/stage.tmp
    mv .cache/v4/stage.tmp .cache/v4/stage
}
trap 'stage failed' ERR
snapshot=$(.venv/bin/python scripts/v2_snapshot.py)
echo "V4 archive $snapshot"
cd "$snapshot"
stage training
.venv/bin/python -um dealtrace.v4.run fit
if [[ ! -f results/v4-dev/freeze.json ]]; then
    stage database
    bash scripts/resources.sh database v2
fi
stage validation
.venv/bin/python -um dealtrace.v4.run dev
if [[ ${1:-all} == dev ]]; then
    stage validated
    exit 0
fi
bash scripts/resources.sh release
shopt -s nullglob
checkpoints=(results/v4-test/retrieved/*.json)
if [[ ! -f results/v4-test/retrieval.json && ${#checkpoints[@]} -ne 257 ]]; then
    stage encoding
    .venv/bin/python -um dealtrace.v4.run warm
    bash scripts/resources.sh database v2
fi
stage retrieval
.venv/bin/python -um dealtrace.timeqa_score test
bash scripts/resources.sh release
stage generation
bash scripts/resources.sh generate .venv/bin/python -um dealtrace.timeqa_score generate
stage complete
