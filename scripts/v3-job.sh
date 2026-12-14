#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
exec .venv/bin/python -um dealtrace.v3.evaluate "$@"
