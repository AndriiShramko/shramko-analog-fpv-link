# analog_common.sh - shared code of analog_start.sh and analog_stop.sh (sourced, never run on its own).
# Shramko Analog FPV Link v0.3.1-alpha. SPDX-License-Identifier: AGPL-3.0-or-later
#
# Derived from the drone window 2 script of 2026-12-10 (the run that showed the drone picture on the goggles):
# the same binaries, the same daemon flags (DECIMAL), the same bring-up, scan, arm check and restore steps.
# v0.3 (11.12.2026): ring C (hook kit r13) + the whole-field writer (--fsync) against the rolling wave; --ring old
# and --writer front keep the v0.2 path for comparison.
# v0.3.1 (11.12.2026): the flashing-bars fix on ring C (daemon flags TM 0x8, daemon r13gw, decoder dec7=64; issue #45),
# one daemon + writer run for the whole live span (no black gap every 2 minutes), explicit --accept-risk.
# Next release (issue #86): portable macOS stock-tool support (python3 fallback, htimeout, sha256_tool, skip df in --dry).
# Every adb call goes through A(); with --dry (ANALOG_DRY=1) A() prints the command and answers with a reply
# copied from real goggles output (folder dry/, see dry_reply).
export MSYS_NO_PATHCONV=1
VERSION=v0.3.1-alpha
REL=$(cd "$(dirname "${BASH_SOURCE[0]}")" && { pwd -W 2>/dev/null || pwd; })
BIN=$REL/bin; FX=$REL/dry; FW=$REL/fw/sparrow2_01.00.1400.sha256
HOOK13=$REL/bringup/hooks/s2_ap_hook_g3_r13.bin  # 3e8b6c1b: RING_C (a3 0x80); an older hook ignores 0x80 SILENTLY
H13B=24380                                       # its size: the bring-up log must say "s2_ap_hook_g3.bin: 24380 B"
HOOK9=$REL/bringup/hooks/s2_ap_hook_g3_r9.bin    # de231250: the hook of every bring-up in window 2; the restore hook
HOOK8=$REL/bringup/hooks/s2_ap_hook_g3_r8b.bin   # a7bf7ef1: only for a recovery bring-up after a lost PONG
DRY=${ANALOG_DRY:-0}
TS=$(date +%Y%m%d-%H%M%S)
T=/data/local/tmp/odji; P=$T/plane4
RING=${ANALOG_RING:-c}               # c = RING_C: the dump ring without the other DMA's window (v0.3); old = v0.2's ring
WRITER=${ANALOG_WRITER:-fsync}       # fsync = whole-field buffers, pushed at row 109 (no tear, v0.3); front = v0.2
case "$RING" in c|old) ;; *) echo "--ring needs c or old"; exit 64;; esac
case "$WRITER" in fsync|front) ;; *) echo "--writer needs fsync or front"; exit 64;; esac
use_kit() { # $1 r13 | r9: the hook of the next bring-up and its CLI (phstream, r32, w32, fast, restore, ping), a pair
  if [ "$1" = r13 ]; then KIT=r13; HOOK=$HOOK13; CTLN=s2_usb3_ctl_b13; else KIT=r9; HOOK=$HOOK9; CTLN=s2_usb3_ctl_b9; fi
  C=./$CTLN; }
# Daemon flags are DECIMAL. 336281601 = 0x140b4001: D2 SELECT YIELD0 SAFE 20 + pieces + ARM2 (v0.1, v0.2).
# 336281729 = the same | 0x80 RING_C (stream/ap_hw_round13.md), valid only behind hook r13 (gated below).
# fmask (daemon r12) learns the old ring's foreign window from the records flagged 0x10 and cuts those samples. Ring C
# has no foreign window and no record is ever flagged, so fmask=1 never settles there (goggles ring-C replay 11.12:
# fw_ok 0, fw_resets 1417 in 15 s, fw_samples 0) and its cut, if it ever fired, is computed on the old ring's 245760
# steps, i.e. on valid ring-C samples: on ring C fmask is 0.
# v0.3.1: 336281737 = 336281729 | 0x8 TM: the hook adds each ring-C DMA stall to the sample index and flags that record;
# the decoder bit GAPW (dec7=64, daemon r13gw) re-finds the line phase after such a hole. Without them the stalls put
# rows in the wrong place (the flashing bars, #45). The old ring keeps v0.2's flags and no dec7 (GAPW without TM is worse).
if [ "$RING" = c ]; then use_kit r13; DF=336281737; FM=0; D7=" dec7=64"; else use_kit r9; DF=336281601; FM=1; D7=""; fi
D=./daemon_s2_sdr_daemon_r13gw       # receiver daemon (scan, tune, live stream into the shared rows); r13gw = r12 + GAPW
DOPT="fmask=$FM hlp=1 vlp=1$D7"      # decoder filters of the clean picture (windows 6 and 7, 10-11.12.2026) + GAPW on ring C
RXPY=$REL/rx_gain.py                 # RX gain of the receiver chips (r32 / w32 through the control program)
GAIN=${ANALOG_GAIN:-0}               # RX gain index 0..13 at start (--gain); 0 = the clean picture; stock = no write
RXR25=(0 2 4 6 8 14 15 16 17 18 19 20 22 23)   # index -> RFIC register r25 (12 = stock 22)
GAINON=0; GAINT=0; GAINRB=""         # GAINON: a non-stock gain may be set; GAINT: this session wrote the gain
DBM=${ANALOG_DBM:--55}               # a channel counts as a transmitter above this estimate (dBm)
CHUNK=${ANALOG_CHUNK_S:-120}         # a stats piece: one summary line per this many live seconds of the daemon
SPAN=${ANALOG_SPAN_S:-1800}          # one daemon + writer run lasts this long (writer limit 3600 s); --minutes N sets N*60
find_py() { # ANALOG_PYTHON always wins; else pick working python or python3 (skips Windows Store stub)
  local p
  if [ -n "${ANALOG_PYTHON:-}" ]; then printf '%s' "$ANALOG_PYTHON"; return 0; fi
  for p in python python3; do
    if command -v "$p" > /dev/null 2>&1 && "$p" -c 'import sys' > /dev/null 2>&1; then
      printf '%s' "$p"; return 0; fi
  done
  printf '%s' python; }
