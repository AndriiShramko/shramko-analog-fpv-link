# Analog 5.8 GHz on DJI Goggles 3: latency synthesis

Date: 2026-12-08. This note combines five read-only investigation lanes: AP hook and USB, E3T Linux, display, radical alternatives, and measurement with the camera. An independent skeptic checked each lane, and their corrections are applied throughout. Nothing was run on the goggles for this note. Code is cited as `file:line`. DJI binaries are cited as `library:address` only, and they are never committed: pull them from your own goggles. The lane tools (floor_model.py, current_chain_mc.py, sline.c, m7_kernels.c, check.py, the FDT and ELF parsers) still sit in the lanes' scratch folders. They go into `docs/latency/tools/` together with this note.

Tags: **M** measured on our Goggles 3 · **C** computed from code or device-tree constants · **E** estimate or Monte-Carlo model · **P** public measurement. All times are in ms.

This note uses two metrics. They are never mixed:
- **G2G (glass-to-glass):** an LED step in front of the camera, to a 50 % light change at one fixed point of the eyepiece, over many randomly timed events. Always report min / mean / p95.
- **Pixel latency:** from the moment the camera outputs a line as CVBS to the moment light leaves that line on the panel. The receiver controls this, apart from the camera's own pixel pipeline. G2G = pixel latency + the camera's field-sampling wait, which is 0–16.7 ms with a mean of 8.3 ms for NTSC.

## 1. Latency budget per stage

| # | Stage | Today | Quick fixes (snapshot kept) | Tier 20 | Tier 10 | Tier 5 | Basis |
|---|---|---|---|---|---|---|---|
| 1 | NTSC field sampling in the camera | 0–16.7 (8.3) | same | same | same | same | C, physics; PAL 0–20 (10) |
| 2 | Camera pixel pipeline + exposure/2 | 1–3 + 0.1–8 | same | 1.5–3.5 | ≤ 2.5 | ≤ 2 | P for no-buffer cameras; our C03 is unmeasured; +16.7 if the camera buffers a field |
| 3 | VTX FM + RF + RXDFE DDC | < 0.05 | < 0.05 | < 0.05 | < 0.05 | < 0.05 | E; public bound ≤ 1 (P) |
| 4 | Wait for a capture window that contains the line | 90–160 mean, tail > 500 | 60–85 | 0 | 0 | 0 | E: Monte-Carlo on the measured loop of 101–142, 64 % line coverage per window, beat with the field |
| 5 | AP: rest of the ring fill, or reader lag + chunk fill + RTOS tick waits | 0–10.7 | 0–10.7 | 0.3–2 | 0.2–0.8 | 0.1–0.3 | C; add 0.5 mean / 1 worst if the DMA pointer moves only once per 1 ms subframe |
| 6 | USB + xHCI + wake into user space | ≈ 74 (M: 90 per command including the 16 ms fill) | ≈ 50 | 0.1–0.5 | 0.05–0.3 | 0.05–0.2 | M today; after the cuts E, and only if Exp 2 passes |
| 7 | E3T decode (+ unroll, FFT/scope) | 17–21 (M) + 5–15 | 17–21 | 0.05–0.3 | 0.02–0.15 | 0.02–0.1 | M for the decode; E for the rest |
| 8 | Hand-off to the display buffer (file, 50 ms poll, re-read, 2× blit into up to 8 surfaces) | 31–75, worst ≈ 110 | 2–6 | 0.01–0.1 | ≤ 0.05 | ≤ 0.01 | C from mod_sdr_view.so; E for the costs |
| 9 | Repush / compositor latch | 0–20 | 0–10 | 0 | 0 | 0 | E |
| 10 | Scan reaches the row (+ write lead) | 0–10 (5) | 0–10 (5) | 0.5–11 (6) | 0.5–6.5 (1.5–3.8) | 0.3–0.8 | C from the DT: 100.08 Hz, 9.70 ms active scan |
| 11 | Iris + CPLD + panel | unknown | unknown | ≤ 0.5 assumed | ≤ 0.5 verified | ≤ 0.2 verified | E; +10–16.7 if any of them holds a frame |
| | **G2G min / mean / p95** | **≈ 115 / 215–340 / 280–800** | **≈ 75 / 150–180 / not modelled** | **≈ 3.5 / 18–19 / ≈ 27** | **≈ 3.5 / 12.5–15 / 21–25** | **≈ 3 / 11–12 / ≈ 19.5** | E (model built on M inputs; nobody has measured G2G yet) |
| | **Pixel latency mean / worst** | ≈ G2G − 8 | ≈ G2G − 8 | ≈ 10 / ≈ 18 | ≈ 4.5–7 / 6.3–10.8 | ≈ 2.5 / 3.6–4.6 | E |

