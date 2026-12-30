#!/bin/bash
# Private Node 24 for the goggles lane under /root/gog, nothing system-wide. The C compiler is the distribution's gcc
# (installed by the lane tracker): zig cc was tried first, its linker has no --wrap, which the tests of WhoopGates need.
# Run inside the WSL distribution fpv-ar; the archive lies in DATA/tools/dl-gog (SHA-256 checked on download).
# SPDX-License-Identifier: AGPL-3.0-or-later
. "$(dirname "$0")/../../tools/folders.sh"
set -eu
DL=$FPVAR_DATA/tools/dl-gog
G=/root/gog
mkdir -p "$G"
cd "$G"
rm -rf bin zig-x86_64-linux-0.16.0
[ -d node-v24.24.0-linux-x64 ] || tar xJf "$DL/node-v24.24.0-linux-x64.tar.xz"
export PATH="$G/node-v24.24.0-linux-x64/bin:/usr/bin:/bin"
node -v
cc --version | head -1
