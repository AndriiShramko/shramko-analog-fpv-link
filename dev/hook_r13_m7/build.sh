#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# build.sh -- development build of the r13 M7 hook with the ABS8-D2 opt-ins (NOT part of release v0.3.1).
#
# The published release folder release/v0.3.1 is not touched. This script copies release/v0.3.1/source/hook_r13 into
# a build folder, checks every copied file against release/v0.3.1/SHA256SUMS.txt (so the base is exactly the
# release), checks that the release copies of the two forked headers are still the pinned fork base, overlays the
# two development headers of this folder (stream/ap_abs8_kernel.h, stream/ap_ph_kernel.h) and builds with the release's command (source/rebuild.sh: zig 0.17.1, thumb cortex-m7 -Os, -DTARGET_G3_1400).
#
#   bash dev/hook_r13_m7/build.sh OUT [opt-in flags...]
#     no flags                      -> must be byte-identical to bringup/hooks/s2_ap_hook_g3_r13.bin (checked, exit 1 if not)
#     -DABS8_D2_HB=1                -> half-band D2 instead of the pair average
#     -DABS8_DCTRK=1 -DABS8_NO_PLAIN=1   -> per-line I/Q DC tracker (needs NO_PLAIN to fit the 24 KiB ITCM)
#   Z=<python with ziglang> or a `zig` on PATH, as rebuild.sh.
#
# Prints size, sha256, __bss_end and the ITCM / .bss limit checks. Nothing here talks to a device. An opt-in build
# is refused by the release start script as is (analog_common.sh requires the 24380 B r13 hook), and the release
# fw_gate needs 01.00.1400; see dev/hook_r13_m7/tools/run_m7_test.sh for the host tests.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
REL="$ROOT/release/v0.3.1"; SUMS="$REL/SHA256SUMS.txt"
OUT="${1:?usage: build.sh OUT [-DABS8_D2_HB=1] [-DABS8_DCTRK=1 -DABS8_NO_PLAIN=1]}"; shift
FLAGS=("$@")
OUT="$(mkdir -p "$OUT" && cd "$OUT" && pwd)"
for f in "${FLAGS[@]}"; do
  case "$f" in -DABS8_D2_HB=1|-DABS8_DCTRK=1|-DABS8_NO_PLAIN=1) ;; *) echo "REFUSED: unknown flag $f"; exit 2;; esac
done
if [ -n "${Z:-}" ]; then ZIG=("$Z" -m ziglang)
elif command -v zig >/dev/null 2>&1; then ZIG=(zig)
else ZIG=("${PY:-python3}" -m ziglang); fi
SRC="$OUT/src"; rm -rf "$SRC"; mkdir -p "$SRC"
cp -r "$REL/source/hook_r13/." "$SRC/"
bad=0
while IFS= read -r rel; do
  want="$(awk -v f="source/hook_r13/$rel" '{ n = $2; sub(/^\*/, "", n); if (n == f) print $1 }' "$SUMS")"
  got="$(sha256sum "$SRC/$rel" | cut -d' ' -f1)"
  if [ -z "$want" ] || [ "$want" != "$got" ]; then echo "REFUSED: release file differs from SHA256SUMS.txt: $rel"; bad=1; fi
done < <(cd "$SRC" && find . -type f | sed 's|^\./||' | sort)
[ "$bad" = 0 ] || exit 1
echo "base: release/v0.3.1/source/hook_r13 matches SHA256SUMS.txt"
# The two dev headers are full copies of these release headers plus the opt-ins. If the release copies change (even
# with SHA256SUMS.txt regenerated), the overlay below would silently undo that change, so the fork base is pinned.
FORK_ABS8=bac5ad77a52e8ce2de8922d65fbe977c5d26362c9d9395f122d6fb2cb305d91c   # stream/ap_abs8_kernel.h at 1ca8980
FORK_PH=7e645bd33c4142b15cc6d8f02e6662aae653fd01a9094437d68714c6c329e81c     # stream/ap_ph_kernel.h at 1ca8980
for pair in "ap_abs8_kernel.h:$FORK_ABS8" "ap_ph_kernel.h:$FORK_PH"; do
  h="${pair%%:*}"; got="$(sha256sum "$SRC/stream/$h" | cut -d' ' -f1)"
  if [ "$got" != "${pair#*:}" ]; then
    echo "REFUSED: release stream/$h is not the version the dev copy was forked from; re-fork the dev header"; exit 1
  fi
done
echo "fork base: release stream/ap_abs8_kernel.h and stream/ap_ph_kernel.h are the forked versions"
cp "$HERE/stream/ap_abs8_kernel.h" "$HERE/stream/ap_ph_kernel.h" "$SRC/stream/"
M7=(-target thumb-freestanding-eabi -mcpu=cortex_m7 -Os -g -ffreestanding -fno-builtin -nostdlib -Wall -Wextra)
(cd "$SRC" && "${ZIG[@]}" cc "${M7[@]}" "${FLAGS[@]}" -DTARGET_G3_1400 -T s2_ap_hook.ld -Wl,--entry=odji_omc_hook \
    s2_ap_hook.c -o "$OUT/hook_m7.elf")
"${ZIG[@]}" objcopy -O binary "$OUT/hook_m7.elf" "$OUT/s2_ap_hook_g3_m7.bin"
size=$(stat -c%s "$OUT/s2_ap_hook_g3_m7.bin"); sha=$(sha256sum "$OUT/s2_ap_hook_g3_m7.bin" | cut -d' ' -f1)
bss=$(python3 -I -c '
import struct, sys
d = open(sys.argv[1], "rb").read()
shoff, = struct.unpack_from("<I", d, 32); shentsize, shnum, shstrndx = struct.unpack_from("<HHH", d, 46)
sh = [struct.unpack_from("<IIIIIIIIII", d, shoff + i * shentsize) for i in range(shnum)]
for s in sh:
    if s[1] == 2:                                   # SHT_SYMTAB
        st = sh[s[6]]
        for i in range(s[5] // 16):
            nm, val = struct.unpack_from("<II", d, s[4] + i * 16)
            e = d.index(b"\0", st[4] + nm)
            if d[st[4] + nm:e] == b"__bss_end": print(hex(val))
' "$OUT/hook_m7.elf")
echo "flags: ${FLAGS[*]:-(none)}"
echo "bin $size B, sha256 $sha, __bss_end $bss"
[ "$size" -le 24576 ] || { echo "FAIL: ITCM overflow ($size > 24576)"; exit 1; }
[ $((bss)) -le $((0x6119de54)) ] || { echo "FAIL: .bss beyond 0x6119de54"; exit 1; }
if [ "${#FLAGS[@]}" = 0 ]; then
  want="$(awk '{ n = $2; sub(/^\*/, "", n); if (n == "bringup/hooks/s2_ap_hook_g3_r13.bin") print $1 }' "$SUMS")"
  if [ "$sha" = "$want" ]; then echo "EQUAL  default build = bringup/hooks/s2_ap_hook_g3_r13.bin"
  else echo "DIFF   default build differs from the release r13 hook"; exit 1; fi
fi
