#!/usr/bin/env bash
# laneI_run.sh -- integration lane I: daemon build with the real decoder, test .ph files, host references, compare.
# SPDX-License-Identifier: AGPL-3.0-or-later
# usage: bash stream/laneI_run.sh build|data|ref|cmp
#   build: stream/laneI_s2_sdr_daemon (aarch64 freestanding, s2_sdr_daemon.c + lane A's stream/cvbs_stream.c, no stub)
#          and stream/laneI_cmp.exe (host comparison tool)
#   data : stream/laneI_data/{s8_1,s8_6,t_a0c_a}.ph via lane A's iq2ph, syn.ph (+ .truth) via lane A's gen_ntsc_fm.py
#   ref  : test_cvbs_stream on every .ph (field PGMs, callback hash, truth check for syn)
#   cmp  : laneI_cmp on every pulled stream/laneI_data/<name>.shm
set -euo pipefail
cd "$(dirname "$0")/.."
Z="${Z:-C:/Program Files/WindowsApps/PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0/python3.11.exe}"
CC=("$Z" -m ziglang cc)
D=stream/laneI_data
IQ=C:/dev/ggl-p15-live/iq
NAMES="s8_1 s8_6 t_a0c_a syn"
mkdir -p "$D"
case "${1:-}" in
build)
    "${CC[@]}" -target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static \
        -fno-stack-protector -Wall -Wextra -s -o stream/laneI_s2_sdr_daemon \
        s2_sdr_daemon.c fm_cvbs_demod.c analog_routes.c cvbs_snap.c stream/cvbs_stream.c
    echo "daemon: stream/laneI_s2_sdr_daemon $(stat -c%s stream/laneI_s2_sdr_daemon) B"
    "${CC[@]}" -target x86_64-windows-gnu -O2 -Wall -Wextra -Wno-unused-parameter -Istream -o stream/laneI_cmp.exe \
        stream/laneI_cmp.c stream/cvbs_stream.c cvbs_snap.c
    echo "host: stream/laneI_cmp.exe" ;;
data)
    stream/iq2ph.exe "$IQ/s8_1.iq" "$D/s8_1.ph"
    stream/iq2ph.exe "$IQ/s8_6.iq" "$D/s8_6.ph"
    stream/iq2ph.exe "$IQ/t_a0c.iq" "$D/t_a0c_a.ph" --lane a
    python3 -P stream/gen_ntsc_fm.py "$D/syn.ph" --fields 130 --seed 21 --noise 0.08 --clicks 2000 --vdel 0.3333 --gaps 3
    ls -l "$D"/*.ph ;;
ref)
    for n in $NAMES; do
        extra=""; [ "$n" = syn ] && extra="--truth $D/syn.ph.truth"
        stream/test_cvbs_stream.exe "$D/$n.ph" --pgm "$D/${n}_tcs" $extra > "$D/${n}_tcs.log"
        echo "== $n"; grep -E '^CB n=|^truth: callbacks|^truth seg|fields right' "$D/${n}_tcs.log" | head -6
    done ;;
cmp)
    for n in $NAMES; do
        snap=""
        case $n in s8_1|s8_6) snap="--snap $IQ/$n.iq s";; t_a0c_a) snap="--snap $IQ/t_a0c.iq a";; esac
        echo "== $n"
        stream/laneI_cmp.exe "$D/$n.ph" "$D/$n.shm" --pgm "$D/${n}_shm.pgm" --tcs "$D/${n}_tcs" $snap || true
    done ;;
*) echo "usage: $0 build|data|ref|cmp"; exit 2 ;;
esac
