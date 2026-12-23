#!/usr/bin/env python3
"""Deterministic structured fuzz loop for bgpz v1.

Generates 20,000 MRT records across 200 files (fixed seed), covering valid
TABLE_DUMP_V2 IPv4/IPv6 RIB structures, raw-fallback inner bodies, weird
attribute combinations, boundary prefix lengths, timestamp/sequence spread,
and top-level malformed streams that must fail closed. Every valid file must
roundtrip byte-exactly and deterministically. Tests only; benchmarks are real.
"""
import hashlib
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(os.path.dirname(HERE), "bin", "bgpz")
if not os.path.exists(BIN) and os.path.exists(BIN + ".exe"):
    BIN += ".exe"
SEED = 20261223
N_FILES = 200
RECS_PER_FILE = 100


def be16(v):
    return struct.pack(">H", v & 0xFFFF)


def be32(v):
    return struct.pack(">I", v & 0xFFFFFFFF)


def attr(flags, typ, val):
    if flags & 0x10:
        return bytes([flags, typ]) + be16(len(val)) + val
    if len(val) > 255:
        flags |= 0x10
        return bytes([flags, typ]) + be16(len(val)) + val
    return bytes([flags, typ, len(val)]) + val


def rand_prefix(rng, plen):
    nb = (plen + 7) // 8
    return bytes(rng.randrange(256) for _ in range(nb))


def rand_attrs(rng, v6, plen, pfx):
    attrs = b""
    n = rng.randrange(0, 7)
    for _ in range(n):
        k = rng.randrange(12)
        if k == 0:
            attrs += attr(0x40, 1, bytes([rng.randrange(3)]))
        elif k == 1:
            cnt = rng.randrange(1, 8)
            ases = b"".join(be32(rng.randrange(1, 1 << 32)) for _ in range(cnt))
            attrs += attr(0x40, 2, b"\x02" + bytes([cnt]) + ases)
        elif k == 2:
            attrs += attr(0x80, 4, be32(rng.randrange(1 << 32)))
        elif k == 3:
            attrs += attr(0x40, 3, bytes(rng.randrange(256) for _ in range(4)))
        elif k == 4:
            # type-3 slot with extended-length sometimes
            fl = 0x50 if rng.random() < 0.2 else 0x40
            attrs += attr(fl, 3, bytes(rng.randrange(256) for _ in range(4)))
        elif k == 5:
            # MP_REACH: matching NLRI or different NLRI or empty next hop
            afi = 2 if v6 else 1
            nhl = 16 if v6 else 4
            if rng.random() < 0.15:
                nhl = 0
            nh = bytes(rng.randrange(256) for _ in range(nhl))
            if rng.random() < 0.7:
                nlri = bytes([plen]) + pfx
            else:
                opl = rng.randrange(0, 129 if v6 else 33)
                nlri = bytes([opl]) + rand_prefix(rng, opl)
            val = be16(afi) + bytes([1, nhl]) + nh + bytes([0]) + nlri
            attrs += attr(0x80, 14, val)
        elif k == 6:
            attrs += attr(0xC0, 8, be32(rng.randrange(1 << 32)) + be32(rng.randrange(1 << 32)))
        elif k == 7:
            ln = rng.randrange(0, 4)
            attrs += attr(0x80, 250, bytes(rng.randrange(256) for _ in range(ln)))
        elif k == 8:
            # extended length attribute, including >255 bytes occasionally
            ln = rng.randrange(250, 300) if rng.random() < 0.3 else rng.randrange(0, 40)
            attrs += attr(0x90, 8, bytes(rng.randrange(256) for _ in range(ln)))
        elif k == 9:
            # duplicate attr type
            attrs += attr(0x40, 1, bytes([0])) + attr(0x40, 1, bytes([1]))
        elif k == 10:
            attrs += attr(0x40, 6, b"")
        else:
            attrs += attr(0xC0, 7, b"")
    return attrs


def gen_rib_record(rng, ts, seq):
    v6 = rng.random() < 0.45
    sub = 4 if v6 else 2
    maxplen = 128 if v6 else 32
    plen = rng.choice([0, 1, 7, 8, 9, 16, 17, 24, 25, 31, 32, maxplen, rng.randrange(maxplen + 1)])
    pfx = rand_prefix(rng, plen)
    body = bytearray()
    body += be32(seq)
    body += bytes([plen]) + pfx
    nent = rng.randrange(0, 8)
    body += be16(nent)
    for _ in range(nent):
        peer = rng.choice([0, 1, 2, 7, 23, 255, rng.randrange(65536)])
        body += be16(peer)
        body += be32(rng.randrange(1 << 32))
        a = rand_attrs(rng, v6, plen, pfx)
        if rng.random() < 0.02:
            a = a + bytes([0x40, 2, 10]) + b"short"  # malformed attr => raw fallback
        body += be16(len(a)) + a
    if rng.random() < 0.02:
        body += b"\x00"  # trailing garbage => raw fallback
    if rng.random() < 0.01:
        # invalid prefix length => raw fallback
        bad = bytes([255]) + bytes(32)
        b2 = be32(seq) + bytes([255]) + bad + be16(0)
        return be32(ts) + be16(13) + be16(sub) + be32(len(b2)) + b2
    if rng.random() < 0.05:
        # unknown subtype body stored raw
        b2 = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 40)))
        return be32(ts) + be16(13) + be16(rng.choice([1, 3, 6, 7, 8, 10, 11])) + be32(len(b2)) + b2
    if rng.random() < 0.04:
        # raw non-RIB record types
        t = rng.choice([12, 16, 17, 48, 99])
        b2 = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 80)))
        return be32(ts) + be16(t) + be16(rng.randrange(0, 8)) + be32(len(b2)) + b2
    return be32(ts) + be16(13) + be16(sub) + be32(len(body)) + bytes(body)


