# Lane: digital-fpv-lowlatency

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Prior art from open-source digital FPV systems that worked on latency end to end, and what we can take from it
for the internal-SDR analog receiver on DJI Goggles 3.

Written 2026-12-08 by Claude (Opus 5.5) for `shramko-analog-fpv-link`, branch `collab/analog-low-latency`.
Method: web pages, READMEs, PR pages and **source files** read with WebFetch (no clone, nothing run), plus one
local file already vendored in our sibling repo (natartos `dispout.c`, AGPL-3.0-or-later). Every number is
labelled **measured** (by whom, how), **claimed** (by whom), or **computed** (by me, from the timings listed).
Where I give a hypothesis, I label it as one.

---

## 0. Short answer to the owner's question

Yes, there are open projects that fought the same latency, and their solutions agree. **None of them is an analog
SDR receiver.** Their most useful parts are the **display end** and **how data moves through the pipeline**:

1. **Send the picture in the smallest unit the source produces, and forward each piece as soon as it arrives.**
   HDZero sends raster slices as the sensor reads them out, with no frame buffer. hx-esp32-cam-fpv streams camera
   DMA before the frame is complete. wfb-ng maps one packet to one radio frame and forwards in-order fragments
   at once. For us that means a **line-granular stream in small USB chunks**, not snapshots.
2. **Put the video on its own hardware plane with zero copy and no compositor. Keep exactly one frame in flight,
   and the latest frame wins.** PixelPilot_rk, FPVue_rk, RubyFPV and QOpenHD do this on Linux DRM. msp-osd does it
   on DJI's own display HAL. **natartos "eyepiece" does exactly this on DJI Goggles 3**: `duss_hal_display_*` on the
   `VIDEO0` plane, with a frame-cycle callback, and it is AGPL-3.0 like us.
3. **Lock the display to the source (genlock) and race the beam.** HDZero's FPGA frame-locks the OLED to the
   received video and reports the lock state. MiSTer `vsync_adjust=2` (claimed ≈ 4 scanlines) and Blur Busters /
   WinUAE "lagless VSYNC" (claimed 40 ms → < 5 ms) show the software side. FPV-VR "SuperSync" (LGPL-3.0) does
   timed front-buffer rendering against VSYNC timestamps. **The Goggles 3 HAL has the knob we need,
   `duss_hal_display_qsync_set`**: variable refresh that stretches the vertical front porch. It is in the natartos
   code, off by default and experimental.
4. **Real-time threads pinned to a core**, as PixelPilot_rk and RubyFPV do (SCHED_FIFO + affinity).
5. **Per-stage timestamps on one clock, and a cheap photodiode rig** to measure glass-to-glass: G2GDelay
   (BSD-3, 0.5 ms claimed accuracy), OpenIPC latency-probe (MIT), PixelPilot `decode_and_handover_ms`.

None of these systems beats analog physics. H.264 systems sit at 15–125 ms. Only HDZero (claimed ≈ 3 ms pixel
latency) and analog goggles (claimed ≈ 2 ms) reach single-digit numbers, and both do it with **line-synchronous
transport and a display locked to the source**. That is the architecture to copy. My computed budget (section 4):

| Display strategy on Goggles 3 | Added latency RF → photon (computed) | Picture |
|---|---|---|
| Today (snapshot → file → mod poll → GUI compositor) | 110–150 ms (**measured** loop, ours) | ~5 updates/s |
| D1: `VIDEO0` plane, push each finished field, 100 Hz fixed | avg ≈ 19.6 ms (11–28) | tear-free, judder |
| D2: `VIDEO0` plane, push the rolling buffer every refresh | avg ≈ 11 ms (1–21) | moving update seam |
| D3: front-buffer beam racing, 100 Hz fixed | avg ≈ 6 ms (1–11) | one moving tear |
| D4: qsync VRR locked to the field, scan at 100 Hz timing, beam racing | avg ≈ 5 ms (1.7–8.4) | tear-free, smooth 59.94 |
| D5: qsync + 60 Hz panel timing (Iris `fhd_60fps`), beam racing | ≈ 2–2.5 ms constant | tear-free, smooth |

All of them assume the v2 stream (≈ 1.2 ms pipeline) and that the Pixelworks Iris adds no frame buffer. That
assumption is open, but DJI's own 15 ms race-mode claim and the eyepiece/suhocki numbers suggest it holds
(section 2.11).

---

## 1. What the open digital world actually reaches

| System | Number | Type, source |
|---|---|---|
| HDZero 60 fps | pixel latency t1 ≈ 3 ms; frame latency ≈ 19.6 ms | **claimed, analytic** (Divimath whitepaper, Carl Zhou, 2022) [W1] |
| HDZero 90 fps | t1 ≈ 3 ms; frame ≈ 14.1 ms | same [W1] |
| Analog NTSC | t1 ≈ 2 ms; frame ≈ 18.7 ms | same [W1] |
| DJI O4 Pro + Goggles 3, racing mode, 1080p100 | "as low as 15 ms" (O4: 20 ms); minimum over the refresh cycle | **claimed** (DJI spec page) [D1] |
| DJI O4 + Goggles 3, race mode | 20 ms | **measured**, Oscar Liang, 240 fps camera + LED, frame count, ± 4.17 ms per sample [O1] |
| Analog SKY04X Pro + RapidFire | 20 ms | **measured**, Oscar Liang, same method [O1] |
| Goggles 3 + Visor Analog (internal SDR) | ~20 ms avg, 8–12 ms lows | **measured** by reviewer (half-frame) — see our docs/sources note |
| natartos eyepiece, PC → Goggles 3 `VIDEO0` | ~12–15 ms capture-to-display; ~20–25 ms slow-mo estimate | **claimed** by PR author zuim [N2] |
| suhocki pc-display → Goggles 3 HW decoder | 8–12 ms send → screen, ~3 ms decode | **measured** by its author (our docs/sources note) |
| OpenIPC, dedicated ground station | 26–67 ms | **claimed**, user reports collected by OpenIPC [I1] |
| OpenIPC wiki | ~60 ms 720p60, ~80 ms 1080p60 | **claimed** [I2] |
| OpenIPC latency-probe, gk7205v300 + IMX335 | write→loopback 94.9 ms default, 77.6 ms with `isp.lowDelay`, 48.0 ms at 720p120 (camera half only) | **measured** by the repo author, register-step method [I3] |
| OpenHD on Raspberry Pi | ~100 ms; most setups ~125 ms | **claimed** (OpenHD FAQ) [H1] |
| EZ-WifiBroadcast | ~110 ms min, ~125 ms typical | **claimed** (README) [E1] |
| hx-esp32-cam-fpv | 90–110 ms | **measured** by author, method not described [X1] |
| RubyFPV | "as low as 40 ms" | **claimed**, forum post [R3] |
| LiveVideo10ms (Android decoder only) | 8.0–11.5 ms avg decode | **measured** by author, decoder-side metric only [C2] |

