#!/usr/bin/env bash
# test.sh - tests of analog v0.4 and its one-click package that need NO goggles: every adb call goes to test/stub_adb.sh.
# SPDX-License-Identifier: AGPL-3.0-or-later
#   bash release/oneclick-v0.4/test.sh            (Git Bash on Windows; python in PATH; commit first: the zip is HEAD)
# Env: TEST_PYTHON (python to use), TEST_SCRIPT_ONLY=1 (only the working-tree script tests, no zip, no launcher).
# The script tests run release/v0.3.1, release/v0.4 and the supervisor of the working tree; the package tests run the
# built zip.
set -u
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
PY=${TEST_PYTHON:-python}
W=$(mktemp -d) || exit 1
winp() { if command -v cygpath > /dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi; }
PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
check() { local d=$1; shift; if "$@" > /dev/null 2>&1; then ok "$d"; else bad "$d"; fi; }
has() { grep -aqF -- "$1" "$2" 2> /dev/null; }
hasnt() { ! grep -aqF -- "$1" "$2" 2> /dev/null; }

# ---- the fence: nothing here may reach a real adb, a real Goggles Link or the real lock ---------------------------
# AppData: with USERPROFILE pointed here, PowerShell would otherwise write its cache into the current folder
mkdir -p "$W/bin" "$W/home/Downloads" "$W/home/AppData/Local" "$W/home/AppData/Roaming" "$W/goggles"
cp "$HERE/test/stub_adb.sh" "$W/bin/adb"; sed -i 's/\r$//' "$W/bin/adb"; chmod +x "$W/bin/adb"
export PATH="$W/bin:$PATH" ANALOG_ADB="$W/bin/adb" STUB="$W/goggles" ANALOG_LOCK="$W/lock"
export HOME="$W/home" USERPROFILE="$W/home" ANALOG_GGL_SETUP="$W/no-installer.exe"
export ANALOG_TEST_TASKLIST="$W/tasklist.csv" ANALOG_SVC_WAIT_S=10 ANALOG_PLANE_WAIT_S=4
printf '"explorer.exe","100","Console","1","10 K"\r\n' > "$W/tasklist.csv"
[ "$("$ANALOG_ADB" stub-id 2> /dev/null)" = stub ] || { echo "the stub adb does not answer: stopping"; exit 1; }
# the script's own waits (the 35 s health check of the UI and the like) are cut to nothing; "sleep 4" is the one that
# holds the UI start open
sleep() { case "$1" in 4) command sleep 1;; esac; }
export -f sleep

# the app as the package lays it out, from the working tree
APP="$W/tree/_app"; mkdir -p "$APP"
cp -r "$REPO/release/v0.3.1" "$REPO/release/v0.4" "$APP/"
cp -r "$HERE/src/_oneclick" "$W/tree/"
find "$W/tree" -name '*.sh' -exec sed -i 's/\r$//' {} +
export ANALOG_PYTHON; ANALOG_PYTHON=$(winp "$(command -v "$PY")")
export STUB_FW="$APP/v0.3.1/fw/sparrow2_01.00.1400.sha256"
V="$APP/v0.4/analog_v04.sh"

fresh() { # fresh goggles; then "switch=value" pairs for the stub
  rm -rf "$STUB" "$ANALOG_LOCK"; mkdir -p "$STUB"
  echo running > "$STUB/glasses"; echo 11654 > "$STUB/gpid"; echo running > "$STUB/agent"; echo stock > "$STUB/ui"
  local kv; for kv in "$@"; do echo "${kv#*=}" > "$STUB/${kv%%=*}"; done; }
