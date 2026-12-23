#!/usr/bin/env python3
"""Adversarial and edge-case suite for bgpz v1 (stdlib only).

Builds synthetic MRT fixtures targeting every structural branch of the codec, checks byte-exact
roundtrips and deterministic archives, checks fail-closed rejection, and mutates archives.
Synthetic fixtures are tests only; benchmark evidence is exclusively real public MRT RIB dumps.
"""
import hashlib, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "bgpz")
if not os.path.exists(BIN) and os.path.exists(BIN + ".exe"):
    BIN += ".exe"


def be16(v):
    return struct.pack(">H", v)


def be32(v):
    return struct.pack(">I", v)


def rec(ts, typ, sub, body):
    return be32(ts & 0xFFFFFFFF) + be16(typ) + be16(sub) + be32(len(body)) + body


def attr(flags, typ, val):
    if flags & 0x10:
        return bytes([flags, typ]) + be16(len(val)) + val
    if len(val) > 255:
        raise ValueError("attribute >255 without extended length flag")
    return bytes([flags, typ, len(val)]) + val


def rib_record(ts, sub, seq, plen, prefix, entries, extra_tail=b""):
    body = be32(seq) + bytes([plen]) + prefix + be16(len(entries))
    for peer, ot, attrs in entries:
        body += be16(peer) + be32(ot) + be16(len(attrs)) + attrs
    body += extra_tail
    return rec(ts, 13, sub, body)


def mp_reach(afi, safi, nh, plen, prefix, reserved=0, nlri=None):
    if nlri is None:
        nlri = bytes([plen]) + prefix
    return be16(afi) + bytes([safi, len(nh)]) + nh + bytes([reserved]) + nlri


def origin(v=0):
    return attr(0x40, 1, bytes([v]))


def aspath(ases=(64512,)):
    b = b"\x02" + bytes([len(ases)]) + b"".join(be32(a) for a in ases)
    return attr(0x40, 2, b)


def med(v=0):
    return attr(0x80, 4, be32(v))


def nh4(ip=b"\x0a\x00\x00\x01"):
    return attr(0x40, 3, ip)


