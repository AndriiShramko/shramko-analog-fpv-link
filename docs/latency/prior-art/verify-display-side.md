# Skeptic check: display side (lanes goggles3-ecosystem, display-genlock-beamracing, digital-fpv-lowlatency)

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Date: 2026-12-08. Method: I re-opened the URLs and source files behind the claims that drive decisions (latency
numbers, "project X does Y in file Z", feasibility on Goggles 3, licenses) with WebFetch/WebSearch. I cross-checked
them against our own code (`<opendji>/`) and our own device-tree and library-string dumps from the
goggles (`<lead-scratch>/display/out/`, `<lead-scratch>/skeptic-display/`). I read those files only; I did
not touch the goggles. Verdicts: **confirmed**, **partly**, **refuted**, **unverifiable**.

## 1. Bottom line

1. **The VIDEO0 plane path is real and the code is portable.** natartos `dispout.c` does what the lanes say, under
   AGPL-3.0-or-later. Two cautions: PR #5 is still **open and unmerged**, and it was tested only on fw 01.00.1600.
2. **None of the "8-15 ms" Goggles 3 figures is a photon measurement.** Every one is a software timestamp or an
   author claim with no stated method: tinkerglass 6.5/9.5 ms "capture-to-submit", 11 ms "capture-to-shown"
   ("shown" is undefined), natartos 12-15 ms, suhocki 8-12 ms (and suhocki was tested on fw **0900**, not 1600). The
   only camera numbers are natartos' own 20-25 ms slow-motion estimate and juliensnz's 46.6 ms loop test.
3. **We can save milliseconds today without a new component.** Our `mod_sdr_view` polls the 921,664-byte canvas file
   with `usleep(50000)`, so the hand-off alone waits 0-50 ms (about 25 ms on average) before any compositing
   (`sdrview_thread.asm` 0x2758: a fixed `usleep(50000)` call). The lanes only guessed "20-40 ms" here. Shortening this
   poll is an hours-long fix.
4. **The proposed V-sync fix does not work as written.** The lanes said to use "snapshots >= 266k samples /
   CVBS_SNAP_MAX_N already fits". But the ring is `0x1e0000` B = 16.00 ms (`s2_sdr_daemon.c` L514;
   `s2_ap_hook.c` L275), which is already shorter than field + V interval (16.87 ms). The foreign window
   `[0x28000,0xA0000)` is excluded (L565-568, `cvbs_snap_find_run`), which leaves at most 184,320 steps = 12.0 ms. So
   even the best snapshot misses V-sync about 29 % of the time. Only moving the ring, streaming continuously, or a
   cross-snapshot flywheel driven by M7 timestamps can fix it.
5. **The lanes missed DJI's own genlock on this hardware.** `libOmxLiveDispSink.so` contains a "Vsync Ctrl" that:
   - stops display vsync, waits N µs and restarts it (a log line reports the delay in µs);
   - resets the phase when the average phase or latency leaves a threshold;
   - maps the real source fps to a display timing (a log line reports the frame rate and the timing it picked).

   It imports `duss_hal_display_timing_set_sync`, `duss_hal_display_wait_sync_signal` and
   `duss_hal_display_register_vsync_callback`, and no qsync call. This is a production genlock path. It is a safer
   first genlock attempt than qsync VRR, which DJI uses only in a test tool and which is `pxlw,qsync-mode = <0>` in
   every Iris config of our device tree.
6. **The "≤10 ms glass-to-glass" target needs a definition.** Oscar Liang's 240 fps LED method gives **20 ms for a
   dedicated analog goggle** (SKY04X Pro + RapidFire) and ~20 ms for Visor. The HDZero whitepaper's analog numbers
   are **analytic**: pixel latency ~2 ms, frame latency ~18.7 ms. A ≤10 ms target is only meaningful as same-row
   (pixel) latency. Otherwise even a CRT-class analog goggle fails it.

## 2. Claims checked

