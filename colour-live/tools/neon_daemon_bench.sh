#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# neon_daemon_bench.sh -- issue #92 option 2: the live-colour DAEMON ONLY on the goggles, scalar (PR #93) against NEON
# (CVS_NEON=1), replaying a recording in real time. No writer: nothing is drawn, the display is not touched; no radio:
# --replay reads a file and never opens the radio or USB (s2_sdr_daemon.c: main returns into laned_replay before any
# radio code). For any firmware where adb works (01.00.1400 or 01.00.1600).
#
# Writes on the goggles, all removed on exit (normal end, Ctrl+C, error):
#   /data/local/tmp/odji/nb_daemon_scalar, nb_daemon_neon, nb_input.ph, nb_status.txt   and   /tmp/nb_rows.shm (RAM)
# Undo by hand if the PC lost the connection midway:
#   adb shell 'for p in $(pidof nb_daemon_scalar nb_daemon_neon); do kill $p; done'
#   adb shell 'rm -f /data/local/tmp/odji/nb_* /tmp/nb_rows.shm'
#   and switch the goggles off and on (nothing of this survives a power-off except those files, removed above).
#
# Usage (from the repo root, Git Bash):
#   bash colour-live/tools/neon_daemon_bench.sh --accept-risk SCALAR_DAEMON NEON_DAEMON INPUT.ph [SECONDS] [ROUNDS]
#   e.g. bash colour-live/tools/neon_daemon_bench.sh --accept-risk colour-live/bin_scalar/daemon_s2_sdr_daemon_c1 \
#            colour-live/bin_neon/daemon_s2_sdr_daemon_c1 colour-live/ph/cbars_full.ph 20 2
# Knobs: NB_ADB (adb program, default adb), NB_OUT (local output folder, default colour-live/runs/neon_HHMMSS).
set -u
export MSYS_NO_PATHCONV=1
ADB=${NB_ADB:-adb}
T=/data/local/tmp/odji
SHM=/tmp/nb_rows.shm
if [ "${1:-}" != "--accept-risk" ] || [ $# -lt 4 ]; then
  sed -n '3,/^set -u/p' "$0" | grep '^#' | sed 's/^# \{0,1\}//'
  echo; echo "Nothing was done. Add --accept-risk as the first argument once you have read the above."; exit 3
fi
shift
SC=$1; NE=$2; PH=$3; SECS=${4:-20}; ROUNDS=${5:-2}
case "$SECS$ROUNDS" in *[!0-9]*) echo "SECONDS and ROUNDS must be numbers"; exit 3;; esac
[ "$SECS" -ge 5 ] && [ "$SECS" -le 120 ] && [ "$ROUNDS" -ge 1 ] && [ "$ROUNDS" -le 5 ] || { echo "SECONDS 5..120, ROUNDS 1..5"; exit 3; }
for f in "$SC" "$NE" "$PH"; do [ -f "$f" ] || { echo "missing $f"; exit 3; }; done
O=${NB_OUT:-colour-live/runs/neon_$(date +%H%M%S)}; mkdir -p "$O"
A() { "$ADB" "$@"; }
say() { echo "$(date +%T) $*" | tee -a "$O/log.txt"; }
hsha() { sha256sum "$1" | cut -c1-64; }
dsha() { A shell "sha256sum $1 2>/dev/null" | tr -d '\r' | cut -c1-64; }

# ---- checks before any change ----
n=$(A devices | tr -d '\r' | awk 'NR > 1 && $2 == "device"' | wc -l)
[ "$n" = 1 ] || { say "STOP: $n adb devices in state 'device' (need exactly one: the goggles)"; exit 3; }
prod=$(A shell getprop ro.product.device | tr -d '\r')
[ "$prod" = e3t_zv902 ] || { say "STOP: the adb device is '$prod', not exactly e3t_zv902 (DJI Goggles 3)"; exit 3; }
GP0=$(A shell pidof dji_glasses | tr -d '\r')
[ -n "$GP0" ] || { say "STOP: dji_glasses is not running"; exit 3; }
FW=$(A shell getprop ro.build.version.incremental 2>/dev/null | tr -d '\r')
CORES0=$(A shell "ls /blackbox/system/coredump/ 2>/dev/null | wc -l" | tr -d '\r')
fr=$(A shell "df /data | tail -1" | tr -d '\r' | awk '{ print $4 }')
[ "${fr:-0}" -gt 60000 ] 2>/dev/null || { say "STOP: /data free ${fr:-?} KB < 60000 KB"; exit 3; }
A shell "pidof nb_daemon_scalar nb_daemon_neon" | tr -d '\r' | grep -q . && { say "STOP: an nb_daemon is already running"; exit 3; }
w=$(A shell "touch $SHM && rm -f $SHM && echo ok" | tr -d '\r')
[ "$w" = ok ] || { say "STOP: cannot create $SHM on the goggles (adb shell without root?): $w"; exit 3; }

