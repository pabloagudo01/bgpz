# bgpz v1

[![CI](https://github.com/pabloagudo01/bgpz/actions/workflows/ci.yml/badge.svg)](https://github.com/pabloagudo01/bgpz/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Bit-exact, single-file lossless recompression for BGP MRT `TABLE_DUMP_V2` RIB archives.**

`bgpz` parses full RIB records into BGP-aware columnar streams, shares path-attribute profiles across prefixes and peers, strips duplicated IPv6 next hops and `MP_REACH_NLRI` prefixes, and compresses each stream with `liblzma` at xz-9e settings. `bgpz d` restores the **exact original MRT bytes** (SHA-256 verified), so every existing MRT tool keeps working.

On three real public dumps it is **2.6–5.0× smaller than the archives collectors actually distribute** (gzip/bzip2) and **1.40–2.15× smaller than `xz -9e`**, while encoding faster than `xz -9e` on every file.

## Results on real public dumps

Raw MRT files were decompressed exactly as distributed, with no filtering, deduplication or preprocessing. Host: Apple M2, 8 GB RAM, macOS 27.2.1 arm64, `nice -n 15`, single-threaded codecs. Full source hashes and URLs: [`benchmarks/corpus_manifest.tsv`](benchmarks/corpus_manifest.tsv).

### Compression ratio

| Dataset | Raw MRT | bgpz v1 | xz -9e | zstd -19 | zstd -3 | bzip2 -9 | gzip -9 | bgpz vs xz -9e | bgpz vs collector archive |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rv6 (RouteViews IPv6) | 471,448,090 | **8,312,689 (56.71×)** | 17,909,112 (26.32×) | 22,107,364 (21.33×) | 31,732,435 (14.86×) | 25,709,978 (18.34×) | 41,797,865 (11.28×) | **2.15× smaller** | **3.09× smaller** (orig. bzip2) |
| rrc26 (RIPE RIS) | 318,613,187 | **9,872,530 (32.27×)** | 13,797,236 (23.09×) | 19,544,765 (16.30×) | 31,431,675 (10.14×) | 25,645,564 (12.42×) | 35,955,822 (8.86×) | **1.40× smaller** | **3.70× smaller** (orig. gzip) |
| rv4 (RouteViews IPv4) | 1,260,879,356 | **26,672,119 (47.27×)** | 42,497,044 (29.67×) | 54,023,584 (23.34×) | 90,210,761 (13.98×) | 76,399,889 (16.50×) | 115,610,698 (10.91×) | **1.59× smaller** | **2.75× smaller** (orig. bzip2) |

Collector archive bytes are the originally distributed archives: rv6 `.bz2` 25,709,978 B, rrc26 `.gz` 36,552,335 B, rv4 `.bz2` 73,399,889 B. Ratio = raw MRT bytes / archive bytes.

### Speed and peak RAM — same machine, 1 thread

Measured with `/usr/bin/time` (wall seconds and maximum RSS). MB/s = raw MRT bytes / 1e6 / second (higher is better). Decode output goes to the null device so the measurement isolates codec CPU and memory; bit-exactness is verified separately below.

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

**Read this honestly:** `bgpz` is a **cold/historical archive compressor**, not a low-latency streaming codec. It is slower than `zstd -3` (and on some files `zstd -19`/`gzip`) in raw MB/s, uses **1.31 GiB peak RSS on rv6** because the v1 encoder is batch and in-memory, and is aimed at stored RIB archives where size and exact restoration matter. Compare it with `xz -9e` and `bzip2 -9` for archival tiers: it is smaller than `xz -9e` on every measured dump and encodes faster than `xz -9e` on every measured dump. Full speed/RAM rows and raw bytes: [`benchmarks/speed_memory.tsv`](benchmarks/speed_memory.tsv).

## Bit-exact verification

The three full archives restore to these SHA-256 digests (identical to the raw MRT inputs):

| Dataset | Raw MRT bytes | Raw / restored SHA-256 |
|---|---:|---|
| rv6 | 471,448,090 | `648522c43a954094a483c1a5a906cf05bb7f702c52fafc668bd8bb15e2fd25f2` |
| rrc26 | 318,613,187 | `8613c905a3c378104213f49bf07207cf3fe7ee4d336b50559a36c76b0d50975f` |
| rv4 | 1,260,879,356 | `b2d1d5530cca9d48f46a6ea125cfe546446c62d2e5e635d5975333cc9e08b92b` |

```sh
# after scripts/fetch_corpora.sh and ./build.sh:
python3 scripts/verify_full.py            # encode + decode + SHA-256 check on rv6, rrc26, rv4
python3 scripts/verify_full.py --twice    # additionally require identical archive bytes on re-encode
python3 tests/real_slice.py               # 1.4 MB real RouteViews rv6 slice, fast CI check
./bin/bgpz d rib.mrt.bgpz restored.mrt && cmp rib.mrt restored.mrt
```

## Reproduce in one line

```sh
git clone https://github.com/pabloagudo01/bgpz && cd bgpz && sh scripts/reproduce_benchmarks.sh
```

This builds `bgpz`, runs the 71-case adversarial suite, 20,000-record fuzz loop and real-slice test, downloads the three public dumps (~2.05 GB raw) into `work/bgp/`, and regenerates `benchmarks/speed_memory.tsv`. The full run takes roughly 30–40 minutes on an M2 because it re-runs `xz -9e` and `zstd -19` baselines.

## Build

Requires C++20 and `liblzma` headers/library (xz 5.8.x tested).

```sh
./build.sh            # auto-detects Homebrew LLVM on macOS, g++/pkg-config elsewhere
./bin/bgpz c rib.mrt rib.mrt.bgpz
./bin/bgpz d rib.mrt.bgpz rib.mrt
./bin/bgpz i rib.mrt.bgpz
```

- macOS: `brew install xz pkg-config` (the build script uses Homebrew LLVM if present, otherwise `CXX=c++`).
- Debian/Ubuntu: `sudo apt-get install -y g++ liblzma-dev pkg-config`.
- Windows: build in MSYS2 MINGW64 with `mingw-w64-x86_64-gcc mingw-w64-x86_64-pkgconf mingw-w64-x86_64-xz`, then `CXX=g++ ./build.sh`.

Container layout and field mapping: [`FORMAT.md`](FORMAT.md).

## How it works

1. **Fail-closed parse.** Only `TABLE_DUMP_V2` (`type 13`) IPv4/IPv6 unicast RIB records (`subtype 2`/`4`) are structurally parsed. Every other record type/subtype, and any RIB record that is not completely well-formed (bad prefix length, truncated attribute, trailing bytes), is stored byte-exactly as a raw record in its original position.
2. **Shared attribute profiles.** Path attributes are interned in first-occurrence order. Type-3 next hops and type-14 `MP_REACH_NLRI` next-hop fields become slots; when `MP_REACH_NLRI` repeats the RIB prefix, the duplicate NLRI is omitted and restored from metadata. Original flag bytes and extended-length widths are preserved.
3. **Per-peer next-hop prediction.** Each `(peer, family)` next hop is replaced by its most frequent value plus sparse exceptions. On rrc26, 157,559 exceptions collapse to a 572-byte dictionary plus per-slot refs.
4. **Columnar streams.** Metadata/deltas, peers, originated times, profile IDs, profiles, next-hop defaults/exceptions/refs, and raw fallback are compressed independently with `liblzma` preset `9 | LZMA_PRESET_EXTREME`, CRC64 (stored if xz does not shrink). The container carries sizes and SHA-256 and rejects unknown versions, bad methods, size overflows, trailing bytes, xz errors, or hash/size mismatch. Failed decodes remove partial output (`BGPZ_KEEP=1` keeps it for debugging).

The gain over generic compression is structural: one attribute profile covers many prefixes/peers, and repeated next hops / `MP_REACH_NLRI` prefixes are removed before the same xz back-end runs. No trained dictionary or external data is used.

## Scope & Prior Art

**Scope of `bgpz v1`:** single-file, bit-exact lossless recompression of BGP MRT **`TABLE_DUMP_V2` RIB dumps** (IPv4 unicast subtype 2 and IPv6 unicast subtype 4). AddPath and generic RIB subtypes, `BGP4MP` UPDATE streams, and other MRT record types are preserved exactly via raw fallback but are **not** structurally compressed. It is a batch archive codec, not a BGP database, query engine, or streaming collector.

**Reproducible comparison:** all measured baselines are executable open-source codecs run at maximum practical settings on the same host and single-thread constraints: `gzip -9`, `bzip2 -9`, `zstd -3`, `zstd -19`, `xz -9e`. `bgpz` uses the same `liblzma` 5.8.4 back-end as `xz -9e`; it wins from BGP-aware structure, not a stronger generic compressor. Per-file numbers are in [`benchmarks/report.md`](benchmarks/report.md).

**Prior art, stated explicitly:** public collectors currently distribute RIB dumps as gzip (RIPE RIS) or bzip2 (RouteViews). Non-published / proprietary systems exist: RIPE 90 (2025) describes `bgproutes.io` using custom lossless and lossy BGP compression, with lossless work “under submission” and no public algorithm, code, or whole-file ratio. ChatBGP (IMC 2026) describes a **database-level, cross-time** compression scheme (normalizing recurring BGP components into pointer tables, monthly full RIB plus deltas, reconstructing via updates), not a single-file bit-exact MRT codec. No runnable single-file bit-exact MRT RIB codec with public ratios was found for comparison at the time of writing. `bgpz` therefore claims only the measured result against the runnable baselines above; it does **not** claim to beat, or to be first relative to, unpublished/proprietary `bgproutes.io` lossless compression. If that work is published with runnable code, benchmark it directly against `bgpz`.

## Commercial support / custom collectors & streaming MRT

Commercial support, enterprise licensing, custom collector integration, and sponsored work on streaming MRT or historical archive conversion are handled **only through GitHub Issues**:

**→ [Open a pre-filled commercial support issue](https://github.com/pabloagudo01/bgpz/issues/new?template=commercial_support.yml&title=Commercial%20support%20%2F%20custom%20collectors%20%26%20streaming%20MRT&labels=commercial-support)**

There is no published private email address. Do not include secrets, private topology, or personal data in a public issue; a maintainer will reply there to arrange a private channel if needed. Best-effort community support is via normal GitHub Issues. License remains MIT (see [`LICENSE`](LICENSE)); commercial support does not change the open-source license.

## Tests and CI

- `tests/adversarial.py` — 71 cases: 48 valid structural/edge fixtures, 6 malformed MRT reject cases, 17 archive tamper cases.
- `tests/fuzz.py` — 200 deterministic files / 20,000 records (seed 20261223).
- `tests/real_slice.py` — 1.4 MB real RouteViews rv6 RIB slice (2,124 records, 14,491 entries, ratio 28.185), deterministic archive + bit-exact restore.
- CI matrix: `ubuntu-latest` (Linux x64), `macos-15` (macOS arm64), `windows-latest` (Windows x64 via MSYS2 MINGW64).
- Release workflow builds binaries for all three platforms on `v*` tags, writes `SHA256SUMS`, and publishes them to GitHub Releases.

## Honest limits

- **Memory / batching:** v1 encoder loads the full input and builds streams in memory; rv6 (471 MB raw) peaked at 1.31 GiB RSS, rv4 (1.26 GB raw) is the practical workstation limit. Not a streaming daemon.
- **Scope:** only `RIB_IPV4_UNICAST` and `RIB_IPV6_UNICAST` are structural. Files dominated by unsupported records compress only via xz on the raw stream. AddPath and BGP4MP updates are future work.
- **Determinism portability:** archive bytes depend on the linked `liblzma` version (5.8.4 tested). Restored MRT bytes are version-independent. CI checks bit-exact restoration and determinism within each build; released `SHA256SUMS` cover the packaged binaries, not archive-byte identity across liblzma versions.
- **Security:** SHA-256 is integrity only, not authentication. The decoder is fail-closed on malformed input but has no archive-level record/time budget; do not expose it as an unauthenticated service without an outer timeout.
- **Platform testing:** Linux x64, Windows x64 and macOS arm64 are exercised in CI; local development benchmarks were run on Apple M2 macOS arm64 only.
- **Compression scope:** strong for multi-entry RIB dumps with repeated attributes; smaller gains on tiny or already-filtered files. Do not use it for random-access querying — decode is sequential to the original MRT.

## License

MIT — see [`LICENSE`](LICENSE). `liblzma` is an external system dependency under its own license.
