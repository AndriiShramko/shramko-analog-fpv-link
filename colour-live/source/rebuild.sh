#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# rebuild.sh -- build the live-colour candidate (daemon c1 and writer c1) from the source in this folder and compare
# both with ../SHA256SUMS.txt (the builds that ran on my goggles on 12 December 2026). Needs zig 0.17.1
# (`pip install ziglang==0.17.1`, or a `zig` on PATH, or Z=<python with ziglang>). Same commands as
# release/v0.3.1/source/rebuild.sh; the writer keeps its build folder in its debug strings, so that build maps the
# folder to the one it was built in.
#
#   bash colour-live/source/rebuild.sh [output folder]
#   DAEMON_CFLAGS="-DCVS_NEON=1" bash colour-live/source/rebuild.sh [output folder]   (extra daemon flags; then the
#   daemon is expected to print DIFF, since SHA256SUMS.txt holds the builds without them)
#
# Prints EQUAL or DIFF per program and exits 1 on any DIFF.
set -euo pipefail
export MSYS_NO_PATHCONV=1      # Git Bash would rewrite /system/bin/linker64 into a Windows path
HERE="$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd))"
SUMS="$HERE/../SHA256SUMS.txt"
OUT="${1:-$(mktemp -d)}"
mkdir -p "$OUT/stub"
if [ -n "${Z:-}" ]; then ZIG=("$Z" -m ziglang)
elif command -v zig >/dev/null 2>&1; then ZIG=(zig)
else ZIG=("${PY:-python3}" -m ziglang); fi
echo "zig $("${ZIG[@]}" version), output in $OUT"
ZCC() { "${ZIG[@]}" cc "$@"; }
ZCCM() {   # ZCCM <original folder> args...: zig cc with the current folder mapped to the original build folder
  local to="$1" p; shift; p="$(pwd -W 2>/dev/null || pwd)"
  ZCC "-ffile-prefix-map=$p=$to" "-ffile-prefix-map=${p//\//\\}=$to" "$@"
}
FAIL=0
check() {   # check <built file> <name in SHA256SUMS.txt>
  local want got
  want="$(awk -v f="$2" '{ n = $2; sub(/^\*/, "", n); if (n == f) print $1 }' "$SUMS")"
  got="$(sha256sum "$1" | cut -d' ' -f1)"
  if [ -n "$want" ] && [ "$got" = "$want" ]; then echo "EQUAL  $2"; else echo "DIFF   $2 (built $got)"; FAIL=1; fi
}
A53=(-target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static
     -fno-stack-protector -Wall -Wextra)

# receiver daemon with the colour stage (stream/daemon_build.sh final)
read -r -a XF <<< "${DAEMON_CFLAGS:-}"     # empty by default: the same command as before
(cd "$HERE/daemon_c1" && ZCC "${A53[@]}" ${XF[@]+"${XF[@]}"} -s -o "$OUT/daemon_s2_sdr_daemon_c1" \
    s2_sdr_daemon.c fm_cvbs_demod.c analog_routes.c cvbs_snap.c stream/cvbs_stream.c)
check "$OUT/daemon_s2_sdr_daemon_c1" daemon_s2_sdr_daemon_c1

# video writer with the NV12 UV plane (stream/plane/build.sh)
TGT=(-target aarch64-linux-none -mcpu=cortex_a55)
STUBF=("${TGT[@]}" -O1 -fPIC -ffreestanding -fno-builtin -nostdlib -shared -Wno-incompatible-library-redeclaration
       -Wno-builtin-requires-header)
CF=("${TGT[@]}" -O2 -fPIC -ffreestanding -fno-stack-protector -fno-builtin-printf -Wall -Wextra -Wno-unused-parameter)
LDF=(-nostdlib -fPIE -pie -Wl,--dynamic-linker=/system/bin/linker64 -Wl,--hash-style=both -Wl,-z,now -Wl,-z,relro
     -Wl,--no-undefined -Wl,--as-needed)
(cd "$HERE/writer/stream/plane" &&
  ZCC "${STUBF[@]}" -DSTUB_LIBC -Wl,-soname,libc.so -o "$OUT/stub/libc.so" stub_libc.c &&
  ZCC "${STUBF[@]}" -DSTUB_LIBDL -Wl,-soname,libdl.so -o "$OUT/stub/libdl.so" stub_libc.c &&
  ZCCM C:/dev/_wt/colour-live/stream/plane "${CF[@]}" "${LDF[@]}" -o "$OUT/sdr_plane_out_c1" crt_bionic.c \
      sdr_plane_out.c "$OUT/stub/libc.so" "$OUT/stub/libdl.so")
check "$OUT/sdr_plane_out_c1" sdr_plane_out_c1
exit $FAIL
