#!/usr/bin/env bash
# test_release_v0.2.sh - dry tests of release v0.2 (no goggles, no adb). SPDX-License-Identifier: AGPL-3.0-or-later
#   bash release/test_release_v0.2.sh [all|restore] [work folder]
# "restore" runs the restore-path cases, "dji" only the DJI-mode stop cases (the negative controls use these subsets
# does not take); the negative control runs that subset against the scripts without the gain code.
export MSYS_NO_PATHCONV=1
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py
SEL=${1:-all}
R=$(cd "$(dirname "$0")/v0.2" && { pwd -W 2>/dev/null || pwd; })
W=${2:-$(mktemp -d)}; mkdir -p "$W"
PASS=0; FAIL=0
ok() { if eval "$2"; then PASS=$((PASS + 1)); echo "PASS $1"; else FAIL=$((FAIL + 1)); echo "FAIL $1"; fi; }
run() { # $1 name, $2 script, rest: args; env from the caller. Sets S (summary), L (log), RC
  local n=$1 s=$2; shift 2
  rm -rf "$W/$n"; L=$W/$n.log
  ANALOG_OUT=$W/$n ANALOG_LOCK=$W/$n.lock timeout 300 bash "$R/$s" "$@" > "$L" 2>&1; RC=$?
  S=$W/$n/summary.txt; [ -f "$S" ] || S=/dev/null; }
has() { grep -qF -- "$2" "$1"; }
OUR="RX gain exit (our mode): stock restored, read-back CH0 22 CH1 22"
DJIOK="RX gain stock (DJI mode: LUT stock, our gain templates 0"

if [ "$SEL" = all ]; then
  for s in analog_common.sh analog_start.sh analog_stop.sh; do ok "bash -n $s" "bash -n '$R/$s'"; done
  ok "rx_gain.py selftest" "python -X utf8 '$R/rx_gain.py' selftest 2>&1 | grep -q '^SELFTEST PASS'"

  run start0 analog_start.sh --dry
  ok "start --dry: gain 0 set, read-back 0/0" "has '$S' 'RX gain: index 0 (r25 0) set, read-back CH0 0 CH1 0 OK'"
  ok "start --dry: gain set comes before LIVE" "[ \$(grep -n 'RX gain: index' '$S' | cut -d: -f1) -lt \$(grep -n '== LIVE' '$S' | cut -d: -f1) ]"
  ok "start --dry: LIVE says RIGHT eyepiece" "has '$S' 'RIGHT eyepiece (display VOP 0)'"
  ok "start --dry: daemon r12 with fmask=1 hlp=1 vlp=1" "grep -q 'daemon_s2_sdr_daemon_r12 --stream ant=0xc flags=336281601 freq=[0-9]* fmask=1 hlp=1 vlp=1' '$L'"
  ok "start --dry: no r11 left" "! grep -q 'daemon_s2_sdr_daemon_r11' '$L'"
  ok "start --dry: our-mode restore 22/22, DJI-mode check stock, RESTORED, rc 130" "has '$S' '$OUR' && has '$S' '$DJIOK' && has '$S' 'RESTORED:' && [ $RC = 130 ]"
  ok "start --dry: one full restore only (before the bring-up), then the DJI-mode check" "[ \$(grep -c 'rx_gain.py --T [^ ]* restore' '$L') = 1 ] && grep -q 'rx_gain.py --T [^ ]* dji' '$L'"

  run stock analog_start.sh --dry --gain stock
  ok "--gain stock: nothing written, not touched, RESTORED" "has '$S' 'nothing written' && has '$S' 'RX gain not touched' && ! grep -q 'rx_gain.py' '$L' && has '$S' 'RESTORED:'"
  run g3 analog_start.sh --dry --gain 3
  ok "--gain 3: index 3 (r25 6), read-back 6/6" "has '$S' 'RX gain: index 3 (r25 6) set, read-back CH0 6 CH1 6 OK' && has '$S' 'RESTORED:'"
  run g14 analog_start.sh --dry --gain 14
  ok "--gain 14 refused (64)" "[ $RC = 64 ] && grep -q 'needs 0..13 or stock' '$L'"
  run gx analog_start.sh --dry --gain x
  ok "--gain x refused (64)" "[ $RC = 64 ]"

  ANALOG_DRY_GAIN=mismatch run mism analog_start.sh --dry
  ok "fault read-back mismatch: REFUSED, no LIVE, rc 3" "has '$S' 'REFUSED: RX gain index 0 not proven: read-back' && ! has '$S' '== LIVE' && [ $RC = 3 ]"
  ok "fault read-back mismatch: stock restored 22/22, RESTORED" "has '$S' '$OUR' && has '$S' '$DJIOK' && has '$S' 'RESTORED:'"
  ANALOG_DRY_GAIN=werr run werr analog_start.sh --dry
  ok "fault write error: REFUSED with WRITE ERROR, no LIVE, rc 3" "has '$S' 'RESULT WRITE ERROR' && ! has '$S' '== LIVE' && [ $RC = 3 ]"
  ok "fault write error: stock restored, RESTORED" "has '$S' '$OUR' && has '$S' '$DJIOK' && has '$S' 'RESTORED:'"
  ANALOG_DRY_FRESH=1 run fresh analog_start.sh --dry
  ok "fresh goggles path (Goggles Link + SELinux) still ends RESTORED" "has '$S' 'RESTORED:' && has '$S' 'RX gain: index 0'"
  run chan analog_start.sh --dry --channel r1
  ok "--channel R1: tune + gain + RESTORED" "has '$S' 'tune R1 5658 MHz' && has '$S' 'RX gain: index 0' && has '$S' 'RESTORED:'"
  rm -rf "$W/tamper"; cp -r "$R" "$W/tamper"; echo '# x' >> "$W/tamper/rx_gain.py"
  ANALOG_OUT=$W/tamper_out ANALOG_LOCK=$W/tamper.lock bash "$W/tamper/analog_start.sh" --dry > "$W/tamper.log" 2>&1; RC=$?
  ok "tampered rx_gain.py refused (SHA256SUMS)" "[ $RC = 3 ] && grep -q 'release files differ' '$W/tamper.log'"
