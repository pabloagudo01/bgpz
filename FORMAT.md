# bgpz v1 container and MRT mapping

All multi-byte container integers are little-endian. MRT input/output is big-endian as defined by RFC 6396 / RFC 8050.

## Container

Fixed 268-byte header:

| Offset | Size | Field |
|---:|---:|---|
| 0 | 8 | magic `BGPZv1\0\0` |
| 8 | 1 | version = 1 |
| 9 | 1 | stream count = 9 |
| 10 | 2 | reserved = 0 |
| 12 | 8 | raw MRT size in bytes |
| 20 | 32 | SHA-256 of the raw MRT |
| 52 | 9×24 | stream table entries |

Each 24-byte stream-table entry: `usize: u64` (uncompressed stream size), `csize: u64` (stored size), `method: u8` (0 = stored, 1 = xz), 7 reserved zero bytes. Stream payloads follow the table in stream order. The decoder rejects any non-zero trailing byte, unknown version/method, size over 4 GiB per stream, xz error, raw-size mismatch, or SHA-256 mismatch. It removes partial output on failure unless `BGPZ_KEEP=1`.

Streams, in order: `S_META`, `S_PEERS`, `S_TIMES`, `S_PIDS`, `S_PROFILES`, `S_NHDEF`, `S_NHEXC`, `S_NHREF`, `S_RAW`. A stream is stored uncompressed only if xz would not shrink it.

## MRT structural mapping

Only MRT type 13 (`TABLE_DUMP_V2`) subtype 2 (`RIB_IPV4_UNICAST`) and subtype 4 (`RIB_IPV6_UNICAST`) are structurally parsed. All other record types/subtypes, and any RIB record that does not parse completely and consistently, are stored byte-exactly as a raw record in `S_RAW` and re-emitted at the same position.

For structurally parsed RIB records:

- `S_META`: leading varint record count; per record kind (0 = v4, 1 = v6, 2 = raw), timestamp delta (zigzag varint from previous timestamp, first absolute varint), optional sequence-number delta, prefix length and prefix bytes, entry count, and for raw records type/subtype/body length.
- Entry columns (`S_PEERS`, `S_TIMES`, `S_PIDS`): one value per RIB entry, in original entry order. Attribute profiles are interned in first-occurrence order into `S_PROFILES`; `S_PIDS` stores the profile ID of each entry.
- Profile encoding: component list where each component is either normal attribute bytes or a next-hop slot. A type-3 next hop is a slot; a type-14 (`MP_REACH_NLRI`) attribute with a next-hop field is a slot whose trailing NLRI is omitted when it equals the RIB record prefix (it is re-emitted from the prefix), and retained as a normal component otherwise. Original attribute flag bytes and extended-length widths are preserved so reconstruction is byte-exact.
- Next-hop slot values are predicted per `(peer, AFI/type)` by the most frequent next hop (ties broken lexicographically by value). The selected default goes in `S_NHDEF`; non-default values are interned in `S_NHEXC`; `S_NHREF` stores 0 for default or `1+exception_id` per slot in entry order.

## Determinism

Profile IDs follow first occurrence. Exception IDs follow first-seen slot order. Defaults use frequency then lexicographic tie-break. Streams are compressed independently with liblzma preset 9-extreme, CRC64, single-threaded. The container stores no time, path, host or random salt. Compressed bytes are reproducible for a given liblzma version; decoded bytes are version-independent.