**Reading.** The digital H.264/H.265 stacks are bounded by frame-based encode/decode. Their best tricks
(zero-copy plane, no queue, RT threads) shave milliseconds but cannot remove the frame. hx-esp32-cam-fpv is a useful
warning: it streams sub-frame from DMA, yet still lands at 90–110 ms because its ground-station display path (GL
textures on a Pi, 60 Hz TV) was never optimised [X1, X2]. **The display path dominates once transport is
streamed.** That is our situation too.

---

## 2. Project by project

### 2.1 HDZero (Divimath): line-synchronous transport, display frame-locked to the source

- Repo: <https://github.com/hd-zero/hdzero-goggle>. **License: MIT** (LICENSE, "Copyright 2022 The HDZero Goggle
  Project") [Z0]. Only the SoC/UI firmware is open. The video path goes through an FPGA and DM5680 receivers and
  is closed (bitstream not published).
- Whitepaper [W1] (text extracted from the PDF). **Pixel latency** t1 is the delay of one pixel, constant in a
  fixed-latency system. **Frame latency** is t2 ≈ t1 + T, because a rolling-shutter sensor needs a whole frame
  period to read out. The timing diagram shows goggle frames as a copy of camera frames shifted by a constant t1,
  which means the display is frame-locked to the camera.
- Code read:
  - `src/driver/hardware-goggle.c` [Z1]:
    - `Display_VO_SWITCH(sel)` writes FPGA reg `0x20`: 0 = UI, 1 = HDZero / AV / HDMI. The source video never enters
      SoC memory. The FPGA switches it straight to the OLED and mixes the SoC's OSD on top (`0x84` OSD on/off).
    - `AV_Mode_Switch_fpga(is_pal)` picks **720p50 output timing for PAL and 720p60 for NTSC**.
      `Display_720P90_t()` picks 90 Hz for HDZero 90 fps. **The panel refresh follows the source rate.**
    - `Get_VideoLatancy_status()` reads FPGA reg `0x11` in AV or HDZero mode. Its comment documents
      0 = unlocked, 1 = locked, and values below 4 count as locked. This is a **lock status between the input and
      the output timing**, i.e. genlock is implemented in the FPGA.
    - `AV_in_detect()` runs a lock/drop counter state machine (`AV_DET_LOCK_CNT` 10, `AV_DET_DROP_CNT` 5) on the
      TP2825 analog decoder status.
  - `src/driver/screen-goggle.c` [Z2]: `screen_vtmg()` and `MFPGA_Set720P60/90()` hold fixed register tables for
    each mode. No software genlock loop, so the lock lives in the FPGA.
- HDZero docs [Z3] on the analog path: an adaptive comb filter, and a **deinterlacer that converts fields to frames
  instead of line doubling**, then an upscaler.
- **For us:** (a) switch the panel rate to the source rate **only together with phase lock** (HDZero does both).
  (b) Keep the video out of any GUI path. (c) Show a "latency locked" status. (d) Weave both fields for quality.

### 2.2 OpenIPC PixelPilot_rk (and its parent FPVue_rk): zero-copy DRM plane, single-slot handoff, RT threads

- Repo: <https://github.com/OpenIPC/PixelPilot_rk>. **License: GPL-3.0** (LICENSE) [P0]. Parent:
  <https://github.com/gehee/FPVue_rk>, GPL-3.0, unmaintained since Aug 2024 [P5].
