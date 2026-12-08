# Lane: display genlock and beam racing (sub-frame display latency)

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Date: 2026-12-08. Author: Claude Opus 5.5 (research agent, prior-art lane "display-genlock-beamracing").
Scope: how to put decoded analog lines onto the DJI Goggles 3 panel (vop0 → DSI → Pixelworks Iris → SeeYA micro-OLED)
with the display adding < 2 ms. Nothing here was run on the goggles. All latency numbers are marked
**measured** (by whom, how) or **claimed**. Our own numbers come from `docs/latency/notes-claude.md`.

---

## 0. Short answer

Yes, this problem has been solved in open source, several times, and every solution uses the same two ideas:

1. **Single-buffer ("front buffer") output: write each line into the buffer that is being scanned out, just ahead
   of the scan.** RGBtoHDMI (GPL-3.0, Raspberry Pi) does exactly this with its default *Num Buffers = 1* and is
   **measured at 3.6 ms** input-to-output lag by its authors with an oscilloscope. MiSTer's `vsync_adjust=2`
   ("low latency mode (single buffer)") is **claimed** at about 4 scanlines. OSSC does it with a few-line buffer
   (**claimed** < 2 input scanlines). Carmack's "continuous time warp" and Blur Busters' "lagless VSYNC /
   frameslice beam racing" are the same idea on a GPU.
2. **Lock the output frame to the input field (genlock / frame lock),** so the scan never overtakes the writer
   and there is no tear and no judder. Three variants exist:
   - **push-triggered variable refresh** (MiSTer ascal `o_vrr_sync`: the output vertical counter waits in the
     front porch until the input frame arrives; same as FreeSync/Qsync);
   - **pixel-clock servo** (RGBtoHDMI: PLLH stepped in 334 ppm steps until HDMI vsync falls on a target input
     line; MiSTer: HDMI PLL set so output period = core period; GBS-Control: Si5351 clock P-controller);
   - **vertical-total servo** (GBS-Control `runVsync()`: add/remove a few lines of VTOTAL depending on the
     measured phase; OSSC: output counters reset on every input frame change).

**The decisive finding for us:** the goggles already expose the knobs needed. `grom-labs/natartos`
(AGPL-3.0) `mods/eyepiece/bridge/dispout.c` shows, from DJI's own `/system/bin/test_disp`, that through
`libduml_hal.so` a user process can (a) acquire the **VIDEO0** hardware plane on vop0/vop1 and push NV12 frames
to it zero-copy (`duss_hal_display_aquire_plane`, `push_frame`), (b) get a **per-refresh callback**
(`register_frame_cycle_callback`) that gives us vsync timestamps, and (c) enable **Qsync variable refresh**
(`duss_hal_display_qsync_set({vfp, enable})`: "the panel may stretch its vertical front porch up to vfp lines";
stock VFP 16). That is precisely MiSTer's VRR genlock mechanism. `hwdec.c` in the same project shows how to
allocate the NV12 frame descriptors from `/dev/ion0` ourselves.

**Recommendation (quantified in section 3):**

| Step | What | Display-added (decoded line in memory → photon) | Risk |
|---|---|---|---|
| 1 | VIDEO0 plane, whole-field push on the pop callback, 100 Hz free-run | avg ≈ 17 ms, worst ≈ 35 ms (est.) | low |
| 2 | + front-buffer writes (single buffer, beam racing), 100 Hz free-run | avg ≈ 5 ms, worst ≈ 10 ms, one moving tear (est.) | low |
| 3 | + Qsync push-triggered refresh, 100 Hz timing stretched to 59.94 Hz | avg ≈ 3–4 ms, no tear (est.) | medium (panel VRR range unknown) |
| 4 | + panel in its 60 Hz / 50 Hz Iris config (exists: `iris_cfg_seeya_fhd_{50,60}fps_video`) + small Qsync | **≈ 1–2 ms**, no tear, no judder (est.) | medium (mode switch API unknown) |

Today the hand-off (file → `mod_sdr_view` poll → GUI → compositor → gfx0) is unmeasured, guessed 20–40 ms. Step 4
meets the "display adds < 2 ms" goal, provided the Iris runs in pass-through (PT) mode and does not hold a frame —
which must be measured (section 5).

---

## 1. Facts about our display path (from our own notes + natartos code)

