#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# build.sh -- reproduce the DJI Goggles N3 RAM-Try payload binaries of Shramko Analog FPV Link v0.6.0 from the
# source in this folder, into ../bin/. The sources are ported from TamairNV/analog-n3 (GPL-3.0-or-later, the N3
# port of AnalG3N) and LAP87/OpenDJI (MIT); see ../NOTICE.md. Nothing here is verified on real N3 hardware:
# there is no N3 on the maintainer's bench, so the built payload is experimental and owners verify it (issue #73).
# The v0.6.0 release ships ../bin built by this script (twice, byte-identical) and pins it in ../SHA256SUMS.txt;
# an owner can rebuild it from source the same way.
#
#   bash source/build.sh                 # build everything into ../bin and ../bin/mods
#   AARCH64_CC="clang --target=aarch64-linux-android28" bash source/build.sh
#
# Toolchains (same families as TamairNV/analog-n3's sdr/build.sh and mods/Makefile):
#   - arm-none-eabi-gcc + arm-none-eabi-objcopy/nm  for the Cortex-M7 Sparrow2 radio AP hooks. These are
#     memory-critical: the hook must fit its ITCM hole and keep its exact entry symbol. clang/zig code is larger
#     and OVERFLOWS the ITCM region (measured: the N3 AP hook by ~812 B), so clang/zig CANNOT build the radio
#     hooks -- use arm-none-eabi-gcc, which is what the upstream recipe targets.
#   - an aarch64 bare-metal/bionic C compiler (AARCH64_CC) for the goggles' Linux side:
#       * s2_sdr_daemon, s2_usb3_ctl, die_probe : freestanding, static, nostdlib (NDK clang or glibc clang works).
#       * the mod .so set                       : BIONIC shared objects (NDK aarch64-linux-android clang, so the
#                                                  Android linker accepts them; a glibc cross gcc output is refused
#                                                  on-device). The upstream mods/Makefile 'docker' path is the
#                                                  reference; here we call AARCH64_CC directly.
# Every M7 build asserts its entry symbol and its size cap and STOPS on failure -- a hook that does not fit or
# whose entry moved is never written.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/../bin}"
SDR="$HERE/sdr"
MODS="$HERE/mods"
mkdir -p "$OUT/mods"

fsize() { wc -c < "$1" | tr -d ' '; }

# --- Cortex-M7 Sparrow2 AP hooks (arm-none-eabi-gcc only) ------------------------------------------
ARM_CC="${ARM_CC:-arm-none-eabi-gcc}"
ARM_OBJCOPY="${ARM_OBJCOPY:-arm-none-eabi-objcopy}"
ARM_NM="${ARM_NM:-arm-none-eabi-nm}"
if ! command -v "$ARM_CC" >/dev/null 2>&1; then
    echo "ERROR: $ARM_CC not found. The N3 radio hooks need the GNU Arm bare-metal toolchain" >&2
    echo "       (arm-none-eabi-gcc). clang/zig overflow the Cortex-M7 ITCM hole and cannot build them." >&2
    exit 2
fi
M7="-mcpu=cortex-m7 -mthumb -Os -ffreestanding -fno-builtin -nostdlib -Wall -Wextra"
build_ap() {   # build_ap <out name> <extra cflags> <ITCM cap bytes>
    local name="$1" extra="$2" cap="$3"
    (cd "$SDR" && $ARM_CC $M7 $extra -T s2_ap_hook.ld -Wl,--entry=odji_omc_hook s2_ap_hook.c -o "$OUT/$name.elf")
    "$ARM_OBJCOPY" -O binary "$OUT/$name.elf" "$OUT/$name.bin"
    local sz; sz="$(fsize "$OUT/$name.bin")"
    "$ARM_NM" "$OUT/$name.elf" | grep -qE " T odji_omc_hook" || { echo "ERROR: $name: entry odji_omc_hook missing" >&2; exit 1; }
    [ "$sz" -le "$cap" ] || { echo "ERROR: $name ($sz B) exceeds the $cap B AP ITCM hole (0x51000..0x56fff)" >&2; exit 1; }
    rm -f "$OUT/$name.elf"
    echo "built $name.bin ($sz B)"
}
build_ap s2_ap_hook ""                 24576      # N3 (zv300)
build_ap s2_ap_hook_g3 "-DTARGET_G3_1400" 24576   # G3 1400 band set, pushed alongside by the start script

