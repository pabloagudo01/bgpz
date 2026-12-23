#!/usr/bin/env python3
"""Full speed + peak-RSS benchmark for bgpz v1 vs stock codecs (single thread).

Measures encode and decode wall time, MB/s (raw bytes / 1e6 / s), and peak RSS
via /usr/bin/time on Linux/macOS. Decode output goes to the null device so the
benchmark measures codec CPU/memory rather than 1.26 GB temp-file I/O; bit-exact
SHA-256 restoration is verified separately (tests/real_slice.py, verify.py).

Usage: python3 scripts/bench_speed_memory.py [--corpus work/bgp] [--out benchmarks/speed_memory.tsv]
Prerequisite: raw dumps fetched by scripts/fetch_corpora.sh, and ./bin/bgpz built.
"""
import argparse
import os
import platform
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATASETS = [
    ("rv6", "rv6_rib.20261020.1400"),
    ("rrc26", "ris_rrc26_latest-bview.mrt"),
    ("rv4", "rv4_rib.20261020.1400"),
]
# name, encode argv prefix, decode argv prefix; stdout of encode/decode goes to file/DEVNULL
CODECS = [
    ("gzip-9", ["gzip", "-9", "-c"], ["gzip", "-dc"]),
    ("bzip2-9", ["bzip2", "-9", "-c"], ["bzip2", "-dc"]),
    ("zstd-3", ["zstd", "-3", "-T1", "-q", "-f", "-c"], ["zstd", "-d", "-T1", "-q", "-c"]),
    ("zstd-19", ["zstd", "-19", "-T1", "-q", "-f", "-c"], ["zstd", "-d", "-T1", "-q", "-c"]),
    ("xz-9e", ["xz", "-9e", "-T1", "-c"], ["xz", "-d", "-T1", "-c"]),
    ("bgpz-v1", None, None),
]


def parse_time(stderr, system):
    if system == "Darwin":
        m = re.search(r"^\s*([0-9.]+)\s+real\b", stderr, re.M)
        r = re.search(r"^\s*(\d+)\s+maximum resident set size", stderr, re.M)
        elapsed = float(m.group(1)) if m else None
        rss = int(r.group(1)) if r else None
    else:
        m = re.search(r"Elapsed \(wall clock\) time.*?:\s*([0-9:.]+)\s*$", stderr, re.M)
        r = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", stderr)
        elapsed = None
        if m:
            parts = [float(x) for x in m.group(1).split(":")]
            if len(parts) == 2:
                elapsed = parts[0] * 60 + parts[1]
            elif len(parts) == 3:
                elapsed = parts[0] * 3600 + parts[1] * 60 + parts[2]
        rss = int(r.group(1)) * 1024 if r else None
    if elapsed is None or rss is None:
        raise RuntimeError("could not parse /usr/bin/time output: " + stderr[-500:])
    return elapsed, rss


def measure(cmd, stdout_path, system):
    if system == "Darwin":
        full = ["nice", "-n", "15", "/usr/bin/time", "-l"] + cmd
    else:
        full = ["nice", "-n", "15", "/usr/bin/time", "-v"] + cmd
    env = os.environ.copy()
    env.update({
        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
        "LC_ALL": "C",
    })
    if stdout_path is None:
        out = subprocess.DEVNULL
        f = None
    else:
        f = open(stdout_path, "wb")
        out = f
    try:
        p = subprocess.run(full, stdout=out, stderr=subprocess.PIPE, env=env)
    finally:
        if f is not None:
            f.close()
    err = p.stderr.decode("utf-8", "replace")
    if p.returncode != 0:
        raise RuntimeError(f"command failed rc={p.returncode}: {' '.join(cmd)}\n{err[-1000:]}")
    return parse_time(err, system)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=os.environ.get("BGPZ_CORPUS", os.path.join(ROOT, "work", "bgp")))
    ap.add_argument("--out", default=os.path.join(ROOT, "benchmarks", "speed_memory.tsv"))
    ap.add_argument("--datasets", default="rv6,rrc26,rv4")
    args = ap.parse_args()
    system = platform.system()
    if system not in ("Darwin", "Linux"):
        sys.exit("this benchmark harness supports macOS and Linux /usr/bin/time")
    corpus = os.path.abspath(args.corpus)
    binp = os.path.join(ROOT, "bin", "bgpz")
    if os.path.exists(binp + ".exe"):
        binp += ".exe"
    if not os.path.exists(binp):
        sys.exit(f"missing {binp}; run ./build.sh first")
    devnull = os.devnull
    tmpdir = tempfile.mkdtemp(prefix="bgpz_bench_")
    rows = []
    wanted = set(args.datasets.split(","))
    try:
        for ds, fn in DATASETS:
            if ds not in wanted:
                continue
            raw = os.path.join(corpus, fn)
            if not os.path.exists(raw):
                sys.exit(f"missing corpus {raw}; run scripts/fetch_corpora.sh")
            raw_bytes = os.path.getsize(raw)
            for name, enc_cmd, dec_cmd in CODECS:
                enc_path = os.path.join(tmpdir, "encoded.bin")
                if os.path.exists(enc_path):
                    os.unlink(enc_path)
                if name == "bgpz-v1":
                    enc_argv = [binp, "c", raw, enc_path]
                    enc_out = None
                    dec_argv = [binp, "d", enc_path, devnull]
                    dec_out = None
                else:
                    enc_argv = enc_cmd + [raw]
                    enc_out = enc_path
                    dec_argv = dec_cmd + [enc_path]
                    dec_out = devnull
                t0 = time.time()
                enc_s, enc_rss = measure(enc_argv, enc_out, system)
                comp_bytes = os.path.getsize(enc_path)
                dec_s, dec_rss = measure(dec_argv, dec_out, system)
                row = {
                    "dataset": ds, "codec": name, "raw_bytes": raw_bytes,
                    "archive_bytes": comp_bytes,
                    "ratio": raw_bytes / comp_bytes,
                    "encode_s": enc_s, "encode_mb_s": raw_bytes / 1e6 / enc_s,
                    "encode_rss_bytes": enc_rss,
                    "decode_s": dec_s, "decode_mb_s": raw_bytes / 1e6 / dec_s,
                    "decode_rss_bytes": dec_rss,
                }
                rows.append(row)
                print(f"{ds:5s} {name:8s} ratio={row['ratio']:6.2f} "
                      f"enc={row['encode_s']:7.2f}s {row['encode_mb_s']:7.1f}MB/s {enc_rss/1048576:7.1f}MiB | "
                      f"dec={row['decode_s']:7.2f}s {row['decode_mb_s']:7.1f}MB/s {dec_rss/1048576:7.1f}MiB",
                      file=sys.stderr, flush=True)
                os.unlink(enc_path)
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        cols = ["dataset", "codec", "raw_bytes", "archive_bytes", "ratio",
                "encode_s", "encode_mb_s", "encode_rss_bytes",
                "decode_s", "decode_mb_s", "decode_rss_bytes"]
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join([
                r["dataset"], r["codec"], str(r["raw_bytes"]), str(r["archive_bytes"]),
                f"{r['ratio']:.4f}", f"{r['encode_s']:.2f}", f"{r['encode_mb_s']:.2f}",
                str(r["encode_rss_bytes"]), f"{r['decode_s']:.2f}",
                f"{r['decode_mb_s']:.2f}", str(r["decode_rss_bytes"]),
            ]) + "\n")
    print(f"wrote {args.out} ({len(rows)} rows)", file=sys.stderr)


if __name__ == "__main__":
    main()