PY=$(find_py)
htimeout() { # $1 seconds, $2... command: portable GNU timeout (returns 124 on timeout)
  local secs=$1; shift
  if command -v timeout > /dev/null 2>&1; then timeout "$secs" "$@"; return $?; fi
  if command -v perl > /dev/null 2>&1; then
    perl -e '
      use strict; use warnings; use POSIX qw(:sys_wait_h);
      my ($secs, @cmd) = @ARGV;
      my $pid = fork(); die "fork: $!" unless defined $pid;
      if ($pid == 0) { exec @cmd; exit($! == 2 ? 127 : 126); }
      my $hires = eval { require Time::HiRes; 1 };
      my $end = ($hires ? Time::HiRes::time() : time()) + $secs;
      while (1) {
        my $r = waitpid($pid, WNOHANG);
        if ($r > 0) { exit(($? & 127) ? 128 + ($? & 127) : ($? >> 8)); }
        last if ($hires ? Time::HiRes::time() : time()) >= $end;
        select(undef, undef, undef, 0.02);
      }
      kill("TERM", $pid);
      for (1..25) {
        my $r = waitpid($pid, WNOHANG);
        exit 124 if $r > 0;
        select(undef, undef, undef, 0.02);
      }
      kill("KILL", $pid); waitpid($pid, 0); exit 124;
    ' "$secs" "$@"
    return $?
  fi
  "$PY" -c '
import subprocess, sys
try: sys.exit(subprocess.run(sys.argv[2:], timeout=float(sys.argv[1])).returncode)
except subprocess.TimeoutExpired: sys.exit(124)
except FileNotFoundError: sys.exit(127)
' "$secs" "$@"; }
sha256_tool() { # portable sha256sum: GNU sha256sum, shasum -a 256, BSD/macOS sha256sum (-c -), or Python hashlib
  if command -v sha256sum > /dev/null 2>&1 && sha256sum --version 2> /dev/null | grep -qi 'GNU coreutils'; then
    sha256sum "$@"; return $?; fi
  if command -v shasum > /dev/null 2>&1 && shasum --version > /dev/null 2>&1; then
    shasum -a 256 "$@"; return $?; fi
  if command -v sha256sum > /dev/null 2>&1; then
    if [ "${1:-}" = -c ] && [ $# -eq 1 ]; then sha256sum -c -
    else sha256sum "$@"; fi
    return $?; fi
  "$PY" -X utf8 -c '
import hashlib, sys
def digest(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
args = sys.argv[1:]
if "-c" in args:
    rc = 0
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        if not line: continue
        want, name = line.split(None, 1)
        name = name.lstrip(" *")
        try:
            ok = (digest(name).lower() == want.lower())
        except OSError:
            ok = False
        st = "OK" if ok else "FAILED"
        print(f"{name}: {st}")
        if not ok: rc = 1
    sys.exit(rc)
for p in args:
    if p == "-": continue
    print(f"{digest(p)}  {p}")
' "$@"; }
LOCK=${ANALOG_LOCK:-${TMP:-/tmp}/shramko-analog-goggles.lock}
SETUP=${ANALOG_GGL_SETUP:-${USERPROFILE:-$HOME}/Downloads/ShramkoGogglesLink-Setup-1.6.6.exe}
command -v cygpath > /dev/null 2>&1 && SETUP=$(cygpath -m "$SETUP")
ADB=${ANALOG_ADB:-$(command -v adb 2> /dev/null)}
ADBPATH=""; [ -n "$ADB" ] && ADBPATH=$(dirname "$ADB") && command -v cygpath > /dev/null 2>&1 && ADBPATH=$(cygpath -u "$ADBPATH")
SEL=0x17B6648                        # selinux_state on 01.00.1400 (Shramko Goggles Link KNOWN_BUILDS)

NB=0; DIRTY=0; NOPONG=0; TOUCHED=0; CLEAN=0; HAVE_LOCK=0; STAGE=start; WSTATE=""; ARM=NOSTART; ML=0; WANT=1
LASTKIND=plain; PLANE_OK=0; GL_DONE=0; FW_HS=""; PID0=""; CORE0=""; F=""; CH=""; LINES=""; SHOWN=0
DRY_SVC=1; DRY_PERM=1                # dry: goggles already in service mode with SELinux permissive (window 2 start)
[ "${ANALOG_DRY_FRESH:-0}" = 1 ] && { DRY_SVC=0; DRY_PERM=0; }   # dry: goggles just switched on (stock USB mode)
[ "${ANALOG_DRY_ENFORCING:-0}" = 1 ] && DRY_PERM=0   # dry: service mode on, but a fresh boot (SELinux enforcing)

dry() { [ "$DRY" = 1 ]; }
zz() { dry || sleep "$1"; }
say() { echo "$(date +%T) $*"; echo "$(date +%T) $*" >> "$O/timeline.txt"; }
sum() { echo "$*"; echo "$*" >> "$SUM"; }
onoff() { [ "$1" = 1 ] && echo ON || echo OFF; }
refuse() { sum "REFUSED: $*"; exit 3; }

out_dir() { # $1 default suffix; O = output folder in C:/ form (Windows python and adb need it)
  O=${ANALOG_OUT:-$HOME/shramko-analog-runs/$TS$1}
  mkdir -p "$O" || { echo "cannot create $O"; exit 1; }
  O=$(cd "$O" && { pwd -W 2>/dev/null || pwd; }); SUM=$O/summary.txt; : > "$SUM"
  BW=$O/bringup_work; mkdir -p "$BW"
  cp "$REL/bringup/s2_ap_bringup.py" "$REL/bringup/sparrow2_lk_dump.py" "$REL/bringup/s2_usb3_ctl" "$BW/"
  exec 3>&1; }                         # dry mode prints the adb commands here, even inside redirected calls

dry_reply() { # canned replies; files in dry/ are copied from the real window 2 output (2026-12-10). Ring C (v0.3):
  # dry/r13_* = the real replies of the r13 kit on the goggles (lane B block 1, 10.12.2026; drone_window3 dw3_canned);
  # daemon_live_ringc.txt / writer_fsync.txt = the real daemon r12 / writer --fsync output of the goggles ring-C replay
  # (wave_replay.sh 11.12.2026 01:41, cfsync; no live ring-C daemon output exists before window 8; the writer file
  # keeps 3 of its per-field "fsync push:" lines). Fault switch ANALOG_DRY_RINGC: oldhook = the bring-up log of the
  # r9 hook (21544 B) where the r13 hook was asked for; foreign = the live reply of the old ring (foreign 31 %).
  case "$1" in
    *sdr_plane_out*--fsync*) if [ "${ANALOG_DRY_WRITER:-}" = fail ]; then echo "hal: display open failed (dry: ANALOG_DRY_WRITER=fail)"; echo rc=3
      else cat "$FX/writer_fsync.txt"; echo rc=0; fi;;
    *phstream*) local k=""; [ "$KIT" = r13 ] && k=r13_   # ANALOG_DRY_ARMBAD=N: the first N bring-ups arm BAD (default 1)
      if [ "$NB" -le "${ANALOG_DRY_ARMBAD:-1}" ]; then cat "$FX/${k}arm_bad.txt"; else cat "$FX/${k}arm_good.txt"; fi;;
    *r32*) if [ "$LASTKIND" = mute-lock ] && [ "$KIT" = r13 ]; then cat "$FX/r13_words_patched.txt"
      elif [ "$LASTKIND" = mute-lock ]; then cat "$FX/words_patched.txt"; else cat "$FX/words_stock.txt"; fi;;
    *" fast 57000"*) if [ "$KIT" = r13 ]; then cat "$FX/r13_fast_57000.txt"; else cat "$FX/fast_57000.txt"; fi;;
    *pkill*) ;;
    get-state) [ "$DRY_SVC" = 1 ] && echo device;;
    devices) printf 'List of devices attached\nXXXXXXXXXXXX\tdevice\n\n';;    # serial masked
    *"getprop ro.product.device"*) echo e3t_zv902;;
    *getenforce*) [ "$DRY_PERM" = 1 ] && echo Permissive;;   # enforcing: both reads are denied (stderr only)
    *"devmem $SEL 32"*) echo 0x01000100;;                     # the value the 10.12 report read there
    *"devmem 0x17B6649 8 0x00"*) ;;
    *"devmem 0x17B6649 8"*) echo 0x00;;
    *"modem_firmware/sparrow2 && sha256sum"*) cat "$FW";;
    *--scan-once*) cat "$FX/scan.txt";;
    *sdr_plane_out*) case "$1" in       # the writer needs exactly one mode flag, else usage and rc=2
        *--shm*|*--pattern*) cat "$FX/writer.txt"; echo rc=0;;
        *) echo "usage: sdr_plane_out --pattern | --shm | --flip | --probe ... (dry: no mode flag)"; echo rc=2;; esac;;
    *"--seconds 3;"*) cat "$FX/daemon_tune.txt";;
    *--stream*flags=336281737*) if [ "${ANALOG_DRY_RINGC:-}" = foreign ]; then cat "$FX/daemon_live.txt"; else cat "$FX/daemon_live_ringc.txt"; fi;;
    *--stream*) cat "$FX/daemon_live.txt";;
    *" fast 0"*) cat "$FX/fast_0.txt";;
    *" restore"*) cat "$FX/restore.txt";;
    *" ping"*) echo "PONG tick=6881 dump_id=0xc4670000 dump_cfg=0x00130101";;
    *"getprop init.svc.dji_glasses"*) echo "${ANALOG_DRY_SVCSTATE:-running}";;   # real output on a fresh, enforcing boot
    *pidof*) [ "$DRY_PERM" = 1 ] && echo 977;;                 # enforcing: our shell cannot see DJI's processes
    *coredump*) echo 5;;
    *"df /data"*) echo "/dev/block/mmcblk0p22    499656 267464    232192  54% /data";;
    *"plane 4 - video"*) printf '\t\tblending : pos: 0-0, order: 0, alpha: 0, alg: 0\n';;
    *) echo "DRY status=0x00000000";;
  esac; }
