#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# cvbs_stream_tests.sh -- lane A acquisition / re-lock tests on synthetic streams (gen_ntsc_fm.py + test_cvbs_stream).
# Part of shramko-analog-fpv-link (lane A, 2026-12-08).
#   dc*      receiver noise 0.3 s (goggles on before the drone), then video with a carrier offset of -0.8..+0.8 rad
#   new*     video, 0.2 s receiver noise, then a new source (other clock and line phase) with a carrier offset
#   same*    video, receiver noise of 0.05 / 0.5 / 2 s, then the same source again
#   step*    video, 0.5 ms of noise, then the same source with a carrier step of +-0.6 rad
# A case passes when no callback is wrong, every segment locks, and every field after a segment's first placed line
# has all its lines right (none missing). Prints one line per case and "N of M passed".
# usage: sh cvbs_stream_tests.sh [workdir]     env T= the harness (default ./test_cvbs_stream.exe)
set -e
cd "$(dirname "$0")"
D=${1:-cvbs_stream_data/robust}
T=${T:-./test_cvbs_stream.exe}
mkdir -p "$D"
npass=0; nrun=0
run() {
    name=$1; shift
    python3 -P gen_ntsc_fm.py "$D/$name.ph" "$@" > "$D/$name.gen"
    "$T" "$D/$name.ph" --truth "$D/$name.ph.truth" > "$D/$name.log"
    rm -f "$D/$name.ph"
    ok=$(awk '
        /^truth: callbacks matched/ { for (i = 1; i <= NF; i++) if ($i == "wrong") w = $(i + 1) + 0 }
        /^truth seg/ { seen = 1
            if ($0 ~ /NEVER LOCKED/) bad = 1
            for (i = 1; i <= NF; i++) { if ($i == "after") f = $(i + 2) + 0; if ($i == "right") r = $(i + 1) + 0
                                        if ($i == "missing") m = $(i + 1) + 0 }
            if (f != r || m != 0 || f == 0) bad = 1 }
        END { print (seen && !bad && w == 0) ? "PASS" : "FAIL" }' "$D/$name.log")
    nrun=$((nrun + 1)); [ "$ok" = PASS ] && npass=$((npass + 1))
    printf '%s %-10s %s\n' "$ok" "$name" "$(grep -o 'hlocks [0-9]* vrelocks [0-9]* vdrop [0-9]* thr-redo [0-9]*' "$D/$name.log")"
    grep '^truth seg' "$D/$name.log" | sed 's/^truth /       /'
}
for dc in -0.8 -0.7 -0.6 -0.5 -0.4 -0.3 -0.2 -0.1 0 0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8; do
    run "dc$dc" --fields 40 --seed 3 --noise 0.05 --pre-noise 0.3 --dc "$dc"
done
for dc in -0.8 -0.6 0.6 0.8; do
    run "new$dc" --fields 80 --seed 5 --noise 0.05 --mid-noise 0.2 --dc2 "$dc"
done
for s in 0.05 0.5 2.0; do
    run "same$s" --fields 80 --seed 7 --noise 0.05 --clicks 500 --mid-noise "$s" --same-src
done
for dc in -0.6 0.6; do
    run "step$dc" --fields 80 --seed 9 --noise 0.05 --mid-noise 0.0005 --same-src --dc2 "$dc"
done
# index attacks on syn_hard.ph (round 2):
#   jgarb62  one record (50) with a corrupted header, sample_index 2^62, then the right indexes again
#   jgarb0   one record (50) with sample_index 0 (a backwards jump, then a forward jump of 50 records)
#   joff62   a free-running counter: every sample_index + 2^62 (callback hash must equal the plain run's)
# Pass: no wrong callback, no feed call longer than 20 ms, every active line placed except < 1000 of 29720 around
# the attack (restart: histogram, acquisition, wait for V), for joff62 also the same hash as the plain run.
# Old code: jgarb62 hangs (killed after 60 s), joff62 never locks.
H=cvbs_stream_data/syn_hard.ph
ref=$("$T" $H | sed -n 's/^CB n=[0-9]* hash=\([0-9a-f]*\).*/\1/p')
jrun() {
    name=$1; want=$2; shift 2
    timeout 60 "$T" $H --truth $H.truth "$@" > "$D/$name.log" 2>&1 || echo "rc $?" >> "$D/$name.log"
    ok=$(awk -v ref="$ref" -v want="$want" '
        /^CB n=/ { split($3, a, "="); h = a[2] }
        /^feed:/ { ms = $5 + 0; fd = 1 }
        /^truth: callbacks matched/ { for (i = 1; i <= NF; i++) if ($i == "wrong") w = $(i + 1) + 0; seen = 1 }
        /^truth: active lines expected/ { m = $7 + 0 }
        END { print (fd && ms < 20 && seen && w == 0 && m < 1000 && (want != "hash" || h == ref)) ? "PASS" : "FAIL" }' "$D/$name.log")
    nrun=$((nrun + 1)); [ "$ok" = PASS ] && npass=$((npass + 1))
    printf '%s %-10s %s | %s | %s\n' "$ok" "$name" "$(grep -o '^feed: .*' "$D/$name.log")" \
        "$(grep -o 'wrong [0-9]*' "$D/$name.log" | head -1), $(grep -o 'missing [0-9]*' "$D/$name.log" | tail -1)" \
        "$(grep -o 'hash=[0-9a-f]*' "$D/$name.log") (plain $ref)$(grep -o '^rc [0-9]*' "$D/$name.log")"
}
jrun jgarb62 - --garbage 50 4611686018427387904
jrun jgarb0 - --garbage 50 0
jrun joff62 hash --offset 4611686018427387904
echo "$npass of $nrun passed"
