#!/usr/bin/env bash
# analog_menu.sh - Shramko Analog FPV Link v0.11.0-alpha: analog in the goggles' own menu, DJI Goggles 3, 01.00.1600.
# SPDX-License-Identifier: AGPL-3.0-or-later
#
#   bash analog_menu.sh status                     read-only: what of ours is on the goggles
#   bash analog_menu.sh try --accept-risk          Temporary: ANALOG in Select Aircraft until you switch the goggles off
#   bash analog_menu.sh end --accept-risk          end the Temporary now (switching the goggles off ends it too)
#   bash analog_menu.sh install --accept-risk      Permanent: ANALOG in Select Aircraft after every power-on
#   bash analog_menu.sh remove --accept-risk       back to stock, checked against the backup taken at install
#   bash analog_menu.sh boot-off --accept-risk     keep it installed, do not start it at power-on (boot-on: start again)
#   bash analog_menu.sh pause --accept-risk        Permanent: DJI's screen and O4 now; ANALOG comes back with resume
#   bash analog_menu.sh resume --accept-risk       start the paused Permanent again from this PC
#   bash analog_menu.sh usb-on --accept-risk       tinkerglass' own USB mode from the next power-on (usb-off: off again)
#
# Read README.md next to this file first. Charge the goggles to at least half before try, end, install and remove, and do
# not switch them off or unplug them while the program says KEEP THE GOGGLES ON.
#
# This file only finds Python 3.9 or newer and hands the whole command to analog_cli.py next to it. Every check is there.
# Env: ANALOG_PY (python), ANALOG_ADB (adb), ANALOG_GGL_SETUP (Goggles Link installer), ANALOG_LOCK, ANALOG_OUT.
[ $# -gt 0 ] || { sed -n 2,19p "$0"; exit 64; }
unset MSYS_NO_PATHCONV MSYS2_ARG_CONV_EXCL MSYS2_ENV_CONV_EXCL      # so Git Bash writes paths as Windows programs read them
CLI=$(cd "$(dirname "${BASH_SOURCE[0]}")" && { pwd -W 2>/dev/null || pwd; })/analog_cli.py
ARGS=("$@")
hand_over() {   # <python and its own arguments>: comes back only when that is no Python 3.9 or newer
  "$@" -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' > /dev/null 2>&1 || return 0
  exec "$@" -X utf8 -I "$CLI" "${ARGS[@]}"
}
if [ -n "${ANALOG_PY:-}" ]; then hand_over "$ANALOG_PY"; hand_over $ANALOG_PY; fi      # a path with blanks, or "py -3"
hand_over py -3
hand_over python3
hand_over python
echo "REFUSED: Python 3.9 or newer not found: install it from python.org, or set ANALOG_PY to python.exe"
exit 3
