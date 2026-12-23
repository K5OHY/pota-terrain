#!/usr/bin/env bash
# Build the C port of the engine: lib/hfta.wasm for the page, and hfta.so for scoring. Needs clang with lld, and gcc.
set -euo pipefail
cd "$(dirname "$0")"
[ "${1:-}" = so ] || clang --target=wasm32 -O3 -nostdlib -fno-builtin -fvisibility=hidden -Wl,--no-entry -Wl,--export-dynamic -Wl,--strip-all -o ../../lib/hfta.wasm hfta.c
gcc -O3 -march=x86-64-v3 -fno-math-errno -shared -fPIC -fvisibility=hidden -o hfta.so hfta.c
