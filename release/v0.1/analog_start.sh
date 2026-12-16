#!/usr/bin/env bash
# analog_start.sh - Shramko Analog FPV Link v0.1.0-alpha: analog 5.8 GHz FPV picture on DJI Goggles 3 (fw 01.00.1400).
# SPDX-License-Identifier: AGPL-3.0-or-later. Bench and research use only, never in flight. Read README.md first.
#
# Migration step 7 (spec 8.1, 12): the PC side is thin. The PC does the Goggles Link service mode, the host
# sha gate, the push + verify of the release, reads the goggles' boot_id and the SELinux report
# (--sel-verified), and then hands the whole run to the controller on the goggles: `odji_ctl start --caller pc`.
# The bring-up, the arm retries, the scan, the tune, the live supervisor, the restore and the watchdog all run
# on the goggles inside odji_ctl (migration steps 2-6); the bash bring-up/scan/tune/live copies left the start
# path. The PC beats the dead-man heartbeat every 2 s (`odji_ctl alive`), tails session.log and reads the state
# until it is terminal, and on Ctrl-C or the exit trap calls `odji_ctl stop`, reads until DIGITAL_* /
# NEEDS_POWER_CYCLE and pulls session.log, state and verdict for the report.
#
# Usage (Windows PC, Git Bash, goggles on USB, drone camera and video transmitter switched on):
#   bash analog_start.sh                    scan all channels, tune to the strongest, live until Ctrl-C
#   bash analog_start.sh --channel R1       no scan: band letter + number (A B E F R L D U O H X, as the scan names them)
#   bash analog_start.sh --freq 5658        no scan: a frequency from the same table (MHz)
#   bash analog_start.sh --pieces 3         stop by itself after 3 live pieces (default: live until Ctrl-C)
#   bash analog_start.sh --chunk 60         seconds per live piece (default 120)
#   bash analog_start.sh --dry              no goggles needed: prints every adb command
# Env: ANALOG_ADB (adb.exe, default: adb on PATH), ANALOG_GGL_SETUP (ShramkoGogglesLink-Setup-1.6.6.exe, default in
#   Downloads), ANALOG_OUT (output folder), ANALOG_PYTHON (python 3), ANALOG_DBM (scan threshold, -55). Host-test
#   seams (unset on a real run): ODJI_CTL_HOST runs the controller on the host, with ODJI_ROOT / ODJI_PROC / ODJI_FILES.
# On exit, Ctrl-C or any error the exit trap calls `odji_ctl stop`: the goggles restore themselves (plain bring-up,
# restore x3, fast 0, video plane off) and the PC pulls session.log, state and verdict. If the window was closed
# hard, run analog_stop.sh. A power cycle of the goggles also undoes everything this project changes.
PIECES=""; CHAN=""; FREQ=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry) export ANALOG_DRY=1;;
    --channel) CHAN=$(echo "${2:-}" | tr 'a-z' 'A-Z'); shift;;
    --freq) FREQ=${2:-}; shift;;
    --pieces) PIECES=${2:-}; shift;;
    --chunk) export ANALOG_CHUNK_S=${2:-120}; shift;;
    -h|--help) sed -n '2,28p' "$0"; exit 0;;
    *) echo "unknown argument $1 (see: bash analog_start.sh --help)"; exit 64;;
  esac; shift
done
. "$(dirname "$0")/analog_common.sh"
case "$CHUNK" in ''|*[!0-9]*) echo "--chunk needs a whole number of seconds"; exit 64;; esac
[ "$CHUNK" -ge 10 ] && [ "$CHUNK" -le 3000 ] || { echo "--chunk: 10 to 3000 s"; exit 64; }
case "$PIECES" in ''|*[!0-9]*) ;; *) [ "$PIECES" -gt 0 ] || { echo "--pieces needs a whole number greater than 0"; exit 64; };; esac

# The 68 channels the receiver scans (copied from the window 2 scan output); --channel and --freq must be one of them.
TABLE="A1=5865 A2=5845 A3=5825 A4=5805 A5=5785 A6=5765 A7=5745 A8=5725 B1=5733 B2=5752 B3=5771 B4=5790 B5=5809 B6=5828
B7=5847 B8=5866 E1=5705 E2=5685 E3=5665 E4=5645 E5=5885 E6=5905 E7=5925 E8=5945 F1=5740 F2=5760 F3=5780 F4=5800 F5=5820
F6=5840 F7=5860 F8=5880 R1=5658 R2=5695 R3=5732 R4=5769 R5=5806 R6=5843 R7=5880 R8=5917 L5=5493 L6=5533 L7=5573 L8=5613
D4=5473 D5=5510 D6=5547 D7=5584 D8=5621 U8=5486 O1=5474 O2=5492 O3=5510 O4=5528 O5=5546 O6=5564 O7=5582 O8=5600 H1=5653
H2=5703 H3=5753 H4=5803 H5=5853 H6=5903 H7=5953 X6=5140 X7=5170 X8=5200"
if [ -n "$CHAN" ]; then F=$(echo $TABLE | tr ' ' '\n' | grep "^$CHAN=" | cut -d= -f2)
  [ -n "$F" ] || { echo "--channel $CHAN is not in the receiver's table: $(echo $TABLE | tr '\n' ' ')"; exit 64; }; CH=$CHAN