def pref(plen, fill=0xAB):
    return bytes([fill]) * ((plen + 7) // 8)


def valid_cases():
    """~48 valid MRT inputs that must roundtrip byte-exactly and deterministically."""
    cases = []
    add = lambda name, data: cases.append((name, data))
    add("01_empty_file", b"")
    add("02_raw_unknown_type99", rec(100, 99, 0, b"hello-unknown-record"))
    add("03_raw_peer_index_table", rec(100, 13, 1, b"\x00\x00\x00\x01\x00\x0bTEST"))
    add("04_raw_bgp4mp", rec(200, 16, 4, b"\x00" * 37))
    add("05_raw_table_dump_v1", rec(300, 12, 1, b"legacy" * 5))
    p24 = pref(24)
    add("06_ipv4_24_one_entry", rib_record(1000, 2, 0, 24, p24, [(0, 900, origin(0))]))
    add("07_ipv4_default_route", rib_record(1000, 2, 1, 0, b"", [(0, 901, origin(1))]))
    p32 = pref(32, 0xFE)
    add("08_ipv4_32", rib_record(1000, 2, 2, 32, p32, [(0, 902, origin(2) + aspath((1, 2, 3)))]))
    p17 = pref(17, 0xA5)
    add("09_ipv4_17_nonbyte", rib_record(1000, 2, 3, 17, p17, [(0, 903, origin(0) + aspath((64512, 64513)))]))
    p128 = pref(128, 0x20)
    add("10_ipv6_128", rib_record(1000, 4, 4, 128, p128, [(0, 904, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\x20" * 16, 128, p128)))]))
    p64 = pref(64, 0x20)
    add("11_ipv6_64", rib_record(1000, 4, 5, 64, p64, [(0, 905, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\x20" * 16, 64, p64)))]))
    p57 = pref(57, 0x2A)
    add("12_ipv6_57_nonbyte", rib_record(1000, 4, 6, 57, p57, [(0, 906, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\x20" * 16, 57, p57)))]))
    add("13_zero_entries", rib_record(1000, 2, 7, 24, p24, []))
    add("14_empty_attrs", rib_record(1000, 2, 8, 24, p24, [(0, 907, b"")]))
    add("15_type3_nexthop_slot", rib_record(1000, 2, 9, 24, p24, [(0, 908, origin(0) + nh4() + aspath((64512,)))]))
    add("16_type14_v4_matching", rib_record(1000, 2, 10, 24, p24, [(0, 909, origin(0) + attr(0x80, 14, mp_reach(1, 1, b"\x0a\x00\x00\x09", 24, p24)))]))
    add("17_type14_v6_matching", rib_record(1000, 4, 11, 64, p64, [(0, 910, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\x20\x01\x0d\xb8" * 4, 64, p64)))]))
    add("18_type14_nonmatching_full", rib_record(1000, 4, 12, 64, p64, [(0, 911, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\x20" * 16, 48, pref(48))))]))
    add("19_type14_nhl0_matching", rib_record(1000, 2, 13, 0, b"", [(0, 912, origin(0) + attr(0x80, 14, mp_reach(1, 1, b"", 0, b"")))]))
    rich = origin(0) + aspath((64512, 64513, 64514)) + med(77) + attr(0xC0, 8, be32(1) + be32(2)) + attr(0x80, 250, b"\x01\x02\x03")
    add("20_many_attrs", rib_record(1000, 2, 14, 24, p24, [(0, 913, rich)]))
    add("21_extended_length_attr", rib_record(1000, 2, 15, 24, p24, [(0, 914, origin(0) + attr(0x90, 8, bytes(range(256)) + bytes(range(44))))]))
    add("22_extended_length_type3", rib_record(1000, 2, 16, 24, p24, [(0, 915, origin(0) + attr(0x50, 3, b"\x0a\x00\x00\x02"))]))
    add("23_duplicate_attr_types", rib_record(1000, 2, 17, 24, p24, [(0, 916, origin(0) + origin(1) + med(1) + med(2))]))
    tie_attrs = [(0, 1000, origin(0) + nh4(b"\x0a\x00\x00\x01")), (0, 1001, origin(0) + nh4(b"\x0a\x00\x00\x02"))]
    add("24_nexthop_default_tie", rib_record(1000, 2, 18, 24, p24, tie_attrs))
    exc_entries = [(7, 1100 + i, origin(0) + nh4(bytes([10, 0, 0, i + 1]))) for i in range(5)]
    add("25_nexthop_exceptions", rib_record(1000, 2, 19, 24, p24, exc_entries))
    many_pref = b"".join(rib_record(1000 + i, 2, 20 + i, 24, pref(24, i), [(0, 1200 + i, origin(0) + nh4())]) for i in range(8))
    add("26_repeated_profile", many_pref)
    add("27_timestamp_wrap", rib_record(0xFFFFFFFF, 2, 0, 24, p24, [(0, 1, origin(0))]) + rib_record(0, 2, 1, 24, p24, [(0, 2, origin(0))]) + rib_record(3, 2, 2, 24, p24, [(0, 3, origin(0))]))
    add("28_timestamp_negative_delta", rib_record(1000, 2, 0, 24, p24, [(0, 1, origin(0))]) + rib_record(500, 2, 1, 24, p24, [(0, 2, origin(0))]))
    add("29_sequence_wrap", rib_record(1000, 2, 0xFFFFFFFF, 24, p24, [(0, 1, origin(0))]) + rib_record(1001, 2, 0, 24, p24, [(0, 2, origin(0))]))
    add("30_sequence_negative_delta", rib_record(1000, 2, 500, 24, p24, [(1, 1, origin(0))]) + rib_record(1001, 2, 7, 24, p24, [(1, 2, origin(0))]))
    add("31_interleaved_raw_rib", rec(50, 16, 4, b"raw1") + rib_record(1000, 2, 1, 24, p24, [(0, 1, origin(0))]) + rec(60, 13, 3, b"raw2") + rib_record(1001, 2, 2, 24, p24, [(0, 2, origin(1))]))
    p8body = be32(1) + bytes([24]) + p24 + be16(1) + be16(0) + be32(9) + be16(0) + b""
    add("32_addpath_subtype7_raw", rec(1000, 13, 7, be32(0x12345678) + p8body))
    add("33_subtype10_raw", rec(1000, 13, 10, b"addpath-multicast-body"))
    bad_attrs = origin(0) + bytes([0x40, 2, 10]) + b"short"
    add("34_truncated_attr_raw_fallback", rib_record(1000, 2, 40, 24, p24, [(0, 1, bad_attrs)]))
    over_attrs = bytes([0x40, 1, 10]) + b"\x00"
    add("35_attr_len_overrun_raw_fallback", rib_record(1000, 2, 41, 24, p24, [(0, 1, over_attrs)]))
    add("36_rib_trailing_garbage_raw", rib_record(1000, 2, 42, 24, p24, [(0, 1, origin(0))], extra_tail=b"\x00"))
    add("37_ipv6_plen255_raw_fallback", rib_record(1000, 4, 43, 255, pref(255), [(0, 1, origin(0))]))
    add("38_ipv4_plen33_raw_fallback", rib_record(1000, 2, 44, 33, pref(33), [(0, 1, origin(0))]))
    add("39_empty_rib_body_raw_fallback", rec(1000, 13, 2, b""))
    many_entries = [(i % 23, 2000 + i, origin(0) + nh4(bytes([10, 0, 1, (i % 7) + 1]))) for i in range(300)]
    add("40_300_entries", rib_record(1000, 2, 45, 24, p24, many_entries))
    many_profiles = b"".join(rib_record(2000 + i, 2, i, 24, pref(24, i % 256), [(0, 3000 + i, origin(i % 3) + med(i) + attr(0x80, 250, bytes([i % 256, (i * 7) % 256])))]) for i in range(60))
    add("41_60_distinct_profiles", many_profiles)
    p6 = pref(48, 0x20)
    mixed = rib_record(1000, 2, 1, 24, p24, [(0, 1, origin(0) + nh4())]) + rib_record(1000, 4, 2, 48, p6, [(0, 2, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\x20" * 16, 48, p6)))])
    add("42_mixed_v4_v6", mixed)
    add("43_raw_body_70k", rec(5000, 99, 3, bytes([i % 251 for i in range(70000)])))
    add("44_zero_len_attr_value", rib_record(1000, 2, 46, 24, p24, [(0, 1, origin(0) + attr(0x40, 6, b"") + attr(0xC0, 7, b""))]))
    weird14 = attr(0x80, 14, be16(1) + bytes([1, 0, 0]))
    add("45_type14_len5_nonmatching", rib_record(1000, 2, 47, 24, p24, [(0, 1, origin(0) + weird14)]))
    add("46_type14_large_nexthop", rib_record(1000, 4, 48, 64, p64, [(0, 1, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\xFE" * 32, 64, p64)))]))
    p0 = b""
    add("47_v6_default_type14", rib_record(1000, 4, 49, 0, p0, [(0, 1, origin(0) + attr(0x80, 14, mp_reach(2, 1, b"\x20" * 16, 0, p0)))]))
    add("48_first_timestamp_max", rib_record(0xFFFFFFFF, 2, 100, 24, p24, [(0, 1, origin(0))]) + rib_record(0xFFFFFFFE, 2, 101, 24, p24, [(0, 2, origin(0))]))
    return cases


def reject_cases():
    return [
        ("r1_one_byte", b"\x00"),
        ("r2_eleven_bytes", b"\x00" * 11),
        ("r3_length_beyond_eof", be32(1) + be16(13) + be16(2) + be32(100) + b"short"),
        ("r4_trailing_5_bytes", rec(1, 99, 0, b"ok") + b"12345"),
        ("r5_second_header_truncated_body", rec(1, 99, 0, b"ok") + be32(2) + be16(99) + be16(0) + be32(50) + b"x"),
        ("r6_trailing_11_bytes", rec(2, 13, 1, b"peer") + b"0123456789A"),
    ]


def tamper_cases(base_archive):
    b = bytearray(base_archive)
    out = []
    def add(name, data):
        out.append((name, bytes(data)))
    add("t1_random_bytes", b"not a bgpz archive at all")
    add("t2_empty_archive", b"")
    add("t3_magic_corrupt", b"XGPZv1\x00\x00" + b[8:])
    add("t4_version_corrupt", b[:8] + b"\x02" + b[9:])
    add("t5_nstreams_corrupt", b[:9] + b"\x08" + b[10:])
    add("t6_truncated_half_header", b[:120])
    add("t7_truncated_last_byte", b[:-1])
    add("t8_trailing_extra_byte", bytes(b) + b"\x00")
    add("t9_raw_size_corrupt", bytes(b[:12]) + be16(0) + bytes(b[14:]))
    # size field is little-endian u64; flip low byte
    t = bytearray(b); t[12] ^= 1; add("t10_raw_size_flip", t)
    t = bytearray(b); t[20] ^= 0x80; add("t11_sha_field_flip", t)
    t = bytearray(b); t[52 + 16] = 2; add("t12_unknown_method", t)
    # csize too large in first 24-byte stream table entry
    t = bytearray(b); t[52 + 8:52 + 16] = struct.pack("<Q", 1 << 40); add("t13_csize_huge", t)
    t = bytearray(b); t[52:60] = struct.pack("<Q", 0); add("t14_usize_zero", t)
    t = bytearray(b); t[52:60] = struct.pack("<Q", 1 << 60); add("t14b_usize_huge", t)
    # flip a byte in payload if any
    if len(b) > 268:
        t = bytearray(b); t[268 + (len(b) - 268) // 2] ^= 0xFF; add("t15_payload_flip", t)
    else:
        add("t15_payload_flip", bytes(b) + b"\xff")
    # truncate payload stream only
    if len(b) > 270:
        add("t16_payload_short", bytes(b[:-3]))
    else:
        add("t16_payload_short", bytes(b[:268]))
    return out


def sha(b):
    return hashlib.sha256(b).hexdigest()


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    return p.returncode, p.stdout, p.stderr


def run_suite(verbose=True):
    tmpbase = tempfile.gettempdir()
    tmp = tempfile.mkdtemp(prefix="bgpz_adv_", dir=tmpbase)
    results = []
    fails = []
    try:
        for name, data in valid_cases():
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
            ok = rc1 == 0 and rc2 == 0
            arch = open(a1, "rb").read() if ok else b""
            arch2 = open(a2, "rb").read() if ok else b""
            det = ok and arch == arch2 and sha(arch) == sha(arch2)
            if ok:
                rcd, _, ed = run([BIN, "d", a1, out])
                got = open(out, "rb").read() if rcd == 0 and os.path.exists(out) else None
                exact = rcd == 0 and got == data
            else:
                rcd, exact, ed = -1, False, e1
            rci = -1
            if ok:
                rci, _, _ = run([BIN, "i", a1])
            good = ok and det and exact and rci == 0
            results.append({"name": name, "kind": "valid", "ok": good, "archive_sha256": sha(arch) if arch else None,
                            "archive_bytes": len(arch), "raw_bytes": len(data), "rc_encode": rc1, "rc_decode": rcd})
            if not good:
                fails.append((name, rc1, rc2, rcd, rci, e1[-200:], ed[-200:]))
            if verbose:
                print(("PASS" if good else "FAIL") + " valid " + name)
        # base archive for tampering: a nonempty rich valid input
        base_data = valid_cases()[15][1]
        base_in = os.path.join(tmp, "base.mrt")
        base_arc = os.path.join(tmp, "base.bgpz")
        with open(base_in, "wb") as f:
            f.write(base_data)
        rc, _, err = run([BIN, "c", base_in, base_arc])
        if rc != 0:
            fails.append(("base_encode", rc, err[-200:]))
        base = open(base_arc, "rb").read()
        for name, data in reject_cases():
            inp = os.path.join(tmp, "rej.mrt")
            out = os.path.join(tmp, "rej.bgpz")
            if os.path.exists(out):
                os.unlink(out)
            with open(inp, "wb") as f:
                f.write(data)
            rc, _, err = run([BIN, "c", inp, out])
            good = rc != 0 and not os.path.exists(out)
            results.append({"name": name, "kind": "reject", "ok": good, "rc_encode": rc})
            if not good:
                fails.append((name, rc, err[-200:]))
            if verbose:
                print(("PASS" if good else "FAIL") + " reject " + name)
        for name, data in tamper_cases(base):
            inp = os.path.join(tmp, "tamper.bgpz")
            out = os.path.join(tmp, "tamper.mrt")
            for p in (out,):
                if os.path.exists(p):
                    os.unlink(p)
            with open(inp, "wb") as f:
                f.write(data)
            rc, _, err = run([BIN, "d", inp, out])
            good = rc != 0 and not os.path.exists(out)
            results.append({"name": name, "kind": "tamper", "ok": good, "rc_decode": rc})
            if not good:
                fails.append((name, rc, err[-200:]))
            if verbose:
                print(("PASS" if good else "FAIL") + " tamper " + name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return results, fails


if __name__ == "__main__":
    res, fails = run_suite(False)
    print(f"adversarial cases: {len(res)}, passed: {sum(1 for r in res if r['ok'])}, failed: {len(fails)}")
    for f in fails:
        print("FAIL", f)
    sys.exit(0 if not fails else 1)
