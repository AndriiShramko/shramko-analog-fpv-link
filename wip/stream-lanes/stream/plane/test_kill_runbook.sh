#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Lane C: runs the RUNBOOK step 5 kill-test lines on the goggles WITHOUT the display. The lines are taken verbatim
# from RUNBOOK.md and only renamed: sdr_plane_out -> laneC_sigdummy (no HAL), plane_kill.log -> laneC_kill.log,
# cat /proc/display/plane -> echo PLANE_CHECK_REACHED. Negative control: the old `pkill -9 -f` line must NOT reach
# the check. Never starts or signals sdr_plane_out or any DJI process. Deletes its files on the goggles at the end.
set -u
export MSYS_NO_PATHCONV=1
HERE="$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd))"
A="${A:-C:/dev/_tools/platform-tools/adb.exe}"
Z="${Z:-C:/Program Files/WindowsApps/PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0/python3.11.exe}"
D=/data/local/tmp/odji
fail=0
ok()  { echo "  ok   $*"; }
bad() { echo "  FAIL $*"; fail=$((fail + 1)); }
dev() { "$A" shell "$1" 2>&1 | tr -d '\r'; }

mkdir -p "$HERE/out"
"$Z" -m ziglang cc -target aarch64-linux-musl -O2 -static -o "$HERE/out/laneC_sigdummy" "$HERE/laneC_sigdummy.c" \
    || { echo "test_kill_runbook: build failed"; exit 2; }

if [ -n "$(dev 'pidof sdr_plane_out')" ]; then echo "test_kill_runbook: sdr_plane_out is running, abort"; exit 2; fi
"$A" push "$HERE/out/laneC_sigdummy" "$D/laneC_sigdummy" > /dev/null || { echo "push failed"; exit 2; }
dev "chmod 755 $D/laneC_sigdummy" > /dev/null

mapfile -t LINES < <(awk '/^## 5\./ { f = 1; next } /^## 6\./ { f = 0 } f && index($0, "$A shell ") == 1' "$HERE/RUNBOOK.md")
[ "${#LINES[@]}" -eq 4 ] || { echo "test_kill_runbook: expected 4 step-5 lines in RUNBOOK.md, got ${#LINES[@]}"; exit 2; }

rename() {
    sed -e 's#sdr_plane_out --pattern --seconds 60#laneC_sigdummy --seconds 60#g' -e 's#sdr_plane_out#laneC_sigdummy#g' \
        -e 's#plane_kill\.log#laneC_kill.log#g' -e 's#cat /proc/display/plane#echo PLANE_CHECK_REACHED#g'
}
run_line() {   # $1 = RUNBOOK line; prints the device output
    local l
    l="$(printf '%s' "$1" | rename)"
    case "$l" in *sdr_plane_out*|*/proc/display*) echo "test_kill_runbook: rename incomplete: $l" >&2; exit 2;; esac
    eval "$l" 2>&1 | tr -d '\r'
}
reap() { dev 'p=$(pidof laneC_sigdummy); [ -n "$p" ] && kill -9 $p; rm -f /data/local/tmp/odji/laneC_kill.log; true' > /dev/null; }

# negative control: the line as it was before the fix
OLD='$A shell "cd /data/local/tmp/odji && (./sdr_plane_out --pattern --seconds 60 > /data/local/tmp/odji/plane_kill.log 2>&1 &) ; sleep 5; pkill -9 -f sdr_plane_out; sleep 1; cat /proc/display/plane; ls /data/local/tmp/fb_gui_hide* 2>&1"'
reap
t0=$(date +%s%N)
out="$(run_line "$OLD")"
t1=$(date +%s%N)
left="$(dev 'pidof laneC_sigdummy')"
case "$out" in
    *PLANE_CHECK_REACHED*) bad "NEG old pkill -f line reached the check (expected it to kill its own shell)";;
    *) ok "NEG old pkill -f line: check never reached, $(( (t1 - t0) / 1000000 )) ms, output lines $(printf '%s' "$out" | grep -c .), dummy left alive [${left}]";;
esac
reap

for l in "${LINES[@]}"; do
    case "$l" in
        *"kill -9 "*)    sig=9;  name=KILL;;
        *"kill -TERM "*) sig=15; name=TERM;;
        *"kill -INT "*)  sig=2;  name=INT;;
        *"kill -HUP "*)  sig=1;  name=HUP;;
        *) bad "unknown step-5 line: $l"; continue;;
    esac
    t0=$(date +%s%N)
    out="$(run_line "$l")"
    t1=$(date +%s%N)
    ms=$(( (t1 - t0) / 1000000 ))
    case "$out" in *PLANE_CHECK_REACHED*) ok "$name: check reached ($ms ms)";; *) bad "$name: check NOT reached ($ms ms)";; esac
    case "$out" in *"alive=[]"*) ok "$name: alive=[]";; *) bad "$name: process still alive: $(printf '%s' "$out" | grep alive)";; esac
    if [ $sig -eq 9 ]; then
        case "$out" in *stopping*|*"exit 0"*) bad "$name: log shows a handler ran after SIGKILL";; *) ok "$name: log stops without handler";; esac
    else
        sl="$(printf '%s\n' "$out" | grep -m1 'stopping')"
        case "$out" in *"signal $sig: stopping"*) ok "$name: '${sl#*] }'";; *) bad "$name: no 'signal $sig: stopping'";; esac
        case "$out" in *"display_release_plane"*) ok "$name: release_plane line";; *) bad "$name: no release_plane line";; esac
        case "$out" in *"exit 0"*) ok "$name: exit 0";; *) bad "$name: no 'exit 0'";; esac
    fi
    reap
done

dev "rm -f $D/laneC_sigdummy $D/laneC_kill.log" > /dev/null
echo "  device: laneC_* files left $(dev "ls $D/laneC_* 2>/dev/null | wc -l"), laneC_sigdummy alive [$(dev 'pidof laneC_sigdummy')]"
if [ $fail -eq 0 ]; then echo "test_kill_runbook: PASS (0 failed)"; else echo "test_kill_runbook: FAIL ($fail failed)"; fi
[ $fail -eq 0 ]
