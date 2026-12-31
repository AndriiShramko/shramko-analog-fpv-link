#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# g2_pipeline.sh - deploy and run the Shramko Analog FPV Link receive + display pipeline on a DJI Goggles 2
# whose Pigeon radio die has ALREADY been brought up for analog by its owner (OpenDJI's bench step, which this
# project does not ship or automate - see README.md and NOTICE.md). This script never flashes the die, never writes
# /system or /vendor, and never runs fastboot. On start it reads status, pushes our own built binaries to
# /data/local/tmp, and starts the decoder + on-die streamer + display mod. On stop it ends them AND removes every
# file it put on the goggles, so nothing of ours is left on /data storage.
#
# The deploy/stop steps mirror the non-flash sections of OpenDJI's sdr/g2_analog_start.sh (MIT, LAP87); the volatile
# die bring-up (the write of the modem-* staging partitions) is NOT here on purpose.
#
# Env: ADB_BIN=<adb executable> and SERIAL=<goggles serial> (required; passed as separate words so a path with
#      spaces still works), G2_BIN=<dir with our built binaries> (default: ./bin), ROUTE=sdr-view|video0,
#      STD=ntsc|pal|auto, FREQ=<MHz the die was brought up on>. STAGE_DIR / ODJI_DIR are fixed, not read from env.
# Usage: g2_pipeline.sh status | start | stop
set -euo pipefail

ADB_BIN="${ADB_BIN:?set ADB_BIN to the adb executable}"
SERIAL="${SERIAL:?set SERIAL to the goggles serial}"
ADB=("$ADB_BIN" -s "$SERIAL")                       # separate words: an adb path with spaces still works
HERE="$(cd "$(dirname "$0")" && pwd)"
G2_BIN="${G2_BIN:-$HERE/bin}"
# Fixed on-goggles paths. Not taken from the environment: a stray STAGE_DIR/ODJI_DIR would otherwise steer our
# root-shell writes and deletes. The vendored mods hard-code /data/local/tmp/odji anyway.
STAGE_DIR="/data/local/tmp"
ODJI_DIR="/data/local/tmp/odji"
ROUTE="${ROUTE:-sdr-view}"
STD="${STD:-ntsc}"
FREQ="${FREQ:-5806}"
MODE="${1:-status}"

adb_sh() { "${ADB[@]}" shell "ulimit -c 0; $*"; }

# Every file start may create on the goggles (removed whole on stop). Fixed names, no variables from outside.
ODJI_FILES="libodji_loader.so g2-fullscreen glasses.log analog.cmd analog.status pigeon-daemon.log \
sdr-canvas.shm display-hook.state display-hook.log sdr-view.log g2-video0.log"
ODJI_MODS="mod_display_hook.so mod_sdr_view.so mod_g2_video0.so"

find_pigeon_dev() {
    adb_sh 'for d in /sys/bus/usb/devices/*; do
        [ -f "$d/idVendor" ] || continue
        if [ "$(cat "$d/idVendor" 2>/dev/null)" = "2ca3" ] && [ "$(cat "$d/idProduct" 2>/dev/null)" = "5002" ]; then
            printf "/dev/bus/usb/%03d/%03d\n" "$(cat "$d/busnum")" "$(cat "$d/devnum")"; break
        fi
    done' | tr -d '\r\n'
}

print_status() {
    echo "=== Pigeon USB & ADB (2ca3:5002) ==="
    adb_sh 'for d in /sys/bus/usb/devices/*:1.*; do [ -f "$d/bInterfaceClass" ] || continue; \
        echo "$(basename "$d"): $(cat "$d/bInterfaceClass")"; done 2>/dev/null || true'
    echo "=== analog.status ==="
    adb_sh "cat $ODJI_DIR/analog.status 2>/dev/null || echo '(none)'"
    echo "=== pigeon-daemon.log (tail) ==="
    adb_sh "tail -n 10 $ODJI_DIR/pigeon-daemon.log 2>/dev/null || echo '(none)'"
}

if [ "$MODE" = "status" ]; then
    print_status
    exit 0
fi

if [ "$MODE" = "stop" ]; then
    DEV="$(find_pigeon_dev || true)"
    if [ -n "$DEV" ] && [ -f "$G2_BIN/pigeon_adb" ]; then     # existence, not -x: a pushed ELF has no exec bit on the PC
        echo "[1/4] stopping the on-die streamer and clearing the die's /tmp..."
        adb_sh "$STAGE_DIR/pigeon_adb $DEV 'touch /tmp/pigeon_stop; i=0; while [ \$i -lt 30 ]; do ps | grep -q \"[p]igeon_iq_tx\" || break; sleep 0.1; i=\$((i+1)); done; rm -f /tmp/tx.b64 /tmp/pigeon_iq_tx /tmp/iq_tx.log /tmp/pigeon_stop' 2>/dev/null || true"
    fi
    echo "[2/4] stopping the decoder daemon..."
    adb_sh "echo stop > $ODJI_DIR/analog.cmd 2>/dev/null || true; sleep 0.4; for p in \$(pidof pigeon_sdr_daemon 2>/dev/null); do kill -9 \$p 2>/dev/null || true; done"
    echo "[3/4] restarting stock dji_glasses (no analog mod)..."
    adb_sh "stop dji_glasses 2>/dev/null || true; pkill -x dji_glasses 2>/dev/null || true; setprop dji.glasses_service 0; sleep 0.5; setprop dji.glasses_service 1; start dji_glasses 2>/dev/null || true"
    echo "[4/4] removing every file we put on the goggles..."
    for f in $ODJI_MODS; do adb_sh "rm -f $ODJI_DIR/mods/$f"; done
    for f in $ODJI_FILES; do adb_sh "rm -f $ODJI_DIR/$f"; done
    adb_sh "rmdir $ODJI_DIR/mods 2>/dev/null || true; rmdir $ODJI_DIR 2>/dev/null || true"
    adb_sh "rm -f $STAGE_DIR/pigeon_adb $STAGE_DIR/pigeon_sdr_daemon"
    echo "Stopped and cleaned. Nothing of ours is left on /data; a power-off and on also returns the die to stock."
    exit 0
