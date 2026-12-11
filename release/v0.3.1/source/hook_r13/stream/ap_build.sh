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

echo "== folded atan2 table (stream/fm_lut_fold.h from stream/ap_fold_gen.c)"
ZCC -target x86_64-windows-gnu -O2 -Wall -Wextra stream/ap_fold_gen.c -o "$OUT/ap_fold_gen.exe"
"$OUT/ap_fold_gen.exe" "$OUT/fm_lut_fold.h"
if [ "${FOLD_REGEN:-0}" = 1 ]; then cp "$OUT/fm_lut_fold.h" stream/fm_lut_fold.h; fi
if ! cmp -s "$OUT/fm_lut_fold.h" stream/fm_lut_fold.h; then
    echo "FAIL: stream/fm_lut_fold.h differs from the generator output (FOLD_REGEN=1 bash stream/ap_build.sh)"; exit 1
fi
echo "fm_lut_fold.h matches the generator"

echo "== hook g3 (TARGET_G3_1400)"
ZCC $M7 -DTARGET_G3_1400 $LD s2_ap_hook.c -o "$OUT/s2_ap_hook_g3.elf"
"$Z" -m ziglang objcopy -O binary "$OUT/s2_ap_hook_g3.elf" "$OUT/s2_ap_hook_g3.bin"
python3 -P stream/ap_elfinfo.py "$OUT/s2_ap_hook_g3.elf" $SYMS | tee "$OUT/syms_g3.txt"
echo "bin $(stat -c%s "$OUT/s2_ap_hook_g3.bin") bytes"
itcm_check() {   # the bin is exactly .text + .rodata (ITCM); HOOK_ITCM is 24 KiB
    local s; s=$(stat -c%s "$1")
    echo "ITCM .text+.rodata $s of 24576 bytes ($1)"
    if [ "$s" -gt 24576 ]; then echo "FAIL: ITCM overflow"; exit 1; fi
}
bss_check() {    # HOOK_RAM proven unused by the lead (2026-12-09): 0x61180000..0x6119de54
    local e; e=$(awk '$2=="__bss_end"{print $3}' "$1")
    echo "__bss_end $e (proven unused up to 0x6119de54)"
    if [ $((e)) -gt $((0x6119de54)) ]; then echo "FAIL: .bss beyond the proven range"; exit 1; fi
}
bss_check "$OUT/syms_g3.txt"
itcm_check "$OUT/s2_ap_hook_g3.bin"
echo "hook g3 size $(stat -c%s "$OUT/s2_ap_hook_g3.bin") B (margin step 0 target <= 23000 before the step 1-3 code)"
echo "== hook g3 with -DAP_HOOK_FM (the FM live path + its bench rows; compile check, not the live hook)"
if ZCC $M7 -DTARGET_G3_1400 -DAP_HOOK_FM $LD s2_ap_hook.c -o "$OUT/s2_ap_hook_g3_fm.elf" 2> "$OUT/fm_link.log"; then
    "$Z" -m ziglang objcopy -O binary "$OUT/s2_ap_hook_g3_fm.elf" "$OUT/s2_ap_hook_g3_fm.bin"
    echo "hook g3 FM build $(stat -c%s "$OUT/s2_ap_hook_g3_fm.bin") B"
elif grep -q "overflowed by" "$OUT/fm_link.log"; then   # compiles, does not fit next to the round-7 code (plan step 0)
    echo "hook g3 FM build compiles, ITCM $(grep -o 'overflowed by [0-9]* bytes' "$OUT/fm_link.log") (expected)"
else
    cat "$OUT/fm_link.log"; echo "FAIL: FM build does not compile"; exit 1
