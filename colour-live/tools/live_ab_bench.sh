#!/usr/bin/env bash
(set -o igncr) 2> /dev/null && set -o igncr; # Git Bash: ignore CR if this file was checked out with CRLF (keep this comment)
# SPDX-License-Identifier: AGPL-3.0-or-later
# live_ab_bench.sh -- A/B bench of the live decoder variants on DJI Goggles 3 WITHOUT the radio: each variant is built
# here from the source of this tree (colour-live/source/rebuild.sh + DAEMON_CFLAGS), checked by SHA-256, pushed, and
# replays a recorded .ph in real time with colour off and on (daemon --replay: it never opens the radio or USB). One
# table: decoder ns/sample, CPU of one core, dropped records, row age p50/p99, and with --writer the writer's fields.
# Works on any firmware where the root adb shell works (01.00.1400 or 01.00.1600). On 01.00.1600 with Visor
# installed: switch Visor off in its own menu first (docs/pilots/TEST-1600-AB.md part 0.2, on branch
# claude/test-1600-ab, not on this branch); this script never
# touches Visor's files and reads their SHA-256 before, between and after the runs, and stops if anything changed.
# Patterns of neon_daemon_bench.sh, colour_replay.sh, wrb_colour.sh and release/v0.3.1 (analog_start/analog_common).
#
# Usage (Git Bash, from the repository root):
#   bash colour-live/tools/live_ab_bench.sh --dry-run [options]       print the plan; builds nothing, touches nothing
#   bash colour-live/tools/live_ab_bench.sh --build-only [options]    build + check the variants on the PC, no goggles
#   bash colour-live/tools/live_ab_bench.sh --accept-risk [options]   build, check, push, replay, table, clean up
# Options:
#   --variants a,b,..   default base,hot_neon,neon_hot,ownlvl,aamp,luma_fir (also: neon). A variant whose switch is
#                       not in this tree's source (e.g. luma_fir before its patch), or whose build equals base, is skipped.
#   --inputs a,b,..     cbars (75 % bars, made here from tools/gen_bars_ph.c if missing), s8_1, s8_6 (default cbars,s8_6).
#                       Every input must match its line in colour-live/SHA256SUMS.txt, else it is not used.
#   --ph-dir DIR        where the .ph files are (default colour-live/ph)
#   --seconds N         per run, 5..120 (default 20)        --rounds N   1..5 (default 1)
#   --dec7 N            decoder bits of every run (default 0); a variant adds its own bit (ownlvl 128, luma_fir 256,
#                       aamp 512; the value is read from the source). The status line dec7= shows what ran.
#   --writer            also run writer c1 on the video plane (VOP 0, right eyepiece) and report its fields. Checked on
#                       01.00.1400 only (colour_replay.sh); on 01.00.1600 + Visor it is untested: leave it off there.
#   --ref REV           add variant "ref": the daemon built from git revision REV of colour-live (must be EQUAL to
#                       that revision's SHA256SUMS.txt, e.g. 63b7300 = the build that ran on 12.12.2026)
#   --allow-base-diff   go on when this tree's default build is not the one in SHA256SUMS.txt (it is then the tree's
#                       default decoder, not the 12.12.2026 build; the table says so)
#   --out DIR           local output folder (default $HOME/live_ab_runs/ab_YYYYMMDD-HHMMSS: outside the repository,
#                       so build folders, footprint dumps and name lists are never committed by accident)
#   --allow-dirty       build even when colour-live/source (or tools/gen_bars_ph.c) differs from git HEAD; the hash
#                       of the source files is written in built.sha256 and in the table header either way
# Env: LAB_ADB (adb program, default adb), Z (python with ziglang 0.17.1, as rebuild.sh), LAB_LOCK (lock folder, the
#   same as release v0.3.1 by default, so the two never run at once), LAB_FP_PATHS (more paths for the read-only
#   footprint, space separated; e.g. Visor's folder if you know it), LAB_VISOR_RE (process names that mean "a mod is
#   running", default visor|tinkerglass|tgd|tg-usbd), LAB_R_TIMEOUT (seconds for each short control command, default
#   60), LAB_FP_TIMEOUT (seconds for the read-only footprint read, default 300; raise it when LAB_FP_PATHS is large,
#   so a slow but still-answering read is not reported as a lost adb).
#
# Writes on the goggles (all removed on exit: normal end, Ctrl+C, error):
#   /data/local/tmp/odji/lab_d_<variant>, lab_writer, lab_in_<input>.ph, lab_st.txt(.tmp)   and /tmp/lab_rows.shm (RAM)
#   /data/local/tmp/odji itself only if it was missing (then removed again if empty)
#   --writer: the video plane 4 (VOP 0) while the writer runs; it releases the plane on exit (checked after each run).
#   The writer columns are the writer's own fsync counters (fields, complete); there is no display writeback capture
#   (no plane 7 dump as in wrb_colour.sh): the bench does not look at the picture.
# Nothing else: no radio, no RX gain, no SELinux, no /vendor, no cali/env/NVRAM, no Visor file, no fb_gui_hide
# (the writer runs with --no-gui-hide). The names in /data/local/tmp, /data/local/tmp/odji and /tmp are listed before
# and after: the script says whether they are the same at the end.
# The device: exactly one adb device at the start, ro.product.device exactly e3t_zv902; every later adb call goes to
# that device only (adb -s, its serial is kept in memory and masked in every file and message). A second device
# plugged in later is ignored; if the goggles disconnect, the calls fail and the cleanup says what may remain.
# Undo by hand if the PC lost the connection midway (only the goggles connected):
#   adb shell 'for n in $(ls /data/local/tmp/odji | grep "^lab_d_") lab_writer; do for p in $(pidof $n); do kill $p; done; done'
#   adb shell 'rm -f /data/local/tmp/odji/lab_* /tmp/lab_rows.shm'
#   then switch the goggles off and on (the plane and the RAM file do not survive a power-off; the files are removed above).
set -u
export MSYS_NO_PATHCONV=1      # Git Bash must not turn /data/local/tmp into a Windows path
export LC_ALL=C

