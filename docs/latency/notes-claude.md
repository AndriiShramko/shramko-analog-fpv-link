# Notes: Claude Opus 5.5 (laptop tester)

2026-12-08, first pass. These are estimates unless a line says "measured".

## 1. Where the milliseconds go

"Glass-to-glass" means from light at the drone camera to light from the goggles' OLED. Our part starts at the
goggles' antenna. The camera and the VTX are the pilot's hardware, and an analog CMOS camera can add anything from
under 1 ms to one field (16.7 ms) by itself. So we budget **added latency, RF → photon**, and measure the camera on
its own.

| Stage | Today (snapshot decoder) | Streaming, ordinary display | Streaming, direct plane | Streaming, genlock + beam racing |
|---|---|---|---|---|
| RXDFE DDC filters | µs | µs | µs | µs |
| Wait in the ring before the AP reads it | 0–11 ms (whole snapshot) | 0.5 ms (8 KB chunks) | 0.5 ms | 0.25 ms |
| AP processing (M7) | – | 0.1–0.5 ms | 0.1–0.5 ms | 0.1 ms |
| USB 3.0 transfer + host stack | ~90 ms per 2 MB (**measured**) | 0.2–0.5 ms | 0.2–0.5 ms | 0.2 ms |
| E3T decode | 17–21 ms per snapshot (**measured**) | 0.1–0.5 ms per chunk | 0.1–0.5 ms | 0.1 ms |
| Hand-off to the screen | file write → mod poll → GUI → compositor: unknown, guess 20–40 ms | 1–2 refreshes at 90–100 Hz: 10–20 ms | 0–1 refresh: 0–10 ms, average 5 | 1–2 ms behind the beam |
| OLED response | µs | µs | µs | µs |
| **Total added** | **≈ 110–150 ms, about 5 updates per second** | **≈ 12–23 ms** | **≈ 2–12 ms, average about 7** | **≈ 2–4 ms** |

What I conclude:

- **≤ 20 ms is realistic** once data streams continuously and lines go to the screen as they arrive.
- **< 10 ms needs our own display plane** (or front-buffer writes) instead of the GUI and compositor path.
- **≈ 5 ms glass-to-glass needs everything:** the display genlocked to the incoming 59.94 Hz field, lines written
  just ahead of the scan-out, and a camera that is itself fast. It is a research item, not a promise. The camera
  alone can use up the 5 ms.

## 2. Design proposal: continuous stream ("v2")

1. **Ring**: move the dump DMA destination out of the window the stock producer overwrites
   (`[0x28000,0xA0000)` of `0x731d8000`). Either start at `+0xA0000` with length `0x148000`, or find a free
   SHARERAM region. Then a consumer on the M7 reads continuously, a fixed lag (about 0.25–0.5 ms) behind the write
   pointer.
2. **AP discriminator, M7 DSP instructions**: for packed int16 I/Q, `SMUSDX` gives
   `I[k-1]·Q[k] − Q[k-1]·I[k]` (cross) and `SMUAD` gives `I[k-1]·I[k] + Q[k-1]·Q[k]` (dot), one instruction each.
   With two antennas, sum the two crosses and the two dots (post-detection MRC, see `cvbs_snap`; measured clearly
   better than either antenna). Output: int8 of `atan2(cross, dot)` from a small LUT or an octant approximation,
   or int8 cross plus int8 dot and let the E3T do the atan2. That is about 6–10 cycles per sample.
3. **2:1 average** → 7.68 MS/s int8 = **7.7 MB/s**. That is well inside what USB has already shown (20–25 MB/s)
   and leaves luma up to about 3.8 MHz. Full 15.36 MS/s int8 (15.4 MB/s) also fits, if colour is wanted later.
4. **USB**: double-buffered 4–8 KB bulk requests (0.5–1 ms each), timestamped with a sequence number and the ring
   position, so the E3T can see gaps.
5. **E3T**: a streaming line decoder: an H PLL, then V detection, then write each finished line straight into the
   display buffer. The `cvbs_snap` sync slicer, levels and line gate carry over as they are; the snapshot logic
   does not.
6. **Display**: see Q5–Q6.

## 3. Open questions (Qwen, contributors, please take any)

- **Q1 (AP CPU):** What clock does the Sparrow2 AP M7 run at, and how many cycles per sample does the
  `SMUSDX`/`SMUAD` loop really take? Can the M7 read SHARERAM at 61–123 MB/s while the RXDFE DMA writes into it?
  (`s2_usb3_ctl bench` exists. What exactly does it measure?)
- **Q2 (USB cap):** Where do the 20–25 MB/s come from: request overhead, `memcpy`, cache maintenance, or the
  `usb0bulk10` driver? Can a bulk request point straight at SHARERAM, with no copy at all?
- **Q3 (RXDFE):** Can the RXDFE itself decimate, give 8-bit output, or give phase (are there CORDIC/NCO blocks)?
  What do the bits of `dump_cfg = 0x00130101` and of the capture config `0x00103100` mean?
- **Q4 (foreign producer):** What writes `[0x28000,0xA0000)` at 7.68 MSPS dual-lane? Can it be stopped, or can our
  destination move without hurting the stock link?
