#!/usr/bin/env bash
# daemon_build.sh -- lane D builds. SPDX-License-Identifier: AGPL-3.0-or-later
# usage: bash stream/daemon_build.sh [final|stub|nodec|host]   (default: all)
#   The decoder is picked by what is linked (s2_sdr_daemon.c references it weakly):
#   final: s2_sdr_daemon with lane A's stream/cvbs_stream.c          -> stream/daemon_s2_sdr_daemon_final (the shipping build)
#   stub : s2_sdr_daemon with the test stub (decoder=stub in status) -> stream/laneD_s2_sdr_daemon_stub
#   nodec: s2_sdr_daemon with no stream decoder (old modes only)     -> stream/laneD_s2_sdr_daemon_nodec
#          (--stream / --replay stop with "stream decoder not linked", rc 9)
#   host : host test and the .iq -> .ph helper                       -> stream/daemon_test.exe, stream/daemon_mkph.exe
# Every daemon build must print no warnings; the script counts them.
set -euo pipefail
cd "$(dirname "$0")/.."
Z="${Z:-C:/Program Files/WindowsApps/PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0/python3.11.exe}"
CC=("$Z" -m ziglang cc)
DAEMON_FLAGS=(-target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static
              -fno-stack-protector -Wall -Wextra -s)
DAEMON_SRC=(s2_sdr_daemon.c fm_cvbs_demod.c analog_routes.c cvbs_snap.c)
what="${1:-all}"
LOG="$(mktemp)"
trap 'rm -f "$LOG"' EXIT

build() {   # build <name> <out> <extra sources...>
  local name="$1" out="$2"; shift 2
  "${CC[@]}" "${DAEMON_FLAGS[@]}" -o "$out" "${DAEMON_SRC[@]}" "$@" >"$LOG" 2>&1 || { cat "$LOG"; echo "$name: FAILED"; exit 1; }
  echo "$name: $out $(stat -c%s "$out") B, warnings $(grep -c 'warning:' "$LOG" || true)"
}

if [ "$what" = final ] || [ "$what" = all ]; then
  if [ -f stream/cvbs_stream.c ]; then
    build final stream/daemon_s2_sdr_daemon_final stream/cvbs_stream.c       # lane A's decoder, never the stub
  else
    echo "final: skipped, stream/cvbs_stream.c (lane A) not present yet"
    [ "$what" = final ] && exit 1
  fi
fi
if [ "$what" = stub ] || [ "$what" = all ]; then
  build "stub (TEST ONLY)" stream/laneD_s2_sdr_daemon_stub stream/daemon_cvbs_stub.c
fi
if [ "$what" = nodec ] || [ "$what" = all ]; then
  build nodec stream/laneD_s2_sdr_daemon_nodec
fi
if [ "$what" = host ] || [ "$what" = all ]; then
  "${CC[@]}" -target x86_64-windows-gnu -O2 -Wall -Wextra -Istream stream/daemon_test.c -o stream/daemon_test.exe
  "${CC[@]}" -target x86_64-windows-gnu -O2 -Wall -I. -Istream stream/daemon_mkph.c cvbs_snap.c -o stream/daemon_mkph.exe
  # round 5: the daemon's record path + status text with lane A's real decoder (replays a .ph, see the file header)
  "${CC[@]}" -target x86_64-windows-gnu -O2 -Wall -Wextra -Wno-unused-function -Istream stream/daemon_r5_test.c stream/cvbs_stream.c \
      -o stream/daemon_r5_test.exe
  echo "host: stream/daemon_test.exe stream/daemon_mkph.exe stream/daemon_r5_test.exe"
fi