fi

# MODE == start: the die must already be analog-brought-up by its owner (OpenDJI). We only deploy + run.
for f in pigeon_adb pigeon_sdr_daemon pigeon_iq_tx libodji_loader.so mod_display_hook.so; do
    [ -f "$G2_BIN/$f" ] || { echo "ERROR: $G2_BIN/$f missing; run build.sh" >&2; exit 1; }
done
DEV="$(find_pigeon_dev)"
if [ -z "$DEV" ]; then
    echo "ERROR: the Pigeon analog die (2ca3:5002) is not on USB. Bring the die up for analog first with OpenDJI's" >&2
    echo "       own bench procedure on your own goggles (see README.md); this project does not flash the die." >&2
    exit 1
fi

echo "[1/4] deploying helpers to $STAGE_DIR and mods to $ODJI_DIR (route $ROUTE)..."
adb_sh "mkdir -p $ODJI_DIR/mods"
"${ADB[@]}" push "$G2_BIN/pigeon_adb" "$STAGE_DIR/pigeon_adb" >/dev/null
"${ADB[@]}" push "$G2_BIN/pigeon_sdr_daemon" "$STAGE_DIR/pigeon_sdr_daemon" >/dev/null
adb_sh "chmod 755 $STAGE_DIR/pigeon_adb $STAGE_DIR/pigeon_sdr_daemon"
"${ADB[@]}" push "$G2_BIN/libodji_loader.so" "$ODJI_DIR/libodji_loader.so" >/dev/null
"${ADB[@]}" push "$G2_BIN/mod_display_hook.so" "$ODJI_DIR/mods/mod_display_hook.so" >/dev/null
if [ "$ROUTE" = "video0" ] && [ -f "$G2_BIN/mod_g2_video0.so" ]; then
    "${ADB[@]}" push "$G2_BIN/mod_g2_video0.so" "$ODJI_DIR/mods/mod_g2_video0.so" >/dev/null
    adb_sh "rm -f $ODJI_DIR/mods/mod_sdr_view.so $ODJI_DIR/g2-fullscreen; chmod 755 $ODJI_DIR/mods/mod_display_hook.so $ODJI_DIR/mods/mod_g2_video0.so"
else
    "${ADB[@]}" push "$G2_BIN/mod_sdr_view.so" "$ODJI_DIR/mods/mod_sdr_view.so" >/dev/null
    adb_sh "rm -f $ODJI_DIR/mods/mod_g2_video0.so; touch $ODJI_DIR/g2-fullscreen; chmod 755 $ODJI_DIR/mods/mod_display_hook.so $ODJI_DIR/mods/mod_sdr_view.so"
fi

echo "[2/4] starting the decoder daemon..."
adb_sh "for p in \$(pidof pigeon_sdr_daemon 2>/dev/null); do kill -9 \$p 2>/dev/null || true; done"
adb_sh "$STAGE_DIR/pigeon_sdr_daemon -d --$STD --freq $FREQ $DEV"

echo "[3/4] starting the on-die streamer..."
B64="$(base64 -w0 "$G2_BIN/pigeon_iq_tx")"
adb_sh "$STAGE_DIR/pigeon_adb $DEV 'touch /tmp/pigeon_stop; sleep 0.4; rm -f /tmp/tx.b64 /tmp/pigeon_iq_tx /tmp/pigeon_stop /tmp/iq_tx.log'"
pos=0; len=${#B64}
while [ "$pos" -lt "$len" ]; do
    adb_sh "$STAGE_DIR/pigeon_adb $DEV 'printf %s ${B64:$pos:1600} >> /tmp/tx.b64'" >/dev/null
    pos=$((pos + 1600))
done
adb_sh "$STAGE_DIR/pigeon_adb $DEV 'busybox base64 -d /tmp/tx.b64 > /tmp/pigeon_iq_tx && chmod +x /tmp/pigeon_iq_tx && busybox nohup /tmp/pigeon_iq_tx 120 >/tmp/iq_tx.log 2>&1 </dev/null &'"

echo "[4/4] restarting dji_glasses with the analog display mod..."
adb_sh "setprop dji.glasses_service 0; stop dji_glasses 2>/dev/null || true; pkill -x dji_glasses 2>/dev/null || true; rm -f $ODJI_DIR/glasses.log; sleep 0.5; setsid env LD_PRELOAD=$ODJI_DIR/libodji_loader.so:$ODJI_DIR/mods/mod_display_hook.so ODJI_MODS_DIR=$ODJI_DIR/mods /system/bin/dji_glasses -g -f </dev/null >$ODJI_DIR/glasses.log 2>&1 &"
sleep 4
echo "started; checking status:"
print_status
