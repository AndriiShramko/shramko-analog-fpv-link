# Streaming analog path: build spec for four parallel lanes (2026-12-08)

Goal from the owner: glass-to-glass latency ≤ 20 ms (ceiling), 10 ms normal, 5 ms ideal, with a clean picture.
Today's path takes snapshots (~110 ms before the first pixel, ~5 updates/s). `docs/latency/PRIOR-ART.md` in
`C:/dev/shramko-analog-fpv-link` (branch `collab/analog-low-latency`) is the decision document: read §1 (ranked list:
G1, G2, T2-T8, Q1-Q10), §4 (latency budget) and §6 (plan and proofs) before you start. In short, every low-latency
system streams instead of taking snapshots, writes lines into the buffer the display is scanning, and locks the
display to the source.

This spec builds Tier 1 + Tier 2 in four lanes that run in parallel. The interfaces are fixed in this folder:

| File | Contract |
|---|---|
| `stream_ph.h` | wire format M7 → A55: 32-byte `ph_hdr_t` + int8 phase payload, `CMD_IQ_STREAM_PH` = 16, `CMD_AP_BENCH` = 17 |
| `cvbs_stream.h` | streaming decoder API (per-line callback, flywheel, gaps by sample index) |
| `sdr_rows_shm.h` | shared memory daemon → `sdr_plane_out` (rows, per-row seq and timestamp, futex) |
| `fm_mrc_lut.h` | clean-room CLZ + 2-D LUT discriminator (`fmk_lut_build`, `fmk_one_block`); `test_fm_mrc_lut.c` is its host test |

Change a contract only if it is impossible to meet; then say so in your result, with the reason.

## Work area and tools (Windows laptop, Git Bash)

- Work dir: `C:/dev/ggl-analog-fix` (not a git repo; a backup is in `C:/dev/ggl-analog-fix.bak-1810`). The current
  sources are `s2_ap_hook.c`, `s2_usb3_ctl.c`, `s2_sdr_daemon.c`, `cvbs_snap.c/.h`, `fm_cvbs_demod.c/.h`,
  `analog_routes.c/.h`, `fm_s8_ap.h`, `test_cvbs_snap.c`. New files go in `C:/dev/ggl-analog-fix/stream/`, except
  the edits each lane makes to the existing file it owns (table below). **Never edit a file another lane owns.**
- Compiler: zig. `Z="C:/Program Files/WindowsApps/PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0/python3.11.exe"`, then
  `"$Z" -m ziglang cc ...`. Targets used so far: `-target x86_64-windows-gnu` (host tests),
  `-target aarch64-linux-musl -mcpu=cortex_a55 -O3` (static test programs for the goggles),
  `-target aarch64-linux-none -mcpu=cortex_a53 -O3 -ffreestanding -fno-builtin -nostdlib -static -fno-stack-protector`
  (the daemon). For the M7: `-target thumb-freestanding-eabi -mcpu=cortex_m7 -Os -ffreestanding -fno-builtin -nostdlib`
  with `-T s2_ap_hook.ld` and `-DTARGET_G3_1400` (the goggles run the `_g3` hook).
- Python with numpy: `python3 -P script.py` (no `-I`: numpy lives in the user site).
- Write any file that contains backslashes with the Write tool, never through a bash heredoc (heredocs eat
  backslashes on this machine).
- Recorded data (do not modify): `C:/dev/ggl-p15-live/iq/`.
  - Single antenna, `[I,Q,0,0]` int16 per 8-byte step: `s8_1..s8_6.iq`, `s4_1..s4_3.iq`. Pair captures (mask 0x0c,
    `[Ia,Qa,Ib,Qb]`): `t_a0c.iq`, `b5_0c.iq`, `b4_0c.iq`. All are ring dumps of ~2 MB; use `cvbs_snap_find_run()`
    (see `test_cvbs_snap.c`) to get the clean contiguous run; st_off 0 works for these files.
  - `ap8_01.s8`, `ap8_04.s8`: 2 MiB each of on-AP FM-S8 output (int8 phase, 127 = pi), possibly with lap gaps.
  - The current decoder on the same files: `test_cvbs_snap.exe out.pgm file.iq 0` (env `LANE=div` for pairs).
