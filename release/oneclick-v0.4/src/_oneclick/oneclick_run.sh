#!/usr/bin/env bash
# oneclick_run.sh - the one-click package's supervisor around the start script (_app/v0.4/analog_v04.sh).
# SPDX-License-Identifier: AGPL-3.0-or-later
#
#   oneclick_run.sh start [--seconds N] [--freq MHz]   run it (no --freq: channel search; default 3600 s);
#                                                      Enter (or Ctrl-C) stops it and restores the goggles
#   oneclick_run.sh stop                               stop and restore by hand
#   oneclick_run.sh report [run folder]                pack the logs of a run into a zip for the tester report
#
# It starts the script, reads the Enter key for the user, restores the goggles by itself if the start script ended
# without doing so, always packs the logs into a zip, and says in plain words what happened.
# For the program that started it: <runs>/last_run.state holds "started <run folder>" while a run is on,
# <run folder>/.child.pid is the process to stop with `kill -TERM`, <run folder>/summary.txt ends with RESTORED or
# NOT FULLY RESTORED, <run folder>/RESULT.txt is the same in plain words.
# Environment: ANALOG_ONECLICK_CONSENT=yes (set by the launcher after the user accepted the risk notice),
# ANALOG_ADB, ANALOG_PYTHON, ANALOG_GGL_SETUP (as for analog_v04.sh), ANALOG_RUNS (where the run folders go).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
APP=$(cd "$HERE/../_app/v0.4" && pwd) || exit 1
RUNS=${ANALOG_RUNS:-$HOME/shramko-analog-runs}
PYBIN=${ANALOG_PYTHON:-python3}
REPORT_ISSUE="https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/134"
mkdir -p "$RUNS" || { echo "Cannot create $RUNS"; exit 1; }
MODE=${1:-start}; [ $# -gt 0 ] && shift
STATE="$RUNS/last_run.state"

winp() { if command -v cygpath > /dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi; }
RES=""   # while set, say() also writes the line to this file (RESULT.txt, shown again by the launcher)
say() { echo "$*"; [ -n "$RES" ] && echo "$*" >> "$RES"; return 0; }
rule() { echo "------------------------------------------------------------------------"; }

restore_tail() { # $1 summary file: how the restore ended (for the endings that do not say it themselves)
  if grep -aq 'NOT FULLY RESTORED' "$1"; then
    say "!!! The goggles may not be fully back to normal. Switch them OFF and ON now: that undoes everything this program changed."
  elif grep -aq 'RESTORED' "$1"; then
    say "The goggles are back to normal (DJI digital mode). Switch the goggles off and on before you use them with a DJI drone."
  fi
}
explain() { # $1 summary file -> plain words about the end of the run (the first match wins)
  local s=$1
  if grep -aq 'REFUSED: Close DJI Assistant 2' "$s"; then
    say "Close DJI Assistant 2 first. If it is updating your goggles, let the update finish; do not start this during a firmware update."
    restore_tail "$s"
  elif grep -aq 'REFUSED: .*01\.00\.1400' "$s"; then   # only the two firmware refusals name the version
    say "The goggles have a firmware this package does not work with. Only DJI Goggles 3 with firmware 01.00.1400 is supported."
    say "Please do not update the goggles to try this."
    restore_tail "$s"
  elif grep -aq 'REFUSED: .*not a DJI Goggles 3' "$s"; then
    say "The device on USB is not a DJI Goggles 3. This package works with Goggles 3 only. Nothing was changed."
  elif grep -aq 'REFUSED: more than one adb device' "$s"; then
    say "More than one device answers on USB (a phone?). Unplug everything except the goggles and start again."
  elif grep -aq 'REFUSED: .*no adb device' "$s"; then
    say "The goggles did not show up after Shramko Goggles Link ran. Switch the goggles off and on, wait for the DJI picture,"
    say "plug the cable into a USB port on the PC itself (not a hub or a dock), and start again."
  elif grep -aq 'REFUSED: dji_glasses not running' "$s"; then
    say "The goggles were not ready. Wait until you see the DJI screen in them, then start again. If a run was cut off"
    say "before, switch the goggles off and on first."
  elif grep -aq 'REFUSED: .*Goggles Link .*not found' "$s"; then
    say "Shramko Goggles Link was not found. Download its installer once from the page the launcher showed, keep it in Downloads, start again."
  elif grep -aq 'REFUSED: the SELinux report' "$s"; then
    say "Shramko Goggles Link did not give the report this start needs. Switch the goggles off and on, wait for the DJI picture, start again."
  elif grep -aq 'REFUSED: another session holds' "$s"; then
    say "Another run is still marked as active. If none is running, delete the lock folder named in the line above and start again."
  elif grep -aq 'REFUSED: bin/ files differ' "$s"; then
    say "A file of this package was changed or damaged. Download the zip again from the release page and extract it fresh."
  elif grep -aq 'REFUSED: the video plane stays with DJI' "$s"; then
    say "DJI's own picture kept the screen. If the goggles show their camera view, double-tap them once; if they show a blue"
    say "live view, switch them off and on. Then start again."
    restore_tail "$s"
  elif grep -aqE 'REFUSED: (the radio measured nothing|the radio did not take the hook|the channel search)' "$s"; then
    say "The radio did not come up in a good state this time. Switch the goggles off and on, then start again;"
    say "if it repeats, tell us in issue #57."
    restore_tail "$s"
  elif grep -aq 'REFUSED:' "$s"; then
    say "The start was stopped. The reason is in the line that starts with REFUSED:"
    say "$(grep -a 'REFUSED:' "$s" | head -2 | cut -c1-200)"
    restore_tail "$s"
  elif grep -aq 'NO VIDEO on' "$s"; then
    say "No video: is the drone on, with an analog camera set to NTSC, one to three metres from the goggles?"
    say "(If it is on and still no picture: is the camera analog, not digital? Set it to NTSC and try again.)"
    restore_tail "$s"
  elif grep -aq 'NOT FULLY RESTORED' "$s"; then
    say "!!! The goggles may not be fully back to normal. Switch them OFF and ON now: that undoes everything this program changed."
  elif grep -aq 'RESTORED' "$s"; then
    say "The goggles are back to normal (DJI digital mode). Service mode stays on until you switch them off."
    say "Switch the goggles off and on before you use them with a DJI drone."
  else
    say "The run ended in a way this program has no plain words for. Look at summary.txt in the run folder or send the report zip."
  fi
}

report_zip() { # run folder(s): print the zip path
  local a=() p; for p in "$@"; do a+=("$(winp "$p")"); done
  "$PYBIN" -X utf8 "$(winp "$HERE/collect_report.py")" "${a[@]}" 2> /dev/null
}

# The lock a start script leaves behind when it was killed hard (a closed window). It is removed only when the process
# that owned it is the one of that run and is gone, so that the restore is not refused because of it.
free_stale_lock() { # $1 run folder
  local l=${ANALOG_LOCK:-${TMP:-/tmp}/shramko-analog-goggles.lock} p
  p=$(cat "$1/.child.pid" 2> /dev/null); [ -n "$p" ] || return 0
  kill -0 "$p" 2> /dev/null && return 0
  grep -aq "pid $p," "$l/owner" 2> /dev/null || return 0
  rm -f "$l/owner"; rmdir "$l" 2> /dev/null; }

case "$MODE" in
start)
  if [ "${ANALOG_ONECLICK_CONSENT:-}" != yes ]; then
    echo "No consent given: start this from START-HERE-WINDOWS.cmd."; exit 2
  fi
  case " $* " in *" --seconds "*) ;; *) set -- "$@" --seconds 3600;; esac
  O="$RUNS/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$O"; PIDF="$O/.child.pid"
  echo "started $O" > "$STATE"
  rule
  say "ANALOG FPV LINK IS STARTING"
  say " - Your drone and its video transmitter must be ON (NTSC). Bench only: never fly with this."
  say " - First the goggles are checked and prepared, then the channel is searched. This takes 2 to 3 minutes."
  say " - When a line with the word 'live' appears, look into the goggles: the colour picture is coming."
  say " - Do not double-tap the goggles while the picture runs."
  say " - TO STOP: press ENTER in this window. (Ctrl+C does the same.)"
  say "   Stopping puts the goggles back to normal and takes about a minute."
  say "   Do not unplug and do not close this window while it restores."
  rule
  trap ':' INT   # Ctrl-C reaches the start script too; this window stays until the restore is done
  ( trap 'exit 0' TERM
    if IFS= read -r _enter; then   # Enter = stop; a closed input (no keyboard) is not a stop request
      for _i in 1 2 3 4 5; do [ -s "$PIDF" ] && break; sleep 1; done
      kill -TERM "$(cat "$PIDF" 2> /dev/null)" 2> /dev/null
    fi ) <&0 &
  WATCH=$!
  disown "$WATCH" 2> /dev/null
  ANALOG_OUT="$O" bash -c 'echo $$ > "$1"; shift; exec bash "$@"' _ "$PIDF" "$APP/analog_v04.sh" start --accept-risk "$@" < /dev/null
  RC=$?
  kill "$WATCH" 2> /dev/null; sleep 0.3; kill -9 "$WATCH" 2> /dev/null
  rule
  S="$O/summary.txt"; OS=""
  [ -f "$S" ] || echo "RESTORED: the run ended before anything was touched on the goggles (exit code $RC)" > "$S"
  if ! grep -aqE 'RESTORED|REFUSED' "$S"; then   # the start script ended without its own restore: do it now
    say "The start did not finish cleanly (exit code $RC). Putting the goggles back to normal now (about a minute)."
    free_stale_lock "$O"
    OS="$O-stop"; mkdir -p "$OS"
    ANALOG_OUT="$OS" bash "$APP/analog_v04.sh" stop < /dev/null > "$OS/stop_output.txt" 2>&1; SRC=$?
    if grep -aq 'RESTORED' "$OS/summary.txt" 2> /dev/null; then grep -a 'RESTORED' "$OS/summary.txt" | tail -1 >> "$S"
    else echo "NOT FULLY RESTORED: the restore did not run (exit code $SRC): switch the goggles off and on" >> "$S"; fi
  fi
  RES="$O/RESULT.txt"; : > "$RES"   # the launcher shows this text again when this window is gone
  say "How it ended (exit code $RC):"; explain "$S"
  RES=""
  echo "finished $RC $O" > "$STATE"
  if [ -n "$OS" ]; then Z=$(report_zip "$O" "$OS"); else Z=$(report_zip "$O"); fi
  rule
  if [ -n "${Z:-}" ]; then
    say "REPORT FOR THE TESTERS: $Z"
    say "Please attach it to issue #57 and tell us what camera and transmitter you used and what you saw:"
    say "$REPORT_ISSUE"
  else say "(The report zip could not be made. The logs are in $O.)"; fi
  rule
  exit "$RC";;