- Code read:
  - `src/main.cpp` [P1]:
    - `init_buffer(MppFrame)`: allocates `MAX_FRAMES` (24) DRM dumb buffers (`DRM_IOCTL_MODE_CREATE_DUMB`),
      exports PRIME fds, commits them to an MPP **external buffer group** (`MPP_DEC_SET_EXT_BUF_GROUP`) and wraps
      each in an NV12 `drmModeAddFB2`. **The decoder writes straight into scanout buffers, with no CPU copy.**
    - `__FRAME_THREAD__` matches each decoded frame to its buffer by `prime_fd` and writes its `fb_id` into a
      **single slot**, `output_list->video_fb_id`, under a mutex, then signals. A newer frame overwrites an
      unconsumed one: **latest frame wins, no queue.**
    - `__DISPLAY_THREAD__` builds one atomic request per frame and commits with flags 0 (blocking, vsynced), or
      `DRM_MODE_ATOMIC_NONBLOCK` when `--disable-vsync` is given. Under NONBLOCK, `-EBUSY` means the frame is
      dropped. SIGUSR2 toggles the mode at runtime.
    - `set_mpp_decoding_parameters()`: `MPP_DEC_SET_IMMEDIATE_OUT`, `MPP_DEC_SET_DISABLE_ERROR`,
      `MPP_DEC_SET_ENABLE_FAST_PLAY`, internal splitter on. Show what you have and never wait.
    - Latency telemetry: the pts is set to `get_time_ms()` at feed, and the display thread publishes
      `video.decode_and_handover_ms` = now − pts after the commit.
    - `--screen-mode WxH@fps` selects the display mode.
  - `src/drm.c` [P2]: atomic KMS only. `modeset_find_plane()` picks an NV12 plane for video and an ARGB plane for
    OSD, so **the hardware does the blending and there is no compositor**. `modeset_output_create()` picks the mode
    whose refresh is closest in **millihertz** (`mode_refresh_mhz()` separates 59.94 from 60).
  - `src/scheduling_helper.hpp` [P3] (written by Consti10 for OpenHD/FPVue_RK3566, under the project's GPL-3.0):
    `set_thread_params_max_realtime()` uses `SCHED_FIFO`, `PRIORITY_REALTIME_LOW = 30`, `MID = 40`, and no CPU
    affinity.
- PRs: #147 adds an opt-in Rockchip `ASYNC_COMMIT` plane property ("should improve latency a bit", may tear). It was
  closed without merge and has no numbers [P4a]. #126 "g2g latency" (closed) and #127 "per-segment video pipeline
  latency telemetry" (open) take arrival, decode-out and display-submit timestamps, plus an **NTP-style min-RTT
  clock-offset estimator** between air and ground [P4b, P4c].
- Latency: no measured number in the repo. OpenIPC's site gives user-reported ranges [I1].
- **For us:** the zero-copy own-plane pattern, the single-slot handoff, blocking vs. non-blocking flips as an A/B
  knob, the mHz refresh match, and the per-segment telemetry with min-RTT clock offset.

### 2.3 RubyFPV: same display pattern, plus explicit core pinning

- Repo: <https://github.com/RubyFPV/RubyFPV>. **License: "Ruby Licence"**, custom and **not OSI**. It requires the
  copyright/developer info to stay in the UI and **bans military use**. That field-of-use restriction is
  incompatible with AGPL's no-further-restrictions rule, so **ideas only, no code** [R0].
- Code read:
  - `code/r_player/mpp_core.cpp` [R1]: DRM dumb buffers → PRIME fd → `mpp_buffer_commit` →
    `MPP_DEC_SET_EXT_BUF_GROUP` → `drmModeAddFB2` NV12, the same zero copy as PixelPilot. The plane update was moved
    out of the decode thread into the display thread (the old call is commented out). Latest buffer id wins. Decode
    and display threads run `SCHED_FIFO` with decode one level above display, and **both are pinned to one core**
    (`g_iMPPCPUAffinityCoreIndex`).
  - `code/base/hardware_procs.cpp` [R2]: `hw_set_current_thread_rt_priority()` (SCHED_FIFO, prio = 100 − raw),
    `hw_set_current_thread_affinity()` (`pthread_setaffinity_np`), `hw_set_process_affinity()`
    (`sched_setaffinity`). No `isolcpus`.
- **For us:** pin the reader and decoder threads to one core, and order their priorities (reader above decoder
  above display).

### 2.4 OpenHD / QOpenHD

- <https://github.com/OpenHD/QOpenHD>, **GPL-3.0** (LICENSE) [H2].
- `app/videostreaming/avcodec/avcodec_decoder.cpp` [H3]: `AV_CODEC_FLAG_LOW_DELAY`, `AV_CODEC_FLAG_OUTPUT_CORRUPT` +
  `AV_CODEC_FLAG2_SHOW_ALL` (show broken frames rather than wait), `thread_count = 1` (the comment says it reduces
  latency). The fastest path on the Pi is `dirty_generic_decode_via_external_decode_service`: decode in a separate
  service that **renders into a plane behind QOpenHD**, with the Qt GUI on top. Same lesson: **video on its own plane
  under the GUI, not through the GUI.**
- Latency ~100–125 ms on the Pi (**claimed**, FAQ [H1]).

### 2.5 wfb-ng: how packetization and FEC block size set latency

- <https://github.com/svpcom/wfb-ng>, **GPL-3.0** (LICENSE.txt) [F0].
- README [F1]: one UDP/RTP packet maps 1:1 to one radio packet, with variable size. The README says this cut video
  latency a lot compared with the old fixed 1024-byte stream slicing. Default FEC recovers 4 of 12 (k = 8, n = 12).
- `src/rx.cpp` [F2], `Aggregator`:
  - `process_packet()` **forwards data fragments in order the moment they arrive** if their block is the oldest in
    the ring (`ring_idx == rx_ring_front`, then `while(fragment_to_send_idx < fec_k && fragment_map[...])`). FEC
    decode (`apply_fec()`) runs **only** when a data fragment is missing and k fragments are present.
  - Bounded waiting: `-T block_timeout` → `get_flush_ts()` / `flush()` push out an incomplete front block after a
    deadline. `rx_ring_push()` overrides the oldest block when the ring is full. `send_packet()` computes a global
    sequence `block_idx * fec_k + fragment_idx` to detect loss.
  - No SCHED_FIFO anywhere: a plain `poll()` loop.
- `src/tx.cpp` [F3]: `k=8, n=12` defaults. `-T fec_timeout` (ms, default 0 = off) closes a half-filled block with
  empty packets, so FEC never waits for data that is not coming. `-F fec_delay` (µs) spaces out the parity packets.
- **For us (no FEC needed; USB is reliable):** the latency of a block-based link is **the block fill time**. At our
  planned 7.68 MB/s, today's 64 KiB AP burst (`usb_send_all()`) is **8.5 ms** of video, against 0.53 ms for 4 KiB
  (computed). Also: give every chunk a global sequence number and ring position, forward in order at once, and
  **never stall on a gap**. Coast through it with a bounded wait.

### 2.6 EZ-WifiBroadcast

- <https://github.com/maddust/EZ-WifiBroadcast> (fork of rodizio1's), **GPLv2** per README → ideas only. ~110 ms
  min, ~125 ms typical (**claimed**) [E1]. Nothing to take beyond what wfb-ng does better.

### 2.7 hx-esp32-cam-fpv: sub-frame streaming alone is not enough

- <https://github.com/RomanLut/hx-esp32-cam-fpv>, **MIT** [X1]. The modified esp32-camera driver streams data
  **from DMA as it arrives** (the README credits this with 10–20 ms). Transmission starts before the frame is
  complete, "similar to HDZero". Yet `doc/latency.md` [X2] still reports **90–110 ms** on a Pi Zero 2W driving a
  60 Hz TV, expects 40–80 ms, and lists the cause as under investigation.
- **Lesson:** after streaming transport, the display end dominates. Fix both, or the work on transport is invisible.

### 2.8 Consti10 FPV-VR "SuperSync" and LiveVideo10ms: front-buffer rendering timed from VSYNC

- RenderingX <https://github.com/Consti10/RenderingX>, **LGPL-3.0** [C0]. FPV_VR_OS
  <https://github.com/Consti10/FPV_VR_OS>, LGPL listed as 2.1 [C3]. LiveVideo10ms
  <https://github.com/Consti10/LiveVideo10ms>, **LGPL-3.0** [C2].
- `RenderingXCore/src/main/cpp/SuperSync/FBRManager.cpp` [C1] renders into the **front buffer**. For each refresh it
  takes `vsync.getLatestVSYNC()` and computes `nextVSYNCMiddle = base + getEyeRefreshTime()` and
  `nextVSYNC = base + getDisplayRefreshTime()`. It renders the right eye for the first deadline and the left eye
  for the second, each half while the display scans the other half. `waitUntilTimePoint()` uses a GPU fence plus
  `sleep_until`. Missed deadlines are detected by frame count (`lastRenderedFrame.count+1 != latestVSYNC.count`)
  and by "event already passed". VSYNC timestamps come from Android Choreographer (`VSYNC.cpp`).
- **For us:** the same structure with lines instead of eye halves. Estimate the scan position from the last
  frame-cycle (vsync) timestamp plus elapsed time, write each line just behind the scan, and count misses. No GPU is
  needed: we write luma bytes into the plane buffer.

### 2.9 fpv-wtf msp-osd: DJI's own display HAL, used from an open project (FPV Goggles V1/V2)

- <https://github.com/fpv-wtf/msp-osd>, **GPL-3.0** [M0].
- `jni/hw/dji_display.c` [M1] uses `duss_hal_initialize` → `duss_hal_device_open("/dev/dji_display")` →
  `duss_hal_display_open` → `duss_hal_display_reset` → `duss_hal_display_aquire_plane` →
  `duss_hal_display_port_enable` → `duss_hal_display_plane_blending_set`. It allocates two ION buffers
  (`duss_hal_mem_alloc`, `_map`, `_get_phys_addr`) and calls `duss_hal_display_push_frame()`. Pushes are gated by a
  `frame_drawn` flag, and FB1 is copied into FB0 after each push.
- `jni/hw/duml_hal.h` [M2] declares `duss_hal_display_register_frame_cycle_callback(..., frame_pop_handler*, ...)`
  and **`duss_hal_display_timing_detail_get()`**. Those two give vsync events and the panel timing, which is
  everything beam racing needs. Pixel formats include `DUSS_PIXFMT_YUV8_SP420_YUV` (NV12) and
  `SINGLE_PLANE_8BIT`.
- **For us:** an independent confirmation, from older DJI goggles, that the HAL plane API is how third-party code
  gets its own plane.

### 2.10 natartos "eyepiece" `dispout.c`: the same pattern, already working on Goggles 3

- Upstream: grom-labs/natartos PR #5 by zuim, "goggles as a USB PC display + head tracker", open, approved with a
  requested fix [N2]. **License: AGPL-3.0-or-later** (SPDX header in every file, natartos LICENSE/NOTICE). Vendored
  in our sibling repo at `<natartos>/mods/eyepiece/bridge/`, listed in its
  THIRD_PARTY.md at commit `f51ba1d`. **Same license as ours, so it can be ported with attribution.**
- `dispout.c` [N1], written from static analysis of DJI's `/system/bin/test_disp`:
  - `dlopen("libduml_hal.so")`. Then `duss_hal_device_open("/dev/dji_display")` →
    `duss_hal_display_open(dev, &disp, vop)` → `duss_hal_display_aquire_plane(disp, 6, &plane)` with plane 4 =
    `VIDEO0` → `duss_hal_display_plane_blending_set` (required; without it every frame is dropped silently) →
    `duss_hal_display_register_frame_cycle_callback(disp, plane, on_pop, o)` → `duss_hal_display_push_frame`.
    Zero copy: the display owns the ION frame until `on_pop`.
  - The GUI planes sit above `VIDEO0`. `eyepiece_bridge.c` `gui_hide_begin()` asks the natartos overlay (inside
    `dji_glasses`) to set the GUI plane's global alpha to 0 while a `flock` is held. If our process dies, the lock
    drops and the GUI comes back by itself.
  - **The display queue holds 6 frames, FIFO.** Frames that arrive faster than the refresh are dropped and **not
    returned** through the callback, so `on_pop()` reclaims the older held frames. `hwdec.c` reports `-1001` =
    queue full.
  - **No plane scaler.** `/proc/display/feature` lists none, and `duss_hal_display_plane_scale_set` returns `-1001`.
    Frames are shown 1:1, centred by the blending offset.
  - **Panel timing:** 1112 lines per frame at 100 Hz, about 9 µs per line, stock VFP 16.
  - **`duss_hal_display_qsync_set({vfp, enable})`** is variable refresh: the panel may stretch its vertical front
    porch up to `vfp` lines while it waits for a new frame. It is opt-in (`-Q`), restored to `{16, 0}` on exit and
    in the crash handler (`dispout_qsync_off()`), and only DJI's test tool uses it otherwise.
  - Metrics (`-M` / `EYEPIECE_METRICS`): push→latch p50/p95 and refresh-interval percentiles, from `on_pop` times.
  - Display timestamp field: `duss_frame_buffer +0x30` (µs). An experiment knob sets it to keep, zero or now, in
    case the driver paces by timestamp.
  - `hwdec.c`: reading the **uncached** ION decoder buffer with the CPU takes about 430 ms. **Never read back plane
    memory; only write it, sequentially.**
- **For us:** the whole display end of D2 to D5 exists on our exact hardware: plane acquisition, the pop callback,
  push→latch metrics, GUI hiding and the qsync knob. Our new part is our own ION frame buffers (allocate as `hwdec.c`
  does, with descriptor offsets `FRM_*`) and writing decoded luma lines into them.

### 2.11 DJI O4 race mode (closed): the existence proof for a fast Goggles 3 display path

- Spec [D1]: O4 Air Unit Pro + Goggles 3, 1080p100 racing mode, **as low as 15 ms** (O4: 20 ms). The footnote says
  the figure is the minimum latency during the screen refresh process, measured outdoors without interference.
  Oscar Liang **measured** 20 ms for O4 race mode with a 240 fps camera and an LED [O1].
- **Reading:** DJI's own chain fits camera exposure, encode, RF, decode, the `video` plane, Iris and the OLED into
  15 ms at best. So **the Goggles 3 display path itself costs only a few ms, and the Iris probably adds no full frame
  at 100 Hz.** The eyepiece (~12–15 ms capture-to-display, claimed) and suhocki (8–12 ms send-to-screen, measured)
  point the same way. This is an inference; our own photodiode test must confirm it.

### 2.12 Adjacent, not FPV: genlock and beam racing elsewhere

- MiSTer `vsync_adjust=2`: the output uses the core's own refresh and pixel clock with a single buffer. The wiki
  gives about 4 scanlines of latency (nominal), against up to 2 frames in modes 0 and 1 [Q1].
- Blur Busters "Lagless VSYNC": frameslice beam racing with VSYNC OFF and a precise offset from a VSYNC timestamp.
  Slices can be 1–2 scanlines. A forum post reports a WinUAE test going from 40 ms to under 5 ms (**claimed**) [Q2].

### 2.13 Measurement rigs and methods

- **G2GDelay**, <https://github.com/cbachhuber/G2GDelay>. License.txt holds BSD-3-Clause terms (© 2017 Christoph
  Bachhuber, TUM) [G0]. Paper: Bachhuber & Steinbach, ICIP 2016, arXiv 1510.01134. The kit is an Arduino Mega + LED
  + phototransistor + 11 kΩ, under $50, with a claimed accuracy of 0.5 ms.
  `Arduino_code/Arduino_code.ino` [G1] samples the phototransistor at 2 kHz from a Timer2 ISR and turns the LED on at
  a **random** sample (50–199), seeded from a floating A0. Detection is a slope trigger on a 50-sample running max,
  timed with Timer1. The result is `(t_pt − t_led)·0.008 − 0.255` ms, printed over serial, and `delayrecorder.py`
  builds the histogram. Points to check if we reuse it: the 0.008 scale vs. the Timer1 prescaler, and an
  off-by-one in the `storage` array.