fi

if [ "$SEL" != dji ]; then
  ANALOG_DRY_INT=gain run ctrlc analog_start.sh --dry
  ok "Ctrl-C right after the gain set: no LIVE, rc 130" "! has '$S' '== LIVE' && [ $RC = 130 ]"
  ok "Ctrl-C right after the gain set: our-mode restore 22/22, DJI-mode check stock, RESTORED" "has '$S' '$OUR' && has '$S' '$DJIOK' && has '$S' 'RESTORED:'"
  ANALOG_DRY_GAIN=rfail run rfail analog_start.sh --dry
  ok "restore does not take: NOT STOCK + NOT FULLY RESTORED" "has '$S' 'NOT STOCK' && has '$S' 'NOT FULLY RESTORED' && ! has '$S' 'RESTORED: DJI'"
fi
# DJI digital mode (hardware 11.12 01:04): the firmware AGC moves r25 and the shadows (6/22, 6/8, 40/22 in seconds).
# The copy's dry/rxg_restore.txt is the real reply of that stop, so a script that checks 22/22 in DJI mode fails.
rm -rf "$W/djiv"; cp -r "$R" "$W/djiv"; cp "$R/dry/rxg_restore_dji_real.txt" "$W/djiv/dry/rxg_restore.txt"
ANALOG_OUT=$W/djiv_out ANALOG_LOCK=$W/djiv.lock timeout 300 bash "$W/djiv/analog_stop.sh" --dry > "$W/djiv.log" 2>&1; RC=$?
S=$W/djiv_out/summary.txt
ok "stop in DJI mode, AGC varies r25 6/22: passes (LUT stock, no template ours), RESTORED" "has '$S' '$DJIOK' && has '$S' 'firmware AGC, varies' && has '$S' 'RESTORED: DJI' && ! has '$S' 'NOT STOCK'"
ok "stop in DJI mode: no full restore (no live SPI / shadow writes)" "! grep -q 'rx_gain.py --T [^ ]* restore' '$W/djiv.log' && grep -q 'rx_gain.py --T [^ ]* dji' '$W/djiv.log'"
ANALOG_DRY_GAIN=djilut0 run djilut0 analog_stop.sh --dry
ok "stop in DJI mode, LUT still 0: NOT STOCK + NOT FULLY RESTORED" "has '$S' 'RX gain NOT STOCK (DJI mode: LUT NOT stock' && has '$S' 'NOT FULLY RESTORED' && ! has '$S' 'RESTORED: DJI'"

echo "TOTAL PASS $PASS FAIL $FAIL (work folder $W)"
[ "$FAIL" = 0 ]