- adb (only where your lane allows it): `export MSYS_NO_PATHCONV=1; C:/dev/_tools/platform-tools/adb.exe shell ...`.
  The device serial must never appear in anything you write: replace it with `<serial>`.

## Safety rules for the goggles (hard; breaking one ends the lane)

- The goggles must stay usable. Everything volatile or reversible. Never write `/system`, `/vendor`, the
  bootloader, `/vendor/modem_firmware`, any partition, or persistent settings. Never run Sparrow2 `burn_otp`,
  `pro_sparrow2` or `get_upload` scripts. Never write Iris registers. `dji_lcdc` / display timing parameters: read only.
- Never kill, restart or signal `dji_glasses`, `dji_sdrs_agent` or any DJI service. Three `dji_glasses` crashes put
  the goggles in safe mode.
- Do not touch the running `s2_sdr_daemon_snap` process, the USB interface to Sparrow2, `s2_ap_bringup.py`, or the
  AP hook on the device. Loading a new hook and every display test are done later by the lead, one at a time.
- Lanes that may use adb at all may only: `push` their own test binaries and data to `/data/local/tmp/odji/` under
  a name starting with their lane id (`laneA_`, `laneC_`, `laneD_`), run them (CPU and file I/O only, no display,
  no USB), `pull` results, and delete their files at the end. Lane B never uses adb.
- No secrets in files: no device serial, no Wi-Fi keys, no e-mail addresses.
- Licences: our new code is AGPL-3.0-or-later with an SPDX line. You may port code from natartos
  (`C:/dev/shramko-goggles-link/_upstream/natartos/`, AGPL-3.0-or-later: keep its SPDX line and credit "natartos
  (zuim)" in the file header). Never paste code from kepyur, fpvDROID or PlayRX (GPL-2.0-only): ideas only. Never
  copy code or strings out of DJI binaries.

## Lane A: streaming decoder (`cvbs_stream.c`, owner of `stream/cvbs_stream*`, `stream/iq2ph.c`, `stream/gen_ntsc_fm.*`, `stream/test_cvbs_stream.c`)

Build the streaming NTSC/PAL decoder behind `cvbs_stream.h` (you define `stream/cvbs_stream_impl.h`; a placeholder
exists so other lanes can compile). Reuse the proven parts of `cvbs_snap.c` (sync slicer with a level histogram,
TBC-style clamp from a ±4 line median of porch and sync height, the per-line click gate, the 8 MHz boxcar and the
half-subcarrier chroma notch, the field-parity rule fixed today) but restructure them for a stream:

- free-running 525/625-line counter with an H flywheel (PLL on measured sync edges, coasting through noise);
- vertical sync detected per line on half-line windows (window means, not run lengths, so a click splitting a broad
  pulse no longer defeats it), and missing V sync costs nothing once locked;
- gaps are handled from `sample_index` (advance the line counter by the jump);
- a line is emitted through the callback as soon as its last sample has arrived plus the filter delay.

Tools you also write:
- `iq2ph.c` (host): a capture `.iq` → a `.ph` file of real `ph_hdr_t` records (15360-sample chunks, `sample_index`
  from the run start), computing the payload with `fm_mrc_lut.h` exactly as the M7 will (single antenna, or a
  chosen lane of a pair capture). Also a `--float` mode (float atan2, same quantisation) for comparison.
- `gen_ntsc_fm` (C or Python): a synthetic NTSC FM stream written directly as `.ph`, at 15.36 MS/s, phase levels
  matching the measured ones (sync tip −1.25 rad/sample, blanking −0.27, white about +1.3), with a known test pattern
  (each row identifiable, e.g. its row number as a grey code), optional noise, FM clicks, index gaps, and deleted
  vertical sync on a chosen share of fields. Write the ground truth next to it.
- `test_cvbs_stream.c`: feeds a `.ph` in 15360-sample chunks, records every callback, writes PGM fields, prints stats.

Proofs (numbers in your result):
1. Synthetic, clean: 100 % of lines in the right row and the right field, over ≥ 120 fields.
2. Synthetic, 1/3 of vertical syncs deleted plus clicks plus 3 gaps of 1-50 ms: 100 % of fields placed after the
   first lock, line count exact after every gap (compare with ground truth).
3. Real captures via `iq2ph`: on `s8_1`, `s8_6`, `t_a0c` lane A, `b5_0c` lane B, rows written by both your decoder
   and `cvbs_snap` (single lane, same capture) agree with PSNR ≥ 35 dB. A snapshot is shorter than a field, so lock
   needs the V sync inside it; report how many lines each decoder placed.
4. `ap8_01.s8`, `ap8_04.s8`: wrap them as `.ph` (gaps where the data shows laps if you can detect them) and report
   fields, lines and lock.
5. Speed: ns/sample on the host and on the goggles' Cortex-A55 (static `aarch64-linux-musl` build, pushed as
   `laneA_*` and run on `/data/local/tmp/odji/`). Gate: ≤ 40 ns/sample on one A55 core (real time is 65). Use NEON
   or fixed point where the profile says so. Report the per-stage split.
