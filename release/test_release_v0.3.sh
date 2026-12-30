#!/usr/bin/env bash
# test_release_v0.3.sh - dry tests of release v0.3 (no goggles, no adb). SPDX-License-Identifier: AGPL-3.0-or-later
#   bash release/test_release_v0.3.sh [all|restore|dji|ringc|arm] [work folder]
# "restore" runs the restore-path cases of v0.2, "dji" only the DJI-mode stop cases, "ringc" only the v0.3 cases
# (ring C + hook r13 + fmask=0, writer --fsync, --ring old / --writer front, the ring-C guards), "arm" only the
# arm-lottery cases (up to 6 bring-ups); the negative
# controls run a subset against the scripts without the change.
export MSYS_NO_PATHCONV=1
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py
SEL=${1:-all}
R=$(cd "$(dirname "$0")/v0.3" && { pwd -W 2>/dev/null || pwd; })
R2=$(cd "$(dirname "$0")/v0.2" && { pwd -W 2>/dev/null || pwd; })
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
DM='daemon_s2_sdr_daemon_r12 --stream ant=0xc'

if [ "$SEL" = all ]; then
  for s in analog_common.sh analog_start.sh analog_stop.sh; do ok "bash -n $s" "bash -n '$R/$s'"; done
  ok "rx_gain.py selftest" "python -X utf8 '$R/rx_gain.py' selftest 2>&1 | grep -q '^SELFTEST PASS'"

  run start0 analog_start.sh --dry
  ok "start --dry: gain 0 set, read-back 0/0" "has '$S' 'RX gain: index 0 (r25 0) set, read-back CH0 0 CH1 0 OK'"
  ok "start --dry: gain set comes before LIVE" "[ \$(grep -n 'RX gain: index' '$S' | cut -d: -f1) -lt \$(grep -n '== LIVE' '$S' | cut -d: -f1) ]"
  ok "start --dry: LIVE says RIGHT eyepiece" "has '$S' 'RIGHT eyepiece (display VOP 0)'"
  ok "start --dry: daemon r12 on ring C: flags=336281729 fmask=0 hlp=1 vlp=1" "grep -q '$DM flags=336281729 freq=[0-9]* fmask=0 hlp=1 vlp=1' '$L'"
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