A() { # every adb call goes through here
  if dry; then echo "  [dry] adb $*" >&3; dry_reply "$*"; return 0; fi
  "$ADB" "$@"; }

ping_ok() { A shell "cd $T; $C ping" 2>&1 | grep -q PONG; }
step() { # ping with 3 tries + dji_glasses pid + core count; returns 1 on NO PONG
  if ping_ok || { zz 3; ping_ok; } || { zz 5; ping_ok; }; then NOPONG=0
    echo "  ping OK after $1 | dji_glasses $(A shell pidof dji_glasses | tr -d '\r') | cores $(A shell 'ls /blackbox/system/coredump/ | wc -l' | tr -d '\r ')"; return 0; fi
  NOPONG=1; say "NO PONG after $1"; return 1; }
must() { step "$1" || { say "STOP: no PONG after $1 (the exit trap restores)"; exit 1; }; }

bringup() { # $1 label, $2 "" = plain, 1 = mute-lock; $3 hook (default: the kit's, see use_kit); pushes the kit's CLI
  local hook=${3:-$HOOK} rc=0 kind=plain
  NB=$((NB + 1)); TOUCHED=1; [ "$2" = 1 ] && { DIRTY=1; kind=mute-lock; }
  cp "$hook" "$BW/s2_ap_hook_g3.bin"
  if dry; then echo "  [dry] (cd $BW && ODJI_PRODUCT=e3t_zv902 ODJI_MUTELOCK='$2' timeout 300 $PY s2_ap_bringup.py)" >&3
    if [ "$2" = 1 ] && [ "$hook" = "$HOOK13" ] && [ "${ANALOG_DRY_RINGC:-}" != oldhook ]; then cat "$FX/r13_bringup_mutelock.txt"
    elif [ "$2" = 1 ]; then cat "$FX/bringup_mutelock.txt"; else cat "$FX/bringup_plain.txt"; fi > "$O/$1_bringup.txt"
  else (cd "$BW" && PATH="$ADBPATH:$PATH" ODJI_PRODUCT=e3t_zv902 ODJI_MUTELOCK="$2" htimeout 300 "$PY" s2_ap_bringup.py > "$O/$1_bringup.txt" 2>&1); rc=$?; fi
  LASTKIND=$kind
  say "bring-up $NB ($1, $kind, $(basename "$hook"), CLI $CTLN) rc=$rc | $(tail -1 "$O/$1_bringup.txt" | tr -d '\r' | cut -c1-80)"
  grep -a MUTELOCK "$O/$1_bringup.txt" | cut -c1-120 | sed 's/^/    /'
  A push "$BIN/$CTLN" $T/$CTLN > /dev/null 2>&1; A shell "chmod 755 $T/$CTLN" > /dev/null 2>&1
  if [ "$hook" = "$HOOK13" ] && ! grep -qa "s2_ap_hook_g3.bin: $H13B B" "$O/$1_bringup.txt"; then   # ring C proof
    refuse "ring C: the bring-up log has no 's2_ap_hook_g3.bin: $H13B B' line (not the r13 hook?); RING_C flags on an older hook read the old ring without a word: no picture"; fi
  zz 3; return $rc; }
