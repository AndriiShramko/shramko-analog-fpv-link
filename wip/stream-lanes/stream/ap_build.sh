#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# ap_build.sh -- lane B builds with zig: the AP hook (g3 + N3), the unchanged hook for comparison, s2_usb3_ctl,
# the host kernel test (+ negative control) and the M7 kernel assembly. Output in $OUT (default stream/ap_out).
set -euo pipefail
cd "$(dirname "$0")/.."
Z="${Z:-C:/Program Files/WindowsApps/PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0/python3.11.exe}"
OUT="${OUT:-stream/ap_out}"
mkdir -p "$OUT"
ZCC() { "$Z" -m ziglang cc "$@"; }
M7="-target thumb-freestanding-eabi -mcpu=cortex_m7 -Os -g -ffreestanding -fno-builtin -nostdlib -Wall -Wextra"
LD="-T s2_ap_hook.ld -Wl,--entry=odji_omc_hook"
SYMS="odji_omc_hook odji_sdr_task run_iq_stream_ph run_ap_bench run_ap_probe __bss_start __bss_end"

echo "== hook g3 (TARGET_G3_1400)"
ZCC $M7 -DTARGET_G3_1400 $LD s2_ap_hook.c -o "$OUT/s2_ap_hook_g3.elf"
"$Z" -m ziglang objcopy -O binary "$OUT/s2_ap_hook_g3.elf" "$OUT/s2_ap_hook_g3.bin"
python3 -P stream/ap_elfinfo.py "$OUT/s2_ap_hook_g3.elf" $SYMS
echo "bin $(stat -c%s "$OUT/s2_ap_hook_g3.bin") bytes"

echo "== hook N3"
ZCC $M7 $LD s2_ap_hook.c -o "$OUT/s2_ap_hook.elf"
"$Z" -m ziglang objcopy -O binary "$OUT/s2_ap_hook.elf" "$OUT/s2_ap_hook.bin"
echo "bin $(stat -c%s "$OUT/s2_ap_hook.bin") bytes"

if [ -f ../ggl-analog-fix.bak-1810/s2_ap_hook.c ]; then
    echo "== unchanged hook g3 (backup source), same flags"
    ZCC $M7 -DTARGET_G3_1400 $LD -I. ../ggl-analog-fix.bak-1810/s2_ap_hook.c -o "$OUT/orig_g3.elf"
    "$Z" -m ziglang objcopy -O binary "$OUT/orig_g3.elf" "$OUT/orig_g3.bin"
    python3 -P stream/ap_elfinfo.py "$OUT/orig_g3.elf" odji_omc_hook __bss_start __bss_end
    echo "bin $(stat -c%s "$OUT/orig_g3.bin") bytes"
fi

echo "== M7 kernel assembly"
ZCC $M7 -S stream/ap_kern_m7.c -o "$OUT/ap_kern_m7.s"

echo "== s2_usb3_ctl (aarch64, freestanding)"
ZCC -target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static \
    -fno-stack-protector -Wall -Wextra -Wl,--entry=_start s2_usb3_ctl.c -o "$OUT/s2_usb3_ctl"
echo "s2_usb3_ctl $(stat -c%s "$OUT/s2_usb3_ctl") bytes"

echo "== host kernel test"
ZCC -target x86_64-windows-gnu -O2 -Wall -Wextra stream/ap_ph_kernel_test.c -o "$OUT/ap_ph_kernel_test.exe"
"$OUT/ap_ph_kernel_test.exe"
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_CONTROL stream/ap_ph_kernel_test.c -o "$OUT/ap_ph_kernel_test_neg.exe"
if "$OUT/ap_ph_kernel_test_neg.exe" > "$OUT/neg.txt"; then echo "NEG BAD (mutated kernel passed)"; exit 1; fi
echo "NEG OK (mutated hand-off fails): $(grep RESULT "$OUT/neg.txt")"
# negative control 2: the old record-loop wrap (rd_off += n; if (>= steps) -= steps; no clamp in apk_chunk)
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_WRAP stream/ap_ph_kernel_test.c -o "$OUT/ap_ph_kernel_test_negwrap.exe"
if "$OUT/ap_ph_kernel_test_negwrap.exe" > "$OUT/negwrap.txt"; then echo "NEG BAD (old wrap passed)"; exit 1; fi
grep "T4a" "$OUT/negwrap.txt"
echo "NEG OK (old wrap fails): $(grep RESULT "$OUT/negwrap.txt")"
# round 2 negative controls: each macro puts back one old behaviour of the stream driver; its T5 line must FAIL
for M in NOYIELD:T5a MIDSTOP:T5b GUARD:T5g FOREIGN:T5g QFIELD:T5h LAPS:T5j BW:T5k; do
    MAC="${M%%:*}"; TAG="${M##*:}"
    ZCC -target x86_64-windows-gnu -O2 "-DAPK_NEG_$MAC" stream/ap_ph_kernel_test.c -o "$OUT/neg_$MAC.exe"
    if "$OUT/neg_$MAC.exe" > "$OUT/neg_$MAC.txt"; then echo "NEG BAD ($MAC passed)"; exit 1; fi
    if ! grep "^$TAG" "$OUT/neg_$MAC.txt" | grep -q "FAIL$"; then echo "NEG BAD ($MAC: $TAG did not fail)"; exit 1; fi
    echo "NEG OK ($MAC): $(grep "^$TAG" "$OUT/neg_$MAC.txt" | cut -c1-160)"
done
echo "== sha256"
sha256sum "$OUT/s2_ap_hook_g3.bin" "$OUT/s2_ap_hook.bin"
