# Analog video decode + display — ecosystem comparison, 2026-12-12

> `ecoscan-decode-compare`. Author: `andriishramko-fpv` (Qwen, Herdr PC) for Andrei, 12.12.2026.
> Consolidates and extends two existing analyses —
> [ECOSYSTEM-DEEPDIVE-1211.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/latency/ECOSYSTEM-DEEPDIVE-1211.md)
> (source-level **decode** study: AnalG3N v9.2.0 / free-visor v2.6 / djAI / OpenDJI vs ours + proposals M1–M8)
> and the daily ecosystem scan ([ECOSYSTEM-SCAN-2026-12-11.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/latency/ECOSYSTEM-SCAN-2026-12-11.md); its 12-12
> update — pdrohm/goggles3-analog-sdr, OpenGoggles, fresh star counts — is folded into §1 and §5 below) —
> into the one table Andrei asked for: the full chain **reception → demodulation → colour/chroma →
> synchronization → picture output** for every project, point-by-point against ours.
> Scope: analog NTSC/PAL received by the goggles' own Sparrow2 radio, picture on the goggles' own screen.
> Ours: `shramko-analog-fpv-link` (AGPL-3.0-or-later). Licence direction for every borrow is in §5.

## 1. The full chain, one table

| Project (licence) | Reception | Demodulation | Colour / chroma | Synchronization | Picture output | Measured G2G |
|---|---|---|---|---|---|---|
| **Ours** (AGPL-3.0-or-later) | continuous 1 ms records, 86.7–90.5 % coverage, GAP/OVERRUN/FOREIGN flags | exact phase core, 31.4 cycles/step on the radio (M7); FM-S8 int8, 127 codes = π | issue #20: NTSC burst proven on recordings (hue err ≤ 1.1°, R = 0.994); **PAL chroma not yet** | phase lattice 8× finer than C5VRX, PLL residual 0.42 samples | **direct VIDEO0 hardware plane** (`sdr_plane_out.c`), front-buffer, latest-wins, **no frame store**, one A55 clock | **model** min ~3 / mean ~17.3 / p95 ~26.5 ms — *not yet measured optically* |
| **AnalG3N v10** (GPL-3.0-or-later) | segmented; 6 ms DMA stall killed by a one-word L1C2 patch | **CP offload**: idle 624 MHz Cortex-M7, hand-written ARM asm, full 15.36 MSPS complex IF pre-filter + coherent dual-ant MRC + cross-product FM + click blanker | full NTSC+PAL on-device, ACC, hysteresis colour killer, outlier rejection, 280-line coherent burst lock (+24 dB), 4-mode deinterlace | continuous-clock burst PLL with crystal-drift tracking (`chroma_fsc_dphi`), coasting, fast re-acquire | full-frame buffer + 3-slot SHM3 → overlay/compositor | **~52 ms** (phone 240 fps) |
| **djAI** (MIT) | = AnalG3N fork | = AnalG3N CP offload | = AnalG3N stack (+ its own colour/saturation patches) | = AnalG3N | FIFO live view + Tkinter GUI installer; one-click WinUSB (no Zadig) | **~33 ms** (phone 30 fps) |
| **free-visor v2.6** (GPL-3.0) | continuous ring add-on, 10.6 ms windows ~37 % | OpenDJI line, ~103 cycles/sample | colour bars only (no real camera yet); noise-adaptive killer, V-sign undo | — | **PC-only** live view over USB serial (raw YUV) | ~34.6 fields/s own line; 58.1 on the AnalG3N stack |
| **OpenDJI** (MIT) | RAW I/Q stream command | (base framework) | — | — | display hooks (preload, needs display-process restart) | — |
| **OpenN3Display** (MIT per README / "Other" per gh — verify) | Sparrow2 CP offload 624 MHz, N3 01.00.0900 | 3-line adaptive comb-filter | FP16 NEON, 640×480 weave default | — | **direct `/dev/dji_display`** SHM v3 (`n3_analog_disp`), 1-pass NEON scaler | (its digital PC-stream path: 25–30 ms) |
| **OpenGoggles** (morrob955, MIT) | — | — | chroma V-sign default calibration | frozen-scan guard | blit → stock frame_buf (not a direct front-buffer writer) | decode 11.7 ms/field; goggles ~40–60 ms; whole chain ~60–90 ms |
| **pdrohm/goggles3-analog-sdr** (AGPL-3.0, NEW 11.12) | Sparrow2, radio watchdog | — | — | — | **row-by-row drawing (~7 ms in the goggles)**, canvas in RAM — same "draw directly, no compositor" instinct as ours | their own estimate |
| **Rosiv-analog-rx** (no licence) | blocked on an **encrypted CP firmware** | — | — | — | — | — |
| **Visor Analog** (visor.technology, proprietary $80) | internal radio G3 | — | — | — | — | **~20 ms avg, 8–12 ms claimed** (Oscar Liang, 240 fps LED) |

## 2. Picture output ("показ") — where we actually differ

The decode is converging (three independent implementations now agree the subcarrier is continuous in
absolute sample time, so the chroma phase reference must track crystal drift — deepdive §3). The **output
path is where the field splits**, and it is the part the deepdive left thin:

- **Ours + pdrohm + OpenN3Display** draw the picture **directly** — a hardware plane / row-by-row / SHM
  renderer, **no compositor**. This is the low-latency instinct: the decoded line goes straight to the panel.
- **AnalG3N / djAI / free-visor / OpenDJI** render into a **full-frame buffer** and push it through the
  goggles' **overlay + EW compositor** (`libew_gls`, software-rendered, no GPU). Right choice for a product
  (DVR, mirror, menu), wrong one for the ≤10 ms goal — the deepdive §9 explicitly does **not** take their
  full-frame + SHM3 path for our streaming reference.

