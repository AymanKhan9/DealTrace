#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .cache/bench6
exec 8>.cache/benchmark.lock
flock -n 8 || { echo "Another benchmark holds the lock" >&2; exit 75; }
(( $(awk '/^MemAvailable:/ {print int($2/1024)}' /proc/meminfo) >= 3584 )) || { echo "Not enough available RAM"; exit 75; }
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=1 RAYON_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false LLAMA_ARG_CACHE_RAM=0
module=$1; shift
exec systemd-run --user --scope --collect --quiet -p MemoryHigh=1800M -p MemoryMax=2500M -p MemorySwapMax=128M -- .venv/bin/python -u -m "dealtrace.bench6.$module" "$@"
