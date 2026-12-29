#!/usr/bin/env bash
# test_release_v0.3.1.sh - tests of release v0.3.1 (no goggles; adb only as a recording stub that always fails).
# SPDX-License-Identifier: AGPL-3.0-or-later
#   bash release/test_release_v0.3.1.sh [all|restore|dji|ringc|arm|v031|risk] [work folder]
# v0.3's 50 cases (adapted to daemon r13gw, flags 336281737, dec7=64), plus v0.3.1: the bars fix (TM flags, r13gw sha,
# dec7=64), the live span without the black gap (one daemon + writer run, stats pieces, --minutes, the writer failure
# stop), the accept-risk gate (refusal and acceptance, with a stub adb first on PATH), versions, SAFETY/DISCLAIMER, and
# negative controls: the same new checks run against v0.3's scripts in a copy of this folder and must fail there.
# Set Z=<python with ziglang 0.17.1> to also run source/rebuild.sh (byte-equal check).
export MSYS_NO_PATHCONV=1
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py
SEL=${1:-all}
R=$(cd "$(dirname "$0")/v0.3.1" && { pwd -W 2>/dev/null || pwd; })
R2=$(cd "$(dirname "$0")/v0.2" && { pwd -W 2>/dev/null || pwd; })
R3=$(cd "$(dirname "$0")/v0.3" && { pwd -W 2>/dev/null || pwd; })
W=${2:-$(mktemp -d)}; mkdir -p "$W"
PASS=0; FAIL=0
ok() { if eval "$2"; then PASS=$((PASS + 1)); echo "PASS $1"; else FAIL=$((FAIL + 1)); echo "FAIL $1"; fi; }
RD=$R
run() { # $1 name, $2 script, rest: args; env from the caller. Sets S (summary), L (log), RC. Always --dry-safe.
  local n=$1 s=$2; shift 2
  rm -rf "$W/$n"; L=$W/$n.log
  ANALOG_OUT=$W/$n ANALOG_LOCK=$W/$n.lock timeout 300 bash "$RD/$s" "$@" > "$L" 2>&1; RC=$?
  S=$W/$n/summary.txt; [ -f "$S" ] || S=/dev/null; }
has() { grep -qF -- "$2" "$1"; }
OUR="RX gain exit (our mode): stock restored, read-back CH0 22 CH1 22"
DJIOK="RX gain stock (DJI mode: LUT stock, our gain templates 0"
DM='daemon_s2_sdr_daemon_r13gw --stream ant=0xc'
RF='flags=336281737 freq=5658 fmask=0 hlp=1 vlp=1 dec7=64'