fi
if [ "${HOOK_ONLY:-0}" = 1 ]; then sha256sum "$OUT/s2_ap_hook_g3.bin"; exit 0; fi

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
# round 11 review: the NEG mutants below skip T13 (AP_T13=0) unless they target it (AP_T13=1: T13 only)
export AP_T13=0
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_CONTROL stream/ap_ph_kernel_test.c -o "$OUT/ap_ph_kernel_test_neg.exe"
if "$OUT/ap_ph_kernel_test_neg.exe" > "$OUT/neg.txt"; then echo "NEG BAD (mutated kernel passed)"; exit 1; fi
echo "NEG OK (mutated hand-off fails): $(grep RESULT "$OUT/neg.txt")"
# negative control 2: the old record-loop wrap (rd_off += n; if (>= steps) -= steps; no clamp in apk_chunk)
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_WRAP stream/ap_ph_kernel_test.c -o "$OUT/ap_ph_kernel_test_negwrap.exe"
if "$OUT/ap_ph_kernel_test_negwrap.exe" > "$OUT/negwrap.txt"; then echo "NEG BAD (old wrap passed)"; exit 1; fi
grep "T4a" "$OUT/negwrap.txt"
echo "NEG OK (old wrap fails): $(grep RESULT "$OUT/negwrap.txt")"
# round 2 negative controls: each macro puts back one old behaviour of the stream driver; its T5 line must FAIL
# round 7: WCYC (write cycles not summed) fails the accounting T5l; NOYIELD (no zero-tick yield) and SAFE (no safety
# sleep: a stop is never seen under a deficit) fail T5m
# round 8: TRK (no clock check of pointer readings) fails T5n
# Y0FULL (one VTASK_DELAY(1) as the safety sleep) and Y0SKIP (old skip rule: 3-chunk holes) fail T5o
# round 8 step 3: PIECE (one write per record) and SLOT2 (2 record slots: a write source changed in flight) fail T5p-d
# round 9: ARM2GAP (no stop hold before the latch release) fails T11b (H1 engine), ARM2WAIT (round 8's single 100-tick
# wait) fails T11c (H2 engine)
# round 11: X2RESYNC (no skip around a 1x<->2x flip, old-segment stride ignored) fails T13d
# round 12 (X2 v2 replaced the round-11 pointer-rate classifier and its mutants X2CLS / X2RUN1): NFMARGIN (no margin at a
# rate change) fails T13d-nl (CUR_NF 0.3 tick off the rate change), NFPEND (an unlearned NF between two NFs of one rate
# not skipped) fails T14f
# round 12 review: LIM4 (the round-12 clock limit: 4x only below a quarter lap, no cap) fails T14g (a 3.4-7.8 tick
# reading interval in a 2x state: refused until the ring wraps, wr_idx one lap behind)
# round 12 step 3: SKIP2 (flag ignored) fails T5o-skip2 (backlog max 3.96 chunks, not < 3.46)
# round 12 step 2: TM (apk_tm off: no stall counted) fails T15a-s12 (GOOD, 12-tick stalls: index 6.9 % short of air)
# round 12 part-2 review: D2VOUT (the D2 parity advance also counted in vout without X2) fails T10d (pointer clock of
# varying parity: odd starts, payloads off the index)
# round 10: DIAG (verdict without the 2x class = a start-only check) fails T12b, LONG (ARM2 ignores the long hold) fails T12f
# round 13 review: X2RC (X2 kept with RING_C, as before the review) fails T5g-c (cfg x2 must be 0 on the C ring)
for M in RINGC:T5g-c X2RC:T5g-c D2VOUT:T10d SKIP2:T5o-skip2 TM:T15a-s12 LIM4:T14g NFMARGIN:T13d-nl NFPEND:T14f X2RESYNC:T13d DIAG:T12b LONG:T12f ARM2GAP:T11b ARM2WAIT:T11c PIECE:T5p-d SLOT2:T5p-d TRK:T5n Y0FULL:T5o Y0SKIP:T5o NOYIELD:T5a NOYIELD:T5m SAFE:T5m WCYC:T5l QFLOOR:T3f MIDSTOP:T5b GUARD:T5g FOREIGN:T5g QFIELD:T5h LAPS:T5j BW:T5k; do
    MAC="${M%%:*}"; TAG="${M##*:}"
    ZCC -target x86_64-windows-gnu -O2 "-DAPK_NEG_$MAC" stream/ap_ph_kernel_test.c -o "$OUT/neg_$MAC.exe"
    T13ENV=0; case "$TAG" in T13*|T14*|T15*) T13ENV=1;; esac
    if AP_T13=$T13ENV "$OUT/neg_$MAC.exe" > "$OUT/neg_$MAC.txt"; then echo "NEG BAD ($MAC passed)"; exit 1; fi
    if ! grep "^$TAG" "$OUT/neg_$MAC.txt" | grep -q "FAIL$"; then echo "NEG BAD ($MAC: $TAG did not fail)"; exit 1; fi
    echo "NEG OK ($MAC): $(grep "^$TAG" "$OUT/neg_$MAC.txt" | cut -c1-160)"