def gen_file(rng, nrec):
    out = bytearray()
    ts = rng.randrange(0, 1 << 32)
    seq = rng.randrange(0, 1 << 32)
    for _ in range(nrec):
        r = rng.random()
        if r < 0.15:
            ts = rng.randrange(0, 1 << 32)
        else:
            ts = (ts + rng.choice([0, 0, 1, 2, 5, -1, -3, 100, 100000])) & 0xFFFFFFFF
        if r < 0.15:
            seq = rng.randrange(0, 1 << 32)
        else:
            seq = (seq + rng.choice([0, 1, 1, 2, -1, -10, 7])) & 0xFFFFFFFF
        out += gen_rib_record(rng, ts, seq)
    return bytes(out)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    return p.returncode, p.stdout, p.stderr


def run_fuzz(verbose=True):
    rng = random.Random(SEED)
    tmpbase = tempfile.gettempdir()
    tmp = tempfile.mkdtemp(prefix="bgpz_fuzz_", dir=tmpbase)
    agg = hashlib.sha256()
    fails = []
    total_records = 0
    try:
        for i in range(N_FILES):
            # vary record counts slightly but total == 20,000
            n = RECS_PER_FILE + (1 if i < 0 else 0)
            data = gen_file(rng, n)
            total_records += n
            inp = os.path.join(tmp, "in.mrt")
            a1 = os.path.join(tmp, "a1.bgpz")
            a2 = os.path.join(tmp, "a2.bgpz")
            out = os.path.join(tmp, "out.mrt")
            for p in (a1, a2, out):
                if os.path.exists(p):
                    os.unlink(p)
            with open(inp, "wb") as f:
                f.write(data)
            rc1, _, e1 = run([BIN, "c", inp, a1])
            rc2, _, e2 = run([BIN, "c", inp, a2])
            if rc1 != 0 or rc2 != 0:
                fails.append((i, "encode", rc1, rc2, e1[-160:]))
                continue
            b1 = open(a1, "rb").read()
            b2 = open(a2, "rb").read()
            if b1 != b2:
                fails.append((i, "nondeterministic"))
                continue
            rc, _, e = run([BIN, "d", a1, out])
            got = open(out, "rb").read() if rc == 0 and os.path.exists(out) else None
            if rc != 0 or got != data:
                fails.append((i, "decode", rc, len(got) if got else None, len(data), e[-160:]))
                continue
            agg.update(struct.pack("<Q", len(b1)))
            agg.update(bytes.fromhex(sha(b1)))
            agg.update(bytes.fromhex(sha(data)))
            if verbose and (i + 1) % 50 == 0:
                print(f"  fuzz files {i+1}/{N_FILES} ok")
        # top-level malformed streams must fail closed
        malformed = [
            b"\x00",
            b"\x00" * 11,
            be32(1) + be16(13) + be16(2) + be32(999) + b"x",
            gen_file(random.Random(1), 2) + b"\x00\x01\x02",
            gen_file(random.Random(2), 1) + be32(3) + be16(13) + be16(2) + be32(20) + b"abc",
        ]
        for j, data in enumerate(malformed):
            inp = os.path.join(tmp, "bad.mrt")
            arc = os.path.join(tmp, "bad.bgpz")
            if os.path.exists(arc):
                os.unlink(arc)
            with open(inp, "wb") as f:
                f.write(data)
            rc, _, _ = run([BIN, "c", inp, arc])
            if rc == 0 or os.path.exists(arc):
                fails.append(("malformed", j, rc))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    digest = agg.hexdigest()
    if verbose:
        print(f"fuzz files={N_FILES} records={total_records} fails={len(fails)} digest={digest}")
        for f in fails[:10]:
            print("FAIL", f)
    return {"seed": SEED, "files": N_FILES, "records": total_records,
            "fails": len(fails), "digest": digest, "fail_details": fails}


if __name__ == "__main__":
    r = run_fuzz(True)
    sys.exit(0 if r["fails"] == 0 else 1)
