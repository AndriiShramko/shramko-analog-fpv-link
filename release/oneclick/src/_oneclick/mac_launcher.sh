#!/bin/bash
# mac_launcher.sh - Shramko Analog FPV Link one-click launcher for macOS (bash 3.2, Terminal).
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# STATUS: written without a Mac. Nobody has run it on a Mac yet. What it does by default is safe and needs no
# goggles: it gets adb from Google (checked against a SHA-256 in tools.json), then walks through the whole start
# with recorded answers (the "dry run"). The LIVE start on a Mac is switched off, because the tested start script
# runs the Windows installer of Shramko Goggles Link for its service-mode and SELinux step, and there is no Mac
# version of that step yet (issue #29 and the Mac task). If you know what you are doing, ANALOG_MAC_LIVE=1 allows
# a live try: it then works only when your goggles are already in service mode (adb sees them) with SELinux permissive.
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
TOOLS=${ANALOG_HOME:-$HOME/Library/Application Support/ShramkoAnalogFPV}/tools
RUNS=${ANALOG_RUNS:-$HOME/shramko-analog-runs}
export ANALOG_RUNS="$RUNS"
rule() { echo "------------------------------------------------------------------------"; }
fail() { echo; echo "STOPPED: $1"; echo "Nothing was changed on your goggles. Help: https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29"; echo; read -r -p "Press Enter to close this window " _; exit 1; }

xattr -dr com.apple.quarantine "$ROOT" 2> /dev/null   # best effort: the files came from the internet
rule
echo "SHRAMKO ANALOG FPV LINK v0.3.1-alpha - macOS"
echo "The picture of an analog 5.8 GHz FPV camera, inside your DJI Goggles 3. For the bench, not for flying."
rule
echo
echo "This Mac package has never been run on a Mac. By default it does a DRY RUN: it walks through the whole"
echo "start with recorded answers and needs no goggles. That is a real help to us: the report zip it makes"
echo "tells us what breaks on a Mac (issue #29). The live start is Windows-only for now (see READ-ME-FIRST.txt)."
echo

python3 -c 'import sys' > /dev/null 2>&1 || fail "python3 is missing. Open Terminal and run:  xcode-select --install   then start this again."
PYBIN=$(command -v python3)

ADB="$TOOLS/adb/platform-tools/adb"
if [ ! -x "$ADB" ]; then
  mkdir -p "$TOOLS/_downloads" || fail "cannot create $TOOLS"
  # shellcheck disable=SC2016
  read -r URL SUM BYTES < <("$PYBIN" -c 'import json,sys; d=json.load(open(sys.argv[1]))["adb_mac"]; print(d["url"], d["sha256"], d["bytes"])' "$HERE/tools.json")
  Z="$TOOLS/_downloads/platform-tools-darwin.zip"
  echo "Downloading adb from Google ($((BYTES / 1048576)) MB, once): $URL"
  curl -fsSL -o "$Z.part" "$URL" || { rm -f "$Z.part"; fail "the download failed; check your internet connection."; }
  GOT=$(shasum -a 256 "$Z.part" | cut -d' ' -f1)
  [ "$GOT" = "$SUM" ] || { rm -f "$Z.part"; fail "the downloaded file does not match the expected checksum (got ${GOT:0:12}, want ${SUM:0:12}); it was thrown away."; }
  mv "$Z.part" "$Z"; echo "Checksum OK."
  rm -rf "$TOOLS/adb.tmp"; mkdir -p "$TOOLS/adb.tmp" && unzip -q "$Z" -d "$TOOLS/adb.tmp" && rm -rf "$TOOLS/adb" && mv "$TOOLS/adb.tmp" "$TOOLS/adb" || fail "adb did not unpack."
  chmod +x "$ADB" 2> /dev/null
fi
[ -x "$ADB" ] || fail "adb was not found after unpacking."
echo "adb: $("$ADB" version 2> /dev/null | head -1)"

chmod +x "$HERE/shims/"* 2> /dev/null
export PATH="$HERE/shims:$PATH"          # sha256sum and timeout for macOS
export ANALOG_ADB="$ADB" ANALOG_PYTHON="$PYBIN"

if [ "${ANALOG_MAC_LIVE:-0}" = 1 ]; then
  rule
  echo "LIVE TRY ON A MAC (experimental). RISK NOTICE (full texts: SAFETY.md and DISCLAIMER.md):"
  echo " - Unofficial experiment, not made or supported by DJI. It changes the memory of your goggles and their radio."
  echo " - Switching the goggles off and on has brought mine back every time. I cannot promise it for yours."
  echo " - No warranty, your own risk, bench only, never to fly. It may affect your DJI warranty."
  echo " - It has never run on a Mac. It works only if your goggles are already in service mode with SELinux permissive."
  read -r -p "Type YES to accept the risk and go on, anything else to do the dry run only: " A
  if [ "$A" = YES ]; then
    export ANALOG_ONECLICK_CONSENT=yes
    bash "$HERE/oneclick_run.sh" start
    echo; read -r -p "Press Enter to close this window " _; exit 0
  fi
fi
echo "Dry run (no goggles needed):"
rule
bash "$HERE/oneclick_run.sh" start --dry
echo
echo "The dry run is finished. If it ended in 'RESTORED' above, the start logic works on your Mac."
echo "Please attach the report zip to issue #29 and tell us your macOS version."
read -r -p "Press Enter to close this window " _
