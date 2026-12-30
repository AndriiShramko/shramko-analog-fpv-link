#!/usr/bin/env bash
# test_launcher_windows.sh - tests of launcher.ps1 on Windows (Git Bash calling powershell.exe). NO goggles, and no
# case starts a live run: the "everything is ready" case stops at ANALOG_TEST_NO_RUN=1 before the supervisor starts.
# SPDX-License-Identifier: AGPL-3.0-or-later
#   TEST_DL=<folder with platform-tools_r37.0.3-win.zip and python-3.12.10-embed-amd64.zip> bash release/oneclick/test_launcher_windows.sh
# Without TEST_DL the cases that need the two real helper zips are skipped (they are the dry run and the good download).
set -u
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
PY=${TEST_PYTHON:-python}
W=$(mktemp -d); WW=$(cygpath -m "$W")
PASS=0; FAIL=0; SKIP=0
ok() { PASS=$((PASS + 1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
skip() { SKIP=$((SKIP + 1)); echo "  skip $1"; }
has() { grep -aq -- "$1" "$2" 2> /dev/null; }

"$PY" -X utf8 -I "$(cygpath -m "$HERE/build_oneclick_zip.py")" "$WW/dist" > /dev/null || { echo "build failed"; exit 1; }
"$PY" -X utf8 -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$WW/dist/Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha.zip" "$WW/pkg"
P="$WW/pkg/Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha"
L="$P/_oneclick/launcher.ps1"
ps() { powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$L" "$@" < /dev/null; }   # stdout+stderr to the caller

echo "== parse"
powershell.exe -NoProfile -Command "\$e=\$null;\$t=\$null;[void][System.Management.Automation.Language.Parser]::ParseFile('$L',[ref]\$t,[ref]\$e); if(\$e){exit 1}" && ok "launcher.ps1 parses" || bad "launcher.ps1 parses"

echo "== helper programs: checks and failures"
mkdir -p "$W/t1/_downloads"; printf 'not a zip' > "$W/t1/_downloads/platform-tools-r37.0.3-win.zip"
ps -ProvisionOnly -NoPause -Offline -ToolsDir "$WW/t1" -RunsDir "$WW/r1" > "$W/o1.txt" 2>&1; RC=$?
[ $RC -ne 0 ] && has "STOPPED:" "$W/o1.txt" && has "Offline" "$W/o1.txt" && ok "a damaged cached download is thrown away and -Offline stops" || bad "a damaged cached download is thrown away and -Offline stops"
[ ! -f "$W/t1/_downloads/platform-tools-r37.0.3-win.zip" ] && ok "the damaged file was removed" || bad "the damaged file was removed"

# a local web server stands in for the internet (loopback only)
mkdir -p "$W/www"; printf 'this is not the file you expect' > "$W/www/platform-tools_r37.0.3-win.zip"
PORT=$((20000 + RANDOM % 20000))
"$PY" -m http.server "$PORT" --bind 127.0.0.1 --directory "$WW/www" > /dev/null 2>&1 & SRV=$!
sleep 2
mkdir -p "$W/pkgbad"; cp -r "$P"/. "$W/pkgbad/"
"$PY" -X utf8 - "$WW/pkgbad/_oneclick/tools.json" "$PORT" << 'EOF'
import json, sys
p, port = sys.argv[1], sys.argv[2]
d = json.load(open(p, encoding="utf-8"))
d["adb_win"]["url"] = "http://127.0.0.1:%s/platform-tools_r37.0.3-win.zip" % port
json.dump(d, open(p, "w", encoding="utf-8"), indent=2)
EOF
ps2() { powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$WW/pkgbad/_oneclick/launcher.ps1" "$@" < /dev/null; }
ps2 -ProvisionOnly -NoPause -ToolsDir "$WW/t2" -RunsDir "$WW/r2" > "$W/o2.txt" 2>&1; RC=$?
[ $RC -ne 0 ] && has "does not match the checksum" "$W/o2.txt" && ok "a download with the wrong checksum is refused" || bad "a download with the wrong checksum is refused"
[ -z "$(ls "$W"/t2/_downloads/ 2> /dev/null)" ] && [ ! -d "$W/t2/adb" ] && ok "...thrown away, nothing unpacked" || bad "...thrown away, nothing unpacked"
kill "$SRV" 2> /dev/null
ps2 -ProvisionOnly -NoPause -ToolsDir "$WW/t3" -RunsDir "$WW/r3" > "$W/o3.txt" 2>&1; RC=$?
[ $RC -ne 0 ] && has "The download failed" "$W/o3.txt" && ok "a download that cannot connect says so" || bad "a download that cannot connect says so"

if [ -n "${TEST_DL:-}" ] && [ -f "$TEST_DL/platform-tools_r37.0.3-win.zip" ] && [ -f "$TEST_DL/python-3.12.10-embed-amd64.zip" ]; then
  echo "== helper programs: a good download from the (local) server, then a dry run through the launcher"
  mkdir -p "$W/www2"; cp "$TEST_DL/platform-tools_r37.0.3-win.zip" "$W/www2/"
  "$PY" -m http.server "$PORT" --bind 127.0.0.1 --directory "$WW/www2" > /dev/null 2>&1 & SRV=$!
  sleep 2
  "$PY" -X utf8 - "$WW/pkgbad/_oneclick/tools.json" "$PORT" << 'EOF'
import json, sys
p, port = sys.argv[1], sys.argv[2]
d = json.load(open(p, encoding="utf-8"))
d["adb_win"]["sha256"] = "89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d"
json.dump(d, open(p, "w", encoding="utf-8"), indent=2)
EOF
  mkdir -p "$W/t4/_downloads"; cp "$TEST_DL/python-3.12.10-embed-amd64.zip" "$W/t4/_downloads/"   # python: from the cache (the python.org download is not served here)
  ps2 -ProvisionOnly -NoPause -ToolsDir "$WW/t4" -RunsDir "$WW/r4" > "$W/o4.txt" 2>&1; RC=$?
  kill "$SRV" 2> /dev/null
  [ $RC -eq 0 ] && has "Checksum OK" "$W/o4.txt" && has "Helper programs are ready" "$W/o4.txt" && ok "download, checksum, unpack: adb and python ready" || bad "download, checksum, unpack: adb and python ready"
  [ -f "$W/t4/adb/platform-tools/adb.exe" ] && [ ! -f "$W/t4/python/python312._pth" ] && ok "adb unpacked; python's _pth removed" || bad "adb unpacked; python's _pth removed"
  ps -Dry -NoPause -ToolsDir "$WW/t4" -RunsDir "$WW/r4" > "$W/o5.txt" 2>&1; RC=$?
  [ $RC -eq 0 ] && ok "dry run through the launcher ends with exit 0" || bad "dry run through the launcher ends with exit 0"
  has "Report for the testers" "$W/o5.txt" && ok "...and offers the report zip" || bad "...and offers the report zip"
  has "HOW IT ENDED" "$W/o5.txt" && has "back to normal" "$W/o5.txt" && ok "...and repeats the plain-words result after the status window closed" || bad "...and repeats the plain-words result after the status window closed"
  D=$(ls -d "$W"/r4/2*-dry 2> /dev/null | head -1); has "RESTORED" "$D/summary.txt" && ok "...whose summary says RESTORED" || bad "...whose summary says RESTORED"
  # the same tools, now the not-dry preflight cases (all stop before any start)
  T="$WW/t4"
  # issue #90: the tests stand in for the ~60 MB Goggles Link installer with a 1-byte file; pin its
  # SHA-256 in the test package's tools.json so Find-Setup accepts it as a verified installer.
  XHASH=$(printf 'x' | "$PY" -c "import sys,hashlib;print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())")
  "$PY" -X utf8 - "$P/_oneclick/tools.json" "$XHASH" << 'INJECT'
import json, sys
p, h = sys.argv[1], sys.argv[2]
d = json.load(open(p, encoding="utf-8"))
d.setdefault("goggles_link", {})["1.6.6"] = h
json.dump(d, open(p, "w", encoding="utf-8"), indent=2)
INJECT
  mkdir -p "$W/dl-empty"
  ANALOG_DOWNLOADS="$WW/dl-empty" ANALOG_TEST_NO_RUN=1 ps -AcceptRisk -NoPause -ToolsDir "$T" -RunsDir "$WW/r6" > "$W/o6.txt" 2>&1; RC=$?
  [ $RC -ne 0 ] && has "installer was not found" "$W/o6.txt" && ok "no Goggles Link installer: stops, nothing started" || bad "no Goggles Link installer: stops, nothing started"
  mkdir -p "$W/dl"; printf 'x' > "$W/dl/ShramkoGogglesLink-Setup-1.6.6.exe"
  ANALOG_DOWNLOADS="$WW/dl" ANALOG_TEST_USB=none ANALOG_TEST_NO_RUN=1 ps -AcceptRisk -NoPause -ToolsDir "$T" -RunsDir "$WW/r7" > "$W/o7.txt" 2>&1; RC=$?
  [ $RC -ne 0 ] && has "No DJI goggles were seen on USB" "$W/o7.txt" && ok "no goggles on USB: stops, nothing started" || bad "no goggles on USB: stops, nothing started"
  ANALOG_DOWNLOADS="$WW/dl" ANALOG_TEST_USB=present ANALOG_TEST_NO_RUN=1 ps -AcceptRisk -NoPause -ToolsDir "$T" -RunsDir "$WW/r8" > "$W/o8.txt" 2>&1; RC=$?
  [ $RC -eq 0 ] && has "TEST: everything is ready" "$W/o8.txt" && has "Using: ShramkoGogglesLink-Setup-1.6.6.exe" "$W/o8.txt" && ok "everything ready: stops right before the start, exit 0" || bad "everything ready: stops right before the start, exit 0"
  [ -z "$(ls -d "$W"/r8/2* 2> /dev/null)" ] && ok "...and no run folder was made" || bad "...and no run folder was made"
  printf 'no\n' | ANALOG_DOWNLOADS="$WW/dl" ANALOG_TEST_USB=present ANALOG_TEST_NO_RUN=1 powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$L" -NoPause -ToolsDir "$T" -RunsDir "$WW/r9" > "$W/o9.txt" 2>&1; RC=$?
  [ $RC -eq 0 ] && has "You did not accept" "$W/o9.txt" && ! has "TEST: everything is ready" "$W/o9.txt" && ok "an answer other than YES: nothing is done" || bad "an answer other than YES: nothing is done"
  printf 'YES\n' | ANALOG_DOWNLOADS="$WW/dl" ANALOG_TEST_USB=present ANALOG_TEST_NO_RUN=1 powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$L" -NoPause -ToolsDir "$T" -RunsDir "$WW/r10" > "$W/o10.txt" 2>&1; RC=$?
  [ $RC -eq 0 ] && has "TEST: everything is ready" "$W/o10.txt" && ok "typing YES goes on to the start" || bad "typing YES goes on to the start"
  # issue #90: the Goggles Link installer is pinned by SHA-256 — a pinned one is used, an unknown one is refused
  mkdir -p "$W/dl-pinned"; printf 'x' > "$W/dl-pinned/ShramkoGogglesLink-Setup-1.6.6.exe"
  ANALOG_DOWNLOADS="$WW/dl-pinned" ANALOG_TEST_USB=present ANALOG_TEST_NO_RUN=1 ps -AcceptRisk -NoPause -ToolsDir "$T" -RunsDir "$WW/r11" > "$W/o11.txt" 2>&1; RC=$?
  [ $RC -eq 0 ] && has "Using: ShramkoGogglesLink-Setup-1.6.6.exe" "$W/o11.txt" && ! has "Ignoring" "$W/o11.txt" && ok "an installer whose SHA-256 is pinned is used" || bad "an installer whose SHA-256 is pinned is used"
  mkdir -p "$W/dl-unknown"; printf 'not the pinned installer' > "$W/dl-unknown/ShramkoGogglesLink-Setup-1.6.6.exe"
  ANALOG_DOWNLOADS="$WW/dl-unknown" ANALOG_TEST_USB=present ANALOG_TEST_NO_RUN=1 ps -AcceptRisk -NoPause -ToolsDir "$T" -RunsDir "$WW/r12" > "$W/o12.txt" 2>&1; RC=$?
  [ $RC -ne 0 ] && has "Ignoring" "$W/o12.txt" && ! has "Using:" "$W/o12.txt" && ok "an installer whose SHA-256 is not pinned is refused" || bad "an installer whose SHA-256 is not pinned is refused"
else
  skip "the cases that need TEST_DL (good download, dry run through the launcher, preflight stops)"
fi

echo
echo "passed $PASS, failed $FAIL, skipped $SKIP"
kill "${SRV:-0}" 2> /dev/null
rm -rf "$W" 2> /dev/null
[ "$FAIL" = 0 ]