if [ "$SEL" = all ] || [ "$SEL" = ringc ]; then   # v0.3: ring C + whole-field writer, and the v0.2 path as options
  run rc analog_start.sh --dry --channel R1
  ok "ring C: path line (hook r13 + CLI b13, flags 336281729, fmask=0, writer --fsync)" "has '$S' 'path: ring C (hook r13 3e8b6c1b + CLI b13 79c23d38) | daemon r12 flags=336281729 fmask=0 hlp=1 vlp=1 ant=0xc | writer --fsync'"
  ok "ring C: every start bring-up = mute-lock, hook r13, CLI b13" "grep -q 'bring-up 1 (b1, mute-lock, s2_ap_hook_g3_r13.bin, CLI s2_usb3_ctl_b13)' '$L' && ! grep -q 'mute-lock, s2_ap_hook_g3_r9' '$L'"
  ok "ring C: CLI b13 sha-gated on the goggles and pushed after each r13 bring-up" "grep -q 'sha256sum /data/local/tmp/odji/s2_usb3_ctl_b13 (need 79c23d38f90594e5' '$L' && grep -q 'adb push [^ ]*/bin/s2_usb3_ctl_b13 /data/local/tmp/odji/s2_usb3_ctl_b13' '$L'"
  ok "ring C: tune + live = flags=336281729 fmask=0; never fmask=1 or the old flags" "[ \$(grep -c '$DM flags=336281729 freq=5658 fmask=0 hlp=1 vlp=1' '$L') = 2 ] && ! grep -q 'fmask=1' '$L' && ! grep -q 'flags=336281601' '$L'"
  ok "ring C: arm check and fast 57000 through CLI b13 while hook r13 is in" "grep -q './s2_usb3_ctl_b13 phstream 0 0x0c 0x140b4000' '$L' && grep -q './s2_usb3_ctl_b13 fast 57000' '$L' && ! grep -q './s2_usb3_ctl_b9 phstream' '$L'"
  ok "ring C: gain set + our-mode restore through CLI b13, DJI-mode check through b9 after the r9 bring-up" "grep -q 'rx_gain.py --T [^ ]* set 0 --C ./s2_usb3_ctl_b13' '$L' && grep -q 'rx_gain.py --T [^ ]* restore --C ./s2_usb3_ctl_b13' '$L' && grep -q 'rx_gain.py --T [^ ]* dji --C ./s2_usb3_ctl_b9' '$L'"
  ok "ring C: the exit restore = plain bring-up hook r9 + CLI b9, restore and fast 0 through b9" "grep -q 'bring-up [0-9] (exit, plain, s2_ap_hook_g3_r9.bin, CLI s2_usb3_ctl_b9)' '$L' && grep -q './s2_usb3_ctl_b9 restore' '$L' && grep -q './s2_usb3_ctl_b9 fast 0' '$L' && has '$S' 'RESTORED:'"
  ok "writer --fsync: '--shm --fsync --ruler', the fsync line in the summary, no --front" "grep -q 'sdr_plane_out --shm --fsync --ruler --seconds' '$L' && has '$S' 'writer fsync[final]: fields 893, pushed at row >= 109: 891' && has '$S' 'mode shm+fsync' && ! grep -q -- '--front' '$L'"
  ok "writer --fsync: the release binary is the 4fb156e build (gate 366476f0)" "grep -q 'plane4/sdr_plane_out (need 366476f0805ee5f5' '$L' && ! grep -q '850f3490' '$L'"
  ok "ring C live: foreign max 0.0 %, rows and coverage in the summary, no foreign alarm" "has '$S' 'foreign max 0.0 %' && has '$S' 'rows mean' && ! has '$S' '!!! ring C reads foreign' && has '$S' 'ring c, writer fsync'"

  run old analog_start.sh --dry --channel R1 --ring old
  ok "--ring old: flags 336281601 fmask=1 on tune + live, hook r9 + CLI b9 only, RESTORED" "[ \$(grep -c '$DM flags=336281601 freq=5658 fmask=1 hlp=1 vlp=1' '$L') = 2 ] && ! grep -q 'r13\|_b13\|336281729\|fmask=0' '$L' && has '$S' 'path: ring old (hook r9 de231250' && has '$S' 'RESTORED:'"
  run front analog_start.sh --dry --channel R1 --writer front
  ok "--writer front: '--shm --front --ruler' on ring C, no fsync line, RESTORED" "grep -q 'sdr_plane_out --shm --front --ruler' '$L' && ! grep -q -- '--fsync' '$L' && ! has '$S' 'fsync[' && grep -q 'flags=336281729' '$L' && has '$S' 'RESTORED:'"
  run v02 analog_start.sh --dry --channel R1 --ring old --writer front
  rm -rf "$W/rel02"; ANALOG_OUT=$W/rel02 ANALOG_LOCK=$W/rel02.lock timeout 300 bash "$R2/analog_start.sh" --dry --channel R1 > "$W/rel02.log" 2>&1
  cmds() { grep -oE 'daemon_s2_sdr_daemon_r12 --(stream|scan).*|sdr_plane_out --shm.*|s2_usb3_ctl_b[0-9]+ (phstream|fast|restore|r32).*|rx_gain.py --T [^ ]* [a-z]+( [0-9]+)?|\((b|exit)[0-9]*, [a-z-]+, s2_ap_hook_g3_[a-z0-9]+.bin' "$1" | sort -u; }
  ok "--ring old --writer front = v0.2's commands (daemon, writer, CLI, gain, bring-up hooks)" "[ -n \"\$(cmds '$W/rel02.log')\" ] && [ \"\$(cmds '$L')\" = \"\$(cmds '$W/rel02.log')\" ]"
  run rx analog_start.sh --dry --ring x
  ok "--ring x refused (64)" "[ $RC = 64 ] && grep -q -- '--ring needs c or old' '$L'"
  run wx analog_start.sh --dry --writer x
  ok "--writer x refused (64)" "[ $RC = 64 ] && grep -q -- '--writer needs fsync or front' '$L'"

  ANALOG_DRY_RINGC=oldhook run oldhook analog_start.sh --dry --channel R1
  ok "ring C guard: bring-up log without the r13 hook size -> REFUSED, no LIVE, rc 3, RESTORED" "has '$S' \"REFUSED: ring C: the bring-up log has no 's2_ap_hook_g3.bin: 24380 B' line\" && ! has '$S' '== LIVE' && [ $RC = 3 ] && has '$S' 'RESTORED:'"
  ANALOG_DRY_RINGC=foreign run foreign analog_start.sh --dry --channel R1
  ok "ring C guard: foreign records in the live stream -> one loud line, RESTORED" "[ \$(grep -c '!!! ring C reads foreign records (foreign=3[0-9.]*)' '$S') = 1 ] && has '$S' 'foreign max 32.2 %' && has '$S' 'RESTORED:'"
  ok "SHA256SUMS gates 13 files (hooks r13 r9 r8b, CLIs b13 b9, daemon, writer, ...)" "[ \$(grep -cE '[ *](bin|bringup|fw)/|[ *]rx_gain\.py$' '$R/SHA256SUMS.txt') = 13 ]"
  rm -rf "$W/tamp13"; cp -r "$R" "$W/tamp13"; printf 'x' >> "$W/tamp13/bringup/hooks/s2_ap_hook_g3_r13.bin"
  ANALOG_OUT=$W/tamp13_out ANALOG_LOCK=$W/tamp13.lock bash "$W/tamp13/analog_start.sh" --dry > "$W/tamp13.log" 2>&1; RC=$?
  ok "tampered hook r13 refused (SHA256SUMS)" "[ $RC = 3 ] && grep -q 'release files differ' '$W/tamp13.log' && grep -q 's2_ap_hook_g3_r13.bin: FAILED' '$W/tamp13.log'"
  run stop0 analog_stop.sh --dry
  ok "analog_stop.sh (new session, ring C default): plain bring-up hook r9 + CLI b9, RESTORED" "grep -q 'bring-up 1 (stop, plain, s2_ap_hook_g3_r9.bin, CLI s2_usb3_ctl_b9)' '$L' && ! grep -q 's2_usb3_ctl_b13' '$L' && has '$S' 'RESTORED:'"
