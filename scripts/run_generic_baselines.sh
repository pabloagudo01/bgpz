#!/bin/sh
# Full-file generic baselines for rv6, rrc26, rv4 (single-thread, nice 19).
# Writes benchmarks/baselines/reproduced_baselines.tsv; outputs are deleted
# after each measurement to bound disk use.
set -u
cd "$(dirname "$0")/.."
CORPUS=work/bgp
OUT=benchmarks/baselines/reproduced_baselines.tsv
mkdir -p benchmarks/baselines
TMP="${TMPDIR:-/tmp}/bgpz_baseline.out"
printf 'dataset\tcodec\traw_bytes\tcomp_bytes\tratio\tseconds\n' > "$OUT"

now() { python3 -c 'import time;print(time.time())'; }

run_one() {
  ds=$1; file=$2; raw=$(stat -f%z "$file")
  for codec in gzip-9 bzip2-9 zstd-19 xz-9e; do
    s=$(now)
    case $codec in
      gzip-9)  nice -n 19 env OMP_NUM_THREADS=1 gzip -9 -c "$file" > "$TMP" 2>/dev/null ;;
      bzip2-9) nice -n 19 env OMP_NUM_THREADS=1 bzip2 -9 -c "$file" > "$TMP" 2>/dev/null ;;
      zstd-19) nice -n 19 env OMP_NUM_THREADS=1 zstd -19 -T1 -q -f -c "$file" > "$TMP" 2>/dev/null ;;
      xz-9e)   nice -n 19 env OMP_NUM_THREADS=1 xz -9e -T1 -c "$file" > "$TMP" 2>/dev/null ;;
    esac
    rc=$?
    e=$(now)
    c=$(stat -f%z "$TMP")
    rm -f "$TMP"
    if [ "$rc" -ne 0 ]; then echo "$ds $codec FAILED rc=$rc" >&2; continue; fi
    printf '%s\t%s\t%s\t%s\t%.4f\t%.2f\n' "$ds" "$codec" "$raw" "$c" "$(python3 -c "print($raw/$c)")" "$(python3 -c "print($e-$s)")" >> "$OUT"
    echo "$ds $codec $c" >&2
  done
}

run_one rv6 "$CORPUS/rv6_rib.20261020.1400"
run_one rrc26 "$CORPUS/ris_rrc26_latest-bview.mrt"
run_one rv4 "$CORPUS/rv4_rib.20261020.1400"
echo "wrote $OUT"