# --- aarch64 Linux side: SDR daemon, USB control, die probe ---------------------------------------
AARCH64_CC="${AARCH64_CC:-}"
if [ -z "$AARCH64_CC" ]; then
    if command -v aarch64-linux-android28-clang >/dev/null 2>&1; then AARCH64_CC="aarch64-linux-android28-clang"
    elif command -v clang >/dev/null 2>&1; then AARCH64_CC="clang --target=aarch64-linux-gnu"
    else echo "ERROR: no aarch64 C compiler. Set AARCH64_CC (e.g. the NDK aarch64-linux-android28-clang)" >&2; exit 2; fi
fi
A64="-mcpu=cortex-a53 -O2 -Wall -Wextra -fno-stack-protector -nostdlib -nostdinc -fno-builtin -static \
     -Wl,--build-id=none -Wl,-z,noseparate-code -Wl,-z,max-page-size=4096"
(cd "$SDR" && $AARCH64_CC $A64 -o "$OUT/s2_usb3_ctl" s2_usb3_ctl.c) && echo "built s2_usb3_ctl ($(fsize "$OUT/s2_usb3_ctl") B)"
(cd "$SDR" && $AARCH64_CC -mcpu=cortex-a53 -mno-outline-atomics -O3 -Wall -Wextra -fno-stack-protector -ffreestanding \
     -fno-builtin -nostdlib -static -Wl,--build-id=none -Wl,-z,noseparate-code -Wl,-z,max-page-size=4096 \
     -o "$OUT/s2_sdr_daemon" s2_sdr_daemon.c cvbs/cvbs.c cvbs/cvbs_sync.c cvbs/cvbs_line.c cvbs/cvbs_field.c) \
     && echo "built s2_sdr_daemon ($(fsize "$OUT/s2_sdr_daemon") B)"
if [ -f "$SDR/die-usb/die_probe.c" ]; then
    (cd "$SDR/die-usb" && $AARCH64_CC $A64 -O2 -o "$OUT/die_probe" die_probe.c) && echo "built die_probe ($(fsize "$OUT/die_probe") B)"
fi

# the on-device volatile RF switch script is shipped as-is (no compile)
cp "$SDR/s2_rf_switch.sh" "$OUT/s2_rf_switch.sh"
echo "copied s2_rf_switch.sh"

# --- bionic aarch64 UI/SDR mods (shared objects) --------------------------------------------------
# These must be BIONIC shared objects. A glibc cross gcc output is refused by the Android linker. Use the NDK
# aarch64-linux-android clang (MODS_CC), else the same AARCH64_CC when it targets android.
MODS_CC="${MODS_CC:-$AARCH64_CC}"
MCF="-O2 -Wall -Wextra -fPIC -fvisibility=hidden -I$MODS"
MLDF="-shared"
build_mod() {   # build_mod <out .so> <main .c> [extra cflags]
    local out="$1" src="$2"; shift 2
    $MODS_CC $MCF "$@" -o "$OUT/mods/$out" "$src" $MLDF && echo "built mods/$out ($(fsize "$OUT/mods/$out") B)"
}
build_mod libodji_loader.so  "$MODS/loader/loader.c"
# The loader is preloaded from /data/local/tmp/odji/libodji_loader.so (not odji/mods/), and analog_cli_n3.py takes it
# from bin/, so it lives next to the other payload files.
mv "$OUT/mods/libodji_loader.so" "$OUT/libodji_loader.so"
build_mod mod_menu_inject.so "$MODS/mods/menu-inject/menu_inject.c" -DODJI_LOADER
build_mod mod_analog_menu.so "$MODS/mods/analog-menu/analog_menu.c"
build_mod mod_sdr_view.so    "$MODS/mods/sdr-view/sdr_view.c"
build_mod mod_input_guard.so "$MODS/mods/input-guard/input_guard.c"
build_mod mod_display_hook.so "$MODS/mods/display-hook/display_hook.c"
build_mod mod_switch_aircraft.so "$MODS/mods/switch-aircraft/switch_aircraft.c"
build_mod mod_sounds.so      "$MODS/mods/sounds/sounds.c"
build_mod mod_background.so  "$MODS/mods/background/background.c"
build_mod mod_cal_hide.so    "$MODS/mods/cal-hide/cal_hide.c"

echo
echo "N3 RAM-Try payload built into $OUT. NOT verified on N3 hardware -- owners verify (issue #73)."
echo "After building, regenerate ../SHA256SUMS.txt if the payload is to be committed to a built release."