words() { # $1 label -> WSTATE = PATCHED | STOCK | ... (the 5 L1C2 mute-lock words, read back and classified)
  A shell "cd $T; $C r32 0x7302a710 1; $C r32 0x7302a798 2; $C r32 0x7302a860 1; $C r32 0x7302a890 1" > "$O/$1_r32.txt" 2>&1
  WSTATE=$("$PY" -X utf8 "$BW/s2_ap_bringup.py" --mutelock-words "$O/$1_r32.txt" 2>&1 | grep -oE 'state=[A-Z]+' | tail -1 | cut -d= -f2)
  [ -n "$WSTATE" ] || WSTATE=UNREAD; say "words $1: $WSTATE"; }
fast() { A shell "cd $T; $C fast $1" > "$O/fast_$1_$NB.txt" 2>&1
  grep -q 'status=0x00000000' "$O/fast_$1_$NB.txt" && { echo "  fast $1 OK"; return 0; }
  say "fast $1 FAILED: $(head -1 "$O/fast_$1_$NB.txt" | tr -d '\r' | cut -c1-100)"; return 1; }
restore3() { local r; for r in 1 2 3; do A shell "cd $T; $C restore" > "$O/restore_$1.txt" 2>&1; grep -q 'status=0x00000000' "$O/restore_$1.txt" && break; zz 4; done
  say "restore $1 (try $r): $(head -1 "$O/restore_$1.txt" | tr -d '\r' | cut -c1-90)"; }
