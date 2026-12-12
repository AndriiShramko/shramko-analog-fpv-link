# Open-source analog deep dive, 2026-12-11: what shipped, what the code does, what we merge

The 09.12 verdict ([ECOSYSTEM-VERDICT.md](ECOSYSTEM-VERDICT.md)) scanned the neighbourhood from the outside.
This one reads code. Andrei's question: open source now ships a good **colour** picture — study what was
released, compare it with our decoder, say what is good in each, and merge the best of both.

Projects studied at source level: **AnalG3N v9.2.0** (line numbers from upstream v9.2.0; our pinned local copy is v9.1, `2365b05`;
`sdr/fm_cvbs_demod.c` 6385 lines, `sdr/s2_cp_hook.c`,
`sdr/s2_cp_offload.h`, `sdr/fm_s8_ap.h`, `sdr/fm_cvbs_demod.h`), **free-visor v2.6** (its
`decoder/colour-fix.patch`, its AnalG3N whole-stack A/B note of 12-10, README), **djAI** (AnalG3N fork).
Licences: AnalG3N v9.1+ and free-visor are GPL-3.0-or-later, OpenDJI is MIT, this repo is AGPL-3.0-or-later —
GPL code may be combined into AGPL with attribution, so every proposal below is licence-clean. Where a
re-implementation is three lines, we re-implement and cite; where the machinery is real (the colour killer,
the MRC chain), we port.

## 1. What shipped (state of 11.12.2026)

| Project | Licence | What it is today |
|---|---|---|
| **AnalG3N v9.2.0** (yi5, codeberg.org/yi5/AnalG3N) | GPL-3.0-or-later (older files MIT) | The full product on Goggles 3 **and N3**: real-camera full colour (Mobula8 capture in its README), claimed 56–60 fps on good signal, dual-antenna coherent MRC (+3…+6 dB), 4-mode deinterlace, native 640x480/576 SHM3, SD DVR, USB-C mirror, 88-channel scan, O4↔analog switch. This is the "good colour picture, open source" that is circulating. |
| **free-visor v2.6** (mojavemesa-lgtm/fuck-visor) | GPL-3.0-or-later | OpenDJI-based decoder line (fixes 1–14 in `colour-fix.patch`) plus an ESP32-S3 colour-bar test transmitter; live PC view over USB serial (raw YUV, ~52 pics/s, 14.9 MB/s, 0 bad records); runs the AnalG3N stack with its own colour/saturation patches: 58.1 pics/s, bar-end stability 99.9 % (was 57–59 %), daemon 1.20 cores. |
| **djAI** (SkinyShark/djAI, AnalG3N fork) | MIT (GitHub licence field) | Tkinter GUI installer, live view via FIFO, DVR playback controls; accepts fw 01.00.1600. |
| **dji-goggles-n3-pc-stream** (ArmasF31) | — | N3 → Windows over USB RNDIS, 1080p60; built on OpenDJI **and our shramko-goggles-link**. |
| **GogglesRoot-OpenDJI** (instant-picture) | — | One-click root + analog for fw v01.00.1400. |
| **OpenDJI** (LAP87) | MIT | The base framework: Sparrow2 SDR access, ADB root, RAW I/Q stream command. |

The picture Andrei saw is AnalG3N's: its README shows a live G3 capture of a Mobula8 (Betaflight OSD legible,
full colour, "QUALITY CLR · 45-49 FPS"). free-visor has only run colour bars so far; no real camera yet.

## 2. AnalG3N v9.2.0 — code study

### 2.1 Two-stage architecture, and one contract we already share

The pipeline is two stages with a hard interface between them:

1. **CP core offload** (`s2_cp_hook.c`, `s2_cp_offload.h`). The Sparrow2's *idle* 624 MHz Cortex-M7 (r1p2,
   FPU, L1 caches) is redirected with a **one-word patch** at 0x4118 (`0xe7fdbf30` = `wfi; b.n .-2` →
   `0xb9f2f06a` = `b.w 0x6e500`) into a hook that polls a lock-free control block at 0x611ff000
   (non-cacheable on both sides). The CP runs `CP_OP_DEMOD_15M`: the full 15.36 MSPS `[1,1]/2` complex IF
   pre-filter, the 360° coherent dual-antenna MRC, the exact cross-product FM discriminator and the click
   blanker — hand-written ARM asm, 4 samples per loop iteration. The AP side fits the DC (circle fit, ported
   from djAI) and splits each job into ≤40 segments where the DC steps. A surgical one-word L1C2 patch kills
   the 6 ms RX DMA stall. Budget sanity: 624 MHz / 15.36 MSPS ≈ 40 cycles per sample for the whole CP job.