if [ "$SEL" = all ]; then
  for s in analog_common.sh analog_start.sh analog_stop.sh; do ok "bash -n $s" "bash -n '$R/$s'"; done
  ok "rx_gain.py selftest" "python -X utf8 '$R/rx_gain.py' selftest 2>&1 | grep -q '^SELFTEST PASS'"

  run start0 analog_start.sh --dry
  ok "start --dry: gain 0 set, read-back 0/0" "has '$S' 'RX gain: index 0 (r25 0) set, read-back CH0 0 CH1 0 OK'"
  ok "start --dry: gain set comes before LIVE" "[ \$(grep -n 'RX gain: index' '$S' | cut -d: -f1) -lt \$(grep -n '== LIVE' '$S' | cut -d: -f1) ]"
  ok "start --dry: LIVE says RIGHT eyepiece" "has '$S' 'RIGHT eyepiece (display VOP 0)'"
  ok "start --dry: daemon r13gw on ring C: flags=336281737 fmask=0 hlp=1 vlp=1 dec7=64" "grep -q '$DM flags=336281737 freq=[0-9]* fmask=0 hlp=1 vlp=1 dec7=64' '$L'"
  ok "start --dry: no r11 or r12 left" "! grep -q 'daemon_s2_sdr_daemon_r1[12]' '$L'"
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
  ok "ring C: path line (hook r13 + CLI b13, daemon r13gw flags 336281737, fmask=0 dec7=64, writer --fsync)" "has '$S' 'path: ring C (hook r13 3e8b6c1b + CLI b13 79c23d38) | daemon r13gw flags=336281737 fmask=0 hlp=1 vlp=1 dec7=64 ant=0xc | writer --fsync'"
  ok "ring C: every start bring-up = mute-lock, hook r13, CLI b13" "grep -q 'bring-up 1 (b1, mute-lock, s2_ap_hook_g3_r13.bin, CLI s2_usb3_ctl_b13)' '$L' && ! grep -q 'mute-lock, s2_ap_hook_g3_r9' '$L'"
  ok "ring C: CLI b13 sha-gated on the goggles and pushed after each r13 bring-up" "grep -q 'sha256sum /data/local/tmp/odji/s2_usb3_ctl_b13 (need 79c23d38f90594e5' '$L' && grep -q 'adb push [^ ]*/bin/s2_usb3_ctl_b13 /data/local/tmp/odji/s2_usb3_ctl_b13' '$L'"
  ok "ring C: tune + live = $RF; never fmask=1 or the old flags" "[ \$(grep -c '$DM $RF' '$L') = 2 ] && ! grep -q 'fmask=1' '$L' && ! grep -q 'flags=336281601\|flags=336281729' '$L'"
  ok "ring C: arm check and fast 57000 through CLI b13 while hook r13 is in" "grep -q './s2_usb3_ctl_b13 phstream 0 0x0c 0x140b4000' '$L' && grep -q './s2_usb3_ctl_b13 fast 57000' '$L' && ! grep -q './s2_usb3_ctl_b9 phstream' '$L'"
  ok "ring C: gain set + our-mode restore through CLI b13, DJI-mode check through b9 after the r9 bring-up" "grep -q 'rx_gain.py --T [^ ]* set 0 --C ./s2_usb3_ctl_b13' '$L' && grep -q 'rx_gain.py --T [^ ]* restore --C ./s2_usb3_ctl_b13' '$L' && grep -q 'rx_gain.py --T [^ ]* dji --C ./s2_usb3_ctl_b9' '$L'"
  ok "ring C: the exit restore = plain bring-up hook r9 + CLI b9, restore and fast 0 through b9" "grep -q 'bring-up [0-9] (exit, plain, s2_ap_hook_g3_r9.bin, CLI s2_usb3_ctl_b9)' '$L' && grep -q './s2_usb3_ctl_b9 restore' '$L' && grep -q './s2_usb3_ctl_b9 fast 0' '$L' && has '$S' 'RESTORED:'"
  ok "writer --fsync: '--shm --fsync --ruler', the fsync line in the summary, no --front" "grep -q 'sdr_plane_out --shm --fsync --ruler --seconds' '$L' && has '$S' 'writer fsync[final]: fields 893, pushed at row >= 109: 891' && has '$S' 'mode shm+fsync' && ! grep -q -- '--front' '$L'"
  ok "writer --fsync: the release binary is the 4fb156e build (gate 366476f0)" "grep -q 'plane4/sdr_plane_out (need 366476f0805ee5f5' '$L' && ! grep -q '850f3490' '$L'"
  ok "ring C live: foreign max 0.0 %, rows and coverage in the summary, no foreign alarm" "has '$S' 'foreign max 0.0 %' && has '$S' 'rows mean' && ! has '$S' '!!! ring C reads foreign' && has '$S' 'ring c, writer fsync'"

  run old analog_start.sh --dry --channel R1 --ring old
  ok "--ring old: flags 336281601 fmask=1 on tune + live, no dec7, hook r9 + CLI b9 only, RESTORED" "[ \$(grep -c 'daemon_s2_sdr_daemon_r13gw --stream ant=0xc flags=336281601 freq=5658 fmask=1 hlp=1 vlp=1 --seconds' '$L') = 2 ] && ! grep -q 'dec7' '$L' && ! grep -q 'r13.bin\|_b13\|33628172\|33628173\|fmask=0' '$L' && has '$S' 'path: ring old (hook r9 de231250' && has '$S' 'RESTORED:'"
  run front analog_start.sh --dry --channel R1 --writer front
  ok "--writer front: '--shm --front --ruler' on ring C, no fsync line, RESTORED" "grep -q 'sdr_plane_out --shm --front --ruler' '$L' && ! grep -q -- '--fsync' '$L' && ! has '$S' 'fsync[' && grep -q 'flags=336281737' '$L' && has '$S' 'RESTORED:'"
  run v02 analog_start.sh --dry --channel R1 --ring old --writer front
  rm -rf "$W/rel02"; ANALOG_OUT=$W/rel02 ANALOG_LOCK=$W/rel02.lock timeout 300 bash "$R2/analog_start.sh" --dry --channel R1 > "$W/rel02.log" 2>&1
  # the same commands as v0.2 up to the daemon's name (r12 -> r13gw, the same code with GAPW off) and the run length
  cmds() { grep -oE 'daemon_s2_sdr_daemon_r[0-9a-z]+ --(stream|scan).*|sdr_plane_out --shm.*|s2_usb3_ctl_b[0-9]+ (phstream|fast|restore|r32).*|rx_gain.py --T [^ ]* [a-z]+( [0-9]+)?|\((b|exit)[0-9]*, [a-z-]+, s2_ap_hook_g3_[a-z0-9]+.bin' "$1" | sed -E 's/daemon_s2_sdr_daemon_r[0-9a-z]+/daemon/; s/--seconds [0-9]+/--seconds N/; s/timeout [0-9]+/timeout N/' | sort -u; }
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

