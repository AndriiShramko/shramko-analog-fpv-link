# analog_common.sh - shared code of analog_start.sh and analog_stop.sh (sourced, never run on its own).
# Shramko Analog FPV Link v0.1.0-alpha. SPDX-License-Identifier: AGPL-3.0-or-later
#
# Derived from the drone window 2 script of 2026-12-10 (the run that showed the drone picture on the goggles):
# the same binaries, the same daemon flags (DECIMAL), the same bring-up, scan, arm check and restore steps.
# Every adb call goes through A(); with --dry (ANALOG_DRY=1) A() prints the command and answers with a reply
# copied from the real window 2 output (folder dry/).
export MSYS_NO_PATHCONV=1
VERSION=v0.1.0-alpha
REL=$(cd "$(dirname "${BASH_SOURCE[0]}")" && { pwd -W 2>/dev/null || pwd; })
BIN=$REL/bin; FX=$REL/dry; FW=$REL/fw/sparrow2_01.00.1400.sha256
HOOK9=$REL/bringup/hooks/s2_ap_hook_g3_r9.bin    # de231250: the hook of every bring-up in window 2
HOOK8=$REL/bringup/hooks/s2_ap_hook_g3_r8b.bin   # a7bf7ef1: only for a recovery bring-up after a lost PONG
DRY=${ANALOG_DRY:-0}
TS=$(date +%Y%m%d-%H%M%S)
T=/data/local/tmp/odji; P=$T/plane4
C=./s2_usb3_ctl_b9                   # CLI (phstream, r32, fast, restore, ping)
D=./daemon_s2_sdr_daemon_r11         # receiver daemon (scan, tune, live stream into the shared rows)
DF=336281601                         # daemon flags are DECIMAL: 0x140b4001 = D2 SELECT YIELD0 SAFE 20 + pieces + ARM2
DBM=${ANALOG_DBM:--55}               # a channel counts as a transmitter above this estimate (dBm)
CHUNK=${ANALOG_CHUNK_S:-120}         # the live picture runs in pieces of this many seconds (window 2: up to 147 s)
PY=${ANALOG_PYTHON:-$(command -v python >/dev/null 2>&1 && echo python || echo python3)}   # macOS has python3, not python
LOCK=${ANALOG_LOCK:-${TMP:-/tmp}/shramko-analog-goggles.lock}
if [ "$(uname -s)" = Darwin ]; then SETUP=${ANALOG_GGL_SETUP:-}   # macOS: set ANALOG_GGL_SETUP to the Mac package of Shramko Goggles Link (there is no .exe here)
else SETUP=${ANALOG_GGL_SETUP:-${USERPROFILE:-$HOME}/Downloads/ShramkoGogglesLink-Setup-1.6.6.exe}; fi
command -v cygpath > /dev/null 2>&1 && SETUP=$(cygpath -m "$SETUP")
ADB=${ANALOG_ADB:-$(command -v adb 2> /dev/null)}
ADBPATH=""; [ -n "$ADB" ] && ADBPATH=$(dirname "$ADB") && command -v cygpath > /dev/null 2>&1 && ADBPATH=$(cygpath -u "$ADBPATH")
SEL=0x17B6648                        # selinux_state on 01.00.1400 (Shramko Goggles Link KNOWN_BUILDS)

NB=0; DIRTY=0; NOPONG=0; TOUCHED=0; CLEAN=0; HAVE_LOCK=0; STAGE=start; WSTATE=""; ARM=NOSTART; ML=0; WANT=1
LASTKIND=plain; PLANE_OK=0; GL_DONE=0; FW_HS=""; PID0=""; CORE0=""; F=""; CH=""; LINES=""; SHOWN=0
DRY_SVC=1; DRY_PERM=1                # dry: goggles already in service mode with SELinux permissive (window 2 start)
[ "${ANALOG_DRY_FRESH:-0}" = 1 ] && { DRY_SVC=0; DRY_PERM=0; }   # dry: goggles just switched on (stock USB mode)

