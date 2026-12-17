#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Lane C: bionic (Android, aarch64) executables with zig and stub libc.so/libdl.so -- no NDK needed.
#   ./build.sh            -> out/laneC_hello, out/sdr_plane_out (+ ELF checks), out/test_plane_host.exe
set -e
export MSYS_NO_PATHCONV=1      # Git Bash would rewrite /system/bin/linker64 into a Windows path
HERE="$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd))"   # C:/... form for zig and python
cd "$HERE"
Z="${Z:-C:/Program Files/WindowsApps/PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0/python3.11.exe}"
PY="${PY:-python3}"
OUT="$HERE/out"
mkdir -p "$OUT/stub"

TGT="-target aarch64-linux-none -mcpu=cortex_a55"
# freestanding headers only (bionic_min.h), PIC, no TLS users, no stack protector (no __stack_chk_* imports)
CF="$TGT -O2 -fPIC -ffreestanding -fno-stack-protector -fno-builtin-printf -Wall -Wextra -Wno-unused-parameter"
STUBF="$TGT -O1 -fPIC -ffreestanding -fno-builtin -nostdlib -shared -Wno-incompatible-library-redeclaration -Wno-builtin-requires-header"

"$Z" -m ziglang cc $STUBF -DSTUB_LIBC  -Wl,-soname,libc.so  -o "$OUT/stub/libc.so"  stub_libc.c
"$Z" -m ziglang cc $STUBF -DSTUB_LIBDL -Wl,-soname,libdl.so -o "$OUT/stub/libdl.so" stub_libc.c

LDF="-nostdlib -fPIE -pie -Wl,--dynamic-linker=/system/bin/linker64 -Wl,--hash-style=both -Wl,-z,now -Wl,-z,relro -Wl,--no-undefined -Wl,--as-needed"
LIBS="$OUT/stub/libc.so $OUT/stub/libdl.so"

for prog in laneC_hello sdr_plane_out laneC_clk; do
  [ -f "$prog.c" ] || continue
  "$Z" -m ziglang cc $CF $LDF -o "$OUT/$prog" crt_bionic.c "$prog.c" $LIBS
  "$PY" -P elfcheck.py "$OUT/$prog" "$OUT/stub/libc.so" "$OUT/stub/libdl.so"
done

# host test of the row scaler / pattern / shm reader logic (no HAL): sdr_plane_out.c built with -DPLANE_HOST_TEST
if [ -f test_plane_host.c ]; then
  "$Z" -m ziglang cc -target x86_64-windows-gnu -O2 -Wall -Wextra -Wno-unused-parameter -o "$OUT/test_plane_host.exe" test_plane_host.c
fi
# host tool: decode a pulled dumpframe file (tear-check codes, bar segments)
if [ -f dumpcheck.c ]; then
  "$Z" -m ziglang cc -target x86_64-windows-gnu -O2 -Wall -Wextra -Wno-unused-parameter -Wno-unused-function \
    -o "$OUT/dumpcheck.exe" dumpcheck.c
fi
# host test of the exit paths: sdr_plane_out.c itself with a fake HAL, a static Linux binary (musl signal() blocks the
# signal inside its own handler, as bionic's does). Run it in WSL:
#   MSYS_NO_PATHCONV=1 wsl -d docker-desktop -e /mnt/host/c/dev/ggl-analog-fix/stream/plane/out/test_plane_sig
if [ -f test_plane_sig.c ]; then
  "$Z" -m ziglang cc -target x86_64-linux-musl -static -O2 -Wall -Wextra -Wno-unused-parameter -Wno-unused-function \
    -o "$OUT/test_plane_sig" test_plane_sig.c
fi
ls -l "$OUT"