- **OpenIPC latency-probe**, <https://github.com/OpenIPC/latency-probe>, **MIT** [I3]. It splits latency into a
  camera half and a viewer half, **each measured on one clock**: step a sensor register, timestamp the write and the
  frame arrival. The README says absolute values overstate by about one frame, while **A/B differences are exact**.
  Its `isp.lowDelay` numbers are in section 1.
- **Oscar Liang's 240 fps method** [O1]: LED in front of the FPV camera, film the LED and the goggles together at
  240 fps, count frames. ± 4.17 ms per sample, so average many.
- PixelPilot `video.decode_and_handover_ms` and PR #126/#127 per-segment telemetry [P1, P4b, P4c]; natartos `-M`
  push→latch [N1].

---

## 3. Techniques for us, ranked

Stage names follow our chain: RXDFE ring → M7 (`s2_ap_hook.c`) → USB → E3T (`s2_sdr_daemon.c`) → decoder
(`cvbs_snap.c`) → display.

### T1. Line-granular continuous stream with small sequence-tagged chunks (HDZero, hx-esp32, wfb-ng)
- **Where:** `s2_ap_hook.c` `run_iq_demod_s8()`: today it bursts up to 65536 B per `usb_send_all()` from
  `g_stream_buf[65536]`. `s2_sdr_daemon.c` `bulk_read_exact()` / `bulk_xfer()`: today a synchronous
  `USBDEVFS_BULK` in 64 KiB pieces.
