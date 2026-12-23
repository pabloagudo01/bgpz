#!/usr/bin/env python3
"""Full real-dump bit-exact verifier for bgpz v1.

Requires raw dumps under work/bgp (fetch with scripts/fetch_corpora.sh).
For each dataset: compress with ./bin/bgpz, decompress, and compare restored
SHA-256 + byte count against benchmarks/corpus_manifest.tsv. With --twice,
encode each file twice and require identical archive bytes (determinism for the
linked liblzma build). Archives are written to a temp dir and removed; peak
disk use is one raw-size output file at a time.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "bgpz")
if not os.path.exists(BIN) and os.path.exists(BIN + ".exe"):
    BIN += ".exe"
MANIFEST = os.path.join(ROOT, "benchmarks", "corpus_manifest.tsv")
CORPUS = os.environ.get("BGPZ_CORPUS", os.path.join(ROOT, "work", "bgp"))
FILES = {
    "rv6": "rv6_rib.20261020.1400",
    "rrc26": "ris_rrc26_latest-bview.mrt",
    "rv4": "rv4_rib.20261020.1400",
}


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def run(cmd, timeout=1800):
    p = subprocess.run(["nice", "-n", "15"] + cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--twice", action="store_true", help="encode twice and require identical archive bytes")
    ap.add_argument("--datasets", default="rv6,rrc26,rv4")
    args = ap.parse_args()
    rows = {}
    with open(MANIFEST) as f:
        hdr = f.readline().rstrip("\n").split("\t")
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) == len(hdr):
                rows[p[0]] = dict(zip(hdr, p))
    wanted = args.datasets.split(",")
    tmp = tempfile.mkdtemp(prefix="bgpz_verify_full_")
    ok = True
    try:
        for ds in wanted:
            raw = os.path.join(CORPUS, FILES[ds])
            if not os.path.exists(raw):
                print(f"FAIL {ds}: missing {raw}; run scripts/fetch_corpora.sh")
                ok = False
                continue
            expected = rows[ds]
            arc = os.path.join(tmp, ds + ".bgpz")
            out = os.path.join(tmp, ds + ".mrt")
            for p in (arc, out):
                if os.path.exists(p):
                    os.unlink(p)
            rc, _, err = run([BIN, "c", raw, arc])
            if rc != 0:
                print(f"FAIL {ds}: encode rc={rc} {err[-200:]}")
                ok = False
                continue
            if args.twice:
                arc2 = os.path.join(tmp, ds + ".2.bgpz")
                rc2, _, err2 = run([BIN, "c", raw, arc2])
                if rc2 != 0 or open(arc, "rb").read() != open(arc2, "rb").read():
                    print(f"FAIL {ds}: nondeterministic archive rc={rc2} {err2[-200:]}")
                    ok = False
                    if os.path.exists(arc2):
                        os.unlink(arc2)
                    continue
                os.unlink(arc2)
            rc, _, err = run([BIN, "d", arc, out])
            if rc != 0:
                print(f"FAIL {ds}: decode rc={rc} {err[-200:]}")
                ok = False
                continue
            got_sha = sha_file(out)
            got_bytes = os.path.getsize(out)
            exact = got_sha == expected["raw_sha256"] and got_bytes == int(expected["raw_bytes"])
            print(f"{'PASS' if exact else 'FAIL'} {ds}: raw={got_bytes} sha256={got_sha} archive={os.path.getsize(arc)}")
            if not exact:
                ok = False
            if os.path.exists(out):
                os.unlink(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("ALL OK" if ok else "FAILURES")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
