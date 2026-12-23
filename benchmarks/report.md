# bgpz v1 — benchmark report

Machine: Apple M2, 8 cores, 8 GB RAM, macOS 27.2.1 arm64. All runs `nice -n 15`, single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`; `zstd -T1`, `xz -T1`). No preprocessing, trained dictionaries, multi-threading or external corpora.

## Corpus

| Dataset | Source | Raw MRT bytes | Raw / restored SHA-256 | Source URL |
|---|---|---:|---|---|
| rv6 | RouteViews IPv6 | 471,448,090 | `648522c43a954094a483c1a5a906cf05bb7f702c52fafc668bd8bb15e2fd25f2` | https://archive.routeviews.org/route-views6/bgpdata/2026.10/RIBS/rib.20261020.1400.bz2 |
| rrc26 | RIPE RIS | 318,613,187 | `8613c905a3c378104213f49bf07207cf3fe7ee4d336b50559a36c76b0d50975f` | https://data.ris.ripe.net/rrc26/latest-bview.gz |
| rv4 | RouteViews IPv4 | 1,260,879,356 | `b2d1d5530cca9d48f46a6ea125cfe546446c62d2e5e635d5975333cc9e08b92b` | https://archive.routeviews.org/bgpdata/2026.10/RIBS/rib.20261020.1400.bz2 |

Raw MRT was decompressed exactly as distributed (no filtering or dedup). Full hashes and archive metadata: `corpus_manifest.tsv`.

## Compression ratio

| Dataset | Raw MRT | bgpz v1 | xz -9e | zstd -19 | zstd -3 | bzip2 -9 | gzip -9 | bgpz vs xz -9e | bgpz vs collector archive |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rv6 (RouteViews IPv6) | 471,448,090 | **8,312,689 (56.71×)** | 17,909,112 (26.32×) | 22,107,364 (21.33×) | 31,732,435 (14.86×) | 25,709,978 (18.34×) | 41,797,865 (11.28×) | **2.15× smaller** | **3.09× smaller** (orig. bzip2) |
| rrc26 (RIPE RIS) | 318,613,187 | **9,872,530 (32.27×)** | 13,797,236 (23.09×) | 19,544,765 (16.30×) | 31,431,675 (10.14×) | 25,645,564 (12.42×) | 35,955,822 (8.86×) | **1.40× smaller** | **3.70× smaller** (orig. gzip) |
| rv4 (RouteViews IPv4) | 1,260,879,356 | **26,672,119 (47.27×)** | 42,497,044 (29.67×) | 54,023,584 (23.34×) | 90,210,761 (13.98×) | 76,399,889 (16.50×) | 115,610,698 (10.91×) | **1.59× smaller** | **2.75× smaller** (orig. bzip2) |

Collector archive bytes are the originally distributed archives: rv6 `.bz2` 25,709,978 B, rrc26 `.gz` 36,552,335 B, rv4 `.bz2` 73,399,889 B. Ratio = raw MRT bytes / archive bytes.

## Speed and peak RAM (same machine, 1 thread)

| Dataset | Codec | Archive bytes | Ratio | Encode s | Encode MB/s | Encode peak RSS | Decode s | Decode MB/s | Decode peak RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rv6 | **bgpz-v1** | 8,312,689 | 56.71× | 52.82 | 8.9 | 1342.2 MiB | 4.81 | 98.0 | 215.5 MiB |
| rv6 | xz-9e | 17,909,112 | 26.32× | 960.10 | 0.5 | 673.9 MiB | 1.70 | 277.3 | 65.9 MiB |
| rv6 | zstd-19 | 22,107,364 | 21.33× | 232.45 | 2.0 | 187.8 MiB | 0.27 | 1746.1 | 12.5 MiB |
| rv6 | zstd-3 | 31,732,435 | 14.86× | 0.91 | 518.1 | 36.3 MiB | 0.25 | 1885.8 | 7.0 MiB |
| rv6 | bzip2-9 | 25,709,978 | 18.34× | 28.48 | 16.6 | 8.1 MiB | 6.08 | 77.5 | 5.4 MiB |
| rv6 | gzip-9 | 41,797,865 | 11.28× | 7.94 | 59.4 | 1.3 MiB | 0.19 | 2481.3 | 1.2 MiB |
| rrc26 | **bgpz-v1** | 9,872,530 | 32.27× | 32.27 | 9.9 | 1211.5 MiB | 3.60 | 88.5 | 165.0 MiB |
| rrc26 | xz-9e | 13,797,236 | 23.09× | 136.24 | 2.3 | 674.2 MiB | 1.15 | 277.1 | 65.9 MiB |
| rrc26 | zstd-19 | 19,544,765 | 16.30× | 98.20 | 3.2 | 213.6 MiB | 0.15 | 2124.1 | 12.2 MiB |
| rrc26 | zstd-3 | 31,431,675 | 10.14× | 0.36 | 885.0 | 37.3 MiB | 0.17 | 1874.2 | 6.2 MiB |
| rrc26 | bzip2-9 | 25,645,564 | 12.42× | 19.33 | 16.5 | 8.2 MiB | 3.07 | 103.8 | 5.3 MiB |
| rrc26 | gzip-9 | 35,955,822 | 8.86× | 6.94 | 45.9 | 1.4 MiB | 0.15 | 2124.1 | 1.2 MiB |
| rv4 | **bgpz-v1** | 26,672,119 | 47.27× | 140.18 | 9.0 | 1541.5 MiB | 11.43 | 110.3 | 468.2 MiB |
| rv4 | xz-9e | 42,497,044 | 29.67× | 226.48 | 5.6 | 674.2 MiB | 3.59 | 351.2 | 65.9 MiB |
| rv4 | zstd-19 | 54,023,584 | 23.34× | 173.01 | 7.3 | 213.0 MiB | 1.09 | 1156.8 | 13.0 MiB |
| rv4 | zstd-3 | 90,210,761 | 13.98× | 1.24 | 1016.8 | 37.4 MiB | 0.59 | 2137.1 | 6.4 MiB |
| rv4 | bzip2-9 | 76,399,889 | 16.50× | 70.51 | 17.9 | 8.1 MiB | 13.92 | 90.6 | 5.3 MiB |
| rv4 | gzip-9 | 115,610,698 | 10.91× | 17.35 | 72.7 | 1.3 MiB | 0.52 | 2424.8 | 1.2 MiB |

Protocol: encode and decode timed with `/usr/bin/time -l` wall seconds and maximum resident set size; single-thread env, `nice -n 15`. Decode writes to the null device so the measurement isolates codec CPU/memory rather than a 1.26 GB temp-file write; bit-exact restoration is verified separately by `scripts/verify_full.py` and `tests/real_slice.py`. MB/s = raw MRT bytes / 1e6 / s.

### Honest reading

- `bgpz` is a **cold/historical archive compressor**, not a fast streaming codec. It is much slower than `zstd -3` (and slower than `zstd -19` / `gzip -9` on some files in raw MB/s).
- Its relevant comparison is archival: it is smaller than `xz -9e` on all three dumps (1.40–2.15×) and encodes faster than `xz -9e` on all three in this run, while using more RAM than the stock CLIs.
- rv6 encoder peak RSS is 1,342.2 MiB (1.31 GiB) and decoded peak RSS is 215.5 MiB; rv4 encoder peak RSS is 1,541.5 MiB and decoder peak RSS is 468.2 MiB. Decoder output is streamed to the restored MRT; encoder is batch/in-memory in v1.

## Decode / restore verification

All three full archives were decoded and compared byte-for-byte (`cmp`, SHA-256) against the raw input; the container also verifies embedded SHA-256. The 1.4 MB real RouteViews slice fixture (`tests/fixtures/real_rv6_slice.mrt`, 2,124 records, 14,491 entries, SHA-256 `a15fb298f0665bd8a484d00eca9f5b38fc7e37811db485cfc581f5e09d105b17`) restores bit-exactly and encodes deterministically in CI on Linux x64, macOS arm64 and Windows x64.

## Stream breakdown (compressed bytes)

| Stream | rv6 | rrc26 | rv4 | Role |
|---|---:|---:|---:|---|
| meta | 295,376 | 934,388 | 1,068,216 | record order, timestamp/seq deltas, prefixes, counts |
| peers | 282,740 | 105,768 | 1,304,012 | peer index per entry |
| times | 2,421,036 | 2,857,884 | 8,677,936 | originated_time per entry |
| pids | 913,784 | 2,108,960 | 3,980,528 | profile ID per entry |
| profiles | 4,397,932 | 3,785,924 | 11,637,976 | shared attribute dictionary (stripped next hops/NLRI) |
| nh_defaults | 280 | 134 | 134 | per-(peer,type) default next hop |
| nh_exceptions | 1 | 572 | 1 | sparse non-default next-hop dictionary |
| nh_refs | 828 | 78,240 | 2,680 | 0=default or 1+exception id per slot |
| raw | 444 | 392 | 368 | peer-index table / unsupported records |
| **container total** | **8,312,689** | **9,872,530** | **26,672,119** | includes 268-byte header |

rrc26's 157,559 next-hop exceptions collapse to a 572-byte dictionary plus per-slot refs. rv6/rv4 have one exception (initial state).

## Determinism and prior-art caveat

- On the recorded host, two full identical deterministic verifier passes produced canonical SHA-256 `45befdbe63334df724f9bc3afd805a3b19f6ae2f5ca5efe78454719ba4898516`; rv6 full re-encode twice matched shipped archive SHA-256 `f8ab115f54cddf1d983763acefd0a86223a03146a0361fa77e63571a55ae121d` under liblzma 5.8.4. Reproduce full-file restoration with `python3 scripts/verify_full.py --twice`.
- Archive bytes depend on the linked `liblzma` version; restored MRT bytes are version-independent. CI checks bit-exactness and within-build determinism.
- Prior art: `bgproutes.io` has unpublished/proprietary lossless BGP compression (“under submission”, RIPE 90 / 2025); ChatBGP (IMC 2026) describes a database-level cross-time pointer/delta scheme. No runnable single-file bit-exact MRT RIB codec with public ratios was found. Claims are scoped to the runnable open baselines measured above.