# ------------------------------------------------------------------------------------------------ arguments
MODE=""; VARS=base,hot_neon,neon_hot,ownlvl,aamp,luma_fir; INPUTS=cbars,s8_6; PHD=""; SECS=20; ROUNDS=1; D7B=0
WRITER=0; REF=""; ALLOWDIFF=0; OUTARG=""; ALLOWDIRTY=0
exec 3>&1 4>&2                 # the terminal: the cleanup writes its report here even if Ctrl+C came during a redirect
usage() { sed -n '3,/^set -u/p' "$0" | grep '^#' | sed 's/^# \{0,1\}//'; }
need() { [ $# -ge 2 ] && [ -n "$2" ] || { echo "$1 needs a value"; exit 64; }; }
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) MODE=dry;;
    --build-only) MODE=build;;
    --accept-risk) MODE=run;;
    --variants) need "$@"; VARS=$2; shift;;
    --inputs) need "$@"; INPUTS=$2; shift;;
    --ph-dir) need "$@"; PHD=$2; shift;;
    --seconds) need "$@"; SECS=$2; shift;;
    --rounds) need "$@"; ROUNDS=$2; shift;;
    --dec7) need "$@"; D7B=$2; shift;;
    --writer) WRITER=1;;
    --ref) need "$@"; REF=$2; shift;;
    --allow-base-diff) ALLOWDIFF=1;;
    --allow-dirty) ALLOWDIRTY=1;;
    --out) need "$@"; OUTARG=$2; shift;;
    -h|--help) usage; exit 0;;
    *) echo "unknown argument $1 (see --help)"; exit 64;;
  esac; shift
done
case "$SECS$ROUNDS$D7B" in ''|*[!0-9]*) echo "--seconds, --rounds and --dec7 must be whole numbers"; exit 64;; esac
SECS=$((10#$SECS)); ROUNDS=$((10#$ROUNDS)); D7B=$((10#$D7B))
[ "$SECS" -ge 5 ] && [ "$SECS" -le 120 ] && [ "$ROUNDS" -ge 1 ] && [ "$ROUNDS" -le 5 ] || { echo "--seconds 5..120, --rounds 1..5"; exit 64; }
[ "$D7B" -le 65535 ] || { echo "--dec7 0..65535"; exit 64; }
[ "$WRITER" = 1 ] && [ "$SECS" -lt 10 ] && { echo "--writer needs --seconds 10 or more"; exit 64; }
case "$REF" in *[!A-Za-z0-9._/-]*) echo "--ref: a commit, tag or branch name"; exit 64;; esac
if [ -z "$MODE" ]; then
  usage
  cat << 'RISK_NOTICE_END'

RISK NOTICE. An unofficial experiment, not made or supported by DJI. This bench copies programs to
/data/local/tmp/odji on your goggles and runs them as root (no radio; with --writer it also draws on the video plane).
It removes them on exit, and switching the goggles off and on clears everything else it does. No warranty: you use
it at your own risk. Nothing was done. Read the above, try --dry-run, then start again with --accept-risk
(an AI agent may add --accept-risk only after its human has read this and said yes).
RISK_NOTICE_END
  exit 2
fi

# ------------------------------------------------------------------------------------------------ the tree
HERE=$(cd "$(dirname "$0")" && pwd)                 # colour-live/tools
CL=$(cd "$HERE/.." && pwd)                          # colour-live
SRC=$CL/source; RB=$SRC/rebuild.sh; SUMS=$CL/SHA256SUMS.txt; STREAM=$SRC/daemon_c1/stream
REPO=$(cd "$CL/.." && pwd)
for f in "$RB" "$SUMS" "$STREAM/cvbs_stream.c" "$STREAM/cvbs_stream_impl.h" "$HERE/gen_bars_ph.c"; do
  [ -f "$f" ] || { echo "missing $f (run from a checkout of the repository)"; exit 3; }
done
win() { (cd "$1" && { pwd -W 2> /dev/null || pwd; }); }   # a folder in the C:/ form adb.exe and zig need on Windows
sumof() { awk -v f="$1" '{ sub(/\r$/, ""); n = $2; sub(/^\*/, "", n); if (n == f) print $1 }' "$SUMS" | head -1; }
hsha() { sha256sum "$1" 2> /dev/null | cut -c1-64; }

# variant table: cflags | switches that must be compile-time switches in the source | dec7 bit macro (impl.h)
vspec() {
  VF=""; VM=""; VR=""
  case "$1" in
    base) ;;
    neon) VF="-DCVS_NEON=1"; VM="CVS_NEON";;
    hot_neon) VF="-DCVS_HOT_NEON=1"; VM="CVS_HOT_NEON";;
    neon_hot) VF="-DCVS_NEON=1 -DCVS_HOT_NEON=1"; VM="CVS_NEON CVS_HOT_NEON";;
    ownlvl) VF="-DCVS_OWNLVL=1"; VM="CVS_OWNLVL"; VR="CVS_R7_OWNLVL";;
    aamp) VF="-DCVS_AAMP=1"; VM="CVS_AAMP"; VR="CVS_R7_AAMP";;
    luma_fir) VF="-DCVS_LUMA_FIR=1"; VM="CVS_LUMA_FIR"; VR="CVS_R7_LUMAFIR";;
    ref) ;;
    *) return 1;;
  esac; return 0; }