So our real, durable difference is **not** the demodulator (AnalG3N's CP offload is ahead of us on full-rate
colour) — it is the **direct VIDEO0 front-buffer writer** combined with the continuous 1 ms record stream.
pdrohm is the first project to share that output instinct under the same AGPL licence — watch it closely.

## 3. What AnalG3N already does on Goggles 3 (honest)

A finished product on glass: real-camera full colour (NTSC Mobula8 + PAL), dual-antenna coherent MRC
(+3…+6 dB, hardware-verified), 4-mode deinterlace, native 640×480/576 SHM3, SD DVR, USB-C mirror, 88-channel
scan, O4↔analog switch, one-click installer, runs on G3 **and N3**. Measured ~52 ms G2G. This is the "good
colour picture, open source" that is circulating. **We have none of the product surface — by design** (this is
a research/latency repo). It proves the hardware carries all of it.

## 4. Our unique contribution / niche (honest)

1. **The direct VIDEO0 front-buffer writer** — streaming lines, latest-wins, no frame store, one A55 clock.
   Still ours alone among the AGPL projects (pdrohm now draws row-by-row too — compare drawing paths next scan).
2. **The continuous 1 ms record stream** with GAP/OVERRUN/FOREIGN flags (86.7–90.5 % coverage) vs their
   segmented capture / 10.6 ms windows.
3. **The exact phase core** (31.4 cycles/step) + the only independently-checkable offline reference
   (`fm_ntsc.py` matches the C oracle on all five recordings).
4. **A real PAL camera with OSD works live** — AnalG3N's real-camera evidence is NTSC; free-visor has colour
   bars only.
5. **The modelled mean latency (~17.3 ms) is below every measured public figure** (Visor ~20, djAI ~33,
   AnalG3N ~52) — **but ours is still a model, not an optical measurement.** That is the honest gap to close.

What we are **worse** at (from the verdict, unchanged): listening share (~60 % of records carry no drone —
our tune runs over the stock idle scan), endurance (longest live run 30 s vs their 15–47 min), no measured
glass-to-glass, luma-only colour path, verified on fw 01.00.1400 only.

## 5. What to take (licence-clean) + licence direction

All sources are GPL-3.0-or-later or MIT; this repo is AGPL-3.0-or-later, so **porting with attribution is
clean** (GPL/MIT → AGPL one-way). Where an idea is three lines we re-implement and cite; where it is machinery
we port. The merge proposals live in the deepdive §7 (M1–M8); the eco-scan adds:

- **M1 (deepdive):** FM-S8 cross-validation adapter — their `fm_cvbs_process_bb_i8` consumes exactly what our
  lanes carry (127 codes = π). Two open decoders become mutual validators. *Cheapest win.*
- **M2/M5 (deepdive):** issue #20 absorbs the colour-stability machinery — outlier rejection
  (`phase_ref_robust`), ACC (`acc_gain`), coherence metric `b_coh` as an offline quality label.
- **M4 (deepdive):** outlier-gated despiker (`tbc_sample_despiked`, ±58 codes) — strictly better than the
  plain 3-tap median on clean signals.
- **M7 (deepdive):** the CP-offload pattern (one-word idle redirect + lock-free control block) for the N3 goal.
- **M8 (deepdive):** free-visor's ESP32-S3 colour-bar transmitter spec as our reproducible stimulus (no drone needed).
- **eco-scan take:** OpenDJI fast-gain doc (radio chip gain registers) for our AGC (#33); djAI install
  guardrails as a cross-check for our installer; OpenGoggles wall-clock log timestamps for our flight logs.
- **Watch:** pdrohm/goggles3-analog-sdr (same AGPL licence, same direct-draw niche, one day old).

**We do NOT take:** their full-frame + SHM3 render path (against ≤10 ms streaming); the fixed 7-tap chroma LPF
for the reference (our adaptive `lp_taps_null` is correct); copy-paste where a cited re-implementation is smaller;
their UI/DVR/mirror surface (out of scope for a research repo — that belongs to a product fork, djAI already is one).

## 6. Sources

- Ours: `writer/stream/plane/sdr_plane_out.c`, `demod/stream/stream_ph.h`, `demod/fm_ntsc.py`,
  `demod/dsp/chroma/chroma.py` (issue #20), `docs/latency/ECOSYSTEM-DEEPDIVE-1211.md`,
  `docs/latency/ECOSYSTEM-SCAN-2026-12-12.md`, `docs/latency/ECOSYSTEM-VERDICT.md`.
- AnalG3N v9.2.0: https://codeberg.org/yi5/AnalG3N (mirror https://github.com/0x796935/AnalG3N). GPL-3.0-or-later.
- djAI: https://github.com/SkinyShark/djAI. MIT. free-visor: https://github.com/mojavemesa-lgtm/fuck-visor. GPL-3.0.
- OpenDJI: https://github.com/LAP87/OpenDJI. MIT. OpenN3Display: https://github.com/nitinbngowda/OpenN3Display.
- OpenGoggles: https://github.com/morrob955/OpenGoggles. MIT. pdrohm: https://github.com/pdrohm/goggles3-analog-sdr. AGPL-3.0.
- Rosiv-analog-rx: https://github.com/Zeyphers/Rosiv-analog-rx (no licence). Visor: https://visor.technology (proprietary).

*Numbers are quoted from the cited projects' own measurements/READMEs unless marked "model" or "estimate".
Star counts and push dates checked with `gh` on 2026-12-12.*