- **How:** the M7 consumer runs continuously, a fixed ~0.25 ms behind the RXDFE write pointer (ring moved out of
  `[0x28000,0xA0000)` as planned). FM phase uses `odji_fm_s8_phase()` (`fm_s8_ap.h`), then 2:1 → int8 at 7.68 MS/s.
  Send **4 KiB chunks** (0.53 ms of video, ≈ 8.4 NTSC lines) with a 16-byte header
  `{magic, seq, ring_pos, DWT_CYCCNT, lane_mask, n}`. On the E3T, keep **8–16 URBs queued** with
  `USBDEVFS_SUBMITURB` / `USBDEVFS_REAPURB`. Kernel docs: queuing new URBs before earlier ones complete minimises
  the effect of interrupt latency on throughput [K1]. This removes the gaps a synchronous loop leaves (our 15.8–25.5
  MB/s "with gaps").
- **Saves:** ~90 ms capture + up to 11 ms snapshot wait + 17–21 ms snapshot decode → **≈ 1.2 ms pipeline**
  (computed).
- **Picture:** every field arrives. Problem (b), V-sync missing in about 1/3 of snapshots, goes away (see H1 in
  section 5).
- **Effort:** L (AP + E3T + decoder). **Risk:** low. Same volatile hook; watch the M7 load and the stock link.
- **License:** our code; ideas from GPL-3.0 and MIT projects. **Confidence:** high.

### T2. Streaming line decoder with flywheel and bounded wait (wfb-ng `block_timeout` principle)
- **Where:** new `cvbs_stream.c` beside `cvbs_snap.c`. Reuse `detect_pulses()`, `classify()`, `f_atan2()`, the
  per-line click/sync gate and the level estimates. Add an H-PLL and a V line counter that **coasts** through
  missing chunks (sequence gap) and noisy V-sync, and wait at most one line before writing what it has. The
  "persistent field" becomes the plane buffer itself.
- **Saves:** see T1. **Picture:** stable lock across fields; no snapshot boundaries.
- **Effort:** M. **Risk:** none to the goggles. **License:** own code. **Confidence:** high.

### T3. Own hardware plane, zero copy, no compositor (PixelPilot_rk, RubyFPV, QOpenHD, msp-osd, natartos `dispout.c`)
- **Where:** replace `render_canvas()` → `write_file_atomic()` → `mod_sdr_view.so` poll → `liblw_compositor` →
  `gfx0` with the `VIDEO0` plane.
- **How:** port `dispout.c` (AGPL-3.0-or-later, keep the SPDX header and credit zuim / grom-labs). Allocate 2–3 of
  our own ION NV12 frames (`duss_hal_mem_alloc(ion, &mem, size, 0x80, 0, 0)` as in `hwdec.c`; descriptor offsets
  `FRM_FMT/W/H/STRIDE/UV_OFF`). Prefill UV with 0x80 once, write only luma. **There is no scaler**, so the decoder
  writes a 4:3 1440×1080 image itself (≈ 760 active samples → 1440 px; 240 lines → 1080 rows, ×4.5 by line
  replication or interpolation), centred by the blending offset. Writes only, never reads (uncached ION). Hide the
  GUI with the overlay's `fb_gui_hide` lock.
- **Build note:** `s2_sdr_daemon` is freestanding (own syscalls, no libc), so it cannot `dlopen("libduml_hal.so")`.
  Either build the display owner as a dynamically linked bionic helper (as eyepiece is) holding the USB reader,
  decoder and plane in one process, or share the ION fd with it. One process is better, because there is no IPC
  hop.
- **Saves:** the unmeasured file → poll → GUI → compositor path (guess 20–40 ms) becomes push→latch 0–10 ms.
- **Picture:** full 1080-row luma, no ARGB 640×360 canvas.
- **Effort:** M. **Risk:** low to medium. `VIDEO0` conflicts with DJI live view (acquire fails if in use). Release
  the plane on exit. A crash of our process does not touch `dji_glasses`. Never touch GUI buffers.
- **License:** AGPL-3.0 → OK. **Confidence:** high that it works (eyepiece runs on 01.00.1600); medium on the exact
  ms.

### T4. One frame in flight, paced by the pop callback; latest wins (PixelPilot single slot, natartos FIFO-6 lesson)
- **How:** push only after the previous frame's `on_pop`. Never let the 6-deep FIFO fill, which would add up to
  60 ms. If a newer buffer is ready before the pop, replace the pending one. Set the frame timestamp (`+0x30`) to 0
  or now, in case the driver paces by it.
- **Saves:** up to 50 ms of queue in bad cases; keeps D2 at its computed numbers. **Effort:** S. **Risk:** none.
  **Confidence:** high.

### T5. Rolling push instead of whole-field push (D2 vs D1)
- **How:** at every pop, push the buffer that holds all lines decoded so far: the current field's top part and the
  previous field's lower part. Alternate 2 buffers and copy only new lines. Writes only.
- **Saves:** avg ≈ 19.6 → ≈ 11 ms (computed). **Picture:** an update seam moves through the image, much like
  analog field motion. **Effort:** S. **Risk:** none. **Confidence:** medium-high.

### T6. Front-buffer beam racing at fixed 100 Hz (FPV-VR SuperSync, Blur Busters / WinUAE frameslices)
- **How:** push one buffer and keep it on screen. Re-push the same buffer each pop if the driver needs a push to
  rescan: test `repeat_th` / `/proc/display/plane`. Write each decoded line into that buffer immediately. Track the
  scan line as `(now − t_pop)/8.99 µs` (1112 lines at 100 Hz), and use `duss_hal_display_timing_detail_get()` [M2]
  for exact values.
- **Saves:** avg ≈ 11 → ≈ 6 ms (computed; worst ≈ 11). **Picture:** one tear line moving at the 100 vs 59.94 Hz
  beat. **Effort:** M. **Risk:** low. The worst case is tearing or garbage on screen, fixed by restarting the
  process. **Confidence:** medium. It depends on the LCDC fetching from memory every refresh, no caching or
  compression of the plane, and Iris not frame-buffering.

