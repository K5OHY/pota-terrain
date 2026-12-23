#!/usr/bin/env bash
# Build the OpenHFTA core at the version our checks were made with.
set -euo pipefail
cd "$(dirname "$0")"
[ -d openhfta ] || git clone -q https://github.com/RioDXGroup/openhfta
git -C openhfta checkout -q 7d62e863f1d27372c97df3ac6ef53092fb58bd50
make -s -C openhfta >/dev/null
ls -la openhfta/libopenytwcore.so