ph() { # $1 label, $2 phstream args
  A shell "ulimit -c 0; cd $T; timeout 70 $C phstream $2" > "$O/ph_$1.txt" 2>&1
  echo "  ph $1: $(grep -E '^end:' "$O/ph_$1.txt" | tail -1 | grep -oE 'reason=[0-9]+|records=[0-9]+' | tr '\n' ' ')$(grep -oE 'covered_pct=[0-9.]+|trk_rejects=[0-9]+' "$O/ph_$1.txt" | sort -u | tr '\n' ' ')"; }
arm_check() { # $1 label: 15 s health capture; GOOD = covered >= 88 % and trk_rejects < 1000 (the arm lottery; lane G 11.12: good checks <= 165 rejects, bad >= 7459)
  ph "arm_$1" "0 0x0c 0x140b4000 - secs=15"
  local f="$O/ph_arm_$1.txt" rec cov rej
  rec=$(grep -E '^end:' "$f" | tail -1 | grep -oE 'records=[0-9]+' | cut -d= -f2)
  cov=$(grep -oE 'covered_pct=[0-9.]+' "$f" | tail -1 | cut -d= -f2)
  rej=$(grep -oE 'trk_rejects=[0-9]+' "$f" | tail -1 | cut -d= -f2)
  if [ -z "$rec" ] || [ "$rec" = 0 ]; then ARM=NOSTART
  elif awk -v c="${cov:-0}" -v r="${rej:-999999}" 'BEGIN { exit !(c >= 88 && r < 1000) }'; then ARM=GOOD
  else ARM=BAD; fi
  sum "arm check $1: $ARM (records ${rec:-none}, covered ${cov:-?} %, trk_rejects ${rej:-?})"; }
cycle() { # $1 label: one bring-up in mode $WANT (plain when the mute-lock did not apply), fast 57000, arm check
  bringup "$1" "$WANT"
  if [ "$WANT" = 1 ]; then
    WSTATE="not applied"; grep -qa 'MUTELOCK applied 5/5' "$O/$1_bringup.txt" && step "$1" && words "$1"
    if [ "$WSTATE" = PATCHED ]; then ML=1
    else ML=0; WANT=""; sum "no mute-lock (words $WSTATE): this session runs without it, plain bring-up"; bringup "${1}p" ""; fi
  fi
  step "$1" || return 1
  fast 57000 || return 1
  step "$1 fast 57000" || return 1
  arm_check "$1"; return 0; }

gate_dev() { # $1 path on the goggles, $2 sha256 prefix, $3 host copy: pushed when missing or different
  if dry; then echo "  [dry] adb shell sha256sum $1 (need $2; push $3 on a mismatch)" >&3; return 0; fi
  local s; s=$(A shell "sha256sum $1 2>/dev/null" | cut -c1-16)
  if [ "$s" != "$2" ]; then echo "  $1 sha ${s:-missing}: push $(basename "$3")"; A push "$3" "$1" > /dev/null 2>&1; A shell "chmod 755 $1"; s=$(A shell "sha256sum $1 2>/dev/null" | cut -c1-16); fi
  [ "$s" = "$2" ] && { echo "  sha $s $1 OK"; return 0; }
  refuse "goggles copy of $1 has sha ${s:-missing}, need $2"; }
host_gate() { # every file that goes to the goggles or decides a gate must match SHA256SUMS.txt
  local list out rc bad; list=$(cd "$REL" && grep -E '[ *](bin|bringup|fw)/|[ *]rx_gain\.py$' SHA256SUMS.txt)
  [ "$(echo "$list" | grep -c .)" -ge 13 ] || refuse "SHA256SUMS.txt lists fewer than the 13 files to check (download the release zip again)"
  out=$(cd "$REL" && printf '%s\n' "$list" | sha256_tool -c 2>&1); rc=$?
  bad=$(printf '%s\n' "$out" | grep -v ': OK$')
  if [ "$rc" != 0 ] || [ -z "$out" ] || [ -n "$bad" ]; then
    [ -n "$bad" ] && printf '%s\n' "$bad" | head -5 || printf '%s\n' "$out" | head -5
    refuse "release files differ from SHA256SUMS.txt (download the release zip again)"; fi
  echo "  release files match SHA256SUMS.txt"; }