if [ "$SEL" != dji ] && [ "$SEL" != ringc ] && [ "$SEL" != arm ] && [ "$SEL" != v031 ] && [ "$SEL" != risk ]; then
  ANALOG_DRY_INT=gain run ctrlc analog_start.sh --dry
  ok "Ctrl-C right after the gain set: no LIVE, rc 130" "! has '$S' '== LIVE' && [ $RC = 130 ]"
  ok "Ctrl-C right after the gain set: our-mode restore 22/22, DJI-mode check stock, RESTORED" "has '$S' '$OUR' && has '$S' '$DJIOK' && has '$S' 'RESTORED:'"
  ANALOG_DRY_GAIN=rfail run rfail analog_start.sh --dry
  ok "restore does not take: NOT STOCK + NOT FULLY RESTORED" "has '$S' 'NOT STOCK' && has '$S' 'NOT FULLY RESTORED' && ! has '$S' 'RESTORED: DJI'"
fi
if [ "$SEL" != ringc ] && [ "$SEL" != arm ] && [ "$SEL" != v031 ] && [ "$SEL" != risk ]; then
  rm -rf "$W/djiv"; cp -r "$R" "$W/djiv"; cp "$R/dry/rxg_restore_dji_real.txt" "$W/djiv/dry/rxg_restore.txt"
  ANALOG_OUT=$W/djiv_out ANALOG_LOCK=$W/djiv.lock timeout 300 bash "$W/djiv/analog_stop.sh" --dry > "$W/djiv.log" 2>&1; RC=$?
  S=$W/djiv_out/summary.txt
  ok "stop in DJI mode, AGC varies r25 6/22: passes (LUT stock, no template ours), RESTORED" "has '$S' '$DJIOK' && has '$S' 'firmware AGC, varies' && has '$S' 'RESTORED: DJI' && ! has '$S' 'NOT STOCK'"
  ok "stop in DJI mode: no full restore (no live SPI / shadow writes)" "! grep -q 'rx_gain.py --T [^ ]* restore' '$W/djiv.log' && grep -q 'rx_gain.py --T [^ ]* dji' '$W/djiv.log'"
  ANALOG_DRY_GAIN=djilut0 run djilut0 analog_stop.sh --dry
  ok "stop in DJI mode, LUT still 0: NOT STOCK + NOT FULLY RESTORED" "has '$S' 'RX gain NOT STOCK (DJI mode: LUT NOT stock' && has '$S' 'NOT FULLY RESTORED' && ! has '$S' 'RESTORED: DJI'"
fi

# ---- v0.3.1 ----------------------------------------------------------------------------------------------------
# Each new check is a function of the folder under test ($RD) so the negative control can run it on v0.3's scripts.
c_tm() { run tm analog_start.sh --dry --channel R1; [ "$(grep -c "$DM $RF" "$L")" = 2 ] && has "$S" 'daemon r13gw flags=336281737'; }
c_r13gw() { run gate analog_start.sh --dry --channel R1; grep -q 'daemon_s2_sdr_daemon_r13gw (need e68c43044c316880' "$L" && grep -q '^e68c43044c3168804d03541ba746a6db59dd9430075edafbccc80b808833dc99 \*bin/daemon_s2_sdr_daemon_r13gw$' "$RD/SHA256SUMS.txt"; }
c_dec7() { grep -q '^DOPT="fmask=$FM hlp=1 vlp=1$D7"' "$RD/analog_common.sh" && grep -q 'D7=" dec7=64"' "$RD/analog_common.sh"; }
c_span() { # default: ONE daemon + ONE writer for the live span of 1800 s (no restart every 120 s)
  run span analog_start.sh --dry --channel R1
  [ "$(grep -c "$DM $RF --seconds" "$L")" = 2 ] && [ "$(grep -c "timeout 1820 ./daemon_s2_sdr_daemon_r13gw --stream .* --seconds 1802;" "$L")" = 1 ] &&
    [ "$(grep -c 'sdr_plane_out --shm --fsync --ruler --seconds 1800;' "$L")" = 1 ] && has "$S" 'live span 1: one daemon + writer run of 1800 s, no restart inside it'; }