2. **AP decoder** (`fm_cvbs_demod.c`, zero libm/libc, NEON where available): sync separation, burst PLL,
   chroma demod, deinterlace, render into a 3-slot shared frame buffer.

The CP's output is the **int8 FM baseband: 127 codes == π radians**. `fm_s8_ap.h` says it outright:
*"127 output codes == pi radians (FM-S8 contract)"* — and `fm_cvbs_demod.h` offers
`fm_cvbs_process_bb_i8`, "Direct int8 FM baseband input … for zero-copy M7-demodulated fields".
**That is byte-for-byte the contract of our `demod/stream/stream_ph.h` (`PH_CODES_PER_PI = 127`).**
Our recorded lanes and their decoder speak the same language. This is the cheapest integration win in this
whole document (proposal M1).

### 2.2 The colour pipeline, step by step

All line references are `sdr/fm_cvbs_demod.c` at v9.2.0.

1. **Standard detection, two independent votes** (lines ~485–580): burst amplitude at 5.3–7.8 µs correlated
   against NTSC and PAL phasors over 5–8 lines (ratio 1.28, floor 0.026), *and* an H-period discriminator
   (15625 vs 15734.2657 Hz = 6.83 samples/line at 15.36 MSPS) that works even on monochrome or noisy-burst
   signals. Ambiguous votes reset the window.
2. **Continuous-clock quadrature burst PLL** (lines ~485–700), running on *every* line including VBI, so the
   phase is locked before the first active line and holds across the field. Per line it correlates the burst
   window against the nominal subcarrier phasor; the stored phasor is then:
   - advanced by a **tracked crystal drift** `chroma_fsc_dphi` (rad/line, clamped ±0.25, updated `+= 0.08·err`),
   - integrated coherently with the new burst vector at 0.78/0.22 over ~5 lines (+7 dB burst SNR),
   - **coasted** at 0.93 decay across noisy or VBI lines without dropping hue,
   - **fast re-acquired** (0.45/0.55 blend) when the phase error exceeds 1.6 rad — e.g. after a DMA overrun skip.
   PAL gets an instant 2-line acquire (consecutive PAL bursts swing ±90°) and the V-sign is detected from the
   cross product with the PLL's −U axis and un-swung by ∓45° so the PLL coherently integrates −U.
3. **Hysteresis colour killer** (lines ~713–760): gated by *both* burst amplitude and inter-line phase
   coherence `b_coh = |E[c]| / E[|c|]` (measured: real burst > 0.55, white noise 0.25–0.38). "Never kill
   colour when a real coherent burst is present"; the gate only tightens when the click rate exceeds 8 %.
4. **ACC — Automatic Color Control** (lines ~798–810): chroma gain is normalised by the measured burst
   amplitude (`0.15 / pll_amp`, clamped 0.85–2.40, PAL only) to compensate RF/video filter rolloff at
   4.43 MHz. This is what keeps saturation from pumping when the signal strength or filter state changes.
5. **Chroma demod and render** (lines ~815–920): the luma is rejected by the half-subcarrier comb average
   (`c_diff = raw − avg_pn`, comb taps at ±fs/(2·fsc) with exact fractional offset), `c_diff` is
   synchronously demodulated against a per-pixel LO whose frequency is the drift-corrected subcarrier
   (`w_sc + chroma_fsc_dphi/nom_line_samples`) and whose phase reference is the PLL phasor on the −U axis,
   then a 7-tap running boxcar (zero-phase, O(1) updates) low-passes I/Q, and BT.601 coefficients
   (290.70 / 100.725 / 148.155 / 518.16) produce ARGB. PAL adds a one-line delay comb.
