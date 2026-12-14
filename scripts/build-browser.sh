#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .cache
exec 8>.cache/benchmark.lock
flock -n 8 || { echo "DealTrace is busy. Stop the other job before packaging." >&2; exit 75; }
bash scripts/resources.sh app env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m dealtrace.nda.portable
bash scripts/resources.sh app npm --prefix web run portable
bash scripts/resources.sh app .venv/bin/python -m pytest -q tests/test_personal.py
for dir in web/dist/browser web/public/browser; do
  mkdir -p "$dir"
  for name in index.html dealtrace-personal.zip; do
    cp "results/dealtrace-browser/$name" "$dir/.$name.tmp"
    mv "$dir/.$name.tmp" "$dir/$name"
  done
done