### T7. Genlock with qsync (VRR) and beam racing (HDZero frame lock, MiSTer `vsync_adjust=2`, natartos qsync)
- **How (D4):** enable `duss_hal_display_qsync_set({vfp ≈ 760+, enable=1})` so the 100 Hz scan (10 ms) can wait up
  to 6.7 ms in VFP. Push the frame at `field_start + 6.7 ms + margin`, measured on the incoming V-sync in sample
  time and mapped to E3T time (T9). Keep writing lines after the push, just ahead of the beam (beam racing,
  tear-free). The display then refreshes at exactly the source's 59.94 Hz, so its rate follows the transmitter's
  crystal.
- **How (D5):** additionally select the Iris `iris_cfg_seeya_fhd_60fps_video` timing (path unknown; `test_disp` is
  the first place to look). Scan speed then ≈ source line speed, so δ is constant and ≈ 2 ms for every row, with
  qsync absorbing the ±0.1 % rate difference (≈ 1 line per frame).
- **Saves:** D3 avg 6 → D4 ≈ 5 ms, D5 ≈ 2–2.5 ms (computed). **Picture:** the best of all: smooth 59.94 motion with
  no 100/60 judder and no tear.
- **Effort:** L. **Risk:** medium. Only DJI's test tool uses VRR. Always restore `{vfp 16, enable 0}` on exit,
  signal and crash, as `dispout_qsync_off()` does. A misbehaving panel mode might need a reboot. Do not let
  `dji_glasses` crash three times (safe mode). Everything stays volatile.
- **License:** AGPL natartos code + own ideas. **Confidence:** low-medium. Whether qsync accepts large VFP and how
  Iris behaves in VRR are unknown.
- **Do not** switch the panel to 60 Hz **without** lock. An unlocked 60 Hz panel waits 0–16.7 ms (avg 8.3) for a
  refresh, which is worse than unlocked 100 Hz (avg 5). HDZero changes the panel rate and locks it, together.

### T8. Real-time threads, CPU pinning, mlock (PixelPilot `SchedulingHelper`, RubyFPV `hardware_procs.cpp`)
- **Where:** the main of the new display process, or `s2_sdr_daemon.c` via raw syscalls (arm64:
  `sched_setscheduler` 119, `sched_setaffinity` 122, `mlockall` 230).
- **How:** USB reader at SCHED_FIFO ≈ 45, decoder ≈ 44, display/pop handler ≈ 43. Keep these **below** the
  PREEMPT_RT threaded USB IRQ (default 50) and above all DJI non-RT work. Pin all three to CPU3. Optionally move the
  USB controller IRQ to CPU3 via `/proc/irq/N/smp_affinity`. Leave `sched_rt_runtime_us` (RT throttling) at its
  default as a safety net. Read DJI's thread priorities first (`ps -eLo rtprio`, read-only).
- **Saves:** jitter and p99 tails (ms-scale), not the mean. **Effort:** S. **Risk:** low-medium (starving stock
  threads could trip watchdogs, mitigated by RT throttling). All runtime, cleared by reboot. **Confidence:** medium.

### T9. Per-stage timestamps on one clock + min-RTT clock offset (PixelPilot PR #126/#127, latency-probe, `dispout -M`)
- **How:** each chunk header carries the M7 `DWT_CYCCNT` and ring position. A `CMD_PING` exchange estimates the
  M7↔E3T offset with the **NTP-style min-RTT** method. Per line, log RF time (sample index) → decoded → written; per
  frame, push → pop. Publish p50/p95/max of RF→latch on the HUD and in a log.