normal() { # $1 test name: the fake goggles are as before, nothing of ours is left
  local why=""
  [ "$(cat "$STUB/agent")" = running ] || why="$why agent=$(cat "$STUB/agent")"
  [ "$(cat "$STUB/glasses")" = running ] || why="$why dji_glasses=$(cat "$STUB/glasses")"
  [ "$(cat "$STUB/ui")" = stock ] || why="$why ui=$(cat "$STUB/ui")"
  [ ! -f "$STUB/av" ] || why="$why analog_view-runs"
  [ ! -d "$STUB/t4" ] || why="$why folder-left"
  [ ! -e "$ANALOG_LOCK" ] || why="$why lock-left"
  [ ! -s "$STUB/unknown.log" ] || why="$why unknown-command($(head -1 "$STUB/unknown.log" | cut -c1-80))"
  if [ -z "$why" ]; then ok "$1: goggles back to normal, no lock"; else bad "$1: goggles not normal:$why"; fi; }
run() { # $1 name, then the script's arguments -> RC, O (output folder), L (console log)
  local name=$1; shift; O="$W/out-$name"; L="$W/$name.log"
  ANALOG_OUT="$O" bash "$V" "$@" < /dev/null > "$L" 2>&1; RC=$?; }
term_during() { # $1 name, $2 the marker file the stub writes when the long step has begun, then the arguments
  local name=$1 mark=$2 pid i t0; shift 2; O="$W/out-$name"; L="$W/$name.log"
  ANALOG_OUT="$O" bash "$V" "$@" < /dev/null > "$L" 2>&1 & pid=$!
  for ((i = 0; i < 600; i++)); do [ -f "$STUB/$mark" ] && break; kill -0 "$pid" 2> /dev/null || break; command sleep 0.1; done
  check "$name: the step was reached" test -f "$STUB/$mark"
  command sleep 0.5; t0=$SECONDS
  kill -TERM "$pid" 2> /dev/null; wait "$pid"; RC=$?
  TOOK=$((SECONDS - t0))
  check "$name: handled at once (${TOOK} s; the step would have lasted 40 s or more)" test "$TOOK" -lt 25; }

echo "== syntax"
for f in "$V" "$APP/v0.3.1/analog_common.sh" "$HERE/src/_oneclick/oneclick_run.sh" "$HERE/test/stub_adb.sh" "$HERE/test.sh"; do
  check "bash -n $(basename "$f")" bash -n "$f"; done

echo "== channel search picks the strongest hit and reaches the picture"
fresh
run auto start --accept-risk --seconds 30
check "auto: exit 0" test "$RC" -eq 0
check "auto: says which channel" has "channel search: R1, 5658 MHz" "$O/summary.txt"
check "auto: the picture runs on it" has "-f 5658 -t 30" "$STUB/live_args"
check "auto: the search covers the common bands" has "analog_view scan /data/local/tmp/shramko-v04/run/scan.txt common" "$STUB/calls.log"
check "auto: RESTORED" has "RESTORED:" "$O/summary.txt"
normal auto
fresh
run given start --accept-risk --freq 5800 --seconds 10
check "--freq: no search, that frequency" sh -c "grep -q -- '-f 5800 -t 10' '$STUB/live_args' && ! grep -q 'analog_view scan' '$STUB/calls.log'"
check "--freq: exit 0" test "$RC" -eq 0

echo "== no video anywhere"
fresh scan=nohit
run nohit start --accept-risk
check "no hit: exit 2" test "$RC" -eq 2
check "no hit: NO VIDEO on any channel" has "NO VIDEO on any channel" "$O/summary.txt"
check "no hit: no picture was started" test ! -f "$STUB/live_args"
check "no hit: RESTORED" has "RESTORED:" "$O/summary.txt"
normal "no hit"

echo "== the radio measured nothing (scan exit 4)"
fresh scan=deaf
run deaf start --accept-risk
check "deaf: exit 3" test "$RC" -eq 3
check "deaf: refused" has "REFUSED: the radio measured nothing" "$O/summary.txt"
check "deaf: RESTORED" has "RESTORED:" "$O/summary.txt"
normal deaf