From `docs/latency/notes-claude.md` §3a (**measured** read-only on the goggles
2026-12-08): no DRM and no fbdev; DJI driver `/dev/dji_display` (module `dji_lcdc`); `vop0` vsync 100 Hz, `vop1`
59 Hz; planes `gfx0` (plane 5, the GUI compositor's) and `video` (plane 4); Pixelworks Iris configs
`iris_cfg_seeya_fhd_{50,60,90,100}fps_video`; `dji_lcdc` parameters `vsync_log`, `frame_log0..2`, `repeat_th`,
`force_cfg`.

From `grom-labs/natartos` @ f51ba1d, `mods/eyepiece/bridge/dispout.c` (SPDX AGPL-3.0-or-later, "EXPERIMENTAL —
from static analysis of /system/bin/test_disp") —
https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/dispout.c :

- `dlopen("libduml_hal.so")`, symbols `duss_hal_device_open`, `duss_hal_display_open`,
  `duss_hal_display_aquire_plane`, `duss_hal_display_plane_blending_set`, push-frame, frame-cycle callback,
  optional `duss_hal_display_qsync_set` (struct `D`, ~L33–43; dlsym ~L92–106).
- Device `"/dev/dji_display"` (~L180). Loop over `MAX_VOP = 2`, VOP mask default 3 (both); comment guesses
  "0 = left, 1 = right eye?".
- `PLANE_VIDEO0 = 4`, `ACQUIRE_MODE = 6` ("what test_disp passes for an explicit plane id"), error text
  "acquire VIDEO0 on vop %d ... (in use by live view?)".
- Without a blending config "every pushed frame is silently dropped (black screen)". GUI planes GRAPH0/1 sit
  above VIDEO0.
- **No hardware scaler**: `duss_hal_display_plane_scale_set` returns -1001; smaller frames are centred with
  `hoffset`/`voffset`.
- `typedef int (*pop_cb_t)(void *inst, int8_t plane, void *fb, void *user);` — "frame `me` leaves the screen at the
  refresh that latches the next one"; `-M` metrics compute push→latch and refresh interval (p50/p95/max).
- **Display queue = 6 frames**: "The display drops frames when they arrive faster than it scans out (queue of 6;
  e.g. 100 fps into the 100 Hz panel with jitter) and does NOT return dropped frames through the frame-cycle
  callback."
- **Qsync**: `disp_qsync_t { uint32_t vfp; uint8_t enable; }`, comment "duss_hal_display_qsync_set config
  (test_disp "set_qsync $vfp $enable"): variable refresh — the panel may stretch its vertical front porch up to
  ..." lines, stock VFP 16; applied on VOP 0 only; `dispout_qsync_off()` restores `vfp = 16, enable = 0` on close
  and in the crash handler.

From `mods/eyepiece/bridge/hwdec.c` (AGPL-3.0-or-later) —
https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/hwdec.c :
frame descriptors are `FRM_DESC_SZ = 0x330` bytes (calloc), memory from `hal.device_open("/dev/ion0")` +
`hal.mem_alloc(..., align 0x80)` into slot `FRM_MEM` (0x20), mapped with `hal.mem_map`; size
`1.5 * stride * h16` page-aligned; **stride 256-aligned**; `FRM_FMT` (0x28) = `PIXFMT_NV12` (2), `FRM_W/FRM_H`,
`FRM_STRIDE` (0x40), `FRM_UV_OFF` (0x60) = `h*stride`, `FRM_UV_H` (0x68) = `h/2`, `FRM_PLANES` (0xb0) = 2,
`FRM_PTS` (0x30) u64 timestamp; optional `hal.mem_sync(mem, dir)`; comment that the buffer is **uncached**
("reading the uncached buffer is slow").

Eyepiece README (same commit) —
https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/README.md :
pipeline "VC8000D decode ──► VIDEO0 plane ──► display"; `-O plane[:M]` "zero-copy scan-out on the VIDEO0 plane of
VOP mask M (default plane:3)"; `-F N` frame buffers (default 12); `-M` display timing every 3 s;
`-Q VFP` "experimental: display qsync (variable refresh)"; tested on firmware 01.00.1600. No latency numbers.

Panel: SeeYA micro-OLED datasheet (SY072WCM06, 0.72", 1920×1200; the goggles' exact part is not public) —
https://cdn.shopify.com/s/files/1/0264/7629/files/SEEYA_SY072WCM06_Preliminary_Specification_V0.2_20221018.pdf :
"Support MIPI DSI **Video mode**: non-burst mode with sync pulse and non-burst mode with sync event" (no command
mode, so no panel-side frame memory / partial update), "Frame rate 50Hz~70Hz", "Normal/Rolling/Dimming mode"
(emission modes), TE output with *Set Tear Scanline (44h)*, vertical/horizontal scan direction control.
(The document is marked NDA by SeeYA; it is hosted publicly by a reseller. Only facts are cited here.)

Consequences:
- MIPI DSI **command mode / partial updates are not available at the panel** (video-mode only). Beam racing must
  be done on the SoC side: the LCDC reads our buffer line by line in step with the DSI video stream.
- Our 640×360 ARGB canvas cannot be scaled by the VIDEO0 plane. We must render at output resolution (e.g. 1440×1080
  4:3 centred, or 1920×1080) in NV12 ourselves — which is cheap (section 4.3).
- The 50/60 Hz Iris configs + the 50–70 Hz panel range mean **a 59.94/50 Hz genlocked panel is within spec**.

---

## 2. Prior art, project by project

### 2.1 RGBtoHDMI (hoglet67) — the closest match to what we need

- URL: https://github.com/hoglet67/RGBtoHDMI — **GPL-3.0** (About/LICENSE). Bare-metal Raspberry Pi that samples
  retro RGB/YUV video and outputs HDMI.
- What: captures lines into a framebuffer that the Pi's HDMI pipeline is scanning; the HDMI pixel clock is servoed
  so the HDMI frame is phase-locked to the input.
- Latency: **measured 3.6 ms** input→output by the project (BBC Micro flashing the screen 1 frame in 8,
  RGBtoHDMI → HDMI-to-VGA converter → oscilloscope, 720×576@50; includes the converter) —
  https://github.com/hoglet67/RGBtoHDMI/wiki/Lag-Measurement . **Claimed** "around 4 milliseconds (less than a
  quarter of a frame)" — https://github.com/hoglet67/RGBtoHDMI/wiki/Reference-Guide .
- Technique (Reference Guide): *Genlock Line* "should generally be towards the top of the screen to minimise lag";
  low lag because "the Pi reads the video out of the frame buffer almost immediately after it has been written by
  the capture code"; *Num Buffers*: default 1; "Settings 2 to 4 add 1 to 3 frames of lag respectively"; more
  buffers only to avoid tearing **if genlock is disabled**.
- Code read:
  - `src/rgb_to_hdmi.c` `recalculate_hdmi_clock(int genlock_mode, int genlock_adjust)`:
    `source_vsync_freq = 2e9 / vsync_time_ns`, `display_vsync_freq = 1e6*pixel_clock/htotal/vtotal` (htotal/vtotal
    from `PIXELVALVE2_*`), `hdmi_error_ppm`, `f2 /= 1.0 + (genlock_adjust * GENLOCK_PPM_STEP)/1e6`,
    `set_pll_frequency(f2/PLLH_ANA1_PREDIV, PLLH_CTRL, PLLH_FRAC)`; drift bounds 50000/20000/10000 ppm; reverts if
    outside MIN/MAX pixel clock. —
    https://github.com/hoglet67/RGBtoHDMI/blob/master/src/rgb_to_hdmi.c
  - same file, `recalculate_hdmi_clock_line_locked_update(int force)`: averages line time and vsync period over
    `AVERAGE_VSYNC_TOTAL` (125) fields, corrects the capture clock, then phase error
    `difference = (vsync_line >> adjustment) - ((total_lines >> adjustment) - parameters[F_GENLOCK_LINE])` and steps
    `genlock_adjust` up/down; returns 0 off / 1 unlocked / 2 locked; waits `frame_delay` fields between steps.
  - `src/defs.h`: `GENLOCK_PPM_STEP 334`, `GENLOCK_MAX_STEPS 6`, `GENLOCK_THRESHOLDS {0,5,10,16,25,35}` (lines),
    `GENLOCK_LOCKED_THRESHOLD 2`, `GENLOCK_FRAME_DELAY 12`, `GENLOCK_SLEW_RATE_THRESHOLD 10000`,
    `AVERAGE_VSYNC_TOTAL 125`, `MEASURE_NLINES 100`, `NBUFFERS 4` —
    https://github.com/hoglet67/RGBtoHDMI/blob/master/src/defs.h
  - `src/rgb_to_fb.S` `show_vsync`: polled from the capture loop (`process_line_loop`); when the HDMI-side
    `VSYNCINT` bit in `INTPEND2` is pending it stores the **current capture line counter `r5` into `vsync_line`** —
    i.e. the phase detector is "which input line was being captured when the display vsync happened". (Multi-buffer
    path: `FLIP_BUFFER` after the last line, "Flip to it on next V SYNC" — that is the higher-lag mode.) —
    https://github.com/hoglet67/RGBtoHDMI/blob/master/src/rgb_to_fb.S
- For us: the phase detector maps 1:1 onto natartos' pop callback (display refresh) + our decoder's current input
  line number. The 125-field average, 12-field step delay and ±2-line lock window are good starting parameters.

### 2.2 OSSC (marqs85) — line multiplier, frame lock by counter reset

- URL: https://github.com/marqs85/ossc (branch v1-series) — **GPL-3.0**.
- Latency: **claimed** "Very low latency (less than 2 input scanlines)" — https://junkerhq.net/xrgb/index.php?title=OSSC .
- Code read: `rtl/scanconverter.v` (v1-series) — https://github.com/marqs85/ossc/blob/v1-series/rtl/scanconverter.v :
  output counters `h_cnt`/`v_cnt`; in normal mode a resynchronised input frame-change strobe
  (`frame_change_resync <= ~frame_change_prev & frame_change ...`, after two flops `frame_change_sync1/2_reg`)
  **resets `h_cnt <= 0; v_cnt <= V_STARTLINE;`** — the output frame restarts on every input frame, so output
  VTOTAL absorbs the mismatch (frame lock without a frame buffer). `NUM_LINE_BUFFERS = 32`; comment
  "Start 1 line before active so that linebuffer can be filled from DRAM in time"; ~14-clock pixel pipeline.
  Latency set by `V_STARTLINE` (hv_out_config3) relative to input frame change.
- For us: "restart the output frame on the input V-sync, latency = a fixed line offset" is exactly push-triggered
  Qsync. The OSSC also shows the line-multiplication principle (output lines = k × input lines, same frame period)
  that our 240→1080 vertical mapping uses.

### 2.3 MiSTer: Main_MiSTer `vsync_adjust` + Template `ascal.vhd`

- URLs: https://github.com/MiSTer-devel/Main_MiSTer (**GPL-3.0**), scaler
  https://github.com/MiSTer-devel/Template_MiSTer/blob/master/sys/ascal.vhd (own permissive header: "can be freely
  distributed and used for any purpose"; VHDL, ideas only for us).
- `MiSTer.ini`: "Set to 1 for automatic HDMI VSync rate adjust to match original VSync. Set to 2 for low latency
  mode (single buffer)." "Adjusting is done by changing pixel clock. Not every display supports variable pixel
  clock." `vrr_mode` 0–4 incl. "Force Enable MiSTer VRR (vsync_adjust must be 0)" —
  https://github.com/MiSTer-devel/Main_MiSTer/blob/master/MiSTer.ini
- Latency **claimed** (wiki): `vsync_adjust=2` "about 4 scanlines of latency"; 0 or 1 "up to 2 frames" —
  https://github.com/MiSTer-devel/Wiki_MiSTer/wiki/Lag-Explained (read via github-wiki-see.page mirror).
- Code read: `video.cpp` `video_mode_adjust(bool force)`: reads core frame time `vtime` (100 MHz ticks) via
  `UIO_GET_VRES`, `Fpix = 100 * htotal * vtotal / vtime`, `video_set_mode(v, Fpix)` → `setPLL(Fpix, ...)`
  (`Fpix = 50*(M+K)/C`); for `vsync_adjust == 2` it adds up to 8 VFP lines so the PLL lands on an integer
  (`pll_request_on_integer`, `PLL_INT_GUARD_PPM 10.0`) —
  https://github.com/MiSTer-devel/Main_MiSTer/blob/master/video.cpp
- `ascal.vhd`: input start-of-frame `IF i_pvs='1' AND i_vs_pre='0' THEN i_sof<='1'`; output VRR alignment
  `o_vrr_sync<=(o_vrr='1' AND (o_sync OR o_sync_max) AND o_vcpt2>=o_vdisp AND o_vcpt2<o_vsstart)` and on
  `o_vrr_sync2` → `o_vcpt_pre3<=o_vsstart` — **the output vertical counter idles in the front porch until the input
  frame sync (or a max timeout) and then starts the sync** = push-triggered variable refresh; `o_lltune` "Low lag
  PLL tuning" exports i_vss/o_vss/clock bits so the ARM side can servo the PLL.
- For us: MiSTer VRR mode is the same contract as DJI Qsync (`vfp` = max stretch). The `vsync_adjust=2` "single
  buffer + output period = input period" is our Step 4.

### 2.4 GBS-Control (ramapcsx2) — frame lock on a cheap scaler

- URL: https://github.com/ramapcsx2/gbs-control — **GPL-3.0**. README claims "very low lag" (no number).
- Code read: `framesync.h` `FrameSyncManager` — https://github.com/ramapcsx2/gbs-control/blob/master/framesync.h :
  - measurement: interrupt timestamps with `rsr %0,ccount` on input and output vsync (`MeasurePeriod`,
    `vsyncInputSample`, `vsyncOutputSample`); `vsyncPeriodAndPhase()` gives `inPeriod` and
    `diff = (outStart - inStart) % inPeriod`; plausibility 47–86 Hz;
  - init: `bestHtotal = inHtotal * inPeriod / outPeriod` (`findBestHTotal()`);
  - **vertical-total bang-bang** `runVsync()`: `target = syncTargetPhase * period / 360`; if phase > target
    correction 0 else `syncCorrection` lines added to VTOTAL (and VS start), written at a field boundary
    (`STATUS_VDS_FIELD` poll);
  - **clock P-controller** `runFrequency()`: `latency_err_frames = (phase - target)/clk * fps`,
    `correction = 0.0038 * latency_err_frames` ("2/525, the difference between SNES and Wii 240p"),
    clamps `MAX_CORRECTION = 0.0006`, `MAX_FPS_CHANGE = 0.0006`, Si5351 stepped 1000 Hz at a time; requires two
    consistent input measurements.
- For us: if Qsync push-trigger does not work, toggling VFP by a few lines per field (GBS `runVsync`) is the
  lowest-risk phase servo — it never touches the DSI/pixel clock (which also feeds the Iris).

### 2.5 Beam racing on GPUs: Blur Busters "lagless VSYNC", WinUAE, RetroArch, Carmack

- Algorithm (Mark Rejhon, in RetroArch issue #6984, open since 2018) — https://github.com/libretro/RetroArch/issues/6984 :
  present the partly drawn frame repeatedly in *frameslices* with VSYNC OFF, keeping the tearline inside a jitter
  margin ahead of the real raster; raster position estimated from VSYNC timestamps as a time offset in the refresh
  cycle (raster register optional), ~5 % VBI; "at least 2 frameslices per refresh" → "always subrefresh" lag;
  3 slices per NTSC Hz ≈ 1/180 s, 16 slices ≈ 1/1000 s; **claimed measured** 1–2 frameslices behind the original
  machine on VGA. WinUAE (GPL-2.0, ideas only) cited as the mature implementation. RetroArch itself never merged it
  (PR #16142 that the issue links is "BFI Enhancements", not beam racing —
  https://github.com/libretro/RetroArch/pull/16142). The Blur Busters article itself returned HTTP 403
  (https://blurbusters.com/blur-busters-lagless-raster-follower-algorithm-for-emulator-developers/).
- Carmack, "Latency mitigation strategies" (archived) — https://danluu.com/latency-mitigation/ : warping "directly to
  the front buffer being scanned for video", a core "warping scan lines at roughly the speed they are consumed";
  bottom of a 60 Hz screen changes 16 ms after the top; displays that buffer frames undo the gains; OLED switching
  "well under a millisecond"; CRT end-to-end < 4 ms (**claimed**).
- Android front-buffered rendering (androidx `graphics-core`, Apache-2.0): `GLFrontBufferedRenderer` renders into
  "the front buffered layer which is simultaneously being presented to the display", then hands off to a
  multi-buffered layer to hide tearing — https://developer.android.com/reference/androidx/graphics/lowlatency/GLFrontBufferedRenderer ;
  EGL extension `EGL_ANDROID_front_buffer_auto_refresh` asks the compositor to compose on every refresh for
  front-buffer clients — https://registry.khronos.org/EGL/extensions/ANDROID/EGL_ANDROID_front_buffer_auto_refresh.txt .
  Meta's Gear VR timewarp did the final warp "at the very last moment" before scan-out —
  https://developers.meta.com/vr/blog/understanding-gameplay-latency-for-oculus-quest-oculus-go-and-gear-vr/ .
- Linux DRM equivalents (for completeness; the goggles have no DRM): async/tearing flips
  (`DRM_MODE_PAGE_FLIP_ASYNC`, atomic support via `DRM_CAP_ATOMIC_ASYNC_PAGE_FLIP`) —
  https://docs.kernel.org/gpu/intel-display/async-flip.html ,
  https://lore.kernel.org/dri-devel/202310172311.kgvIGcqy-lkp@intel.com/t/ ; VRR `VRR_ENABLED` CRTC property —
  https://docs.kernel.org/gpu/drm-kms.html#variable-refresh-properties .
- For us: the "raster estimate from vsync timestamps + margin of 1–2 write slices" rule sets our write schedule.
  Our "frameslice" is one USB chunk of decoded lines.

### 2.6 Pixelworks Iris (does it add a frame?)

- No public Iris datasheet. The only primary source is vendor kernel code, **GPL-2.0-only** (ideas only, never
  copy): OnePlus SM8250 `techpack/display/msm/dsi/iris/` (Iris 5) —
  https://github.com/OnePlusOSS/android_kernel_oneplus_sm8250/tree/oneplus/SM8250_R_11.0/techpack/display/msm/dsi/iris
  - `dsi_iris5_def.h`: modes `IRIS_MODE_RFB 0x0`, FRC_* (0x1..), `IRIS_MODE_PT 0x11`, `IRIS_MODE_BYPASS 0x15`,
    `pwil_mode {PT_MODE, RFB_MODE, FRC_MODE}`, `iris_abypass_status {PASS_THROUGH_MODE, ANALOG_BYPASS_MODE, ...}`,
    comment "Use Iris Analog bypass mode to light up panel / Note: input timing should be same with output
    timing", `IRIS_FRC_LOW_LATENCY = 127`.
  - `dsi_iris5_mode_switch.c`: `iris_rfb_mode_enter()` picks **PT when `rx_mode == tx_mode`** (video in, video out),
    else RFB (panel refreshed in command-display mode: `cmd_disp_on = 1`); **FRC** configures memory frame buffers
    (`video_baseaddr`, `mv_baseaddr`, "frame drop threshold") → MEMC adds ≥ 1 frame; `frc_low_latency` only trims
    FIFO depth. `iris_get_mode()` reads `PWIL_STATUS`: 2 = PT, 4 = RFB, 8 = FRC.
- Inference (not verified on DJI): DJI's config names `iris_cfg_seeya_fhd_*fps_video` mean video-mode input and a
  video-mode panel at the same rate → **PT mode, line-buffered, no frame store** (µs to a few lines). If DJI used
  FRC (e.g. to make 100 Hz from 50/60), the Iris would add ≥ 10 ms and kill every scheme below. **Must be
  measured** (section 5).

### 2.7 Direct-plane FPV displays (context)

- `suhocki/dji-goggles3-pc-display` (MIT scripts; AGPL binaries from toolya/natartos) — 8–12 ms send-to-screen,
  ~3 ms decode, 96–101 fps (**claimed** by the author, method not described) —
  https://github.com/suhocki/dji-goggles3-pc-display . Uses the natartos Eyepiece bridge (VC8000D → VIDEO0).
  This is the existence proof that VIDEO0 pushes work on firmware 01.00.0900/1600.
- `OpenIPC/PixelPilot_rk` (GPL-3.0) — digital FPV, decoded frames straight to a DRM plane (`drm.c`), reports
  `decode_and_handover_ms` but publishes no number — https://github.com/OpenIPC/PixelPilot_rk .
- Visor Analog (closed) ~20 ms average, 8–12 ms lows (review measurement / developer claim, see
  `docs/sources/2026-12-06-community-research-internal-vs-external.md`). Its variance ("latency varies") is
  consistent with free-running 100 Hz whole-frame pushes; that is a hypothesis, not a finding.

---

## 3. Options for our goggles, quantified

Definitions. NTSC: line 63.556 µs, field 16.683 ms, ~240 active lines ≈ 15.25 ms. PAL: 64 µs, 20 ms, 288 active
lines ≈ 18.43 ms. Display active scan ≈ 0.96 × refresh period (1080 of ~1125 total lines; vop0's real VTOTAL is
still to be read). "Display-added" = from the moment a decoded line is in memory to photon, excluding RF,
transport and decode (those are budgeted in notes-claude §1). p = row position 0 (top) … 1 (bottom).
m = safety margin of the writer over the scan = write-slice period + jitter (≈ 0.5–1 ms with 2–8 KB USB chunks).

| # | Option | Formula | Display-added | Tear / judder | Needs |
|---|---|---|---|---|---|
| 0 | Today: ARGB canvas file → `mod_sdr_view` poll → GUI → compositor → gfx0 | unknown | **20–40 ms (guess, unmeasured)** | judder | nothing |
| 1 | VIDEO0, push whole field when complete, 100 Hz free-run, push only on pop | (1−p)·15.25 + U(0,10) + p·9.6 | avg ≈ 17 ms, 0–35 ms | judder (1–2 refreshes per field) | VIDEO0 push |
| 1b | as 1 but queue not drained (push every decode) | + up to 5 queued refreshes | up to +50 ms | — | (pitfall: natartos queue of 6) |
| 2 | VIDEO0, **front buffer** (single buffer, written in place), 100 Hz free-run | U(0,10) + small | **avg ≈ 5 ms, max ≈ 10 ms** | one tear per refresh, moving (beat 100 vs 59.94 Hz) | buffer rescanned when no new push |
| 3 | Whole-field push, genlocked 60 Hz (push-triggered) | (1−p)·15.25 + p·16 | 15.25–16 ms, constant | none | 60 Hz + Qsync |
| 4 | **Front buffer + Qsync push-triggered, 100 Hz timing stretched to 59.94 Hz** | 5.65·(1−p) + m | **avg ≈ 3–4 ms**, top ≈ 6.5, bottom ≈ 1 | none | VFP stretch ≈ 6.7 ms (~730 lines) accepted by panel |
| 5 | **Front buffer + 60 Hz Iris/panel config + small Qsync (or VFP servo)** | m + 0.75·p | **≈ 1–2 ms** | none | 60/50 Hz mode switch + Qsync or VFP toggle |
| 5-PAL | same at 50 Hz | m + (19.2−18.43)·p | ≈ 1–2 ms | none | 50 Hz mode |

Why option 5 never tears: at 60 Hz the output scans 1080 rows in ≈ 16.0 ms while the input delivers 240 lines in
≈ 15.25 ms, so once the scan starts m behind the writer at the top, it only falls further behind (by ≤ 0.75 ms at
the bottom). At 100 Hz timing (option 4) the scan is faster (≈ 9.6 ms) and must start ≥ 5.65 ms + m after the
first input line, so the top rows pay ≈ 5.65 ms.

Savings vs our notes' "streaming, direct plane" estimate (0–10 ms, avg 5): option 5 saves ≈ 3–4 ms average and
≈ 8 ms worst case and removes tears/judder; vs today's unmeasured 20–40 ms it saves ≈ 18–38 ms.

What the 5 ms glass-to-glass dream leaves for the display: with option 5 (≈ 1.5 ms) + transport/decode
(≈ 1–2 ms, v2 design) the goggles add ≈ 3 ms after the antenna; the camera then decides whether 5 ms is reachable.

---

## 4. How to implement it on our stack (concrete)

### 4.1 New component `analog_disp` (display sink) — port of natartos `dispout.c` + buffer alloc from `hwdec.c`

- License: natartos is AGPL-3.0-or-later → can be ported into our AGPL-3.0 repo with attribution in
  `THIRD_PARTY.md` (pin commit f51ba1d).
- Where it runs: a normal NDK (bionic) process or a natartos-style mod `.so` inside `dji_glasses`.
  `s2_sdr_daemon.c` is freestanding (raw `svc #0` syscalls, no libc), so it cannot `dlopen("libduml_hal.so")`
  itself. Two clean splits:
  - (preferred) `s2_sdr_daemon` keeps the USB stream and writes demodulated samples (v2: int8 at 7.68 MS/s) into a
    shared-memory ring (`memfd`/tmpfs mmap) with a sequence number and ring position per chunk; `analog_disp` runs
    the streaming line decoder (`cvbs_snap.c` is freestanding C99 and links into either) and writes rows straight
    into the scanned NV12 buffer — no IPC per line;
  - or the daemon writes rows into a dma-buf/ION buffer that `analog_disp` exported (fd passed over a unix socket).
- Calls (names from dispout.c): `duss_hal_device_open("/dev/dji_display")` → `duss_hal_display_open` →
  `duss_hal_display_aquire_plane(disp, 6, &plane)` for `PLANE_VIDEO0 = 4` on vop0 (and vop1 if it is the second
  eye) → `duss_hal_display_plane_blending_set` (enable, `glb_alpha_val = 255`, order) → `register_frame_cycle_callback`
  → `push_frame`. Optional `duss_hal_display_qsync_set({vfp, enable})`. Always restore `{16, 0}` on exit, on
  SIGTERM/SIGSEGV (natartos does this in its crash handler) and when the analog source is lost.
- Buffers: 2 × NV12 1920×1080 (stride 2048, 256-aligned; UV offset = 1080·2048; size ≈ 3.3 MB each) from
  `/dev/ion0` via `hal.mem_alloc/mem_map`, descriptors of 0x330 bytes filled as in hwdec.c. Fill UV with 0x80 once
  (monochrome; colour later). The buffer is uncached → write rows with sequential 16-byte NEON stores, `dsb st`
  after each slice; never read it back.
- Planes: VIDEO0 sits under GRAPH0/1; keep the DJI GUI transparent or hidden like the Eyepiece bridge does
  (`fb_shared` overlay trick / `-T`) — and DJI live view must not hold VIDEO0 (acquire returns an error if it does).

### 4.2 Step 1–2: queue discipline and front-buffer writes

- Never have more than one frame queued: push only from the pop callback (natartos: queue of 6, drops are not
  returned → up to +50 ms and leaked buffers).
- Front buffer: push buffer A once; keep writing rows into A. Hypothesis to verify first: the LCDC rescans the last
  latched buffer when nothing new is pushed (natartos' comment "frame `me` leaves the screen at the refresh that
  latches the next one" suggests yes; `dji_lcdc` has a `repeat_th` parameter). If the LCDC insists on a push per
  refresh, alternate A/B per field and write field N into buffer N mod 2 *before and while* it is latched.
- Raster estimate (Blur Busters): `row(t) = (t − t_pop)/T_refresh · VTOTAL − VBP` using the pop-callback timestamp
  as the vsync reference (or `dji_lcdc vsync_log` timestamps); run the writer thread SCHED_FIFO on one A55 core.

### 4.3 Rendering rows at output resolution (replaces `cvbs_snap_blit_640x360`)

- In `cvbs_snap.c` the line renderer (the loop over `x < CVBS_SNAP_W` at ~L524–541, `step = actd / W`) can render
  any width: render **1440 px** (4:3 centred, `hoffset = 240`) or 1920 px (16:9) directly — no scaler needed (VIDEO0
  has none). Replace the persistent 640-wide `luma[]` + `cvbs_snap_blit_640x360` with a row callback
  `on_line(field_parity, input_line, const uint8_t *y, t_us)`.
- Vertical: 240 lines → 1080 rows = 4.5 rows per line (288 → 1080 = 3.75 for PAL). Bob deinterlace per field: odd
  fields offset by half an input line (2.25 rows) — `cvbs_snap` already measures the parity fraction
  (`ln_frac_x1000`). Linear interpolation between line i−1 and i costs one input line (63.6 µs) of delay.
- Cost: 1080 × 1440 B per field = 1.56 MB / 16.7 ms ≈ 93 MB/s of uncached sequential stores — a few % of one
  A55 core.

### 4.4 Step 3–4: genlock

- **Push-triggered (MiSTer `o_vrr_sync`, OSSC counter reset):** enable Qsync with `vfp` ≥ the stretch needed;
  at each detected input field start push (or re-push) the field's buffer at `t_field0 + d + m − Δ_push→row0`,
  where Δ is measured once with the `-M`-style push→latch metric. First experiment: does a push during a stretched
  front porch start the scan immediately? (measure refresh interval = push interval).
- **Phase servo fallback (RGBtoHDMI + GBS-Control):** phase detector = input line being decoded at each pop
  callback; target = `GENLOCK_LINE` such that the scan of output row 0 trails the writer by m; average the field
  period over ~125 fields; step at most once per ~12 fields; lock window ±2 lines; actuator = Qsync `vfp`
  toggled between nominal and nominal + k lines per field (GBS `runVsync` bang-bang). Do not touch the DSI pixel
  clock (it also clocks the Iris); RGBtoHDMI/MiSTer could change PLLs only because nothing sat behind HDMI.
- **Panel rate:** start with option 4 (100 Hz timing + Qsync stretch) using small steps (e.g. vfp max 16 → 100 →
  300 → 730 lines) while watching for flicker/blanking; then find how DJI selects
  `iris_cfg_seeya_fhd_60fps_video` (candidates: a `libduml_hal` display-mode call, the `dji_lcdc force_cfg`
  parameter, `test_disp` commands) for option 5.
- Loss of signal: disable Qsync, free-run, push a "no signal" frame.

### 4.5 Upstream changes that make the margin m small

- USB chunk size: m ≥ one write slice. 8 KB int8 chunks at 7.68 MS/s = 1.07 ms; 2 KB = 0.27 ms. Blur Busters'
  rule of 1–2 slices of margin → m ≈ 0.5 ms with 2 KB chunks, ≈ 2 ms with 8 KB.
- Timestamp every chunk with its ring position (already planned in v2) so the decoder knows the absolute time of
  each input line — required by both the raster estimate and the genlock phase detector.

---

## 5. Measurements needed before trusting the numbers

1. **Iris mode / added frame:** read-only, look for Iris mode in kernel log/debugfs (`PWIL_STATUS`-like state:
   PT vs RFB vs FRC). Optical: push alternating black/white full frames on the pop callback; photodiode on the
   eyepiece (top rows); compare pop timestamp → light. ≈ VBP + few rows = PT; ≈ +1 refresh = Iris frame store.
2. **Rescan behaviour:** push one buffer, modify a band of rows with the CPU without pushing; does the change
   appear? (camera or photodiode).
3. **Qsync semantics:** with `qsync_set({vfp, 1})`, push at 59.94 Hz; pop-callback intervals should become
   16.68 ms. Then try larger `vfp` values in steps. Restore `{16, 0}`.
4. **VTOTAL / line time of vop0:** from `dji_lcdc` `vsync_log`/`frame_log` or the HAL; needed for the raster
   estimate.
5. **Which VOP drives which eye** (vop0 100 Hz, vop1 59 Hz observed): natartos pushes to both by default and enables
   Qsync on VOP 0 only.
6. Glass-to-glass with the photodiode/LED rig from notes-claude Q7, before and after each step.

## 6. Risk to the goggles (all steps must stay volatile)

- Steps 1–2: userspace HAL calls only, same as the natartos Eyepiece bridge (in use on firmware 01.00.0900/1600).
  Reboot clears everything. Risk: low (GUI may stay hidden until the process exits).
- Steps 3–4 (Qsync): runtime panel timing change; natartos marks it EXPERIMENTAL. Worst case flicker/blank panel
  until `qsync_set({16,0})` or reboot. Raise `vfp` gradually. Risk: medium.
- Step 5 (50/60 Hz mode switch): reprograms the Iris/panel config through DJI's own path only, never by writing
  Iris registers ourselves. Unknown API → research first. Risk: medium; reboot restores the stock mode.
- Never write `/system`, `/vendor/modem_firmware`, panel/Iris OTP or firmware.

## 7. Hints for the open picture problems (from this lane)

- **V-sync missing in ~1/3 of snapshots:** every frame-lock implementation uses a *flywheel* time base, not per-
  frame detection: RGBtoHDMI averages the field period over 125 fields and counts lines from it; OSSC/ascal run
  free counters re-phased by the input frame strobe; GBS-Control accepts a period only if two measurements agree
  and the rate is within 47–86 Hz. For `cvbs_snap_decode_i16` (it returns 0 when `nv == 0`): keep the last V-sync
  as an absolute sample index (needs the ring position / chunk timestamp), predict `line = round((t − t_vsync) /
  T_line) mod 262.5` with T_line from the long-term median, and place lines from V-sync-less snapshots with that
  prediction; accept a new V-sync only within ±2 lines of the prediction (RGBtoHDMI lock window).
- **Herringbone in MRC only (hypotheses to test, not findings):** (a) per-line H position jitter: OSSC/RGBtoHDMI
  never place a line by its own H edge — they sample with a clock phase-locked to H-sync (PLL bandwidth setting in
  OSSC, line time averaged over `MEASURE_NLINES 100` in RGBtoHDMI). Our renderer uses each line's own `g_h[i]`.
  If MRC makes the sync edge noisier, neighbouring lines shift by ±1 sample (≈ 65 ns ≈ 0.8 px at 640 px), which
  looks exactly like zigzag rows. Test: std-dev of `g_h[i] − (p0 + i·L)` per snapshot in MRC vs single antenna;
  fix: fit a line grid (least squares over the snapshot, or a 2nd-order H-PLL) and render from the fitted
  positions. (b) Inter-lane time skew growing along the snapshot (worse in the lower half = later samples): if the
  two lanes are offset by one 8-byte step somewhere (e.g. near the foreign producer's window), MRC sums
  discriminator outputs of different instants. Test: cross-correlation lag of the two lanes' discriminator outputs
  in 1k-sample blocks vs position in the snapshot.

## 8. Dead ends and gaps

- Blur Busters' algorithm article: HTTP 403 (used the author's text in RetroArch issue #6984 instead).
- RetroArch never merged beam racing; PR #16142 linked from the issue is BFI work.
- Pixelworks: no public Iris datasheet or latency spec; only GPL-2.0-only vendor kernel code (ideas only). The
  Fairphone FP4 GitLab mirror returned HTTP 429. DJI's Iris configs are not public.
- SeeYA datasheets for the 0.49"/0.6" 1080p parts are NDA; only SY072 (1920×1200) was found. Sony ECX335 public
  datasheet excerpt has no timing/frame-memory statements.
- `ggurov/dji-goggles3-display-unit` has no display-pipeline docs (live-view capture only).
- `grom-labs/natartos` main README does not describe the display path; the useful code is only on the PR #5
  commit f51ba1d (mods/eyepiece/bridge).
- RGBtoHDMI's multi-buffer `FLIP_BUFFER` path is *not* its low-lag path (adds 1–3 frames); low lag = 1 buffer +
  genlock.
- Linux DRM/KMS front-buffer and VRR techniques do not apply directly: the goggles have no DRM; the DJI HAL
  Qsync is the equivalent.

## 9. Sources (all read 2026-12-08)

- RGBtoHDMI: https://github.com/hoglet67/RGBtoHDMI ; wiki https://github.com/hoglet67/RGBtoHDMI/wiki/Lag-Measurement ,
  https://github.com/hoglet67/RGBtoHDMI/wiki/Reference-Guide ; code `src/rgb_to_hdmi.c`, `src/defs.h`, `src/rgb_to_fb.S`.
- OSSC: https://github.com/marqs85/ossc , `rtl/scanconverter.v` (v1-series); wiki https://junkerhq.net/xrgb/index.php?title=OSSC .
- MiSTer: https://github.com/MiSTer-devel/Main_MiSTer (`MiSTer.ini`, `video.cpp`),
  https://github.com/MiSTer-devel/Template_MiSTer/blob/master/sys/ascal.vhd ,
  https://github-wiki-see.page/m/MiSTer-devel/Wiki_MiSTer/wiki/Lag-Explained .
- GBS-Control: https://github.com/ramapcsx2/gbs-control , `framesync.h`.
- Beam racing: https://github.com/libretro/RetroArch/issues/6984 , https://github.com/libretro/RetroArch/pull/16142 ,
  https://danluu.com/latency-mitigation/ .
- Android/VR: https://developer.android.com/reference/androidx/graphics/lowlatency/GLFrontBufferedRenderer ,
  https://registry.khronos.org/EGL/extensions/ANDROID/EGL_ANDROID_front_buffer_auto_refresh.txt ,
  https://developers.meta.com/vr/blog/understanding-gameplay-latency-for-oculus-quest-oculus-go-and-gear-vr/ .
- DRM: https://docs.kernel.org/gpu/intel-display/async-flip.html ,
  https://lore.kernel.org/dri-devel/202310172311.kgvIGcqy-lkp@intel.com/t/ ,
  https://docs.kernel.org/gpu/drm-kms.html .
- Pixelworks Iris 5 (GPL-2.0-only): https://github.com/OnePlusOSS/android_kernel_oneplus_sm8250/tree/oneplus/SM8250_R_11.0/techpack/display/msm/dsi/iris
  (`dsi_iris5_def.h`, `dsi_iris5_mode_switch.c`).
- SeeYA SY072WCM06 spec: https://cdn.shopify.com/s/files/1/0264/7629/files/SEEYA_SY072WCM06_Preliminary_Specification_V0.2_20221018.pdf .
- natartos (AGPL-3.0): https://github.com/grom-labs/natartos ;
  https://github.com/grom-labs/natartos/tree/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece (`README.md`,
  `bridge/dispout.c`, `bridge/hwdec.c`).
- suhocki: https://github.com/suhocki/dji-goggles3-pc-display , `THIRD_PARTY.md`.
- PixelPilot: https://github.com/OpenIPC/PixelPilot_rk .
- Ours: `docs/latency/notes-claude.md`, `demod/cvbs_snap/cvbs_snap.c`,
  `cvbs_snap.h`, `s2_sdr_daemon.c` (`write_file_atomic`, `render_canvas`).
