#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# build.sh - reproduce the Goggles 2 (ZV900 / Pigeon) receive/display binaries from the vendored OpenDJI source
# (source/opendji/, MIT; commit pinned in source/opendji/UPSTREAM-MANIFEST.txt). It writes them to bin/ and
# pins their SHA-256 in bin/SHA256SUMS.txt. Nothing here touches a device, and nothing here is the radio-die
# bring-up: the volatile die staging-partition write and the RTA7 die hook are OpenDJI's own bench step, which
# this project does not ship (see README.md / NOTICE.md).
#
# The flags match OpenDJI's own sdr/build.sh and mods/Makefile at the pinned commit, so a build here equals a build
# of upstream at that commit. Run it twice: the output is byte-identical (no build-id, no embedded timestamps).
#
# Toolchains (both free):
#   - Android NDK r26d  : aarch64-static daemon/adb + the bionic .so UI mods. Set NDK_BIN to
#     <ndk>/toolchains/llvm/prebuilt/<host>/bin, or set ANDROID_NDK_HOME / ANDROID_NDK_ROOT.
#   - arm-none-eabi-gcc : the Cortex-A7 on-die streamer (naked-function asm; LLVM/clang cannot build it).
#     Install the Arm GNU Toolchain and put arm-none-eabi-gcc on PATH, or set ARM_GCC / ARM_OBJCOPY.
#
# Usage: bash build.sh            # build everything; fail if a toolchain is missing
#        bash build.sh --check    # only report which toolchains are present
set -euo pipefail
cd "$(dirname "$0")"

SRC="source/opendji"
OUT="bin"
# NDK toolchain bin dir: set NDK_BIN, or ANDROID_NDK_HOME / ANDROID_NDK_ROOT (r26d).
_ndk_root="${ANDROID_NDK_HOME:-${ANDROID_NDK_ROOT:-}}"
if [ -n "${NDK_BIN:-}" ]; then :; elif [ -n "$_ndk_root" ]; then
    for h in windows-x86_64 linux-x86_64 darwin-x86_64; do
        [ -d "$_ndk_root/toolchains/llvm/prebuilt/$h/bin" ] && NDK_BIN="$_ndk_root/toolchains/llvm/prebuilt/$h/bin" && break
    done
fi
NDK_BIN="${NDK_BIN:-}"
CLANG="${CLANG:-$NDK_BIN/clang}"
ANDROID_CLANG="${ANDROID_CLANG:-$NDK_BIN/aarch64-linux-android28-clang}"
OBJCOPY_LLVM="${OBJCOPY_LLVM:-$NDK_BIN/llvm-objcopy}"
ARM_GCC="${ARM_GCC:-arm-none-eabi-gcc}"
ARM_OBJCOPY="${ARM_OBJCOPY:-arm-none-eabi-objcopy}"

# On Windows the NDK clang driver is a .cmd wrapper; prefer it when the bare name is not executable.
pick() { if command -v "$1" >/dev/null 2>&1; then echo "$1"; elif [ -f "$1" ]; then echo "$1"; \
         elif [ -f "$1.cmd" ]; then echo "$1.cmd"; elif [ -f "$1.exe" ]; then echo "$1.exe"; else echo ""; fi; }
CLANG="$(pick "$CLANG")"
ANDROID_CLANG="$(pick "$ANDROID_CLANG")"
OBJCOPY_LLVM="$(pick "$OBJCOPY_LLVM")"
ARM_GCC="$(pick "$ARM_GCC")"
ARM_OBJCOPY="$(pick "$ARM_OBJCOPY")"

have_clang=0; [ -n "$CLANG" ] && [ -n "$ANDROID_CLANG" ] && [ -n "$OBJCOPY_LLVM" ] && have_clang=1
have_arm=0;   [ -n "$ARM_GCC" ] && [ -n "$ARM_OBJCOPY" ] && have_arm=1