echo "== TERM during the picture, the hook load and the channel search"
fresh live=long
term_during live live_started start --accept-risk --freq 5658 --seconds 60
check "TERM live: exit 0" test "$RC" -eq 0
check "TERM live: RESTORED" has "RESTORED:" "$O/summary.txt"
normal "TERM live"
fresh load=hang
term_during load load_started start --accept-risk --freq 5658
check "TERM load: exit 0" test "$RC" -eq 0
check "TERM load: RESTORED" has "RESTORED:" "$O/summary.txt"
check "TERM load: the load was told to stop" has "pkill -TERM analog_view" "$STUB/calls.log"
normal "TERM load"
fresh scan=hang
term_during scan scan_started start --accept-risk
check "TERM scan: exit 0" test "$RC" -eq 0
check "TERM scan: RESTORED" has "RESTORED:" "$O/summary.txt"
normal "TERM scan"

echo "== a restore that fails"
fresh stockfail=1
run stockfail start --accept-risk --seconds 10
check "failed restore: exit 5" test "$RC" -eq 5
check "failed restore: NOT FULLY RESTORED" has "NOT FULLY RESTORED" "$O/summary.txt"

echo "== TERM while DJI's UI service is being stopped"
fresh uistop=slow
term_during uistop uistop_started start --accept-risk --freq 5658
check "TERM ui stop: exit 0" test "$RC" -eq 0
check "TERM ui stop: RESTORED" has "RESTORED:" "$O/summary.txt"
normal "TERM ui stop"

echo "== the radio does not take the hook: refused, restored, and the plain words blame the radio"
fresh load=fail
ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs0" bash "$W/tree/_oneclick/oneclick_run.sh" start < /dev/null > "$W/loadfail.log" 2>&1; RC=$?
check "hook refused: exit 3" test "$RC" -eq 3
check "hook refused: says the radio" has "The radio did not come up in a good state" "$W/loadfail.log"
check "hook refused: does not blame the firmware version" hasnt "firmware this package does not work with" "$W/loadfail.log"
normal "hook refused"

echo "== stop after a lost run (our screen still up, DJI's UI service stopped, radio hooked)"
fresh glasses=stopped ui=ours agent=stopped gpid=12932 orphan=1
mkdir -p "$STUB/t4/run"; : > "$STUB/t4/analog_view"; : > "$STUB/av"
run stop stop
check "stop: exit 0" test "$RC" -eq 0
check "stop: RESTORED" has "RESTORED:" "$O/summary.txt"
normal stop

echo "== DJI Assistant 2 running: Goggles Link is not started"
for p in "DJI Assistant 2.exe" DJIService.exe DJIBrowser.exe; do
  fresh get_state=unauthorized
  printf '"%s","4321","Console","1","10 K"\r\n' "$p" > "$W/assistant.csv"
  ANALOG_TEST_TASKLIST="$W/assistant.csv" run assistant start --accept-risk --freq 5658
  check "$p: exit 3" test "$RC" -eq 3
  check "$p: close it first" has "REFUSED: Close DJI Assistant 2 first. If it is updating your goggles, let the update finish" "$O/summary.txt"
  check "$p: Goggles Link was not reached, nothing changed" hasnt "Goggles Link: service mode" "$L"
done
fresh get_state=unauthorized
run noassistant start --accept-risk --freq 5658
check "without Assistant the same start gets as far as looking for the installer" has "REFUSED: Shramko Goggles Link 1.6.6 not found" "$O/summary.txt"

if [ "${TEST_SCRIPT_ONLY:-}" = 1 ]; then
  echo; echo "passed $PASS, failed $FAIL (script tests only)"; [ "$FAIL" = 0 ] && rm -rf "$W"; [ "$FAIL" = 0 ]; exit; fi