stop)
  P=$(sed -n 's/^started //p' "$STATE" 2> /dev/null); [ -n "$P" ] && free_stale_lock "$P"
  O="$RUNS/$(date +%Y%m%d-%H%M%S)-stop"; mkdir -p "$O"
  say "Putting the goggles back to normal (about a minute). Do not unplug and do not close this window."
  ANALOG_OUT="$O" bash "$APP/analog_v04.sh" stop < /dev/null
  RC=$?
  S="$O/summary.txt"
  grep -aq 'RESTORED' "$S" 2> /dev/null || echo "NOT FULLY RESTORED: the restore did not run (exit code $RC): switch the goggles off and on" >> "$S"
  RES="$O/RESULT.txt"; : > "$RES"
  explain "$S"
  RES=""
  echo "finished $RC $O" > "$STATE"
  Z=$(report_zip "$O"); [ -n "${Z:-}" ] && say "Report: $Z"
  exit "$RC";;
report)
  F=${1:-$(ls -d "$RUNS"/2* 2> /dev/null | tail -1)}
  [ -n "$F" ] && Z=$(report_zip "$F") && [ -n "${Z:-}" ] && { echo "$Z"; exit 0; }
  echo "no run folder found in $RUNS"; exit 1;;
*) echo "usage: oneclick_run.sh start|stop|report"; exit 64;;
esac