dry() { [ "$DRY" = 1 ]; }
zz() { dry || sleep "$1"; }
say() { echo "$(date +%T) $*"; echo "$(date +%T) $*" >> "$O/timeline.txt"; }
sum() { echo "$*"; echo "$*" >> "$SUM"; }
onoff() { [ "$1" = 1 ] && echo ON || echo OFF; }
refuse() { sum "REFUSED: $*"; exit 3; }
htimeout() { # $1 seconds, rest = the command: a timeout that also works on macOS (no GNU timeout there)
  local secs=$1; shift
  command -v gtimeout >/dev/null 2>&1 && { gtimeout "$secs" "$@"; return $?; }
  command -v timeout  >/dev/null 2>&1 && { timeout  "$secs" "$@"; return $?; }
  # last resort (macOS without coreutils): run in the background and watch the clock. The watcher exits 0 if
  # it had to kill the command (we then report 124, exactly like GNU timeout does) or 1 if the command ended
  # on its own (we then report the command's own exit code); either way it is gone, so nothing lingers behind
  "$@" & local pid=$!
  ( t=0; while [ "$t" -lt "$secs" ]; do kill -0 "$pid" 2>/dev/null || exit 1; sleep 1; t=$((t + 1)); done
    kill -TERM "$pid" 2>/dev/null; exit 0 ) >/dev/null 2>&1 &
  local wd=$!
  wait "$pid" 2>/dev/null
  local prc=$?
  wait "$wd" 2>/dev/null
  local wrc=$?
  [ "$wrc" = 0 ] && return 124
  return $prc; }
sha256_tool() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }   # macOS has shasum, not sha256sum

out_dir() { # $1 default suffix; O = output folder in C:/ form (Windows python and adb need it)
  O=${ANALOG_OUT:-$HOME/shramko-analog-runs/$TS$1}
  mkdir -p "$O" || { echo "cannot create $O"; exit 1; }
  O=$(cd "$O" && { pwd -W 2>/dev/null || pwd; }); SUM=$O/summary.txt; : > "$SUM"
  BW=$O/bringup_work; mkdir -p "$BW"
  cp "$REL/bringup/s2_ap_bringup.py" "$REL/bringup/sparrow2_lk_dump.py" "$REL/bringup/s2_usb3_ctl" "$BW/"
  exec 3>&1; }                         # dry mode prints the adb commands here, even inside redirected calls

dry_reply() { # canned replies; files in dry/ are copied from the real window 2 output (2026-12-10)
  case "$1" in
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
    *--stream*) cat "$FX/daemon_live.txt";;
    *phstream*) if [ "$NB" -le 1 ]; then cat "$FX/arm_bad.txt"; else cat "$FX/arm_good.txt"; fi;;
    *r32*) if [ "$LASTKIND" = mute-lock ]; then cat "$FX/words_patched.txt"; else cat "$FX/words_stock.txt"; fi;;
    *" fast 57000"*) cat "$FX/fast_57000.txt";;
    *" fast 0"*) cat "$FX/fast_0.txt";;
    *" restore"*) cat "$FX/restore.txt";;
    *" ping"*) echo "PONG tick=6881 dump_id=0xc4670000 dump_cfg=0x00130101";;
    *pidof*) echo 977;;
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

