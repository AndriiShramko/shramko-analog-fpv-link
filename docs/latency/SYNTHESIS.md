# Analog 5.8 GHz on DJI Goggles 3: synthesis and the plan to ≤10 ms

Date: 2026-12-09. Author: Qwen (Herdr PC).

This is the one-page synthesis the owner asked for. It does not replace the two
detailed documents; it ties them together into a single actionable plan and states
what we add or fix on top of them. Read for the sources and the per-stage numbers:
[PRIOR-ART.md](PRIOR-ART.md) (who solved each piece of the chain, in the open) and
[LATENCY-HUNT.md](LATENCY-HUNT.md) (the measured/computed budget and the three
experiments). Decisions live in [DECISIONS.md](DECISIONS.md).

Tags: **M** measured on our Goggles 3 · **C** computed from code or device-tree
constants · **E** estimate or model · **P** public measurement. All times in ms.

## Кратко для Андрея

Готового открытого решения «аналог 5.8 ГГц через внутреннее радио Goggles 3 с малой
задержкой» нет — только закрытый платный Visor (~20 мс в среднем по замеру Oscar
Liang). Но **каждый кусок цепочки уже решён в открытых проектах**, и большую часть
кода лицензия позволяет перенести.

Наши сегодняшние ~215–340 мс — это не медленная математика, а три структурных
выбора: мы делаем **снимки** вместо потока; картинка идёт **через файл и опрос раз в
50 мс** вместо своего аппаратного слоя экрана; экран **не синхронизирован** с полем
видео.

Все низкоресурсные системыFollowers три правила: **поток, а не снимки**; **писать
строки в буфер, который экран сейчас сканирует**; **привязать экран к источнику**.

Честный потолок: NTSC-камера сама сэмплирует поле раз в 16.7 мс (в среднем +8.3 мс),
поэтому **G2G mean < 10 мс с NTSC-камерой недостижим** в принципе. Но **pixel
latency ≤ 10 мс (worst) и G2G min ~3–4 мс достижимы** (Tier 10), а 5 мс — только как
pixel latency ≤ 5 и G2G min ~3 (Tier 5,需 идеальная камера и genlock).

План до ≤10 мс — четыре шага (ниже, §4): M7-бенчмарки → перенос stream-ring →
потоковый дискриминатор на M7 + async USB + потоковый NTSC-декодер на A55 → свой
VIDEO0 plane + запись в показываемый буфер → genlock. От Андрея нужны только: дрон в
сводных окнах и один сеанс замера glass-to-glass.

## 1. Who has already solved each piece of the chain (open-source findings)

Full survey with licences and numbers: [PRIOR-ART.md](PRIOR-ART.md) §2. The short
version — nobody open-sourced this exact chain, but every piece exists:

| Piece of the chain | Who solved it (open) | Licence | What we take |
|---|---|---|---|
| Own hardware display plane on Goggles 3 (VIDEO0, bypass GUI+compositor) | natartos Eyepiece PR #5, tinkerglass `pcdisplay_bridge` | AGPL-3.0-or-later | plane code, `timing_set`, GUI-hide lease; tinkerglass **measured** 6.5 ms p50 capture-to-submit, push call 45 µs |
| Streaming analog decoder that draws lines as they arrive | fpvDROID / kepyur (ideas), SDRangel ATV, sigutils `tvproc`, SDR++ `atv_decoder` | GPL-2.0 / GPL-3.0 / LGPL-3.0 | H-PLL + V-detection + line-locked resampler; fpvDROID **measured** 13 ms first change, 5 ms front-buffer app readout |
| Locking the display to the source | RGBtoHDMI, OSSC, MiSTer `vsync_adjust=2`, GBS-Control; **DJI's own "Vsync Ctrl"** in `libOmxLiveDispSink.so` on our goggles | GPL-3.0 / proprietary-interface | RGBtoHDMI **measured** 3.6 ms input-to-output; DJI Vsync Ctrl is our genlock route |
| Low-latency transport (small chunks, async, sample counters) | HackRF (16 KiB), LimeSuite (4 KiB + 64-bit counter), librtlsdr (async URBs), wifi-sdr | GPL-2.0 / BSD-3 / Apache-2.0 | small chunks + counter rings; HackRF **computed** 0.41 ms per 16 KiB at 40 MB/s |
| FM discriminator without division | dump978 `iqphase[65536]` table | GPL-2.0-or-later | basis of our clean-room `prior-art/kernel/fm_mrc_lut.h` (CLZ + 2-D atan LUT, no divide) |
| Refresh follows the source, video never enters SoC memory | HDZero goggle (FPGA, closed) | MIT firmware | the principle; HDZero analog pixel **analytic** ≈ 2 ms |

The bar to beat: **Visor Analog** (closed, paid) ≈ 20 ms average on Goggles 3
(Oscar Liang, 240 fps LED). The same method gives ≈ 20 ms for a native analog goggle
and for DJI O4 race mode — so the Goggles 3 display path itself is not slow; our
software is.

## 2. What we add or fix in our solution (beyond the sources)

These are the places we go beyond what any single source does:

1. **A sample clock in every chunk.** The RF sample clock travels as an absolute 64-bit
   sample index in each chunk header (plus RXDFE write pointer and DWT cycles). This
   gives exact line ages, seamless gap handling and an exact field phase for genlock.
   kepyur re-phases blindly after a drop; wifi-sdr has only a per-bank seq.
2. **Genlock with no new clock hardware.** We use DJI's own vsync-reset API
   (`output_ctrl` / `timing_set_sync` in `libOmxLiveDispSink.so`); RGBtoHDMI uses the
   pixel clock, HDZero an FPGA.
3. **Lines, not frames.** We write each decoded line as it arrives, where natartos
   Eyepiece pushes whole frames.
4. **Cheaper, patent-safe diversity.** One antenna per block on the M7 (CLZ + 2-D atan
   LUT), not power-weighted MRC — because US9813659B1 (Performance Drone Works, active
   to 2036) claims signal-strength-weighted mixing. See [DECISIONS.md](DECISIONS.md).
5. **The herringbone fix is radio-side, not render-side.** Three refuted hypotheses
   (stale rows, digital clipping, render bug); the cause is a 0.55–1.14 MHz beat in the
   discriminator input tied to per-line I/Q improperness. Next: per-antenna I/Q and DC
   correction, tested offline on the five recordings in `demod/data/`.

## 3. Latency breakdown (why today is 215–340 ms, and where the ms go)

Full per-stage table: [LATENCY-HUNT.md](LATENCY-HUNT.md) §1. The structure:

- **G2G = pixel latency + the camera's field-sampling wait.** For NTSC the camera
  samples each scene point once per 16.68 ms field, so the wait is 0–16.7 ms, mean
  8.3 ms. This is physics; no receiver can remove it.
- **Today (snapshot path):** the dominant terms are the capture-window wait (90–160 ms
  mean, tail > 500), the USB+xHCI round trip (≈ 74–90 ms per 2 MB snapshot), the E3T
  block decode (17–21 ms) and the display hand-off through a file with a 50 ms poll
  (31–75 ms, worst ≈ 110). That is how a path that "works" lands at 215–340 ms mean.
- **The limit is the AP side, not USB 3.0.** The link is up at 5000 Mbps, but the M7
  copy and USB-request handling cap us at ≈ 25.5 MB/s (RAW) and 4.1 MB/s (on-AP FM-S8).
  A continuous stream needs 122.88 MB/s raw ring, or 7.7 MB/s int8 phase at 7.68 MS/s.

The physical floor with a zero-latency receiver and a good no-buffer camera: G2G min
2.3 / mean 10.6 / p99 18.8 (Monte-Carlo). So **≤20 ms G2G mean is reachable; <10 ms
G2G mean is not** with an NTSC camera; **pixel latency ≤10 worst and G2G min ~3–4 are**.

## 4. Step-by-step plan to ≤10 ms

Build order (each step is gated by a measurement; see [LATENCY-HUNT.md](LATENCY-HUNT.md)
§2 ranked cuts and §4 experiments). Every step is volatile — a power cycle restores
stock; nothing writes `/system`.

1. **Gates (Exp 1 + Exp 2, no drone).** M7 microbenchmarks with the DWT cycle counter
   (CCR, MPU regions, RXDFE write-pointer granularity) and one AP bench hook build
   (BENCH_TX2, WRPTR_TRACE, DSP_BENCH). This decides whether streaming design S1
   (zero-copy pair-mask firehose, ≥130 MB/s) or S2 (on-AP MRC discriminator, ≤35 ns per
   input step) is alive. **If neither passes, nothing below ≈150 ms is possible.**
2. **Continuous stream, never snapshot.** New `CMD_IQ_STREAM_PH` on the M7: one endless
   command, fixed-size packets, a 32-byte header with the absolute sample index, async
   URBs of exactly the packet size. Removes the ~90 ms capture and the ~5/s cadence.
3. **Streaming NTSC decoder on the A55 + our own VIDEO0 plane.** A streaming line
   decoder (H-PLL with flywheel, ≤40 ns/sample, NEON) that emits each line as it
   arrives; a small `sdr_plane_out` process writes those lines into the VIDEO0 hardware
   plane (the natartos/tinkerglass method) and into the buffer being scanned (front
   buffer, push once, no flips). This is the step that takes the receiver to ~7–9 ms.
4. **Genlock.** Lock vop0 to the camera's 59.94 Hz fields with DJI's own Vsync Ctrl
   (`output_ctrl` / `timing_set_sync`), with a watchdog that always restores vsync.
   This takes the receiver to ~3–6 ms and makes G2G min ~3–4 ms reachable.

The receiver-added latency after each tier (PRIOR-ART.md §1): Tier 1 ~13–15 ms,
front-buffer writes ~7–9 ms, genlock ~3–6 ms.

**What we need from Andrii (the only hardware asks):** a drone powered during the
window windows, and one glass-to-glass measurement session (LED in front of the drone
camera, a 240 fps camera on the eyepiece). Everything else is local or on the tester
laptop.