What each column contains:
- **Quick fixes.** Interim changes with no risk to the AP:
  - the mod's poll becomes inotify, it blits into one surface only, and the canvas moves to tmpfs;
  - `CMD_IQ_ARM_ONLY` + `CMD_READ_MEM` fetch only the ≈ 1.35 MB valid run (`s2_ap_hook.c:847-861`, `:819-824`);
  - each capture is timed from the V position found in the previous snapshot, so the windows tile the field;
  - FFT, scope and unroll leave the snapshot loop.

  Only the hand-off fix survives into the tiers. Decision: ship the hand-off fix now. Do the other quick fixes only if Exp 2 blocks streaming.
- **Tier 20 (G2G mean ≤ 20).**
  - One endless stream command: fixed-size packets, a header with seq, ring offset and DWT stamp, a fixed reader lag, async URBs of exactly the packet size.
  - Design S1 or S2, chosen by Exp 2. S1 sends the pair-mask ring (both antennas, 122.88 MB/s) zero-copy, and the E3T does MRC, the discriminator and decimation. S2 runs an MRC discriminator on the AP and sends int8 at 7.68 MB/s.
  - A NEON streaming line decoder, with decoded lines written straight into the gfx0 buffer being scanned: push once, no flips.
  - vop0 free-running at 100 Hz.
  - PM QoS on the reader core; IRQ 14 pinned to CPU2. E3T budget ≈ 0.5–0.8 of an A55 core (E).
- **Tier 10 (pixel latency ≤ 10 worst; G2G min ≤ 5).** Tier 20, plus:
  - no 1 ms sleeps on the AP hot path, and 4–16 KiB packets;
  - vop0 genlocked to VIC 0x780 (59.940 Hz, −1 ppm), with DJI-style `output_ctrl` phase resets whenever the error exceeds 0.5 ms.

  The 10.8 worst case applies if 0x780 keeps the 237.6 MHz pixel clock and stretches vblank instead. The panel then scans 1080 rows in 9.7 ms while a field takes 15.25 ms, which adds 5.5 ms of lead at the top of the image.
- **Tier 5 (pixel latency ≤ 5 worst).** Tier 10, plus:
  - write-pointer steps ≤ 8 KiB and packets ≤ 4 KiB;
  - the active scan matched to the field: a scaled pixel clock, vtotal ≈ 1181, or VFP dithering between 1113 and 1114 lines via `timing_detail_set`;
  - Iris pass-through and no panel frame memory, both verified;
  - a no-buffer camera with a fast shutter, in good light.

