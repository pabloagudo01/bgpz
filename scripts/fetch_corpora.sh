#!/bin/sh
# Fetch and decompress the three real public MRT RIB corpora used by track R.
# Writes raw files into work/bgp/ exactly as distributed (no filtering).
set -eu
cd "$(dirname "$0")/.."
mkdir -p work/bgp
cd work/bgp

fetch() {
  url=$1; out=$2
  if [ ! -f "$out" ]; then
    echo "downloading $url -> $out"
    curl -fL --retry 3 -o "$out.part" "$url"
    mv "$out.part" "$out"
  fi
}

fetch https://archive.routeviews.org/route-views6/bgpdata/2026.10/RIBS/rib.20261020.1400.bz2 rv6_rib.20261020.1400.bz2
fetch https://archive.routeviews.org/bgpdata/2026.10/RIBS/rib.20261020.1400.bz2 rv4_rib.20261020.1400.bz2
fetch https://data.ris.ripe.net/rrc26/latest-bview.gz ris_rrc26_latest-bview.gz

[ -f rv6_rib.20261020.1400 ] || bzip2 -dc rv6_rib.20261020.1400.bz2 > rv6_rib.20261020.1400
[ -f rv4_rib.20261020.1400 ] || bzip2 -dc rv4_rib.20261020.1400.bz2 > rv4_rib.20261020.1400
[ -f ris_rrc26_latest-bview.mrt ] || gzip -dc ris_rrc26_latest-bview.gz > ris_rrc26_latest-bview.mrt

echo "raw files ready in work/bgp/"
ls -l rv6_rib.20261020.1400 ris_rrc26_latest-bview.mrt rv4_rib.20261020.1400
echo "Verify hashes against benchmarks/corpus_manifest.tsv; note RouteViews/RIS symlink contents may change."