| # | Claim (lane) | Verdict | Evidence | Correction |
|---|---|---|---|---|
| 1 | natartos `dispout.c`: `aquire_plane(disp, 6, &plane)` with plane 4 = VIDEO0; `plane_blending_set` mandatory or every frame silently dropped; `register_frame_cycle_callback`; `push_frame` (all 3 lanes) | confirmed | [dispout.c@f51ba1d](https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/dispout.c) header ~L9, `ACQUIRE_MODE 6` ~L31, blending comment ~L58-61, `dispout_open` ~L170. SPDX AGPL-3.0-or-later L1 | PR #5 is **open, not merged** ([PR #5](https://github.com/grom-labs/natartos/pull/5)); pin the commit and credit zuim |
| 2 | Display queue 6 deep, dropped frames not returned, so push at most once per refresh (all 3) | confirmed | dispout.c ~L116-119 ("queue of 6", "does NOT return dropped frames"), `on_pop` ~L122 ("Single-VOP only") | — |
| 3 | `duss_hal_display_qsync_set {u32 vfp; u8 enable}`; experimental, test tool only; stock VFP 16, 1112 lines/frame, ~9 µs/line (all 3) | confirmed | dispout.c ~L49-55. Our DT `seeya_049_re`: 237.6 MHz, h 1920+120+51+44 = 2135, v 1080+16+14+2 = **1112**, so **100.08 Hz, 8.99 µs/line** (`fdt.dts` L8588-8603, node `seeya_049_re` L8590) | — |
| 4 | Iris DT has `pxlw,qsync-mode = 0` (goggles lane) | confirmed | Our `fdt.dts` L5242, L5268, L5294, L5320: the same key in all four `iris_cfg_seeya_fhd_{100,90,60,50}fps_video` nodes (L5226-5330) | — |
| 5 | Iris runs pass-through, no frame store (genlock lane) | partly | All four Iris configs carry `pxlw,iris-default-mode-pt` (our `fdt.dts` L5235, L5261, L5287, L5313). The Iris5 GPL-2.0-only driver has separate PT / RFB / FRC / BYPASS modes ([dsi_iris5_def.h](https://raw.githubusercontent.com/OnePlusOSS/android_kernel_oneplus_sm8250/oneplus/SM8250_R_11.0/techpack/display/msm/dsi/iris/dsi_iris5_def.h)) | No public document says PT adds less than one frame. Still needs the photodiode check |
| 6 | Iris `50fps`/`60fps` configs give PAL/NTSC panel modes for genlock (genlock and digital lanes) | partly | The 50fps config's only VIC is `0x76d` (L5306). Panel nodes have `trans_vic_3D = <0x76d>` (L8538, L8614, L8690). tinkerglass uses timing 1901 = 0x76d as the **stereo 3D timing** ([tinkerglass dispout.c](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/bridge/dispout.c) ~L45, ~L277) | Do not assume "50 Hz" is a plain 2D PAL mode. The 60fps config lists ~30 VICs. Map VIC to Hz via `/proc/display/timing` before relying on it |
| 7 | Front-buffer writes proven on G3 GFX0 by the natartos overlay (goggles lane) | partly | [overlay mod.c@1229cb2](https://raw.githubusercontent.com/grom-labs/natartos/1229cb21b8ae450e41d8788baf88e835f971e825/mods/overlay/mod.c): the inject thread paints into the GUI's scanout buffers (~L330), the `push_frame` hook skips the real submit (~L585), and the GUI still shows the new pixels, so the LCDC re-reads memory on GFX0 | The thread runs on a 16.67 ms `nanosleep` timer with a full 8 MB copy, has no vsync and no cache maintenance, and the file has **no SPDX header**. VIDEO0 (NV12) is unproven |
| 8 | msp-osd writes into a buffer it already pushed (goggles lane) | confirmed | [msp-osd dji_display.c](https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/dji_display.c) `dji_display_push_frame` ~L250-268: `fb_0` is pushed once (`frame_drawn` never reset), then every later call `memcpy`s `fb_1` into `fb_0` | Different SoC (DJI V1/V2 goggles). It supports the principle, not G3 VIDEO0 |
| 9 | "VOP0 drives both eyes" (goggles lane) | partly | tinkerglass [pcdisplay README](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/README.md) `-O plane[:M] ... default plane:1; VOP0 drives both eyes`. But tinkerglass dispout.c stereo comment says 3D goes to "VOP0 (left eye) and VOP1 (right eye)", and natartos defaults to VOP mask 3. Our DT: VOP1 native timing is 1280×720, 62.53 MHz, vic 4, so **59.92 Hz** (`fdt.dts` L4161-4190) | True for 2D timing. In 3D timing VOP1 drives the right eye. Our "vop1 59 Hz" in notes is VOP1's own 720p timing |
| 10 | tinkerglass: 552×300 pane at 100 fps, capture-to-submit 6.5 ms p50 / 9.5 p95, convert 2.2 ms, cache sync 4 µs, push 45 µs (goggles lane) | confirmed (numbers) | [eyepiece-pc bridge.md](https://github.com/tinkerglass-org/eyepiece-pc/blob/main/docs/goggles/bridge.md) | No method stated. None is push-to-scan or photon. "45 µs push" is the cost of the call, not the time until the pixels show |
| 11 | Full-HD HEVC 11 ms p50 capture-to-shown (goggles lane) | partly | [display-composition.md](https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/goggles/display-composition.md) gives the number. "Shown" is not defined there or in [architecture.md](https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/architecture.md) (13-14 ms with KMS, min-RTT clock sync) | Treat as a software metric |
| 12 | natartos PR #5: ~12-15 ms capture-to-display; 20-25 ms by slow-mo camera (goggles, digital lanes) | confirmed (as claims) | [PR #5](https://github.com/grom-labs/natartos/pull/5) description and commit message. Tested on fw 01.00.1600 only | The camera number (20-25 ms) is the only optical one, and it includes PC capture and encode |
| 13 | suhocki: send-to-screen 8-12 ms, decode ~3 ms; MIT (goggles, genlock lanes) | partly | [README](https://github.com/suhocki/dji-goggles3-pc-display): no method; "round trip to the goggles screen" is a software report; **tested on fw 01.00.0900** | MIT covers only scripts and `sckcap`. The release binaries are AGPL-3.0 |
| 14 | juliensnz goggles3-analog: 46.6 ms median, mean 52.0 ± 2.8 ms, loop test with 0-16.7 ms dither, 29 flips, 60 % threshold | confirmed | [README](https://github.com/juliensnz/goggles3-analog) | Stage budget: convert 0.6, USB 1.3, decode+show 2.3 ms. Our community note swaps the convert and USB values |
| 15 | Visor ~20 ms measured by Oscar Liang with the half-frame method; 8-12 ms lows (goggles lane) | partly | [Oscar Liang review](https://oscarliang.com/dji-goggles-3-visor-analog-review/): "measured an average of around 20ms" on the **beta**, by his LED method ([method page](https://oscarliang.com/fpv-system-latency/): 240 fps, ±4.17 ms). 12/8 ms are developer figures relayed to him. He also reports variation "when the signal gets weaker" | Not "half-frame": that method is unmanned.tech's. The same LED method gives **20 ms for SKY04X Pro + RapidFire** |
| 16 | O4 race mode 20 ms measured by Oscar Liang (digital lane) | confirmed | [fpv-system-latency](https://oscarliang.com/fpv-system-latency/): "Race Mode: 20ms"; O4 100 fps 28 ms | — |
| 17 | HDZero whitepaper: analog t1 ~2 ms, t2 18.7; HDZero60 19.6, HDZero90 14.1 (digital lane) | confirmed (analytic) | [WhitePaper PDF](https://www.helicomicro.com/wp-content/uploads/2022/09/WhitePaper-LatencyAnalysis-AnalogvsHDZero.pdf) slide 4: "t1 = ~2ms, t2 = ~2ms+T = ~18.7ms". Defined from an assumed t1, not measured (Carl Zhou, Divimath) | — |
| 18 | HDZero goggle is frame-locked to the source via FPGA (digital lane) | partly | [hardware-goggle.c](https://raw.githubusercontent.com/hd-zero/hdzero-goggle/main/src/driver/hardware-goggle.c): `AV_Mode_Switch_fpga` switches to `720p50`/`720p60`; `Get_VideoLatancy_status` reads FPGA reg 0x11, `<0x04` = locked | No genlock control in the open code. The lock logic is inside the closed FPGA |
| 19 | RGBtoHDMI 3.6 ms measured with an oscilloscope; genlock constants (genlock lane) | confirmed | [Lag-Measurement](https://github.com/hoglet67/RGBtoHDMI/wiki/Lag-Measurement): 3.6 ms, BBC Micro, 720×576@50, HDMI-to-VGA converter included. [defs.h](https://raw.githubusercontent.com/hoglet67/RGBtoHDMI/master/src/defs.h): GENLOCK_PPM_STEP 334, THRESHOLDS {0,5,10,16,25,35}, LOCKED_THRESHOLD 2, FRAME_DELAY 12, AVERAGE_VSYNC_TOTAL 125, MEASURE_NLINES 100 | The page does not say whether genlock was on. `F_GENLOCK_LINE` is not in defs.h |
| 20 | MiSTer `vsync_adjust=2` = single-buffer low-latency mode, "about 4 scanlines"; ascal.vhd is permissive (genlock lane) | partly | [MiSTer.ini](https://raw.githubusercontent.com/MiSTer-devel/Main_MiSTer/master/MiSTer.ini): "low latency mode (single buffer)", done "by changing pixel clock". [ascal.vhd](https://raw.githubusercontent.com/MiSTer-devel/Template_MiSTer/master/sys/ascal.vhd): "can be freely distributed and used for any purpose" | No latency number in the ini. "4 scanlines" is a wiki claim. The ascal notice is informal, not a standard license |
| 21 | GBS-Control framesync.h: phase = (outStart-inStart) % inPeriod; bang-bang VTOTAL; P gain 0.0038, clamp 0.06 %; 47-86 Hz plausibility (genlock lane) | confirmed | [framesync.h](https://raw.githubusercontent.com/ramapcsx2/gbs-control/master/framesync.h); repo license GPL-3.0 ([API](https://api.github.com/repos/ramapcsx2/gbs-control/license)) | The file has no header; the license comes from the repo |
| 22 | OpenDJI: I8 stream 6-8 MB/s capped by uncached M7 AXI reads; async URBs stalled at 256 KiB / 18.08 MB/s; bw=4 two-antenna mode duplicates each sample over 2 beats (goggles, digital lanes) | confirmed (as OpenDJI findings) | [rxdfe-and-iq-streaming.md](https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/sdr/rxdfe-and-iq-streaming.md): 6.01 MB/s (decim 2) / 8.23 (decim 1), "capped by uncached Cortex-M7 AXI reads"; RAW 25.52 MB/s; URB stall at 256 KiB | The stall cause is "not established". Pipelined async URBs are listed as **untested**, so "8-16 queued URBs" is an untested plan |
| 23 | Today's hand-off (file → mod poll → GUI → compositor) is roughly 20-40 ms (all 3) | partly (refined) | `mod_sdr_view.so` reads `/data/local/tmp/odji/sdr-canvas.bin`, header `ODSR` 640×360, 0xe1040 B, then `usleep(0xc350)` = **50 ms** per loop (`<lead-scratch>/display/out/sdrview_thread.asm` 0x2674-0x275c) | The poll wait alone is 0-50 ms (about 25 ms on average) plus read, blit, repush and compositor. Cheap interim fix: poll ≤ 5 ms or wake on a futex |
| 24 | V-sync is missing in ~1/3 of snapshots for geometric reasons; fix with ≥ 266k-sample snapshots or "CVBS_SNAP_MAX_N = 262144 already fits" (goggles, digital lanes) | partly | Geometry is right: (10.94-0.19)/16.68 = 0.64 hit. **The fix is refuted:** ring = 0x1e0000 = 245,760 steps = 16.00 ms (`s2_sdr_daemon.c` L514), and the foreign window is excluded (`cvbs_snap_find_run`, `cvbs_snap.c` L552-592; L1174), so the best run is 184,320 steps = 12.0 ms and the miss rate is still ≥ 29 % | Needs the v2 ring move / continuous stream, or a flywheel across snapshots driven by M7 capture timestamps (DWT plus ring position), not E3T USB times |
| 25 | Herringbone hypothesis H2: rows come from the foreign window, where lane b is overwritten (digital lane) | partly (mostly refuted) | `cvbs_snap_find_run` already drops every 4 KiB block that overlaps `[0x28000,0xA0000)`, and blocks with values > 2048 (`cvbs_snap.c` L561-579; `s2_sdr_daemon.c` L565-568) | Only an inaccurate window edge, or a producer writing outside the window, is left to test |
| 26 | Herringbone from bw=4 two-antenna sample duplication (goggles lane) | unverifiable | OpenDJI says two-antenna bw=4 holds each sample over 2 beats. Our daemon assumes the opposite ("same bytes per step (and so the same time span)", `s2_sdr_daemon.c` L561-562) | If DIV-selected single lanes taken from the **same** pair captures are clean, duplication cannot explain it (both paths would see it). Check `step[2k]==step[2k+1]` on saved pair captures first |
| 27 | `s2_sdr_daemon` is freestanding and cannot dlopen `libduml_hal.so`, so the plane owner must be a bionic process (all 3) | confirmed | `s2_sdr_daemon.c` L1-21 (`-nostdlib -nostdinc -static`), raw syscalls L148-172, sync `USBDEVFS_BULK` L62 | — |
| 28 | `cvbs_snap_decode_i16` returns 0 when nv == 0 (~L430); render loop ~L524-541 (genlock lane) | confirmed | `cvbs_snap.c` L430 `if (nv == 0) return 0;`; x-loop L528-541 places each line from its own `g_h[i]` | — |
| 29 | `-1001` means the display queue is full (goggles, digital lanes) | partly | natartos [hwdec.c](https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/hwdec.c) says "display queue full (-1001...)". tinkerglass bridge.md says it is "a generic HAL rejection, not proof of a full queue" | Count `-1001`s and do not infer queue depth from them |
| 30 | natartos descriptor: 0x330 B; FMT 0x28 = NV12, PTS 0x30, W/H 0x38/0x3c, STRIDE 0x40, UV_OFF 0x60, PLANES 0xb0; stride 256-aligned for VIDEO0 (goggles, digital lanes) | confirmed | hwdec.c `FRM_*` defines; "the display's VIDEO0 plane rejects NV12 whose stride isn't 256-aligned"; `mem_alloc(..., fsize, 0x80, 0, 0)`, where 0x80 is **alignment, not flags** | The cache attribute of our own CPU-written buffers is not given. Measure it, and call `mem_sync` if they are cached |
| 31 | "DJI uses qsync only in its test tool" (all 3) | partly | Stock `libOmxLiveDispSink.so` imports no qsync, but it does import `duss_hal_display_timing_set`, `..._timing_set_sync`, `..._wait_sync_signal`, `..._register_vsync_callback` and `..._output_ctrl` (`libOmxLiveDispSink.str` imports list) | DJI genlocks by **vsync phase reset plus timing selection**, not VRR. See missed item M1 |
| 32 | DRL/PDW diversity patent US9813659B1 (digital lane) | confirmed | [Google Patents](https://patents.google.com/patent/US9813659B1/en): granted 2017-11-07, status Active (assumed), adjusted expiry 2036-05-22. Claim 1: multiple receiving circuits, sync circuits locking them to a common reference, and mixing **based on signal strength** | Our power-weighted post-detection MRC should get a legal look before the repo advertises "diversity combining". Per-line selection in H blanking is the lower-risk option |
| 33 | Licenses (all 3) | confirmed with notes | natartos [LICENSE](https://raw.githubusercontent.com/grom-labs/natartos/main/LICENSE) AGPL-3.0 ([NOTICE](https://raw.githubusercontent.com/grom-labs/natartos/main/NOTICE): no extra terms); tinkerglass AGPL-3.0; toolya AGPL-3.0 + **7(b) attribution term**; eyepiece-pc, juliensnz and E420Z AGPL-3.0; OpenDJI MIT; HDZero MIT; RGBtoHDMI, msp-osd, PixelPilot_rk and GBS-Control GPL-3.0; RenderingX LGPL-3.0; G2GDelay BSD-3 (TUM); Iris5 driver GPL-2.0-only; Groovy_MiSTer GPL-2.0 | See section 4 |

## 3. Corrections that change decisions

- **Order of work.** Shortening the 50 ms canvas poll in `mod_sdr_view` (or switching to a futex/eventfd wake) comes
  **first**: hours of work, ~20-25 ms average saved on today's path, no new risk. Then the continuous stream, which
  removes ~90 ms of capture plus 17-21 ms of snapshot decode. Then the VIDEO0 plane owner.
- **V-sync.** A per-snapshot fix cannot work with a 16.00 ms ring and a 4.0 ms foreign hole. Until v2 streaming, use a
  cross-snapshot field flywheel. It needs capture timestamps taken on the M7: DWT cycle counter plus ring write
  pointer at capture start. Analog camera crystals drift about 50 ppm, so over ~120 ms between snapshots the phase
  moves ~6 µs, about 0.1 line. Carrying field phase across snapshots is therefore feasible if the timestamp itself is
  good to a few µs.
- **Genlock lever.** Try DJI's own mechanism before qsync:
  1. `duss_hal_display_timing_set({res = <60 Hz VIC>, 0, 0})` to pick the refresh;
  2. `duss_hal_display_timing_set_sync` / `duss_hal_display_wait_sync_signal` for the "stop vsync, delay, start vsync"
     phase reset that `libOmxLiveDispSink` logs.

  Keep qsync as plan B, because the DT has qsync off in Iris. The `next-cfg-offset-to-vsync = <0x3e8>` (1000)
  property on both VOPs (`fdt.dts` L4146, L4167) very likely means configs and frames latch about 1 ms before vsync.
  Put that 1 ms into every push-to-scan margin in the lanes' D3/D4/D5 budgets.
- **Latency target.** Report two numbers: same-row pixel latency, and Oscar-style first-light at 240 fps.
  Dedicated analog goggles are about 20 ms by the second method. "≤10 ms" is only achievable on the first.
- **Front buffer on VIDEO0** is likely but unproven. Write a test pattern into a pushed NV12 buffer without
  re-pushing, then check with `dumpframe,vop=0,plane=4` and the camera. Also check the SeeYA emission mode
  (the datasheet lists Normal/Rolling/Dimming without timing). If the panel emits globally after a full frame, the
  beam-racing gains disappear. A photodiode on top-row versus bottom-row patches decides it.
- **Herringbone tests, cheapest first, on saved pair captures** (no drone needed):
  1. MRC versus lane A versus lane B from the **same** snapshot;
  2. `step[2k]==step[2k+1]` duplicate check;
  3. per-row count of `|I|,|Q| ≥ 2040` per lane;
  4. block-wise cross-correlation lag between the lane discriminators.

  H2 (the foreign window) is mostly ruled out by `cvbs_snap_find_run`.

## 4. License problems

- natartos PR #5 (eyepiece bridge) and PR #4 (overlay) are open PR branches, not merged. They are AGPL-3.0 under the
  repo LICENSE. `overlay/mod.c@1229cb2` has no SPDX header. Pin the commits and credit zuim and grom-labs in
  `THIRD_PARTY.md`.
- toolya's AGPL-3.0 carries a **section 7(b) attribution term**. Any toolya-derived code must keep the "toolya —
  https://toolya.dev" attribution visible.
- suhocki: MIT applies only to its scripts and `sckcap`. Its release binaries are AGPL builds of natartos/toolya.
- juliensnz's kepyur patch, the Iris5 kernel driver, Groovy_MiSTer and EZ-WifiBroadcast are GPL-2.0(-only), and
  RubyFPV uses a custom license with a use ban. These are ideas only; reimplement, do not copy.
- ascal.vhd has an informal "freely distributed and used for any purpose" notice, not a standard license. Ideas are
  fine; copying code needs care.
- ggurov and wdunn001 have no license: facts only.
- DJI libraries (`libOmxLiveDispSink`, `libduml_hal`, `test_disp`) are proprietary. Use their function names and
  observed behaviour as interoperability facts only; copy no code.
- Patent US9813659B1 (active, estimated to 2036) covers strength-weighted mixing of synchronised multi-path video.
  It needs a legal look before we advertise or ship a combiner. Selection diversity is the lower-risk default.
- The GitHub API reports "GPL-3.0" without saying "only" or "or later". Both are compatible with our AGPL-3.0 under
  GPLv3/AGPLv3 section 13. Keep the notices.

## 5. Missed projects and techniques

- **M1. DJI "Vsync Ctrl" in `libOmxLiveDispSink.so`**, our own goggles' library. It genlocks the panel to the drone
  camera frame clock:
  - it stops the display vsync, waits a set delay in µs, then starts it again;
  - it resets the vsync when the average display phase passes a threshold;
  - it maps the real source frame rate to a display timing, using a table from `display_frame_rate_map.json`;
  - it logs a display-latency profile (minimum, maximum and average);
  - it logs when a frame is shown again (a repeated frame).

  Imports: `duss_hal_display_timing_set_sync`, `duss_hal_display_wait_sync_signal`,
  `duss_hal_display_register_vsync_callback`. Strings are at `libOmxLiveDispSink.str` offsets 0x2fabd, 0x308f3-0x30b55
  and 0x32423-0x325e9. This is the in-house reference for genlock on this exact LCDC/Iris/panel, on a production
  path. Prototype it before qsync.
- **M2. `duss_hal_display_timing_set({res=VIC,fmt,bitdepth})` as the refresh switch.** tinkerglass already calls it
  for 3D (1901) and resets it on crash. VOP0's DT `timing,cfg-id` lists VICs 0x76d-0x7ea, and the Iris 60fps config
  lists its VICs. Read `/proc/display/timing` to map VIC to Hz.
- **M3. LCDC latch deadline**: `next-cfg-offset-to-vsync = 1000` on both VOPs. Measure push-to-latch against it.
- **M4. Quick win on today's path**: `mod_sdr_view` sleeps 50 ms per loop and re-reads 921,664 bytes each time.
- **M5. Groovy_MiSTer** ([repo](https://github.com/psakhis/Groovy_MiSTer), GPL-2.0, ideas only): streams raw
  scanlines over GbE into a raster-locked FPGA with an automatic frame delay and a configurable sync line. It claims
  "~3ms tested with GILT". This is the closest public analogue to "lines over a link into a scanning display".
- **M6. Latency-definition evidence.** Oscar's LED method gives 20 ms for analog goggles. The HDZero analog pixel
  latency of ~2 ms is analytic. The target must be stated as same-row pixel latency.
- **M7. Ring-length bound** (16.00 ms ring, 12.0 ms usable) as the real cause of V-sync misses.
- **M8. SeeYA emission mode** (Normal/Rolling/Dimming, [SY072 spec](https://cdn.shopify.com/s/files/1/0264/7629/files/SEEYA_SY072WCM06_Preliminary_Specification_V0.2_20221018.pdf),
  NDA-marked, facts only). A global emission mode would cancel beam racing. Test it with a photodiode.
- **M9.** `s2_ap_hook.c` L337-342 already has latest-wins resync (it jumps to `wr - ring/4` when backlog exceeds
  3/4 of the ring). Reuse it for v2 instead of writing a new drop policy.

## 6. Sources

Web: [natartos PR #5](https://github.com/grom-labs/natartos/pull/5),
[dispout.c](https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/dispout.c),
[hwdec.c](https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/hwdec.c),
[eyepiece README](https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/README.md),
[overlay mod.c](https://raw.githubusercontent.com/grom-labs/natartos/1229cb21b8ae450e41d8788baf88e835f971e825/mods/overlay/mod.c),
[natartos LICENSE](https://raw.githubusercontent.com/grom-labs/natartos/main/LICENSE),
[tinkerglass dispout.c](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/bridge/dispout.c),
[tinkerglass pcdisplay README](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/README.md),
[bridge.md](https://github.com/tinkerglass-org/eyepiece-pc/blob/main/docs/goggles/bridge.md),
[display-composition.md](https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/goggles/display-composition.md),
[architecture.md](https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/architecture.md),
[suhocki](https://github.com/suhocki/dji-goggles3-pc-display),
[juliensnz](https://github.com/juliensnz/goggles3-analog), [toolya](https://github.com/grom-labs/toolya),
[msp-osd dji_display.c](https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/dji_display.c),
[OpenDJI rxdfe findings](https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/sdr/rxdfe-and-iq-streaming.md),
[OpenDJI display findings](https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/mods-and-ui/display-compositor-and-ui.md),
[wdunn001 DEVICE-REFERENCE](https://raw.githubusercontent.com/wdunn001/dji-goggles3-device-reference/main/DEVICE-REFERENCE.md),
[E420Z PC-TO-GOGGLES](https://raw.githubusercontent.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP/main/docs/PC-TO-GOGGLES.md),
[Oscar Liang latency](https://oscarliang.com/fpv-system-latency/),
[Oscar Liang Visor review](https://oscarliang.com/dji-goggles-3-visor-analog-review/),
[HDZero whitepaper](https://www.helicomicro.com/wp-content/uploads/2022/09/WhitePaper-LatencyAnalysis-AnalogvsHDZero.pdf),
[HDZero hardware-goggle.c](https://raw.githubusercontent.com/hd-zero/hdzero-goggle/main/src/driver/hardware-goggle.c),
[HDZero LICENSE](https://raw.githubusercontent.com/hd-zero/hdzero-goggle/main/LICENSE),
[RGBtoHDMI Lag-Measurement](https://github.com/hoglet67/RGBtoHDMI/wiki/Lag-Measurement),
[RGBtoHDMI defs.h](https://raw.githubusercontent.com/hoglet67/RGBtoHDMI/master/src/defs.h),
[MiSTer.ini](https://raw.githubusercontent.com/MiSTer-devel/Main_MiSTer/master/MiSTer.ini),
[ascal.vhd](https://raw.githubusercontent.com/MiSTer-devel/Template_MiSTer/master/sys/ascal.vhd),
[GBS framesync.h](https://raw.githubusercontent.com/ramapcsx2/gbs-control/master/framesync.h),
[Iris5 def.h](https://raw.githubusercontent.com/OnePlusOSS/android_kernel_oneplus_sm8250/oneplus/SM8250_R_11.0/techpack/display/msm/dsi/iris/dsi_iris5_def.h),
[US9813659B1](https://patents.google.com/patent/US9813659B1/en),
[Groovy_MiSTer](https://github.com/psakhis/Groovy_MiSTer),
[G2GDelay License.txt](https://raw.githubusercontent.com/cbachhuber/G2GDelay/master/License.txt).

Local (read only): `demod/cvbs_snap/cvbs_snap.c`, `cvbs_snap.h`, `s2_sdr_daemon.c`, `s2_ap_hook.c`;
`<lead-scratch>/display/out/fdt.dts`, `libOmxLiveDispSink.str`, `sdrview_thread.asm`, `mod_sdr_view.info`;
`<lead-scratch>/skeptic-display/lds_syms.txt`.
