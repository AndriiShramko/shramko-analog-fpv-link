#!/usr/bin/env bash
# oneclick_run.sh - the one-click package's supervisor around the tested start script (_app/analog_start.sh).
# SPDX-License-Identifier: AGPL-3.0-or-later
#
#   oneclick_run.sh start [analog_start.sh arguments]   run it; Enter (or Ctrl-C) stops it and restores the goggles
#   oneclick_run.sh stop  [--dry]                       run _app/analog_stop.sh (the restore by hand)
#   oneclick_run.sh report [run folder]                 pack the logs of a run into a zip for the tester report
#
# It does not change what the start script does (the logic is the tested v0.3.1, untouched). It starts it, reads the
# Enter key for the user, restores the goggles by itself if the start script ended without doing so, always packs
# the logs into a zip, and says in plain words what happened.
# Environment: ANALOG_ONECLICK_CONSENT=yes (set by the launcher after the user accepted the risk notice),
# ANALOG_ADB, ANALOG_PYTHON, ANALOG_GGL_SETUP (as for analog_start.sh), ANALOG_RUNS (where the run folders go).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
APP=$(cd "$HERE/../_app" && pwd)
RUNS=${ANALOG_RUNS:-$HOME/shramko-analog-runs}
PYBIN=${ANALOG_PYTHON:-python3}
REPORT_ISSUE="https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57"
mkdir -p "$RUNS" || { echo "Cannot create $RUNS"; exit 1; }
MODE=${1:-start}; [ $# -gt 0 ] && shift
STATE="$RUNS/last_run.state"
DRYARG=""; case " $* " in *" --dry "*) DRYARG="--dry";; esac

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
  if grep -aq 'REFUSED: .*firmware' "$s"; then
    say "The goggles have a firmware this package does not work with. Only DJI Goggles 3 with firmware 01.00.1400 is supported."
    say "Please do not update the goggles. Nothing was changed on them."
  elif grep -aq 'REFUSED: .*not a DJI Goggles 3' "$s"; then
    say "The device on USB is not a DJI Goggles 3. This package works with Goggles 3 only. Nothing was changed."
  elif grep -aq 'REFUSED: more than one adb device' "$s"; then
    say "More than one device answers on USB (a phone?). Unplug everything except the goggles and start again."
  elif grep -aq 'REFUSED: .*no adb device' "$s"; then
    say "The goggles did not show up after Shramko Goggles Link ran. Switch the goggles off and on, wait for the DJI picture,"
    say "plug the cable into a USB port on the PC itself (not a hub or a dock), and start again."
  elif grep -aq 'REFUSED: dji_glasses not running' "$s"; then
    say "The goggles were not ready. Wait until you see the DJI screen in them, then start again."
  elif grep -aq 'REFUSED: .*Goggles Link .*not found' "$s"; then
    say "Shramko Goggles Link was not found. Download its installer once from the page the launcher showed, keep it in Downloads, start again."
  elif grep -aq 'REFUSED: another session holds' "$s"; then
    say "Another run is still marked as active. If none is running, delete the lock folder named in the line above and start again."
  elif grep -aq 'REFUSED: release files differ' "$s"; then
    say "A file of this package was changed or damaged. Download the zip again from the release page and extract it fresh."
  elif grep -aq 'REFUSED:' "$s"; then
    say "The start was refused before anything was changed on the goggles. The reason is in the line that starts with REFUSED:"
    say "$(grep -a 'REFUSED:' "$s" | head -2 | cut -c1-200)"
  elif grep -aq 'NO TRANSMITTER' "$s"; then
    say "No video transmitter was found. Is the drone camera and its transmitter switched on, on a 5.8 GHz channel,"
    say "close to the goggles (1-3 metres), with its antenna on? Start again when it is."
    restore_tail "$s"
  elif grep -aq 'NO VIDEO on' "$s"; then
    say "No video: is the drone on, with an analog camera set to NTSC, one to three metres from the goggles?"
    say "(If it is on and still no picture: is the camera analog, not digital? Set it to NTSC and try again.)"
    restore_tail "$s"
  elif grep -aq 'STOP: arm ' "$s" || grep -aq 'STOP: no working bring-up' "$s" || grep -aq 'STOP: the capture does not start' "$s"; then
    say "The radio did not come up in a good state this time (the 'arm lottery', issue #36). It happens. Start again;"
    say "if it repeats, switch the goggles off and on first."
    restore_tail "$s"
  elif grep -aq 'NO PICTURE' "$s"; then
    say "The picture writer on the goggles stopped. Start again; if it repeats, tell us in issue #57."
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

