#!/bin/bash
# colour_replay.sh -- live-colour self-test on the goggles (colour lane, 12.12.2026), no drone, no radio state touched.
# A 15.36 MS/s recording (no pair average) is replayed in real time by daemon c1 into the rows shm; writer c1 draws it
# on VOP 0 (RIGHT eyepiece). Variants: grey (no --colour: also the backward check) and colour (--colour 1). The GoPro
# at that eyepiece records each variant; frames at 4, 8 and 12 s; daemon status (decoder ns per sample, row age) and
# the writer's final line per variant. Pattern of research/bars-2026-12-11/bars_replay.sh. Holds the goggles lock.
# Usage: bash colour-live/tools/colour_replay.sh [name=capture.ph:opts,comma,separated ...]
#   default: greyb / colb = synthetic 75 % colour bars (gen_bars_ph --full --cbars, 3 s), grey6 / col6 = recorded s8_6 (10.9 ms, looped)
# Knobs: CR_DIR (folder with the .ph files and SHA256SUMS.txt), CR_LOOP (default 6000), CR_W (writer seconds, 20),
#   CR_ADB, CR_DRY=1 (fake adb, no GoPro: PC test of the script only), CR_OUT, CR_VID, CR_LOCK.
set -u
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."          # colour-live/
ADB=${CR_ADB:-adb}; DRY=${CR_DRY:-0}; T=/data/local/tmp/odji; P=$T/plane4
CAM=${CR_CAM:-}; HOST=${CR_HOST:-}   # GoPro over USB: camera and PC address (empty = no video)
DM=daemon_s2_sdr_daemon_c1; DM_HOST=bin/daemon_s2_sdr_daemon_c1   # bash source/rebuild.sh bin
WB=sdr_plane_out_c1; WB_HOST=bin/sdr_plane_out_c1
D=${CR_DIR:-ph}; LOOP=${CR_LOOP:-6000}; WS=${CR_W:-20}
O=${CR_OUT:-runs}/colour_$(date +%H%M%S); VID=${CR_VID:-runs/video-$(date +%F)}; mkdir -p "$O" "$VID"
VARS=${*:-greyb=cbars_full.ph: colb=cbars_full.ph:--colour,1 grey6=s8_6_15m36.ph: col6=s8_6_15m36.ph:--colour,1}
LOCK=${CR_LOCK:-.goggles-lock}; HAVE=0
A() { "$ADB" "$@"; }
say() { echo "$(date +%T) $*" | tee -a "$O/log.txt"; }
gp() { if [ "$DRY" = 1 ] || [ -z "$CAM" ]; then echo -; return; fi; curl -s -m 5 -o /dev/null -w '%{http_code}' "http://$CAM:8080$1"; }
dsha() { A shell "sha256sum $1 2>/dev/null" | tr -d '\r' | cut -c1-16; }
hsha() { sha256sum "$1" | cut -c1-16; }
on_exit() { local rc=$?; trap - EXIT INT TERM
  A shell "pkill -f $DM; pkill -f $WB; rm -f $T/colr_*.ph $T/colr_st.txt $T/$DM $P/$WB" > /dev/null 2>&1
  gp /gopro/camera/stream/stop > /dev/null; gp /gopro/webcam/exit > /dev/null
  [ "$HAVE" = 1 ] && { rm -f "$LOCK/owner"; rmdir "$LOCK" 2>/dev/null; }
  say "COLOUR-REPLAY-DONE rc=$rc (out $O, clips $VID)"; }
for f in "$DM_HOST" "$WB_HOST" "$D/SHA256SUMS.txt"; do [ -f "$f" ] || { echo "missing $f (build: bash source/rebuild.sh bin; captures: README.md)"; exit 1; }; done
(cd "$D" && sha256sum -c --quiet SHA256SUMS.txt) || { echo "captures differ from $D/SHA256SUMS.txt"; exit 1; }
t0=$SECONDS
until mkdir "$LOCK" 2>/dev/null; do [ $((SECONDS - t0)) -gt 1200 ] && { echo "lock busy: $(cat $LOCK/owner 2>/dev/null)"; exit 3; }; sleep 20; done
echo "colour replay (recordings, no drone, no radio), $(date '+%F %T')" > "$LOCK/owner"; HAVE=1
trap on_exit EXIT; trap 'exit 130' INT TERM
A shell "pidof dji_glasses" > /dev/null || { say "STOP: no adb / dji_glasses"; exit 1; }
GP0=$(A shell pidof dji_glasses | tr -d '\r')
CORES0=$(A shell "ls /blackbox/system/coredump/ 2>/dev/null | wc -l" | tr -d '\r')
fr=$(A shell "df /data | tail -1" | tr -d '\r' | awk '{ print $4 }')
[ "${fr:-0}" -gt 60000 ] 2>/dev/null || { say "STOP: /data free ${fr:-?} KB < 60000 KB"; exit 1; }
A shell "mkdir -p $P" > /dev/null 2>&1
A push "$DM_HOST" $T/$DM > /dev/null 2>&1 && A push "$WB_HOST" $P/$WB > /dev/null 2>&1 && A shell "chmod 755 $T/$DM $P/$WB" ||
  { say "STOP: push of the binaries failed"; exit 1; }
