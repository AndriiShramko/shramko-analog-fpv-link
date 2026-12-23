#!/usr/bin/env bash
# build_v04.sh - builds the two goggles binaries of Shramko Analog FPV Link v0.4 from the sources in this folder.
# SPDX-License-Identifier: AGPL-3.0-or-later
#
#   bin/analog_view     aarch64 Android (bionic) PIE: radio loader + FM/CVBS decoder + display writer
#   bin/radio_hook.bin  Cortex-M7 image the loader puts into the Sparrow2 radio's RAM at 0x51000 (volatile)
#
# Sources: tinkerglass-analog/ = the tinkglass analog mod (view, radio hook) at v0.8.1 (5f036ad2, mod repo) plus
# the SDK headers and files_lock.h at f5042f0 (platform repo); AGPL-3.0-or-later, view/ also carries
# LAP87/OpenDJI MIT code (view/LICENSE.OpenDJI); hook/ carries GPL-3.0 N3 code (LICENSE.analog-n3);
# the patches listed in PATCHES.md are all behind -DSHRAMKO_STANDALONE. Flags are the mod's own
# (host/cli/src/build.ts) plus SHRAMKO_STANDALONE and -ffile-prefix-map, so no build-machine path
# ends up in the binaries.
#
# Toolchain: Android NDK r27d (27.3.13750724), its clang, ld.lld, llvm-objcopy, llvm-strip, llvm-readelf.
#   NDK=<ndk folder> bash build_v04.sh            (default NDK: C:/dev/_tools/android-ndk-r27d)
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SRC=$HERE/tinkerglass-analog
OUT=${OUT:-$HERE/../bin}
NDK=${NDK:-C:/dev/_tools/android-ndk-r27d}
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) HOST=windows-x86_64; X=.exe;; Darwin) HOST=darwin-x86_64; X=;; *) HOST=linux-x86_64; X=;; esac
TB=$NDK/toolchains/llvm/prebuilt/$HOST/bin
CC=$TB/clang$X
[ -x "$CC" ] || { echo "no NDK clang at $CC (set NDK=)"; exit 1; }
grep -q 'Pkg.Revision = 27.3.13750724' "$NDK/source.properties" || echo "WARNING: not NDK r27d, the binaries will not match SHA256SUMS.txt"
mkdir -p "$OUT"
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT

# no build-machine path in the binaries
MAP="-ffile-prefix-map=$SRC=tinkerglass-analog -ffile-prefix-map=$HERE=."

# --- analog_view (tinkerglass COMMON + LD, unit cflags -O3 -DCVBS_OUT_YUV, libs dl m) ---
COMMON="-O2 -g0 -Wall -Wextra -Wno-unused-parameter -std=gnu11 -ffunction-sections -fdata-sections -fstack-protector-strong -D_FORTIFY_SOURCE=2"
LD="-Wl,--gc-sections -Wl,-z,max-page-size=4096 -Wl,--build-id=none -Wl,-z,relro,-z,now"
UNIT="-O3 -DCVBS_OUT_YUV -DSHRAMKO_STANDALONE -DTG_BUILD_VERSION=\"shramko-v0.4\""
OBJS=()
for c in "$SRC"/capture.c "$SRC"/movtime.c "$SRC"/view/*.c; do
  o=$WORK/$(basename "$c" .c).o
  # shellcheck disable=SC2086
  "$CC" --target=aarch64-linux-android28 $COMMON $UNIT $MAP -I "$SRC/sdk" -I "$SRC/gen" -fPIE -c -o "$o" "$c"
  OBJS+=("$o")
done
# shellcheck disable=SC2086
"$CC" --target=aarch64-linux-android28 $COMMON $UNIT -fPIE -pie $LD -Qunused-arguments -o "$OUT/analog_view" "${OBJS[@]}" -ldl -lm
"$TB/llvm-strip$X" --strip-all "$OUT/analog_view"
NEED=$("$TB/llvm-readelf$X" -d "$OUT/analog_view" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | tr '\n' ' ')
echo "analog_view NEEDED: $NEED"
for n in $NEED; do case "$n" in libc.so|libdl.so|libm.so) ;; *) echo "analog_view needs $n: not allowed"; exit 1;; esac; done
"$TB/llvm-readelf$X" -d "$OUT/analog_view" | grep -q TEXTREL && { echo "analog_view has text relocations"; exit 1; }

# --- libshramko_gui.so (source/gui_hide: tinkerglass display.c's GUI hide, LD_PRELOADed into dji_glasses) ---
# shellcheck disable=SC2086
"$CC" --target=aarch64-linux-android28 $COMMON $MAP -fPIC -shared -fvisibility=hidden $LD -Qunused-arguments \
  -o "$OUT/libshramko_gui.so" "$HERE/gui_hide/shramko_gui.c" -ldl 2>&1 | grep -v "^$" || true
[ -f "$OUT/libshramko_gui.so" ] || { echo "libshramko_gui.so did not build"; exit 1; }
"$TB/llvm-strip$X" --strip-unneeded "$OUT/libshramko_gui.so"
"$TB/llvm-readelf$X" --dyn-syms "$OUT/libshramko_gui.so" | grep -q " duss_hal_display_push_frame$" || { echo "libshramko_gui.so does not export push_frame"; exit 1; }

# --- radio_hook.bin (tinkerglass images recipe; unpatched source) ---
"$CC" --target=armv7em-none-eabi -mcpu=cortex-m7 -mthumb -mfloat-abi=soft -O2 -ffreestanding -fno-builtin \
  -std=gnu11 -Wall -Wextra -Werror $MAP -c -o "$WORK/hook.o" "$SRC/hook/hook.c"
"$TB/ld.lld$X" -T "$SRC/hook/hook.ld" -o "$WORK/hook.elf" "$WORK/hook.o"
"$TB/llvm-objcopy$X" -O binary "$WORK/hook.elf" "$OUT/radio_hook.bin"
SZ=$(wc -c < "$OUT/radio_hook.bin" | tr -d ' ')
[ "$SZ" -le 24576 ] || { echo "radio_hook.bin: $SZ bytes, 24576 at most"; exit 1; }
echo "radio_hook.bin: $SZ bytes"

# --- no build path inside ---
for f in "$OUT/analog_view" "$OUT/radio_hook.bin" "$OUT/libshramko_gui.so"; do
  if grep -aqiE 'C:[/\\]|/home/|/Users/|_tools|android-ndk' "$f"; then echo "$f carries a build-machine path"; exit 1; fi
done
(cd "$OUT" && sha256sum analog_view radio_hook.bin libshramko_gui.so)