c_pieces() { # --chunk 10: the stats pieces are cut from the daemon's live seconds while the one run goes on (18 s canned)
  run pieces analog_start.sh --dry --channel R1 --chunk 10
  grep -q '^  piece 1: 10 live s, .*daemon running$' "$S" && grep -q '^  piece 2: 8 live s, .*daemon rc=0$' "$S" &&
    [ "$(grep -c 'writer fsync\[final\]' "$S")" = 2 ] && [ "$(grep -c -- '--stream ant=0xc flags=336281737 .* --seconds 1802' "$L")" = 1 ] && has "$S" 'RESTORED:' && [ "$RC" = 130 ]; }
c_minutes() { run minutes analog_start.sh --dry --channel R1 --minutes 3
  grep -q 'timeout 200 ./daemon_s2_sdr_daemon_r13gw --stream .* --seconds 182;' "$L" && grep -q 'sdr_plane_out --shm --fsync --ruler --seconds 180;' "$L" && has "$S" 'RESTORED:'; }
c_wfail() { ANALOG_DRY_WRITER=fail run wfail analog_start.sh --dry --channel R1
  has "$S" '!!! writer rc=3: NO PICTURE (hal: display open failed' && [ "$RC" = 1 ] && has "$S" 'RESTORED:' && ! has "$S" 'piece 2'; }
c_spanx() { ANALOG_SPAN_S=30 run spanx analog_start.sh --dry; [ "$RC" = 64 ] && grep -q 'ANALOG_SPAN_S: 60 to 3600 s' "$L"; }

# the risk gate: a stub named adb first on PATH and in ANALOG_ADB; it records the call and fails, so nothing can pass it
STUB=$W/stub; rm -rf "$STUB"; mkdir -p "$STUB"
printf '#!/bin/sh\necho "adb $*" >> "%s/calls.txt"\nexit 1\n' "$STUB" > "$STUB/adb"; chmod +x "$STUB/adb"
live() { # $1 name, rest: args. A start WITHOUT --dry against the stub; Goggles Link path does not exist.
  local n=$1; shift; rm -rf "$W/$n" "$W/$n.lock" "$STUB/calls.txt"; L=$W/$n.log
  env -u ANALOG_DRY -u ANALOG_ACCEPT_RISK PATH="$STUB:$PATH" ANALOG_ADB="$STUB/adb" ANALOG_GGL_SETUP="$W/no-such-folder/ShramkoGogglesLink-Setup-1.6.6.exe" \
    ANALOG_OUT="$W/$n" ANALOG_LOCK="$W/$n.lock" ${ACC_ENV:+ANALOG_ACCEPT_RISK=$ACC_ENV} timeout 120 bash "$RD/analog_start.sh" "$@" > "$L" 2>&1; RC=$?; }
c_refuse() { # no --accept-risk: the notice, rc 2, nothing done (no adb call, no output folder, no lock)
  ACC_ENV="" live refuse --channel R1
  [ "$RC" = 2 ] && [ ! -e "$STUB/calls.txt" ] && [ ! -e "$W/refuse" ] && [ ! -e "$W/refuse.lock" ] &&
    [ "$(head -1 "$L")" = 'RISK NOTICE - read SAFETY.md and DISCLAIMER.md (in this folder)' ] && [ "$(grep -c . "$L")" = 8 ] &&
    has "$L" 'If you accept this, start with:   bash analog_start.sh --accept-risk' && ! grep -q 'REFUSED\|Shramko Analog FPV Link v' "$L"; }
