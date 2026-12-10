#!/usr/bin/env bash
# analog_stop.sh - Shramko Analog FPV Link v0.2.0-alpha: stop and restore by hand.
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# analog_start.sh restores by itself on Ctrl-C, on an error and at the end. Run this one when that could not happen
# (the window was closed, the PC slept, the cable was pulled): it stops our programs on the goggles, sets the RX gain
# back to stock (read-back 22/22), does a plain bring-up (mute-lock words back to STOCK), restore x3, fast 0 and
# switches the video plane off.
#   bash analog_stop.sh           on the goggles
#   bash analog_stop.sh --dry     no goggles needed: prints every adb command, answers with real window 2 output
# Same env as analog_start.sh (ANALOG_ADB, ANALOG_OUT, ANALOG_LOCK, ANALOG_PYTHON). A power cycle of the goggles
# also undoes everything this project changes.
while [ $# -gt 0 ]; do
  case "$1" in
    --dry) export ANALOG_DRY=1;;
    -h|--help) sed -n 2,13p "$0"; exit 0;;
    *) echo "unknown argument $1"; exit 64;;
  esac; shift
done
. "$(dirname "$0")/analog_common.sh"
if dry; then out_dir -stop-dry; else out_dir -stop; fi

on_exit() {
  local rc=$?
  trap '' INT TERM
  if [ "$TOUCHED" = 1 ] && [ "$CLEAN" != 1 ]; then restore_all stop_retry; fi
  free_lock
  sum "end: $(date '+%F %T'), exit rc=$rc at: $STAGE"
  echo "Summary: $SUM"
}
trap on_exit EXIT
trap 'exit 130' INT TERM

sum "== Shramko Analog FPV Link $VERSION stop -> $O$(dry && echo ' [DRY]')"
STAGE=preflight
host_gate
dry || [ -n "$ADB" ] || refuse "adb not found: install Android platform-tools or set ANALOG_ADB to adb.exe"
take_lock stop
service_mode stop
perm_ok || { sum "SELinux is enforcing: none of our programs can be running; nothing to restore"; exit 0; }
PID0=$(A shell pidof dji_glasses | tr -d '\r'); CORE0=$(A shell 'ls /blackbox/system/coredump/ | wc -l' | tr -d '\r ')
sum "goggles: dji_glasses $PID0, crash dumps $CORE0"
TOUCHED=1; DIRTY=1; GAINON=1; GAINT=1   # the RX gain of a lost session is unknown: always back to stock + read-back
restore_all stop