Corrections to the shared brief (they apply everywhere):
- **DSI lanes.** vop0 drives dsi_host0 with **4 lanes**: the panel nodes seeya_049wd0x and boe_vx049fhp say `lanes = 4`, which is 1.43 Gb/s per lane. The 2-lane host is dsi_host1, which belongs to vop1 (1280×720, 62.53 MHz, 59.92 Hz).
- **USB IRQ.** Only IRQ 14 (xhci-hcd, usb@f9000000, dr_mode host) carries the Sparrow2 link. IRQ 13 (dwc3, usb@f9100000, dr_mode otg) is the USB-C port. Never move IRQ 13.
- **MPU R12.** R12 (RASR 0x1308002b, `s2_ap_hook.c:148-155`) is Normal **non-cacheable** memory: TEX=001, C=0, B=0. The "TEX=0" comment at `:152` is wrong. R12 spans all 4 MiB of SHARERAM/HARQRAM, so R12 itself must never be made cacheable.
- **No DMA coherence.** The DT has no `dma-coherent` property anywhere. USB and display buffers need cache maintenance, and a usbfs mmap would be uncached.
- **CPU idle.** cpu-sleep-0 applies to all four A55 cores: wakeup 256 µs, entry + exit up to 1.2 ms, minimum residency 2 ms.
- **Panel timing.** The panel DT has one timing only: 237.6 MHz, 2135 × 1112, 100.08 Hz, 8.986 µs per row.
- **No AP shortcuts.** `CMD_IQ_STREAM_I8` hits the same ≈ 4.1 M samples/s ceiling of uncached loads (`s2_ap_hook.c:522`). A 2:1 decimation after the discriminator still has to read every input sample.
- **Today is worse than first noted.** A window covers only ≈ 64 % of the field's lines, and good frames arrive only every 147–263 ms (snap_fps_x10 = 38–68, M). Today's G2G is therefore ≈ 215–340 ms mean, not 110–130 ms.

## 2. Ranked cuts (largest saving per effort first)

Effort: S = up to 2 days, M = up to a week, L = more than a week. Every risk is to a volatile state: the hook lives in ITCM and the mods live in `/data/local/tmp`, so a power cycle restores stock.

Status:
- **Proven:** the mechanism was read from code or the DT and checked by two people.
- **Likely:** the arithmetic is sound but the size of the saving is unmeasured.
- **Speculative:** it depends on an unknown.

