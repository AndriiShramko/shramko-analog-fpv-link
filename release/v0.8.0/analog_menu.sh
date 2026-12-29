#!/usr/bin/env bash
# analog_menu.sh - Shramko Analog FPV Link v0.8.0-alpha: analog in the goggles' own menu, DJI Goggles 3, 01.00.1600.
# SPDX-License-Identifier: AGPL-3.0-or-later
#
#   bash analog_menu.sh status                     read-only: what of ours is on the goggles
#   bash analog_menu.sh try --accept-risk          Temporary: ANALOG in Select Aircraft until you switch the goggles off
#   bash analog_menu.sh end --accept-risk          end the Temporary now (switching the goggles off ends it too)
#   bash analog_menu.sh install --accept-risk      Permanent: ANALOG in Select Aircraft after every power-on
#   bash analog_menu.sh remove --accept-risk       back to stock, checked against the backup taken at install
#   bash analog_menu.sh boot-off --accept-risk     keep it installed, do not start it at power-on (boot-on: start again)
#   bash analog_menu.sh pause --accept-risk        Permanent: DJI's screen and O4 now; ANALOG comes back with resume
#   bash analog_menu.sh resume --accept-risk       start the paused Permanent again from this PC
#   bash analog_menu.sh usb-on --accept-risk       tinkerglass' own USB mode from the next power-on (usb-off: off again)
#
# The engine is tinkerglass (AGPL-3.0-or-later, commit 0274146 built from source, with analog, network and screencast mods,
# see menu/goggles-mods/dist-tinkerglass/README.md), pinned by SHA-256 in menu/orchestrator/bundle_pin.py; every file inside the zip is checked too. The Python code in menu/ is
# Shramko Goggles Link's analog menu module (branch feat/analog-menu-switch, commit fcaca3a), the code that was
# checked on real goggles on 13.12.2026. Read README.md next to this file first.
# Needs: DJI Goggles 3 on USB with firmware 01.00.1600; Python 3.9 or newer; adb (Android platform-tools); after a
# power-on without adb, a Shramko Goggles Link installer in Downloads (1.6.6 to 1.10.2, the newest is taken) turns on
# service mode. Close DJI Assistant 2 first.
# Env: ANALOG_PY (python), ANALOG_ADB (adb), ANALOG_GGL_SETUP (Goggles Link installer), ANALOG_LOCK, ANALOG_OUT.
export MSYS_NO_PATHCONV=1
unset SHRAMKO_GOGGLES                       # the bus-name pick of Goggles Link needs its USB modules; not shipped here
VERSION=v0.8.0-alpha
REL=$(cd "$(dirname "${BASH_SOURCE[0]}")" && { pwd -W 2>/dev/null || pwd; })
MENU=$REL/menu/orchestrator/analog_menu.py
LOCK=${ANALOG_LOCK:-${TMP:-/tmp}/shramko-analog-goggles.lock}   # the same lock as v0.3.1 and v0.4: one session per goggles
HAVE_LOCK=0

CMD=${1:-}; shift || true
ACCEPT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --accept-risk) ACCEPT=1;;
    *) echo "unknown argument $1 (see the head of this file)"; exit 64;;
  esac; shift
done
case "$CMD" in
  status) PYCMD=status;;
  try) PYCMD=try;;
  end|remove) PYCMD=uninstall;;
  install) PYCMD=install;;
  boot-off) PYCMD=boot-off;;
  boot-on) PYCMD=boot-on;;
  usb-off) PYCMD=usb-off;;
  usb-on) PYCMD=usb-on;;
  pause) PYCMD=pause;;
  resume) PYCMD=resume;;
  *) sed -n 2,21p "$0"; exit 64;;
esac
if [ "$CMD" != status ] && [ "$ACCEPT" != 1 ]; then
  cat <<'RISK'
RISK NOTICE. This changes your DJI Goggles 3 (firmware 01.00.1600 only). It is not DJI software and DJI does not
support it. Read README.md first.
- try: tinkerglass is loaded into the goggles' memory; /data/tinkerglass keeps its settings until you run end or
  remove. Switching the goggles off ends it.
- install: tinkerglass is written to /vendor/tinkerglass and two start files in /cache/upgrade_test start it at every
  power-on. A backup of those files is taken first, and remove checks the goggles against it.
