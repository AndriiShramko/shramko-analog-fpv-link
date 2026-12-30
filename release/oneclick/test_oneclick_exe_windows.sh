#!/usr/bin/env bash
# test_oneclick_exe_windows.sh - tests of the one-click .exe (issue #98) on Windows. NO goggles and no network:
# the cases only check that the .exe is built from this repo's source, that its SHA-256 file matches it, and that
# double-clicking it does what START-HERE-WINDOWS.cmd does - it unpacks the bundle, starts the very same
# _oneclick\launcher.ps1, passes arguments and exit codes through, and shows the risk notice.
# SPDX-License-Identifier: AGPL-3.0-or-later
#   bash release/oneclick/test_oneclick_exe_windows.sh
# The .exe can only be built on Windows with PyInstaller; anywhere else the cases are skipped, not failed.
set -u
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py
HERE=$(cd "$(dirname "$0")" && pwd)
PY=${TEST_PYTHON:-python}
W=$(mktemp -d); WW=$(cygpath -m "$W")
PASS=0; FAIL=0; SKIP=0
ok() { PASS=$((PASS + 1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }
skip() { SKIP=$((SKIP + 1)); echo "  skip $1"; }
has() { grep -aq -- "$1" "$2" 2> /dev/null; }
NAME="Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha"

if ! "$PY" -c "import sys; sys.exit(0 if sys.platform == 'win32' else 1)"; then
  skip "the .exe is built and runs on Windows only"
elif ! "$PY" -m PyInstaller --version > /dev/null 2>&1; then
  skip "PyInstaller is not installed here (pip install pyinstaller) - the .exe cases need it"
else
  echo "== build"
  "$PY" -X utf8 -I "$(cygpath -m "$HERE/build_oneclick_exe.py")" "$WW/dist" > "$W/build.txt" 2>&1
  RC=$?
  [ $RC -eq 0 ] && [ -f "$W/dist/$NAME.exe" ] && ok "the .exe builds from this repo's source" || { bad "the .exe builds from this repo's source"; cat "$W/build.txt"; }
  ( cd "$WW/dist" && sha256sum -c "$NAME.exe.sha256" > /dev/null 2>&1 ) \
    && ok "its .sha256 file matches the built .exe (the release pins this hash)" \
    || bad "its .sha256 file matches the built .exe (the release pins this hash)"
  EXE="$WW/dist/$NAME.exe"

  echo "== the .exe is START-HERE-WINDOWS.cmd as one file"
  "$EXE" -Dry -NoPause -Minutes 99 < /dev/null > "$W/o1.txt" 2>&1; RC=$?
  [ $RC -eq 1 ] && has "STOPPED: -Minutes must be 0" "$W/o1.txt" \
    && ok "it unpacks the bundle and runs the same launcher.ps1 (arguments and exit code pass through)" \
    || bad "it unpacks the bundle and runs the same launcher.ps1 (arguments and exit code pass through)"
  "$EXE" < /dev/null > "$W/o2.txt" 2>&1; RC=$?
  [ $RC -eq 0 ] && has "You did not accept. Nothing was done." "$W/o2.txt" \
    && ok "with no answer it shows the risk notice and quits with exit 0, nothing done" \
    || bad "with no answer it shows the risk notice and quits with exit 0, nothing done"
fi

echo
echo "passed $PASS, failed $FAIL, skipped $SKIP"
rm -rf "$W" 2> /dev/null
[ "$FAIL" = 0 ]