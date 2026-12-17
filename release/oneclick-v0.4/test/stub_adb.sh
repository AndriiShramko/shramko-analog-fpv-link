#!/usr/bin/env bash
# stub_adb.sh - a stand-in for adb in the tests (no goggles). SPDX-License-Identifier: AGPL-3.0-or-later
# It answers analog_v04.sh's commands the way the goggles' run logs of 13.12.2026 look, and keeps the fake goggles'
# state as small files in $STUB: get_state, glasses (init's state), gpid, ui (stock|ours), agent, av (our program
# runs), t4/ (our folder on the goggles), killed (pkill arrived).
# Behaviour switches, one file each in $STUB: scan = hit|nohit|deaf|hang, load = ok|fail|hang, live = short|long,
# stockfail (analog_view stock keeps failing), uistop = slow, orphan (a program left by a lost run).
S=${STUB:?STUB is not set}
if [ "${1:-}" = --argfile ]; then mapfile -d '' -t ARGS < "$2"; set -- "${ARGS[@]}"; fi
[ "${1:-}" = stub-id ] && { echo stub; exit 0; }
[ "${1:-}" = version ] && { echo "Android Debug Bridge version 1.0.41 (stub)"; exit 0; }
printf '%s\n' "$*" >> "$S/calls.log"
get() { cat "$S/$1" 2> /dev/null || echo "$2"; }
set_() { echo "$2" > "$S/$1"; }
nap() { command sleep "$1"; }
run_until_killed() { # $1 seconds at most; returns 0 when pkill arrived
  local n=$(( $1 * 10 )) i
  for ((i = 0; i < n; i++)); do [ -f "$S/killed" ] && return 0; nap 0.1; done; return 1; }
program() { rm -f "$S/killed"; : > "$S/av"; : > "$S/$1_started"; }
over() { rm -f "$S/av"; }