| # | Cut | Saves | Effort | Risk | Status | Experiment that proves it |
|---|---|---|---|---|---|---|
| 1 | Remove mod_sdr_view's 50 ms poll (`usleep(50000)` at 0x2758/0x275c), the full 921,664 B re-read on every pass (0x2670–0x26a0) and the 3.69 MB blit into every 1920×1080×4 mapping (cmp at 0x2ac0, up to 8 surfaces). Stop-gap: inotify plus one surface. Final: the daemon writes lines into the scanned buffer (dmabuf fd via SCM_RIGHTS, or /proc/<pid>/map_files). | 28–70 mean | S | low | Proven | The daemon writes CLOCK_MONOTONIC_RAW into the canvas header, and the mod logs now − stamp when it accepts a frame. Expect U(0, 55–60) before the cut and < 1 after. |
| 2 | Interim snapshot fixes (see Quick fixes) | 50–100 mean, more at p95 | S | none | Likely | Daemon `now_us` stamps plus row_seq coverage per snapshot. The fixes are thrown away once streaming works. |
| 3 | Camera hygiene: a no-buffer camera, WDR/DNR off, bright light or a fixed fast shutter | 16.7 (buffered camera) + up to 8 (exposure) | none | none | Proven (P) | G2G A/B with WDR on and off, and in bright light against room light. The minimum shifts by Δexposure/2. |
| 4 | PM QoS on the reader core (`cpu2/power/pm_qos_resume_latency_us` < 256, or `/dev/cpu_dma_latency` = 0) | 0.26 typical / 1.2 worst per wakeup | S | low (heat) | Proven (DT) | A FIFO probe with a 250 µs period on CPU2 for 60 s, with and without; report max and p99 wake latency. |
| 5 | Lap policy: jump to wr − L (L = 4–16 KiB) instead of ring/4 (`s2_ap_hook.c:338-343`, `:472-477`, `:588-591`). Time-based timeouts replace the 2000-poll counters (`:333`, `:347`, `:467`, `:480`, `:583`, `:596`), which would stop a caught-up stream. | 3.2–15 of standing lag; prevents self-stop | S | low | Proven (code) | Lag histogram from the packet headers over 10 s. |
| 6 | Continuous stream: one endless command, the 16 B header written over the first 16 B of each zero-copy slice, 4–8 async URBs of exactly the packet size, and a stop word in SHARERAM or a second control task (README:56-58: the hook goes unresponsive after repeated AP8 runs) | 150–300 mean (rows 4–6) | L | low–medium (stop path) | Likely, gated by Exp 2 | 10 s stream: zero seq gaps and lag p99 ≤ 0.3 ms. |
| 7 | NEON streaming line decoder, built from the sline.c prototype (H PLL with flywheel; each line is rendered from its own sync) | 17–21 of block decode; ends the "V must be inside the snapshot" loss | M | none | Likely: the prototype locks on real captures (69–115 lines per 11 ms, 1.5–8.2 levels from cvbs_snap). Scalar costs ≈ 64 ns/sample (E), about one A55 core, so NEON is required at 15.36 MS/s. | `sline_test_a55` on the device (Exp 1). |
| 8 | No flips: write lines into the buffer being scanned, DC CVAC per line, push once | 0–15 against today's repush/latch; 14 against a per-field flip (≈ 19 mean at 100 Hz, ≈ 27 if next-cfg-offset is counted in lines) | S–M | low (tearing only) | Likely | Exp 3 band test. |
| 9 | Host scheduling: IRQ 14 to CPU2; reader SCHED_FIFO **below** the irq/14-xhci thread; decoder on CPU3; mlockall; URBs ≤ 16 KiB (avoids order-4 kmalloc) | 0.1–10 of worst-case jitter | S | low–medium (needs root and SELinux; moves DJI's own USB IRQ; revert with `echo 1`) | Likely | Histogram of reap time against the ring offset in the header. |
| 10 | USB per-request cost: replace the `VTASK_DELAY(1)` retry in `usb_send_all` (`s2_ap_hook.c:633`) with a bounded spin and a forced 1-tick block every ≤ 2 ms, or bypass the stock pool. Note that `vTaskDelay(0)` only yields to tasks of equal priority. | Enables S1: needs ≥ 4.6× today's 25.5 MiB/s (2.45 ms per 64 KiB against ≈ 0.2 ms on the wire) | S once the cause is known | low–medium (a spin starves tasks below priority 0x1a) | Speculative | Exp 2 BENCH_TX2. |
| 11 | AP read path for S2: LDRD/LDM bursts, or a private higher-numbered cacheable MPU region over a relocated ring + DCIMVAC; ping-pong buffers with the send in a second task; the SMUAD/SMUSDX MRC kernel with CLZ + a 64×64 atan LUT (47 instructions per output, rms 0.38 codes) | Enables S2: needs ≥ 3.75× today's read+demod rate with an async send, ≥ 9.4× if the send stays serial | L | medium (a wrong MPU setting gives stale data or an AP watchdog reset) | Speculative | Exp 2 DSP_BENCH. |
| 12 | Genlock vop0 to VIC 0x780 using DJI's own primitives: `output_ctrl(h,0)` / delay / `output_ctrl(h,1)` (libOmxLiveDispSink `DisplaySink::displayVsyncCtrl` 0x180d4, calls at 0x18768/0x18d28) and `timing_set_sync`. A watchdog thread must always re-enable vsync. | 1.5–3.5 off the mean display wait; worst case 10 → 2–6.5 | L | medium (black screen until restored; DJI WorkModeLiveview may rewrite the timing) | Speculative: if Iris rate-converts to the 100.08 Hz panel, genlock adds up to one frame instead. A 60 Hz VIC without phase control is worse than 100 Hz (mean 8.3 vs 5). | Exp 3. |
| 13 | Match the active scan to the field: pixel clock × 0.6, vtotal ≈ 1181, or VFP dithering 1113/1114 via `timing_detail_set` | 0–5.5 of extra top-of-image lead | L | medium | Speculative | Exp 3 top-to-bottom time. |
| 14 | Move the ring to 0x73280000, length 0x80000, out of the foreign window [0x28000, 0xA0000) | Only matters if hits occur: the model gives 0–0.08 per lap at lag ≤ 0.13, against 4 per lap at today's 12 ms lag | S | low–medium (stock use of that range is unknown) | Speculative | Do it only if seq or sentinel logs show hits. |
| 15 | NV12 video plane, 720×240, with the VOP scaler | ≈ 0 against front-buffer gfx0, but removes 3.7 MB of CPU writes per refresh and conflicts with GUI recomposes | M | medium (the plane may be held by dji_media_server; the 4.5× vertical scale limit is unknown) | Speculative | `aquire_plane(h,1)` test card (D1). |
| 16 | bw code 3 (7.68 MS/s), which halves every rate (raw ring 61.44 MB/s) | Enables S1 at ≥ 66 MB/s | S | low | Speculative: 7.68 MHz of complex bandwidth against ≈ 13–18 MHz Carson bandwidth for FM CVBS | Offline: low-pass existing 15.36 MS/s captures to 7.68 MHz and compare sync lock and PSNR. |

Rejected cuts:
- **E3T hardware blocks** (eagle_dsp, c2d, codecs, cmd_dma): their frame job queues add ≥ 1–2 ms or a whole frame.
- **video_tx_vop_adapter:** its status is `disabled`, and enabling it needs a DT change, which is not volatile.
- **Finished lines from the AP:** 640 B per line is 10.1 MB/s, more than the 7.7 MB/s of int8 phase.
- **An isochronous endpoint:** it needs re-enumeration.
- **MRC on the E3T at today's USB rate:** it needs 122.88 MB/s.
- **A 60 Hz VIC without phase control:** worse than staying at 100 Hz.

## 3. Verdict on 20 / 10 / 5 ms

- **Physical floor.** An NTSC camera samples each scene point once per 16.68 ms field. With a zero-latency receiver and a good no-buffer camera, G2G is min 2.3 / mean 10.6 / p99 18.8 (Monte-Carlo, E). With the best camera (1.0 ms pixel latency, 0.2 ms exposure) the mean is still 9.7. PAL adds 1.7 to the mean.
- **20 ms (the upper limit): reachable** as a G2G mean with Tier 20 (≈ 18–19), once a continuous stream runs. Holding p95 ≤ 20 needs Tier 5 (≈ 19.5).
  - The same hardware has already done it: the Visor analog plugin on Goggles 3 measured ≈ 20 ms average (Oscar Liang, 240 fps method).
  - Today's 215–340 ms comes from our software, not the hardware.
- **10 ms: not reachable as a G2G mean** with any NTSC camera and any real receiver. The best reachable mean is ≈ 11–12 ms (Tier 5), which matches the best dedicated analog receivers (≈ 11 ms half-frame, unmanned.tech).
  - **Reachable** as pixel latency ≤ 10 ms worst case (Tier 10), marginal at 10.8 if 0x780 stretches vblank.
  - **Reachable** as a G2G minimum of ≈ 3–4 ms.
- **5 ms: reachable only** as pixel latency ≤ 5 ms worst case and as a G2G minimum of ≈ 3 ms. All three of these must hold:
  - Iris, CPLD and panel hold no frame;
  - the RXDFE write pointer is fine-grained, or the sentinel method works;
  - the 59.94 Hz scan can be matched to the field.
- **Kill conditions.**
  - A camera that buffers a field (+16.7), or a frame store in Iris or the panel (+10–16.7), kills Tier 10 and Tier 5 and pushes Tier 20 to a mean of ≈ 28–35.
  - Neither streaming design works at today's 26.8 MB/s USB and 4.1 MS/s AP throughput. Exp 2 must lift S1 by ≥ 4.6×, or S2 by ≥ 3.75× with an async send. Otherwise nothing below ≈ 150 ms is possible.
- **Published targets.**
  - G2G mean ≤ 20: Tier 20, committed.
  - Pixel latency ≤ 10 worst and G2G min ≤ 5: Tier 10, after genlock is proven.
  - Pixel latency ≤ 5: Tier 5, research.
  - G2G is always published as min / mean / p95, using the 50 % definition.

## 4. First three experiments on the real goggles (volatile only, in this order)

Measurement rules for all three:
- **Time stamps.** On the E3T, use CNTVCT_EL0 or CLOCK_MONOTONIC_RAW. On the AP, use DWT CYCCNT plus the ring sample index (65 ns per step); never the 1 ms XTASK tick. DWT must first be enabled: DEMCR.TRCENA (0xE000EDFC bit 24), DWT_CTRL.CYCCNTENA (0xE0001000 bit 0), and the LAR unlock at 0xE0001FB0 = 0xC5ACCE55 if needed. These are volatile writes.
- **Optical sensor.** It must be DC-coupled: a photodiode into an RP2040 ADC at ≥ 50 kS/s, or a USB scope. Sound-card inputs are AC-coupled. In simulation a 3.7 Hz corner biased the result by −8.6 ms, and a 10 Hz corner gave garbage.
- **Stimulus.** Use a square-wave LED, not an LCD. With a rolling-shutter camera, both regions of interest must be on the same image row.
- **dji_lcdc parameters.** Only read the `dji_lcdc` module parameters (vsync_log etc.); never write them.
- **AP runs.** Each AP run lasts ≤ 10 s. A power cycle restores stock.

**Exp 1: free facts and the A55 decoder.** No new AP code and no drone; about 15 minutes.
- **AP**, with the existing `CMD_R32`: read SysTick (0xE000E010–1C), CCR (0xE000ED14) and MPU_TYPE (0xE000ED90). Compare the PING tick over 10 s against CLOCK_MONOTONIC_RAW.
- **E3T**, read-only: read the SuperSpeed endpoint companion descriptor of interface 10 (bMaxBurst, wMaxPacketSize), the cpuidle states, and whether `cpu2/power/pm_qos_resume_latency_us` exists. Also run `getenforce`, `id -Z`, `cat /proc/irq/14/smp_affinity`, `ps -eT -o tid,cls,rtprio,psr,comm` and the mount line for /data, and log `scaling_cur_freq` and the thermal zone during the run.
- **Decoder bench:** run `taskset 8 ./sline_test_a55 s8_6_z.iq single 1024 20`, then the same with `mrc`.

Results needed to go ahead:
- **RTOS tick:** 1.000 ms ± 0.5 %. Otherwise every tick-based figure in this note must be derived again.
- **M7 clock:** (RVR+1) × tick, valid only if CSR.CLKSOURCE = 1. At ≥ 450 MHz S2 stays alive; below 300 MHz S2 is dropped.
- **Cache strategy:** CCR.DC (bit 16) = 1 and MPU_TYPE.DREGION = 16 allow the private cacheable region. Otherwise, burst reads only.
- **Decoder speed:**
  - streaming at ≤ 45 ns/sample (≤ 0.7 core at 15.36 MS/s), with the worst 1024-sample chunk ≤ 100 µs: the scalar decoder is enough for bring-up;
  - 45–65 ns: NEON comes before any 15.36 MS/s stream;
  - above 65 ns: stream at 7.68 MS/s only.
- **RT permissions:** root must be able to set RT priority and IRQ affinity under SELinux (test on a dummy thread, then revert). If it cannot, add 1–10 ms of host jitter to every tier until that is solved.

**Exp 2: one AP bench hook build.** It adds three commands: BENCH_TX2, WRPTR_TRACE and DSP_BENCH. No drone is needed.
- **BENCH_TX2:** 64 MiB total, swept over:
  - chunk size {1, 4, 16, 64, 256} KiB;
  - mode {`VTASK_DELAY(1)` retry, bounded spin ≤ 2 ms then a 1-tick block};
  - source {SHARERAM ring, LK SRAM 0x61180000}.

  The host keeps 8 async URBs of exactly the chunk size. Each DEV_WRITE reports its DWT cycles and its n ≤ 0 retries, collected as a histogram.
- **WRPTR_TRACE:** 4096 entries of (CYCCNT, base+0x5c), recorded on every pointer change.
- **DSP_BENCH:** run new_mrc_d2 over 64 KiB of ring with LDR, LDRD and LDM×8 reads, plus a private cacheable region with DCIMVAC if Exp 1 allows it.

Results needed to go ahead:
- **S1 (zero-copy pair-mask firehose):** ≥ 130 MB/s sustained at 16 KiB for 10 s, request p99 ≤ 0.25 ms, and no stall over 1 ms. A result of ≥ 66 MB/s qualifies S1 at bw 3 only, and only if the offline bw-3 check passes.
- **S2 (on-AP MRC discriminator):** DSP_BENCH ≤ 35 ns per input step (RTF ≤ 0.55 at 15.36 MS/s) in at least one memory mode, and 4 KiB requests ≥ 10 MB/s with p99 ≤ 0.5 ms.
- **Diagnosis of the USB limit:**
  - a request time of about 1–3 ms that stays constant at all sizes means the path is tick-bound: fix it and rerun;
  - a time that grows at ≈ 37 ns/B means it is copy-bound, and S1 is dead.
- **Write pointer:**
  - steps ≤ 8 KiB keep Tier 5;
  - 1 ms steps (≈ 122,880 B) add 0.5 mean / 1 worst to every tier.
- **Decision:**
  - S1 if it passes;
  - otherwise S2 if it passes;
  - otherwise streaming is blocked: question A1 comes first and the interim snapshot fixes ship.
- **Risk:** a spin at task priority 0x1a (`s2_ap_hook.c:1007`) can starve stock tasks and trigger an AP watchdog reset. That is not a brick. Keep spins bounded and runs short.

**Exp 3: display probe.** A test mod inside dji_glasses plus the DC-coupled sensor. The sensor needs one physical setup, so ask for it once, with everything else already running.
- **Vsync log:** wrap libdisp_eng `EwAddons::DisplayEngine::waitVsync` (0x4184) and `displayFrameWithVsync` (0x4044), and log CNTVCT on every vsync for 10 s.
- **Band test:** at logged times, write a white band into rows ≈ 100 and ≈ 1000 of the gfx buffer being scanned, without a repush. The sensor watches the top and the bottom of the eyepiece image.
- **Timing switch:** call `timing_set_sync(0x780)` for 10 s. A watchdog thread restores 0x7db after 10 s or on any signal. Repeat the band test at 0x780.

Results needed to go ahead:
- **At 0x7db:**
  - vsync period 9.992 ms ± 0.1 %;
  - vsync to light at the top row ≤ 0.5 ms (no frame store);
  - top to bottom 9.7 ± 0.3 ms (rolling emission);
  - if vsync to light is ≈ 10 ms, Iris or the panel holds a frame: drop Tier 10 and Tier 5.
- **Front-buffer writes:** a band written ≥ 0.5 ms ahead of the beam shows in that same scan in ≥ 99 % of trials. If it does not, add DC CVAC and test again.
- **At 0x780:**
  - the screen stays up, the vsync period is 16.683 ms ± 0.01 %, and the eyepiece emission period is 16.68 ms;
  - top to bottom 15–16.2 ms: the Tier 5 geometry works;
  - top to bottom ≈ 9.7 ms: vblank is stretched, the Tier 10 worst case is ≈ 10.8, and Tier 5 needs a custom timing;
  - an emission period still at 10 ms means Iris converts the rate: abandon genlock, and Tier 20 at 100 Hz becomes the final design.

## 5. Open questions that need firmware reverse engineering

| # | Question | Why it matters | Who takes it |
|---|---|---|---|
| A1 | usb0bulk10 DEV_WRITE on the Sparrow2 AP: does it block or copy through a pool, how big is the pool, what happens on a return ≤ 0, how does it end a transfer (short packet or ZLP)? | Explains 2.45 ms per 64 KiB; decides S1 | AP lane, Cortex-M7 RE. First step: unpack ap.img (header 'IM*H'/'PRAKTBIE'). |
| A2 | Stock AP tasks: priorities, which task kicks the watchdog, and the timeout | How long a priority-0x1a stream task may spin | AP lane |
| A3 | Who programs the foreign DMA at [0x28000, 0xA0000) (7.68 MS/s)? Is SHARERAM 0x73280000–0x73300000 used in analog mode? What is the stock MPU region map? | Ring move; private cacheable region | AP lane |
| A4 | RXDFE DMA: write-pointer granularity, a watermark or half-ring interrupt, and whether it can target M7 SRAM or DTCM | Floor of Tier 5; the uncached-read wall | AP lane |
| D1 | libduml_hal.so (not pulled yet): /dev/dji_display ioctl numbers, the duss_frame_buffer layout, aquire_plane types, scale limits, ION cacheability, and whether the video plane is free in analog mode | Zero-copy hand-off; NV12 plane | Display lane |
| D2 | dji_lcdc, built into the kernel: does VIC 0x780 scale the pixel clock or stretch vblank? Is next-cfg-offset-to-vsync = 1000 in µs or lines? What do vsync_log, frame_log0..2, repeat_th and force_cfg do? Is `timing_detail_set` safe once per frame? | Tier 5 geometry; VFP dithering | Kernel/display lane |
| D3 | Pixelworks Iris (chip-ver 0x6936): what do the 7932-word cmd lists of the 50 and 100 fps configs program? Which mode does iris-mode-switch-sequence select (PT, RFB or FRC)? What do abyp and qsync do? | A frame store is a kill condition | Display lane, with Exp 3 optics |
| D4 | SeeYA panel and the I2C CPLD: frame memory, sequential or global emission, and what selects 3D mode (trans_vic_3D 0x76d) | +4.85 (global emission) or +1 frame | Display lane |
| D5 | DJI WorkModeLiveview and the LiveDispSink Vsync Ctrl: when do they rewrite the vop0 timing or reset vsync? What does latency_first_lvpipe.json contain? | They can undo our genlock | Display lane |
| K1 | URB giveback on 5.4-rt: threaded IRQ or HCD_BH softirq? Which xHCI IMOD is in use (default 40 µs; the DT has no imod-interval-ns)? | Host wake-up budget | E3T lane |

The source of mod_sdr_view is not in the tree. Fetch it from the OpenDJI repository or rewrite it. That is a sourcing task, not reverse engineering.
## 6. Exp 1, first results on the real goggles (2026-12-08, laptop tester, read-only, no drone)

| Check | Result | Consequence |
|---|---|---|
| Streaming line decoder `tools/sline.c`, scalar, one antenna, CPU3 (`taskset 8`), capture `s8_6_z` | **81.9 ns/sample**, worst 1024-sample chunk 548 µs, locked, 115 lines, mean \|sline − snap\| = 4.4 grey levels | Above the 65 ns limit for 15.36 MS/s (65.1 ns per sample): **NEON is required** before any 15.36 MS/s stream, or stream at 7.68 MS/s. |
| Snapshot decoder on the same run | 108.6 ns/sample | The streaming decoder is already 25 % cheaper per sample. |
| CPU frequency | `userspace` governor, all four cores at 1.2 GHz, and 1.2 GHz is also `cpuinfo_max_freq` | No headroom from clocking up. |
| System load with our daemon running | load average ≈ 13.8, CPU ≈ 59 % busy; `dji_glasses` ≈ 20 % (it hosts `mod_sdr_view`, which re-reads and re-blits the 921 KB canvas), our daemon ≈ 8 %, `irq/14-xhci-hcd` ≈ 5 % | Cut 1 (display hand-off) also frees CPU for the decoder. |
| Memory | ≈ 57 MB free of ≈ 460 MB | Streaming buffers must stay small. |
| SELinux | Permissive (temporary root, `u:r:su:s0`) | RT priorities and IRQ affinity can be set (volatile). |
| IRQ 14 (xhci, Sparrow2 link) affinity | `f` (all CPUs) | Pinning it to CPU2 is possible (cut 9). |
| `cpu2/power/pm_qos_resume_latency_us` | present | Cut 4 is available. |

Not done yet in Exp 1: the AP register reads (SysTick, CCR, MPU_TYPE) need the USB interface, which the running
daemon holds; they move to the Exp 2 bench session. Also the USB endpoint companion descriptor.
