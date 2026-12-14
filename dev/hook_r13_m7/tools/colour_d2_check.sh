#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# colour_d2_check.sh -- colour cost of the ABS8_D2_HB opt-in on the D2 (7.68 MS/s) path of colour-live (no device).
#
#   bash dev/hook_r13_m7/tools/colour_d2_check.sh OUT
#
# 1. Builds colour-live/tools/colour_gate (the real daemon_c1 publish path) for Linux, gen_bars_ph, iq1_to_ph and
#    ph_d2 (this folder). colour_gate --d2 makes D2 itself with the hook's pair rule (d0 + d1) >> 1; ph_d2 ... dup
#    writes any D2 rule as (y, y) pairs, so the HB stream goes through the unchanged colour_gate. Check: the pair rule
#    through ph_d2 dup gives the same rows.bin as colour_gate --d2 on the original 15.36 MS/s file.
# 2. Shipped decoder: 75 % bars (gen_bars_ph --full --cbars, standard and real-camera burst) and s8_1 / s8_6, D2 pair
#    vs D2 HB. cvbs_stream.c colour_init runs colour only at fs >= 10 MS/s, so at D2 colour_on = 0 (luma only).
# 3. What-if decoder (a copy in OUT with the colour gate lowered to 7 MS/s and ACC instrumented; colour-live itself is
#    not changed): bars hue / saturation (colour-live/tools/bars_check.py), burst amplitude, mean ACC multiplier and
#    mean chroma length on s8_1 / s8_6, pair vs HB.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
OUT="${1:?usage: colour_d2_check.sh OUT}"; mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
CL="$ROOT/colour-live"; CS="$CL/source/daemon_c1/stream"; D="$ROOT/demod/data"; CC="${CC:-gcc}"
mkdir -p "$OUT/shim" "$OUT/whatif" "$OUT/run"
cat > "$OUT/shim/windows.h" <<'EOF'
/* Linux shim for colour_gate.c (QueryPerformanceCounter, _strtoui64) */
#pragma once
#include <time.h>
#include <stdint.h>
#include <stdlib.h>
typedef union { int64_t QuadPart; } LARGE_INTEGER;
static inline int QueryPerformanceCounter(LARGE_INTEGER *t){ struct timespec s; clock_gettime(CLOCK_MONOTONIC,&s); t->QuadPart=(int64_t)s.tv_sec*1000000000LL+s.tv_nsec; return 1; }
static inline int QueryPerformanceFrequency(LARGE_INTEGER *t){ t->QuadPart=1000000000LL; return 1; }
#define _strtoui64 strtoull
EOF
cp "$CS"/*.c "$CS"/*.h "$OUT/whatif/"
python3 -I - "$OUT/whatif/cvbs_stream.c" <<'EOF'
import sys
p = sys.argv[1]; s = open(p).read()
a = "st->colour = (cvbs_stream_colour != 0u && st->fs_hz >= 10000000u)"
b = "    if (acc_mul > 2.40f) acc_mul = 2.40f;\n"
assert s.count(a) == 1 and s.count(b) == 1
s = s.replace(a, a.replace("10000000u", "7000000u"))
s = s.replace(b, b + "    { cvs_dbg_acc += acc_mul; cvs_dbg_n++; if (acc_mul >= 2.40f) cvs_dbg_clamp++; }\n")
open(p, "w").write("double cvs_dbg_acc; unsigned long long cvs_dbg_n, cvs_dbg_clamp;\n" + s)
EOF
cat > "$OUT/whatif/dbgmain.c" <<'EOF'
#include <stdio.h>
int cg_main(int, char **);
extern double cvs_dbg_acc; extern unsigned long long cvs_dbg_n, cvs_dbg_clamp;
int main(int c, char **v) { int r = cg_main(c, v); if (cvs_dbg_n) printf("acc_mul mean %.3f rows %llu clamped %.1f %%\n",
    cvs_dbg_acc / cvs_dbg_n, cvs_dbg_n, 100.0 * cvs_dbg_clamp / cvs_dbg_n); return r; }
EOF
B="$OUT/bin"; mkdir -p "$B"
$CC -O2 -w -I"$OUT/shim" -I"$CS" "$CL/tools/colour_gate.c" "$CS/cvbs_stream.c" -o "$B/colour_gate" -lm
$CC -O2 -w -I"$OUT/shim" -I"$OUT/whatif" -Dmain=cg_main -c "$CL/tools/colour_gate.c" -o "$OUT/whatif/cg.o"
$CC -O2 -w -I"$OUT/whatif" "$OUT/whatif/dbgmain.c" "$OUT/whatif/cg.o" "$OUT/whatif/cvbs_stream.c" -o "$B/colour_gate_whatif" -lm
$CC -O2 -w "$CL/tools/gen_bars_ph.c" -o "$B/gen_bars_ph" -lm
$CC -O2 -w -I"$ROOT/release/v0.3.1/source/hook_r13/stream" "$CL/tools/iq1_to_ph.c" -o "$B/iq1_to_ph"
$CC -O2 -Wall -Wextra -I"$HERE/../stream" -I"$ROOT/release/v0.3.1/source/hook_r13/stream" -DABS8_D2_HB=1 "$HERE/ph_d2.c" -o "$B/ph_d2"
for v in pair hb; do
  f=""; [ "$v" = hb ] && f="-DABS8_D2_HB=1"
  $CC -O2 -I"$HERE/../stream" -I"$ROOT/release/v0.3.1/source/hook_r13/stream" $f "$HERE/test_m7_d2x.c" -o "$B/t_$v"
done
cd "$OUT/run"
FAIL=0
for sh in std: cam:--burst-at=5.6=--burst-rise=0.5; do
  n="${sh%%:*}"; a="${sh#*:}"; a="${a//=/ }"
  "$B/gen_bars_ph" "full_$n.ph" --full --cbars --stall none --cgaps 0 $a > /dev/null
  "$B/gen_bars_ph" "ref_$n.ph" --cbars --stall none --cgaps 0 $a > /dev/null
  "$B/ph_d2" "full_$n.ph" "pairr_$n.ph" pairr > /dev/null
  if cmp -s "ref_$n.ph" "pairr_$n.ph"; then echo "CHECK bars $n: ph_d2 pairr == gen_bars_ph D2"; else echo "FAIL pairr"; FAIL=1; fi
  for v in pair hb; do "$B/ph_d2" "full_$n.ph" "dup_${v}_$n.ph" "$v" dup > /dev/null; done
  "$B/colour_gate" "full_$n.ph" --out "orig_$n" --colour 1 --d2 > /dev/null
  for v in pair hb; do
    "$B/colour_gate" "dup_${v}_$n.ph" --out "s_${v}_$n" --colour 1 --d2 > /dev/null
    echo "shipped bars $n $v: $(grep -o 'colour_on=[0-9]*' "s_${v}_${n}_sum.txt")"
    echo "what-if bars $n $v: $("$B/colour_gate_whatif" "dup_${v}_$n.ph" --out "w_${v}_$n" --colour 1 --d2 | tail -1) \
$(grep -o 'pll_amp=[0-9.]*' "w_${v}_${n}_sum.txt")"
    python3 -I "$CL/tools/bars_check.py" "w_${v}_$n" | tail -2 | sed "s/^/  /"
  done
  if cmp -s "orig_${n}_rows.bin" "s_pair_${n}_rows.bin"; then echo "CHECK bars $n: dup pair rows == colour_gate --d2"; else echo "FAIL dup"; FAIL=1; fi
done
for f in s8_1 s8_6; do
  for v in pair hb; do
    "$B/t_$v" run "$D/$f.iq" "k_${v}_$f.bin" 1 0 > /dev/null
    "$B/ph_d2" wrap "k_${v}_$f.bin" "dup_${v}_$f.ph" dup > /dev/null
    "$B/colour_gate" "dup_${v}_$f.ph" --out "s_${v}_$f" --colour 1 --d2 --repeat 4 --period 167936 > /dev/null
    echo "shipped $f $v: $(grep -o 'colour_on=[0-9]*' "s_${v}_${f}_sum.txt")"
    echo "what-if $f $v: $("$B/colour_gate_whatif" "dup_${v}_$f.ph" --out "w_${v}_$f" --colour 1 --d2 --repeat 4 --period 167936 | tail -1) \
$(grep -o 'pll_amp=[0-9.]*' "w_${v}_${f}_sum.txt") $(python3 -I -c '
import numpy as np, sys
a = np.fromfile(sys.argv[1], dtype=np.dtype([("r","<i4"),("f","<i4"),("s","<i8"),("y","u1",640),("uv","u1",640)]))
uv = a["uv"].astype(float) - 128
print("chroma_len=%.2f" % np.hypot(uv[:, 0::2], uv[:, 1::2])[:, 20:300].mean())' "w_${v}_${f}_rows.bin")"
  done
done
[ "$FAIL" = 0 ] && echo "colour d2 check: done" || { echo "colour d2 check: FAIL"; exit 1; }