echo "== the built zip (HEAD)"
"$PY" -X utf8 -I "$(winp "$HERE/build_zip.py")" "$(winp "$W/dist")" > "$W/build.txt" 2>&1; check "zip builds ($(tail -1 "$W/build.txt" | cut -c1-12))" test $? -eq 0
"$PY" -X utf8 -I "$(winp "$HERE/build_zip.py")" "$(winp "$W/dist2")" > /dev/null 2>&1
ZIP="$W/dist/Shramko-Analog-FPV-Link-oneclick-v0.4.2-alpha.zip"
check "zip has the release name" test -f "$ZIP"
check "build is reproducible" cmp "$ZIP" "$W/dist2/$(basename "$ZIP")"
X="$W/Тест папка"; mkdir -p "$X"
"$PY" -X utf8 -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$(winp "$ZIP")" "$(winp "$X")"
P="$X/Shramko-Analog-FPV-Link-oneclick-v0.4.2-alpha"
for f in START-HERE-WINDOWS.cmd READ-ME-FIRST.txt SAFETY.md DISCLAIMER.md _oneclick/launcher.ps1 _oneclick/oneclick_run.sh \
  _oneclick/collect_report.py _oneclick/tools.json _oneclick/PACKAGE-SHA256SUMS.txt _app/v0.3.1/analog_common.sh \
  _app/v0.3.1/SHA256SUMS.txt _app/v0.4/analog_v04.sh _app/v0.4/bin/analog_view _app/v0.4/bin/radio_hook.bin _app/v0.4/bin/libshramko_gui.so; do
  check "package has $f" test -f "$P/$f"; done
check "package has no Mac files" test -z "$(find "$P" -name '*.command' -o -name 'mac_*' -o -name shims)"
check "the packaged files match PACKAGE-SHA256SUMS.txt" sh -c "cd '$P' && tr -d '\r' < _oneclick/PACKAGE-SHA256SUMS.txt | sha256sum -c"
check "the zip's script is the one tested above (commit before this test)" cmp "$P/_app/v0.4/analog_v04.sh" "$V"
for f in _oneclick/oneclick_run.sh _oneclick/launcher.ps1; do
  check "the zip's $(basename "$f") is the working tree's" sh -c "[ \"\$(tr -d '\r' < '$P/$f' | sha256sum)\" = \"\$(tr -d '\r' < '$HERE/src/$f' | sha256sum)\" ]"; done
"$PY" -X utf8 -c "
import sys
root = sys.argv[1]
def read(f): return open(root + '/' + f, 'rb').read()
badf = [f for f in ('START-HERE-WINDOWS.cmd', '_oneclick/launcher.ps1', 'READ-ME-FIRST.txt') if read(f).count(b'\r\n') != read(f).count(b'\n')]
badf += [f for f in ('_oneclick/oneclick_run.sh', '_app/v0.4/analog_v04.sh', '_app/v0.3.1/analog_common.sh') if b'\r' in read(f)]
read('_oneclick/launcher.ps1').decode('ascii'); read('READ-ME-FIRST.txt').decode('ascii')
print(' '.join(badf)); sys.exit(1 if badf else 0)" "$(winp "$P")" > "$W/eol.txt" 2>&1; check "CRLF for .cmd/.ps1/.txt, LF for the shell scripts, ASCII texts $(cat "$W/eol.txt")" test $? -eq 0

