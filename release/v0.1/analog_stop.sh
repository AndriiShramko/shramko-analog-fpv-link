#!/usr/bin/env bash
# analog_stop.sh - Shramko Analog FPV Link v0.1.0-alpha: stop and restore by hand.
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Migration step 7 follow-up (spec 8.1, 12): the manual stop is thin too. analog_start.sh restores by
# itself on Ctrl-C, on an error and at the end; run this one when that could not happen (the window was
# closed, the PC slept, the cable was pulled). The PC does the host sha gate and the adb check, makes
# sure the controller is on the goggles, and then hands the stop to it: `odji_ctl stop`. The takeover of
# a live session, the "nothing was touched this power-on" no-op and the whole restore (plain bring-up,
# restore x3, fast 0, the mute-lock words, plane 4 off) run inside odji_ctl on the goggles (migration
# steps 2-6); the bash restore copy left the stop path and analog_common.sh keeps restore_all for the
# manual path. The PC waits for the terminal state and pulls session.log, state and verdict for the report.
#
# Usage (Windows PC, Git Bash, goggles on USB):
#   bash analog_stop.sh           stop and restore by hand (about a minute: do not unplug)
#   bash analog_stop.sh --dry     no goggles needed: prints every command it would run
# Env: ANALOG_ADB (adb.exe, default: adb on PATH), ANALOG_OUT (output folder). Host-test seams (unset on
#   a real run): ODJI_CTL_HOST runs the controller on the host, with ODJI_ROOT / ODJI_PROC / ODJI_FILES.
# A power cycle of the goggles also undoes everything this project changes.
while [ $# -gt 0 ]; do
  case "$1" in
    --dry) export ANALOG_DRY=1;;
    -h|--help) sed -n '2,19p' "$0"; exit 0;;
    *) echo "unknown argument $1 (see: bash analog_stop.sh --help)"; exit 64;;
  esac; shift
done
. "$(dirname "$0")/analog_common.sh"
if dry; then out_dir -stop-dry; else out_dir -stop; fi

sum "== Shramko Analog FPV Link $VERSION stop -> $O$(dry && echo ' [DRY]')"
STAGE=preflight
host_gate
dry || [ -n "$ADB" ] || refuse "adb not found: install Android platform-tools or set ANALOG_ADB to adb.exe"
service_mode stop

# The controller on the goggles and the host-test seam (spec 8.1, 13) -- the same shape as analog_start.sh.
# In dry mode the seam only prints what it would run, so a preview never touches a real device.
CTL_REMOTE=/data/local/tmp/odji/odji_ctl
CTL_DIR=/data/local/tmp/odji/ctl
if [ -n "${ODJI_CTL_HOST:-}" ]; then
  CTL_DIR="${ODJI_ROOT:-$(dirname "$ODJI_CTL_HOST")}/ctl"
  ctl()      { sh "$ODJI_CTL_HOST" "$@"; }
  ctl_pull() { cp "$CTL_DIR/$1" "$O/$1" 2>/dev/null || true; }
elif dry; then
  ctl()      { echo "  [dry] adb shell sh $CTL_REMOTE $*" >&3; [ "$1" = status ] && echo "state=DIGITAL_STOCK boot_id=dry"; return 0; }
  ctl_pull() { echo "  [dry] adb pull $CTL_DIR/$1 $O/$1" >&3; }
else
  ctl()      { "$ADB" shell sh "$CTL_REMOTE" "$@"; }
  ctl_pull() { "$ADB" pull "$CTL_DIR/$1" "$O/$1" > /dev/null 2>&1 || true; }
fi

# Make sure the controller is on the goggles: /data/local/tmp survives a power cycle, so after any run
# the controller is already there; the push is a cheap guarantee for the manual stop run on its own.
# Only odji_ctl itself is pushed -- the restore files were pushed by analog_start.sh, and a radio this
# boot never touched needs none of them (odji_ctl stop is a no-op then).
STAGE=install
A shell "mkdir -p $T" > /dev/null 2>&1
A push "$REL/odji_ctl" "$T/odji_ctl" > /dev/null 2>&1
A shell "chmod 755 $T/odji_ctl" > /dev/null 2>&1

# Hand the stop to the controller (spec 6.2, 7.3): the takeover of a live session, the no-op on a radio
# this boot never touched, or the full restore -- all inside odji_ctl on the goggles.
STAGE=stop
sum "== stopping: odji_ctl stop -- the goggles restore by themselves (about a minute): do not unplug"
ctl stop || sum "stop: odji_ctl stop did not run cleanly; the goggles restore by themselves within about a minute (watchdog); to be sure, power them off and on"

# Wait until the state is terminal, then pull the session records for the report (spec 8.1 step 6).
_w=0; _st=""
while [ "$_w" -lt 420 ]; do
  _st=$(ctl status 2>/dev/null | sed -n 's/^state=\([A-Z_]*\).*/\1/p')
  case "$_st" in DIGITAL_STOCK|DIGITAL_HOOKED|NEEDS_POWER_CYCLE) break;; esac
  _w=$((_w + 2)); zz 2
done
sum "final state: ${_st:-unknown}"
ctl_pull session.log; ctl_pull state; ctl_pull verdict
[ -f "$O/verdict" ] && sum "verdict: $(head -1 "$O/verdict")"
sum "end: $(date '+%F %T') at: $STAGE"
echo "Summary: $SUM  (attach it with the status lines to an issue: see README.md, 'Report your result')"