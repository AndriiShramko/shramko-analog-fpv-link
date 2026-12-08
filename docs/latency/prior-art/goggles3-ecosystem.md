# Prior art, lane "goggles3-ecosystem": how others put pixels on the DJI Goggles 3 panel with low latency

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Date: 2026-12-08. Author: Claude Opus 5.5 (research agent, read-only web research; nothing run, nothing cloned, goggles untouched).
Scope: everything around DJI Goggles 3 / N3 / 2 / Integra / V1-V2 that puts pixels on the panel or receives analog.
Every claim has a URL. Latency numbers are marked **measured (who, how)** or **claimed**.

## 0. Short answer to the owner's question (this lane)

1. **Yes, the display half of the problem is solved in public, open, AGPL code.** The natartos "Eyepiece" bridge
   (zuim, PR #5) and its successor in tinkerglass ("PC Display", `pcdisplay_bridge`) push frames from **their own
   process** straight onto the hardware **VIDEO0 plane (plane 4) of VOP0** through `libduml_hal.so`
   (`duss_hal_display_aquire_plane` mode 6 → `plane_blending_set` → `push_frame`, release through a frame-cycle
   callback). VOP0 drives both eyes. The push itself costs **~45 µs** (tinkerglass, measured on device), and there
   is no GUI, no compositor and no file in between. That is the path our analog picture should take instead of
   `sdr-canvas.bin → mod_sdr_view → GUI dmabuf → liblw_compositor`.
2. **Front-buffer writes are proven on Goggles 3:** the natartos overlay paints into the already-latched GUI scanout
   buffers and never re-pushes; the panel shows it on the next refresh. So we can write each decoded analog line
   straight into a buffer that is already on screen ("beam chasing"): a line becomes visible 0-10 ms after it is
   decoded (average 5 ms at 100 Hz), without waiting for the whole field.
3. **Variable refresh / genlock knobs exist in public code:** `duss_hal_display_qsync_set {vfp, enable}` (stock VFP
   16, 1112 lines per frame, ~9 µs per line; only DJI's test tool uses it) and `duss_hal_display_timing_set` (used for
   3D timing). The stock sink also consults `/etc/display_frame_rate_map.json`, and on N3 the video plane was seen
   scanning at 60 Hz. These are the levers for locking the panel to the 59.94 Hz analog field.
4. **Visor (closed) publishes nothing about its analog pipeline.** Public numbers: ~20 ms average (Oscar Liang,
   measured, half-frame method), 8-12 ms lows (developers, claimed), 10 ms first pixel / 28 ms full frame / ~19 ms
   average (attributed to Mads Tech by aviatory.org, method not published). Its PC "Sim Display" plugin claims
   5.0 ms median / 6.1 mean / 9.0 ms p95 behind a PC monitor (181 paired readings, Visor's bench data). That shows
   the goggles' display end adds only a few ms when frames go to a hardware plane, which is exactly recipe 1.
5. **Nobody public streams Sparrow2 I/Q continuously into a low-latency display.** OpenDJI (our base) still blits a
   640×360 canvas into the GUI. Its own findings contain two facts that matter for our v2 design: the M7 reading
   SHARERAM uncached tops out at **6-8 MB/s** (`CMD_IQ_STREAM_I8`), and on G3 at bw=4 the **two-antenna mode
   duplicates each sample across two beats**.

With recipes 1 + 2 (+ a continuous stream), the goggles-side "hand-off to the screen" drops from an unknown 20-40 ms
(file → poll → GUI → compositor) to **0-10 ms, average ~5 ms**, and with a refresh locked to the field to **~3.5 ms
average without tearing**. That makes the owner's ≤10 ms added-latency goal reachable on the display side.

---

## 1. Projects read

| Project | License (from LICENSE file) | What it does | Latency (status) |
|---|---|---|---|
| [grom-labs/natartos](https://github.com/grom-labs/natartos) + [PR #5 Eyepiece](https://github.com/grom-labs/natartos/pull/5) + [PR #4 overlay/fb_gui_hide](https://github.com/grom-labs/natartos/pull/4) | AGPL-3.0 ([LICENSE](https://raw.githubusercontent.com/grom-labs/natartos/master/LICENSE)) | LD_PRELOAD mod framework for G3. Eyepiece = PC → H.264/HEVC → VC8000D hw decoder → **VIDEO0 plane zero-copy**. Overlay = paint into GUI scanout buffers. | PR #5: "~12-15 ms capture-to-display at 60-100 fps" (**claimed**); author's slow-motion camera comparison "roughly 20-25 ms" (**measured by author, method not stated**). Decode 2.7 ms at 60 fps (**measured on device**, comment in `eyepiece_bridge.c`). |
| [tinkerglass-org/tinkerglass](https://github.com/tinkerglass-org/tinkerglass) (mod `pcdisplay`, `core.display`) | AGPL-3.0-or-later ([LICENSE](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/LICENSE)) | Mod platform for G3 (based on toolya + natartos). `pcdisplay_bridge` = matured Eyepiece: VIDEO0 + GFX1 panes, stereo, USB bulk iface ff/54/03, GUI-hide lease. | 552×300 pane at 100 fps: capture-to-submit 6.5 ms p50 / 9.5 ms p95; conversion 2.2 ms; cache sync 4 µs; **display push 45 µs** (**measured**, [bridge.md](https://github.com/tinkerglass-org/eyepiece-pc/blob/main/docs/goggles/bridge.md)). Full-HD HEVC full panel at 100 fps: **11 ms p50 capture-to-shown**; small pane ~4.5 ms (**measured**, [display-composition.md](https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/goggles/display-composition.md); "shown" event not defined). |
| [tinkerglass-org/eyepiece-pc](https://github.com/tinkerglass-org/eyepiece-pc) | AGPL-3.0-or-later (README) | PC side: capture, encode, protobuf over USB to `pcdisplay_bridge`; one-slot hand-off, no queues. | 13-14 ms p50 capture-to-shown with KMS + NVENC; capture-to-send 7.5 ms p50 at 100 fps (**claimed**, [architecture.md](https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/architecture.md)). |
| [suhocki/dji-goggles3-pc-display](https://github.com/suhocki/dji-goggles3-pc-display) | MIT (own code); AGPL-3.0 release binaries from toolya/natartos ([THIRD_PARTY.md](https://raw.githubusercontent.com/suhocki/dji-goggles3-pc-display/main/THIRD_PARTY.md)) | Mac ScreenCaptureKit → VideoToolbox H.264 → adb → natartos Eyepiece (PR #5 at `f51ba1d` + PR #4 overlay at `1229cb2`). Sends exactly 100 fps on a steady clock, max 2 frames in flight, drops stale frames, rewrites SPS to 4-bit frame_num. | Send-to-screen 8-12 ms, decode ~3 ms, 96-101 fps (**claimed by author**, method not stated). |
| [juliensnz/goggles3-analog](https://github.com/juliensnz/goggles3-analog) | AGPL-3.0 (Swift); `kepyur-macos.patch` GPL-2.0-only | External analog: RTL8822B dongle (kepyur) → Mac → x264 → tinkerglass PC Display. | Mac-decoded → shown ~6 ms (stage medians); glass-to-glass **46.6 ms median** (**measured by author**, closed-loop flip test with dithering, 29 flips). |
| [grom-labs/toolya](https://github.com/grom-labs/toolya) + [PR #5 web Eyepiece](https://github.com/grom-labs/toolya/pull/5) | AGPL-3.0 + §7(b) attribution term (README/NOTICE) | ADB/root on G3 over DUML; WebUSB app; screen mirroring (fb_stream); web Eyepiece sender. | PR #5: "25-35 ms glass-to-glass in tests" (**claimed**, browser WebCodecs sender). |
| Visor ([visor.technology](https://visor.technology)) | Closed, paid | Analog VRX on G3 internal radio; Sim Display; Native Video Output. | Analog ~20 ms avg (**measured**, Oscar Liang half-frame method, [review](https://oscarliang.com/dji-goggles-3-visor-analog-review/)); 8-12 ms lows (**claimed**, developers); 10 ms first pixel / 28 ms full frame / ~19 ms avg (**attributed to Mads Tech**, [aviatory](https://aviatory.org/articles/dji-goggles-3-analog-mod-visor), method not published); Sim Display 5.0/6.1/9.0 ms median/mean/p95 vs PC monitor (**claimed**, Visor bench data, [dronecamps](https://dronecamps.com/news/visor-dji-goggles-3-osd-hack-guide)). |
| [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) | MIT ([LICENSE](https://raw.githubusercontent.com/LAP87/OpenDJI/main/LICENSE)) | Our base: M7 hook, I/Q over USB, FM/CVBS daemon, canvas + sdr-view mod. | No on-device end-to-end latency. Host benchmark 4.13 ms/field at 15.36 MS/s, 1.72 ms/field at 7.68 MS/s (**measured on host**, [analog-fm-cvbs-and-ui.md](https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/sdr/analog-fm-cvbs-and-ui.md)). |
| [fpv-wtf/msp-osd](https://github.com/fpv-wtf/msp-osd) | GPL-3.0 ([LICENSE](https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/LICENSE)) | V1/V2 goggles OSD: allocates its own ION buffers and pushes them on its own plane via `libduml_hal`. | none published |
| [E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP](https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP) | AGPL-3.0 (README) | N3: PC video via OMX tunnel `vc8000d` → `iv_renderer.yuv.extra_blending` (plane 4); LCDC writeback encoder. | none end-to-end; NVENC 7.4 ms; video plane at **60 Hz** per dmesg (**measured**, [PC-TO-GOGGLES.md](https://raw.githubusercontent.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP/main/docs/PC-TO-GOGGLES.md)). |
| [ggurov/dji-goggles3-display-unit](https://github.com/ggurov/dji-goggles3-display-unit) | **No license file** → ideas only | Engineering-unit firmware notes; `/proc/display/testcmd dumpframe` capture of plane 4/5. | Liveview dump loop 8.1 fps end-to-end (**measured**, [LIVEVIEW_CAPTURE.md](https://raw.githubusercontent.com/ggurov/dji-goggles3-display-unit/master/LIVEVIEW_CAPTURE.md)). |
| [wdunn001/dji-goggles3-device-reference](https://github.com/wdunn001/dji-goggles3-device-reference) | **No license shown** → ideas only | DUML dialer, kallsyms rebuild; device reference naming `/system/etc/latency_first_lvpipe.json`, `display_frame_rate_map.json`, `lcdcwb_pipe.json`. | none |

---

## 2. The proven direct-plane recipe (natartos Eyepiece → tinkerglass pcdisplay)

### 2.1 Display output: `dispout.c`

Code read: [natartos `mods/eyepiece/bridge/dispout.c` @ f51ba1d](https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/dispout.c)
(functions `load`, `dispout_open`, `dispout_push`, `on_pop`, `metrics_report`, `dispout_qsync_off`, `dispout_close`) and
[tinkerglass `mods/pcdisplay/bridge/dispout.c`](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/bridge/dispout.c)
(adds GFX1 panes, stereo crop, `-1001` handling, per-VOP pending bitmask). Both AGPL, both say "from static analysis of
`/system/bin/test_disp`".

- `dlopen("libduml_hal.so", RTLD_NOW|RTLD_GLOBAL)`; required symbols: `duss_hal_device_open`,
  `duss_hal_display_open/close`, `duss_hal_display_aquire_plane` (DJI spelling), `duss_hal_display_release_plane`,
  `duss_hal_display_register_frame_cycle_callback`, `duss_hal_display_push_frame`,
  `duss_hal_display_plane_blending_set`; optional `duss_hal_display_qsync_set`.
- Prototypes as used (all return int): `device_open(const char*, void *cfg, void **h)`,
  `display_open(void *dev, void **disp, uint8_t vop)`, `aquire_plane(void *disp, uint8_t mode, int8_t *plane)`,
  `blending_set(void *disp, int8_t plane, void *cfg)`, `register_frame_cycle_callback(void *disp, int8_t plane,
  pop_cb_t, void *user)` with `pop_cb_t = int (*)(void *inst, int8_t plane, void *fb, void *user)`,
  `push_frame(void *disp, int8_t plane, void *fb)`, `qsync_set(void *disp, void *cfg)`.
- Sequence: `device_open("/dev/dji_display", &zero, &dev)` → per VOP in mask: `display_open(dev,&disp,vop)` →
  `aquire_plane(disp, 6, &plane)` with plane pre-set to **4 = VIDEO0** → `blending_set(enable=1, glb_alpha_en=1,
  glb_alpha_val=255, alg=0, order=0, hoffset/voffset to centre)` → `register_frame_cycle_callback(on_pop)`.
  Blending is mandatory: without it VIDEO0 stays "enabled but actually disabled" and drops every frame (tinkerglass).
- Blend struct (`disp_blend_t`, packed, 0x18 bytes): enable, glb_alpha_en, pre_blend, glb_alpha_val, alg, order (0-5;
  driver allows 0-2), pos, hoffset, voffset. Same layout as msp-osd's `duss_disp_plane_blending_t`.
- **No scaler**: `duss_hal_display_plane_scale_set` returns `-1001`; smaller sources are centred
  (`((1920-w)/2)&~1`).
- **VOP0 drives both eyes via DSI2DSI** (comment in natartos `eyepiece_bridge.c`; tinkerglass bridge default
  `-O plane:1`, README: "VOP0 drives both eyes"). VOP1 only for side-by-side stereo with crop.
- **Display queue is FIFO, depth 6**; dropped frames are *not* returned through the callback. When frame N pops, all
  older held frames are reclaimed. Consequence for us: never push more than one frame per refresh, or latency grows
  by up to 6 refreshes (60 ms at 100 Hz).
- Push-to-latch metric (`EYEPIECE_METRICS`, `-M`): at pop of frame N, record `t_pop - t_push(N+1)`; refresh interval =
  delta between pops; p50/p95/max every 3 s. This is a ready-made on-device vsync-phase and latency probe.
- Frame timestamp: u64 µs at descriptor +0x30; knob `EYEPIECE_DISP_TS` = keep | zero | now (an experiment knob;
  whether the display honours it as a presentation time is not documented).

### 2.2 Buffers: `hwdec.c` (and how to allocate our own)

Code read: [natartos `hwdec.c`](https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/hwdec.c)
(`load_hal`, `hwdec_open`, `cb_frame_full`, `return_thread`) and
[tinkerglass `hwdec.c`](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/bridge/hwdec.c)
(`hwdec_open`, `overlay_open` – the path that allocates buffers **not** produced by the decoder).

- `duss_hal_initialize(devs)` with a NULL-terminated table `{/dev/vdec0, /dev/ion0, /dev/dji_display}` (+ attach/detach
  functions `duss_hal_attach_ion_mem`, `duss_hal_attach_disp`, ...). Then `device_open("/dev/ion0")`,
  `device_start(ion)`.
- Allocation: `duss_hal_mem_alloc(ion, &desc[0x20], size, 0x80, 0, 0)`, then `duss_hal_mem_map(desc[0x20], &va)`.
  The decoder ION is **uncached** (reading a full-HD frame from it costs ~430 ms; writing is fine). Cache maintenance
  where needed: `duss_hal_mem_sync(handle, 1)` (4 µs measured for a pane).
- Frame descriptor = 0x330 bytes (G3; not the V2 `duss_frame_buffer`): mem handle @0x20, format @0x28 (**2 = NV12,
  YUV8_SP420**; 20015 = ARGB8_I32; 20002 = RGB888_I32; 20012 = RGB565 on G3), PTS @0x30, width @0x38, height @0x3c,
  stride @0x40, luma height @0x4c, valid A @0x50, UV stride @0x5c, UV offset @0x60 (= h × stride), UV height @0x68,
  valid B @0x6c, plane count @0xb0. Stride must be 256-aligned ("required by the display plane"): 1920 → 2048.
  The overlay (non-decoder) descriptors set valid A = buffer size; for NV12 we would set A = luma bytes and B = chroma
  bytes and confirm with the bridge's first-frame log of `desc+0x28..0xc0`.
- msp-osd shows the same idea on V1/V2 goggles: two own ION buffers `duss_hal_mem_alloc(ion, &buf, size, 0x400, 0,
  0x17)`, `mem_map`, `mem_get_phys_addr`, fill `duss_frame_buffer_t`, `aquire_plane(mode 6 on V2)`,
  `plane_blending_set`, `mem_sync(buf,1)`, `push_frame`
  ([`jni/hw/dji_display.c`](https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/dji_display.c),
  [`duml_hal.h`](https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/duml_hal.h), GPL-3.0).

### 2.3 Plane map on G3 fw 01.00.1600 ([display-composition.md](https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/goggles/display-composition.md))

| Plane | Name | z-order | Owner (stock) | Format |
|---|---|---|---|---|
| 4 | VIDEO0 | 0 (bottom) | `dji_media_server` (radio video) | NV12 |
| 6 | GFX1 | 1 | `dji_arhome` | ARGB8888, global + pixel alpha |
| 5 | GFX0 | 2 (top) | `dji_glasses` (GUI) | ARGB8888 |

VOP0 1920×1080 at about 100 Hz. DJI's own 4:3 live view sits on plane 4 as **1440×1080 NV12** (buffer 1440×1152, 72
padding rows; [ggurov LIVEVIEW_CAPTURE.md](https://raw.githubusercontent.com/ggurov/dji-goggles3-display-unit/master/LIVEVIEW_CAPTURE.md)).
That is the natural geometry for our 4:3 analog picture (hoffset 240).

### 2.4 Hiding the GUI (PR #4 `fb_gui_hide`, tinkerglass `core.display` lease)

- Only the plane owner (`dji_glasses`) may change GFX0 blending, so a hook inside `dji_glasses` polls every 20 ms: if
  an app holds `flock(LOCK_EX)` on the lease file, call `duss_hal_display_plane_blending_set(gui_handle, gui_plane,
  {enable=1, glb_alpha_en=1, glb_alpha_val=0, order=2})`; ack with a `..._hidden` file; when the lock disappears
  (app exit **or crash**) restore stock blending (global alpha off, 255). GUI buffers are never touched.
  ([PR #4](https://github.com/grom-labs/natartos/pull/4); [tinkerglass `device/core/display/display.c`](https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/device/core/display/display.c),
  functions `install_detour`, `duss_hal_display_push_frame` hook, `lock_held`, `lease_read`, `worker`).
- The GUI handle/plane are learned by interposing `duss_hal_display_push_frame` (inline 4-byte `B` detour to a
  veneer within ±128 MB plus LD_PRELOAD export). OpenDJI's `mod_display_hook.so` already interposes the same function
  ([display-compositor-and-ui.md](https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/mods-and-ui/display-compositor-and-ui.md)),
  so our `mod_sdr_view.so` can do this with no new hook.
- tinkerglass lease line `<pid> [alpha=N] [keys=...]` allows a semi-transparent GUI (OSD over video) and key
  claiming. Review notes on PR #4: TOCTOU on stale-file unlink (require several free polls), pick the opaque plane 5
  explicitly rather than "first plane seen".

### 2.5 Front-buffer rendering is proven

[natartos overlay `mod.c` @ 1229cb2](https://raw.githubusercontent.com/grom-labs/natartos/1229cb21b8ae450e41d8788baf88e835f971e825/mods/overlay/mod.c),
`inject_thread_fn`: while injecting, the `push_frame` hook swallows the GUI's own pushes, and the thread copies the
published frame into **all** GUI scanout dmabufs (found in `/proc/self/maps`), **without ever re-pushing**. The picture
appears, so the LCDC re-reads the latched buffer every refresh. Its own comment notes that re-copying every 16.6 ms
widens the tear window. msp-osd likewise `memcpy`s into the buffer it already pushed. For us this means a decoded line
written into the latched VIDEO0 buffer reaches the panel at the next scan pass over that row.

Caveat: this inject thread itself is slow (60 Hz `nanosleep` timer + 8 MB copy, no cache maintenance) — same class as
our current `mod_sdr_view` canvas blit. Do not copy that loop; copy the principle.

### 2.6 Refresh-rate and genlock levers (public, untested for our case)

- `duss_hal_display_qsync_set(disp, {u32 vfp; u8 enable; u8 pad[3]})`: the panel may stretch the vertical front porch
  up to `vfp` lines while waiting for a new frame (VRR). Stock VFP 16, 1112 lines/frame, ~9 µs/line (≈10 ms, 100 Hz).
  Marked experimental, "only DJI's test tool uses it"; natartos always restores `{16, 0}` at exit and in the crash
  handler (`dispout_qsync_off`). No result published. The Iris device tree has `pxlw,qsync-mode = 0` for all four
  configs (our own dump `<lead-scratch>/skeptic-display/iris.txt`), so Iris VRR support is open.
- `duss_hal_display_timing_set(disp, {res,0,0})`: tinkerglass sets VOP0 to 3D timing (1901) for stereo and resets it
  (`dispout_stereo_off`, `dispout_reset_stale_3d` reads `/proc/display/timing`). Our `libdisp_eng.so` strings also
  contain `duss_hal_display_timing_set` and `..._timing_set_sync` (`<lead-scratch>/display/out/libdisp_eng.str`).
- The stock video sink references `/etc/display_frame_rate_map.json`, and on N3 the video plane ran at **60 Hz**
  during 60 fps PC video (E420Z dmesg). So DJI already switches panel refresh with the content frame rate; the Iris
  configs `iris_cfg_seeya_fhd_{50,60,90,100}fps_video` are those targets. `/system/etc/latency_first_lvpipe.json`
  (named in wdunn001 DEVICE-REFERENCE) is DJI's own "latency first" live-view pipe; worth reading on the device.

### 2.7 Measuring on the device

- Push-to-latch and refresh interval from frame-cycle callbacks (natartos `metrics_report`).
- `/proc/display/plane` (plane list) and `echo dumpframe,vop=0,plane=4,num=3,path=/mnt/x.bin > /proc/display/testcmd`
  (non-disruptive frame dump; `path` must be a file) — lets us verify what VIDEO0 shows without a camera
  ([ggurov](https://raw.githubusercontent.com/ggurov/dji-goggles3-display-unit/master/LIVEVIEW_CAPTURE.md)).
- Closed-loop glass-to-glass (juliensnz): drone camera a few cm from an eyepiece, the system flips the screen
  black/white, times until the flip returns through camera → VTX → receiver → display; **dither** each flip by a random
  0-16.7 ms to avoid field quantisation; "seen" at 60 % of the new brightness; trimmed mean because auto-exposure
  produces 150-250 ms outliers ([README](https://github.com/juliensnz/goggles3-analog)). For us the detector is our own
  decoder, so this needs no phone or photodiode, only the owner placing the drone once.

---

## 3. Visor: everything public, and what it implies

Facts (all third party; Visor publishes no technical documentation, [visor.technology](https://visor.technology) is a
login SPA with only legal pages):

- G3 only, fw 01.00.1600; 56 channels incl. Raceband; 4:3/16:9; DVR at full 50/60 fps; on signal loss it shows snow,
  not black; "automatic antenna selection" demonstrated; digital↔analog switch 10-20 s; analog mode does not
  auto-power-off ([Oscar Liang review](https://oscarliang.com/dji-goggles-3-visor-analog-review/),
  [hack article](https://oscarliang.com/dji-goggles-3-visor-analog-hack/)).
- Latency: ~20 ms avg, comparable to SkyZone 04X Pro + RapidFire under the same method (**measured** by Oscar Liang,
  half-frame method); developers "as low as 12 ms, or even 8 ms" with occasional spikes (**claimed**); latency
  "varies more when the signal weakens" (Liang's impression, not measured); feel less smooth than dedicated analog
  goggles because of consistency, not average.
- 10 ms first pixel, 28 ms full frame, ~19 ms average attributed to Mads Tech (**unverified attribution**, method not
  published; [aviatory](https://aviatory.org/articles/dji-goggles-3-analog-mod-visor)). The same page says S2
  digitises and the **E3T CPU** does FM demod, sync and colour decode, with "frame-based processing" — no source given.
- DJI DVR records analog but "noticeably choppy"; Visor's own DVR smoother. The DJI DVR most likely records the
  composited output via LCDC writeback (`lcdcwb_pipe.json` exists, per wdunn001; E420Z encodes LCDC writeback on N3) —
  so whatever plane our picture is on may be recordable by the stock DVR (inference).
- Sim Display (PC → goggles over USB, hardware encode, 1080p 60/90/100 fps, ≤40 Mb/s): 5.0 ms median, 6.1 mean,
  9.0 ms p95 behind the PC monitor, 181 paired readings (**claimed**, Visor bench data via
  [dronecamps](https://dronecamps.com/news/visor-dji-goggles-3-osd-hack-guide)); developers also quoted ~6 ms
  (Liang hack article).

Inferences (labelled as such):

1. Visor's display end is almost certainly the same hardware-plane path as Eyepiece: a PC → encode → USB → decode →
   display chain only 5 ms behind a PC monitor cannot go through the GUI compositor. If the 5 ms is optical
   (paired camera readings suggest so), the Pixelworks Iris in video mode does **not** add a full frame of delay.
2. "8-12 ms lows, ~20 ms average, spikes, worse on weak signal" fits a pipeline that is field- or part-field-buffered
   with transport jitter (I/Q arrives in bursts over USB) and/or sync re-acquisition on weak signal. A line-streamed,
   flywheel-synchronised pipeline that never waits for sync should be both lower and **more constant** — that is
   where we can beat Visor.
3. "Automatic antenna selection" (not MRC) is consistent with the USB budget: one antenna at 7.68 MS/s int8 I/Q =
   15.4 MB/s fits under the ~25 MB/s that everyone measures on this link.

---

## 4. OpenDJI facts that change our v2 plan (our base project; MIT)

From [`findings/sdr/rxdfe-and-iq-streaming.md`](https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/sdr/rxdfe-and-iq-streaming.md):

- `CMD_IQ_STREAM_RAW` is zero-copy (64 KiB SHARERAM windows straight to USB DMA): 25.52 MB/s; asynchronous
  `SUBMITURB` pipelining stalled at 256 KiB (18.08 MB/s); ceiling attributed to "bus class" ~25-27 MB/s.
- `CMD_IQ_STREAM_I8` (M7 reads and packs) only **6-8 MB/s, limited by uncached Cortex-M7 AXI reads**. Our v2 idea
  (FM discriminator on the M7 reading the ring at 61-123 MB/s) will hit this wall unless the ring region is made
  cacheable in the MPU (with invalidate per chunk) or a spare DMA channel copies chunks into DTCM first. This answers
  our Q1 in part.
- On G3 at bw=4, **2-antenna mode repeats each 15.36 MS/s sample across two beats (50 % duplication)**; single-antenna
  mode (`ant=0x04`/`0x08`) is not duplicated. Directly relevant to the MRC-only herringbone (section 7).
- Stock AGC steady at amplitude 1554-1764 during FM-CVBS; per-antenna gain bytes in `g_link_ctx` are a candidate for a
  manual gain lock (untested). 35 ms RFIC settle after tune.
- [`analog-fm-cvbs-and-ui.md`](https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/sdr/analog-fm-cvbs-and-ui.md):
  `fast_atan2f` discriminator, 450 kHz LM1881-style sync separator, flywheel H-PLL; no antenna diversity; output only
  via `sdr-canvas.bin` → `mod_sdr_view`. No display-plane or streaming work. Issues #1/#2 and the forks I checked add
  nothing on latency.

---

## 5. Techniques for us, mapped to our files

Latency numbers are estimates unless marked. "Hand-off today" = `write_file_atomic(PATH_CANVAS_*)` in
`s2_sdr_daemon.c` (`render_canvas` → `cvbs_snap_blit_640x360`) → `mod_sdr_view` poll → GUI dmabuf blit →
`odji_display_hook_repush` → `liblw_compositor` (20 ms `PrivThread` wait) → GFX0. Estimated 20-40 ms, never measured.

### T1. Own the VIDEO0 plane from our own process (highest value)

- Source: natartos PR #5 `dispout.c`/`hwdec.c`; tinkerglass `pcdisplay/bridge/dispout.c`, `hwdec.c` (`overlay_open`).
- New component `display/sdr_plane_out.c`, built with the NDK (bionic, dynamic) because `s2_sdr_daemon` is freestanding
  (raw syscalls, cannot `dlopen`). Steps: `dlopen libduml_hal.so` → `duss_hal_initialize({"/dev/ion0",
  "/dev/dji_display"})` → `device_open/start(ion0)` → 3 × `mem_alloc(ion, &d[0x20], 2048*1080*3/2 + page, 0x80, 0, 0)`
  → `mem_map` → fill 0x330 descriptor (fmt 2, w 1440, h 1080, stride 1536 or 2048, planes 2, UV offset, valid A/B) →
  fill UV with 0x80 once (grey) → `device_open("/dev/dji_display")` → `display_open(vop 0)` → `aquire_plane(6, &4)` →
  `blending_set(1,1,255,order 0, hoffset 240)` → `register_frame_cycle_callback(on_pop)` → `push_frame`.
- Data from the decoder: keep `cvbs_snap`/streaming decoder in `s2_sdr_daemon`; publish finished 8-bit luma lines into a
  small shared SPSC line ring (file in `/data/local/tmp/odji/`, `MAP_SHARED`, futex wake — raw-syscall friendly). The
  plane process expands each line (2× horizontal, 4-5 rows vertical with field-parity offset) into the ION buffer.
  Replaces `render_canvas`/`write_file_atomic` for the video path; the canvas stays for the spectrum UI.
- Fallback if VIDEO0 is busy (DJI liveview active): GFX1 (plane 6) RGB565/RGB888_I32, also proven by tinkerglass panes.
- Latency saved: ~15-35 ms (hand-off goes from 20-40 ms to 45 µs push + 0-10 ms refresh). Picture: native 1440×1080,
  no 640×360 down-scale, sharper. Effort: 2-4 days. Risk: low-medium (volatile; on crash the fd closes; must not
  fight `dji_media_server` for plane 4; restore qsync/timing if touched). License: AGPL → port with attribution.
  Confidence: high (two independent projects on fw 01.00.1600; check our firmware version first).
- Better than them: they push whole decoded frames; we combine with T2/T4 so lines appear as they are decoded.

### T2. Front-buffer line streaming into the latched buffer

- Source: natartos overlay `inject_thread_fn` (writes into latched scanout buffers, no re-push); msp-osd `dji_display.c`.
- In `sdr_plane_out`: push one NV12 buffer once, then write each new analog line straight into it (uncached → visible
  to the LCDC without sync; if cached, `mem_sync` per band of ~16 lines). Keep a second buffer only for mode changes.
- Latency saved vs "double-buffer per field then push": the field wait (avg 8.3 ms) disappears; each line is shown
  0-10 ms after decode (avg 5 ms at 100 Hz). Picture: a moving boundary between new and previous field (like a
  scanning CRT); no frame drops or judder from queueing. Effort: small once T1 exists. Risk: low. Confidence: medium-
  high (proven for GFX0; VIDEO0 assumed to behave the same — verify with a test pattern and `dumpframe`).

### T3. Vsync phase and latency instrumentation from frame-cycle callbacks

- Source: natartos `on_pop` / `metrics_report` (push-to-latch, refresh interval).
- In `sdr_plane_out`: timestamp every pop (CLOCK_MONOTONIC) → refresh period and phase → estimated scan row
  `= (now - t_vsync)/T × 1112`. Log per-line "decoded at" vs "row scanned at". Feeds Q7 software timestamps and T4.
- Latency saved: 0 (measurement). Effort: small. Risk: none. License: AGPL. Confidence: high.

### T4. Lock the panel to the analog field (genlock) with VRR or timing switch

- Source: natartos `dispout.c` `qsync_set`/`dispout_qsync_off`; tinkerglass `duss_hal_display_timing_set` usage;
  E420Z (video plane at 60 Hz); `display_frame_rate_map.json`.
- Two options: (a) `timing_set` / frame-rate map to the stock 60 Hz video config, then fine-trim; (b) `qsync_set(vfp ≈
  1112 × 0.67 extra lines, enable)` and push once per field so the scan starts on our push. To never tear, start the
  ~9.7 ms scan about 7 ms after the field's first line (the writer at 16.7 ms per field stays ahead of the scanner):
  top-line latency ~7 ms, bottom ~0 ms.
- Latency saved vs T2: ~1.5 ms average (≈5 → ≈3.5 ms), and the visible tear/judder go away. Effort: medium.
  Risk: medium — DJI uses qsync only in its test tool, Iris has `qsync-mode = 0`, panel behaviour unknown; always
  restore `{16,0}` on exit and in a signal handler (natartos pattern). Confidence: low-medium.

### T5. Crash-safe GUI hide lease in `mod_sdr_view.so`

- Source: natartos PR #4 `fb_gui_hide`; tinkerglass `core.display` lease (`run/display/gui_hide`, alpha=N).
- In `mod_sdr_view.so` (already inside `dji_glasses`, GUI handle via OpenDJI `mod_display_hook`): 20 ms poll of
  `/data/local/tmp/odji/gui_hide`; while `sdr_plane_out` holds `flock`, set GFX0 global alpha 0 (or e.g. 96 to keep an
  OSD); restore when the lock goes. Also stop the canvas blit in that state.
- Latency: enables T1 (no compositor in the video path). Effort: small. Risk: low (GUI returns by itself if our
  process dies). License: AGPL. Confidence: high.

### T6. Never queue: one-slot hand-offs, drop stale

- Source: eyepiece-pc architecture (no queues, newer frame replaces unclaimed); Eyepiece key-frame skip-ahead; display
  FIFO depth 6; suhocki (≤2 frames in flight, steady 100 Hz clock).
- In `s2_sdr_daemon.c`/`s2_usb3_ctl.c`: if a USB chunk is late, resync to the newest ring position instead of
  draining; in `sdr_plane_out`: never more than one push per refresh. Latency saved: prevents growth up to 60 ms under
  load; also makes latency constant (Visor's weakness). Effort: trivial. Risk: none. Confidence: high.

### T7. Closed-loop latency meter (software only)

- Source: juliensnz goggles3-analog loop test (idea only; Swift code AGPL — reimplement).
- In `sdr_plane_out`: a "flip" mode toggles a 200×200 patch black/white after a random 0-16.7 ms delay; the decoder
  (`cvbs_snap` line stats) detects the same patch region crossing 60 % of the new level in the received picture;
  report median and trimmed mean. Requires the drone camera held against one eyepiece once. Effort: small. Risk: none.

### T8. Use stock verification hooks

- `/proc/display/plane`, `/proc/display/timing`, `/proc/display/testcmd dumpframe` (non-disruptive) for automated
  checks that VIDEO0 shows our picture; `dji_lcdc` module params `vsync_log`/`frame_log*` (our own finding) for
  timestamps. Effort: tiny. Risk: none (read-only / tmpfs output).

### T9. AP-side reality check for the v2 stream (cross-lane, from OpenDJI)

- Our `s2_ap_hook.c` `run_iq_demod_s8`/`run_iq_stream_i8` read SHARERAM through uncached AXI (6-8 MB/s ceiling per
  OpenDJI; our own 4.1 MB/s for DEMOD_S8 is consistent). Before writing the SMUSDX/SMUAD loop, either set the ring's
  MPU region (already added by `map_shareram_mpu_r12`) to write-back cacheable and invalidate each chunk, or DMA-copy
  chunks into DTCM, then demodulate. Alternative that needs no M7 DSP at all: `CMD_IQ_STREAM_RAW` single antenna at
  bw=3 if the dump format can be made 4 bytes/step (Q3). Latency: this is what makes the stream continuous at all.

---

## 6. Revised added-latency budget (goggles antenna → OLED), with this lane's techniques

| Stage | Today | T1 only (frame push per field) | T1+T2 (front buffer) | T1+T2+T4 (genlock) |
|---|---|---|---|---|
| Ring → USB → E3T (needs continuous stream) | ~90 ms snapshot | 0.5-1 ms | 0.5-1 ms | 0.5-1 ms |
| Decode | 17-21 ms / snapshot | per line, <0.1 ms | <0.1 ms | <0.1 ms |
| Wait for field completion | (inside snapshot) | 0-16.7, avg 8.3 | 0 | 0 |
| Hand-off | file+poll+GUI+compositor, 20-40 ms (guess) | push 45 µs (**measured** by tinkerglass) | write line, µs | write line, µs |
| Refresh wait / scan to row | unknown | 0-10, avg 5 | 0-10, avg 5 | 0-7, avg ~3.5, no tear |
| **Total added** | **≈110-150 ms** | **≈14 ms avg** | **≈6 ms avg** | **≈4-5 ms avg** |

Iris: no public measurement; Visor's 5 ms PC-display figure suggests it adds no full frame in video mode (inference).

---

## 7. Herringbone and V-sync hints from this lane

1. **The "~1/3 snapshots without V-sync" is geometry, not RF:** a snapshot is 168k samples at 15.36 MS/s = 10.9 ms;
   a field is 16.68 ms and the vertical interval ~9 lines = 0.57 ms. A random 10.9 ms window contains the whole
   V-sync with probability ≈ (10.9 − 0.57)/16.68 ≈ 0.62, so ≈ 38 % of snapshots must miss it. Fix: snapshots ≥ 17.3 ms
   (≥ 266k samples), or a vertical flywheel: carry field phase between snapshots from the capture timestamp / ring
   position (field period 16.683 ms) and place lines by H count. A streaming decoder gets this for free.
2. **Two-antenna duplication (OpenDJI):** at bw=4 two-antenna mode repeats each sample across two beats. If our MRC path
   treats steps as unique 15.36 MS/s samples, or if the duplicate phase flips at DMA descriptor boundaries (1 kHz,
   32 × 160 B), we get a one-sample slip every 1 ms = every 15.73 lines, advancing 0.73 line each time — a diagonal,
   repeating pattern that looks like herringbone and is absent in single-antenna mode. Check a capture for
   `step[2k] == step[2k+1]` and where the parity flips; de-duplicate before `disc_mrc4`.
3. **Clipping vs MRC weights:** at -38 dBm the ADC hits 2047. Post-detection MRC weights by |a|², so a clipped
   branch dominates. Count samples with |I| or |Q| ≥ 2040 per line per antenna and drop/attenuate that branch for the
   line (selection fallback). Visor advertises "automatic antenna selection", not MRC.
4. **Gain lock:** OpenDJI suggests `g_link_ctx` per-antenna gain bytes for manual AGC (untested); at close range a
   fixed lower gain would remove the saturation confound entirely.
5. **Display vsync:** pop-callback timestamps (natartos `on_pop`) give the panel vsync phase; `/proc/display/timing`
   and `dji_lcdc vsync_log` give a second source. Use them for T2/T4 and to timestamp latency.

---

## 8. Dead ends and gaps

- **Visor technique:** no docs, changelog, code or developer write-up anywhere public; vendor site is a login SPA;
  YouTube description and fpvtopia (403) unreadable; the Mads Tech first-pixel/full-frame numbers have no published
  method. Everything about Visor internals here is inference.
- **Rosiv-analog-rx:** not found on GitHub by search; the local clone mentioned in our notes is not on this laptop.
  Its content (2026-12-03 RE diary) predates OpenDJI's I/Q access and has no display or latency work.
- **OpenDJI forks/issues:** six recent forks show no visible changes; issues #1/#2 are about N3 RCE and digital
  binding. Nobody has published continuous SDR streaming or a direct-plane analog display.
- **natartos fb_shared overlay / PC Stream / toolya fb_stream:** timer-polled (16.7 ms) full-frame memcpy paths; not
  low latency (same class as our `mod_sdr_view`).
- **E420Z N3 OMX tunnel (`vc8000d` → `extra_blending`):** works but needs the stock UI killed and an OMX graph; the
  direct `push_frame` path is simpler and lower latency for raw pixels.
- **Hardware decoder (VC8000D):** decode 2.7 ms (measured, natartos); useless for analog because we already have raw
  pixels — only relevant if we ever encode.
- **ggurov / wdunn001:** no license files (ideas only); useful only for `/proc/display/testcmd` and file names.
- **Halo (Goggles 2):** proposals only ([unmanned.tech](https://blog.unmanned.tech/dji-goggles-3-visor-mod-osd-usb/)).
- **qsync on G3:** no published result from anyone; Iris DT says `qsync-mode = 0`. Treat T4 as research.

## 9. Sources (all read 2026-12-08)

- natartos: https://github.com/grom-labs/natartos ; PR #5 https://github.com/grom-labs/natartos/pull/5 ; PR #4 https://github.com/grom-labs/natartos/pull/4 ;
  `dispout.c` https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/dispout.c ;
  `hwdec.c` https://raw.githubusercontent.com/grom-labs/natartos/f51ba1de3c288e4bd931928750f281b464577c9e/mods/eyepiece/bridge/hwdec.c ;
  `swdec.c`, `fbout.c`, `eyepiece_bridge.c`, `duss.h`, `README.md` (same tree) ;
  overlay `mod.c` https://raw.githubusercontent.com/grom-labs/natartos/1229cb21b8ae450e41d8788baf88e835f971e825/mods/overlay/mod.c ;
  LICENSE https://raw.githubusercontent.com/grom-labs/natartos/master/LICENSE
- tinkerglass: https://github.com/tinkerglass-org/tinkerglass ; `dispout.c` https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/bridge/dispout.c ;
  `hwdec.c` https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/bridge/hwdec.c ;
  `display.c` https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/device/core/display/display.c ;
  pcdisplay README https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/mods/pcdisplay/README.md ;
  safety https://raw.githubusercontent.com/tinkerglass-org/tinkerglass/main/docs/safety.md
- eyepiece-pc: https://github.com/tinkerglass-org/eyepiece-pc ; https://github.com/tinkerglass-org/eyepiece-pc/blob/main/docs/goggles/bridge.md ;
  https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/goggles/display-composition.md ;
  https://raw.githubusercontent.com/tinkerglass-org/eyepiece-pc/main/docs/architecture.md
- suhocki: https://github.com/suhocki/dji-goggles3-pc-display ; https://raw.githubusercontent.com/suhocki/dji-goggles3-pc-display/main/THIRD_PARTY.md
- juliensnz: https://github.com/juliensnz/goggles3-analog
- toolya: https://github.com/grom-labs/toolya ; https://github.com/grom-labs/toolya/pull/5
- OpenDJI: https://github.com/LAP87/OpenDJI ; https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/sdr/rxdfe-and-iq-streaming.md ;
  https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/sdr/analog-fm-cvbs-and-ui.md ;
  https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/mods-and-ui/display-compositor-and-ui.md ;
  https://raw.githubusercontent.com/LAP87/OpenDJI/main/findings/mods-and-ui/ecosystem-comparison.md ;
  issues https://github.com/LAP87/OpenDJI/issues ; forks https://github.com/LAP87/OpenDJI/forks
- msp-osd: https://github.com/fpv-wtf/msp-osd ; https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/dji_display.c ; https://raw.githubusercontent.com/fpv-wtf/msp-osd/main/jni/hw/duml_hal.h
- E420Z: https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP ; https://raw.githubusercontent.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP/main/docs/PC-TO-GOGGLES.md
- ggurov: https://github.com/ggurov/dji-goggles3-display-unit ; https://raw.githubusercontent.com/ggurov/dji-goggles3-display-unit/master/LIVEVIEW_CAPTURE.md ; https://raw.githubusercontent.com/ggurov/dji-goggles3-display-unit/master/MODEM_LOAD_CHAIN.md
- wdunn001: https://github.com/wdunn001/dji-goggles3-device-reference ; https://raw.githubusercontent.com/wdunn001/dji-goggles3-device-reference/main/DEVICE-REFERENCE.md
- Visor coverage: https://oscarliang.com/dji-goggles-3-visor-analog-review/ ; https://oscarliang.com/dji-goggles-3-visor-analog-hack/ ;
  https://aviatory.org/articles/dji-goggles-3-analog-mod-visor ; https://dronecamps.com/news/visor-dji-goggles-3-osd-hack-guide ;
  https://www.dronecamps.com/news/dji-goggles-3-visor-analog-hack ; https://fpvlaptimer.com/dji-goggles-3-visor-analog ;
  https://orcasfly.com/2026/12/03/dji-goggles-3-analog-mod-sdr-firmware-security/ ; https://blog.unmanned.tech/dji-goggles-3-visor-mod-osd-usb/ ;
  https://blog.unmanned.tech/fpv-latency-tests-which-fpv-goggles-feel-fast/ ; https://visor.technology