6. Decoder-added latency: samples between a line's last sample arriving and its callback (target ≤ 1 line).

## Lane B: Cortex-M7 hook (owner of `s2_ap_hook.c`, `s2_usb3_ctl.c`, `stream/ap_*`)

Add to the AP hook, keeping every existing command working and the build layout (entry `odji_omc_hook` first at
0x00051000, code ≤ 24 KiB ITCM, `.bss` in 0x61180000 + 256 KiB):

1. **`CMD_AP_BENCH` (G1)**, read-mostly: M7 core clock (DWT CYCCNT against the RXDFE write pointer, which advances at
   the sample rate); read throughput in bytes per cycle with LDR, LDRD and LDM bursts from the SHARERAM ring and from
   hook RAM; `DEV_WRITE` time for 1, 2, 4, 8, 16, 32, 64 KiB; write-pointer granularity (tight-loop samples of the
   pointer: step sizes and cycles between changes); a dump of SCB CCR and the MPU regions. Enabling the DWT cycle
   counter (DEMCR.TRCENA, DWT_CTRL.CYCCNTENA) is the only register write allowed; leave it as found if you can.
   Define `ap_bench_t` in `stream/ap_bench.h`.
2. **`CMD_IQ_STREAM_PH` (T2)** per `stream_ph.h`: follow the DMA write pointer, process each ring subframe once,
   discriminator `fm_mrc_lut.h` (LUT built in hook RAM at command start), `PH_FLAG_SELECT` = one antenna per chunk by
   a cheap noise measure on a decimated subset of both antennas, with hysteresis (minimum dwell ≥ 100 ms, switch only
   when the other lane is clearly better), header fields filled honestly (`m7_cycles`, `q_a`, `q_b`, gap and overrun
   flags), `PH_FLAG_TESTVEC` for the bit-exact check. Never decimate I/Q 2:1 before the discriminator.
3. **G2:** the foreign DMA producer writes offsets [0x28000, 0xA0000) of our ring (0x73200000-0x73278000). Add an
   option to point the RXDFE dump at 0x73280000, size 0x80000, used only when the host asks for it (the lead will
   check on hardware that nothing else writes there). Add a read-only probe command or mode that hashes a region twice
   N ms apart, so the lead can test that.
4. `s2_usb3_ctl.c`: `bench` (prints `ap_bench_t`), `phstream <chunks> <ant_mask> <flags> <out.ph> [ring=old|g2]`
   (async URBs, 6-8 in flight, writes the raw records, prints records, gaps, MB/s, `m7_cycles` p50/p99 and the
   share of the 1 ms budget), `probe <addr> <len> <ms>`.

Proofs: zig builds of the `_g3` hook (size and entry address shown from the ELF), the unchanged source built the same
way for comparison with `s2_ap_hook_g3.bin` (size; explain any difference); a host build of your chunk kernel that is
bit-exact with `fmk_one_block()` on a test vector; a cycle estimate per sample for the M7 loop (instruction count from
the disassembly); `s2_usb3_ctl` builds. **No adb, no device runs** (the lead loads hooks).