elif [ -n "$FREQ" ]; then CH=$(echo $TABLE | tr ' ' '\n' | grep "=$FREQ$" | head -1 | cut -d= -f1)
  [ -n "$CH" ] || { echo "--freq $FREQ is not in the receiver's table (MHz): $(echo $TABLE | tr '\n' ' ')"; exit 64; }; F=$FREQ
fi

if dry; then out_dir -dry; else out_dir ""; fi

# The controller on the goggles and the host-test seam (spec 8.1, 13). On a real run every verb goes through
# `adb shell sh /data/local/tmp/odji/odji_ctl`; ODJI_CTL_HOST runs the very same script on the host so the host
# test (tests/test_pc_flow.py) drives the whole PC flow against the mock adb, with the records under ODJI_ROOT/ctl.
CTL_REMOTE=/data/local/tmp/odji/odji_ctl
CTL_DIR=/data/local/tmp/odji/ctl
if [ -n "${ODJI_CTL_HOST:-}" ]; then
  CTL_DIR="${ODJI_ROOT:-$(dirname "$ODJI_CTL_HOST")}/ctl"
  ctl()      { sh "$ODJI_CTL_HOST" "$@"; }
  ctl_cat()  { cat "$CTL_DIR/$1" 2>/dev/null; }
  ctl_pull() { cp "$CTL_DIR/$1" "$O/$1" 2>/dev/null || true; }
else
  ctl()      { "$ADB" shell sh "$CTL_REMOTE" "$@"; }
  ctl_cat()  { "$ADB" shell cat "$CTL_DIR/$1" 2>/dev/null | tr -d '\r'; }
  ctl_pull() { "$ADB" pull "$CTL_DIR/$1" "$O/$1" > /dev/null 2>&1 || true; }
fi

STARTED=0
on_exit() {
  local rc=$?
  trap '' INT TERM
  for j in $(jobs -p); do kill "$j" 2>/dev/null; done
  if [ "$STARTED" = 1 ]; then
    # Ctrl-C, an error or the end of the run: ask the controller to stop and restore, then keep reading
    # until the state is terminal (spec 8.1 step 5). If adb is gone the watchdog on the goggles restores by
    # itself within about a minute; a power cycle always undoes the rest.
    sum "stopping: odji_ctl stop -- the goggles restore by themselves (about a minute): do not unplug"
    ctl stop || sum "stop: odji_ctl stop did not run cleanly; the goggles restore by themselves within about a minute (watchdog); to be sure, power them off and on"
    _oe_w=0; _oe_st=""
    while [ "$_oe_w" -lt 420 ]; do
      _oe_st=$(ctl status 2>/dev/null | sed -n 's/^state=\([A-Z_]*\).*/\1/p')
      case "$_oe_st" in DIGITAL_STOCK|DIGITAL_HOOKED|NEEDS_POWER_CYCLE) break;; esac
      _oe_w=$((_oe_w + 2)); sleep 2
    done
    sum "final state: ${_oe_st:-unknown}"
    ctl_pull session.log; ctl_pull state; ctl_pull verdict   # spec 8.1 step 6: pull the session records
  fi
  sum "end: $(date '+%F %T'), exit rc=$rc at: $STAGE"
  echo "Summary: $SUM  (attach it with the status lines to an issue: see README.md, 'Report your result')"
}
trap on_exit EXIT
trap 'exit 130' INT TERM

sum "== Shramko Analog FPV Link $VERSION start -> $O$(dry && echo ' [DRY]')"
STAGE=preflight
echo "  host: $(uname -s), bash $BASH_VERSION, python: $("$PY" --version 2>&1 | head -1)"
host_gate
dry || [ -n "$ADB" ] || refusal "adb not found: install Android platform-tools or set ANALOG_ADB to adb.exe"
service_mode start