if [ "$SEL" = all ] || [ "$SEL" = v031 ] || [ "$SEL" = risk ]; then
  RD=$R
  if [ "$SEL" != risk ]; then
    ok "TM: tune + live use daemon flags 336281737 (TM) with dec7=64 on ring C" c_tm
    ok "r13gw: gated on the goggles by e68c43044c316880, SHA256SUMS line e68c4304...dc99" c_r13gw
    ok "dec7=64 only on ring C (the old ring keeps v0.2's options)" c_dec7
    ok "no black gap: one daemon (--seconds 1802) + one writer (--seconds 1800) for the live span" c_span
    ok "per-piece stats every --chunk live seconds from the one run (10 s + 8 s), RESTORED, rc 130" c_pieces
    ok "--minutes 3: the span is 180 s (daemon 182, writer 180), RESTORED" c_minutes
    ok "writer failure stop: NO PICTURE at once, rc 1, RESTORED" c_wfail
    ok "ANALOG_SPAN_S=30 refused (64)" c_spanx
    ok "versions: v0.3.1-alpha in the scripts and the zip builder, no v0.3.0-alpha in the scripts" "grep -q '^VERSION=v0.3.1-alpha$' '$R/analog_common.sh' && grep -q 'Link v0.3.1-alpha' '$R/analog_start.sh' && grep -q 'Link v0.3.1-alpha' '$R/analog_stop.sh' && ! grep -l 'v0.3.0-alpha' '$R'/*.sh && grep -q 'NAME = \"analog-v0.3.1-alpha\"' '$(dirname "$0")/build_zip_v0.3.1.py'"
    ok "SAFETY.md and DISCLAIMER.md ship with SHA256SUMS lines, README links both" "grep -q ' \*SAFETY.md$' '$R/SHA256SUMS.txt' && grep -q ' \*DISCLAIMER.md$' '$R/SHA256SUMS.txt' && grep -q '(SAFETY.md)' '$R/README.md' && grep -q '(DISCLAIMER.md)' '$R/README.md' && grep -q '(DISCLAIMER.md)' '$R/SAFETY.md'"
    ok "daemon source r13gw + licences: source/daemon_r13gw, NOTICE row, no r12 binary or source" "[ -f '$R/source/daemon_r13gw/stream/cvbs_stream.c' ] && grep -q 'CVS_R7_GAPW' '$R/source/daemon_r13gw/stream/cvbs_stream_impl.h' && grep -q 'bin/daemon_s2_sdr_daemon_r13gw. | AGPL' '$R/NOTICE.md' && [ ! -e '$R/bin/daemon_s2_sdr_daemon_r12' ] && [ ! -e '$R/source/daemon_r12' ] && [ -f '$R/LICENSES/AGPL-3.0.txt' ] && [ -f '$R/LICENSES/OpenDJI-MIT.txt' ]"
  fi
  ok "accept-risk: a live start without it prints the notice, exits 2, no adb call, no folder, no lock" c_refuse
  ok "accept-risk: ANALOG_ACCEPT_RISK=yes (not 1) is refused the same way" "ACC_ENV=yes live refuse2 --channel R1; [ \$RC = 2 ] && [ ! -e '$STUB/calls.txt' ] && has \"\$L\" 'RISK NOTICE'"
  ok "accept-risk: --dry and --help need no acceptance" "ACC_ENV='' live help --help; [ \$RC = 0 ] && has \"\$L\" 'accept-risk' && [ ! -e '$STUB/calls.txt' ] && ! has \"\$L\" 'RISK NOTICE' && run dryok analog_start.sh --dry --channel R1 && has \"\$S\" 'RESTORED:'"
  ok "accept-risk: --accept-risk passes the gate and stops at the stub (adb get-state only, no Goggles Link, rc 3)" "ACC_ENV='' live acc1 --accept-risk --channel R1; [ \$RC = 3 ] && ! has \"\$L\" 'RISK NOTICE' && has \"\$L\" 'REFUSED: Shramko Goggles Link 1.6.6 not found' && [ -s '$STUB/calls.txt' ] && ! grep -qv '^adb get-state$' '$STUB/calls.txt' && ! has \"\$L\" 'restoring'"
  ok "accept-risk: ANALOG_ACCEPT_RISK=1 does the same" "ACC_ENV=1 live acc2 --channel R1; [ \$RC = 3 ] && has \"\$L\" 'REFUSED: Shramko Goggles Link 1.6.6 not found' && ! grep -qv '^adb get-state$' '$STUB/calls.txt'"
  ok "analog_stop.sh never asks for acceptance" "! grep -qi 'accept' '$R/analog_stop.sh' && run stopok analog_stop.sh --dry && has \"\$S\" 'RESTORED:'"
  RD=$R

  # negative controls: v0.3's analog_start.sh + analog_common.sh in a copy of this folder; every new check must FAIL
  rm -rf "$W/neg"; cp -r "$R" "$W/neg"; cp "$R3/analog_start.sh" "$R3/analog_common.sh" "$W/neg/"
  RD=$W/neg
  if [ "$SEL" != risk ]; then
    for c in c_tm c_r13gw c_dec7 c_span c_pieces c_minutes c_wfail c_spanx; do ok "NEG $c fails on v0.3's scripts" "! $c"; done
  fi
  ok "NEG c_refuse fails on v0.3's scripts (no gate there: the start goes on to adb, here the stub)" "! c_refuse && [ -s '$STUB/calls.txt' ]"
  RD=$R