case "$MODE" in
start)
  if [ "${ANALOG_ONECLICK_CONSENT:-}" != yes ] && [ -z "$DRYARG" ]; then
    echo "No consent given: start this from START-HERE-WINDOWS.cmd or START-HERE-MAC.command."; exit 2
  fi
  O="$RUNS/$(date +%Y%m%d-%H%M%S)"; [ -n "$DRYARG" ] && O="$O-dry"
  mkdir -p "$O"; PIDF="$O/.child.pid"
  echo "started $O" > "$STATE"
  rule
  say "ANALOG FPV LINK IS STARTING"
  say " - First the goggles are checked and prepared. This takes 1 to 3 minutes."
  say " - Then lines with the time and the word 'live' appear: the picture is coming."
  say "   Look into the RIGHT eyepiece. Bench only: never fly with this."
  say " - TO STOP: press ENTER in this window. (Ctrl+C does the same.)"
  say "   Stopping puts the goggles back to normal and takes about a minute."
  say "   Do not unplug and do not close this window while it says 'restoring'."
  rule
  trap ':' INT   # Ctrl-C reaches the start script too; this window stays until the restore is done
  ( trap 'exit 0' TERM
    if IFS= read -r _enter; then   # Enter = stop; a closed input (no keyboard) is not a stop request
      for _i in 1 2 3 4 5; do [ -s "$PIDF" ] && break; sleep 1; done
      kill -TERM "$(cat "$PIDF" 2> /dev/null)" 2> /dev/null
    fi ) <&0 &
  WATCH=$!
  disown "$WATCH" 2> /dev/null
  ANALOG_OUT="$O" bash -c 'echo $$ > "$1"; shift; exec bash "$@"' _ "$PIDF" "$APP/analog_start.sh" --accept-risk "$@" < /dev/null
  RC=$?
  kill "$WATCH" 2> /dev/null; sleep 0.3; kill -9 "$WATCH" 2> /dev/null
  rule
  S="$O/summary.txt"; OS=""
  RES="$O/RESULT.txt"; : > "$RES"   # the launcher shows this text again when this window is gone
  if [ -f "$S" ]; then
    if grep -aqE 'RESTORED|REFUSED' "$S"; then
      say "How it ended (exit code $RC):"; explain "$S"
    else   # the start script ended without its own restore: do it now
      say "The start did not finish cleanly (exit code $RC). Putting the goggles back to normal now (about a minute)."
      OS="$O-stop"; mkdir -p "$OS"
      ANALOG_OUT="$OS" bash "$APP/analog_stop.sh" $DRYARG < /dev/null > "$OS/stop_output.txt" 2>&1; SRC=$?
      if [ -f "$OS/summary.txt" ]; then explain "$OS/summary.txt"; else say "The restore did not run (exit code $SRC). Switch the goggles OFF and ON."; fi
    fi
  else
    say "The start script ended (exit code $RC) before it wrote a summary; nothing was changed on the goggles."
  fi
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
  O="$RUNS/$(date +%Y%m%d-%H%M%S)-stop"; [ -n "$DRYARG" ] && O="$O-dry"; mkdir -p "$O"
  say "Putting the goggles back to normal (about a minute). Do not unplug and do not close this window."
  ANALOG_OUT="$O" bash "$APP/analog_stop.sh" "$@" < /dev/null
  RC=$?
  RES="$O/RESULT.txt"; : > "$RES"
  S="$O/summary.txt"; [ -f "$S" ] && explain "$S"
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