bringup() { # $1 label, $2 "" = plain, 1 = mute-lock; $3 hook (default r9)
  local hook=${3:-$HOOK9} rc=0 kind=plain
  NB=$((NB + 1)); TOUCHED=1; [ "$2" = 1 ] && { DIRTY=1; kind=mute-lock; }
  cp "$hook" "$BW/s2_ap_hook_g3.bin"
  if dry; then echo "  [dry] (cd $BW && ODJI_PRODUCT=e3t_zv902 ODJI_MUTELOCK='$2' htimeout 300 $PY s2_ap_bringup.py)" >&3
    if [ "$2" = 1 ]; then cat "$FX/bringup_mutelock.txt"; else cat "$FX/bringup_plain.txt"; fi > "$O/$1_bringup.txt"
  else (cd "$BW" && PATH="$ADBPATH:$PATH" ODJI_PRODUCT=e3t_zv902 ODJI_MUTELOCK="$2" htimeout 300 "$PY" s2_ap_bringup.py > "$O/$1_bringup.txt" 2>&1); rc=$?; fi
  LASTKIND=$kind
  say "bring-up $NB ($1, $kind, $(basename "$hook")) rc=$rc | $(tail -1 "$O/$1_bringup.txt" | tr -d '\r' | cut -c1-80)"
  grep -a MUTELOCK "$O/$1_bringup.txt" | cut -c1-120 | sed 's/^/    /'
  A push "$BIN/s2_usb3_ctl_b9" $T/s2_usb3_ctl_b9 > /dev/null 2>&1; A shell "chmod 755 $T/s2_usb3_ctl_b9" > /dev/null 2>&1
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
arm_check() { # $1 label: 15 s health capture; GOOD = covered >= 88 % and trk_rejects < 100 (the arm lottery)
  ph "arm_$1" "0 0x0c 0x140b4000 - secs=15"
  local f="$O/ph_arm_$1.txt" rec cov rej
  rec=$(grep -E '^end:' "$f" | tail -1 | grep -oE 'records=[0-9]+' | cut -d= -f2)
  cov=$(grep -oE 'covered_pct=[0-9.]+' "$f" | tail -1 | cut -d= -f2)
  rej=$(grep -oE 'trk_rejects=[0-9]+' "$f" | tail -1 | cut -d= -f2)
  if [ -z "$rec" ] || [ "$rec" = 0 ]; then ARM=NOSTART
  elif awk -v c="${cov:-0}" -v r="${rej:-999999}" 'BEGIN { exit !(c >= 88 && r < 100) }'; then ARM=GOOD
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
  local bad; bad=$(cd "$REL" && grep -E ' (bin|bringup|fw)/' SHA256SUMS.txt | sha256_tool -c 2>/dev/null | grep -v ': OK$')
  [ -z "$bad" ] || { echo "$bad" | head -5; refuse "release files differ from SHA256SUMS.txt (download the release zip again)"; }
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
  until [ -n "$(A shell pidof dji_glasses 2> /dev/null | tr -d '\r')" ]; do   # sys.boot_completed stays empty on 1400
    [ $((SECONDS - t0)) -ge 180 ] && refuse "dji_glasses not running 3 min after adb came up"; sleep 5; done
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
restore_all() { # $1 label: stop our programs, plain bring-up (words back to STOCK), restore x3, fast 0, plane off
  STAGE="restore"
  A shell "pkill daemon_s2_sdr_d; pkill sdr_plane_out" > /dev/null 2>&1; zz 2
  local hk=$HOOK9; [ "$NOPONG" = 1 ] && hk=$HOOK8
  bringup "$1" "" "$hk"; step "$1 bring-up" && DIRTY=0
  restore3 "$1"; fast 0; words "$1"; plane_off "$1"; step "$1 end"
  local pid1 core1; pid1=$(A shell pidof dji_glasses | tr -d '\r'); core1=$(A shell 'ls /blackbox/system/coredump/ | wc -l' | tr -d '\r ')
  sum "restore: words $WSTATE | plane 4 $([ "$PLANE_OK" = 1 ] && echo off || echo 'NOT OFF') | dji_glasses $pid1 ($([ "$pid1" = "${PID0:-$pid1}" ] && echo same || echo "CHANGED from $PID0")) | crash dumps $core1 ($([ "$core1" = "${CORE0:-$core1}" ] && echo none new || echo "NEW, before $CORE0"))"
  if [ "$WSTATE" = STOCK ] && [ "$PLANE_OK" = 1 ]; then sum "RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off"
  else sum "!!! NOT FULLY RESTORED: power the goggles off and on (everything we change is undone by a reboot)"; fi
  CLEAN=1; }