[ "$(dsha $T/$DM)" = "$(hsha "$DM_HOST")" ] && [ "$(dsha $P/$WB)" = "$(hsha "$WB_HOST")" ] || { say "STOP: sha mismatch after push"; exit 1; }
A shell "cat /proc/display/timing" > "$O/display_timing.txt" 2>&1
say "start: $DM $(hsha "$DM_HOST") | $WB $(hsha "$WB_HOST") | dji_glasses $GP0 | crash dumps $CORES0 | timing in $O/display_timing.txt"
CUR=""
for e in $VARS; do
  n=${e%%=*}; r=${e#*=}; ph=${r%%:*}; xo=$(echo "${r#*:}" | tr ',' ' ')
  [ -f "$D/$ph" ] || { say "$n: no $D/$ph: skipped"; continue; }
  if [ "$CUR" != "$ph" ]; then
    A shell "rm -f $T/colr_*.ph" > /dev/null 2>&1
    A push "$D/$ph" $T/colr_$ph > /dev/null 2>&1 || { say "STOP: push $ph failed"; exit 1; }
    CUR=$ph
  fi
  clip="$VID/colour_${n}_$(date +%H%M%S).mkv"
  hc=$(gp "/gopro/camera/stream/start?port=8554"); [ "$hc" = 200 ] || { sleep 2; hc=$(gp "/gopro/camera/stream/start?port=8554"); }
  NV=$DRY; [ -z "$CAM" ] && NV=1
  [ "$NV" = 1 ] && fp=0 || ( timeout $((WS + 12)) ffmpeg -hide_banner -loglevel error -y -analyzeduration 8M -probesize 20M \
      -i "udp://$HOST:8554?overrun_nonfatal=1&fifo_size=50000000&timeout=8000000" -t $((WS + 4)) -an -c:v libx264 -preset ultrafast -crf 20 -f matroska "$clip" > "$O/ff_$n.log" 2>&1 ) &
  [ "$NV" = 1 ] || fp=$!
  A shell "ulimit -c 0; cd $T && timeout $((WS + 40)) ./$DM --replay $T/colr_$ph --realtime --loop $LOOP --seconds $((WS + 4)) --status $T/colr_st.txt --shm /tmp/odji_rows.shm $xo; echo rc=\$?" > "$O/d_$n.txt" 2>&1 &
  dp=$!; sleep 2
  A shell "ulimit -c 0; cd $P && ./$WB --shm --fsync --seconds $WS; echo rc=\$?" > "$O/w_$n.txt" 2>&1
  A shell "top -b -n 1 | head -20" > "$O/top_$n.txt" 2>&1
  wait $dp; A shell "pkill -f $DM" > /dev/null 2>&1; [ "$NV" = 1 ] || wait $fp
  A shell "cat $T/colr_st.txt; rm -f $T/colr_st.txt" > "$O/st_$n.txt" 2>&1
  gp /gopro/camera/stream/stop > /dev/null; gp /gopro/webcam/exit > /dev/null
  [ "$NV" = 1 ] && echo none > "$O/probe_$n.txt" || ffprobe -v error -show_entries format=duration -of csv=p=0 "$clip" > "$O/probe_$n.txt" 2>&1
  [ "$NV" = 1 ] || for s in 4 8 12 16; do ffmpeg -hide_banner -loglevel error -y -ss $s -i "$clip" -frames:v 1 "$O/${n}_s$s.png" 2>/dev/null; done
  dk() { grep -E "^$1=" "$O/st_$n.txt" | tail -1 | tr -d '\r'; }
  say "$n ($ph $xo): GoPro $hc clip $(tr -d '\r' < "$O/probe_$n.txt")s | daemon $(dk fs_hz) $(dk colour) $(dk colour_rows) $(dk lines) $(dk fields) $(dk dec_ns_per_sample_x100) $(dk x_realtime_x100) $(dk age_p50_us) $(dk age_p99_us) $(dk drop_records) $(grep -E '^rc=' "$O/d_$n.txt" | tr -d '\r') | writer $(grep -E 'fsync\[final\]|^rc=' "$O/w_$n.txt" | tr -d '\r' | cut -c1-240 | tr '\n' ' ')"
  A shell "pidof dji_glasses" | tr -d '\r' | grep -qx "$GP0" || { say "STOP: dji_glasses pid changed (was $GP0)"; exit 1; }
  sleep 2
done
say "end: dji_glasses $(A shell pidof dji_glasses | tr -d '\r') (was $GP0) | crash dumps $(A shell "ls /blackbox/system/coredump/ 2>/dev/null | wc -l" | tr -d '\r') (was $CORES0)"