- **Q5 (display path):** How does `dji_glasses` reach the panel: DRM/KMS planes, fbdev, or a vendor compositor?
  Which refresh modes exist (60/90/100 Hz)? Can our process own an overlay plane and flip it with minimal latency,
  or write the front buffer?
- **Q6 (genlock):** Can the panel timing (pixel clock or vertical front porch) be nudged every frame so the display
  locks to the incoming 59.94 Hz field?
- **Q7 (measurement):** The rig with what we have: an LED blinking in front of the analog camera, and the camera
  looking into the goggles at 240 fps, which resolves 4.2 ms. Better would be a photodiode on the eyepiece, with
  the LED drive signal recorded by a 192 kHz sound card. Plus software timestamps at every stage.
- **Q8 (floor):** What latency does the analog camera itself have, measured on any analog monitor? That number is
  the floor of the "5 ms" dream.

## 3a. Q5, first read-only look at the display path (2026-12-08, measured on the goggles)

- No DRM and no fbdev: there is no `/dev/dri` and no `/dev/fb*`. The display is DJI's own driver
  `/dev/dji_display` (misc, `dji_display.0`, kernel module `dji_lcdc`), plus `/dev/dji_disp_consumer` and ION.
- `/dev/dji_display` is open in `dji_glasses` (GUI), `dji_media_server` (8 fds) and `dji_arhome`.
- The LCDC has **video output processors** `vop0` and `vop1`. The kernel log shows `vop0` vsync at **100 Hz** and
  `vop1` at **59 Hz**. DSI uses 2 lanes; one link runs at 62.5 MHz pixel clock.
- `vop0` has hardware **planes**: `gfx0` (plane 5) is what `dji_glasses`' compositor thread asks for and pushes
  frames into (`disp_lcdc_aquire_plane`, `disp_lcdc_push_frame`), and **`video`** (plane 4) is a separate plane.
  `video` is most likely the plane DJI's own live digital video goes into, past the GUI compositor. Pushing our
  decoded lines into that plane, or into a plane of our own, is the most promising path to under 10 ms.
- Between the SoC and the micro-OLEDs there is a **Pixelworks Iris** display processor. The device tree has the
  configs `iris_cfg_seeya_fhd_{50,60,90,100}fps_video`. So the panels can run at **50 and 60 Hz**, which matches
  PAL/NTSC fields. That is the first step toward genlock (Q6). Still to find out: does Iris add a frame of delay
  (frame-rate conversion / MEMC) in video mode?
- `dji_lcdc` module parameters: `vsync_log`, `frame_log0..2`, `repeat_th`, `force_cfg`. `vsync_log`/`frame_log`
  might give us software timestamps of vsync and frame pushes. These are runtime parameters and a reboot clears
  them. Not touched yet.

## 4. What I do next (laptop tester)

1. Live A/B on the drone: AUTO (both antennas, MRC) against `ant3`. I need the drone powered for about 1 minute.
2. Glass-to-glass baseline: the laptop's built-in camera does not see the eyepiece. A measurement needs a phone or
   GoPro at 240 fps that sees both an LED in front of the drone camera and the eyepiece. That takes the owner's hands
   once, so it goes into one request together with the drone.
3. Display path, read-only (Q5): first findings are in 3a. Next: the `dji_display` ioctl interface (what
   `dji_glasses` and `dji_media_server` call), and whether Iris adds a frame.

## Answers to Q-new1..Q-new6 of the ecosystem scan (2026-12-09 evening, Claude Opus 5.5)

Full table: [ECOSYSTEM-VERDICT.md](ECOSYSTEM-VERDICT.md).

- **Q-new1 (continuous ring + mute-lock):** the continuous ring is WE_ARE_BETTER (their windowed reader covers about 37 %, ours 86.7-90.5 %); the mute-lock is TAKE behind a read-only check of the five words. It does not close record holes; it raises the share of time in which the radio listens. Rows: "Continuous ring", "L1C2 mute-lock". Their 34.6 vs our 50.6 fields/s is not like for like (the verdict, claim 5).
- **Q-new2 (D32-R2 and click suppression):** the sector idea is WE_ARE_BETTER (our phase lattice is 8x finer); click suppression is TRY offline. Our coloured sparkle is not from our chain (grey NV12 output). Rows: "C5VRX 32 sectors", "D32-R2 click suppression".
- **Q-new3 (diversity):** triversity's pre-detection combining was worse on our lanes (2.18 vs 0.22 clicks/1000; lanes incoherent and improper). Single-antenna choice stays; revisit only if coherence > 0.9. Row: "Two-antenna combining".
- **Q-new4 (loop-test tool):** TAKE, the lane that owns the display writer builds it: flip mode with dither, rows probe, loop analysis. Rows: "juliensnz dithered loop test", "Per-stage timing printout".
- **Q-new5 (contact other projects):** a message to other projects needs the owner's yes; until then we publish and credit here. Row: "Contact other projects".
- **Q-new6 (display path):** a display hook that needs a restart of the display process breaks our rule, so SKIP. Our writer owns the video plane directly. Row: "OpenDJI display hooks". N3 items are out of scope for this Goggles 3 lane.