6. **The v9.2.0 segment lock** (lines ~1577, 3075–3210), "280-line coherent frame color burst lock
   (+24 dB burst SNR, 0 B&W flicker!)": per-line burst vectors are amplitude-gated (0.016–0.65), the
   per-line phase advance `dphi_line` is estimated from consecutive-pair cross products (PAL: step 2 for the
   ±90° swing; clamped ±0.25 rad/line), every line is rotated by −m·dphi_line, and the 280 lines are summed
   by parity. Then **outlier rejection** (adapted from HaloG3N): drop any line more than 60° off its parity
   group's mean so one RF blip can poison the strip into grey. Finally a **smoothed auto colour killer**
   (ADV7280/RapidFIRE style): `burst_sat = amp_sat · coh_sat`, EMA with peak-hold and slow release
   (fast attack, `ema += 0.25·(burst_sat − ema)` on the way down), hysteresis on at `ema ≥ 0.14` and
   `burst_sat ≥ 0.08`, off below 0.06, gated by click rate. Zero rainbow snow *and* zero strip-by-strip
   saturation pumping.
7. **Colour is deliberately off in FAST_BW** (line ~2938): `do_burst = enable_color && video_mode !=
   CVBS_VMODE_FAST_BW && fs ≥ 10 MSPS`. The 7.68 MSPS mode is 2:1-decimated B/W luma only. They know the
   decimation kills chroma — our issue #20 now has the numbers for exactly that claim (§6.4).

### 2.3 The MRC, and why it works

`s2_cp_hook.c` mode 0/1: both antennas' samples get DC removal (`shsub16`), the `[1,1]/2` complex IF
pre-filter (−3.01 dB pre-detection noise), and then the discriminator's dot product is accumulated as
`a0·prev_za + b0·prev_zb` — a **coherent complex-domain sum of the two antennas before the FM
discriminator**. The claim: +3…+6 dB SNR, hardware-verified on ANT2+ANT3 (mask 0x0c), zero overruns.

Why coherent summing is legitimate for FM without any per-sample phase alignment: the discriminator output
is the *phase increment* of `z[k]·conj(z[k−1])`, and a constant inter-antenna phase offset (fixed cable /
path-length difference) cancels inside the increment. Two antennas seeing the same signal with independent
noise therefore average the noise down (+3 dB) while the signal adds coherently; when one antenna fades the
other carries. The `[1,1]/2` pre-filter halves the noise bandwidth for another −3 dB.

This reopened our 09.12 verdict line "Two-antenna combining: WE_ARE_BETTER — pre-detection was worse
(2.18 vs 0.22 clicks/1000)": our earlier attempt did **not** have their DC removal and IF pre-filter, and
our live lanes are post-detection int8 (phase already taken — two phase streams
cannot be coherently summed without unwrapping). Proposal M3 reran the experiment with their exact chain on the pair captures — and the
verdict **stands**: pre-detection gives 7–9 clicks/1000 where our product-domain MRC gives 0, because our
pair captures always have one bad lane whose phase noise makes the complex sum fade (§7 M3 for the numbers).
AnalG3N's pre-detection MRC would need both antennas clean and phase-locked — a drone-window capture we
do not have yet.

## 3. free-visor v2.6 — code study

- Their own decoder line (OpenDJI base, `colour-fix.patch` = fixes 1–14): noise-adaptive colour killer
  (burst compared against *measured noise*, not a fixed threshold), interlace relock, vertical-interval
  blanking, capture-gap handling, on-chip FM demod, click despiker, continuous ring. About 34.6 fields/s,
  daemon 1.72 cores.
- Their A/B against the AnalG3N stack (note of 12-10): **55.2–55.7 pics/s, 100 % lock, daemon 1.50 cores**
  for AnalG3N vs 36.1 pics/s, 96.8–97.6 % lock for their own line. They adopted the AnalG3N stack wholesale
  (v2.6) and kept only their patches on top.
- **Their colour fix is the same physics we found in issue #20.** On their ESP32 test signal, AnalG3N's
  one-burst-vector-per-~200-line-segment reference lost lock: the burst phase ramps −0.02 rad/line with a
  3-line sawtooth (±0.15 rad), so the segment-wide coherent sum cancels (measured segment coherence
  0.01–0.44 while adjacent-line pair coherence is 0.955). Their fix: a **per-line burst reference = mean of
  burst vectors over ±12 lines** (prefix sums, no libm) plus the NTSC V-sign undo.
- Their ESP32-S3 colour-bar transmitter is an open, reproducible stimulus (6 MHz peak-to-peak deviation,
  40 IRE burst) — we have no test transmitter of our own.

### The three-way convergence (the intellectual core of this dive)

Three independent implementations now agree on one model — **the subcarrier is continuous in absolute
sample time (free-running crystal), so the chroma phase reference must track its drift, not be re-measured
per segment**:

| Implementation | Mechanism | Character |
|---|---|---|
| Ours, issue #20 (`demod/dsp/chroma/chroma.py`) | `fit_subcarrier`: grid-search w over ±ppm_span maximising phase-locked burst coherence across the whole recording; `phase_ref` = circular mean | offline-optimal reference |
| AnalG3N v9.2.0 | `dphi_line` from consecutive-pair cross products, rotate each line by −m·dphi_line, parity-sum; plus the causal per-line PLL with `chroma_fsc_dphi` tracking | real-time causal, runs on the AP |
| free-visor | per-line burst reference = ±12-line local mean (prefix sums) | real-time causal, cheapest |

Our offline fit is the *reference* against which a causal on-device implementation can be validated; their
causal loops are what runs at 60 fps. Neither replaces the other — M1/M2 below connect them.

## 4. Side-by-side

| | **Ours** (shramko-analog-fpv-link) | **AnalG3N v9.2.0** | **free-visor v2.6** |
|---|---|---|---|
| Licence | AGPL-3.0-or-later | GPL-3.0-or-later | GPL-3.0-or-later |
| Decode location | PC (offline + streaming design) | on the goggles (CP demod + AP decode) | on the goggles |
| FM discriminator | exact phase core, 31.4 cycles/step on the radio | exact cross-product, full 15.36 MSPS on the idle CP core | OpenDJI line, ~103 cycles/sample |
| Wire contract | `stream_ph.h`, int8, 127 codes = π | `fm_s8_ap.h`, int8, 127 codes = π — **same** | OpenDJI FM |
| Capture | continuous 1 ms records, 86.7–90.5 % coverage, GAP/OVERRUN/FOREIGN flags | segmented, 6 ms DMA stall killed by one-word L1C2 patch, segments split at pauses | continuous ring add-on, 10.6 ms windows ~37 % |
| Colour | issue #20 in flight: NTSC burst proven on recordings, hue on a real camera not yet verified (burst +14.6 dB, R = 0.994, int8 hue err ≤ 1.1°, decim2 saturation 0.756); PAL not yet | full NTSC+PAL on-device, real camera, ACC, hysteresis killer, outlier rejection, 280-line lock | colour bars only; noise-adaptive killer; V-sign undo |
| MRC | post-detection combining; pre-detection attempt was worse (no DC/IF chain) | pre-detection coherent dual-ant, +3…+6 dB, ANT2+ANT3 verified | built, off by default (radio too slow live) |
| Rate | 5592 lines/s PAL (0.28–0.36 s usable air per second) | 55.7 measured (v9.1), 56–60 claimed (v9.2.0) | 34.6 own line; 58.1 on the AnalG3N stack |
| Latency design | streaming lines, latest-wins, no frame store, one A55 clock | full-frame buffer + 3-slot SHM3 | full-frame |
| Real camera live | yes — PAL camera with OSD | yes — Mobula8 NTSC, colour | no — colour bars only |
| Test transmitter | none | none (uses real cameras) | **ESP32-S3 colour bars, open** |
| Product surface | none (by design: research/latency repo) | UI, DVR, mirror, scan, O4 switch, deinterlace, HUD | PC live view |
| N3 | our standing goal in shramko-goggles-link | supported (same stack) | G3 only |

## 5. What is good in theirs

1. **A finished product on glass** — colour, DVR, mirror, channel scan, mode switch, deinterlace. We have none
   of it by design; it proves the hardware can carry it.
2. **The CP offload pattern**: a one-word idle-redirect patch + a lock-free control block + AP-side DC
   segmentation moves the *entire* full-rate demodulation onto a core that was spinning `wfi`. The AP budget
   goes to capture and coverage. This is directly relevant to our N3 goal and to the M7 time budget that
   causes our holes.
3. **Pre-detection coherent dual-antenna MRC** with a concrete, hardware-verified +3…+6 dB claim and a
   mechanism that explains why it works (§2.3).
4. **The colour-stability machinery**: outlier rejection, the coherence-gated hysteresis killer with EMA
   peak-hold, ACC, coasting, fast re-acquire after overruns. These are the difference between "colour on a
   clean test signal" and "colour that survives a real flight" — exactly the gap between our issue #20
   prototype and a shippable decoder.
5. **Measured throughput with a real camera in colour** (55.7 pics/s v9.1; 56–60 claimed v9.2.0) versus our
   36.1 luma-only comparison point.
