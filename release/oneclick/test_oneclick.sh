#!/usr/bin/env bash
# test_oneclick.sh - tests of the one-click package that need NO goggles (nothing here calls a real adb).
# SPDX-License-Identifier: AGPL-3.0-or-later
#   bash release/oneclick/test_oneclick.sh            (Git Bash on Windows, or any bash with python3)
# Env: TEST_PYTHON (python for the build and the report collector), TEST_PUBLISHED_ZIP (optional: the published
# analog-v0.3.1-alpha.zip; _app must equal it byte for byte).
set -u
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
if [ -n "${TEST_PYTHON:-}" ]; then
  PY=$TEST_PYTHON
else
  PY=python
  for _p in python python3; do
    if command -v "$_p" > /dev/null 2>&1 && "$_p" -c 'import sys' > /dev/null 2>&1; then PY=$_p; break; fi
  done
fi
sha256_file() {
  if command -v sha256sum > /dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}
W=$(mktemp -d 2> /dev/null || echo "${TMPDIR:-/tmp}/oneclick-test-$$"); mkdir -p "$W"
winp() { if command -v cygpath > /dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi; }
PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { local d=$1; shift; if "$@" > /dev/null 2>&1; then ok "$d"; else bad "$d"; fi; }
has() { grep -aq -- "$1" "$2" 2> /dev/null; }

