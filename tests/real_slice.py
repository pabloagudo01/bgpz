#!/usr/bin/env python3
"""Real-data bit-exact CI check: public RouteViews rv6 RIB slice (1.4 MB)."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "bgpz")
if not os.path.exists(BIN) and os.path.exists(BIN + ".exe"):
    BIN += ".exe"
FIXTURE = os.path.join(HERE, "fixtures", "real_rv6_slice.mrt")
EXPECTED_SHA = "a15fb298f0665bd8a484d00eca9f5b38fc7e37811db485cfc581f5e09d105b17"
EXPECTED_BYTES = 1501413
EXPECTED_ARCHIVE_BYTES = 53269


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    return p.returncode, p.stdout, p.stderr


def main():
    assert os.path.getsize(FIXTURE) == EXPECTED_BYTES
    assert sha(FIXTURE) == EXPECTED_SHA
    tmp = tempfile.mkdtemp(prefix="bgpz_real_")
    try:
        a1 = os.path.join(tmp, "a1.bgpz")
        a2 = os.path.join(tmp, "a2.bgpz")
        out = os.path.join(tmp, "out.mrt")
        rc1, _, e1 = run([BIN, "c", FIXTURE, a1])
        rc2, _, e2 = run([BIN, "c", FIXTURE, a2])
        if rc1 != 0 or rc2 != 0:
            print("encode failed", e1[-200:], e2[-200:])
            return 1
        if open(a1, "rb").read() != open(a2, "rb").read():
            print("nondeterministic archive")
            return 1
        if os.path.getsize(a1) != EXPECTED_ARCHIVE_BYTES:
            print("unexpected archive size", os.path.getsize(a1))
            return 1
        rcd, _, ed = run([BIN, "d", a1, out])
        if rcd != 0:
            print("decode failed", ed[-200:])
            return 1
        if sha(out) != EXPECTED_SHA or os.path.getsize(out) != EXPECTED_BYTES:
            print("bit-exact mismatch")
            return 1
        rci, so, _ = run([BIN, "i", a1])
        if rci != 0 or b"bgpz version=1" not in so:
            print("info failed")
            return 1
        print("real slice OK: records=2124 raw=1501413 archive=53269 ratio=28.185 sha256=bit-exact")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