echo "NDK clang:        ${CLANG:-MISSING}"
echo "NDK android clang:${ANDROID_CLANG:-MISSING}"
echo "arm-none-eabi-gcc:${ARM_GCC:-MISSING}"
if [ "${1:-}" = "--check" ]; then
    [ "$have_clang" = 1 ] && [ "$have_arm" = 1 ] && echo "OK: both toolchains present" || echo "MISSING a toolchain"
    exit 0
fi
if [ "$have_clang" != 1 ]; then echo "ERROR: Android NDK clang/llvm-objcopy not found (set NDK_BIN)" >&2; exit 1; fi
if [ "$have_arm" != 1 ]; then echo "ERROR: arm-none-eabi-gcc/objcopy not found (set ARM_GCC/ARM_OBJCOPY)" >&2; exit 1; fi

rm -rf "$OUT"; mkdir -p "$OUT"

# Deterministic flags (no build-id, fixed page size), identical to upstream's G2 targets.
AARCH64="--target=aarch64-linux-gnu -mcpu=cortex-a53 -mtune=cortex-a55 -O3 -Wall -Wextra \
 -fno-stack-protector -ffreestanding -fno-builtin -nostdlib -static -fuse-ld=lld \
 -Wl,--build-id=none -Wl,-z,noseparate-code -Wl,-z,max-page-size=4096"
ARMA7="-mcpu=cortex-a7 -marm -ffreestanding -nostdlib -Wall -Wextra"
SO="-O2 -Wall -Wextra -fPIC -fvisibility=hidden -shared -Wl,--build-id=none"

echo "[1/6] pigeon_adb (aarch64)"
# shellcheck disable=SC2086
"$CLANG" $AARCH64 "$SRC/sdr/pigeon_adb.c" -o "$OUT/pigeon_adb"
echo "[2/6] pigeon_sdr_daemon (aarch64 + fm_cvbs_demod)"
# shellcheck disable=SC2086
"$CLANG" $AARCH64 -I"$SRC/sdr" "$SRC/sdr/pigeon_sdr_daemon.c" "$SRC/sdr/fm_cvbs_demod.c" -o "$OUT/pigeon_sdr_daemon"
echo "[3/6] pigeon_iq_tx (Cortex-A7 Linux, static)"
# shellcheck disable=SC2086
"$ARM_GCC" $ARMA7 -O3 -fno-builtin -static -Wl,--build-id=none -Wl,-e,_start "$SRC/sdr/pigeon_iq_tx.c" \
    -o "$OUT/pigeon_iq_tx"
echo "[4/6] libodji_loader.so (bionic)"
# shellcheck disable=SC2086
"$ANDROID_CLANG" $SO -I"$SRC/mods" -DODJI_LOADER "$SRC/mods/loader/loader.c" -o "$OUT/libodji_loader.so"
echo "[5/6] mod_display_hook.so (bionic)"
# shellcheck disable=SC2086
"$ANDROID_CLANG" $SO -I"$SRC/mods" "$SRC/mods/mods/display-hook/display_hook.c" -o "$OUT/mod_display_hook.so"
echo "[6/6] mod_sdr_view.so (bionic)"
# shellcheck disable=SC2086
"$ANDROID_CLANG" $SO -I"$SRC/mods" "$SRC/mods/mods/sdr-view/sdr_view.c" -o "$OUT/mod_sdr_view.so"
# The video0 route is optional; build it too so --route video0 works.
echo "[+]  mod_g2_video0.so (bionic, optional route)"
# shellcheck disable=SC2086
"$ANDROID_CLANG" $SO -I"$SRC/mods" "$SRC/mods/mods/g2-video0/g2_video0.c" -o "$OUT/mod_g2_video0.so"

( cd "$OUT" && sha256sum pigeon_adb pigeon_sdr_daemon pigeon_iq_tx \
    libodji_loader.so mod_display_hook.so mod_sdr_view.so mod_g2_video0.so > SHA256SUMS.txt )
echo "Built $(wc -l < "$OUT/SHA256SUMS.txt") binaries into $OUT/:"
cat "$OUT/SHA256SUMS.txt"