echo "== the supervisor from the unzipped package (what Goggles Link's button drives)"
S="$P/_oneclick/oneclick_run.sh"
fresh
ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs" bash "$S" start < /dev/null > "$W/sup.log" 2>&1; RC=$?
D=$(sed -n 's/^finished 0 //p' "$W/runs/last_run.state" 2> /dev/null)
check "start: exit 0 and state 'finished 0 <run>'" test "$RC" -eq 0 -a -d "${D:-/nonexistent}"
check "start: channel search and 3600 s by default" has "-f 5658 -t 3600" "$STUB/live_args"
check "start: .child.pid written" test -s "$D/.child.pid"
check "start: summary RESTORED" has "RESTORED:" "$D/summary.txt"
check "start: RESULT.txt in plain words" has "back to normal" "$D/RESULT.txt"
check "start: report zip" test -f "$(ls "$W"/runs/analog-report-*.zip 2> /dev/null | head -1)"
normal "supervisor start"
fresh live=long
ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs2" bash "$S" start < /dev/null > "$W/sup2.log" 2>&1 & SP=$!
for ((i = 0; i < 600; i++)); do [ -f "$STUB/live_started" ] && break; command sleep 0.1; done
D=$(sed -n 's/^started //p' "$W/runs2/last_run.state" 2> /dev/null)
check "button: state 'started <run>' while it runs" test -d "${D:-/nonexistent}"
command sleep 0.5; t0=$SECONDS
kill -TERM "$(cat "$D/.child.pid")" 2> /dev/null; wait "$SP"; RC=$?
check "button: kill -TERM .child.pid ends it at once with exit 0" test "$RC" -eq 0 -a $((SECONDS - t0)) -lt 30
check "button: summary RESTORED" has "RESTORED:" "$D/summary.txt"
check "button: state finished" has "finished 0 " "$W/runs2/last_run.state"
normal "button stop"
fresh scan=nohit
ANALOG_ONECLICK_CONSENT=yes ANALOG_RUNS="$W/runs3" bash "$S" start < /dev/null > "$W/sup3.log" 2>&1; RC=$?
check "no video: exit 2, plain words" sh -c "[ $RC -eq 2 ] && grep -q 'No video: is the drone on' '$W/sup3.log'"
fresh
ANALOG_RUNS="$W/runs4" bash "$S" stop < /dev/null > "$W/sup4.log" 2>&1; RC=$?
D=$(sed -n 's/^finished 0 //p' "$W/runs4/last_run.state" 2> /dev/null)
check "stop: exit 0, summary RESTORED" sh -c "[ $RC -eq 0 ] && grep -q 'RESTORED:' '$D/summary.txt'"
fresh get_state=offline
ANALOG_RUNS="$W/runs5" bash "$S" stop < /dev/null > "$W/sup5.log" 2>&1; RC=$?
check "stop without goggles: says NOT FULLY RESTORED, exit 5" sh -c "[ $RC -eq 5 ] && grep -q 'NOT FULLY RESTORED' '$W/sup5.log'"

