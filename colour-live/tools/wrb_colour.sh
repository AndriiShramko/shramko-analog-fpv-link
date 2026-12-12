#!/bin/bash
# wrb_colour.sh -- colour lane (12.12.2026): while daemon c1 (--colour 1, replay of the synthetic bars) and writer c1
# show colour on VOP 0, dump through /proc/display/testcmd (a) plane 4 = our NV12 buffer as the display holds it and
# (b) plane 7 = the composed VOP output (BGRx 1920x1080; valid only while DJI's writeback feeds it: the status of
# /proc/display/plane is saved next to it). The dumps show where the display puts our chroma relative to our luma.
# No radio, no drone, volatile files only, holds the goggles lock. Writer pattern of sdr_plane_out wrb_dump().
# usage: bash colour-live/tools/wrb_colour.sh
set -u
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."          # colour-live/
ADB=${CR_ADB:-adb}; T=/data/local/tmp/odji; P=$T/plane4
DM=daemon_s2_sdr_daemon_c1; DM_HOST=bin/daemon_s2_sdr_daemon_c1   # bash source/rebuild.sh bin
WB=sdr_plane_out_c1; WB_HOST=bin/sdr_plane_out_c1
D=${CR_DIR:-ph}; PH=cbars_full.ph
O=${CR_OUT:-runs}/wrb_$(date +%H%M%S); mkdir -p "$O"
LOCK=${CR_LOCK:-.goggles-lock}; HAVE=0
A() { "$ADB" "$@"; }
on_exit() { local rc=$?; trap - EXIT INT TERM
  A shell "pkill -f $DM; pkill -f $WB; rm -f $T/colr_*.ph $T/colr_st.txt $T/$DM $P/$WB $T/colr_wrb7.bin $T/colr_p4.bin" > /dev/null 2>&1
  [ "$HAVE" = 1 ] && { rm -f "$LOCK/owner"; rmdir "$LOCK" 2>/dev/null; }
  echo "WRB-COLOUR-DONE rc=$rc (out $O)"; }
mkdir "$LOCK" 2>/dev/null || { echo "lock busy: $(cat $LOCK/owner 2>/dev/null)"; exit 3; }
echo "colour writeback dump (replay, no radio), $(date '+%F %T')" > "$LOCK/owner"; HAVE=1
trap on_exit EXIT; trap 'exit 130' INT TERM
GP0=$(A shell pidof dji_glasses | tr -d '\r'); [ -n "$GP0" ] || { echo "STOP: no dji_glasses"; exit 1; }
C0=$(A shell "ls /blackbox/system/coredump/ 2>/dev/null | wc -l" | tr -d '\r')
A shell "mkdir -p $P" > /dev/null 2>&1
A push "$DM_HOST" $T/$DM > /dev/null 2>&1 && A push "$WB_HOST" $P/$WB > /dev/null 2>&1 && A push "$D/$PH" $T/colr_$PH > /dev/null 2>&1 &&
  A shell "chmod 755 $T/$DM $P/$WB" || { echo "STOP: push"; exit 1; }
[ "$(A shell "sha256sum $T/$DM" | tr -d '\r' | cut -c1-16)" = "$(sha256sum "$DM_HOST" | cut -c1-16)" ] &&
  [ "$(A shell "sha256sum $P/$WB" | tr -d '\r' | cut -c1-16)" = "$(sha256sum "$WB_HOST" | cut -c1-16)" ] || { echo "STOP: sha"; exit 1; }
A shell "ulimit -c 0; cd $T && ./$DM --replay $T/colr_$PH --realtime --loop 100 --seconds 16 --status $T/colr_st.txt --shm /tmp/odji_rows.shm --colour 1; echo rc=\$?" > "$O/d.txt" 2>&1 &
dp=$!; sleep 2
A shell "ulimit -c 0; cd $P && ./$WB --shm --fsync --seconds 12; echo rc=\$?" > "$O/w.txt" 2>&1 &
wp=$!; sleep 6
A shell "cat /proc/display/plane" > "$O/plane_status.txt" 2>&1
A shell "ulimit -c 0; echo 'dumpframe,vop=0,plane=4,num=1,path=$T/colr_p4.bin' > /proc/display/testcmd; sleep 1; echo 'dumpframe,vop=0,plane=7,num=1,path=$T/colr_wrb7.bin' > /proc/display/testcmd; sleep 1; ls -l $T/colr_p4.bin $T/colr_wrb7.bin" > "$O/dump_ls.txt" 2>&1
wait $wp; wait $dp
A pull $T/colr_p4.bin "$O/p4.bin" > /dev/null 2>&1; A pull $T/colr_wrb7.bin "$O/wrb7.bin" > /dev/null 2>&1
echo "dumps: $(tr -d '\r' < "$O/dump_ls.txt" | tr '\n' ' ')"
echo "writer: $(grep -E 'first frame|fsync\[final\]|^rc=' "$O/w.txt" | tr -d '\r' | cut -c1-160 | tr '\n' ' ')"
echo "dji_glasses $(A shell pidof dji_glasses | tr -d '\r') (was $GP0) | crash dumps $(A shell "ls /blackbox/system/coredump/ 2>/dev/null | wc -l" | tr -d '\r') (was $C0)"