take_lock() { # one session per goggles; the folder is the lock
  if dry; then echo "  [dry] lock $LOCK" >&3; return 0; fi
  mkdir "$LOCK" 2> /dev/null || refuse "another session holds $LOCK ($(cut -c1-90 "$LOCK/owner" 2> /dev/null)); if none runs, delete that folder"
  echo "analog $VERSION $1, pid $$, $(date '+%F %T')" > "$LOCK/owner"; HAVE_LOCK=1; }
free_lock() { [ "$HAVE_LOCK" = 1 ] || return 0; rm -f "$LOCK/owner"; rmdir "$LOCK" 2> /dev/null; HAVE_LOCK=0; }

perm_ok() { local o; o=$(A shell 'getenforce 2>/dev/null; cat /sys/fs/selinux/enforce 2>/dev/null' | tr -d '\r')
  echo "$o" | grep -qi permissive || [ "${o: -1}" = 0 ]; }
run_gl() { # Shramko Goggles Link 1.6.6: service mode (until power-off) + a read-only SELinux report
  [ "$GL_DONE" = 1 ] && return 0; GL_DONE=1
  if dry; then echo "  [dry] $SETUP --cli --scan-report --no-update-check" >&3; cat "$FX/goggles_link_scan_report.txt" > "$O/goggles_link.txt"; DRY_SVC=1
  else [ -f "$SETUP" ] || refuse "Shramko Goggles Link 1.6.6 not found at $SETUP (set ANALOG_GGL_SETUP)"
    say "Shramko Goggles Link: service mode + read-only SELinux report (up to 10 min; follow its window if it asks)"
    htimeout 600 "$SETUP" --cli --scan-report --no-update-check > "$O/goggles_link.txt" 2>&1; fi
  FW_HS=$(grep -aoE 'firmware [0-9]{2}\.[0-9]{2}\.[0-9]{4}' "$O/goggles_link.txt" | head -1 | cut -d' ' -f2)
  sum "Goggles Link: $(grep -aE 'turning on service mode|SELinux scan report' "$O/goggles_link.txt" | tr -d '\r' | cut -c1-150 | tr '\n' ' ')"
  if [ -n "$FW_HS" ] && [ "$FW_HS" != 01.00.1400 ]; then refuse "the goggles report firmware $FW_HS; this release works on 01.00.1400 only"; fi; }
service_mode() { # adb up (Goggles Link when not), one Goggles 3, dji_glasses running
  STAGE="service mode"; local t0=$SECONDS
  if [ "$(A get-state 2> /dev/null | tr -d '\r')" != device ]; then
    [ "$1" = stop ] && { sum "no adb: the goggles are not in service mode, so nothing of ours runs (a power cycle returns stock)"; exit 0; }
    run_gl; t0=$SECONDS
    until [ "$(A get-state 2> /dev/null | tr -d '\r')" = device ]; do [ $((SECONDS - t0)) -ge 180 ] && refuse "no adb device 3 min after Goggles Link"; sleep 5; done
  fi
  [ "$(A devices | tr -d '\r' | grep -c "$(printf '\t')device$")" = 1 ] || refuse "more than one adb device: leave only the DJI Goggles 3 connected"
  A shell 'getprop ro.product.device' | tr -d '\r' | grep -q zv902 || refuse "the adb device is not a DJI Goggles 3 (e3t_zv902)"
  # init's own state, not pidof: right after a power cycle SELinux is enforcing and our root shell cannot see DJI's
  # processes (pidof comes back empty although the service runs; v0.2 and v0.3 refused there). pidof is used only
  # after selinux_step. sys.boot_completed stays empty on 1400.
  until [ "$(A shell getprop init.svc.dji_glasses 2> /dev/null | tr -d '\r')" = running ]; do
    [ $((SECONDS - t0)) -ge "${ANALOG_SVC_WAIT_S:-180}" ] && refuse "dji_glasses not running 3 min after adb came up: wait for the DJI screen, then start again"; sleep 5; done
  say "adb up, DJI Goggles 3 (e3t_zv902), dji_glasses running"; }
selinux_step() { # SELinux permissive until power-off: the Goggles Link procedure (one byte, checked before and after)
  STAGE="SELinux"
  if perm_ok; then sum "SELinux: permissive already"; return 0; fi
  run_gl
  grep -aq "matches=1, candidates=$SEL" "$O/goggles_link.txt" || refuse "the SELinux report does not show exactly one address $SEL: nothing written"
  local w b k
  w=$(A shell "busybox devmem $SEL 32" | tr -d '\r' | awk '{ print $NF }')
  [ "$w" = 0x01000100 ] || [ "$w" = 0X01000100 ] || refuse "the 4 bytes at $SEL read ${w:-nothing}, not 0x01000100 (enforcing): nothing written"
  say "SELinux: one byte write at 0x17B6649 (volatile, until power-off)"
  A shell "busybox devmem 0x17B6649 8 0x00" > /dev/null 2>&1; dry && DRY_PERM=1
  b=$(A shell "busybox devmem 0x17B6649 8" | tr -d '\r' | awk '{ print $NF }')
  case "$b" in 0x00|0x0|0X00|0) ;; *) refuse "the SELinux byte reads ${b:-nothing} after the write, not 0x00: power the goggles off and on";; esac
  for k in $(seq 1 60); do perm_ok && { sum "SELinux: permissive after $k checks"; return 0; }
    A shell 'busybox dd if=/dev/zero of=/dev/null bs=4M count=8 2>/dev/null' > /dev/null 2>&1; zz 1; done
  refuse "the kernel still says enforcing 60 s after the write: run the start again in a minute"; }