done
# speed round negative control: the folded table with one fixup broken (c < 0 gives -v - 1); T6a must FAIL
ZCC -target x86_64-windows-gnu -O2 -DFMK_NEG_FOLD stream/ap_ph_kernel_test.c -o "$OUT/neg_FOLD.exe"
if "$OUT/neg_FOLD.exe" > "$OUT/neg_FOLD.txt"; then echo "NEG BAD (FOLD passed)"; exit 1; fi
if ! grep "^T6a" "$OUT/neg_FOLD.txt" | grep -q "FAIL$"; then echo "NEG BAD (FOLD: T6a did not fail)"; exit 1; fi
echo "NEG OK (FOLD): $(grep "^T6a" "$OUT/neg_FOLD.txt" | cut -c1-160)"
# round 4 negative control: the fast-region check without write-readback (zero read only, what the 12:46 probe did);
# T8b must FAIL (a region with no memory behind it passes)
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_MEMCHK stream/ap_ph_kernel_test.c -o "$OUT/neg_MEMCHK.exe"
if "$OUT/neg_MEMCHK.exe" > "$OUT/neg_MEMCHK.txt"; then echo "NEG BAD (MEMCHK passed)"; exit 1; fi
if ! grep "^T8b" "$OUT/neg_MEMCHK.txt" | grep -q "FAIL$"; then echo "NEG BAD (MEMCHK: T8b did not fail)"; exit 1; fi
echo "NEG OK (MEMCHK): $(grep "^T8b" "$OUT/neg_MEMCHK.txt" | cut -c1-160)"
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_READRANGE stream/ap_ph_kernel_test.c -o "$OUT/neg_READRANGE.exe"
if "$OUT/neg_READRANGE.exe" > "$OUT/neg_READRANGE.txt"; then echo "NEG BAD (READRANGE passed)"; exit 1; fi
if ! grep "^T9" "$OUT/neg_READRANGE.txt" | grep -q "FAIL$"; then echo "NEG BAD (READRANGE: T9 did not fail)"; exit 1; fi
echo "NEG OK (READRANGE = round-4 READ_MEM, no window check): $(grep "^T9" "$OUT/neg_READRANGE.txt" | cut -c1-160)"
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_CLAIM stream/ap_ph_kernel_test.c -o "$OUT/neg_CLAIM.exe"
if "$OUT/neg_CLAIM.exe" > "$OUT/neg_CLAIM.txt"; then echo "NEG BAD (CLAIM passed)"; exit 1; fi
if ! grep "^T8d" "$OUT/neg_CLAIM.txt" | grep -q "FAIL$"; then echo "NEG BAD (CLAIM: T8d did not fail)"; exit 1; fi
echo "NEG OK (CLAIM = round-4 zero rule on ITCM noise): $(grep "^T8d" "$OUT/neg_CLAIM.txt" | cut -c1-120)"
# round 6: the zero-wait output block copy loses the tail of every block; T10a must FAIL
ZCC -target x86_64-windows-gnu -O2 -DAPK_NEG_OB stream/ap_ph_kernel_test.c -o "$OUT/neg_OB.exe"
if "$OUT/neg_OB.exe" > "$OUT/neg_OB.txt"; then echo "NEG BAD (OB passed)"; exit 1; fi
if ! grep "^T10a" "$OUT/neg_OB.txt" | grep -q "FAIL$"; then echo "NEG BAD (OB: T10a did not fail)"; exit 1; fi
echo "NEG OK (OB = burst copy drops block tails): $(grep "^T10a" "$OUT/neg_OB.txt" | cut -c1-160)"
echo "== ABS8 kernel test (stream/test_abs8.c vs lane A iq2ph --abs8 [--d2])"
ZCC -target x86_64-windows-gnu -O2 -Wall -Wextra stream/test_abs8.c -o "$OUT/test_abs8.exe"
"$OUT/test_abs8.exe"
for M in HALF:T1 D2:T3 FOLD:T4; do
    MAC="${M%%:*}"; TAG="${M##*:}"
    ZCC -target x86_64-windows-gnu -O2 "-DABS8_NEG_$MAC" stream/test_abs8.c -o "$OUT/neg_ABS8_$MAC.exe"
    if "$OUT/neg_ABS8_$MAC.exe" > "$OUT/neg_ABS8_$MAC.txt"; then echo "NEG BAD (ABS8_$MAC passed)"; exit 1; fi
    if ! grep "^$TAG" "$OUT/neg_ABS8_$MAC.txt" | grep -q "FAIL$"; then echo "NEG BAD (ABS8_$MAC: $TAG did not fail)"; exit 1; fi
    echo "NEG OK (ABS8_$MAC): $(grep "^$TAG" "$OUT/neg_ABS8_$MAC.txt" | cut -c1-120)"
done
echo "== sha256"
rm -f "$OUT"/s2_ap_hook_g3_dtcm*.bin "$OUT"/s2_ap_hook_g3_dtcm*.elf   # round 4: no DTCM link-time builds (0x200c0000 is no memory)
sha256sum "$OUT/s2_ap_hook_g3.bin" "$OUT/s2_ap_hook.bin"
