#!/bin/sh
# Build, run the test suite, fetch public corpora, and run the full speed/RAM benchmark.
# One-line reproduction entry point for the README.
set -eu
cd "$(dirname "$0")/.."
nice -n 15 ./build.sh
nice -n 15 python3 tests/adversarial.py
nice -n 15 python3 tests/fuzz.py
nice -n 15 python3 tests/real_slice.py
sh scripts/fetch_corpora.sh
nice -n 15 env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python3 scripts/bench_speed_memory.py