fi

# the fresh-boot path (11.12.2026): SELinux enforcing, so pidof of DJI's processes is empty while init says running
c_enf() { ANALOG_DRY_ENFORCING=1 ANALOG_SVC_WAIT_S=0 run enf analog_start.sh --dry --channel R1
  has "$S" 'SELinux: permissive after' && has "$S" '== LIVE' && has "$S" 'RESTORED:' && has "$S" 'goggles: dji_glasses 977' && ! has "$S" 'REFUSED'; }
c_svcdown() { ANALOG_DRY_ENFORCING=1 ANALOG_DRY_SVCSTATE=stopped ANALOG_SVC_WAIT_S=0 run svcdown analog_start.sh --dry
  [ "$RC" = 3 ] && has "$S" 'REFUSED: dji_glasses not running' && ! has "$S" 'SELinux' && ! has "$S" '== LIVE' && ! grep -q 'devmem' "$L"; }
if [ "$SEL" = all ] || [ "$SEL" = v031 ]; then
  RD=$R
  ok "fresh boot (enforcing, pidof empty, init.svc running): SELinux step, LIVE, RESTORED, PID read after it" c_enf
  ok "init.svc.dji_glasses not running: REFUSED rc 3, no SELinux step, nothing written" c_svcdown
  ok "fresh boot: analog_stop.sh finds nothing to restore, rc 0" "ANALOG_DRY_ENFORCING=1 ANALOG_SVC_WAIT_S=0 run enfstop analog_stop.sh --dry && has \"\$S\" 'SELinux is enforcing: none of our programs can be running'"
  rm -rf "$W/neg2"; cp -r "$R" "$W/neg2"; python -X utf8 - "$(cygpath -m "$W/neg2/analog_common.sh" 2> /dev/null || echo "$W/neg2/analog_common.sh")" << 'PY'
import sys
p = sys.argv[1]; t = open(p, 'rb').read()
old = b'[ "$(A shell getprop init.svc.dji_glasses 2> /dev/null | tr -d \'\\r\')" = running ]'
new = b'[ -n "$(A shell pidof dji_glasses 2> /dev/null | tr -d \'\\r\')" ]'
assert t.count(old) == 1, t.count(old)
open(p, 'wb').write(t.replace(old, new))
PY
  RD=$W/neg2
  ok "NEG c_enf fails with the old pidof wait (v0.2 and v0.3's bug)" "! c_enf && has \"\$S\" 'REFUSED: dji_glasses not running'"
  RD=$R
fi

if [ -n "${Z:-}" ] && { [ "$SEL" = all ] || [ "$SEL" = v031 ]; }; then
  Z="$Z" bash "$R/source/rebuild.sh" "$W/rebuild" > "$W/rebuild.log" 2>&1
  ok "source/rebuild.sh: hooks, CLIs, daemon r13gw, writer EQUAL ($(grep -c '^EQUAL' "$W/rebuild.log") EQUAL)" "grep -q '^EQUAL  bin/daemon_s2_sdr_daemon_r13gw$' '$W/rebuild.log' && ! grep -q '^DIFF' '$W/rebuild.log'"
fi

echo "TOTAL PASS $PASS FAIL $FAIL (work folder $W)"
[ "$FAIL" = 0 ]
