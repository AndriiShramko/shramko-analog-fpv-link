# Low-latency analog on DJI Goggles 3: prior art and what we adopt

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Decision document, 2026-12-08. Written for the owner and for the agents who build it.

**Inputs.** The six lane reports and two verifier reports in `docs/latency/prior-art/`:
`goggles3-ecosystem.md`, `sdr-analog-video.md`, `tbc-dropout-diversity.md`, `digital-fpv-lowlatency.md`,
`display-genlock-beamracing.md`, `sdr-transport-mcu-dsp.md`, `verify-display-side.md` and `verify-radio-side.md`.
Also our code in `<opendji>/` and the herringbone analysis in
`demod/cvbs_snap/HERRINGBONE-2026-12-08.md`.

This document drops or corrects every claim the verifiers refuted. Each number carries one of four labels:

- **measured**: someone measured it; who and how are stated.
- **claimed**: no method was published.
- **computed**: arithmetic from known timings.
- **estimate**: our own guess, which still has to be measured.

**Кратко для Андрея.** Готового открытого решения «аналог через внутреннее радио Goggles 3 с малой задержкой» нет. Это делает только закрытый платный Visor: около 20 мс в среднем по замеру Oscar Liang. Тем же методом он намерил столько же у обычных аналоговых очков. Зато каждый кусок цепочки уже решён в открытых проектах, и большую часть кода лицензия позволяет перенести к нам.

Наши ~120 мс идут не от медленной математики, а от устройства цепочки. Мы делаем снимки вместо потока. Картинка идёт через файл и опрос раз в 50 мс, а не через свой аппаратный слой экрана. Экран не синхронизирован с полем видео.

Решение такое. M7 шлёт поток мелкими кусками, декодер разбирает его построчно. Строки идут в свой слой VIDEO0, как у natartos и tinkerglass, прямо в буфер, который экран сейчас показывает. Кадр экрана привязываем к полю через собственный механизм DJI (Vsync Ctrl), который уже стоит в очках.

Ожидаемая добавка приёмника (оценки):

| Этап | Добавка приёмника |
|---|---|
| Первый | ≤ 20 мс |
| Запись в показываемый буфер | 7–9 мс |
| Синхронизация экрана с полем | 3–6 мс |

От Андрея нужно только включать дрон в сводных окнах и один сеанс замера glass-to-glass.

---

## 1. Short answer to the owner's question

**Has anyone solved this exact chain?** No one has in the open.

Only one product shows analog 5.8 GHz through the Goggles 3's own radio: **Visor Analog**, which is closed and paid.