cleanup() { local rc=$?; trap - EXIT INT TERM
  # pidof matches the program name only (pkill -f would also match this very shell's command line)
  A shell 'for p in $(pidof nb_daemon_scalar nb_daemon_neon); do kill $p; done' > /dev/null 2>&1
  sleep 1
  A shell "rm -f $T/nb_daemon_scalar $T/nb_daemon_neon $T/nb_input.ph $T/nb_status.txt $SHM" > /dev/null 2>&1
  left=$(A shell "ls $T/nb_* $SHM 2>/dev/null" | tr -d '\r')
  say "cleanup: ${left:-no nb_ files left} | dji_glasses $(A shell pidof dji_glasses | tr -d '\r') (was $GP0) | crash dumps $(A shell "ls /blackbox/system/coredump/ 2>/dev/null | wc -l" | tr -d '\r') (was $CORES0)"
  say "NEON-BENCH-DONE rc=$rc, results in $O"; }
trap cleanup EXIT; trap 'exit 130' INT TERM

say "goggles: $prod, firmware build '$FW', dji_glasses $GP0, crash dumps $CORES0, /data free $fr KB"
say "load before: $(A shell cat /proc/loadavg | tr -d '\r')   (analog/tinkerglass must NOT be running: it shares the cores)"
A shell "top -b -n 1 | head -15" > "$O/top_before.txt" 2>&1
A shell "mkdir -p $T" > /dev/null 2>&1
A push "$SC" $T/nb_daemon_scalar > /dev/null 2>&1 && A push "$NE" $T/nb_daemon_neon > /dev/null 2>&1 &&
  A push "$PH" $T/nb_input.ph > /dev/null 2>&1 && A shell "chmod 755 $T/nb_daemon_scalar $T/nb_daemon_neon" ||
  { say "STOP: push failed"; exit 1; }
[ "$(dsha $T/nb_daemon_scalar)" = "$(hsha "$SC")" ] && [ "$(dsha $T/nb_daemon_neon)" = "$(hsha "$NE")" ] &&
  [ "$(dsha $T/nb_input.ph)" = "$(hsha "$PH")" ] || { say "STOP: sha mismatch after push"; exit 1; }
say "pushed: scalar $(hsha "$SC" | cut -c1-16) | neon $(hsha "$NE" | cut -c1-16) | input $(hsha "$PH" | cut -c1-16)"

KEYS="colour colour_rows lines dec_ns_per_sample_x100 x_realtime_x100 drop_records age_p50_us age_p99_us"
printf "%-6s %-14s" round variant > "$O/table.txt"; for k in $KEYS; do printf " %s" "$k" >> "$O/table.txt"; done; echo >> "$O/table.txt"
for r in $(seq 1 "$ROUNDS"); do
  for v in "off:scalar:0" "scalar:scalar:1" "neon:neon:1"; do
    name=${v%%:*}; rest=${v#*:}; bin=${rest%%:*}; col=${rest#*:}
    A shell "rm -f $T/nb_status.txt $SHM" > /dev/null 2>&1
    A shell "ulimit -c 0; cd $T && timeout $((SECS + 30)) ./nb_daemon_$bin --replay $T/nb_input.ph --realtime --loop 6000 --seconds $SECS --status $T/nb_status.txt --shm $SHM --colour $col; echo rc=\$?" > "$O/d_${r}_$name.txt" 2>&1
    A shell "cat $T/nb_status.txt" > "$O/st_${r}_$name.txt" 2>&1
    printf "%-6s %-14s" "$r" "$name" >> "$O/table.txt"
    for k in $KEYS; do val=$(grep -E "^$k=" "$O/st_${r}_$name.txt" | tail -1 | tr -d '\r' | cut -d= -f2); printf " %s" "${val:--}" >> "$O/table.txt"; done
    echo " $(grep -E '^rc=' "$O/d_${r}_$name.txt" | tr -d '\r')" >> "$O/table.txt"
    say "round $r $name: $(tail -1 "$O/table.txt" | cut -c22-)"
    A shell pidof dji_glasses | tr -d '\r' | grep -qx "$GP0" || { say "STOP: dji_glasses pid changed (was $GP0)"; exit 1; }
    sleep 3
  done
done
say "load after: $(A shell cat /proc/loadavg | tr -d '\r')"
cat "$O/table.txt" | tee -a "$O/log.txt"
