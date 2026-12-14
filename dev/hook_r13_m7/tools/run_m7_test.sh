#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# run_m7_test.sh -- host proof of the M7 ABS8-D2 opt-ins (no device): builds test_m7_d2x.c for each flag set, checks
# the C kernel bit-exact against the numpy model m7_ref.py on the recordings in demod/data, and (given .ph files from
# the DSP review's synthetic C/N set) the integer half-band rule against the review harness rule.
#   bash dev/hook_r13_m7/tools/run_m7_test.sh [out folder] [file.ph ...]
# T5 (DCTRK builds, also with NO_PLAIN as the hook is built): lane switches on t_a0c every 8 blocks (2048 steps),
# run through the dev ap_ph_kernel.h apk_chunk_x itself (its a8 == 2 call site: abs8_dc_lane, abs8f_d2x_block, the
# other lane's a8p coded raw); must equal a fresh kernel per segment started from the raw code of the other lane's
# last step. T4 checks the half-band RULE on .ph step codes (the update is re-stated in the test); T2 checks the kernel.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
HERE2="$(cd "$HERE/.." && pwd)"; ROOT="$(cd "$HERE2/../.." && pwd)"
K="$HERE2/stream"; KR="$ROOT/release/v0.3.1/source/hook_r13/stream"; D="$ROOT/demod/data"   # dev headers first
OUT="${1:-$(mktemp -d)}"; shift || true; mkdir -p "$OUT"
CC="${CC:-gcc}"; FAIL=0
declare -A FL=([pair]="" [hb]="-DABS8_D2_HB=1" [dc]="-DABS8_DCTRK=1" [both]="-DABS8_D2_HB=1 -DABS8_DCTRK=1"
              [dcnp]="-DABS8_DCTRK=1 -DABS8_NO_PLAIN=1" [bothnp]="-DABS8_D2_HB=1 -DABS8_DCTRK=1 -DABS8_NO_PLAIN=1")
declare -A HB=([pair]=0 [hb]=1 [dc]=0 [both]=1) DC=([pair]=0 [hb]=0 [dc]=1 [both]=1)
for v in pair hb dc both dcnp bothnp; do
  $CC -O2 -Wall -Wextra -I"$K" -I"$KR" ${FL[$v]} "$HERE/test_m7_d2x.c" -o "$OUT/t_$v"
  "$OUT/t_$v" selftest || FAIL=1
done
for spec in s8_1:1:0 s8_6:1:0 s4_3:1:0 t_a0c:2:0 t_a0c:2:1; do
  IFS=: read -r f lay lane <<< "$spec"
  for v in pair hb dc both; do
    "$OUT/t_$v" run "$D/$f.iq" "$OUT/c_${v}_${f}_$lane.bin" "$lay" "$lane" > /dev/null
    python3 -I "$HERE/m7_ref.py" "$D/$f.iq" "$OUT/p_${v}_${f}_$lane.bin" "${HB[$v]}" "${DC[$v]}" "$lay" "$lane"
    if cmp -s "$OUT/c_${v}_${f}_$lane.bin" "$OUT/p_${v}_${f}_$lane.bin"; then r=EQUAL; else r=DIFF; FAIL=1; fi
    echo "T2 $r  $v  $f lane $lane  ($(stat -c%s "$OUT/c_${v}_${f}_$lane.bin") bytes, C kernel vs numpy)"
  done
done
# baseline for the tracker: the shipped pair kernel on the recording with the whole-file I/Q mean removed (static DC)
for spec in s8_1:1 s8_6:1 s4_3:1 t_a0c:2; do
  IFS=: read -r f lay <<< "$spec"
  python3 -I -c '
import numpy as np, sys
v = np.fromfile(sys.argv[1], dtype="<i2").astype(np.int64).reshape(-1, 2 * int(sys.argv[3]))
v = np.clip(v - np.rint(v.mean(0)).astype(np.int64), -2048, 2047)
v.astype("<i2").tofile(sys.argv[2])' "$D/$f.iq" "$OUT/ms_$f.iq" "$lay"
  for lane in 0 1; do [ "$lay" = 1 ] && [ "$lane" = 1 ] && continue
    "$OUT/t_pair" run "$OUT/ms_$f.iq" "$OUT/c_mean_${f}_$lane.bin" "$lay" "$lane" > /dev/null; done
done
for v in dc both dcnp bothnp; do "$OUT/t_$v" runsw "$D/t_a0c.iq" "$OUT/sw_${v}_0.bin" 8 0 || FAIL=1; done
for ph in "$@"; do "$OUT/t_hb" hbph "$ph" || FAIL=1; done
[ "$FAIL" = 0 ] && echo "m7 test: PASS" || echo "m7 test: FAIL"
exit "$FAIL"
