#!/usr/bin/env bash
# analog_start.sh - Shramko Analog FPV Link v0.3.1-alpha: analog 5.8 GHz FPV picture on DJI Goggles 3 (fw 01.00.1400).
# SPDX-License-Identifier: AGPL-3.0-or-later. Bench and research use only, never in flight. Read README.md, SAFETY.md
# and DISCLAIMER.md first. A live start needs --accept-risk (or ANALOG_ACCEPT_RISK=1); without it nothing is done.
# Usage (Windows PC, Git Bash, goggles on USB, drone camera and video transmitter switched on):
#   bash analog_start.sh --accept-risk      scan all channels, tune to the strongest, live until Ctrl-C
#   bash analog_start.sh --channel R1       no scan: band letter + number (A B E F R L D U O H X, as the scan names them)
#   bash analog_start.sh --freq 5658        no scan: a frequency from the same table (MHz)
#   bash analog_start.sh --minutes 3        stop by itself after 3 minutes
#   bash analog_start.sh --gain 3           RX gain index 0..13 (default 0 = the clean picture; 12 = the stock value)
#   bash analog_start.sh --gain stock       leave the receiver gain as DJI set it (nothing written)
#   bash analog_start.sh --ring old         test only: v0.2's sample ring (hook r9, fmask=1): shows the rolling wave
#   bash analog_start.sh --writer front     test only: v0.2's writer mode (draws into the shown buffer): shows a tear
#   bash analog_start.sh --dry              no goggles needed: prints every adb command, answers with real goggles output
# Defaults: --ring c (ring C, hook r13, daemon r13gw flags 336281737 = TM, fmask=0 dec7=64) and --writer fsync.
# Env: ANALOG_ADB (adb.exe, default: adb on PATH), ANALOG_GGL_SETUP (ShramkoGogglesLink-Setup-1.6.6.exe, default in
#   Downloads), ANALOG_OUT (output folder), ANALOG_LOCK (lock folder), ANALOG_PYTHON (python 3), ANALOG_DBM (scan
#   threshold, -55), ANALOG_CHUNK_S (stats piece, 120 live s), ANALOG_SPAN_S (one daemon + writer run, 1800 s),
#   ANALOG_ACCEPT_RISK=1 (= --accept-risk; an AI agent only after its human has read the notice and said yes).
# On exit, Ctrl-C or any error the exit trap ALWAYS restores: RX gain back to stock (read-back 22/22), plain bring-up
# (mute-lock words back to STOCK), restore x3, fast 0, video plane off. If the window was closed hard, run analog_stop.sh.
# After a session switch the goggles off and on before you use them with a DJI drone.
MINUTES=0; CHAN=""; FREQ=""; ACCEPT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --accept-risk) ACCEPT=1;;
    --dry) export ANALOG_DRY=1;;
    --channel) CHAN=$(echo "${2:-}" | tr 'a-z' 'A-Z'); shift;;
    --freq) FREQ=${2:-}; shift;;
    --minutes) MINUTES=${2:-0}; shift;;
    --chunk) export ANALOG_CHUNK_S=${2:-120}; shift;;
    --gain) export ANALOG_GAIN=${2:-}; shift;;
    --ring) export ANALOG_RING=${2:-}; shift;;
    --writer) export ANALOG_WRITER=${2:-}; shift;;
    -h|--help) sed -n 2,23p "$0"; exit 0;;
    *) echo "unknown argument $1 (see: bash analog_start.sh --help)"; exit 64;;
  esac; shift
done
# The risk gate: before analog_common.sh is read, before any output folder, lock, adb call or Goggles Link start.
if [ "${ANALOG_DRY:-0}" != 1 ] && [ "$ACCEPT" != 1 ] && [ "${ANALOG_ACCEPT_RISK:-0}" != 1 ]; then
  cat << 'RISK_NOTICE_END'
RISK NOTICE - read SAFETY.md and DISCLAIMER.md (in this folder)

