#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# rebuild.sh -- rebuild the goggles programs of release v0.3.1-alpha from the source in this folder and compare
# each one with ../SHA256SUMS.txt. Needs zig 0.17.1 (`pip install ziglang==0.17.1`, or a `zig` on PATH, or Z=<python
# with ziglang>). The two OpenDJI programs (bringup/s2_usb3_ctl, bin/die_probe) need clang; they are built only
# when `clang` is on PATH.
#
#   bash source/rebuild.sh [output folder]
#
# Prints EQUAL or DIFF per program and exits 1 on any DIFF. The build commands are the ones the lane build scripts
# ran (copies of those scripts are next to the source: stream/ap_build.sh, stream/daemon_build.sh,
# stream/plane/build.sh). The control program and the writer keep the build folder in their debug strings; the
# original folder was C:/dev/ggl-analog-fix, so those two builds map the folder to that name.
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
check() {   # check <built file> <path in SHA256SUMS.txt>
  local want got
  want="$(awk -v f="$2" '{ n = $2; sub(/^\*/, "", n); if (n == f) print $1 }' "$SUMS")"
  got="$(sha256sum "$1" | cut -d' ' -f1)"
  if [ -n "$want" ] && [ "$got" = "$want" ]; then echo "EQUAL  $2"; else echo "DIFF   $2 (built $got)"; FAIL=1; fi
}

M7=(-target thumb-freestanding-eabi -mcpu=cortex_m7 -Os -g -ffreestanding -fno-builtin -nostdlib -Wall -Wextra)
A53=(-target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static
     -fno-stack-protector -Wall -Wextra)

for h in r13 r9 r8b; do   # Sparrow2 radio hooks (stream/ap_build.sh, "hook g3")
  (cd "$HERE/hook_$h" && ZCC "${M7[@]}" -DTARGET_G3_1400 -T s2_ap_hook.ld -Wl,--entry=odji_omc_hook s2_ap_hook.c \
      -o "$OUT/hook_$h.elf")
  "${ZIG[@]}" objcopy -O binary "$OUT/hook_$h.elf" "$OUT/s2_ap_hook_g3_$h.bin"
  check "$OUT/s2_ap_hook_g3_$h.bin" "bringup/hooks/s2_ap_hook_g3_$h.bin"
done

# control program (stream/ap_build.sh, "s2_usb3_ctl")
for b in b13 b9; do
  (cd "$HERE/ctl_$b" && ZCCM C:/dev/ggl-analog-fix "${A53[@]}" -Wl,--entry=_start s2_usb3_ctl.c -o "$OUT/s2_usb3_ctl_$b")
  check "$OUT/s2_usb3_ctl_$b" "bin/s2_usb3_ctl_$b"
done

# receiver daemon (stream/daemon_build.sh final)
(cd "$HERE/daemon_r13gw" && ZCC "${A53[@]}" -s -o "$OUT/daemon_s2_sdr_daemon_r13gw" \
    s2_sdr_daemon.c fm_cvbs_demod.c analog_routes.c cvbs_snap.c stream/cvbs_stream.c)
check "$OUT/daemon_s2_sdr_daemon_r13gw" bin/daemon_s2_sdr_daemon_r13gw

# video writer (stream/plane/build.sh): link stubs for bionic libc / libdl, then the program
TGT=(-target aarch64-linux-none -mcpu=cortex_a55)
STUBF=("${TGT[@]}" -O1 -fPIC -ffreestanding -fno-builtin -nostdlib -shared -Wno-incompatible-library-redeclaration
       -Wno-builtin-requires-header)
CF=("${TGT[@]}" -O2 -fPIC -ffreestanding -fno-stack-protector -fno-builtin-printf -Wall -Wextra -Wno-unused-parameter)
LDF=(-nostdlib -fPIE -pie -Wl,--dynamic-linker=/system/bin/linker64 -Wl,--hash-style=both -Wl,-z,now -Wl,-z,relro
     -Wl,--no-undefined -Wl,--as-needed)
(cd "$HERE/writer/stream/plane" &&
  ZCC "${STUBF[@]}" -DSTUB_LIBC -Wl,-soname,libc.so -o "$OUT/stub/libc.so" stub_libc.c &&
  ZCC "${STUBF[@]}" -DSTUB_LIBDL -Wl,-soname,libdl.so -o "$OUT/stub/libdl.so" stub_libc.c &&
  ZCCM C:/dev/ggl-analog-fix/stream/plane "${CF[@]}" "${LDF[@]}" -o "$OUT/sdr_plane_out" crt_bionic.c sdr_plane_out.c \
      "$OUT/stub/libc.so" "$OUT/stub/libdl.so")
check "$OUT/sdr_plane_out" bin/sdr_plane_out

# OpenDJI programs, unchanged upstream source, upstream build commands (clang only)
if command -v clang >/dev/null 2>&1; then
  OC=(--target=aarch64-linux-gnu -mcpu=cortex-a53 -Wall -fno-stack-protector -nostdlib -nostdinc -fno-builtin -static
      -Wl,--build-id=none -Wl,-z,noseparate-code -Wl,-z,max-page-size=4096)
  (cd "$HERE/bringup_ctl" && clang "${OC[@]}" -O2 -Wextra -o "$OUT/s2_usb3_ctl" s2_usb3_ctl.c)
  check "$OUT/s2_usb3_ctl" bringup/s2_usb3_ctl
  (cd "$HERE/die_probe" && clang "${OC[@]}" -O2 -o "$OUT/die_probe" die_probe.c)
  check "$OUT/die_probe" bin/die_probe
else
  echo "SKIP   bringup/s2_usb3_ctl, bin/die_probe (no clang; OpenDJI source and build.sh are in bringup_ctl/ and die_probe/)"
fi
[ "$FAIL" = 0 ] && echo "rebuild: all built programs EQUAL" || echo "rebuild: DIFF found"
exit "$FAIL"