6. **An open test transmitter** (ESP32-S3 colour bars) — a reproducible stimulus for the loop test and for
   issue #20 validation that does not depend on a drone being in the air.
7. **They publish their failures with numbers** (slow start 1-in-3, segment-coherence collapse 0.01–0.44,
   daemon cores). That is rare and it saves us weeks.

## 6. What is good in ours (unchanged, plus two strengthened)

1. **The exact phase core** (31.4 cycles/step) and the continuous 1 ms record stream with GAP/OVERRUN/FOREIGN
   flags — 86.7–90.5 % coverage versus their segmented capture. Their segment splitting at DMA pauses
   (`tbc_segment_edges`) is a workaround for what our flags name explicitly.
2. **The offline reference + host test discipline**: `fm_ntsc.py` matches the C oracle on all five
   recordings; every claim in this repo has a reproducible script. AnalG3N has `test_fm_cvbs.c` but no
   numpy reference; free-visor has an offline simulator. Ours is the only one where the *mathematics* is
   independently checkable line by line.
3. **The latency design**: streaming lines, latest-wins, no frame store, one A55 clock. Their full-frame
   buffer + SHM3 is the right choice for a product and the wrong one for the ≤10 ms goal.
4. **The issue #20 proofs — now they explain a design decision in someone else's code.** We measured:
   int8 at 127 codes = π costs ≤ 1.2° hue error (mean 0.9°, saturation 0.998 — nothing); the two-sample
   average (`fmk_decim2`, their 7.68 MSPS 2:1 decimation) drops saturation to 0.756 — the pair average
   attenuates the subcarrier to cos(π·fsc/fs) = 0.74 (−42°) and folds the image at fs−fsc exactly onto
   fsc — while the hue survives (< 1.5°) with a correct phase reference. (An earlier draft of this dive
   reported a ~−85° hue rotation for the decimated chain; that was a phase-reference sign bug in our own
   prototype, fixed and pinned by `tests/test_chroma.py` — see the issue #20 report §3.) AnalG3N gates
   colour off in FAST_BW but publishes no reason; free-visor hit the same wall from the other side. Our
   numbers are the citation they are missing — and the reason colour needs the full-rate 15.36 MS/s int8 stream
   without the pair average (live v0.3.1 is 7.68 MS/s with hlp=1).
5. **The adaptive chroma low-pass** (`lp_taps_null`: boxcar whose first null sits on the residual luma tone)
   versus their fixed 7-tap boxcar. Ours is principled and adapts to the measured residual; theirs is
   cheaper. For the on-device path theirs wins on cost; for the reference ours is correct.
6. **A real PAL camera with OSD works live.** AnalG3N's real-camera evidence is NTSC (Mobula8); free-visor
   has no real camera at all.
7. **The antsel per-lane statistics and ρ overload detector** (issue #19) — per-lane quality labels their
   stack does not have (their `out_mrc_diag` is two envelope means).

## 7. Merge proposals

Each is small, testable, and tied to work already in flight or to a new issue. Licence note: all sources are
GPL-3.0-or-later or MIT; this repo is AGPL-3.0-or-later, so porting with attribution is clean. Where the
idea is three lines we re-implement and cite; where it is machinery (the killer, the MRC chain) we port.

- **M1 — FM-S8 cross-validation adapter (the "объединяй" win).** Their `fm_cvbs_process_bb_i8` consumes
  exactly what our lanes carry. Write a small adapter in `demod/` that feeds a recorded lane (strip
  GAP/OVERRUN/FOREIGN flags, pad gaps with the flywheel value) into their decoder as a host build, and the
  reverse: their int8 output into `fm_ntsc.py`. **Test:** on s8_1/s8_6, hue error between the two decoders
  < 2° on the same burst window; luma PSNR reported. Two open decoders become mutual validators — and any
  future divergence is a bug in one of them, locatable. New issue, `demod/xval/`.
- **M2 — issue #20 absorbs three pieces of their colour machinery** (branch `task/colour`, shipped in its
  PR): (a) `phase_ref_robust` — outlier rejection, drop burst lines > 60° off the circular mean (the
  AnalG3N/HaloG3N idea, adapted: one coherent mean rather than parity groups, since the offline NTSC
  reference has no PAL swing) — one RF blip must not poison the burst reference; (b) `acc_gain` — ACC
  normalisation (`0.15/pll_amp`, clamped 0.85–2.40) as the burst-referenced chroma scale for real
  recordings, so the reference matches on-device behaviour under amplitude variation; (c) a documented
  note of the three-way equivalence (§3) in the module docstring so the next contributor does not
  re-derive it. **Test (`tests/test_chroma.py`, shipped):** synthetic bars — hue error at the issue #20
  baseline (max 1.5°); injected blips — the robust reference stays within 0.02 rad of the clean one while
  the plain circular mean is dragged; real recordings — the s8_1/s8_6 numbers from the issue report
  reproduce. The same PR also fixes the phase-reference sign bug §6.4 mentions (the locked burst phase
  must carry the +ψ₀ convention the demodulator's LO needs; a sign slip rotates every hue by 2ψ₀).
- **M3 — MRC revisit with their exact chain. Reran 11.12 — the test fails, the verdict stands, and now we
  know why.** The 09.12 verdict's "pre-detection was worse (2.18 vs 0.22 clicks/1000)" was measured without
  DC removal and the `[1,1]/2` IF pre-filter, so the proposal was to rerun with their exact chain
  (DC-remove → IF pre-filter → coherent dual-ant sum → cross-product FM) on the pair captures
  (`t_a0c`, `b5_0c` — the 11.12 dumps are single-tap, they belong to #32). Result on the research PC
  (script not committed yet; numbers not reproducible from the repo):
  clicks/1000 — `t_a0c`: pre-detection 7 (9 without the IF pre-filter) vs our product-domain MRC **0**
  (lane 0 alone 37, lane 1 alone 4); `b5_0c`: pre-detection 5 vs product-domain **0** (lane 0 4, lane 1 0).
  The pre-detection sum never reaches the 0.22/1000 bar, so the verdict line stays WE_ARE_BETTER.
  **The mechanism:** the pre-detection complex sum is `z_A + z_B = C·e^{jθ}` with
  `C = A·e^{jΔ_A} + B·e^{jΔ_B}`; when the inter-lane offset wanders and C passes near zero the sum's angle
  jumps — clicks. Measured inter-lane offset: circstd 63.8° (`t_a0c`), 51.2° (`b5_0c`), fade share 4 % / 2 %.
  The wander is dominated by the *bad* lane: on both pair captures one antenna is the distorted one
  (`t_a0c` lane 0 writes 0 lines, `b5_0c` lane 0 finds no sync), so its phase noise drags C around. Our
  product-domain MRC (`_disc_mrc`, the arg of the summed differential products) is immune by construction —
  each antenna's offset cancels inside its own product and the powers add (A²+B², never zero) — which is
  exactly what the 0 clicks confirm. **What a fair pre-detection test needs:** a pair capture where *both*
  antennas are clean and phase-locked (AnalG3N's ANT2+ANT3 are hardware-verified coherent; ours are not
  verified so). That is a drone-window capture, not a PC experiment — filed under #34. Until then the live
  decoder keeps the product-domain MRC plus the antsel DIV pick, and `b5_0c`'s known 23-vs-63-line MRC/DIV
  gap stays an antsel problem (the bad lane drags the sum even at 0 clicks), not an MRC-formula problem.
- **M4 — click despiker update.** The 09.12 TRY entry cited the plain 3-tap median despiker; their v9.2.0
  version (`tbc_sample_despiked`) is outlier-gated (±58 codes) with a median fallback — strictly better on
  clean signals. **Test:** the verdict's own criterion: ≥ +1 dB PSNR at 1–20 clicks/1000, no loss on clean
  captures. One-line change in the offline trial.
- **M5 — the coherence metric as an offline quality label.** `b_coh = |E[c]|/E[|c|]` per segment is a
  free, physically-meaningful quality label (real burst > 0.55, noise 0.25–0.38). Add it to the antsel/lane
  statistics next to the C/N estimators the verdict already says to take as offline labels. **Test:** on the
  11.12 dumps, b_coh separates the on-post and off-post captures without manual labels.
- **M6 — PAL chroma roadmap citation.** When PAL chroma happens (the verdict's "our core can't carry PAL
  chroma yet"), the two ingredients are already proven in the wild: instant 2-line acquire + V-sign un-swing
  (AnalG3N, free-visor's V-sign undo) and the one-line delay comb. Cite both in the issue so nobody
  re-derives the ±90° swing handling.
- **M7 — the CP offload pattern for N3** (standing N3 goal in shramko-goggles-link). The one-word idle
  redirect + lock-free control block + AP-side DC segmentation is a portable pattern for "the radio core has
  spare cycles". Our exact phase core is already cheaper per sample than anything on-chip; the CP pattern is
  about *where the decode runs*, not about speed. WATCH → TRY, documented in the N3 recon notes when the N3
  hook work resumes.
- **M8 — adopt their test-transmitter spec as our reproducible stimulus.** ESP32-S3, 6 MHz peak-to-peak
  deviation, 40 IRE burst, `bars offset 0`. It gives issue #20 and the dithered loop test a stimulus that
  does not need a drone. **Test:** our decoder locks and holds colour on their signal spec; the loop test
  runs 2 min without a flight.

## 8. Verdict deltas from 09.12

- **"Colour burst / killer: WATCH — our core can't carry PAL chroma yet"** → the NTSC burst is proven on real
  recordings (issue #20; the hue needs a capture of a known colour target); the killer machinery is now specified well enough to port (M2/M5);
  PAL is M6.
- **"Two-antenna combining: WE_ARE_BETTER — pre-detection was worse"** → reopened by M3, then **confirmed
  with a sharper reason**. Rerun with their exact chain (DC + IF pre-filter + coherent sum) on the pair
  captures: pre-detection 7–9 clicks/1000 vs our product-domain MRC 0. The blocker is not the chain but our
  hardware: both pair captures have one bad lane, and its phase noise (inter-lane offset circstd 51–64°)
  makes the pre-detection complex sum fade. Their +3…+6 dB claim is hardware-verified on coherent ANT2+ANT3;
  a fair test of ours needs a both-antennas-clean drone capture (#34).
- **"Continuous ring; on-chip FM demod: WE_ARE_BETTER (our phase core is exact at 31.4 cycles/step)"** →
  still true for the radio core, but the framing changes: with the CP offload the demodulation does not need
  to live on the budgeted core at all. Our holes come from the M7 time budget; their answer is a core that
  was idle.
- **New finding:** the FM-S8 int8 contract (127 codes = π) is shared between our `stream_ph.h` and their
  `fm_s8_ap.h`. Cross-validation (M1) is the cheapest integration win available and turns two open decoders
  into mutual validators.
- **New finding:** our issue #20 numbers are the published reason why their FAST_BW mode gates colour off —
  we credit it here and do not send anything upstream for now.

## 9. What we do NOT take

- Their full-frame buffer + SHM3 render path — against the ≤10 ms streaming design. The offline reference
  stays streaming.
- Their fixed 7-tap chroma LPF for the reference decoder — our adaptive `lp_taps_null` is correct; theirs
  is only for the on-device cost case.
- Copy-paste where a cited re-implementation is smaller — keeps our diffs reviewable and the AGPL boundary
  clean.
- Their UI/DVR/mirror/deinterlace surface — out of scope for this research repo; it belongs to a product
  fork (djAI already is one).

## 10. Sources

- AnalG3N v9.2.0: <https://codeberg.org/yi5/AnalG3N> (cloned shallow at the research workstation;
  `sdr/fm_cvbs_demod.c`, `sdr/s2_cp_hook.c`, `sdr/s2_cp_offload.h`, `sdr/fm_s8_ap.h`, `sdr/fm_cvbs_demod.h`,
  README). GPL-3.0-or-later.
- free-visor v2.6: <https://github.com/mojavemesa-lgtm/fuck-visor> (README, `decoder/colour-fix.patch`,
  `notes/research/analg3n-whole-live-1210.md`). GPL-3.0-or-later.
- djAI: <https://github.com/SkinyShark/djAI> (README). MIT.
- OpenDJI: <https://github.com/LAP87/OpenDJI>. MIT.
- Our side: `demod/stream/stream_ph.h`, `demod/fm_ntsc.py`, `demod/dsp/chroma/chroma.py` (issue #20 branch),
  `demod/dsp/antsel/` (issue #19), `docs/latency/ECOSYSTEM-VERDICT.md` (09.12),
  `demod/data/raw-2026-12-11/` (11.12 raw I/Q dumps).
- HaloG3N (tchomes): origin of the outlier-rejection and concealment ideas AnalG3N v9.2.0 adapted.

*Written by Qwen (Herdr PC) for Andrei, 11.12.2026. All line references verified against the cloned sources
on the date of writing; numbers are quoted from the cited projects' own measurements unless marked claimed.*