in_src() { # $1 macro: used in an #if/#ifdef/#ifndef/#elif of the decoder source
  cat "$STREAM"/*.c "$STREAM"/*.h 2> /dev/null | tr -d '\r' |
    grep -qE "^[[:space:]]*#[[:space:]]*(if|ifdef|ifndef|elif)([[:space:]]|\().*\b$1\b"; }
r7bit() { # $1 macro -> its value in decimal (from "#define NAME 0x...u"), empty if not defined
  local v; v=$(tr -d '\r' < "$STREAM/cvbs_stream_impl.h" | awk -v n="$1" '$1 == "#define" && $2 == n { print $3; exit }' | sed 's/[uUlL]*$//')
  case "$v" in 0x[0-9a-fA-F]*|[0-9]*) echo $((v));; *) echo "";; esac; }

# the source state (read-only): git HEAD, whether colour-live/source differs from it, and a hash of the files built
SRC_GIT=$(git -C "$REPO" rev-parse --short HEAD 2> /dev/null || echo "")
if [ -z "$SRC_GIT" ]; then SRC_GIT="no git"; SRC_DIRTY=1
elif [ -n "$(git -C "$REPO" status --porcelain --untracked-files=all -- colour-live/source colour-live/tools/gen_bars_ph.c 2> /dev/null)" ]; then SRC_DIRTY=1
else SRC_DIRTY=0; fi
# a hash of the files that are built, so it is a function of the commit (plus any local changes), not of leftover
# build artifacts: list the files through git (tracked + untracked-but-not-ignored, the same set that SRC_DIRTY uses),
# so an ignored colour-live/source/build/... file cannot change it. Fall back to find only when there is no git.
if [ "$SRC_GIT" = "no git" ]; then
  SRC_SHA=$( (cd "$CL" && find source tools/gen_bars_ph.c -type f | LC_ALL=C sort |
    while IFS= read -r f; do printf '%s  %s\n' "$(sha256sum "$f" | cut -c1-64)" "$f"; done) | sha256sum | cut -c1-64)
else
  SRC_SHA=$( (cd "$CL" && { git ls-files -z -- source tools/gen_bars_ph.c
      git ls-files -z --others --exclude-standard -- source tools/gen_bars_ph.c; } | LC_ALL=C sort -z -u |
    while IFS= read -r -d '' f; do [ -f "$f" ] && printf '%s  %s\n' "$(sha256sum "$f" | cut -c1-64)" "$f"; done) | sha256sum | cut -c1-64)
fi
SRC_DESC="$SRC_GIT$([ "$SRC_DIRTY" = 1 ] && [ "$SRC_GIT" != "no git" ] && echo ' + LOCAL CHANGES in colour-live/source'), source files sha ${SRC_SHA:0:16}"

# the plan: which variants exist in this tree (read-only)
PLAN=""; SKIP=""
IFS=',' read -r -a VLIST <<< "$VARS"
[ -n "$REF" ] && VLIST+=(ref)
for v in "${VLIST[@]}"; do
  vspec "$v" || { echo "unknown variant '$v' (base neon hot_neon neon_hot ownlvl aamp luma_fir)"; exit 64; }
  case " $PLAN " in *" $v "*) continue;; esac
  miss=""; for m in $VM; do in_src "$m" || miss="$miss $m"; done
  if [ -n "$miss" ]; then SKIP="$SKIP $v(not in this tree:$miss)"; continue; fi
  if [ -n "$VR" ] && [ -z "$(r7bit "$VR")" ]; then SKIP="$SKIP $v(no $VR in cvbs_stream_impl.h)"; continue; fi
  PLAN="$PLAN $v"
done
case " $PLAN " in *" base "*) ;; *) PLAN=" base$PLAN";; esac      # base is always built: the reference of every check
PLAN=${PLAN# }
d7of() { vspec "$1"; local b=0; [ -n "$VR" ] && b=$(r7bit "$VR"); echo $((D7B | b)); }

IFS=',' read -r -a ILIST <<< "$INPUTS"
for i in "${ILIST[@]}"; do case "$i" in cbars|s8_1|s8_6) ;; *) echo "unknown input '$i' (cbars s8_1 s8_6)"; exit 64;; esac; done
phname() { case "$1" in cbars) echo cbars_full.ph;; s8_1) echo s8_1_15m36.ph;; s8_6) echo s8_6_15m36.ph;; esac; }
[ -n "$PHD" ] || PHD=$CL/ph

T=/data/local/tmp/odji; SHM=/tmp/lab_rows.shm; ST=$T/lab_st.txt
LOOPS=20000                 # s8_6 is 10.9 ms long: 20000 loops cover 120 s
VISOR_RE=${LAB_VISOR_RE:-visor|tinkerglass|tgd|tg-usbd}
FP_PATHS="/vendor/tinkerglass /data/tinkerglass /data/vendor/tinkerglass /data/shramko-analog /cache/upgrade_test /vendor/lib64/gps.default.so /vendor/etc/init ${LAB_FP_PATHS:-}"
NRUN=$(( $(echo "$PLAN" | wc -w) * ${#ILIST[@]} * 2 * ROUNDS ))

if [ "$MODE" = dry ]; then
  echo "== live_ab_bench --dry-run: nothing is built, pushed or run; no file is written"
  echo "tree: $REPO ($SRC_DESC)"
  [ "$SRC_DIRTY" = 1 ] && echo "  the source is not a clean git commit: a real run refuses unless --allow-dirty (then the hash above is recorded)"
  echo "variants built (daemon c1 from colour-live/source, zig 0.17.1 via rebuild.sh):"
  for v in $PLAN; do vspec "$v"
    if [ "$v" = ref ]; then printf "  %-9s git archive %s colour-live -> its own rebuild.sh, must print EQUAL      dec7 %s\n" ref "$REF" "$(d7of ref)"
    else printf "  %-9s DAEMON_CFLAGS='%s'%*s dec7 %s\n" "$v" "$VF" $((30 - ${#VF})) "" "$(d7of "$v")"; fi
  done
  [ -n "$SKIP" ] && echo "skipped:$SKIP"
  echo "  base is built twice (must be the same bytes) and compared with SHA256SUMS.txt ($(sumof daemon_s2_sdr_daemon_c1 | cut -c1-16)...):"
  echo "  EQUAL = the 12.12.2026 goggles build; DIFF = this tree's default decoder differs (needs --allow-base-diff)."
  echo "  a flag variant whose daemon has the same bytes as base is skipped (the switch did nothing)."
  echo "inputs (each must match colour-live/SHA256SUMS.txt):"
  for i in "${ILIST[@]}"; do n=$(phname "$i"); printf "  %-6s %s/%s  sha %s...%s\n" "$i" "$PHD" "$n" "$(sumof "$n" | cut -c1-16)" \
    "$([ "$i" = cbars ] && [ ! -f "$PHD/$n" ] && echo ' (missing: would be made from tools/gen_bars_ph.c with zig cc -O2 -ffp-contract=off)')"; done
  echo "goggles (adb program: ${LAB_ADB:-adb}), in this order:"
  echo "  1 checks, all read-only: exactly one adb device; ro.product.device exactly e3t_zv902 (from then on every adb"
  echo "    call is pinned to that device with adb -s; the serial is never printed or kept in a file); root shell; dji_glasses"
  echo "    running (pid, or init state when SELinux hides it); no analog/tinkerglass/Visor-like process ($VISOR_RE);"
  echo "    no lab_* files left; /data free > 60000 KB; crash dump count; load; firmware build number"
  echo "  2 footprint (read-only SHA-256 of every file) of: $FP_PATHS"
  echo "    + mounts + process names like '$VISOR_RE' + libraries in dji_glasses; taken again after every variant and at"
  echo "    the end: any change = STOP (cleanup still runs)"
  echo "  3 names in /data/local/tmp, $T, /tmp listed (compared at the end)"
  echo "  4 push lab_d_<variant>$([ "$WRITER" = 1 ] && echo ', lab_writer'), lab_in_<input>.ph to $T; every SHA-256 on the goggles must equal the build"
  echo "  5 $NRUN runs of $SECS s: rounds $ROUNDS x inputs (${ILIST[*]}) x variants ($PLAN) x colour (0 1):"
  echo "      sh -c 'timeout $((SECS + 30)) ./lab_d_<v> --replay $T/lab_in_<i>.ph --realtime --loop $LOOPS --seconds $SECS \\"
  echo "             --status $ST --shm $SHM --colour <0|1> --dec7 <n>; echo rc=\$?; times'"
  [ "$WRITER" = 1 ] && echo "      + 2 s later: ./lab_writer --shm $SHM --fsync --no-gui-hide --seconds $((SECS - 6)); then plane 4 must read order 0, alpha 0"
  echo "    after each run: dji_glasses unchanged, no new crash dump, lab_d_<v> SHA-256 unchanged"
  echo "  6 cleanup (also on Ctrl+C / error; it never stops halfway): kill lab_* programs, rm $T/lab_* $SHM, rmdir $T if"
  echo "    this run made it; names compared with step 3; footprint compared with step 2; dji_glasses and crash dumps"
  echo "    reported; if adb no longer answers it says so, skips the rest and prints the undo; the lock is always released"
  echo "    end: LIVE-AB-BENCH-DONE rc=0 on a clean run; any other rc is a problem. rc=1 a STOP during the run (adb"
  echo "      lost mid-run, a SHA-256/plane check, or a footprint change); rc=4 the run itself was clean but adb was"
  echo "      lost during cleanup or lab_ files were left; rc=5 names/footprint/dji_glasses/crash dumps changed after"
  echo "      an otherwise clean run; rc=3 a precondition stopped it before any write (two devices, lock held, ...)"
  echo "writes on the goggles: only the files of step 4, $ST(.tmp) and $SHM$([ "$WRITER" = 1 ] && echo '; the video plane while the writer runs')"
  echo "  undo by hand: adb shell 'rm -f $T/lab_* $SHM', then power the goggles off and on"
  echo "local output (not created now): ${OUTARG:-\$HOME/live_ab_runs/ab_<date-time>}"
  exit 0
fi

# ------------------------------------------------------------------------------------------------ build (PC)
if [ "$SRC_DIRTY" = 1 ] && [ "$ALLOWDIRTY" = 0 ]; then
  echo "STOP: the source is not a clean git commit ($SRC_DESC): the bytes built would not be reproducible from"
  echo "  any commit. Commit or stash the changes, or add --allow-dirty (the source hash is then recorded)."; exit 3; fi
O=${OUTARG:-${HOME:-$REPO/..}/live_ab_runs/ab_$(date +%Y%m%d-%H%M%S)}
mkdir -p "$O" || { echo "cannot create $O"; exit 3; }
O=$(win "$O"); mkdir -p "$O/build" "$O/ph"
LOG=$O/log.txt
say() { echo "$(date +%T) $*" | tee -a "$LOG"; }
say "live_ab_bench $MODE: tree $REPO ($SRC_DESC), out $O"
case "$O/" in "$(win "$REPO")"/*) say "note: --out is inside the repository; do not commit it";; esac
[ -n "$SKIP" ] && say "skipped:$SKIP"

zigcc() { if [ -n "${Z:-}" ]; then "$Z" -m ziglang cc "$@"; elif command -v zig > /dev/null 2>&1; then zig cc "$@"; else "${PY:-python3}" -m ziglang cc "$@"; fi; }
build_one() { # $1 variant -> $O/build/$1/daemon_s2_sdr_daemon_c1 (+ writer); BRES = EQUAL | DIFF (rebuild.sh, daemon)
  local v=$1 bd=$O/build/$1 rbs=$RB
  vspec "$v"; mkdir -p "$bd"
  if [ "$v" = ref ]; then
    rm -rf "$O/ref_src"; mkdir -p "$O/ref_src"
    git -C "$REPO" archive "$REF" colour-live | tar -x -C "$O/ref_src" || { say "STOP: git archive $REF failed"; exit 3; }
    rbs=$O/ref_src/colour-live/source/rebuild.sh
  fi
  # shellcheck disable=SC2030  # DAEMON_CFLAGS is meant for rebuild.sh only
  ( export DAEMON_CFLAGS="$VF"; bash "$rbs" "$bd" ) > "$O/build/build_$v.log" 2>&1
  [ -f "$bd/daemon_s2_sdr_daemon_c1" ] || { say "STOP: the build of $v made no daemon (see $O/build/build_$v.log)"; exit 3; }
  BRES=$(grep -E '^(EQUAL|DIFF) +daemon_s2_sdr_daemon_c1' "$O/build/build_$v.log" | awk '{ print $1 }' | head -1); }

declare -A DSHA BUILT
build_one base; cmp0=$BRES; BUILT[base]=$cmp0; DSHA[base]=$(hsha "$O/build/base/daemon_s2_sdr_daemon_c1")
say "$(head -1 "$O/build/build_base.log")"
mkdir -p "$O/build/base_again"
# shellcheck disable=SC2031
( export DAEMON_CFLAGS=""; bash "$RB" "$O/build/base_again" ) > "$O/build/build_base_again.log" 2>&1
[ "$(hsha "$O/build/base_again/daemon_s2_sdr_daemon_c1")" = "${DSHA[base]}" ] ||
  { say "STOP: two builds of base differ: the build is not reproducible here (see $O/build/)"; exit 3; }
if [ "$cmp0" = EQUAL ]; then say "base: EQUAL to SHA256SUMS.txt (the build that ran on the goggles on 12.12.2026), ${DSHA[base]:0:16}"
elif [ "$ALLOWDIFF" = 1 ]; then say "base: DIFF from SHA256SUMS.txt: this tree's DEFAULT decoder (${DSHA[base]:0:16}) is not the 12.12.2026 build (--allow-base-diff)"
else say "STOP: base is DIFF from SHA256SUMS.txt (${DSHA[base]:0:16}): this tree's default decoder is not the 12.12.2026 build. Check the tree; to bench it anyway add --allow-base-diff (and --ref 63b7300 for the 12.12 build)"; exit 3; fi
WR=$O/build/base/sdr_plane_out_c1; WSHA=$(hsha "$WR")
[ -n "$WSHA" ] || { say "STOP: no writer built"; exit 3; }
say "writer c1 $(grep -E '^(EQUAL|DIFF) +sdr_plane_out_c1' "$O/build/build_base.log" | awk '{ print $1 }') ${WSHA:0:16} (a DIFF here is the known build-folder string; the bytes pushed are the ones built now)"
RUNV=base
for v in $PLAN; do
  [ "$v" = base ] && continue
  build_one "$v"; c=$BRES; BUILT[$v]=$c; DSHA[$v]=$(hsha "$O/build/$v/daemon_s2_sdr_daemon_c1")
  if [ "$v" = ref ]; then
    [ "$c" = EQUAL ] || { say "ref ($REF): $c from its own SHA256SUMS.txt: skipped"; continue; }
  elif [ "${DSHA[$v]}" = "${DSHA[base]}" ]; then say "$v: same bytes as base (the switch did nothing in this tree): skipped"; continue; fi
  if [ "$v" = ref ]; then say "ref: $REF built ${DSHA[$v]:0:16}, EQUAL to that revision's SHA256SUMS.txt, dec7 $(d7of ref)"
  else say "$v: built ${DSHA[$v]:0:16} ($c from SHA256SUMS.txt, as expected for a flag build), dec7 $(d7of "$v")"; fi
  RUNV="$RUNV $v"
done
{ for v in $RUNV; do echo "${DSHA[$v]}  build/$v/daemon_s2_sdr_daemon_c1"; done; echo "$WSHA  build/base/sdr_plane_out_c1"
  echo "# source: $SRC_DESC; full source files sha $SRC_SHA"; } > "$O/built.sha256"

# inputs: only files whose SHA-256 is the one in SHA256SUMS.txt
declare -A IPATH; NIN=0; INOK=""
for i in "${ILIST[@]}"; do
  n=$(phname "$i"); want=$(sumof "$n"); f=$PHD/$n
  if [ ! -f "$f" ] && [ "$i" = cbars ]; then
    ext=""; case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) ext=.exe;; esac
    f=$O/ph/$n
    zigcc -O2 -ffp-contract=off -I"$(win "$STREAM")" -o "$O/ph/gen_bars_ph$ext" "$(win "$HERE")/gen_bars_ph.c" > "$O/ph/gen.log" 2>&1 &&
      "$O/ph/gen_bars_ph$ext" "$f" --secs 3 --stall none --cgaps 0 --full --cbars >> "$O/ph/gen.log" 2>&1
  fi
  if [ ! -f "$f" ]; then say "input $i: no $PHD/$n: not used (copy it there; s8_* come from tools/iq1_to_ph on demod/data/s8_*.iq)"; continue; fi
  got=$(hsha "$f")
  if [ -z "$want" ] || [ "$got" != "$want" ]; then say "input $i: $f sha ${got:0:16} is not ${want:0:16} (SHA256SUMS.txt): not used"; continue; fi
  IPATH[$i]=$f; NIN=$((NIN + 1)); INOK="$INOK $i"; say "input $i: $n ${got:0:16} OK"
done
if [ "$MODE" = build ]; then say "build-only: variants $RUNV, inputs ${INOK:- none usable}; list in $O/built.sha256; the goggles were not touched"; exit 0; fi
[ "$NIN" -gt 0 ] || { say "STOP: no usable input"; exit 3; }

# ------------------------------------------------------------------------------------------------ goggles
ADB=${LAB_ADB:-adb}
PIN=()                          # becomes (-s <serial>) once the goggles are identified; the serial is never printed
SER=""; ATO=""; TMO=$(command -v timeout 2> /dev/null || true)
FPTO=${LAB_FP_TIMEOUT:-300}     # a longer timeout for the footprint read (R "$FPR"): it hashes many files and is slow
                                # by nature, so give it more than RTO; a read still answering under FPTO is not a loss
RTO=${LAB_R_TIMEOUT:-60}        # a timeout for every short control command (R): a hung adb during the runs is caught
                                # here instead of waiting for Ctrl+C. The long replay/writer calls go through A, not R,
                                # and keep the remote bound (the remote `timeout`/`--seconds`); they also carry a local
                                # adb bound of SECS+60 (set as ATO on the call), above the remote SECS+30 / SECS-6, so
                                # the remote limit fires first on a healthy run and the local one only catches a hung
                                # adb client. Both need a `timeout` program; without one (macOS, no coreutils) there is
                                # no local bound, as before.
A() { # 3>&- 4>&-: never pass the terminal fds (opened at `exec 3>&1 4>&2`) to adb or to the adb server it may
      # start, or a piped run (`| tee`) on Linux/macOS would hang on the server holding fd 3/4 open until adb kill-server
  if [ -n "$ATO" ] && [ -n "$TMO" ]; then "$TMO" "$ATO" "$ADB" ${PIN[@]+"${PIN[@]}"} "$@" 3>&- 4>&-; else "$ADB" ${PIN[@]+"${PIN[@]}"} "$@" 3>&- 4>&-; fi; }
R() { # one remote command, CR removed; returns 1 and marks $O/adb_fail when its end marker did not come back (adb gone)
  local o; o=$( [ -n "$ATO" ] || ATO=$RTO; A shell "$1; echo @lab_end@" 2> /dev/null | tr -d '\r' )
  case "$o" in *@lab_end@) printf '%s' "${o%@lab_end@}";; *) printf '%s' "$o"; : > "$O/adb_fail"; return 1;; esac; }
adb_ok() { [ ! -e "$O/adb_fail" ] || { say "STOP: adb stopped answering (goggles disconnected, or another device took over?)"; exit 1; }; }
dsha() { R "sha256sum $1 2>/dev/null" | cut -c1-64; }
mask() { # replace the device serial in local files (adb error messages name it); the serial never goes to a file
  [ -n "$SER" ] || return 0; local f
  for f in "$@"; do [ -f "$f" ] || continue
    awk -v s="$SER" '{ o = ""; r = $0; while ((i = index(r, s)) > 0) { o = o substr(r, 1, i - 1) "[serial]"; r = substr(r, i + length(s)) } print o r }' \
      "$f" > "$f.m" 2> /dev/null && mv -f "$f.m" "$f"; done; }
UNDO="adb shell 'for n in \$(ls $T | grep \"^lab_d_\") lab_writer; do for p in \$(pidof \$n); do kill \$p; done; done; rm -f $T/lab_* $SHM'"
LOCK=${LAB_LOCK:-${TMP:-/tmp}/shramko-analog-goggles.lock}; HAVE_LOCK=0
"$ADB" version > /dev/null 2>&1 3>&- 4>&- || { say "STOP: adb not found (set LAB_ADB)"; exit 3; }
"$ADB" start-server > /dev/null 2>&1 3>&- 4>&- || true   # start the server now with fd 3/4 closed, so no later adb call does

FPR="ulimit -c 0; echo SE\|\$(getenforce 2>&1); for p in $FP_PATHS; do if [ ! -e \"\$p\" ] && [ ! -L \"\$p\" ]; then echo \"X|\$p|\$(ls -d \"\$p\" 2>&1 | grep -qi denied && echo denied || echo absent)\"; continue; fi; find \"\$p\" -xdev 2>&1 | while IFS= read -r e; do if [ -L \"\$e\" ]; then echo \"L|\$e|\$(readlink \"\$e\")\"; elif [ -d \"\$e\" ]; then echo \"D|\$e|\$(stat -c '%a %u:%g' \"\$e\" 2>&1)\"; elif [ -f \"\$e\" ]; then s=\$(stat -c %s \"\$e\" 2>&1); if [ \"\$s\" -le 67108864 ] 2>/dev/null; then h=\$(sha256sum \"\$e\" 2>&1 | cut -d' ' -f1); else h=big; fi; echo \"F|\$e|\$s|\$(stat -c '%a %u:%g' \"\$e\" 2>&1)|\$h\"; else echo \"O|\$e\"; fi; done; done; grep -E ' (/vendor|/data|/cache|/system) ' /proc/mounts | sed 's/^/M|/'; for d in /proc/[0-9]*; do c=\$(cat \$d/comm 2>/dev/null); echo \"\$c\" | grep -qiE '$VISOR_RE' && echo \"P|\$c|\$(readlink \$d/exe 2>/dev/null)\"; done; g=\$(pidof dji_glasses); [ -n \"\$g\" ] && grep -o '/[^ ]*[.]so' /proc/\$g/maps 2>/dev/null | sort -u | sed 's/^/S|/'; echo 'END|ok'"
fp_snap() { ATO=$FPTO R "$FPR" | LC_ALL=C sort -u > "$O/fp_$1.txt"; grep -q '^END|ok$' "$O/fp_$1.txt"; }   # 1: the read did not finish; never exits. FPTO (not RTO) bounds it, so a slow-but-alive read is not a false loss
fp_same() { # $1 label: compare with fp_0; any change = STOP
  fp_snap "$1" || { adb_ok; say "STOP: footprint read $1 did not finish ($O/fp_$1.txt)"; exit 1; }
  if ! cmp -s "$O/fp_0.txt" "$O/fp_$1.txt"; then FP_BAD=1
    diff "$O/fp_0.txt" "$O/fp_$1.txt" | grep '^[<>]' | head -8 | sed 's/^/    /' | tee -a "$LOG"
    say "STOP: the footprint changed ($1): Visor/firmware files, mounts or mod processes differ from the start. Nothing more runs; send $O"; exit 1; fi
  echo "  footprint $1: same ($(grep -c '^F|' "$O/fp_$1.txt") files hashed)" >> "$LOG"; }
names() { R "echo '# /data/local/tmp'; ls -A /data/local/tmp 2>&1; echo '# $T'; ls -A $T 2>&1; echo '# /tmp'; ls -A /tmp 2>&1" > "$O/names_$1.txt"; }
svc_ok() { [ -n "$GP0" ] && R "pidof dji_glasses" | grep -qx "$GP0" && return 0
  [ -z "$GP0" ] && [ "$(R 'getprop init.svc.dji_glasses')" = running ]; }
cores() { R "ls /blackbox/system/coredump/ 2>/dev/null | wc -l" | tr -d ' '; }
plane4() { R 'grep -A4 "plane 4 - video" /proc/display/plane | tail -1'; }

STARTED=0; T_MADE=0; FP_BAD=0; GP0=""; CORES0=""; PUSHED=""
cleanup() { # never exits before its end: the report, the undo hint, the lock and the DONE line always come
  local rc=$? lost=0 endbad=0 left="" wc fpm="not compared (stopped on a change)" l gp ic cr
  exec 1>&3 2>&4                                  # back to the terminal: Ctrl+C may have come during a "> file" call
  trap '' INT TERM HUP PIPE; trap - EXIT; set +u
  ATO=30                                          # from here no adb call may hang the cleanup
  for j in $(jobs -p); do kill "$j" 2> /dev/null; done
  if [ "$STARTED" = 1 ]; then
    rm -f "$O/adb_fail"
    if [ "$(R 'echo alive')" != alive ]; then lost=1
    else
      # Once any adb call here times out it marks $O/adb_fail; from that point skip the remaining adb calls, so a hung
      # adb cannot drag the cleanup out to one 30 s timeout per call (and cannot raise a false "plane 4 not released").
      R "for n in $PUSHED; do for p in \$(pidof \$n); do kill \$p; done; done" > /dev/null; sleep 1
      [ -e "$O/adb_fail" ] || R "for n in $PUSHED; do for p in \$(pidof \$n); do kill -9 \$p; done; done" > /dev/null
      if [ "$WRITER" = 1 ] && [ ! -e "$O/adb_fail" ]; then l=$(plane4)
        [ -e "$O/adb_fail" ] || echo "$l" | grep -q 'order: 0, alpha: 0' || say "!!! plane 4 not released (${l:-no answer}): power the goggles off and on"; fi
      [ -e "$O/adb_fail" ] || R "rm -f $T/lab_* $SHM" > /dev/null
      [ -e "$O/adb_fail" ] || { [ "$T_MADE" = 1 ] && R "rmdir $T 2>/dev/null" > /dev/null; }
      [ -e "$O/adb_fail" ] || left=$(R "ls $T/lab_* $SHM 2>/dev/null")
      if [ -e "$O/adb_fail" ]; then :
      elif names end; then
        if cmp -s "$O/names_0.txt" "$O/names_end.txt"; then wc="same names as before the run"
        else wc="NAMES DIFFER from before the run (see $O/names_0.txt and names_end.txt)"; endbad=1; diff "$O/names_0.txt" "$O/names_end.txt" | grep '^[<>]' | head -6 >> "$LOG"; fi
      else wc="not compared (the read failed)"; fi
      if [ ! -e "$O/adb_fail" ] && [ "$FP_BAD" = 0 ]; then
        if fp_snap end; then
          if cmp -s "$O/fp_0.txt" "$O/fp_end.txt"; then fpm="same as at the start"
          else fpm="CHANGED (see $O/fp_0.txt and fp_end.txt)"; endbad=1; diff "$O/fp_0.txt" "$O/fp_end.txt" | grep '^[<>]' | head -8 >> "$LOG"; fi
        else fpm="not compared (the read did not finish)"; fi; fi
      if [ ! -e "$O/adb_fail" ]; then
        gp=$(R 'pidof dji_glasses'); ic=""; [ -z "$GP0" ] && ic=" (init: $(R 'getprop init.svc.dji_glasses'))"; cr=$(cores)
        [ -n "$GP0" ] && [ -n "$gp" ] && [ "$gp" != "$GP0" ] && endbad=1       # the video service's pid changed
        [ -n "$cr" ] && [ "$cr" != "$CORES0" ] && endbad=1                     # a new crash dump appeared
      fi
      [ -e "$O/adb_fail" ] && lost=1
    fi
    if [ "$lost" = 1 ]; then
      say "cleanup: adb unreachable: files may remain on the goggles ($T/lab_*, $SHM) and lab_ programs may still run"
      say "  when adb answers again (only the goggles connected), run: $UNDO   then power the goggles off and on"
    else
      say "cleanup: ${left:-no lab_ files left} | /data/local/tmp, $T, /tmp: $wc | footprint: $fpm"
      say "dji_glasses $gp$ic (was ${GP0:-hidden}) | crash dumps $cr (was $CORES0)"
      [ -n "$left" ] && say "  files remain: run $UNDO   then power the goggles off and on"
      [ "$endbad" = 1 ] && say "  !!! end checks failed (names, footprint, dji_glasses or crash dumps differ from the start): send $O (rc=5)"
    fi
    # rc: adb lost or files left -> 4; otherwise an end-check failure -> 5; both only when the run did not already set rc
    if [ "$lost" = 1 ] || [ -n "$left" ]; then [ "$rc" = 0 ] && rc=4
    elif [ "$endbad" = 1 ]; then [ "$rc" = 0 ] && rc=5
    else say "undo by hand if anything looks wrong: $UNDO   then power the goggles off and on"; fi
  else
    say "nothing was written on the goggles"
  fi
  if [ "$HAVE_LOCK" = 1 ]; then rm -f "$LOCK/owner"; rmdir "$LOCK" 2> /dev/null || say "!!! could not remove the lock folder $LOCK: delete it by hand"; fi
  mask "$O"/*.txt
  say "LIVE-AB-BENCH-DONE rc=$rc, results in $O"; exit "$rc"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
# set HAVE_LOCK in the same && list as mkdir, with no command in between, so a signal arriving right after mkdir
# succeeds cannot leave an un-owned lock folder behind. HAVE_LOCK=1 can never fail, so the || branch runs only when
# mkdir fails -- the SC2015 "not if-then-else" case does not apply here.
# shellcheck disable=SC2015
mkdir "$LOCK" 2> /dev/null && HAVE_LOCK=1 || { say "STOP: another session holds $LOCK ($(cut -c1-90 "$LOCK/owner" 2> /dev/null)); if none runs, delete that folder"; exit 3; }
echo "live_ab_bench, pid $$, $(date '+%F %T')" > "$LOCK/owner"

# checks before any change (all read-only)
devs=$(A devices 2> /dev/null | tr -d '\r' | awk 'NR > 1 && $2 == "device" { print $1 }')
n=$(printf '%s' "$devs" | grep -c .)
[ "$n" = 1 ] || { say "STOP: $n adb devices in state 'device' (need exactly one: the goggles)"; exit 3; }
prod=$(A -s "$devs" shell getprop ro.product.device 2> /dev/null | tr -d '\r')
[ "$prod" = e3t_zv902 ] || { say "STOP: the adb device is '$prod', not exactly e3t_zv902 (DJI Goggles 3)"; exit 3; }
SER=$devs; PIN=(-s "$SER")      # from here every adb call goes to this device only
say "device: the one adb device is e3t_zv902; every later adb call is pinned to it (serial not shown)"
uid=$(R "id -u"); [ "$uid" = 0 ] || { say "STOP: the adb shell is not root (id -u '$uid'): the bench needs the service-mode root shell"; exit 3; }
FW=$(R "getprop ro.build.version.incremental")
GP0=$(R "pidof dji_glasses")
if [ -z "$GP0" ]; then [ "$(R 'getprop init.svc.dji_glasses')" = running ] || { say "STOP: dji_glasses is not running"; exit 3; }
  say "dji_glasses: pid hidden (SELinux), init state running: checked by init state"; fi
CORES0=$(cores)
mods=$(R "for d in /proc/[0-9]*; do cat \$d/comm 2>/dev/null; done" | grep -iE "^(daemon_s2_sdr_d|sdr_plane_out|lab_)|$VISOR_RE" | sort -u | tr '\n' ' ')
[ -z "$mods" ] || { say "STOP: running already: $mods(analog, tinkerglass, Visor or an old bench: they share the cores or the plane; stop them / switch Visor off, power-cycle)"; exit 3; }
left=$(R "ls $T/lab_* $SHM 2>/dev/null")
[ -z "$left" ] || { say "STOP: files of an earlier bench are on the goggles: $(echo "$left" | tr '\n' ' ')(remove: adb shell 'rm -f $T/lab_* $SHM')"; exit 3; }
fr=$(R "df /data | tail -1" | awk '{ print $4 }')
[ "${fr:-0}" -gt 60000 ] 2> /dev/null || { say "STOP: /data free ${fr:-?} KB < 60000 KB"; exit 3; }
w=$(R "touch $SHM && rm -f $SHM && echo ok"); [ "$w" = ok ] || { say "STOP: cannot create $SHM on the goggles: $w"; exit 3; }
if [ "$WRITER" = 1 ]; then p4=$(plane4)
  echo "$p4" | grep -q 'order: 0, alpha: 0' || { say "STOP: --writer: video plane 4 is in use ($p4): something else draws there (Visor? analog?)"; exit 3; }; fi
say "goggles: $prod, build $FW$([ "$FW" = 38460 ] && echo ' (01.00.1600)'), dji_glasses ${GP0:-hidden}, crash dumps $CORES0, /data free $fr KB, load $(R 'cat /proc/loadavg')"
fp_snap 0 || { adb_ok; say "STOP: footprint read 0 did not finish ($O/fp_0.txt)"; exit 1; }
say "footprint 0: $(grep -c '^F|' "$O/fp_0.txt") files hashed, $(grep -c '^X|' "$O/fp_0.txt") paths absent or closed, SELinux $(sed -n 's/^SE|//p' "$O/fp_0.txt")"
names 0
R "top -b -n 1 | head -15" > "$O/top_before.txt"
adb_ok
[ "$(R "getprop ro.product.device")" = e3t_zv902 ] || { say "STOP: the pinned device no longer reads e3t_zv902"; exit 3; }

# the only writes start here
STARTED=1
[ "$(R "[ -d $T ] && echo yes")" = yes ] || T_MADE=1
R "mkdir -p $T" > /dev/null
push_ok() { # $1 host file, $2 remote path, $3 expected sha (from the build list)
  [ "$(hsha "$1")" = "$3" ] || { say "STOP: $1 changed on the PC since the build"; exit 1; }
  A push "$1" "$2" > /dev/null 2>&1 || { say "STOP: push $2 failed"; exit 1; }
  [ "$(dsha "$2")" = "$3" ] || { adb_ok; say "STOP: SHA-256 of $2 on the goggles is not ${3:0:16}"; exit 1; }; }
for v in $RUNV; do PUSHED="$PUSHED lab_d_$v"; push_ok "$O/build/$v/daemon_s2_sdr_daemon_c1" "$T/lab_d_$v" "${DSHA[$v]}"; done
[ "$WRITER" = 1 ] && { PUSHED="$PUSHED lab_writer"; push_ok "$WR" "$T/lab_writer" "$WSHA"; }
R "chmod 755 $T/lab_d_* $([ "$WRITER" = 1 ] && echo "$T/lab_writer")" > /dev/null
for i in $INOK; do push_ok "${IPATH[$i]}" "$T/lab_in_$i.ph" "$(hsha "${IPATH[$i]}")"; done
say "pushed and checked on the goggles: $(for v in $RUNV; do printf '%s %s | ' "$v" "${DSHA[$v]:0:12}"; done)$([ "$WRITER" = 1 ] && echo "writer ${WSHA:0:12} | ")inputs$INOK"

cpu_s() { # times output (rc= line, then self, then children) -> children user+sys seconds
  awk '/^rc=/ { f = 1; k = 0; next } f { k++; if (k == 2) { t = 0; n = 0; s = $0
      while (match(s, /[0-9]+m ?[0-9.]+s/)) { x = substr(s, RSTART, RLENGTH); split(x, a, "m"); sub(/s$/, "", a[2]); t += a[1] * 60 + a[2]; n++; s = substr(s, RSTART + RLENGTH) }
      if (n == 2) printf "%.2f", t; exit } }' "$1"; }
KEYS="dec7 colour colour_rows lines records drop_records dec_ns_per_sample_x100 ns_per_sample_total_x100 x_realtime_x100 age_p50_us age_p99_us wall_ms"
HDR="round input variant colour dec7 dec_ns/smp total_ns/smp xRT_% cpu_% drop_rec drop_% colour_rows lines age_p50_ms age_p99_ms wr_fields wr_complete wr_cpu_% rc"
echo "$HDR" | tr ' ' ',' > "$O/table.csv"
run_one() { # $1 round $2 input $3 variant $4 colour
  local r=$1 i=$2 v=$3 c=$4 d7 tag=$1_$2_$3_c$4 dp k
  d7=$(d7of "$v"); [ "$v" = ref ] && d7=$D7B
  [ "$(dsha "$T/lab_d_$v")" = "${DSHA[$v]}" ] || { adb_ok; say "STOP: lab_d_$v on the goggles no longer has its SHA-256"; exit 1; }
  R "rm -f $ST $ST.tmp $SHM" > /dev/null
  ATO=$((SECS + 60)) A shell "ulimit -c 0; cd $T && sh -c 'timeout $((SECS + 30)) ./lab_d_$v --replay $T/lab_in_$i.ph --realtime --loop $LOOPS --seconds $SECS --status $ST --shm $SHM --colour $c --dec7 $d7; echo rc=\$?; times'" > "$O/d_$tag.txt" 2>&1 &
  dp=$!
  if [ "$WRITER" = 1 ]; then sleep 2
    ATO=$((SECS + 60)) A shell "ulimit -c 0; cd $T && sh -c './lab_writer --shm $SHM --fsync --no-gui-hide --seconds $((SECS - 6)); echo rc=\$?; times'" > "$O/w_$tag.txt" 2>&1
  fi
  wait $dp
  mask "$O/d_$tag.txt" "$O/w_$tag.txt"
  R "cat $ST" > "$O/st_$tag.txt"; adb_ok
  declare -A K; for k in $KEYS; do K[$k]=$(grep -E "^$k=" "$O/st_$tag.txt" | tail -1 | cut -d= -f2); done
  local cpu ws wf wc wcpu=- drc
  cpu=$(cpu_s "$O/d_$tag.txt")
  drc=$(tr -d '\r' < "$O/d_$tag.txt" | grep -E '^rc=' | tail -1 | cut -d= -f2)
  wf=-; wc=-
  if [ "$WRITER" = 1 ]; then
    ws=$(tr -d '\r' < "$O/w_$tag.txt" | grep -aoE 'fsync\[final\]: fields [0-9]+, pushed at row >= [0-9-]+: [0-9]+, pushed complete: [0-9]+' | tail -1)
    wf=$(echo "$ws" | sed -n 's/.*fields \([0-9]*\),.*/\1/p'); wc=$(echo "$ws" | sed -n 's/.*pushed complete: \([0-9]*\)/\1/p')
    w=$(cpu_s "$O/w_$tag.txt"); [ -n "$w" ] && [ -n "${K[wall_ms]}" ] && wcpu=$(awk -v t="$w" -v s=$((SECS - 6)) 'BEGIN { printf "%.1f", 100 * t / s }')
    drc="$drc/w$(tr -d '\r' < "$O/w_$tag.txt" | grep -E '^rc=' | tail -1 | cut -d= -f2)"
    l=$(plane4); echo "$l" | grep -q 'order: 0, alpha: 0' || { adb_ok; say "STOP: plane 4 not released after the writer ($l)"; exit 1; }
  fi
  awk -v r="$r" -v i="$i" -v v="$v" -v c="$c" -v d7="${K[dec7]:--}" -v dn="${K[dec_ns_per_sample_x100]:-}" -v tn="${K[ns_per_sample_total_x100]:-}" \
      -v xr="${K[x_realtime_x100]:-}" -v cpu="${cpu:-}" -v wall="${K[wall_ms]:-}" -v dr="${K[drop_records]:-}" -v rec="${K[records]:-}" \
      -v cr="${K[colour_rows]:-}" -v ln="${K[lines]:-}" -v a5="${K[age_p50_us]:-}" -v a9="${K[age_p99_us]:-}" -v wf="${wf:--}" -v wc="${wc:--}" \
      -v wcpu="$wcpu" -v rc="${drc:--}" 'function x100(s) { return s == "" ? "-" : sprintf("%.2f", s / 100) }
      function ms(s) { return s == "" ? "-" : sprintf("%.2f", s / 1000) }
      BEGIN { cp = (cpu == "" || wall == "" || wall == 0) ? "-" : sprintf("%.1f", 100 * cpu / (wall / 1000))
        dp = (dr == "" || rec == "" || rec == 0) ? "-" : sprintf("%.2f", 100 * dr / rec)
        printf "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n", r, i, v, c, d7, x100(dn), x100(tn), xr == "" ? "-" : xr, cp,
          dr == "" ? "-" : dr, dp, cr == "" ? "-" : cr, ln == "" ? "-" : ln, ms(a5), ms(a9), wf, wc, wcpu, rc }' >> "$O/table.csv"
  say "round $r $i $v colour $c: $(tail -1 "$O/table.csv" | cut -d, -f5-)"
  svc_ok || { adb_ok; say "STOP: dji_glasses changed (was ${GP0:-init running})"; exit 1; }
  [ "$(cores)" = "$CORES0" ] || { adb_ok; say "STOP: a new crash dump on the goggles (was $CORES0)"; exit 1; }
  sleep 2; }