case "$*" in
  get-state) get get_state device;;
  devices) printf 'List of devices attached\nXXXXXXXXXXXX\tdevice\n\n';;
  'pull '*) echo "stub radio log line" > "$3";;
  'push '*) cp "$2" "$S/t4/${3##*/}";;
  'shell getprop ro.product.device') echo e3t_zv902;;
  'shell getprop init.svc.dji_glasses') get glasses running;;
  *'getenforce'*) echo Permissive;;
  *'echo "pid '*)   # health
    printf 'pid %s\ncores 5\nagent %s\n' "$(get gpid 11654)" "$(get agent running)"
    printf 'timing VOP 0:\t 237600000  100.079187 1920  120   51   44 1080   16   14    2 2011 active[native]\n'
    printf 'plane4 \t\tblending : pos: 0-0, order: 0, alpha: 0, alg: 0\nav %s\n' "$([ -f "$S/av" ] && echo 14000)";;
  *'sparrow2 && ls '*) printf '%s\n' /cali/sdr/nvram/amt.bin /cali/sdr/nvram/rf_nvram.bin za530_pro/ap.img za530_pro/cp.img
    printf '%s  %s\n' b619c7aa83859201b436f5cc47304a77 za530_pro/ap.img b619c7aa83859201b436f5cc47304a77 ap.img;;
  *'modem_firmware/sparrow2 && sha256sum'*) cat "$STUB_FW";;
  *'f() { grep -A3 "plane 4 - video"'*) printf '\tplane 4 - video: actually disabled\n';;
  'shell mkdir -p '*) mkdir -p "$S/t4/run" "$S/t4/config";;
  'shell chmod '*) ;;
  *'sha256sum analog_view radio_hook.bin libshramko_gui.so') (cd "$S/t4" && sha256sum analog_view radio_hook.bin libshramko_gui.so);;
  *'./analog_view version') echo "analog_view: stub of tinkerglass f5042f0 + Shramko patches";;
  *'setprop ctl.stop dji_glasses'*) set_ glasses stopped; : > "$S/gpid"
    [ "$(get uistop fast)" = slow ] && { : > "$S/uistop_started"; nap 4; }
    echo "svc=stopped left=";;
  *'LD_PRELOAD='*) set_ ui ours; set_ gpid 12932;;
  'shell pidof dji_glasses') get gpid 11654;;
  *'run/gui_state') echo "pid 12932 | push_frame detoured | gui planes 5 | stock";;
  *'./analog_view load '*)
    program load; set_ agent stopped
    if [ "$(get load ok)" = hang ] && run_until_killed 60; then
      nap 0.3; set_ agent running; over; echo "rc=1"    # a stopped load puts DJI's firmware back itself
    elif [ "$(get load ok)" = fail ]; then over; echo "the hook does not answer"; echo "rc=1"
    else over; echo "rc=0"; fi;;
  *'./analog_view scan '*)
    program scan
    case "$(get scan hit)" in
      hang) run_until_killed 60; over; echo "rc=1";;
      deaf) over; echo "scan: the radio measured nothing"; echo "rc=4";;
      *) { echo "# band ch freq_mhz nf_hex rms est_dbm hit"
           echo "A 1 5865 0x0a2f 1500.00 -43 0"        # the loudest, but no video there
           echo "B 1 5733 0x09ab 95.25 -67 0"
           echo "E 2 5685 0x097b 610.40 -51 1"         # a hit, weaker than R1
           if [ "$(get scan hit)" = hit ]; then echo "R 1 5658 0x0960 912.75 -47 1"; else echo "R 1 5658 0x0960 91.00 -67 0"; fi
           echo "R 2 5695 0x0985 80.10 -68 0"; } > "$S/t4/run/scan.txt"
         [ "$(get scan hit)" = nohit ] && sed -i 's/ 1$/ 0/' "$S/t4/run/scan.txt"
         over; echo "scan: 5658 MHz level 913: 930 lines, offset +0.1, video"; echo "rc=0";;
    esac;;
  *'cat '*'/run/scan.txt') cat "$S/t4/run/scan.txt";;
  *'./analog_view -f '*)
    a=$*; f=${a#*./analog_view -f }; f=${f%% *}; t=${a#* -t }; t=${t%% *}
    echo "-f $f -t $t" >> "$S/live_args"; program live
    echo "screen: DJI GUI hide requested"
    [ "$(get live short)" = long ] && run_until_killed 40
    over; echo "rc=0";;
  'shell pkill -TERM analog_view'|'shell pkill -KILL analog_view')
    if [ -f "$S/orphan" ]; then rm -f "$S/av" "$S/orphan"   # left by a lost run: no stub call holds it, so it ends here
    elif [ -f "$S/av" ]; then : > "$S/killed"; fi;;
  'shell pidof analog_view') [ -f "$S/av" ] && echo 14000;;
  *'grep -l shramko /proc/'*) [ "$(get ui stock)" = ours ] && echo /proc/12932/maps;;
  *'/analog_view ] && echo yes'*)   # "... && echo no" too since 0.4.2; 0.4.1 asked without it
    if [ -f "$S/t4/analog_view" ]; then echo yes; else case "$*" in *'echo no') echo no;; esac; fi;;
  *'./analog_view stock'*)
    if [ -f "$S/stockfail" ]; then echo "stock: it did not come back"; echo "rc=1"; else set_ agent running; echo "rc=0"; fi;;
  *'./analog_view panel'*) printf 'panel: not ours, untouched\nrc=0\n';;
  'shell rm -f '*'/run/gui_hide') ;;
  *'setprop ctl.start dji_glasses'*) set_ ui stock; set_ glasses running; set_ gpid 14513; echo "svc=running pid=14513 preload=0";;
  'shell rm -rf /data/local/tmp/shramko-v04') rm -rf "$S/t4";;
  *) printf '%s\n' "$*" >> "$S/unknown.log";;
esac
exit 0