fi

if [ "$SEL" = all ] || [ "$SEL" = arm ]; then   # the arm lottery: up to 6 bring-ups (v0.3 hw1 11.12: BAD, BAD, GOOD)
  ANALOG_DRY_ARMBAD=5 run arm5 analog_start.sh --dry --channel R1
  ok "arm lottery: 5 BAD (one line each, with the time) then GOOD on bring-up 6 -> LIVE, RESTORED" "[ \$(grep -c '^arm BAD on bring-up [1-5] of max 6 ([0-9]* s so far).*one more bring-up' '$S') = 5 ] && has '$S' 'arm GOOD after 6 bring-up(s) in' && has '$S' '== LIVE' && has '$S' 'RESTORED:'"
  ANALOG_DRY_ARMBAD=6 run arm6 analog_start.sh --dry --channel R1
  ok "arm lottery: 6 BAD -> STOP 'stop and start again', no 7th try, no LIVE, rc 1, restore RESTORED" "[ \$(grep -c '^arm BAD on bring-up [1-6] of max 6' '$S') = 6 ] && ! grep -q '^arm BAD on bring-up 6 of max 6.*one more' '$S' && has '$S' 'STOP: arm BAD after all 6 bring-ups' && has '$S' 'Stop and start again' && ! grep -q 'bring-up 7 (b7' '$L' && grep -q 'bring-up 7 (exit, plain' '$L' && ! has '$S' '== LIVE' && [ $RC = 1 ] && has '$S' 'RESTORED:'"
fi

if [ "$SEL" != dji ] && [ "$SEL" != ringc ] && [ "$SEL" != arm ]; then
  ANALOG_DRY_INT=gain run ctrlc analog_start.sh --dry
  ok "Ctrl-C right after the gain set: no LIVE, rc 130" "! has '$S' '== LIVE' && [ $RC = 130 ]"
  ok "Ctrl-C right after the gain set: our-mode restore 22/22, DJI-mode check stock, RESTORED" "has '$S' '$OUR' && has '$S' '$DJIOK' && has '$S' 'RESTORED:'"
  ANALOG_DRY_GAIN=rfail run rfail analog_start.sh --dry
  ok "restore does not take: NOT STOCK + NOT FULLY RESTORED" "has '$S' 'NOT STOCK' && has '$S' 'NOT FULLY RESTORED' && ! has '$S' 'RESTORED: DJI'"
fi
if [ "$SEL" != ringc ] && [ "$SEL" != arm ]; then
  # DJI digital mode (hardware 11.12 01:04): the firmware AGC moves r25 and the shadows (6/22, 6/8, 40/22 in seconds).
  # The copy's dry/rxg_restore.txt is the real reply of that stop, so a script that checks 22/22 in DJI mode fails.
  rm -rf "$W/djiv"; cp -r "$R" "$W/djiv"; cp "$R/dry/rxg_restore_dji_real.txt" "$W/djiv/dry/rxg_restore.txt"
  ANALOG_OUT=$W/djiv_out ANALOG_LOCK=$W/djiv.lock timeout 300 bash "$W/djiv/analog_stop.sh" --dry > "$W/djiv.log" 2>&1; RC=$?
  S=$W/djiv_out/summary.txt
  ok "stop in DJI mode, AGC varies r25 6/22: passes (LUT stock, no template ours), RESTORED" "has '$S' '$DJIOK' && has '$S' 'firmware AGC, varies' && has '$S' 'RESTORED: DJI' && ! has '$S' 'NOT STOCK'"
  ok "stop in DJI mode: no full restore (no live SPI / shadow writes)" "! grep -q 'rx_gain.py --T [^ ]* restore' '$W/djiv.log' && grep -q 'rx_gain.py --T [^ ]* dji' '$W/djiv.log'"
  ANALOG_DRY_GAIN=djilut0 run djilut0 analog_stop.sh --dry
  ok "stop in DJI mode, LUT still 0: NOT STOCK + NOT FULLY RESTORED" "has '$S' 'RX gain NOT STOCK (DJI mode: LUT NOT stock' && has '$S' 'NOT FULLY RESTORED' && ! has '$S' 'RESTORED: DJI'"
fi

echo "TOTAL PASS $PASS FAIL $FAIL (work folder $W)"
[ "$FAIL" = 0 ]
