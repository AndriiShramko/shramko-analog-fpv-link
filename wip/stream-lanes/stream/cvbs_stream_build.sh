#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Lane A builds: host tools (x86_64-windows-gnu), the A55 test program (aarch64-linux-musl static) and a freestanding
# link check of cvbs_stream.c the way s2_sdr_daemon is built (aarch64-linux-none, -nostdlib).
set -e
cd "$(dirname "$0")"
Z="C:/Program Files/WindowsApps/PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0/python3.11.exe"
W="-Wall -Wextra -Wno-unused-parameter"
"$Z" -m ziglang cc -target x86_64-windows-gnu -O2 $W -o test_cvbs_stream.exe test_cvbs_stream.c cvbs_stream.c ../cvbs_snap.c
"$Z" -m ziglang cc -target x86_64-windows-gnu -O2 $W -o iq2ph.exe iq2ph.c ../cvbs_snap.c
"$Z" -m ziglang cc -target aarch64-linux-musl -mcpu=cortex_a55 -O3 -static $W -o laneA_tcs test_cvbs_stream.c cvbs_stream.c ../cvbs_snap.c -lm
# freestanding: must link with no libc at all (no memset/memcpy/libm references)
"$Z" -m ziglang cc -target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static \
    -fno-stack-protector $W -c cvbs_stream.c -o cvbs_stream_a53.o
"$Z" -m ziglang cc -target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static \
    -fno-stack-protector -e cvs_link_check -o cvbs_stream_a53.elf cvbs_stream_a53.o cvbs_stream_linkcheck.c
echo "build ok"