# The goggles' boot_id and the SELinux report gate (spec 8.1 step 2): when the Goggles Link report shows exactly
# one SELinux address and the firmware handshake is 01.00.1400 or absent, the controller may write the one SELinux
# byte for this boot, so the PC passes --sel-verified <SEL>@<boot_id>. Without the report (no Goggles Link run) the
# controller refuses the SELinux write itself when SELinux is enforcing (spec 5.1 step 4b).
STAGE=boot_id
GG_BOOT=$(A shell cat /proc/sys/kernel/random/boot_id 2>/dev/null | tr -d '\r')
SEL_VERIFIED=""
if [ -f "$O/goggles_link.txt" ] && grep -aq "matches=1, candidates=$SEL" "$O/goggles_link.txt" \
   && { [ -z "$FW_HS" ] || [ "$FW_HS" = 01.00.1400 ]; }; then
  SEL_VERIFIED="$SEL@$GG_BOOT"
  sum "SELinux report: matches=1 at $SEL for boot ${GG_BOOT:-?}; the controller writes the byte (--sel-verified)"
fi

# push + verify the release and the controller (spec 8.1 step 1). host_gate() above checked the release copies
# against SHA256SUMS.txt; the controller and the files it reads on the goggles are pushed and made executable,
# and the sha-pinned binaries go through gate_dev() (the controller's manifest gate re-checks them on the goggles).
STAGE=install
A shell "mkdir -p $T $P $T/bringup $T/tables $T/fw" > /dev/null 2>&1
for _f in odji_ctl manifest.sha256; do
  A push "$REL/$f" "$T/$f" > /dev/null 2>&1; A shell "chmod 755 $T/$f" > /dev/null 2>&1
done
A push "$REL/fw/sparrow2_01.00.1400.sha256" "$T/fw/sparrow2_01.00.1400.sha256" > /dev/null 2>&1
[ -f "$REL/tables/build_1400.txt" ] && A push "$REL/tables/build_1400.txt" "$T/tables/build_1400.txt" > /dev/null 2>&1
A push "$REL/bringup/hooks/s2_ap_hook_g3_r9.bin"  "$T/bringup/s2_ap_hook_g3.bin"     > /dev/null 2>&1
A push "$REL/bringup/hooks/s2_ap_hook_g3_r8b.bin" "$T/bringup/s2_ap_hook_g3_r8b.bin" > /dev/null 2>&1
A push "$REL/bringup/s2_usb3_ctl" "$T/bringup/s2_usb3_ctl" > /dev/null 2>&1
A shell "chmod 755 $T/bringup/s2_usb3_ctl" > /dev/null 2>&1
gate_dev $T/daemon_s2_sdr_daemon_r11 b2ea39e3b6c5766b "$BIN/daemon_s2_sdr_daemon_r11"
gate_dev $T/s2_usb3_ctl_b9 411790f75e0a34de "$BIN/s2_usb3_ctl_b9"
gate_dev $P/sdr_plane_out 850f349090412633 "$BIN/sdr_plane_out"
gate_dev /data/local/tmp/die_probe ec683392968ba1d5 "$BIN/die_probe"

# Hand the run to the controller (spec 8.1 step 3): it returns at once, the session runs on the goggles.
STAGE=start
STARTED=1
_odji_args="start --caller pc --on-fail digital"
[ -n "$PIECES" ] && _odji_args="$_odji_args --pieces $PIECES"
[ -n "$SEL_VERIFIED" ] && _odji_args="$_odji_args --sel-verified $SEL_VERIFIED"
[ -n "$F" ] && _odji_args="$_odji_args $F"
sum "== starting the controller on the goggles: odji_ctl $_odji_args"
ctl $_odji_args || { sum "START failed: the controller refused (the lines above say why); nothing was left half-done"; exit 1; }

# The dead-man heartbeat and the session log (spec 8.1 step 4): every 2 s beat the watchdog, tail the new lines
# of session.log and read the state, until the state is terminal.
sum "== LIVE on ${CH:-?} ${F:-scanned} MHz: the picture is on the goggles (display VOP 0). Ctrl-C stops and restores."
SHOWN=0
while :; do
  ctl alive
  _log=$(ctl_cat session.log 2>/dev/null)
  _n=$(printf '%s\n' "$_log" | grep -c '')
  if [ "$_n" -gt "$SHOWN" ]; then
    printf '%s\n' "$_log" | sed -n "$((SHOWN + 1)),${_n}p" | sed 's/^/  session| /'
    SHOWN=$_n
  fi
  _st=$(ctl status 2>/dev/null | sed -n 's/^state=\([A-Z_]*\).*/\1/p')
  case "$_st" in DIGITAL_STOCK|DIGITAL_HOOKED|NEEDS_POWER_CYCLE) break;; esac
  zz 2
done