## Lane C: display plane writer `sdr_plane_out` (owner of `stream/plane/`)

The goggles' userland is Android-like (bionic, `/system/bin/linker64`); `libduml_hal.so` must be dlopen'ed from a
bionic process. There is no Android NDK on this laptop and no download permission. Build bionic executables with zig
anyway: stub `libc.so`, `libdl.so` (and `libm.so` if needed) that only export the symbols you call, a PIE executable
with `PT_INTERP=/system/bin/linker64` and `DT_NEEDED` on them, and your own `_start` that calls
`__libc_init(raw_args, NULL, &main, &structors)` the way bionic's crtbegin does. No TLS, no text relocations.
Check the ELF with a small Python parser. Prove the toolchain first with `laneC_hello`: run it on the goggles; it
prints, `dlopen("libduml_hal.so")` and `dlsym()` the display functions below, and exits. It must not call them.

Then `sdr_plane_out.c`, porting the method of natartos `mods/eyepiece/bridge/dispout.c` (VIDEO0 plane via
`duss_hal_device_open`, `duss_hal_display_open`, `duss_hal_display_aquire_plane`, blending set,
`register_frame_cycle_callback`, `push_frame`) and its GUI-hide handshake (`gui_hide_begin/end` in
`eyepiece_bridge.c`, the `fb_gui_hide` file). Modes:
- `--pattern`: a moving bar, for the lead's camera test;
- `--shm`: rows from `sdr_rows_shm.h` (futex wait, copy only rows whose seq changed, convert and scale 640×240/288 to
  the plane's format and size, both eyes if the method needs both VOPs);
- `--front`: push one buffer once and then write rows into it in place (the front-buffer test, T7);
- `--log-pop`: pop-callback period and jitter;
- `--seconds N` (default 30) watchdog: always exits, releases the plane and ends the GUI hide; the same cleanup
  on SIGINT, SIGTERM, SIGHUP and from a crash handler.
Log every HAL return code. **Do not run `sdr_plane_out` on the goggles** (the lead runs display tests).
Deliver a short `RUNBOOK.md`: exact commands for the lead, what to expect, how to recover.

## Lane D: daemon stream mode (owner of `s2_sdr_daemon.c`, `stream/daemon_*`)

In `s2_sdr_daemon.c`, keep every existing mode and add:
- `--stream [ant=0xc] [flags=select]`: claim the bulk interface as today, send `CMD_IQ_STREAM_PH`, keep 6-8 async bulk
  IN URBs of 16-64 KiB in flight (`USBDEVFS_SUBMITURB` / `REAPURB`; `s2_usb3_ctl.c` has the ioctl numbers), parse the
  byte stream into records (resync on `PH_MAGIC`), feed `cvbs_stream_feed()`, call `cvbs_stream_lane_switch()` on
  `PH_HF_LANE_SWITCH`, write each emitted line into `sdr_rows_shm.h` with the writer protocol (futex wake).
- `--replay file.ph [--realtime]`: the same pipeline from a file (as fast as possible, or paced at 15.36 MS/s), no USB.
- T8: `SCHED_FIFO` (priority 50) for the reader and decoder, affinity to CPUs 2-3 (xHCI interrupts are on CPU 0),
  `mlockall`. Stats in `analog.status`: records, gaps, lines/s, fields/s, per-line age p50/p95 (now − `row_t_ns`
  is not it: use reap time minus the record's arrival estimate; explain your definition).
Until lane A delivers, compile against `stream/cvbs_stream_impl.h` and a stub `stream/daemon_cvbs_stub.c` that you
write (it must not be linked in the final build). You may push `laneD_*` builds and run `--replay` on the goggles
(file I/O and CPU only; the shm file goes to `/data/local/tmp/odji/laneD_rows.shm`).

## Result format for every lane

Short. Files written, proofs with numbers, what failed or is unproven, open questions, and the exact hardware steps
the lead must run next for your lane (commands, expected output, how to undo).