- **Saves:** nothing directly. It is what makes A/B tuning exact (latency-probe's point). **Effort:** S-M.
  **Risk:** none. **Confidence:** high.

### T10. Glass-to-glass rig: G2GDelay clone + 240 fps fallback + camera floor
- **How:** build G2GDelay (BSD-3, attribute): an MCU drives the LED in front of the **drone's analog camera** at a
  random phase, a phototransistor on one goggle eyepiece (shielded), 2 kHz sampling, ≈ 0.5 ms. Fallback: GoPro
  HERO13 at 240 fps, LED + eyepiece in one shot, ≥ 30 samples (± 4.17 ms each, mean ≈ ±1 ms). Measure the **camera
  floor** with the same LED: analog camera → analog monitor, and → VTX → a stock analog receiver. Subtract it to
  isolate our added latency. Report "first light" and "half-frame" like unmanned.tech, so our numbers compare with
  the Visor ones.
- **Effort:** S (< $50 of parts) or zero (GoPro). **Risk:** none (no goggle access needed). **Confidence:** high.

### T11. Quality items from HDZero's analog path
- Weave both fields into 480 lines, or use a motion-adaptive deinterlacer that refers only to the previous field
  (no added delay), instead of line doubling. Use an adaptive comb filter if colour is ever added.
- **Saves:** 0 ms. **Picture:** + vertical resolution. **Effort:** S-M. **Risk:** none.

---

## 4. Latency budget per stage (computed, for the v2 stream)

Fixed numbers: NTSC line 63.56 µs; field 16.68 ms; 15.36 MS/s → 976 samples per line; 7.68 MS/s int8 → 7.68 MB/s.
Panel at 100 Hz: 1112 lines × 8.99 µs [N1].

| Stage | Value |
|---|---|
| RXDFE DDC | µs |
| M7 lag behind the write pointer | 0.25 ms (design) |
| M7 discriminator + 2:1 | ≈ 0.1 ms per chunk |
| USB chunk fill (4 KiB at 7.68 MB/s) | 0.53 ms; 64 KiB would be 8.5 ms |
| USB transfer + URB reap | ≈ 0.2 ms |
| E3T line decode + luma write (×4.5 rows) | ≤ 0.1 ms per line |
| **Pipeline P** | **≈ 1.2 ms** |

Display (y = 0 top … 1 bottom, U = uniform):

- D1, whole-field push, fixed 100 Hz: 16.7(1−y) + U(0,10) + 10y + P → avg ≈ 19.6 ms, range ≈ 11.2–27.9.
- D2, rolling push every refresh: U(0,10) + 10y + P → avg ≈ 11.2 ms, range 1.2–21.2.
- D3, front-buffer racing, fixed 100 Hz: U(0,10) + P → avg ≈ 6.2 ms, range 1.2–11.2.
- D4, qsync locked, 100 Hz scan, push at field start + 6.68 ms + margin m: 6.68(1−y) + P + m → avg ≈ 5.0 ms, range
  ≈ 1.7–8.4.
- D5, qsync locked, ~60 Hz scan: ≈ P + m ≈ 1.7–2.5 ms for every row.
- OLED response: µs. Iris: **assumed 0 extra frames** (to verify; see 2.11).

Glass-to-glass = camera (analog CMOS; Divimath's analysis gives about 2 ms pixel latency for the analog chain;
real cameras vary a lot. Oscar Liang's 2017 test of an Eagle 2 straight into a display averaged 24.6 ms *including
the display*) + VTX/RF (µs) + ours. **≤ 10 ms is within reach with D3 and a fast camera, and comfortably with
D4/D5. 5 ms needs D5 and a fast camera.**

---

## 5. Herringbone and V-sync hints

**H1. The missing V-sync in about 1/3 of snapshots is geometric, not RF.** A snapshot of 168k samples at 15.36 MS/s
lasts 10.94 ms; a field lasts 16.68 ms. The 3-line broad-pulse block (0.19 ms) lies wholly inside a random window
with probability (10.94 − 0.19)/16.68 = 0.64; the full 9-line vertical interval (0.57 ms) with probability 0.62. So
36–38 % of snapshots have no V-sync, which matches the observed ~1/3 (computed). Fixes, cheapest first:
- Snapshot ≥ 16.68 + 0.19 ms ≈ 259k samples. `CVBS_SNAP_MAX_N = 262144` (17.07 ms) already fits.
- Place lines in V-sync-less snapshots by **absolute sample time**: ring wrap count + write pointer, with field
  period 256,256 samples at 15.36 MS/s. This is the wfb-ng global-sequence idea.
- T1/T2 streaming removes the problem entirely.

**H2. Check whether herringbone rows come from the foreign-producer window (hypothesis).** The stock producer
overwrites `[0x28000,0xA0000)` of `0x731d8000`. At 8 B per step that is steps 20,480–81,920, i.e. 1.33–5.33 ms into
the ring. If its writes land in the lane-b half of our `[Ia,Qa,Ib,Qb]` steps, or in a different format, then lane a
alone stays clean while MRC rows from that window are corrupted, with 0 clicks. **Test offline on existing
captures:** map every herringbone row to its source ring offset. Fix: the planned ring move, or treat lane b as
invalid inside the window.

**H3. ADC clipping plus power-weighted MRC (hypothesis).** When a lane clips I and Q separately at ±2047, the
constellation turns square. The phase error then repeats every 90° of carrier phase, so the discriminator ripples
at 4× the instantaneous IF. That gives diagonal, herringbone-like texture without FM clicks. `arg(a1·a0* + b1·b0*)`
weights each lane by |·|², so a saturated strong lane dominates. **Test:** per row, the fraction of samples at
|I| or |Q| = 2047, per lane, against the herringbone flag (−38 dBm at 1 m is a known saturation case). **Fix:**
normalise each lane first (limiter: a/|a|, i.e. equal-gain combining), or use per-line weights from each lane's
sync-tip noise.

**H4. Time-align and per-lane-DC-correct before combining (from the DRL patent, ideas only).** US9813659B1
(Drone Racing League / Performance Drone Works, filed 2016) aligns each receiver's video to a common sync reference
before mixing, and **mixes by a slowly varying RSSI ratio**, not instantaneously [PT1]. For us: cross-correlate
lane-a and lane-b discriminator outputs on clean lines to measure any fractional-sample skew. Remove each lane's
own frequency offset (its mean discriminator value in blanking) before combining. Prefer per-line weights.
**Patent note:** claim 1 covers mixing synchronised receiver signals by signal strength. Our digital phase-domain
MRC is a different implementation, but the owner should know the patent exists before shipping any diversity mixer
(not legal advice).

**H5. A safe fallback is per-line selection switched in horizontal blanking.** Broadcast diversity receivers switch
antennas only in vertical or horizontal blanking so the switch never shows (US5818543A [PT2]). Pick the better lane
**per line** from sync-tip noise and switch at the line boundary. This cannot create intra-line herringbone, and it
keeps most of the diversity gain under fading.

**H6. Lower-half concentration.** In the snapshot decoder, rows in the lower half of a field are the ones furthest
in time from V-sync, so they are where an accumulating inter-lane timing drift or the producer window (H2) shows
first. Plot herringbone against *time since V-sync in samples*, not against row number.

---

## 6. What to do first (order)

1. **Offline, today:** H1 (raise the snapshot length or add absolute-time placement), H2/H3 tests on existing
   captures. No goggles needed.
2. **T9 + T10 rig** before any optimisation, so every step has a number.
3. **T3 + T4 + T5 (D2)**: port `dispout.c` and drive `VIDEO0` from the current snapshot decoder first. That proves
   the plane, GUI hiding and push→latch metrics on our own frames. Expected: the 20–40 ms compositor path goes away.
4. **T1 + T2 + T8 (v2 stream)** → ≈ 11 ms added (D2).
5. **T6 (D3)** → ≈ 6 ms, then **T7 (D4/D5)** as a research step with the qsync restore discipline.

---

## 7. Dead ends (for this project)

- Copying H.264/H.265 pipelines (OpenIPC, OpenHD, RubyFPV, EZ-WFB, eyepiece): their floor is the codec frame
  (15–125 ms). Only their display and threading patterns transfer.
- wfb-ng FEC: no packet loss on internal USB, and analog RF has no packets. Only the block-size-versus-latency rule
  transfers.
- HDZero's FPGA video path: the hardware is closed and the bitstream unpublished. The open MIT firmware only shows
  register-level mode switching and a lock status.
- QOpenHD's Qt compositing: even QOpenHD sends video to a plane behind the GUI for latency. Do not composite video.
- `isolcpus` and other kernel cmdline changes on the goggles: persistent boot changes, out of scope. Use runtime
  affinity and RT priorities instead.
- PixelPilot_rk `ASYNC_COMMIT` PR #147: Rockchip-specific, closed unmerged, no numbers.
- latency-probe's register-step method needs control of the camera sensor. An analog drone camera cannot be stepped
  from the goggles, so use a light step plus a photodiode instead.
- FPV-VR SuperSync as code: it depends on Android EGL front-buffer and GPU fences, and the E3T has no GPU. Port only
  the timing algorithm.
- RubyFPV and EZ-WifiBroadcast code: license (Ruby Licence field-of-use ban; GPLv2-only) forbids copying into AGPL.
  Ideas only.
- An unlocked 60 Hz panel mode: worse than 100 Hz (avg wait 8.3 vs 5 ms) unless it is genlocked.
- OpenIPC majestic `isp.lowDelay` and slice settings: encoder-side, closed binary, nothing to port to an analog
  receiver.

---

## 8. Sources

- [W1] Divimath (Carl Zhou), "Latency Analysis of Analog (NTSC) vs HDZero 60/90", 2022:
  <https://www.helicomicro.com/wp-content/uploads/2022/09/WhitePaper-LatencyAnalysis-AnalogvsHDZero.pdf>
- [Z0] <https://github.com/hd-zero/hdzero-goggle> (LICENSE: MIT)
- [Z1] <https://raw.githubusercontent.com/hd-zero/hdzero-goggle/main/src/driver/hardware-goggle.c>:
  `Display_VO_SWITCH`, `AV_Mode_Switch_fpga`, `Get_VideoLatancy_status`, `AV_in_detect`, `Display_720P90_t`
- [Z2] <https://raw.githubusercontent.com/hd-zero/hdzero-goggle/main/src/driver/screen-goggle.c>: `screen_vtmg`,
  `MFPGA_Set720P60`, `MFPGA_Set720P90`
- [Z3] <https://hdzero-docs.pages.dev/goggles-operation> (analog path: comb filter, deinterlacer, upscaler)
- [P0] <https://github.com/OpenIPC/PixelPilot_rk> (LICENSE: GPL-3.0)
- [P1] <https://raw.githubusercontent.com/OpenIPC/PixelPilot_rk/master/src/main.cpp>: `init_buffer`,
  `__FRAME_THREAD__`, `__DISPLAY_THREAD__`, `set_mpp_decoding_parameters`, `feed_packet_to_decoder`,
  `--disable-vsync`, `--screen-mode`
- [P2] <https://raw.githubusercontent.com/OpenIPC/PixelPilot_rk/master/src/drm.c>: `modeset_find_plane`,
  `modeset_output_create`, `mode_refresh_mhz`
- [P3] <https://raw.githubusercontent.com/OpenIPC/PixelPilot_rk/master/src/scheduling_helper.hpp>:
  `set_thread_params_max_realtime`
- [P4a] <https://github.com/OpenIPC/PixelPilot_rk/pull/147>, [P4b] <https://github.com/OpenIPC/PixelPilot_rk/pull/126>,
  [P4c] <https://github.com/OpenIPC/PixelPilot_rk/pulls?q=is%3Apr+latency> (#127)
- [P5] <https://github.com/gehee/FPVue_rk> (GPL-3.0)
- [R0] <https://raw.githubusercontent.com/RubyFPV/RubyFPV/main/LICENSE> (Ruby Licence)
- [R1] <https://raw.githubusercontent.com/RubyFPV/RubyFPV/main/code/r_player/mpp_core.cpp>
- [R2] <https://raw.githubusercontent.com/RubyFPV/RubyFPV/main/code/base/hardware_procs.cpp>:
  `hw_set_current_thread_rt_priority`, `hw_set_current_thread_affinity`, `hw_set_process_affinity`
- [R3] <https://intofpv.com/archive/index.php/thread-27978.html> (forum claim ~40 ms)
- [H1] <https://openhd.gitbook.io/open-hd/general/faq>
- [H2] <https://raw.githubusercontent.com/OpenHD/QOpenHD/master/LICENSE> (GPL-3.0)
- [H3] <https://raw.githubusercontent.com/OpenHD/QOpenHD/master/app/videostreaming/avcodec/avcodec_decoder.cpp>:
  `open_and_decode_until_error`, `dirty_generic_decode_via_external_decode_service`
- [F0] <https://github.com/svpcom/wfb-ng> (GPL-3.0, LICENSE.txt); [F1]
  <https://raw.githubusercontent.com/svpcom/wfb-ng/master/README.md>
- [F2] <https://raw.githubusercontent.com/svpcom/wfb-ng/master/src/rx.cpp>: `Aggregator::process_packet`,
  `apply_fec`, `get_block_ring_idx`, `rx_ring_push`, `flush`, `get_flush_ts`, `send_packet`
- [F3] <https://raw.githubusercontent.com/svpcom/wfb-ng/master/src/tx.cpp>: `data_source` (fec_timeout),
  `send_packet` (k=8, n=12, fec_delay)
- [E1] <https://github.com/maddust/EZ-WifiBroadcast> (README: GPLv2, ~110/125 ms)
- [X1] <https://github.com/RomanLut/hx-esp32-cam-fpv> (MIT); [X2]
  <https://raw.githubusercontent.com/RomanLut/hx-esp32-cam-fpv/master/doc/latency.md>
- [C0] <https://github.com/Consti10/RenderingX> (LGPL-3.0); [C1]
  <https://raw.githubusercontent.com/Consti10/RenderingX/master/RenderingXCore/src/main/cpp/SuperSync/FBRManager.cpp>
  and `.../SuperSync/VSYNC.cpp`
- [C2] <https://github.com/Consti10/LiveVideo10ms> (LGPL-3.0, decode-time table); [C3]
  <https://github.com/Consti10/FPV_VR_OS>
- [M0] <https://github.com/fpv-wtf/msp-osd> (GPL-3.0); [M1]
  <https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/dji_display.c>: `dji_display_open_framebuffer`,
  `dji_display_push_frame`; [M2] <https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/duml_hal.h>
- [N1] natartos eyepiece `mods/eyepiece/bridge/dispout.c`, `hwdec.c`, `eyepiece_bridge.c` (AGPL-3.0-or-later),
  read from the vendored copy `<natartos>/` (THIRD_PARTY.md: commit `f51ba1d`):
  `dispout_open`, `dispout_push`, `on_pop`, `dispout_qsync_off`, `gui_hide_begin`, `q_push`
- [N2] <https://github.com/grom-labs/natartos/pull/5> (zuim, "eyepiece", latency claims)
- [D1] <https://www.dji.com/o4-air-unit/specs>
- [O1] <https://oscarliang.com/fpv-system-latency/>; analog component tests <https://oscarliang.com/vtx-vrx-latency-analog/>
- [I1] <https://openipc.org/low-latency>; [I2] <https://raw.githubusercontent.com/OpenIPC/wiki/master/en/fpv.md>;
  [I3] <https://github.com/OpenIPC/latency-probe> (MIT)
- [G0] <https://raw.githubusercontent.com/cbachhuber/G2GDelay/master/License.txt>; [G1]
  <https://raw.githubusercontent.com/cbachhuber/G2GDelay/master/Arduino_code/Arduino_code.ino>; repo
  <https://github.com/cbachhuber/G2GDelay>; paper <https://arxiv.org/pdf/1510.01134>
- [Q1] <https://github-wiki-see.page/m/MiSTer-devel/Wiki_MiSTer/wiki/Lag-Explained>
- [Q2] <https://www.blurbusters.com/blur-busters-lagless-raster-follower-algorithm-for-emulator-developers/>,
  <https://forums.libretro.com/t/an-input-lag-investigation/4407/628>
- [K1] <https://www.kernel.org/doc/html/latest/driver-api/usb/usb.html> (asynchronous URBs and throughput)
- [PT1] <https://patents.google.com/patent/US9813659B1>; [PT2] <https://patents.google.com/patent/US5818543>
- Our own: `docs/latency/notes-claude.md`,
  `docs/sources/2026-12-06-community-research-internal-vs-external.md`,
  `<opendji>/{s2_ap_hook.c, s2_sdr_daemon.c, cvbs_snap.c, cvbs_snap.h, fm_s8_ap.h}`