fw_gate() { # the Sparrow2 radio firmware on the goggles must be the one of 01.00.1400 (the hook patches it)
  STAGE="firmware gate"; local got
  got=$(A shell "cd /vendor/modem_firmware/sparrow2 && sha256sum $(awk '{ printf "%s ", $2 }' "$FW")" | tr -d '\r' | sed 's/ \*/  /' | sort -k2)
  if [ "$got" = "$(sort -k2 "$FW")" ]; then
    sum "firmware: Sparrow2 radio images match 01.00.1400 ($(wc -l < "$FW" | tr -d ' ') files)$([ -n "$FW_HS" ] && echo "; Goggles Link handshake: $FW_HS")"
  else refuse "the Sparrow2 radio images differ from 01.00.1400: this release works on firmware 01.00.1400 only"; fi; }

plane_off() { # $1 label: plane 4 (VIDEO0) must be back to order 0, alpha 0
  local l; l=$(A shell 'cat /proc/display/plane | grep -A4 "plane 4 - video" | tail -1' | tr -d '\r')
  if ! echo "$l" | grep -q 'order: 0, alpha: 0'; then
    say "plane 4 not released ($l): plane-off line"
    A shell "ulimit -c 0; cd $P && ./sdr_plane_out --pattern --seconds 1 --order 0 --restore-order 0; echo rc=\$?" > "$O/plane_off_$1.txt" 2>&1
    l=$(A shell 'cat /proc/display/plane | grep -A4 "plane 4 - video" | tail -1' | tr -d '\r'); fi
  echo "$l" | grep -q 'order: 0, alpha: 0' && PLANE_OK=1 || PLANE_OK=0
  say "plane 4: $(echo "$l" | tr -s ' \t' ' ' | cut -c1-80) -> $([ "$PLANE_OK" = 1 ] && echo off || echo 'NOT OFF')"; }
dry_gain() { # $1 set|restore|read: canned rx_gain.py replies; dry/rxg_set0.txt, rxg_restore.txt = real window 7 output
  # (11.12.2026), dry/rxg_set9.txt = real idx 9 output (rx_gain_hw1.log, 10.12.2026); the RESULT lines are the v0.2
  # format. Fault switches ANALOG_DRY_GAIN: mismatch = the set reads back 18/18; werr = a write fails; rfail = the
  # restore does not take (reads back 0/0).
  case "$1:${ANALOG_DRY_GAIN:-}" in
    set:mismatch) cat "$FX/rxg_set9.txt"; echo "RESULT READBACK FAIL: SPI r25 CH0 18 CH1 18, want 0"; return 3;;
    set:werr) head -1 "$FX/rxg_set0.txt"; echo "RESULT WRITE ERROR: 40 of 40 writes in a batch failed (dry)"; return 4;;
    set:*) if [ "${2:-0}" = 0 ]; then cat "$FX/rxg_set0.txt"   # another index: the idx 0 reply with that r25 (dry only)
      else sed -e "s/idx 0 r25 0x0/idx $2 r25 $(printf '%#x' "${RXR25[$2]}")/" -e "s/ 0x0\b/ $(printf '%#x' "${RXR25[$2]}")/g" \
        -e "s/CH0 0 CH1 0/CH0 ${RXR25[$2]} CH1 ${RXR25[$2]}/" "$FX/rxg_set0.txt"; fi; echo "RESULT OK"; return 0;;
    restore:rfail) echo "restore: (dry, does not take)"; sed 1d "$FX/rxg_set0.txt"; echo "RESULT READBACK FAIL: SPI r25 CH0 0 CH1 0, want 22"; return 3;;
    restore:*) cat "$FX/rxg_restore.txt"; echo "RESULT OK"; return 0;;
    # DJI digital mode: dry/rxg_dji.txt carries the shadows and r25 the stop on the goggles read (11.12.2026 01:04,
    # firmware AGC: 0x6/0x28 and 6/22); djilut0 / rfail = the LUT still reads 0 in DJI mode (must fail)
    dji:djilut0|dji:rfail) cat "$FX/rxg_dji_lut0.txt"; return 3;;
    dji:*) cat "$FX/rxg_dji.txt"; return 0;;
  esac; }
rxg() { # $1 set N | restore | read: rx_gain.py over adb (adb found the way the bring-up finds it), through the CLI of
  # the loaded kit (b13 with hook r13, b9 with r9; r32 / w32 are the same code in both, c108c11..e5317b7)
  if dry; then echo "  [dry] (PATH=<adb folder>:\$PATH $PY -X utf8 rx_gain.py --T $T $* --C $C)" >&3; dry_gain "$@"; return $?; fi   # bare return in a trap = the pre-trap status
  PATH="$ADBPATH:$PATH" htimeout 300 "$PY" -X utf8 "$RXPY" --T $T "$@" --C $C 2>&1; }