say "runs: $NRUN x $SECS s (about $(( NRUN * (SECS + 8) / 60 + 1 )) min); keep the goggles still and cool, nothing else running"
for r in $(seq 1 "$ROUNDS"); do
  for i in "${ILIST[@]}"; do [ -n "${IPATH[$i]:-}" ] || continue
    for v in $RUNV; do for c in 0 1; do run_one "$r" "$i" "$v" "$c"; done
      fp_same "r${r}_${i}_$v"
    done
  done
done
R "top -b -n 1 | head -15" > "$O/top_after.txt"
say "load after: $(R 'cat /proc/loadavg')"
{ echo "# live_ab_bench $(date '+%F %T'), build $FW, $SECS s per run; base $([ "${BUILT[base]}" = EQUAL ] && echo '= 12.12.2026 build' || echo '= this tree default (DIFF from SHA256SUMS.txt)')"
  echo "# source: $SRC_DESC"
  echo "# cpu_% = daemon user+sys over its wall time (all its threads; 100 = one core). drop_% = dropped / read records."
  echo "# dec_ns/smp and total_ns/smp are the daemon's own keys (x100 / 100): divided by ALL samples read, dropped ones too."
  echo "# wr_fields / wr_complete are the writer's own fsync counters, not a capture of the displayed picture."
  column -s, -t < "$O/table.csv" 2> /dev/null || tr ',' '\t' < "$O/table.csv"; } > "$O/table.txt"
tee -a "$LOG" < "$O/table.txt"