Shramko Analog FPV Link is an unofficial experiment, not made or supported by DJI. While it runs it changes the
memory of your goggles and their radio, and it copies programs to /data/local/tmp. I designed it so that switching
the goggles off and on brings them back, but I cannot promise it. No warranty. You use it at your own risk, and as
far as the law allows I am not liable for damage or loss. It may affect your DJI warranty. Bench use only, never to
fly. Your transmitter and your local radio and drone rules are your responsibility.

If you accept this, start with:   bash analog_start.sh --accept-risk
(or set ANALOG_ACCEPT_RISK=1; an AI agent may do so only after its human has read this and said yes)
RISK_NOTICE_END
  exit 2
fi
. "$(dirname "$0")/analog_common.sh"
case "$MINUTES" in ''|*[!0-9]*) echo "--minutes needs a whole number"; exit 64;; esac
case "$CHUNK" in ''|*[!0-9]*) echo "--chunk needs a whole number of seconds"; exit 64;; esac
[ "$CHUNK" -ge 10 ] && [ "$CHUNK" -le 3000 ] || { echo "--chunk: 10 to 3000 s"; exit 64; }
case "$SPAN" in ''|*[!0-9]*) echo "ANALOG_SPAN_S needs a whole number of seconds"; exit 64;; esac
[ "$SPAN" -ge 60 ] && [ "$SPAN" -le 3600 ] || { echo "ANALOG_SPAN_S: 60 to 3600 s (the writer's limit)"; exit 64; }
case "$GAIN" in stock) ;; ''|*[!0-9]*) echo "--gain needs 0..13 or stock"; exit 64;;
  *) GAIN=$((10#$GAIN)); [ "$GAIN" -le 13 ] || { echo "--gain needs 0..13 or stock"; exit 64; };; esac

# The 68 channels the receiver scans (copied from the window 2 scan output); --channel and --freq must be one of them.
TABLE="A1=5865 A2=5845 A3=5825 A4=5805 A5=5785 A6=5765 A7=5745 A8=5725 B1=5733 B2=5752 B3=5771 B4=5790 B5=5809 B6=5828
B7=5847 B8=5866 E1=5705 E2=5685 E3=5665 E4=5645 E5=5885 E6=5905 E7=5925 E8=5945 F1=5740 F2=5760 F3=5780 F4=5800 F5=5820
F6=5840 F7=5860 F8=5880 R1=5658 R2=5695 R3=5732 R4=5769 R5=5806 R6=5843 R7=5880 R8=5917 L5=5493 L6=5533 L7=5573 L8=5613
D4=5473 D5=5510 D6=5547 D7=5584 D8=5621 U8=5486 O1=5474 O2=5492 O3=5510 O4=5528 O5=5546 O6=5564 O7=5582 O8=5600 H1=5653
H2=5703 H3=5753 H4=5803 H5=5853 H6=5903 H7=5953 X6=5140 X7=5170 X8=5200"
if [ -n "$CHAN" ]; then F=$(echo $TABLE | tr ' ' '\n' | grep "^$CHAN=" | cut -d= -f2)
  [ -n "$F" ] || { echo "--channel $CHAN is not in the receiver's table: $(echo $TABLE | tr '\n' ' ')"; exit 64; }; CH=$CHAN
elif [ -n "$FREQ" ]; then CH=$(echo $TABLE | tr ' ' '\n' | grep "=$FREQ$" | head -1 | cut -d= -f1)
  [ -n "$CH" ] || { echo "--freq $FREQ is not in the receiver's table (MHz): $(echo $TABLE | tr '\n' ' ')"; exit 64; }; F=$FREQ
fi

if dry; then out_dir -dry; else out_dir ""; fi

on_exit() {
  local rc=$?
  trap '' INT TERM
  for j in $(jobs -p); do kill "$j" 2> /dev/null; done
  if [ "$TOUCHED" = 1 ] && [ "$CLEAN" != 1 ]; then
    echo "$(date +%T) == restoring (exit rc=$rc at: $STAGE), about a minute: do not unplug, do not press Ctrl-C again"
    restore_all exit
  fi
  free_lock
  sum "end: $(date '+%F %T'), exit rc=$rc at: $STAGE"
  echo "Summary: $SUM  (attach it with the status lines to an issue: see README.md, 'Report your result')"
}
trap on_exit EXIT
trap 'exit 130' INT TERM

status_lines() { # $1 daemon output: one status line per new "live" second
  local n; n=$(grep -c '^live ' "$1" 2> /dev/null); n=${n:-0}
  [ "$n" -gt "$SHOWN" ] || return 0
  grep '^live ' "$1" | tr -d '\r' | sed -n "$((SHOWN + 1)),${n}p" | awk -v t="$(date +%T)" -v ch="$CH" -v f="$F" '
    { delete v; for (i = 2; i <= NF; i++) { split($i, kv, "="); v[kv[1]] = kv[2] }
      printf "%s live %s %s MHz | std %s | lines/s %s | rows %s %% | listen %s %% | coverage %s %% | foreign %s %% | antenna %s\n",
        t, ch, f, v["std"], v["lines_s"], v["rows"], v["listen"], v["cov"], v["foreign"], (v["laneA"] + 0 >= v["laneB"] + 0 ? "A" : "B") }' | tee -a "$O/status.txt"
  if [ "$RING" = c ] && [ "$FOREIGN_SAID" = 0 ] && grep '^live ' "$1" | sed -n "$((SHOWN + 1)),${n}p" | grep -qE 'foreign=(0*[1-9]|0*\.[0-9]*[1-9])'; then
    FOREIGN_SAID=1; sum "!!! ring C reads foreign records ($(grep '^live ' "$1" | sed -n "$((SHOWN + 1)),${n}p" | grep -oE 'foreign=[0-9.]+' | tail -1)): the old ring is read (hook not r13?), expect the rolling wave"; fi
  SHOWN=$n; }
chunk_stats() { # $1 label, $2 daemon output -> one summary line
  awk -v L="$1" '
    BEGIN { rc = "running" }
    /^live / { n++; for (i = 2; i <= NF; i++) { split($i, kv, "="); k = kv[1]; x = kv[2]
        if (k == "lines_s") { ls += x; if (n == 1 || x + 0 < lmin) lmin = x + 0 }
        else if (k == "listen") { if (n == 1 || x + 0 < lnmin) lnmin = x + 0 }
        else if (k == "rows") rs += x
        else if (k == "cov") cs += x
        else if (k == "foreign") { if (x + 0 > fmax) fmax = x + 0 }
        else if (k == "std") stdc[x]++ } }
    /m7_trailer/ { if (match($0, /covered_pct=[0-9.]+/)) cov = substr($0, RSTART + 12, RLENGTH - 12) }
    /^rc=/ { rc = $0 }
    END { if (n == 0) { printf "  %s: no live seconds (%s)\n", L, rc; exit }
      best = ""; bn = 0; for (s in stdc) if (stdc[s] > bn) { bn = stdc[s]; best = s }
      printf "  %s: %d live s, std %s, lines/s mean %.0f min %d, rows mean %.1f %%, listen min %.1f %%, coverage mean %.1f %% (M7 %s %%), foreign max %.1f %%, daemon %s\n",
        L, n, best, ls / n, lmin, rs / n, lnmin, cs / n, cov, fmax, rc }' "$2" | tr -d '\r' | tee -a "$SUM"; }
vtx_probe() { # $1 label: 3 s daemon on $F (it also tunes the radio to $F) -> LINES = video lines decoded
  A shell "ulimit -c 0; cd $T && timeout 20 $D --stream ant=0xc flags=$DF freq=$F $DOPT --seconds 3; echo rc=\$?" > "$O/d_$1.txt" 2>&1
  LINES=$(grep -oE '^lines=[0-9]+' "$O/d_$1.txt" | head -1 | cut -d= -f2); }
scan() { # up to 90 s: all 68 channels; CANDS = up to 3 strongest above $DBM
  local t0=$SECONDS k=0
  while :; do k=$((k + 1))
    A shell "ulimit -c 0; cd $T && rm -f scan-results.txt; timeout 60 $D --scan-once all > /dev/null 2>&1; cat scan-results.txt" 2>&1 | tr -d '\r' > "$O/scan_$k.txt"
    CANDS=$(grep -E '^[A-Z] [0-9] ' "$O/scan_$k.txt" | sort -k6 -n -r | awk -v t="$DBM" '$6 > t' | head -3)
    sum "scan $k: $(grep -cE '^[A-Z] [0-9] ' "$O/scan_$k.txt") channels; strongest: $(grep -E '^[A-Z] [0-9] ' "$O/scan_$k.txt" | sort -k6 -n -r | head -3 | awk '{ printf "%s%s %s MHz %s dBm; ", $1, $2, $3, $6 }')"
    [ -n "$CANDS" ] && return 0
    { [ $((SECONDS - t0)) -ge 90 ] || dry; } && return 1
    say "no channel above $DBM dBm yet: is the video transmitter on? scanning again"; zz 2
  done; }
# Why pieces: up to v0.3 the daemon and the writer were started anew every CHUNK s, so (1) each piece printed its own
# summary line, (2) a writer failure stopped the run at the piece end, (3) the link was pinged between pieces and
# (4) both programs on the goggles always end by themselves (--seconds, timeout) even if the PC goes away. The restart
# cost 3-4 s of black picture every 2 minutes. v0.3.1: one daemon + writer run per SPAN (default 1800 s; --minutes N
# makes it N*60 s); the piece lines are cut from the daemon's own "live" seconds every CHUNK of them while it runs, a
# writer that ends early stops the run at once, the ping follows each span, and the programs still end by themselves.
piece_out() { # $1 piece number, $2 first and $3 last live second of the daemon output $4 (writer output $5)
  local s="$O/piece_$1.txt"
  { grep '^live ' "$4" | sed -n "$2,$3p"; [ -n "${6:-}" ] && grep -E 'm7_trailer|^rc=' "$4"; } > "$s"
  chunk_stats "piece $1" "$s"
  [ "$1" = 1 ] && sum "  writer: $(grep -oE 'mode shm[+a-z]*' "$5" | head -1 | tr -d '\r') | $(grep -oE 'panel: vop [0-9]+ active mode [0-9.]+ Hz' "$5" | head -1 | tr -d '\r') | $(grep -oE 'gui-hide: [^(]*' "$5" | head -1 | tr -d '\r')"
  [ "$WRITER" = fsync ] && sum "  writer $(grep -aoE 'fsync\[[a-z0-9]+\]: .*' "$5" | tail -1 | tr -d '\r' | cut -c1-150)"
  return 0; }
writer_dead() { # $1 writer output: the writer ended without rc=0 -> NO PICTURE, stop now
  grep -q '^rc=0' "$1" && return 0
  sum "!!! writer $(grep -E '^rc=' "$1" | tail -1 | tr -d '\r'): NO PICTURE ($(grep -E 'hal|usage|error' "$1" | head -1 | tr -d '\r' | cut -c1-100))"; exit 1; }
live_span() { # $1 span number, $2 seconds: ONE daemon (rows into shared memory) + ONE writer (VIDEO0 plane, VOP 0)
  local f="$O/live_s$1.txt" wf="$O/writer_s$1.txt" dp wp n
  SHOWN=0; STAGE="live span $1 (piece $((K + 1)))"
  sum "  live span $1: one daemon + writer run of $2 s, no restart inside it; a stats line every $CHUNK live s"
  A shell "ulimit -c 0; cd $T && timeout $(($2 + 20)) $D --stream ant=0xc flags=$DF freq=$F $DOPT --seconds $(($2 + 2)); echo rc=\$?" > "$f" 2>&1 &
  dp=$!; zz 1
  A shell "ulimit -c 0; cd $P && ./sdr_plane_out --shm --$WRITER --ruler --seconds $2; echo rc=\$?" > "$wf" 2>&1 &
  wp=$!; local from=1
  while kill -0 $dp 2> /dev/null || kill -0 $wp 2> /dev/null; do
    status_lines "$f"
    n=$(grep -c '^live ' "$f" 2> /dev/null); n=${n:-0}
    while [ "$n" -ge $((from + CHUNK - 1)) ]; do K=$((K + 1)); piece_out $K $from $((from + CHUNK - 1)) "$f" "$wf"; from=$((from + CHUNK)); STAGE="live span $1 (piece $((K + 1)))"; done
    kill -0 $wp 2> /dev/null || writer_dead "$wf"
    if [ "$MINUTES" -gt 0 ] && [ $((SECONDS - LIVE_T0)) -ge $((MINUTES * 60)) ]; then say "--minutes $MINUTES reached"; STAGE="time up"; exit 0; fi
    zz 1; done
  wait $dp $wp 2> /dev/null; status_lines "$f"
  n=$(grep -c '^live ' "$f" 2> /dev/null); n=${n:-0}
  while [ "$n" -ge $((from + CHUNK - 1)) ]; do K=$((K + 1)); piece_out $K $from $((from + CHUNK - 1)) "$f" "$wf"; from=$((from + CHUNK)); done
  if [ "$n" -ge "$from" ] || [ "$K" = 0 ]; then K=$((K + 1)); piece_out $K $from "$n" "$f" "$wf" end; fi
  writer_dead "$wf"
  must "live span $1"; }

sum "== Shramko Analog FPV Link $VERSION start -> $O$(dry && echo ' [DRY]')"
STAGE=preflight
echo "  host: $(uname -s), bash $BASH_VERSION, python: $("$PY" --version 2>&1 | head -1)"
host_gate
dry || [ -n "$ADB" ] || refuse "adb not found: install Android platform-tools or set ANALOG_ADB to adb.exe"
take_lock start
dry || { hf=$(df -Pk "$O" 2> /dev/null | awk 'NR == 2 { print $4 }'); [ "${hf:-0}" -ge 102400 ] || refuse "less than 100 MB free on the PC for $O"; }
service_mode start
selinux_step
fw_gate
PID0=$(A shell pidof dji_glasses | tr -d '\r'); CORE0=$(A shell 'ls /blackbox/system/coredump/ | wc -l' | tr -d '\r ')
df0=$(A shell 'df /data | tail -1' | tr -d '\r')
sum "goggles: dji_glasses $PID0, crash dumps $CORE0, /data: $(echo "$df0" | tr -s ' ')"
[ "$(echo "$df0" | awk '{ print $4 + 0 }')" -ge 51200 ] || refuse "less than 50 MB free on the goggles' /data"

STAGE="install"
A shell "mkdir -p $P" > /dev/null 2>&1
gate_dev $T/daemon_s2_sdr_daemon_r13gw e68c43044c316880 "$BIN/daemon_s2_sdr_daemon_r13gw"   # r12 + GAPW (dec7=64)
gate_dev $T/s2_usb3_ctl_b9 411790f75e0a34de "$BIN/s2_usb3_ctl_b9"   # the restore's CLI (hook r9), both rings
[ "$RING" = c ] && gate_dev $T/s2_usb3_ctl_b13 79c23d38f90594e5 "$BIN/s2_usb3_ctl_b13"   # ring C: the CLI of hook r13
gate_dev $P/sdr_plane_out 366476f0805ee5f5 "$BIN/sdr_plane_out"   # 4fb156e: --fsync (and v0.2's --front)
sum "path: ring $([ "$RING" = c ] && echo "C (hook r13 3e8b6c1b + CLI b13 79c23d38)" || echo "old (hook r9 de231250 + CLI b9 411790f7; test only, rolling wave)") | daemon r13gw flags=$DF $DOPT ant=0xc | writer --$WRITER$([ "$WRITER" = front ] && echo ' (test only, tear)')"
gate_dev /data/local/tmp/die_probe ec683392968ba1d5 "$BIN/die_probe"

STAGE="bring-up"; WANT=1; ready=0     # mute-lock bring-up; the arm lottery: up to $MAXBU bring-ups until GOOD
MAXBU=6; BU_T0=$SECONDS                # v0.3 hw1 (11.12.2026): BAD 52.3 %, BAD 52.4 %, GOOD 93.7 % (about 47 s per try)
while [ $NB -lt $MAXBU ]; do
  if cycle "b$((NB + 1))"; then ready=1; [ "$ARM" = GOOD ] && break
    sum "arm $ARM on bring-up $NB of max $MAXBU ($((SECONDS - BU_T0)) s so far): the capture is in its bad state at random (the arm lottery)$([ $NB -lt $MAXBU ] && echo '; one more bring-up, about 45 s')"
  else ready=0; sum "bring-up $NB of max $MAXBU not ready (no PONG or fast failed; $((SECONDS - BU_T0)) s so far)"; fi
done
[ $ready = 1 ] || { sum "STOP: no working bring-up in $NB tries ($((SECONDS - BU_T0)) s); stop and start again"; exit 1; }
[ "$ARM" = NOSTART ] && { sum "STOP: the capture does not start (arm NOSTART after $NB bring-ups, $((SECONDS - BU_T0)) s); stop and start again"; exit 1; }
[ "$ARM" = GOOD ] || { sum "STOP: arm $ARM after all $NB bring-ups ($((SECONDS - BU_T0)) s): the picture would lose many lines. Stop and start again for a new try (power the goggles off and on if it repeats)"; exit 1; }
sum "radio ready: mute-lock $(onoff $ML), arm GOOD after $NB bring-up(s) in $((SECONDS - BU_T0)) s"

if [ -z "$F" ]; then
  STAGE="scan"; arm0=$ARM
  scan || { sum "NO TRANSMITTER: no channel above $DBM dBm in 90 s"; exit 2; }
  must "scan"; arm_check after_scan
  if [ "$arm0" = GOOD ] && [ "$ARM" != GOOD ]; then sum "the scan broke the arm state: one repair bring-up"; cycle repair || exit 1; fi
  STAGE="tune"
  while read -r b n fq rest <&4; do      # fd 4: adb shell inside the loop must not eat the list
    [ -n "$fq" ] || continue
    F=$fq; CH=$b$n; vtx_probe "tune_$CH"; sum "  tune $CH $F MHz: ${LINES:-0} video lines in 3 s"
    [ "${LINES:-0}" -gt 2000 ] 2> /dev/null && break; F=""
  done 4<<< "$CANDS"
  [ -n "$F" ] || { sum "NO VIDEO on the strongest channels (lines <= 2000 in 3 s): is the camera an analog PAL/NTSC one?"; exit 2; }
else
  STAGE="tune"; vtx_probe "tune_$CH"; sum "tune $CH $F MHz (--channel/--freq, no scan): ${LINES:-0} video lines in 3 s"
  [ "${LINES:-0}" -gt 2000 ] 2> /dev/null || sum "!!! no video on $F yet: check the transmitter channel; the live run starts anyway"
fi
must "tune"
gain_set
dry && [ "${ANALOG_DRY_INT:-}" = gain ] && { say "dry: Ctrl-C right after the RX gain set (the exit trap must restore 22/22)"; kill -INT $$; sleep 1; }
[ "$GAIN" = stock ] || must "RX gain"

sum "== LIVE on $CH $F MHz, RX gain $GAIN, ring $RING, writer $WRITER: the picture is in the RIGHT eyepiece (display VOP 0). Ctrl-C stops and restores."
LIVE_T0=$SECONDS; k=0; K=0; FOREIGN_SAID=0
LSPAN=$SPAN; [ "$MINUTES" -gt 0 ] && [ $((MINUTES * 60)) -le 3600 ] && LSPAN=$((MINUTES * 60))
while :; do k=$((k + 1)); live_span $k $LSPAN
  if [ "$MINUTES" -gt 0 ] && [ $((SECONDS - LIVE_T0)) -ge $((MINUTES * 60)) ]; then say "--minutes $MINUTES reached"; STAGE="time up"; exit 0; fi
  dry && { say "dry: one live span done, now the same Ctrl-C path a user takes"; kill -INT $$; sleep 1; }
done
