#!/bin/sh
# Build bgpz v1. Requires C++20 and liblzma.
# macOS: Homebrew LLVM needs explicit libc++ linking on the development host.
# Linux: CXX=g++ ./build.sh (uses pkg-config liblzma when available).
set -eu
cd "$(dirname "$0")"
mkdir -p bin

if [ -z "${CXX:-}" ]; then
  if [ -x /opt/homebrew/opt/llvm/bin/clang++ ]; then
    CXX=/opt/homebrew/opt/llvm/bin/clang++
  else
    CXX=c++
  fi
fi

if [ "$(uname -s)" = "Darwin" ] && [ -n "${LIBCXX_DIR:-/opt/homebrew/Cellar/llvm/23.1.7/lib/c++}" ] && [ -f "${LIBCXX_DIR:-/opt/homebrew/Cellar/llvm/23.1.7/lib/c++}/libc++.a" ]; then
  LIBCXX_DIR=${LIBCXX_DIR:-/opt/homebrew/Cellar/llvm/23.1.7/lib/c++}
  "$CXX" -O3 -std=c++20 -Wall -Wextra -Wno-unused-parameter \
    -nostdlib++ "$LIBCXX_DIR/libc++.a" "$LIBCXX_DIR/libc++abi.1.0.dylib" \
    -I/opt/homebrew/include -L/opt/homebrew/lib -llzma \
    -o bin/bgpz src/codec.cpp
else
  LZMA_FLAGS=${LZMA_FLAGS:-}
  if [ -z "$LZMA_FLAGS" ] && command -v pkg-config >/dev/null 2>&1 && pkg-config --exists liblzma; then
    LZMA_FLAGS="$(pkg-config --cflags --libs liblzma)"
  fi
  # shellcheck disable=SC2086
  "$CXX" -O3 -std=c++20 -Wall -Wextra -Wno-unused-parameter \
    -o bin/bgpz src/codec.cpp $LZMA_FLAGS -llzma
fi
echo "built bin/bgpz"