- SELinux is set to permissive until the goggles are switched off (the same step Shramko Goggles Link uses); with
  install, tinkerglass sets it again at every power-on it starts at, until you run boot-off or remove.
- install runs only on goggles with nothing of tinkerglass on them; end, remove and boot-off work on any firmware.
- pause stops the Permanent mode's session (DJI's screen and O4 come back; the start at power-on stays); resume
  starts it again from this PC, and that session ends when adb restarts or the goggles' USB layout changes.
- usb-on: from the next power-on any program on this PC can write or delete files on the goggles and run any command
  there as root, without pairing, until usb-off. install and boot-on leave that mode off.
- Never use any of this while DJI Assistant 2 is open or a firmware update is running.
If you accept this, run the same command again with --accept-risk at the end.
RISK
  exit 2
fi

say() { echo "$(date +%T) $*"; [ -n "${O:-}" ] && echo "$(date +%T) $*" >> "$O/timeline.txt"; }
refuse() { say "REFUSED: $*"; free_lock; exit 3; }
# The lock of analog_cli.py, taken by its own code (take_lock, B-124): a lock is busy while the session in it works, one
# left by a session that was cut off is cleared. The line names this shell. Git Bash numbers its processes itself: it is
# the Windows number, or every reader takes this session for ended.
take_lock() { local out rc pid lock=$LOCK
  pid=$(cat /proc/$$/winpid 2> /dev/null || echo $$)
  command -v cygpath > /dev/null 2>&1 && lock=$(cygpath -m "$LOCK")
  out=$($PY -X utf8 -I -c 'import pathlib, runpy, sys
cli = runpy.run_path(sys.argv[1], run_name="analog_cli")
try:
    cli["take_lock"](pathlib.Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
except cli["Refused"] as e:
    sys.exit(print(e) or 3)' "$REL/analog_cli.py" "$lock" "$CMD" "$pid" 2>&1); rc=$?
  [ "$rc" = 0 ] && { HAVE_LOCK=1; return; }
  refuse "$(printf '%s\n' "$out" | tail -1)"; }
free_lock() { [ "$HAVE_LOCK" = 1 ] || return 0; rm -f "$LOCK/owner"; rmdir "$LOCK" 2> /dev/null; HAVE_LOCK=0; }
trap free_lock EXIT

O=${ANALOG_OUT:-$REL/runs/$(date +%Y%m%d-%H%M%S)-$CMD}
mkdir -p "$O" || { echo "cannot create the run folder $O"; exit 1; }

# Python 3.9 or newer, standard library only
PY=""
for c in "${ANALOG_PY:-}" "py -3" python3 python; do
  [ -n "$c" ] || continue
  if $c -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' > /dev/null 2>&1; then PY=$c; break; fi
done
[ -n "$PY" ] || refuse "Python 3.9 or newer not found: install it from python.org, or set ANALOG_PY to python.exe"

# adb: ANALOG_ADB, then PATH
ADB=${ANALOG_ADB:-adb}
"$ADB" version > /dev/null 2>&1 || refuse "adb not found: install Android platform-tools and put adb on PATH, or set ANALOG_ADB"

# the pinned files on this PC, before anything else
( cd "$REL/menu/goggles-mods/dist-tinkerglass" && sha256sum -c --quiet SHA256SUMS.txt ) > /dev/null 2>&1 \
  || refuse "menu/goggles-mods/dist-tinkerglass: the tinkerglass zip is not the pinned one"
( cd "$REL" && sha256sum -c --quiet SHA256SUMS.txt ) > /dev/null 2>&1 \
  || refuse "the files of this release differ from SHA256SUMS.txt: download the release again"
take_lock
say "Shramko Analog FPV Link $VERSION: $CMD (run folder $O)"

# service mode: adb comes up after a power-on only through Shramko Goggles Link (DUML, until power-off), or by
# itself when the Permanent mode's USB mode runs. Only an installer with a known SHA-256 is ever run.
adb_up() { [ "$("$ADB" get-state 2> /dev/null | tr -d '\r')" = device ]; }
# the DJI programs Shramko Goggles Link 1.6.6 to 1.7.0 would close and later ones stop at (winpnp.py DJI_PROCESS_NAMES)
assistant_open() { command -v tasklist > /dev/null 2>&1 && tasklist 2> /dev/null | tr -d '\r' \
  | grep -qiE '^(dji assistant 2|djiservice|djiservicecore|djibrowser)\.exe '; }
# analog_cli.py's own choice and list (pick_ggl_setup): the SHA-256 decides, the newest listed one is taken
pick_gl() { local out given=${ANALOG_GGL_SETUP:-}
  [ -n "$given" ] && command -v cygpath > /dev/null 2>&1 && given=$(cygpath -m "$given")
  out=$($PY -X utf8 -I -c 'import runpy, sys
cli = runpy.run_path(sys.argv[1], run_name="analog_cli")
f, version, unlisted = cli["pick_ggl_setup"](sys.argv[2] or None)
if f is None:
    sys.exit(print(", ".join(unlisted[:3])) or 1)
sys.stdout.buffer.write(("%s\n%s\n" % (version, f.as_posix())).encode("utf-8"))' "$REL/analog_cli.py" "$given" 2> /dev/null) \
    || { UNLISTED=$(printf '%s' "$out" | tr -d '\r'); return 1; }
  GL_VERSION=$(printf '%s\n' "$out" | sed -n 1p); SETUP=$(printf '%s\n' "$out" | sed -n 2p); [ -n "$SETUP" ]; }
if ! adb_up; then
  assistant_open && refuse "DJI Assistant 2 or its DJIService is running: close DJI Assistant 2 first (an older Shramko Goggles Link would close it, and that can cut a firmware update off)"
  pick_gl || refuse "${UNLISTED:+$UNLISTED is not a version this package knows, so it was not started; }the goggles are not in service mode: save Shramko Goggles Link 1.10.2 from https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/ in your Downloads folder and run this command again"
  say "Shramko Goggles Link $GL_VERSION: turning on service mode, until the goggles are switched off (up to 10 min; follow its window if it asks)"
  timeout 600 "$SETUP" --cli --scan-report --no-update-check < /dev/null > "$O/goggles_link.txt" 2>&1
  case $? in
    3) adb_up || refuse "Shramko Goggles Link is already open: close it and run this command again";;
    4) adb_up || refuse "DJI Assistant 2 is open: close it (never during a firmware update) and run this command again";;
  esac
  t0=$SECONDS
  until adb_up; do [ $((SECONDS - t0)) -ge 180 ] && refuse "no adb device 3 min after Shramko Goggles Link (see $O/goggles_link.txt)"; sleep 5; done
fi
[ "$("$ADB" devices | tr -d '\r' | grep -c "$(printf '\t')device$")" = 1 ] || refuse "more than one adb device: leave only the DJI Goggles 3 connected"
"$ADB" shell 'getprop ro.product.device' | tr -d '\r' | grep -q zv902 || refuse "the adb device is not a DJI Goggles 3 (e3t_zv902)"

if [ "$CMD" = end ]; then
  # end only a Temporary (or what one left): a Permanent install is removed with remove, never by end
  $PY -X utf8 "$MENU" status --adb "$ADB" > "$O/status-before.txt" 2>&1 || refuse "status failed: $(tail -1 "$O/status-before.txt")"
  st=$(grep -o '"state": "[a-z_]*"' "$O/status-before.txt" | head -1 | cut -d'"' -f4)
  case "$st" in
    temporary_until_power_off|leftovers) ;;
    not_installed) say "nothing of ours runs or is left on the goggles"; exit 0;;
    *) refuse "the goggles have the Permanent mode (state $st): use remove to take it off";;
  esac
fi

say "running: analog_menu.py $PYCMD"
set -o pipefail
if [ "$CMD" = status ]; then
  $PY -X utf8 "$MENU" "$PYCMD" --adb "$ADB" 2>&1 | tee "$O/run.txt"; rc=$?
else
  $PY -X utf8 "$MENU" "$PYCMD" --adb "$ADB" --accept-risk 2>&1 | tee "$O/run.txt"; rc=$?
fi
if [ "$rc" = 0 ]; then say "DONE: $CMD"; else say "FAILED: $CMD (exit $rc); the log is $O/run.txt"; fi
exit "$rc"