rxg_rb() { grep -a 'SPI r25 CH0' "$1" 2> /dev/null | tail -1 | grep -oE 'CH0 [0-9A-Za-z]+ CH1 [0-9A-Za-z]+'; }
gain_set() { # RX gain index $GAIN before the picture: the read-back must be the table value on both chips, else no picture
  [ "$GAIN" = stock ] && { sum "RX gain: stock (--gain stock: nothing written)"; return 0; }
  local f=$O/rxg_set.txt g rc want=${RXR25[$GAIN]}
  STAGE="RX gain set"; GAINON=1; GAINT=1
  rxg set "$GAIN" > "$f"; rc=$?; g=$(rxg_rb "$f")
  if [ "$rc" = 0 ] && [ "$g" = "CH0 $want CH1 $want" ]; then
    sum "RX gain: index $GAIN (r25 $want) set, read-back $g OK | $(grep -a '^set idx' "$f" | tr -d '\r' | cut -c1-90)"; return 0; fi
  refuse "RX gain index $GAIN not proven: read-back '${g:-none}' (want CH0 $want CH1 $want), $(grep -a '^RESULT' "$f" | tail -1 | tr -d '\r' | cut -c1-100) (rc $rc): no picture; the stock gain is restored now"; }
gain_restore() { # $1 label: OUR mode only (before the plain bring-up): stock RX gain (rx_gain.py restore), read-back 22/22
  local f=$O/rxg_restore_$1.txt g rc; STAGE="RX gain restore"
  rxg restore > "$f"; rc=$?; g=$(rxg_rb "$f")
  if [ "$rc" = 0 ] && [ "$g" = "CH0 22 CH1 22" ]; then GAINON=0; sum "RX gain $1 (our mode): stock restored, read-back $g"; return 0; fi
  sum "!!! RX gain $1 (our mode): restore read-back '${g:-none}' ($(grep -a '^RESULT' "$f" | tail -1 | tr -d '\r' | cut -c1-90), rc $rc)"; return 1; }
gain_dji() { # $1 label: DJI digital mode (after the plain bring-up, or at stop). The firmware's own RX AGC owns the
  # shadows and the live r25 (on the goggles they read 6/22, 6/8, 40/22 within seconds), so they are info only and
  # never written; rx_gain.py dji writes back only the LUT and gain templates of ours. Pass = LUT stock + none ours.
  local f=$O/rxg_dji_$1.txt rc; STAGE="RX gain check"
  rxg dji > "$f"; rc=$?
  GAINRB="$(grep -a '^dji check:' "$f" | tail -1 | tr -d '\r' | cut -c12-80); live $(rxg_rb "$f"), shadows $(grep -a '^shadows' "$f" | tail -1 | tr -d '\r' | awk '{ print $3, $4 }') (firmware AGC, varies)"
  [ "$rc" = 0 ] && grep -aq '^RESULT OK' "$f"; }

restore_all() { # $1 label: stop our programs, RX gain stock, plain bring-up (words back to STOCK), restore x3, fast 0, plane off
  STAGE="restore"
  A shell "pkill daemon_s2_sdr_d; pkill sdr_plane_out" > /dev/null 2>&1; zz 2
  [ "$GAINON" = 1 ] && gain_restore "$1"        # before the bring-up: the order of drone windows 6 and 7
  local hk=$HOOK9; [ "$NOPONG" = 1 ] && hk=$HOOK8
  use_kit r9                                    # the restore is v0.2's path on both rings: plain bring-up, hook r9, CLI b9
  bringup "$1" "" "$hk"; step "$1 bring-up" && DIRTY=0
  restore3 "$1"; fast 0; words "$1"; plane_off "$1"
  local pid1 core1 gok=1
  if [ "$GAINT" = 1 ]; then gain_dji "$1" || gain_dji "${1}_2" || gok=0; fi   # DJI mode now: LUT + templates, once more on a miss
  step "$1 end"
  pid1=$(A shell pidof dji_glasses | tr -d '\r'); core1=$(A shell 'ls /blackbox/system/coredump/ | wc -l' | tr -d '\r ')
  sum "restore: words $WSTATE | plane 4 $([ "$PLANE_OK" = 1 ] && echo off || echo 'NOT OFF') | RX gain $([ "$GAINT" = 1 ] && echo "$([ $gok = 1 ] && echo stock || echo 'NOT STOCK') (DJI mode: $GAINRB)" || echo 'not touched') | dji_glasses $pid1 ($([ "$pid1" = "${PID0:-$pid1}" ] && echo same || echo "CHANGED from $PID0")) | crash dumps $core1 ($([ "$core1" = "${CORE0:-$core1}" ] && echo none new || echo "NEW, before $CORE0"))"
  if [ "$WSTATE" = STOCK ] && [ "$PLANE_OK" = 1 ] && [ $gok = 1 ]; then sum "RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off"
  else sum "!!! NOT FULLY RESTORED: power the goggles off and on (everything we change is undone by a reboot)"; fi
  CLEAN=1; }
