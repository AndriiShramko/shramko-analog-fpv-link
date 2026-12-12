#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# compare.sh OUTDIR PROBE — measure the five recordings and their synthetic counterparts with the same tool and
# print both tables (demod/synth/README.md). PROBE is a built demod/synth/snap_probe.
set -euo pipefail
out=$1; probe=$2
here=$(cd "$(dirname "$0")" && pwd); data=$here/../data
mkdir -p "$out"
py() { python3 -X utf8 -I "$@"; }
# synthetic counterparts: same layout, rate and length as each recording; levels are input rms (before overload)
py "$here/gen_iq.py" "$out/like_s8_1.iq"  --level-a 1143 --start-line 101.3 --seed 21
py "$here/gen_iq.py" "$out/like_s8_6.iq"  --level-a 1249 --start-line 120.0 --seed 22
py "$here/gen_iq.py" "$out/like_s4_3.iq"  --level-a 1800 --start-line 150.2 --seed 23
py "$here/gen_iq.py" "$out/like_t_a0c.iq" --layout pair --level-a 2050 --level-b 1700 --start-line 180.5 --seed 24 --duration 0.010667
py "$here/gen_iq.py" "$out/like_b5_0c.iq" --layout pair --fs 30.72e6 --level-a 2050 --level-b 1125 --start-line 230.4 --seed 25 --duration 0.005467
for spec in s8_1:single:15.36e6 s8_6:single:15.36e6 s4_3:single:15.36e6 t_a0c:pair:15.36e6 b5_0c:pair:30.72e6; do
  IFS=: read -r n l fs <<< "$spec"
  py "$here/iq_stats.py" "$data/$n.iq" "$l" --fs "$fs" --probe "$probe" --json > "$out/real_$n.json"
  py "$here/iq_stats.py" "$out/like_$n.iq" "$l" --fs "$fs" --probe "$probe" --json > "$out/like_$n.json"
done
echo "### Real recordings"; py "$here/real_table.py" "$out"/real_{s8_1,s8_6,s4_3,t_a0c,b5_0c}.json
echo; echo "### Synthetic counterparts"; py "$here/real_table.py" "$out"/like_{s8_1,s8_6,s4_3,t_a0c,b5_0c}.json