- Oscar Liang **measured** about 20 ms on average on the beta, with his 240 fps LED method (https://oscarliang.com/dji-goggles-3-visor-analog-review/, method at https://oscarliang.com/fpv-system-latency/).
- The developers **claim** lows of 8-12 ms.
- Liang observed that Visor's latency changes with signal strength.

The same LED method gives about 20 ms for a dedicated analog goggle (SKY04X Pro + RapidFire). It also gives 20 ms for DJI O4 race mode on Goggles 3. So by that method Visor matches a native analog goggle. A "≤10 ms glass-to-glass" goal is only meaningful per screen row, as defined in §4. No Visor internals are public; everything said about how it works is inference.

**Who has solved the pieces? All of these are open source.**

1. **Hardware display plane on Goggles 3.** natartos Eyepiece (PR #5, AGPL-3.0-or-later, unmerged) and tinkerglass `pcdisplay_bridge` (AGPL-3.0-or-later) push frames straight onto the VIDEO0 plane through DJI's `libduml_hal`. They bypass the GUI and the compositor.
   - tinkerglass **measured** 6.5 ms p50 capture-to-submit for a 552x300 pane at 100 fps, with software timestamps. The push call itself costs 45 µs.
   - natartos **claims** 12-15 ms from PC capture to display, and about 20-25 ms from a slow-motion camera estimate. That figure includes PC capture and encode.
   - suhocki **claims** 8-12 ms send-to-screen.
2. **Streaming analog decoders that draw lines as they arrive.** kepyur and its fork fpvDROID are GPL-2.0, so we take ideas only.
   - fpvDROID **measured** 13 ms until the picture starts to change and 22 ms until half of it has changed. This is glass-to-screen with a 240 fps camera and a flashing LED, on a Pixel 8 Pro at 120 Hz, camera and VTX included (https://raw.githubusercontent.com/Auburn/fpvDROID/main/README.md).
   - Writing strips into the front buffer cut fpvDROID's own app readout from 34 ms through the compositor to 5 ms.
   - This is the best published number for an open-source analog SDR.
   - The sync logic can be ported from equivalents with compatible licenses: SDRangel's ATV demodulator (GPL-3.0-or-later), sigutils `tvproc` (LGPL-3.0-only) and SDR++ `atv_decoder` (GPL-3.0).
3. **Locking the display to the source.**
   - RGBtoHDMI (GPL-3.0) **measured** 3.6 ms input-to-output with an oscilloscope (https://github.com/hoglet67/RGBtoHDMI/wiki/Lag-Measurement). It uses a single buffer and genlocks the HDMI clock.
   - OSSC **claims** less than 2 lines. MiSTer `vsync_adjust=2` and GBS-Control use the same ideas.
   - HDZero locks its OLED to the source inside a closed FPGA. Its analog pixel latency is about 2 ms by **analytic** estimate (whitepaper).
   - **DJI does it too, on our own goggles.** `libOmxLiveDispSink.so` contains "Vsync Ctrl". It stops the display vsync, waits N µs and starts it again in phase with the air unit's frames. It resets the phase when the average phase drifts, and it picks the display timing from the source frame rate. It imports `duss_hal_display_timing_set`, `timing_set_sync`, `wait_sync_signal`, `register_vsync_callback` and `timing_detail_get` (checked on the library from our own goggles with [`tools/elftool.py`](tools/elftool.py); that output is not published). The code is proprietary, so we use only the interface facts.
4. **Low-latency transport.** Small device transfers with sample counters (HackRF uses 16 KiB, LimeSuite 4 KiB packets with a 64-bit counter), queued async URBs (librtlsdr), and FM discriminators that use a table instead of a division (dump978).

**Why we are at about 120 ms.** The DSP is not the cause; three structural choices are.

1. **Snapshots.**
   - Each capture moves 2 MB in about 90 ms, then decoding takes 17-21 ms, so we get about 5 updates per second.
   - About one third of snapshots cannot place lines vertically. Only 10.9 ms of the ring is usable at a time, against a 16.68 ms field.
2. **Hand-off to the screen.**
   - The picture goes through a canvas file to `mod_sdr_view`, which sleeps `usleep(50000)` on every loop. That is 0-50 ms, found by a verifier in `sdrview_thread.asm` at 0x2758.
   - From there it goes to the GUI buffer and then the compositor.
3. **The display is not locked to the video field.**

Every project that reaches 20 ms or less follows three rules:

- **Stream, never snapshot.**
- **Write lines into a hardware-plane buffer that is being scanned; never composite.**
- **Lock the display to the source, or race it.**

**Decision.** We adopt the three rules with the components in §3.

| After | Receiver-added latency (RF sample in → photon, same row) |
|---|---|
| Tier 1 | ~13-15 ms on average |
| Tier 2 (front buffer) | ~7-9 ms |
| Tier 3 (genlock) | ~3-6 ms |

All of these are estimates; the budget is in §4.

**Where we can do better than the sources:**

- **A sample clock in every chunk.** The RF sample clock travels as an absolute sample index with each chunk. That gives exact line ages, seamless handling of gaps and an exact field phase for genlock. kepyur, by contrast, re-phases blindly after a drop.
- **Genlock with no new clock hardware.** We use DJI's own vsync-reset API; RGBtoHDMI uses the pixel clock and HDZero an FPGA.
- **Lines, not frames.** We write each line as it is decoded, where Eyepiece pushes whole frames.
- **Cheaper, patent-safe diversity.** We pick one antenna per block on the M7 instead of power-weighted combining.

---

## 2. Projects

Licenses are taken from the LICENSE file or the SPDX headers, as confirmed by the lanes and verifiers. Full code references are in the lane reports.

### A. Goggles 3 ecosystem

| Project | License | What it does | Latency | What we take |
|---|---|---|---|---|
| [natartos Eyepiece bridge, PR #5 @f51ba1d](https://github.com/grom-labs/natartos/pull/5) + overlay PR #4 @1229cb2 | AGPL-3.0-or-later (SPDX in `dispout.c`). `overlay/mod.c` has no SPDX header (repo LICENSE is AGPL). PR not merged; tested on fw 01.00.1600 | VC8000D decode → NV12 ION → VIDEO0 plane 4 via `libduml_hal`. Pop (frame-cycle) callback, FIFO depth 6, qsync VRR, crash-safe GUI hide | **claimed** 12-15 ms capture-to-display; 20-25 ms by slow-motion camera, PC capture and encode included (author) | Plane code (T5), pop metrics (G3), GUI-hide lease (T5), qsync as fallback (T11). Vendored at `<natartos>/mods/eyepiece/bridge/` |
| [tinkerglass pcdisplay_bridge, core.display](https://github.com/tinkerglass-org/tinkerglass) | AGPL-3.0-or-later | Matured Eyepiece: own ION panes, `timing_set` for 3D and stale-timing recovery, GUI-hide lease with alpha | **measured** in software by tinkerglass: 6.5 ms p50 / 9.5 ms p95 capture-to-submit, cache sync 4 µs, push 45 µs. Its "11 ms capture-to-shown" does not define "shown" | Descriptor and stride rules, `timing_set` use, crash-safe lease |
| [eyepiece-pc](https://github.com/tinkerglass-org/eyepiece-pc) | AGPL-3.0-or-later | PC side; single-slot hand-offs; plane map (VIDEO0 order 0 `dji_media_server`, GFX1 `dji_arhome`, GFX0 `dji_glasses`) | **claimed** 13-14 ms capture-to-shown | Never-queue rule, plane map |
| [suhocki/dji-goggles3-pc-display](https://github.com/suhocki/dji-goggles3-pc-display) | MIT for scripts only; release binaries are AGPL builds of natartos/toolya | Mac → H.264 → Eyepiece at a steady 100 fps, at most 2 frames in flight | **claimed** 8-12 ms send-to-screen, ~3 ms decode (fw 01.00.0900) | Proof that VIDEO0 runs at 100 fps |
| [juliensnz/goggles3-analog](https://github.com/juliensnz/goggles3-analog) | AGPL-3.0 (Swift); kepyur patch GPL-2.0-only | External RTL8822B analog RX → Mac `kp_live` → x264 → Eyepiece | **measured** glass-to-glass 46.6 ms median (mean 52.0 ± 2.8, 29 flips with 0-16.7 ms dither) | Closed-loop dithered flip test (idea). Shows that a whole-frame path with a codec costs about 40 ms |
| [grom-labs/toolya](https://github.com/grom-labs/toolya) | AGPL-3.0 + section 7(b) attribution term | Root access, installer, screen mirroring | **claimed** 25-35 ms (web Eyepiece) | Nothing to port |
| [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) | MIT | Our base: volatile M7 hook, I/Q over USB, FM/CVBS, sdr-view mod | **measured** by OpenDJI: RAW 25.52 MB/s; I8 6.0-8.2 MB/s, capped by uncached M7 reads | Read-rate finding; manual gain-lock candidate (untested) |
| [fpv-wtf/msp-osd](https://github.com/fpv-wtf/msp-osd) | GPL-3.0 | Own plane on DJI V1/V2 goggles; keeps writing into a buffer it has already pushed | none | The front-buffer principle (on another SoC) |
| [E420Z N3 root](https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP) | AGPL-3.0 | N3 PC video via OMX; panel refresh follows the content fps | none end-to-end | Pointer to `display_frame_rate_map.json` |
| ggurov / wdunn001 references | no license: facts only | `/proc/display/plane`, `/proc/display/testcmd dumpframe`, DJI config names | n/a | Checking what is on a plane by dumping it |

### B. SDR analog video decoders

| Project | License | What it does | Latency | What we take |
|---|---|---|---|---|
| [kepyur](https://github.com/gilankpam/kepyur) | GPL-2.0: **ideas only** | RTL8812BU as SDR. Half-band + atan2, combiner, H-PLL with freewheel, line hold, V-sync by half-line levels, field flywheel, 32-line strips into a front buffer | **computed** stage sum 8.1 ms (field term 7.9 ms, 1.0 ms with strips). No analog glass-to-glass figure | PLL constants (window 0.08T, freewheel at 1.08T, re-phase after 6 strays + 4 misses), line hold (engages below 32/64 lines, 84.9 % lock at 2 dB CNR at 40 MS/s). Diversity data: best antenna 584 frames vs combined 585, at 16 vs 58 ms CPU per second. Skew measured at zero on its hardware; a wrongly imported 6-sample skew made combining worse than either antenna |
| [fpvDROID](https://github.com/Auburn/fpvDROID) | GPL-2.0: ideas only | kepyur fork: strips straight into the displayed buffer, vsync off, maximum refresh rate | **measured** 13 ms first change / 22 ms half picture glass-to-screen. App readout 5 ms front-buffer vs 34 ms via compositor (Android-specific) | Front-buffer strips; every queue drops its oldest entry |
| [PlayRX](https://github.com/scerstt/PlayRX) | GPL-2.0 | Desktop RX; presents every 8 lines; tracks per-line age | none published | Per-line age metric (idea) |
| [FPV-PitScope](https://github.com/Pwn3dP4nd4/FPV-PitScope) | GPL-2.0 | kepyur decoder in Qt | none | Nothing new |
| [wifi-sdr](https://github.com/snokvist/wifi-sdr) | GPL-2.0-only | RTL8822 baseband tap; 64 KiB banks with seq/target trailer and a tail sentinel | bank ≈ 0.2 ms at 40 MS/s | Chunk header + sentinel (idea) |
| [fpv-drone-analog-rs](https://github.com/isaacbentley/fpv-drone-analog-rs) / fpv-viewer-rs | GPL-3.0 | Rust decoder; emits whole fields; PLL demodulator | ≥ 16.7 ms by design; temporal noise reduction "~83 ms" **claimed** | Concealment ideas. Its own docs say its PLL demodulator cannot track 5 MHz deviation at 15.36 MS/s, so that is a dead end for us |
| [SDRangel ATV](https://github.com/f4exb/sdrangel/tree/master/plugins/channelrx/demodatv) | GPL-3.0-or-later | Per-sample sync state machine: sub-sample edges, 0.2 proportional H correction, jump after 4 errors, V-sync and field parity from window counts, free-running line counter | none | Portable V detector and H correction (T4) |
| [sigutils tvproc.c](https://github.com/BatchDrake/sigutils/blob/HEAD/src/sigutils/tvproc.c) | LGPL-3.0-only | Two-speed H-PLL (tau 9.5 / 1000 lines), V counter (6 for NTSC), exact 262/263 parity | none | Portable H-PLL, V detection, parity (T4) |
| [SDR++ atv_decoder linesync.h](https://raw.githubusercontent.com/AlexandreRouma/SDRPlusPlus/master/decoder_modules/atv_decoder/src/linesync.h) | GPL-3.0 | Line-locked polyphase resampler; timing error taken from the sync area on both sides of the edge | none | Alternative H timing that uses the whole pulse (read by a verifier only) |
| [C5VRX](https://github.com/Twotoz/C5VRX) | GPL-3.0-only | ESP32-C5 Wi-Fi tap → LUT phase demodulator in hardware → CVBS DAC | none (hardware, µs) | Asymmetric click window. Gain writes cost picture, so keep them rare. 4-bit I/Q "loses essentially nothing" (**claimed**) |
| [PySDR FPV chapter](https://pysdr.org/content/fpv_video.html) | CC BY-NC-SA 4.0 | Offline tutorial | n/a | Nothing portable |

### C. Time-base correction, dropouts, diversity

| Project | License | What it does | Latency | What we take |
|---|---|---|---|---|
| [ld-decode](https://github.com/happycube/ld-decode), [ld-dropout-correct @rev7](https://raw.githubusercontent.com/happycube/ld-decode/rev7/tools/ld-dropout-correct/dropoutcorrect.cpp) | GPL-3.0(-or-later) | Offline LaserDisc decoder. Demod clamp before video filters, dropout flags, line-0 voting, bad-line repair, concealment of the dropout span only | offline | Clamp, span-only concealment (Q4) |
| [vhs-decode / cvbs-decode](https://github.com/oyvindln/vhs-decode) | GPL-3.0 | RF-envelope dropouts with hysteresis (0.18 / 1.25 / merge 30 / min 10 at 40 MS/s), spike repair, MAD-robust pulse finder | offline | Dropout thresholds (Q4), level blending |
| [rx5808-pro-diversity](https://github.com/sheaivey/rx5808-pro-diversity) | MIT | RSSI switching, 2 % hysteresis, 5 ms hold, not sync-aligned | none | Nothing (it tears) |
| Expired patents [US5335010](https://patents.google.com/patent/US5335010A/en), [US5818543](https://patents.google.com/patent/US5818543A/en), [US6441847](https://patents.google.com/patent/US6441847B1/en), [US5402451](https://patents.google.com/patent/US5402451) | expired: ideas free | Quality measured in blanking; noise band above video; per-line selection; inverse click-energy weights | n/a | Selection-diversity metrics (Q3) |
| [US9813659B1](https://patents.google.com/patent/US9813659B1/en) (Performance Drone Works) | **active**, est. expiry 2036-05-22 | Claim 1: several receivers report signal strength, synchronisation circuits, signal-strength-weighted mixing | n/a | Do not ship power-weighted MRC without a legal check |
| ImmersionRC rapidFIRE, TBS Fusion, ClearView | closed | "Image fusion" | "zero added latency" **claimed** | Nothing |

### D. Digital FPV and display pipelines

| Project | License | What it does | Latency | What we take |
|---|---|---|---|---|
| [HDZero goggle](https://github.com/hd-zero/hdzero-goggle) | MIT firmware; FPGA closed | FPGA routes video straight to the OLED; panel rate follows the source; lock status in register 0x11 | **analytic** (whitepaper): analog pixel ≈ 2 ms, frame 18.7 ms | Principle: refresh follows the source, video never enters SoC memory |
| [PixelPilot_rk](https://github.com/OpenIPC/PixelPilot_rk) | GPL-3.0 | Decoder → DRM plane zero-copy; single-slot latest-wins; SCHED_FIFO; telemetry with min-RTT clock offset | none measured | Single slot, RT threads, clock offset (T6, T8, G3) |
| [RubyFPV](https://github.com/RubyFPV/RubyFPV) | custom Ruby licence: ideas only | Same pattern plus CPU pinning | ~40 ms forum **claim** | Pinning |
| [wfb-ng](https://github.com/svpcom/wfb-ng) | GPL-3.0 | Forwards fragments as soon as they are contiguous; bounded waits | none | Block fill time = latency |
| [QOpenHD](https://github.com/OpenHD/QOpenHD) | GPL-3.0 | Video plane behind the GUI | ~100-125 ms **claimed** | Video plane behind the GUI |
| [RenderingX SuperSync](https://github.com/Consti10/RenderingX) | LGPL-3.0 | Front-buffer rendering against vsync deadlines; counts missed deadlines | decode 8-11.5 ms **measured** (decoder only) | Beam-racing timing (T7) |
| [hx-esp32-cam-fpv](https://github.com/RomanLut/hx-esp32-cam-fpv) | MIT | Streams from DMA before the frame is complete | 90-110 ms **measured** by the author, method not given | Lesson: a slow display path hides transport gains |
| [G2GDelay](https://github.com/cbachhuber/G2GDelay) | BSD-3 (TUM) | LED + phototransistor sampled at 2 kHz | 0.5 ms accuracy **claimed** | Glass-to-glass rig (step 9) |
| [OpenIPC latency-probe](https://github.com/OpenIPC/latency-probe) | MIT | Measures each half on its own clock; A/B differences | 48-95 ms **measured** on their cameras | A/B differential method |
| DJI O4 race mode on Goggles 3 | closed | Digital link | 20 ms **measured** by Oscar Liang (240 fps LED) | Shows the Goggles 3 display path itself is not slow |

### E. Display genlock and beam racing

| Project | License | What it does | Latency | What we take |
|---|---|---|---|---|
| [RGBtoHDMI](https://github.com/hoglet67/RGBtoHDMI) | GPL-3.0 | Single buffer + PLL genlock; phase detector stores the input line at HDMI vsync | 3.6 ms **measured** with an oscilloscope (HDMI-to-VGA converter included; genlock state not stated) | Servo constants: average over 125 fields, lock window 2 lines, 12 fields between steps |
| [OSSC](https://github.com/marqs85/ossc) | GPL-3.0 | FPGA line multiplier; output frame restarts on each input frame | < 2 lines **claimed** | "Restart output frame on input frame" = vsync reset |
| [MiSTer Main + ascal](https://github.com/MiSTer-devel/Main_MiSTer) | GPL-3.0; ascal has an informal permissive notice | `vsync_adjust=2` single buffer; VRR output waits in the front porch for the input frame | "~4 scanlines" wiki **claim** (the ini gives no number) | Push-triggered VRR idea (T11) |
| [GBS-Control](https://github.com/ramapcsx2/gbs-control) | GPL-3.0 | Phase = (outStart − inStart) mod inPeriod; bang-bang VTOTAL plus P frequency loop; 47-86 Hz plausibility gate | "very low lag" **claimed** | Servo law (T10) |
| Blur Busters lagless vsync / WinUAE ([RetroArch #6984](https://github.com/libretro/RetroArch/issues/6984)) | article; WinUAE GPL-2.0 | Frameslice beam racing; raster position estimated from vsync time | 40 ms → < 5 ms **claimed** | Raster estimate from pop timestamps (T7) |
| [Pixelworks Iris5 kernel driver](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8250/tree/oneplus/SM8250_R_11.0/techpack/display/msm/dsi/iris) | GPL-2.0-only: ideas | PT / RFB / FRC modes | none | Our DT says default mode is PT (pass-through); FRC would add at least one frame (T12) |
| [Groovy_MiSTer](https://github.com/psakhis/Groovy_MiSTer) | GPL-2.0: ideas | Raw scanlines over Ethernet into a raster-locked FPGA | ~3 ms **claimed** | Closest analogue to "lines over a link into a scanning display" |
| DJI `libOmxLiveDispSink.so` "Vsync Ctrl" (on our goggles) | proprietary: interface facts only | Stops display vsync, delays N µs, restarts it; resets when average phase or latency crosses thresholds; display timing from a real-fps map | n/a | Our main genlock route (T10) |

### F. SDR transport and MCU DSP

| Project | License | What it does | Latency | What we take |
|---|---|---|---|---|
| [librtlsdr](https://github.com/osmocom/rtl-sdr) | GPL-2.0-or-later | Async URB queue resubmitted in the callback; usbfs mmap zero-copy with a check that buffers come back zeroed | default 15 × 256 KiB = 55 ms per transfer (**computed**) | Async reader pattern (T3), not its buffer sizes |
| [HackRF firmware + libhackrf](https://github.com/greatscottgadgets/hackrf) | firmware GPL-2.0-or-later; libhackrf BSD-3 | 16 KiB device transfers; free-running counters over masked rings; linked dTDs | 0.41 ms per 16 KiB at 40 MB/s (**computed**) | Small chunks; counter rings to overlap DSP and USB (T2, T9) |
| [LimeSuite](https://github.com/myriadrf/LimeSuite) | Apache-2.0 | 4 KiB packets with a 64-bit sample counter; latency knob | users **claim** lower latency, no numbers | Header layout (T2) |
| [libairspy](https://github.com/airspy/airspyone_host) | BSD-3 | 12-bit packing; consumer queue | n/a | Packing idea (F2) |
| Linux 5.4 [devio.c](https://github.com/torvalds/linux/blob/v5.4/drivers/usb/core/devio.c), xhci-plat.c | GPL-2.0 (API use only) | SUBMITURB/REAPURB, usbfs mmap; xHCI interrupt moderation 40 µs | n/a | T3 |
| [dump978](https://github.com/mutability/dump978) | GPL-2.0-or-later | 2-D `iqphase[65536]` table; phase difference by uint16 subtraction | n/a | Basis of `fm_mrc_lut.h` (our own clean-room code) |
| [libosmo-dsp iqbal.c](https://github.com/osmocom/libosmo-dsp/blob/master/src/iqbal.c) | GPL-2.0-or-later | Blind I/Q-imbalance estimate and fix | n/a | Herringbone candidate (Q2) |
| CMSIS-DSP, GNU Radio, VOLK, liquid-dsp, UHSDR | Apache-2.0 / GPL-3.0+ / LGPL-3.0+ / MIT / GPL-3.0 | atan2 variants; each needs a division or floats | n/a | Replaced by CLZ + 2-D table |
| Rice/Padilla/Nelson, MILCOM 2009 | paper | The arctangent-differentiator is the best feed-forward FM demodulator | n/a | Confirms our discriminator choice |

### G. Closed products

| Project | License | What it does | Latency | What we take |
|---|---|---|---|---|
| [Visor Analog](https://visor.technology) | closed, paid | Analog on the Goggles 3 internal radio (fw 01.00.1600), 56 channels, "automatic antenna selection" | ~20 ms average **measured** by Oscar Liang (240 fps LED, beta); 8-12 ms lows **claimed** by the developers; varies with signal | The bar to beat. Nothing to read |

---

## 3. Ranked adoption list

The list is ordered by what it buys us:

- **Tier 0** gates the rest.
- **Tier 1** takes us from ~120 ms to 20 ms or less.
- **Tier 2** takes us to 10 ms or less.
- **Tier 3** moves us toward 5 ms.
- **Q** items are picture quality, worked on in parallel.
- **F** items are fallbacks.

"Saved" means average latency saved unless a range is given. **Better** marks where we go beyond the source.

### Tier 0: gates (measure before building)

**G1. M7 microbenchmarks (DWT cycle counter).**
- **Sources:** OpenDJI `findings/sdr/rxdfe-and-iq-streaming.md` (I8 stream capped by uncached reads); ST AN4891 (the D-cache must be on for AXI data); HackRF (count everything).
- **Our code:** `s2_ap_hook.c`.
  - Read CCR, ITCMCR, DTCMCR and the 16 MPU regions with the existing `CMD_R32`.
  - Enable DWT (DEMCR bit 24, DWT_CTRL bit 0) and measure the M7 clock against `XTASK_GET_TICK`.
  - New `CMD_BENCH_RD`: read 64 KiB of the ring with LDR, LDRD and LDM×8, and report cycles.
  - Time `DEV_WRITE` for 1-64 KiB.
  - **Sample the RXDFE write pointer (REG32(base+0x5c)) as fast as possible to learn its granularity.** The ring constants say 122,880 B = 1 ms at 15.36 MS/s × 8 B (comment at `s2_ap_hook.c` L275), so the DMA probably advances in 1 ms subframes. That would put a 0-1 ms floor on the whole design.
  - MPU R12 is Normal non-cacheable (RASR 0x1308002b: TEX=1, C=0, B=0, 4 MiB), so LDRD/LDM bursts are legal with no MPU change.
- **Saved:** 0 directly. It decides the stream path:
  - today the AP demodulates at 4.1 M samples/s;
  - one antenna needs 15.36 M words/s;
  - two antennas need 30.7 M words/s.
- **Effort:** S. **Risk:** very low (reads, DWT enable; cleared on reboot). **License:** own code.

**G2. Move the streaming ring out of the foreign window.**
- **Problem:** every streaming command uses the ring at 0x731d8000 (`s2_ap_hook.c` L274-275, L422-423, L537-538). That range contains the stock DMA producer's window [0x28000, 0xA0000), which is 0x73200000-0x73278000 absolute. Snapshots exclude it (`cvbs_snap_find_run`); streams do not, so 25-31 % of a streamed ring could be foreign data.
- **Our code:** for streaming only, set `REG32(base+0x2c)` to 0x73280000 and `+0x28` to 0x80000 (4.27 ms). That area is already written by our capture DMA today and lies inside MPU R12.
- A ring of one full field (≥ 0x210000) does not fit above the window (only 0x188000 is left), so the snapshot path keeps its ring and gets the flywheel instead (F1).
- **Saved:** 0. It is a correctness precondition.
- **Effort:** XS. **Risk:** low (RAM only, volatile, same memory we already use).

**G3. Latency definition and instrumentation.**
- **Sources:** natartos `dispout.c` `on_pop`/`metrics_report` (push → latch p50/p95); PixelPilot_rk telemetry PR #126/#127 (min-RTT clock offset); PlayRX `age_ms`.
- **Our code:**
  - Every chunk header carries a 64-bit sample index, the RXDFE write pointer and DWT cycles (T2).
  - A `CMD_PING` round trip gives the M7↔E3T clock offset.
  - Each decoded line carries the sample time of its H edge.
  - The plane writer logs "line written at" against the scan row, estimated from pop timestamps: row = (now − t_pop) / 8.99 µs over 1112 lines. Panel 100.08 Hz, htotal 2135, vtotal 1112, from our `fdt.dts` node `seeya_049_re`.
  - p50/p95/max go to the status file every 3 s.
- **Saved:** 0. It makes every later A/B exact.
- **Effort:** S. **Risk:** none.

### Tier 1: from ~120 ms to 20 ms or less

**T1. Interim: stop the 50 ms poll in `mod_sdr_view` (hours).**
- **Source:** verifier finding. `mod_sdr_view.so` re-reads the 921,664-byte canvas, then calls `usleep(0xc350)` = 50 ms every loop (`<lead-scratch>/display/out/sdrview_thread.asm` 0x2674-0x275c).
- **Our code:** rebuild the mod from OpenDJI source (MIT) with an eventfd/futex wake, or a ≤5 ms poll, or patch the constant. The daemon signals after each `write_file_atomic` (`s2_sdr_daemon.c` L419, L671/688/769).
- **Saved:** ~20-25 ms average on today's path (**computed**: the poll is uniform over 0-50 ms).
- **Picture:** none.
- **Effort:** hours. **Risk:** low (the mod lives in `/data`; deleting it reverts).
- This path stays as the fallback whenever the plane is unavailable.

**T2. Continuous stream from the M7: new `CMD_IQ_STREAM_PH` (16).**
- **Sources:**
  - Chunking: HackRF `usb_api_transceiver.c` (`USB_TRANSFER_SIZE` 16 KiB, `start_usb_if_possible`); LimeSuite `dataTypes.h` (`FPGA_DataPacket` with a 64-bit counter).
  - Chunk trailer and sentinel: wifi-sdr `stream8822b.S` (idea only).
  - Discriminator: dump978 `make_atan2_table`/`phi_difference` (idea) and C5VRX LUT demodulation, implemented as our clean-room `docs/latency/prior-art/kernel/fm_mrc_lut.h`. It normalises with CLZ, looks up a 2-D atan table and never divides. `fmk_one_block()` handles one antenna.
- **Our code:** `s2_ap_hook.c`, new `run_iq_stream_ph()` next to `run_iq_demod_s8()` (L411-509). It replaces `odji_fm_s8_phase` from `fm_s8_ap.h`, whose per-sample division is at `fm_s8_ap.h` L46.
  - Consume one RXDFE subframe (15,360 samples, about 15.7 lines) or 8 KiB at a time.
  - Use **one selected antenna** at the full 15.36 MS/s, as int8 (15.4 MB/s), with 127 codes = 1.6 rad. Call `fmk_lut_build(lut, 16689)`: +1.2-1.5 dB at high CNR, and clicks saturate (**measured** on host).
  - **Never** average I/Q 2:1 before the discriminator, as `run_iq_stream_i8` does today (L371-372). That folds the FM signal (+1.6 rad/sample ≈ +3.9 MHz aliases at 7.68 MS/s) and a 6.5 MHz audio subcarrier (to 1.18 MHz).
  - A 32-byte header: magic, seq, u64 sample index (ring revolutions × ring steps + offset), write pointer at send, DWT cycles, lane, per-lane peak |I|/|Q|, clip count, lane-quality probe, overrun flags.
  - Reuse the latest-wins resync (L472-476), and report it in the flags instead of silently resetting `have_prev`.
- **Better:**
  - The 64-bit sample index gives exact gap handling and exact line ages (wifi-sdr has only a per-bank seq; kepyur re-phases blindly).
  - A sparse quality probe of the other antenna (1/16 of blocks, as `lane_quality` already subsamples) lets the E3T pick the antenna without streaming both.
- **Saved:** removes the ~90 ms capture, the ~5/s cadence and the snapshot age. Together with T4 this is ~100 ms.
- **Picture:** all 59.94 fields per second.
- **Effort:** M (~1 week with G1). **Risk:** low (volatile ITCM hook, receive-only); medium only if G1 forces a cacheable MPU attribute with invalidation (§F, M7 reads).
- **License:** own AGPL code; ideas from GPL-2.0+ and MIT sources.
- **Fallback if USB is the cap:** a ~19-tap half-band on the phase output, down to 7.68 MS/s (7.7 MB/s). It loses only 3.84-4.2 MHz of luma.

**T3. E3T async reader with queued URBs.**
- **Sources:** librtlsdr `_rtlsdr_alloc_async_buffers`/`_libusb_callback` (resubmit at once; mmap zero-copy with the zeroed-buffer check); Linux 5.4 `devio.c` `usbdev_mmap`; our own working code in `s2_usb3_ctl.c` L609-667 (SUBMITURB/REAPURB).
- **Our code:** replace the synchronous `USBDEVFS_BULK` (`bulk_xfer`/`bulk_read_exact`, `s2_sdr_daemon.c` L372-390) with 6-8 URBs of 16 KiB.
  - A short packet ends each transfer, so one URB per M7 chunk.
  - Buffers are mmap'ed from the usbfs fd.
  - One reaper thread at SCHED_FIFO ~45 (below the PREEMPT_RT USB IRQ thread at 50), pinned to CPU3, with `mlockall`. Use raw syscalls 119/122/230, since the daemon is freestanding.
- **Saved:** 0.1-1 ms per transfer of resubmit gaps and jitter. Required for T2 to run continuously.
- **Effort:** S. **Risk:** low (E3T userspace only). **License:** pattern only; port allowed (GPL-2.0-or-later) with attribution.

**T4. Streaming line decoder `cvbs_stream.c`.**
- **Sources:**
  - H-PLL: sigutils `su_tv_processor_do_hsync` (fast tau 9.5 lines, slow tau 1000 lines; SEARCH above 1 % error, SYNCED below 0.5 %), SDRangel `processSample` (0.2 proportional correction, full jump after 4 errors, fractional line length), kepyur `on_hsync`/`overdue_at` (ideas: prediction window ±0.08T, freewheel at 1.08T, re-phase after 6 strays + 4 misses).
  - V detection: SDRangel `processEOLClassic` + `applyStandard`. Count below-sync samples in the half-line windows 2.35-27.3/64 and 34.35-59.3/64 of a line. Threshold 0.5 resets the line counter; 0.75/0.25 decides parity, and the old parity is kept when unsure.
  - Field: sigutils `swap_field` (exactly 262/263 lines) and kepyur `FieldRhythm` (idea: learn the field step, start a field 2 lines late when V-sync is missing, accept a new rhythm after 3 disagreements).
- **Our code:** new `<opendji>/cvbs_stream.c`, fed with int8 phase chunks. It replaces the `cvbs_snap_decode_i16` call in `snap_process` (`s2_sdr_daemon.c` L1169-1201).
  - Reuse the per-line level clamp (`cvbs_snap.c` L465-522, made causal: median of the previous 8 good lines), the click/sync-height gate (L495-504) and the pixel resampler with the fsc comb (L524-541).
  - Each emitted line carries: field parity, line number, 720 luma samples, the sample time of its H edge and quality flags.
- **Performance gate:** ≤ 40 ns per sample on one A55 core.
  - Today's snapshot decode runs at 101-125 ns per sample (**computed** from the measured 17-21 ms per 168k samples). That is slower than real time (65 ns). It does two-antenna float atan2 and three-rate auto-detection; with int8 phase input from the M7 both disappear.
- **Better:** gaps are handled from the sample index (exact line count across a drop); lines are rendered from fitted PLL positions, not from each line's own noisy edge (today `g_h[i]`).
- **Saved:** 17-21 ms of snapshot decode becomes ~0.1 ms per line. It also removes the V-sync-missing third (§5).
- **Effort:** M (3-5 days + replay harness). **Risk:** none to the goggles.
- **License:** SDRangel GPL-3.0+ and sigutils LGPL-3.0-only fragments can be ported with notices; kepyur is reimplemented from its description.

**T5. Own VIDEO0 hardware plane (`sdr_plane_out`) + GUI-hide lease.**
- **Sources:** natartos `dispout.c` `dispout_open`/`dispout_push`/`on_pop`/`dispout_qsync_off` and `hwdec.c` (FRM_* descriptor offsets, `duss_hal_mem_alloc(ion,&d[0x20],size,0x80,0,0)`; 0x80 is the alignment), @f51ba1d; tinkerglass `dispout.c` `dispout_open_pane`/`dispout_reset_stale_3d` and `core/display/display.c` (lease); natartos overlay PR #4 `fb_gui_hide`; msp-osd `dji_display.c` (independent confirmation of the HAL API).
- **Decision on process layout.** `s2_sdr_daemon` is freestanding (`-nostdlib -static`, raw syscalls, `s2_sdr_daemon.c` L1-21) and cannot dlopen `libduml_hal.so`.
  - The daemon keeps USB, tuning, scan, status and the decoder.
  - A new small NDK (bionic) process, `sdr_plane_out`, owns the plane.
  - They share a MAP_SHARED single-producer ring of finished lines in `/data/local/tmp/odji/`, with a futex wake (raw syscalls 98 and 222 in the daemon).
  - Why: this keeps the working control code untouched, a crash of either process does not take the other down, and the extra hop costs microseconds.
- **Plane steps** (from natartos):
  1. dlopen `libduml_hal.so`; `duss_hal_initialize`.
  2. `device_open`/`start` on `/dev/ion0`.
  3. Allocate 2-3 NV12 1440×1080 buffers, stride 1536 (must be 256-aligned), with `mem_alloc` + `mem_map`.
  4. Fill a 0x330-byte descriptor: fmt 2 at 0x28, pts at 0x30, w/h at 0x38/0x3c, stride at 0x40, UV offset at 0x60, planes = 2 at 0xb0.
  5. Fill UV with 0x80 once.
  6. `device_open("/dev/dji_display")`; `display_open`.
  7. `aquire_plane(disp, 6, &plane)` for plane 4.
  8. `plane_blending_set` (mandatory, or every frame is dropped silently), hoffset 240.
  9. `register_frame_cycle_callback(on_pop)`; `push_frame`.
- **Rendering rules:**
  - VIDEO0 has no scaler (`scale_set` → −1001), so we write luma at full size: each analog line becomes 1440 px (2× horizontal), 4-5 rows, offset by field parity (2.25 rows).
  - **Write only, never read** the uncached ION buffers (natartos measured reads at ~430 ms).
  - Writes are ~100 MB/s of NEON streaming stores (**computed**).
- **GUI hide:** inside `mod_sdr_view` (already in `dji_glasses`), set the GFX0 global alpha to 0 (or 96 to keep the OSD) while `sdr_plane_out` holds a `flock`. Restore when the lock disappears; require several free polls before unlinking a stale file (review note on PR #4).
- **Saved:** the file → poll → GUI → compositor hand-off (estimated 20-40 ms, plus the 0-50 ms poll) becomes a 45 µs push (**measured** by tinkerglass) plus the latch.
- **Picture:** native 1440×1080 4:3 instead of a 640×360 canvas scaled up.
- **Effort:** M (2-4 days). **Risk:** low-medium.
  - VIDEO0 belongs to `dji_media_server` in DJI live view, so acquire only in analog mode (acquire fails cleanly otherwise).
  - The plane is released on exit.
  - Check our firmware against the fw 01.00.1600 offsets by logging the first-frame descriptor.
- **License:** AGPL-3.0-or-later into our AGPL repo. Keep SPDX headers, credit zuim/grom-labs, pin the commits.

**T6. Queue discipline: one frame in flight, latest wins.**
- **Sources:** natartos `dispout.c` (FIFO depth 6, dropped frames not returned); PixelPilot_rk single-slot `video_fb_id`; eyepiece-pc (no queues anywhere).
- **Our code:** `sdr_plane_out` pushes only from or after `on_pop`. A newer buffer replaces an unclaimed one. Count −1001 errors, but do not read queue depth into them (tinkerglass: it is a generic rejection).
- **Tier 1 display mode:** a rolling push every refresh. The buffer holds every line decoded so far: the top from this field, the rest from the previous one. Alternate two buffers and copy only new lines.
- **Saved:** prevents up to ~50-60 ms of hidden queueing. Rolling push gives a display-added average of ~11 ms (1-21) against ~17-20 ms for whole-field pushes (**computed**).
- **Effort:** S. **Risk:** none.

**Expected after Tier 1:** receiver-added ≈ 2-3.5 ms pipeline + ~11 ms display ≈ **13-15 ms average** (estimate, §4).

### Tier 2: to 10 ms or less

**T7. Front-buffer line writes (beam racing at the free-running 100 Hz).**
- **Sources:**
  - natartos overlay `mod.c` `inject_thread_fn` proves the LCDC rescans memory on GFX0 without a new push.
  - msp-osd `dji_display_push_frame` (pushes once, then memcpy's into the pushed buffer).
  - fpvDROID and kepyur `front_buffer.h` (strips into the scanned buffer; idea).
  - RenderingX `FBRManager.cpp` (deadlines from vsync timestamps; LGPL-3.0).
  - RGBtoHDMI single-buffer mode; Carmack's "Latency mitigation strategies".
- **Our code:** `sdr_plane_out` pushes one buffer once and writes every new line into it, ahead of the estimated scan row (G3), with a `dsb st` per slice.
  - If VIDEO0 turns out to need a push to rescan, re-push the same buffer at each pop (check `repeat_th` and `/proc/display/plane`).
- **Saved:** display-added falls from ~11 ms average (rolling push) to ~5-6 ms average, 0-11 ms (**computed**: 1112 lines × 8.99 µs = 10.0 ms refresh).
- **Picture:** one tear line, moving at the 100 vs 59.94 Hz beat.
- **Effort:** S once T5 exists. **Risk:** low.
- **Proof needed:** VIDEO0 (NV12) rescanning is not yet proven; only GFX0 is.

**T8. Real-time scheduling, CPU pinning, mlock.**
- **Sources:** PixelPilot_rk `scheduling_helper.hpp` (SCHED_FIFO 30/40); RubyFPV `hardware_procs.cpp` (affinity).
- **Our code:** reader 45, decoder 44, plane writer 43, all below the USB IRQ thread at 50. Pin to CPU2-3. Optionally move the xHCI IRQ affinity to CPU3 at runtime. Read DJI's thread rtprio first, read-only.
- **Saved:** tail jitter (several ms at p99), not the mean.
- **Effort:** S. **Risk:** low-medium (starving stock threads; RT throttling stays on; runtime only).

**T9. Overlap DSP and USB on the M7 (only if G1 shows `DEV_WRITE` blocking).**
- **Sources:** HackRF `rx_mode`/`start_usb_if_possible` (u32 counters, slot ring); `usb_queue.c` (linked dTDs).
- **Our code:** split `run_iq_stream_ph` into a DSP loop that fills `slot[produced & 7]` and a USB loop that sends `slot[sent & 7]`. Spin, bounded by CYCCNT, instead of `VTASK_DELAY(1)`.
- **Saved:** 0.5-1 ms.
- **Effort:** M. **Risk:** low-medium (a second AP task, watchdog).

**Expected after Tier 2:** ≈ 2-3.5 ms + ~5-6 ms ≈ **7-9 ms average, about 14 ms worst** (estimate).

### Tier 3: toward 5 ms

**T10. Genlock with DJI's own vsync control.**
- **Sources:**
  - DJI `libOmxLiveDispSink.so` "Vsync Ctrl" (interface facts only). It imports `duss_hal_display_timing_set`, `_timing_set_sync`, `_wait_sync_signal`, `_register_vsync_callback` and `_timing_detail_get`. Its log messages show the mechanism: it stops the display vsync, waits a set delay and starts it again; it resets the vsync when the average phase passes a threshold; it maps the real source frame rate to a display timing.
  - tinkerglass `dispout.c` uses `timing_set` and recovers from stale timing.
  - The servo laws come from RGBtoHDMI `recalculate_hdmi_clock_line_locked_update` (average over 125 fields, lock window ±2 lines, step every 12 fields) and GBS-Control `framesync.h` `runVsync`/`vsyncPeriodAndPhase` (phase = (outStart − inStart) mod inPeriod; plausibility 47-86 Hz; two consistent measurements).
- **Our code:** `sdr_plane_out`, in three steps.
  1. Map VIC → Hz from `/proc/display/timing`. Do not assume 0x76d is a 2D PAL mode: tinkerglass uses 1901 = 0x76d as its 3D timing. Select a 60 Hz 2D timing if one exists; the Iris config `iris_cfg_seeya_fhd_60fps_video` exists in our DT.
  2. Reset the vsync phase so the panel scans row r about 1 ms after the decoder writes it. Add ~1 ms for `next-cfg-offset-to-vsync = <0x3e8>` (`fdt.dts` L4146/L4167) when push-based.
  3. Re-phase only when the average error exceeds 2 lines.
- The field start comes from the M7 sample clock (T2 header) mapped to E3T time (G3).
- **Better:** RGBtoHDMI changes the pixel clock and HDZero uses an FPGA. We need neither, because DJI ships the phase-reset mechanism on this exact LCDC → Iris → panel chain.
- **Saved:** display-added becomes ~1-2.5 ms, roughly constant, with a 60 Hz timing (**computed**: the scan speed then roughly matches the source line speed). That is about 3-4 ms average and ~8 ms worst-case saved against T7.
- **Picture:** no tear, no judder; each field shown exactly once at constant latency.
- **Effort:** M-L. **Risk:** medium.
  - It changes display timing at runtime. Always restore it on exit, on signals and in a crash handler (natartos `dispout_qsync_off` pattern); a reboot also clears it.
  - Never write Iris registers.
  - Avoid three `dji_glasses` crashes, which trigger safe mode.

**T11. Fallback genlock: qsync front-porch stretch.**
- **Sources:** natartos `duss_hal_display_qsync_set({vfp, enable})` (experimental; stock VFP 16); MiSTer ascal `o_vrr_sync` (the output waits in the front porch for the input frame).
- **Our code:** stretch VFP up to ~730 lines to reach 59.94 Hz on the 100 Hz timing, raising it gradually. Push once per field.
- **Saved:** display-added average ~3-5 ms (1.7-8.4) (**computed**).
- **Risk:** medium-high. The Iris DT says `pxlw,qsync-mode = <0x0>` (`fdt.dts` L5242 and 3 more), DJI production code does not use qsync, and nobody has published a result. Use only if T10 fails.

**T12. Check that the Iris and the OLED add no frame.**
- **Sources:** Iris5 kernel driver (GPL-2.0-only: ideas; PT/RFB/FRC modes; FRC uses frame memories); SeeYA SY072 spec (Normal/Rolling/Dimming emission modes; video mode only).
- **Our code:** none. A test:
  - push alternating black/white frames at the pop;
  - measure push-to-light at the top and bottom rows with the GoPro at 240 fps or a photodiode.
  - Expect top-row light ≈ VBP + a few rows after the pop (PT, rolling emission). A full extra refresh would mean a frame store or global emission, and then beam racing would gain nothing.
- Our DT sets `pxlw,iris-default-mode-pt` on all four Iris configs (L5235/5261/5287/5313), but no public source gives PT latency.
- **Saved:** 0, unless the test fails; then 10-17 ms is at stake and must be solved first.
- **Effort:** half a day. **Risk:** none.

**Expected after Tier 3:** ≈ 2-3.5 ms + 1-2.5 ms ≈ **3-6 ms receiver-added** (estimate).

### Q: picture quality (in parallel, offline first)

**Q1. Field parity per side of the V reference (hours).**
- **Bug:** `cvbs_snap.c` computes a single `lnfrac` (L436-453) and applies it on both sides of `vref` (L484). Lines before the first broad pulse get `+ field_lines` (262.5, L483), so their fraction is `lnfrac + 0.5`, and they round on x.5. That is the bottom of the previous field, in other words the lower half: exactly where defects are reported.
- **Fix:** subtract `lnfrac + 0.5` (mod 1) in the `vb < 0` branch, and compute `lnfrac` only from the `vb ≥ 0` lines.
- **Prior art:** kepyur `close_line` (`ph -= floor(ph + 0.25)`), sigutils `swap_field`, ld-decode `getLine0` parity vote. In streaming, T4 makes this exact.

**Q2. Per-lane DC and I/Q-imbalance correction.**
- **Sources:** libosmo-dsp `osmo_iqbal_fix`/`osmo_iqbal_estimate` (GPL-2.0-or-later, portable); textbook Gram-Schmidt; kepyur `combine.h` `kDcBlocks` (idea: block DC tracking).
- **Our code:** before `disc_mrc4`/`disc_stride4` (`cvbs_snap.c` L141-164), then on the M7 before the table lookup:
  - Q1′ = Q − ρI, then scale.
  - Streaming form: 3 accumulators with IIR α = 2⁻¹⁶ (~4 ms), estimated only on samples that are not clipped and not clicks.
  - DC is estimated on sync-tip windows, where the FM signal spins fast and averages out, instead of today's snapshot mean (L280-290). A non-zero mean of the signal itself, when it dwells near the carrier, can *inject* a spur.
- See §5 for why this targets the herringbone. **Effort:** hours to 1 day offline. **Risk:** none.

**Q3. Diversity by noise-metric selection, not power-weighted MRC.**
- **Sources:** kepyur `Combiner` (ideas: 1024-sample blocks, M2/M4 SNR, switch with 1.5 dB hysteresis); expired US5818543 (noise band above video), US6441847 (fewest spikes per line), US5335010 (quality in blanking).
- **Our code:** today the per-snapshot DIV (`cvbs_snap.c` L292-301) decides once per snapshot.
- **Streaming form:** the M7 probes the unselected lane sparsely and reports the noise in the 4.4-5.3 MHz band of the discriminator output (between video and the 5.5 MHz audio subcarrier) plus the clip count per lane. The E3T switches lanes only at a line boundary, with 1.5 dB hysteresis.
- **Why not MRC:**
  - kepyur **measured** best-antenna ≈ combined (584 vs 585 frames) at 3.6× less CPU.
  - Plain MRC put the herringbone on screen when one chain was distorted (`b5_0c`).
  - US9813659B1 claim 1 is broad.
  - MRC returns only after Q2 fixes the per-chain scale mismatch and a legal check is done.
- **Better:** a sparse probe on the M7 gives antenna choice without streaming both antennas (Visor advertises selection, not combining).

**Q4. Clicks and dropouts.**
- **Sources:** C5VRX (asymmetric window, partial step; idea); ld-decode `demodblock` clamp and `build_errlist`; vhs-decode `detect_dropouts_rf` (0.18/1.25, merge, min length); ld-dropout-correct `findReplacementLine`/`correctDropOut` (span-only copy from the nearest line without an overlapping dropout).
- **Our code:** replace the fixed |d| > 2.6 rad clamp (`cvbs_snap.c` L310-320) with:
  - a window from the tracked levels, [tip − 0.35·depth, white + 0.35·depth];
  - linear interpolation across 1-4 sample spans;
  - for rejected lines (L500-503), conceal only the span from the line above instead of dropping the row.
- **Picture:** fewer sparkles, fewer stale rows. **Latency:** +0 to 0.064 ms.

**Q5. Luma FIR.**
- **Source:** arithmetic in the tbc lane. Today's 2-tap boxcar + comb (`cvbs_snap.c` L456) passes a 6.5 MHz audio subcarrier at ~22 %.
- **Fix:** a 15-31-tap FIR with a stop band at 5.5-6.5 MHz. First measure which subcarrier the VTX uses on `b4_*.iq`.
- **Latency:** +0.5-1 µs.

**Q6. Line hold for weak signals.**
- **Source:** kepyur `LineHold`/`Fold` (ideas: a 64-line leaky fold of the sync path, steer 1/16).
- **Where:** in `cvbs_stream.c`, after T4 works.
- **Picture:** range. kepyur **measured** 84.9 % of lines locked at 2 dB CNR at 40 MS/s; the scale differs at our 15.36 MS/s.

**Q7. Gain.**
- **Sources:** C5VRX (gain writes cost picture: keep them rare); OpenDJI (manual gain lock via `g_link_ctx`, untested).
- **Our code:** never change gain per snapshot or chunk. Test a fixed lower gain at close range during an RF window.

**Q8. Weave both fields** (HDZero analog path idea, plus parity from T4).
- Write field 2 at a +2.25-row offset (already planned in T5); motion-adaptive weave later.

**Q9. Content guard for pair mode.**
- **Our code:** `cvbs_snap_find_run` (L552-592) accepts any pair block outside the hard-coded window (L579). Add a check per 4 KiB block: discriminator variance ≈ 4× higher, or an H period of 488 samples, marks foreign 7.68 MS/s dual-lane data.

**Q10. atan coefficients.** *(Resolved: replaced with our own minimax fit, `demod/cvbs_snap/tools/atan_fit.py`, in `cvbs_snap.c` by `1aa4056`, and later in `docs/latency/tools/sline.c`.)*
- `cvbs_snap.c` L39-52 `f_atan2` uses exactly kepyur's GPL-2.0 `atan2_bf` coefficients. The constants are low risk, but we could not confirm a public origin, so replace them with our own minimax fit or the `fm_mrc_lut.h` table.

### F: fallbacks (only if a gate fails)

**F1. Cross-snapshot field flywheel**, if streaming slips by more than a week.
- **Sources:** sigutils/SDRangel free-running counters (portable); ld-decode `FieldAnchor`; vhs-decode `get_line0_fallback`.
- **Our code:**
  - At each snapshot cut, the AP returns the RXDFE write pointer and the DWT cycles. `XTASK_GET_TICK` at 1 ms = 16 lines is too coarse.
  - The daemon computes the absolute sample index of the snapshot start.
  - `cvbs_snap` keeps `abs_vref` and the field period; when `nv == 0` (L430) it sets `vref = abs_vref + n·field − abs_start` instead of returning 0.
  - Drift: ≤ 50 ppm ≈ ≤ 0.1 line over 120 ms.
- **Saved:** ~30-40 ms of average update interval on today's loop.

**F2. Packed 4-6-bit block-floating I/Q** (C5VRX ledger; dump978 table idea).
- Use this if the M7 can read but not demodulate fast enough. One antenna at 6 bits is ~23 MB/s, near the measured USB ceiling.
- Re-quantise the recorded captures offline first and measure video SNR.

**F3. Raw zero-copy + NEON demodulation on the E3T** (FX3-style auto-DMA; VOLK `_neonv8` atan2, LGPL-3.0+).
- Needs about 61-123 MB/s through DWC3 with several TRBs queued; today's blocking `DEV_WRITE` gives 15.8-25.5 MB/s.
- Risk is high, because the DWC3 is shared with stock interfaces.

**F (M7 reads).** If G1 shows bursts are too slow, mark the relocated ring write-through cacheable in a free MPU region and invalidate (DCIMVAC) per 32-byte line before reading. Never enable the D-cache globally. Next would be DMA into DTCM through the AHBS port; that is a research item and can hang the AP until reboot.

### Do not do (dead ends confirmed by lanes and verifiers)

- **Do not** use a PLL FM demodulator at 15.36 MS/s (fpv-drone-analog-rs `DESIGN.md`).
- **Do not** decimate I/Q before the discriminator.
- **Do not** use whole-frame or codec paths (juliensnz 46.6 ms; OpenHD ~100-125 ms).
- **Do not** use 64-256 KiB transfers (8.5-55 ms each at our rates).
- **Do not** run an unlocked 60 Hz panel (it averages worse than 100 Hz).
- **Do not** enlarge the snapshot ring to a full field (it does not fit above the foreign window).
- **Do not** copy GPL-2.0-only code.
- **Do not** take the "snapshot ≥ 266k samples" fix: the usable run is at most ~12 ms, so a snapshot cannot be that long (verifier).
- **Do not** treat the "−1001 = queue full" reading as fact.
- Herringbone theory H2, "foreign window overwrites lane b", is mostly ruled out, because `find_run` already excludes that window.

---

## 4. Latency budget for the target design (RF → photon, same screen row)

The camera is not ours, so it is excluded here and measured separately (step 9). A row is defined as one analog line, and the clock starts when that line's sync edge is on air.

| # | Stage | Today | Tier 1 (stream + plane, rolling push) | Tier 2 (front buffer, 100 Hz) | Tier 3 (genlock) | Label / source |
|---|---|---|---|---|---|---|
| 1 | VTX modulation + air | ~0 | ~0 | ~0 | ~0 | physics (µs) |
| 2 | RF front end + RXDFE decimation filters | < 0.01 | < 0.01 | < 0.01 | < 0.01 | estimate |
| 3 | RXDFE DMA granularity (data visible to the M7) | in the 90 ms below | 0-1 (avg 0.5) | same | same | estimate from 122,880 B = 1 ms subframe (`s2_ap_hook.c` L275); measure in G1 |
| 4 | M7 read + discriminator + pack, per chunk | — | ~0.3-1 | same | same | estimate; must be < 1 ms per 1 ms chunk; DWT in G1/T2 |
| 5 | USB 3 transfer, ~16 KiB | 2 MB snapshot ≈ 90 | 0.1-0.6 | same | same | today **measured**; target estimate (≤ 1 ms bound from the measured 15.8-25.5 MB/s) |
| 6 | xHCI interrupt + reaper wake | — | 0.05-0.2 | same | same | Linux 5.4 xhci-plat.c imod 40 µs + PREEMPT_RT estimate |
| 7 | Decode | 17-21 per snapshot | 0.2-0.6 per chunk (~0.07 per line) | same | same | today **measured**; target estimate (gate ≤ 40 ns per sample) |
| 8 | Hand-off to the plane buffer | file + poll 0-50 + GUI/compositor (est. 10-20) | 0.01-0.05 | same | same | poll from `sdrview_thread.asm`; target from tinkerglass **measured** 4 µs sync / 45 µs push |
| 9 | Wait until the panel scans that row | 0-10 + queueing | avg ~11 (1-21) | avg ~5-6 (0-11) | ~1-2.5 constant (+ ≤ 1 latch offset if push-based) | **computed**: 1112 lines × 8.99 µs = 10.0 ms at 100.08 Hz; 59.94 Hz field |
| 10 | Pixelworks Iris (PT) | ? | ~0 (line buffer, assumed) | same | same | DT `iris-default-mode-pt`; unverified (T12) |
| 11 | OLED emission | ? | < 1 if rolling | same | same | unverified (T12) |
| | **Pipeline 1-8** | | **~2-3.5** | **~2-3.5** | **~2-3.5** | estimate |
| | **Receiver-added total** | **≥ 110-140** (+ poll 0-50, which may not be in that figure; ~5 updates/s; 1/3 of snapshots not placed) | **~13-15 avg** | **~7-9 avg, ~14 worst** | **~3-6** | estimate |

**How this maps to the owner's goals.**

- **Same-row glass-to-glass** = camera pixel latency + receiver-added. With Tier 3, the ≤10 ms goal holds as long as the camera adds ≤ 4-7 ms, and the 5 ms ideal is met only if the camera adds ~0-2 ms. HDZero's analytic analog pixel latency is ~2 ms.
- **The 20 ms ceiling** is met after Tier 1 even on a worst-case row.
- **Oscar Liang's method** (LED on → first visible change in a 240 fps video, averaged) also includes the camera's exposure and readout position. By that method a native analog goggle measures ~20 ms, so we will report three numbers:
  1. same-row first light;
  2. Oscar-method average, for comparison with Visor (~20 ms);
  3. receiver-added, from the G3 per-line age plus T12.

---

## 5. Herringbone and missing V-sync

### Where the herringbone investigation stands

This is from `demod/cvbs_snap/HERRINGBONE-2026-12-08.md`, agreed in `docs/latency/DECISIONS.md`.

**Refuted as the main cause:**

- stale rows;
- digital clipping (clipping a clean capture 60× harder adds no texture);
- decoder artefacts, which explain about 7 %.

**What the evidence points to:**

- The texture is a 0.55-1.14 MHz beat already present at the discriminator input.
- 96.7 % of textured lines show per-line I/Q improperness ρ > 0.1, against 20 % of clean lines.
- The two RX chains have different discriminator scales: sync height 0.98 vs 0.60 rad/sample on `t_a0c`.
- The texture also appeared on an old single-antenna 0x04 canvas.
- Per-snapshot DIV cut `b5_0c` from 34.8 % textured rows to 3.3 %. Per-line switching made rows jump in brightness because of the scale mismatch.

### What prior art adds, in test order

All of these run offline on recorded data:

- `<captures>/herring/hypB/fix/t_a0c.iq`
- `<captures>/p15-live/iq/b4_0c.iq`, `b5_0c.iq` (pairs), `b4_0{1,2,4,8}.iq`, `s4_1.iq` (single)
- `<captures>/p15-live/live3/pair_{1,2,3}.iq`

The metric is the existing texture score, `demod/cvbs_snap/tools/score.py` (share of row AC power at 5-16 px periods, threshold = p99 of a clean single-antenna field).

1. **Same capture, three decodes.** Decode lane A, lane B and MRC from the same pair capture with identical row placement. Log per lane: DC, gain imbalance, phase imbalance asin(E[IQ]/√(E[I²]E[Q²])), clip fraction (|x| ≥ 2040), and per line rms(wrap(dₐ − d_b)). (Tbc lane; US5818543 noise band.)
2. **DC estimator.** Snapshot mean (today) against a mean over sync-tip windows against a long IIR.
   - Signature of a DC/LO spur: a beat at f_inst (pitch follows brightness).
   - Signature of an image from I/Q imbalance: ripple at 2·f_inst.
   - The 0.55-1.14 MHz beat fits either, at luma levels near the carrier centre, which is also where ρ per line is naturally high. So check ρ against luma level before blaming imbalance.
3. **Single-tap Gram-Schmidt I/Q correction per lane** (libosmo-dsp model I′ = I(1+mag), Q′ = Q + phase·I). Pass: texture at or below the clean single-antenna p99 in MRC on `t_a0c` and `b5_0c`, *and* per-lane sync heights within 10 % of each other.
4. **Multi-tap widely-linear compensator** (3-7 conjugate taps), only if step 3 helps partly, which would mean the imbalance is frequency-dependent.
5. **Gain state.** One verifier kept open that textured captures sit 2-6 dB higher digitally (an RF gain state with broken quadrature). In an RF window, compare texture at a fixed lower gain (Q7) and at a realistic −55 to −75 dBm.
6. **Combiner.** Once 2-4 make the chains match, retry per-line or per-block **selection** by noise band (Q3). Make selection, not MRC, the default (patent and evidence); today's snapshot decoder still defaults to MRC with a one-antenna fallback (`CVBS_SNAP_LANE_DIV`).
7. **Housekeeping:**
   - Q1 parity per side (the lower-half x.5 rounding; not MRC-specific, but it lands where the defect is reported).
   - Q9 guard against foreign pair-mode blocks.
   - Check OpenDJI's "bw=4 two-antenna duplicates each sample across two beats" with `<captures>/p15-live/iq/dupmap.py` (step[2k] == step[2k+1]). The layout check in the herringbone doc already confirmed `[Ia,Qa,Ib,Qb]`.

The streaming design must not bake the defect into the M7: ship single-lane plus selection first, and port Q2 to the M7 (~6 instructions per antenna per step) only after it wins offline.

### Missing V-sync (about 1/3 of snapshots)

**Cause: geometry, confirmed by three lanes and both verifiers.**

- The contiguous run after the foreign window is 0x148000 B = 167,936 steps = 10.93 ms. Even joined across the ring wrap it is ≤ ~12 ms.
- P(the run contains the ~0.19 ms broad-pulse group of a 16.68 ms field) = (10.93 − 0.19) / 16.68 ≈ 0.64, so ~36 % of snapshots miss it. That matches what we observe.

**Fixes from prior art:**

- **(a) Streaming (T4).** The vertical position comes from a free-running 262/263-line counter plus a V detector that runs per line on half-line windows (SDRangel, sigutils). Once locked, a missing V-sync costs nothing. Clicks that split a broad pulse no longer defeat `classify()`'s ≥ 18 µs run test (`cvbs_snap.c` L223), because the decision uses window means (kepyur `VertSync`, SDRangel).
- **(b) Interim:** F1 (cross-snapshot flywheel on an absolute sample index).
- **Refuted fixes:** "longer snapshots" and "a bigger ring above the window" (they do not fit).

---

## 6. Implementation plan (ordered; each step has its proof)

**What stays volatile and reversible throughout:**

- The AP hook lives only in ITCM/RAM; a reboot clears it, and it is receive-only.
- All E3T binaries live in `/data/local/tmp/odji/`.
- The plane is released on process exit.
- The GUI-hide lease restores the GUI by itself.
- Display timing and phase are restored on exit, on signals, in a crash handler and by reboot.
- No `/system` writes, no Iris register writes, no persistent configuration.

**Who does what:** live steps run on the tester laptop by the tester agent through its git-mail queue. Steps that need RF are batched into **drone windows**: the binary and script are ready first, everything is captured in one batch, then the owner is told to switch the drone off.

**Step 1 — offline, now (no goggles). Q1, Q9, the herringbone battery (§5, items 1-4) and Q5.**
- **Proof:** on the recorded captures:
  - the fraction histogram of `vb < 0` lines clusters at 0, not 0.5;
  - the bottom-half texture score drops;
  - Q9 accepts 0 foreign blocks;
  - a herringbone pass or fail per item, with numbers written to `docs/latency/DECISIONS.md`;
  - the audio subcarrier frequency is identified.

**Step 2 — offline. The M7 kernel on the host, plus `cvbs_stream.c` with a replay harness.**
- Run `fm_mrc_lut.h` `fmk_one_block()` on the recorded I/Q to produce exactly the int8 bytes the M7 will send.
- Write `test_cvbs_stream.c`, which feeds 15,360-sample chunks.
- Long-run inputs:
  - `<captures>/p15-live/iq/ap8_0{1,4}.s8` (on-AP S8 output, 2 MiB each; may contain lap gaps);
  - our own synthetic NTSC FM generator with injected gaps, clicks and deleted V pulses.
- **Proof:**
  - on snapshot data, the same rows as `cvbs_snap` (PSNR ≥ 35 dB, single lane);
  - on synthetic data with 1/3 of V pulses deleted, 100 % of fields placed;
  - after a gap given by the sample index, the line count is still exact.

**Step 3 — live, no RF, no owner. G1 M7 benchmarks.**
- **Proof:** a table of
  - M7 clock;
  - read rate for LDR/LDRD/LDM;
  - `DEV_WRITE` µs for 1-64 KiB;
  - write-pointer granularity;
  - CCR/MPU dump.
- **Decision rule:** if bursts reach ≥ 16 M words/s and a 16 KiB `DEV_WRITE` takes ≤ 0.3 ms, T2 goes ahead as specified. Otherwise go through §F (M7 reads), then F2.

**Step 4 — live, no RF. G2 ring move + T2 `CMD_IQ_STREAM_PH`.**
- Stream 60 s of noise to a file with `s2_usb3_ctl`.
- **Proof:**
  - 0 seq or sample-index gaps;
  - ≥ 15.4 MB/s;
  - M7 cycles per sample in the header ≤ 80 % of the budget;
  - a bench sub-mode runs the kernel on a test vector in RAM and its output is bit-exact against the host;
  - 0 foreign-signature blocks with stock activity running.

**Step 5 — live, no RF. T3 async reader + T4 decoder in the daemon + T8 RT settings.**
- Feed the step-2 replay vector through the daemon's test mode.
- **Proof:**
  - decoder ≥ 2× real time on one A55 core;
  - reader p99 wake ≤ 0.3 ms;
  - no URB starvation over 10 min.

**Step 6 — live, no RF. T5 `sdr_plane_out` with a test pattern, then T6 and T7.**
- **Proof:**
  - `/proc/display/plane` shows our plane;
  - `echo dumpframe,vop=0,plane=4,num=1,path=/<tmpfs>/x.bin > /proc/display/testcmd` matches the pattern;
  - after `kill -9` the GUI returns and the plane is released;
  - **front-buffer test:** push once, keep moving a bar; two dumps taken 20 ms apart differ, and the GoPro sees the bar move;
  - pop period 9.99 ms with logged jitter.

**Step 7 — live, drone window #1 (the owner powers the drone; batch script). Tiers 1+2 end to end.**
- **Proof (log):**
  - per-line age p50/p95 (G3);
  - fields per second (target 59.94);
  - texture score: selection vs single vs MRC;
  - texture at the stock gain vs a fixed lower gain (Q7);
  - close vs far.
- **Record:** 60 s of continuous int8 stream plus 20 pair snapshots, to become the long-run offline test set.

**Step 8 — live, no RF. T12 Iris/OLED check, then T10 genlock against a software 59.94 Hz reference.**
- **Proof:**
  - VIC → Hz map;
  - a 60 Hz 2D timing applied and restored cleanly (also after a forced crash);
  - pop phase against the reference stable within ±0.2 ms for 10 min;
  - no blanking or flicker on the GoPro;
  - T11 only if T10 fails.

**Step 9 — drone window #2 + the owner's single measurement session. Genlocked end to end + glass-to-glass.**
- **Rig:** GoPro HERO13 at 240 fps, or a G2GDelay clone (BSD-3: MCU LED with random phase + phototransistor on the eyepiece, 2 kHz). The LED sits in front of the drone camera; the eyepiece and the LED are both in view.
- **Reference:** if available, the same camera into a native analog receiver or monitor gives the camera floor.
- **Second method:** the juliensnz closed loop, as many samples in the same sitting. `sdr_plane_out` flips a patch black/white after a random 0-16.7 ms delay; the drone camera, held against one eyepiece, sees it, and the decoder detects the 60 % crossing.
- **Report:** same-row first light, the Oscar-method average and receiver-added.
- If the owner wants only one session in total, hold step 7 until step 8 is done and run 7 + 9 together. The cost is 1-2 days less early feedback.

**Needs the owner's hands:** powering the drone in the drone windows, and the single glass-to-glass session (§9). Nothing else: no logins, no settings, no cable changes.

---

## 7. Licensing and attribution

Our repo is AGPL-3.0. "Port" means code may be copied or adapted, keeping the original notices plus a `THIRD_PARTY.md` entry. "Ideas" means reimplement from a description only.

| Class | Projects | Action |
|---|---|---|
| **Port (same license)** | natartos (AGPL-3.0-or-later; PR branches: pin f51ba1d and 1229cb2; `overlay/mod.c` has no SPDX, repo LICENSE applies), tinkerglass, eyepiece-pc, juliensnz Swift parts, E420Z (AGPL-3.0) | Keep SPDX headers; credit zuim / grom-labs / tinkerglass-org; list commits in `THIRD_PARTY.md` |
| **Port, with a section 7(b) term** | toolya (AGPL-3.0 + visible "toolya — https://toolya.dev" attribution) | Only if we port toolya code (not planned) |
| **Port (GPLv3 family, compatible via AGPLv3 §13)** | SDRangel (GPL-3.0-or-later), sigutils `tvproc.c` (**LGPL-3.0-only**), SDR++ (GPL-3.0), C5VRX (**GPL-3.0-only**: derived parts keep -only terms), ld-decode / ld-dropout-correct / vhs-decode (GPL-3.0), fpv-drone-analog-rs (GPL-3.0), RGBtoHDMI, OSSC, GBS-Control, MiSTer Main, PixelPilot_rk, wfb-ng, QOpenHD, msp-osd (GPL-3.0; the GitHub API does not say "only" or "or-later": keep notices), RenderingX (LGPL-3.0), VOLK (LGPL-3.0-or-later), GNU Radio (GPL-3.0-or-later) | Keep notices and file headers |
| **Port (GPL-2.0-or-later, used under GPL-3.0)** | librtlsdr, HackRF firmware, dump978, libosmo-dsp | Keep notices |
| **Port (permissive)** | OpenDJI (MIT), HDZero firmware (MIT), liquid-dsp (MIT), rx5808 (MIT), hx-esp32 (MIT), OpenIPC latency-probe (MIT), suhocki **scripts only** (MIT; its binaries are AGPL), libhackrf / libairspy (BSD-3), G2GDelay (BSD-3: reproduce the TUM copyright exactly; ignore the stray "ANU"), LimeSuite / CMSIS-DSP (Apache-2.0) | Keep copyright and license text |
| **Ideas only (GPL-2.0-only or other incompatible terms)** | kepyur, fpvDROID, PlayRX, FPV-PitScope, wifi-sdr / devourer, juliensnz `kepyur-macos.patch`, Pixelworks Iris5 kernel driver, Groovy_MiSTer, EZ-WifiBroadcast, WinUAE (GPL-2.0); RubyFPV (custom licence, military-use ban); PySDR (CC BY-NC-SA 4.0) | Reimplement from the description; never paste code. Our old `f_atan2` coefficients equalled kepyur's `atan2_bf`; they were replaced with our own fit (Q10, `1aa4056`) |
| **Care** | MiSTer `ascal.vhd` (informal "freely distributed and used for any purpose" notice) | Ideas fine; ask before copying code |
| **Facts only** | ggurov and wdunn001 repos (no license); DJI binaries (`libOmxLiveDispSink`, `libduml_hal`, `test_disp`): function names and observed behaviour for interoperability; natartos' descriptor offsets were themselves inferred from `test_disp` | No code copied from DJI binaries |
| **Closed** | Visor, rapidFIRE, TBS Fusion, ClearView | Public numbers only |
| **Patents** | US9813659B1 (Performance Drone Works, active, est. to 2036-05-22): claim 1 covers signal-strength-weighted mixing of synchronised signals from several receivers. Expired and free to use: US5335010, US5818543 (lapsed 2006), US6441847 (expired 2018), US5402451 | Default to selection diversity (the streaming path is designed for it; today's snapshot decoder still defaults to power-weighted MRC with a one-antenna fallback). Get a legal check before shipping or advertising power-weighted MRC (`disc_mrc4`, M7 LUT-MRC). Not legal advice |

Our own new code is AGPL-3.0, written clean-room: `fm_mrc_lut.h`, `cvbs_stream.c`, `sdr_plane_out`, the AP stream command, and the instrumentation.

---

**One-line decision for the lead:**
- **Build order:** G1 → G2 → T2 + T3 + T4 → T5 + T6 → T7 → T12 → T10, with T1 as a few hours' interim.
- **Start now, offline:** Q1, Q2 and Q9.
- **Diversity:** selection, not MRC, for the streaming path. Today's snapshot default (`CVBS_SNAP_LANE_DIV`) is still MRC with a one-antenna fallback.
- **Owner's hands:** only for drone windows and one glass-to-glass session.