if command -v powershell.exe > /dev/null 2>&1; then
  echo "== launcher.ps1: parses, and runs the whole package against the stub (stand-in adb.exe)"
  LP=$(winp "$P/_oneclick/launcher.ps1")
  PS() { powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass "$@"; }
  PS -Command "\$e = \$null; [void][System.Management.Automation.Language.Parser]::ParseFile('$LP', [ref]\$null, [ref]\$e); \$e | ForEach-Object { \$_.Message }; exit \$e.Count" > "$W/parse.txt" 2>&1
  check "PowerShell's parser accepts launcher.ps1 $(head -1 "$W/parse.txt")" test $? -eq 0
  T="$W/tools"; mkdir -p "$T/adb/platform-tools" "$T/python"
  PS -Command "Add-Type -TypeDefinition (Get-Content -Raw '$(winp "$HERE/test/forward.cs")') -OutputAssembly '$(winp "$W")/forward.exe' -OutputType ConsoleApplication" > "$W/cs.txt" 2>&1
  cp "$W/forward.exe" "$T/adb/platform-tools/adb.exe"; cp "$W/forward.exe" "$T/python/python.exe"
  printf '%s\n%s\n' "$(cygpath -m /usr/bin/bash.exe)" "$(winp "$W/bin/adb")" > "$T/adb/platform-tools/adb.exe.target"
  "$PY" -c "import sys; print(sys.executable)" | tr -d '\r' > "$T/python/python.exe.target"
  : > "$W/ShramkoGogglesLink-Setup-9.9.9.exe"    # an unknown (empty) installer: never run
  check "the stand-in adb.exe is the stub" test "$("$T/adb/platform-tools/adb.exe" stub-id 2> /dev/null | tr -d '\r')" = stub
  # the tools-folder guards (#140 item 3): under -ToolsDir by hand a folder the package did not make is never deleted
  PS -File "$(winp "$HERE/test/guards.ps1")" -Launcher "$LP" -Work "$(winp "$W/guards")" -Python "$ANALOG_PYTHON" \
    < /dev/null > "$W/guards.log" 2>&1
  while IFS= read -r gl; do gl=${gl%$'\r'}
    case "$gl" in "ok   "*) ok "guards: ${gl#ok   }";; "FAIL "*) bad "guards: ${gl#FAIL }";; esac; done < "$W/guards.log"
  grep -aq '^ok ' "$W/guards.log" || bad "guards: test/guards.ps1 did not run ($(head -1 "$W/guards.log" | tr -d '\r'))"
  # without the stand-in the launcher would look for the real adb; -Offline keeps it from fetching one
  if [ -f "$T/adb/platform-tools/adb.exe" ] && [ -f "$T/python/python.exe" ]; then
    launch() { # $1 runs folder, then the launcher's switches
      local r=$1; shift
      STUB=$(winp "$STUB") STUB_FW=$(winp "$STUB_FW") ANALOG_TEST_USB=present ANALOG_DOWNLOADS=$(winp "$W/home/Downloads") \
        USERPROFILE=$(winp "$W/home") PS -File "$LP" -Offline -NoPause -ToolsDir "$(winp "$T")" -RunsDir "$(winp "$W/$r")" \
        -GogglesLinkSetup "$(winp "$W/ShramkoGogglesLink-Setup-9.9.9.exe")" "$@" < /dev/null > "$W/$r.log" 2>&1; RC=$?; }
    fresh
    launch l1
    check "-NoPause without -AcceptRisk: stops, asks nothing, starts nothing" sh -c "[ $RC -eq 1 ] && grep -q 'pass -AcceptRisk' '$W/l1.log' && [ ! -f '$STUB/calls.log' ]"
    printf 'explorer\nDJIService\n' > "$W/assistant.txt"
    ANALOG_TEST_TASKLIST=$(winp "$W/assistant.txt") launch l2 -AcceptRisk
    check "DJI Assistant running: STOPPED before anything on the goggles" sh -c "[ $RC -eq 1 ] && grep -q 'STOPPED: Close DJI Assistant 2 first' '$W/l2.log' && [ ! -f '$STUB/calls.log' ]"
    launch l3 -AcceptRisk -Channel R2 -Minutes 2
    D=$(sed -n 's/^finished 0 //p' "$W/l3/last_run.state" 2> /dev/null | tr -d '\r')
    check "launcher -Channel R2 -Minutes 2: exit 0, state finished 0" test "$RC" -eq 0 -a -n "$D"
    check "launcher: 5695 MHz for 120 s" has "-f 5695 -t 120" "$STUB/live_args"
    check "launcher: summary RESTORED, RESULT.txt, .child.pid" sh -c "grep -q 'RESTORED:' '$D/summary.txt' && [ -s '$D/RESULT.txt' ] && [ -s '$D/.child.pid' ]"
    check "launcher: report zip in the runs folder" test -f "$(ls "$W"/l3/analog-report-*.zip 2> /dev/null | head -1)"
    check "launcher: shows HOW IT ENDED" has "back to normal" "$W/l3.log"
    normal launcher
    fresh
    launch l4 -StopOnly
    check "launcher -StopOnly: a stop run with RESTORED" sh -c "grep -q 'RESTORED:' '$W'/l4/*-stop/summary.txt"
  else bad "the stand-in programs could not be built: $(head -3 "$W/cs.txt")"; fi
fi

echo
echo "passed $PASS, failed $FAIL"
if [ "$FAIL" = 0 ]; then rm -rf "$W"; else echo "logs kept in $(winp "$W")"; fi
[ "$FAIL" = 0 ]