echo "== build"
DIST="$W/dist"
"$PY" -X utf8 -I "$(winp "$HERE/build_oneclick_zip.py")" "$(winp "$DIST")" > "$W/build.txt" 2>&1; check "zip builds" test $? -eq 0
ZIP=$(ls "$DIST"/*.zip 2> /dev/null | head -1); check "zip exists" test -f "$ZIP"
"$PY" -X utf8 -I "$(winp "$HERE/build_oneclick_zip.py")" "$(winp "$W/dist2")" > /dev/null 2>&1
check "build is reproducible (same sha256 twice)" test "$(sha256_file "$ZIP")" = "$(sha256_file "$W/dist2"/*.zip)"
X="$W/Тест папка"; mkdir -p "$X"
"$PY" -X utf8 -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$(winp "$ZIP")" "$(winp "$X")"
P=$(echo "$X"/Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha); check "extracts into a folder with a space and Cyrillic" test -d "$P/_app"
for f in START-HERE-WINDOWS.cmd START-HERE-MAC.command READ-ME-FIRST.txt SAFETY.md DISCLAIMER.md _oneclick/launcher.ps1 _oneclick/oneclick_run.sh _oneclick/collect_report.py _oneclick/mac_launcher.sh _oneclick/tools.json _app/analog_start.sh _app/SHA256SUMS.txt; do
  check "package has $f" test -f "$P/$f"; done
check "_app equals release/v0.3.1 byte for byte" diff -r "$REPO/release/v0.3.1" "$P/_app"
if [ -n "${TEST_PUBLISHED_ZIP:-}" ]; then
  "$PY" -X utf8 -c "
import zipfile,sys
o=zipfile.ZipFile(sys.argv[1]); p='analog-v0.3.1-alpha/'
bad=[n[len(p):] for n in o.namelist() if not n.endswith('/') and open(sys.argv[2]+'/'+n[len(p):],'rb').read()!=o.read(n)]
sys.exit(1 if bad else 0)" "$(winp "$TEST_PUBLISHED_ZIP")" "$(winp "$P/_app")"; check "_app equals the published release zip" test $? -eq 0
fi
# line endings are checked with python: Git Bash's grep hides a CR at the end of a line
"$PY" -X utf8 -c "
import sys
def crlf(p):
    b = open(p, 'rb').read(); return b.count(b'\n') > 0 and b.count(b'\r\n') == b.count(b'\n')
def lf(p):
    return b'\r' not in open(p, 'rb').read()
def ascii_only(p):
    open(p, 'rb').read().decode('ascii'); return True
root = sys.argv[1]
bad = []
for f in ('START-HERE-WINDOWS.cmd', '_oneclick/launcher.ps1', 'READ-ME-FIRST.txt'):
    if not crlf(root + '/' + f): bad.append('CRLF ' + f)
for f in ('_oneclick/oneclick_run.sh', 'START-HERE-MAC.command', '_oneclick/mac_launcher.sh', '_oneclick/shims/timeout', '_oneclick/shims/sha256sum', '_oneclick/collect_report.py'):
    if not lf(root + '/' + f): bad.append('LF ' + f)
try: ascii_only(root + '/_oneclick/launcher.ps1')
except Exception: bad.append('ASCII launcher.ps1')
print(' '.join(bad)); sys.exit(1 if bad else 0)" "$(winp "$P")" > "$W/eol.txt" 2>&1; check "the .cmd, the launcher and the READ-ME use CRLF; the shell scripts use LF; the launcher is plain ASCII ($(cat "$W/eol.txt"))" test $? -eq 0
check "tools.json parses and has the four tools" "$PY" -X utf8 -c "import json,sys; d=json.load(open(sys.argv[1])); [d[k]['sha256'] for k in ('adb_win','adb_mac','python_win','git_win')]" "$(winp "$P/_oneclick/tools.json")"

SHIM_PATH=""
if ! (cd "$P/_app" && grep -E '[ *]rx_gain\.py$' SHA256SUMS.txt | sha256sum -c) > /dev/null 2>&1 || ! command -v timeout > /dev/null 2>&1; then
  if shasum --version > /dev/null 2>&1 && command -v perl > /dev/null 2>&1; then
    chmod +x "$P/_oneclick/shims/"* 2> /dev/null
    SHIM_PATH="$P/_oneclick/shims"
    export PATH="$SHIM_PATH:$PATH"
  fi
fi
export ANALOG_RUNS="$W/runs" ANALOG_PYTHON="$(winp "$(command -v "$PY")")"
S="$P/_oneclick/oneclick_run.sh"

echo "== the real start script, dry run through the supervisor (no goggles, no adb)"
bash "$S" start --dry --minutes 1 < /dev/null > "$W/dry.txt" 2>&1; RC=$?
check "dry run ends with exit code 130 (the Ctrl-C path of the script)" test $RC -eq 130
D=$(ls -d "$W"/runs/*-dry 2> /dev/null | head -1)
check "dry run: summary says RESTORED" has "RESTORED" "$D/summary.txt"
check "dry run: the plain-words ending is shown" has "back to normal" "$W/dry.txt"
check "dry run: no safety-net restore was needed" test ! -d "$D-stop"
check "dry run: report zip made" test -f "$(ls "$W"/runs/analog-report-*-dry.zip 2> /dev/null | head -1)"
check "dry run: state is finished" has "^finished 130" "$W/runs/last_run.state"
check "dry run: stdin at EOF is not a stop request (the script ran to its own end)" has "dry: one live span done" "$D/timeline.txt"
! grep -aqE "Terminated|Killed" "$W/dry.txt"; check "dry run: no Terminated/Killed watcher noise" test $? -eq 0

echo "== consent guard"
rm -rf "$W/runs2"; ANALOG_RUNS="$W/runs2" bash "$S" start < /dev/null > "$W/nc.txt" 2>&1; RC=$?
check "a live start without consent exits 2" test $RC -eq 2
check "it says so" has "No consent given" "$W/nc.txt"
check "and it made no run folder" test -z "$(ls -d "$W"/runs2/2* 2> /dev/null)"

echo "== refusals before anything is touched (a missing adb, a missing Goggles Link): no real adb is ever called"
rm -rf "$W/runs3"
REFUSE_PATH=/usr/bin:/bin
[ -n "$SHIM_PATH" ] && REFUSE_PATH="$SHIM_PATH:$REFUSE_PATH"
env -i PATH="$REFUSE_PATH" HOME="$HOME" TMP="$W" ANALOG_RUNS="$W/runs3" ANALOG_PYTHON="$ANALOG_PYTHON" ANALOG_ONECLICK_CONSENT=yes ANALOG_ADB= \
  bash "$S" start < /dev/null > "$W/noadb.txt" 2>&1; RC=$?
check "no adb: refused with exit 3" test $RC -eq 3
check "no adb: the REFUSED line is shown" has "REFUSED: adb not found" "$W/noadb.txt"
rm -rf "$W/runs4"
env -i PATH="$REFUSE_PATH" HOME="$HOME" TMP="$W" ANALOG_RUNS="$W/runs4" ANALOG_PYTHON="$ANALOG_PYTHON" ANALOG_ONECLICK_CONSENT=yes \
  ANALOG_ADB="$W/no/such/adb" ANALOG_GGL_SETUP="$W/no/such/setup.exe" bash "$S" start < /dev/null > "$W/nosetup.txt" 2>&1; RC=$?
check "no Goggles Link installer: refused with exit 3" test $RC -eq 3
check "no Goggles Link installer: plain words" has "Shramko Goggles Link was not found" "$W/nosetup.txt"
check "the lock is free after a refusal" test ! -e "$W/shramko-analog-goggles.lock"

echo "== Enter stops, the goggles are restored, the report is made (stub start script)"
STUB="$W/stub"; cp -r "$P" "$STUB"
cat > "$STUB/_app/analog_start.sh" << 'EOF'
#!/usr/bin/env bash
O=${ANALOG_OUT:?}; echo "stub timeline" > "$O/timeline.txt"; : > "$O/summary.txt"
trap 'echo "stub: stop requested"; echo "restoring (stub)" >> "$O/timeline.txt"; sleep 1; echo "RESTORED: stub" >> "$O/summary.txt"; exit 130' INT TERM
echo "stub: running"
while :; do sleep 1; done
EOF
(sleep 3; echo) | ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs5" bash "$STUB/_oneclick/oneclick_run.sh" start > "$W/enter.txt" 2>&1; RC=$?
check "Enter: exit code 130" test $RC -eq 130
check "Enter: the stub got the stop request" has "stub: stop requested" "$W/enter.txt"
check "Enter: plain words after the restore" has "back to normal" "$W/enter.txt"
check "Enter: report zip made" test -f "$(ls "$W"/runs5/analog-report-*.zip 2> /dev/null | head -1)"

echo "== a start script that ends without restoring: the supervisor restores"
cat > "$STUB/_app/analog_start.sh" << 'EOF'
#!/usr/bin/env bash
O=${ANALOG_OUT:?}; echo "x" > "$O/timeline.txt"; echo "== something happened" > "$O/summary.txt"; exit 1
EOF
cat > "$STUB/_app/analog_stop.sh" << 'EOF'
#!/usr/bin/env bash
O=${ANALOG_OUT:?}; mkdir -p "$O"; echo "RESTORED: stub stop" > "$O/summary.txt"; echo "stop called" > "$O/stop_called.txt"
EOF
ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs6" bash "$STUB/_oneclick/oneclick_run.sh" start < /dev/null > "$W/unclean.txt" 2>&1; RC=$?
check "unclean: exit code of the start script is kept" test $RC -eq 1
check "unclean: analog_stop.sh was run" test -f "$(ls -d "$W"/runs6/2*-stop 2> /dev/null | head -1)/stop_called.txt"
check "unclean: says so in plain words" has "did not finish cleanly" "$W/unclean.txt"

echo "== no video (drone off): the plain words, the restore, and the same text saved for the launcher (stub start script)"
cat > "$STUB/_app/analog_start.sh" << 'STUBEOF'
#!/usr/bin/env bash
O=${ANALOG_OUT:?}; echo "x" > "$O/timeline.txt"
printf 'NO VIDEO on the strongest channels (lines <= 2000 in 3 s): is the camera an analog PAL/NTSC one?\nRESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off\n' > "$O/summary.txt"; exit 2
STUBEOF
ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs7" bash "$STUB/_oneclick/oneclick_run.sh" start < /dev/null > "$W/novideo.txt" 2>&1; RC=$?
check "no video: exit code 2 is kept" test $RC -eq 2
check "no video: asks whether the drone is on, with an analog camera set to NTSC" has "No video: is the drone on, with an analog camera set to NTSC" "$W/novideo.txt"
check "no video: says the goggles are back to normal" has "back to normal" "$W/novideo.txt"
RF="$(ls -d "$W"/runs7/2* 2> /dev/null | head -1)/RESULT.txt"
check "no video: RESULT.txt keeps the text for the launcher" has "No video: is the drone on" "$RF"
check "no video: RESULT.txt has the restore line" has "back to normal" "$RF"
check "no video: the state file points at that run" has "finished 2 " "$W/runs7/last_run.state"

echo "== report masking"
R="$W/maskrun"; mkdir -p "$R"
printf 'C:/Users/bob_the_tester/shramko-analog-runs/x\nC:\\Users\\bob_the_tester\\Downloads\nABCDEF1234567\tdevice\nserial: 5K1234ABCD\nmac aa:bb:cc:dd:ee:ff end\n[ro.boot.serialno]: [7ZQX4K2M9P]\nmail tester.bob@example.org here\ntoken=not-a-real-value-123456\nplain line stays\n' > "$R/summary.txt"
"$PY" -X utf8 "$(winp "$P/_oneclick/collect_report.py")" "$(winp "$R")" > "$W/rep.txt" 2>&1
RZ=$(head -1 "$W/rep.txt"); check "collector prints a zip path" test -f "$RZ"
"$PY" -X utf8 -c "
import zipfile,sys
t=zipfile.ZipFile(sys.argv[1]).read('maskrun/summary.txt').decode()
bad=[w for w in ('bob_the_tester','ABCDEF1234567','5K1234ABCD','aa:bb:cc:dd:ee:ff','7ZQX4K2M9P','tester.bob@example.org','not-a-real-value') if w in t]
sys.exit(1 if bad or 'plain line stays' not in t else 0)" "$RZ"; check "collector masks user, serial, MAC, e-mail, token and keeps other text" test $? -eq 0

echo "== macOS shims, mac_launcher permissions, and watcher cleanup"
SHIMTEST="$W/shimtest"; cp -r "$P" "$SHIMTEST"
chmod +x "$SHIMTEST/_oneclick/shims/"* 2> /dev/null
if command -v perl > /dev/null 2>&1; then
  "$SHIMTEST/_oneclick/shims/timeout" 0.5 "$PY" -c "import time; time.sleep(5)" > /dev/null 2>&1; TRC=$?
  check "timeout shim exits 124 on timeout" test $TRC -eq 124
  "$SHIMTEST/_oneclick/shims/timeout" 5 "$PY" -c "import sys; sys.exit(42)" > /dev/null 2>&1; TRC2=$?
  check "timeout shim preserves child exit code" test $TRC2 -eq 42
fi
if shasum --version > /dev/null 2>&1; then
  (cd "$SHIMTEST/_app" && grep -E '[ *](bin|bringup|fw)/|[ *]rx_gain\.py$' SHA256SUMS.txt | "$SHIMTEST/_oneclick/shims/sha256sum" -c) > "$W/shimsha.txt" 2>&1
  check "sha256sum shim verifies piped SHA256SUMS.txt" test $? -eq 0
fi

# mac_launcher.sh must restore +x on shims even when extracted with zipfile.extractall()
MACSTUB="$W/macstub"; cp -r "$P" "$MACSTUB"
chmod -x "$MACSTUB/_oneclick/shims/"* 2> /dev/null
mkdir -p "$W/machome/tools/adb/platform-tools" "$W/macbin"
printf '#!/bin/sh\necho "Android Debug Bridge version 1.0.41"\n' > "$W/machome/tools/adb/platform-tools/adb"
chmod +x "$W/machome/tools/adb/platform-tools/adb"
if ! python3 -c 'import sys' > /dev/null 2>&1; then
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$(command -v "$PY")" > "$W/macbin/python3"
  chmod +x "$W/macbin/python3"
fi
cat > "$MACSTUB/_oneclick/oneclick_run.sh" << 'MACEOF'
#!/usr/bin/env bash
HERE=$(cd "$(dirname "$0")" && pwd)
[ -x "$HERE/shims/timeout" ] && [ -x "$HERE/shims/sha256sum" ] && echo "SHIMS_EXECUTABLE=1"
echo "RESTORED (stub)"
MACEOF
PATH="$W/macbin:$PATH" ANALOG_HOME="$W/machome" ANALOG_RUNS="$W/macruns" bash "$MACSTUB/_oneclick/mac_launcher.sh" < /dev/null > "$W/maclaunch.txt" 2>&1
check "mac_launcher.sh makes shims executable before use" has "SHIMS_EXECUTABLE=1" "$W/maclaunch.txt"
check "mac_launcher.sh leaves timeout shim executable" test -x "$MACSTUB/_oneclick/shims/timeout"
check "mac_launcher.sh leaves sha256sum shim executable" test -x "$MACSTUB/_oneclick/shims/sha256sum"

# Open stdin pipe so $WATCH stays blocked in read until killed when analog_start.sh finishes
cat > "$STUB/_app/analog_start.sh" << 'WEOF'
#!/usr/bin/env bash
O=${ANALOG_OUT:?}; echo "x" > "$O/timeline.txt"
echo "RESTORED: fast stub" > "$O/summary.txt"; sleep 1; exit 0
WEOF
sleep 4 | ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs8" bash "$STUB/_oneclick/oneclick_run.sh" start > "$W/watch.txt" 2>&1; WRC=$?
check "open-stdin run finishes cleanly with exit 0" test $WRC -eq 0
! grep -aqE 'Terminated|Killed' "$W/watch.txt"; check "stopping watcher prints no Terminated/Killed noise" test $? -eq 0

echo
echo "passed $PASS, failed $FAIL"
rm -rf "$W" 2> /dev/null
[ "$FAIL" = 0 ]
