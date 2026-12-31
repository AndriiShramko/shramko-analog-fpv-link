# Issue #20 — NTSC colour: the burst is in the recordings, the decoder carries it, and the two-sample average is what costs saturation

Author: **andriishramko-fpv** (analysis done with Qwen on a Herdr PC)
Branch: `task/colour` -> `collab/analog-low-latency`
Data: `demod/data/s8_1.iq`, `s8_6.iq`, `t_a0c.iq` (SHA-256 in `demod/data/README.md`)
Scripts: `docs/reports/20-colour/` — `render_colour.py` reproduces every figure and
timing below; `tests/test_chroma.py` reproduces every number as a pytest.

## Summary (the short version)

- **The burst is real and strong.** After the FM discriminator the colour burst sits
  **+14.6 dB** (s8_1) and **+14.4 dB** (s8_6) above its ±0.6 MHz neighbours, amplitude
  0.24 rad, and is phase-coherent at **R = 0.994** across all 163 lines — but only after
  fitting the subcarrier at **+20 ppm** above nominal. The nominal frequency loses
  coherence completely (R 0.994 → 0.289, circstd 6.5° → 90.3°): the crystal is
  free-running, exactly as `chroma.py`'s model says.
- **The colour survives the wire format.** int8 at 127 codes == π (our `stream_ph.h` /
  the FM-S8 contract) costs at most **1.1° hue error** and saturation 0.998 on synthetic
  bars. Quantisation is not the enemy.
- **The two-sample average is what costs the colour.** `fmk_decim2` (the 7.68 MS/s 2:1
  decimation) drops saturation to **0.756**: the pair average attenuates the subcarrier to
  cos(π·fsc/fs) = 0.74 with a −42° shift and folds the image at fs−fsc exactly onto fsc.
  The hue survives (< 3.5°). This is the published reason AnalG3N gates colour off in its
  7.68 MS/s FAST_BW mode.
- **A phase-reference sign bug was found and fixed.** The locked burst phase must carry
  the +ψ₀ convention the demodulator's local oscillator needs; a sign slip rotates every
  hue by 2ψ₀. The "−85° hue rotation" of this issue's first draft was exactly that bug
  (−43.06° − 42.13° = −85.19°), **not** decimation. It is now pinned by
  `test_synthetic_hue_with_crystal_phase` (ψ₀ = 0.7 rad: old convention −79.97°, fixed
  < 1.5°).
- **Colour PNGs**: `s8_1_colour.png`, `s8_6_colour.png` (luma | colour, 162-line
  snapshot), `bars_chains.png` (float vs int8 vs int8+decim2, one decoded line each).
- **Cost per field**: host numpy ≈ 250 ms per 163-line snapshot, of which 230 ms is the
  offline grid-search fit; the live chroma stage is ≈ 16 ms on the host, A55 estimate
  ≈ 25 ms per snapshot (the luma path is measured at 17 ms), to be verified on hardware.

---

## 1. The burst in the real recordings (issue question 1)

Method: FM-discriminate the int16 I/Q exactly as `fm_ntsc.SnapDecoder` does (DC removal,
click mask), detect the H lines with `chroma.detect_h` (the `fm_ntsc` sync primitives),
fit the subcarrier advance `w` by grid search over ±80 ppm maximising the phase-locked
burst coherence, then measure the per-line burst amplitude and phase with a window-local
Goertzel at the fitted `w` (`chroma.measure_burst`). "Burst above neighbour" is the same
Goertzel at fsc ± 0.6 MHz over the identical window.

| File | H lines | Burst amp | Above ±0.6 MHz neighbours | Fitted subcarrier | Burst-phase coherence R |
|---|---|---|---|---|---|
| `s8_1` | 163 | 0.237 rad | **+14.6 dB** | +20.4 ppm | **0.994** (circstd 6.5°) |
| `s8_6` | 163 | 0.242 rad | **+14.4 dB** | +20.0 ppm | **0.994** (circstd 6.3°) |
| `t_a0c` lane 1 | 142 | 0.324 rad | +11.0 dB | +26.4 ppm | 0.411 (circstd 76.4°) |

The burst is unambiguous on the clean single-antenna captures. `t_a0c` (the pair file,
lane 1) carries it too but phase-incoherently — its capture has the DMA stalls the
continuous-ring work is about, and the per-line phase does not hold across the gaps.
Its numbers are reported for honesty; its colour is not rendered.

## 2. Synthetic bars through the three chains (issue question 2)

`chroma.gen_colorbars` builds the eight classic bars as FM phase increments at the
measured VTX levels, with the colour subcarrier and burst added after the luma
band-limit at full amplitude, on a continuous free-running-crystal phase (ψ = w·k + ψ₀,
ψ₀ = 0 here). The decoder chain is the one the report ships: `detect_h` →
`fit_subcarrier` → `measure_burst` → `phase_ref_robust` → `demod_chroma`. Scoring is the
per-bar hue error and saturation ratio over the middle third of the clean lines
(`tests/test_chroma.py`, bars 1–6; white/black carry no chroma).

| Chain | Burst R | Hue error max / mean | Saturation ratio |
|---|---|---|---|
| (a) float phase | 0.998 | 1.4° / 1.0° | 1.003 |
| (b) int8 @ 127 codes == π | 0.998 | **1.1° / 0.9°** | **0.998** |
| (c) int8 + `fmk_decim2` (2-sample avg, 7.68 MS/s) | 0.990 | 3.2° / 1.6° | **0.756** |

Read together: the int8 wire format is essentially lossless for colour (b ≈ a), and the
**smoothing** the issue asks about — the two-sample average — is what costs the colour
(c): −24 % saturation, hue intact. The mechanism is the pair-average filter's response
at the subcarrier (gain cos(π·fsc/fs) = 0.74, phase −42°) plus the image at fs−fsc
folding exactly onto fsc at half rate. Because the fold shifts the burst and the chroma
together (narrowband), a correct phase reference removes it — which is why (c)'s hue
error is small and why the first draft's −85° was a bug, not physics (§3).

## 3. The phase-reference sign bug (why "−85°" disappeared)

`measure_burst` locks each line's burst phase to the subcarrier phase at absolute sample
0. The window-local Goertzel correlates with exp(+j·w·k), so for a burst cos(w·k + ψ₀)
starting at absolute position P its raw phase is −(w·P + ψ₀); the locked phase is
therefore **−(raw + w·P) = +ψ₀** (mod 2π). The first draft added with the wrong sign
(−ψ₀), and `demod_chroma`'s local oscillator exp(−j(w·k + φ_ref)) then decoded every hue
rotated by 2ψ₀.

- On the ψ₀ = 0 synthetic bars the bug was invisible in (a)/(b) (a 2ψ₀ = 0 rotation) and
  showed up in (c) as the "−85° hue rotation": there the composite burst phase after the
  pair average and the image fold is φ_c ≈ +42.1°, the wrong-sign reference is −43.06°,
  and −43.06° − 42.13° = **−85.19°** — the measured value, bar after bar.
- On a real recording ψ₀ is the crystal's arbitrary power-on phase, so the bug would have
  rotated the whole picture by an unpredictable 2ψ₀. The fix is one sign, and
  `test_synthetic_hue_with_crystal_phase` (ψ₀ = 0.7 rad) pins it: old convention −79.97°,
  fixed < 1.5°.
- The fix does not touch the burst SNR or the coherence numbers in §1 (R is
  sign-invariant); it only corrects the decoded hue.

## 4. The figures

`render_colour.py` writes them next to itself. Every real-recording figure is the luma
row (the established `fm_ntsc` 3-tap-comb renderer, sync-height normalised) beside the
colour row from `demod_chroma`, in detection order — a 162-line snapshot, not the full
240-line field (s8_1 and s8_6 sit on opposite field parities; together they fill 240/240
rows in `decode_data`, the colour path does not yet assemble fields).

![s8_1: luma (left) and decoded colour (right), 162-line snapshot.](20-colour/s8_1_colour.png)

![s8_6: luma (left) and decoded colour (right), 162-line snapshot, opposite field parity.](20-colour/s8_6_colour.png)

![The three chains of §2, one decoded line each: float and int8 keep the bars vivid; the two-sample average washes the saturation out.](20-colour/bars_chains.png)

The rendered chroma is numerically sane without needing eyes on it: U/V mean ≈ 0
(−0.007/−0.071 and −0.009/−0.025), the saturation distribution has a real picture's
shape (p50 0.12, p99 0.36, max 0.67 — not flat noise, not uniform), the chroma planes
are spatially smooth (mean |dU/dx| 0.028 vs 0.081 after per-row shuffling, ratio 2.9;
s8_6 ratio 3.6), and the luma panels span the full 0–255 range. The rendered absolute
saturation is burst-referenced at the SMPTE 170M levels (`chroma.uv_from_phasor`: burst
20 IRE, NTSC U/V weights 0.492/0.877 converted per axis to BT.601, 7.5 IRE setup) with the
burst amplitude read on its flat top (`BURST_AMP_US`, 5.9–7.6 µs).  Correction (14 Dec):
the first renderer used one scale, 1/(1.5 × burst), taken from the synthetic model, and
read the burst over its rising edge (0.237 instead of 0.279 rad on s8_1); together that
over-amplified real chroma ×3.4 on U and ×4.8 on V (s8_1; ×3.1 and ×4.4 on s8_6) and turned a small camera cast into a
strong green/teal tint of every mid-grey (V −24…−29 on s8_1, −38…−40 on s8_6, in 8-bit
Cr units).  Fixed, the mid-grey V is −5…−6 (s8_1) and −7…−10 (s8_6); OSD white, which the
OSD chip inserts without chroma, decodes neutral either way, and a synthetic grey ramp
with burst decodes to U = V = 0.00, so the remaining small cast is in the transmitted
signal, not made by the decoder (camera white balance or the RF path: not determined;
it has the same sign on both line parities, so it is subcarrier-locked chroma, not
cross-colour).  The renderer passes setup = 0 because its luma maps 100 IRE above
blanking to 255.  The PNGs were re-rendered with the fix.

Hue on real recordings is not verified: no known-colour target was recorded; the burst axis follows
SMPTE 170M (burst at 180° on the B−Y axis, maintainer fix of 12 December).

## 5. Cost per field (issue question 4, the done-criteria's "cost per field")

Host numpy timings on the research PC (this repo's usual host), one 163-line snapshot
of s8_1 / s8_6:

| Stage | s8_1 | s8_6 | Note |
|---|---|---|---|
| `detect_h` | 7.6 ms | 6.7 ms | the `fm_ntsc` sync primitives |
| `fit_subcarrier` | 225.9 ms | 232.7 ms | 401-point grid search — **offline only** |
| `measure_burst` | 1.0 ms | 1.0 ms | |
| `phase_ref_robust` | 0.1 ms | 0.0 ms | |
| `demod_chroma` | 14.5 ms | 15.1 ms | mix + boxcar + resample, whole buffer |
| **total** | **≈ 249 ms** | **≈ 256 ms** | |

The grid-search fit is the offline reference's luxury; a live decoder would carry the
phase causally (the AnalG3N-style per-line PLL, or a coarse per-snapshot fit), which the
deep dive's equivalence note covers (`docs/latency/ECOSYSTEM-DEEPDIVE-1211.md` §3).
The live chroma stage on the host is ≈ 16 ms per snapshot. **A55 estimate: ≈ 25 ms per
snapshot** — the luma path is measured at 17 ms per snapshot on the goggles' Cortex-A55
(`demod/cvbs_snap/README.md`), and the chroma stage adds a complex mix (≈ 6 ops/sample)
plus a boxcar (≈ 2 ops/sample) plus the same resample the luma path already pays, i.e.
roughly +50 % of the decode. That is an **estimate, not a measurement** — the hardware
number comes with the next tester round.

Live colour needs 15.36 MS/s without `fmk_decim2` and `hlp`; against the 7.68 MS/s live decoder that
is about 2× CPU before chroma.

## 6. What is proven vs what is a guess

**Proven (scripts + pytest, reproducible):** every number in §1–§3 and §5's host column;
the sign-bug decomposition (−43.06° − 42.13° = −85.19°, measured); the nominal-frequency
coherence loss (R 0.289 vs 0.994); the render sanity statistics in §4.

**A guess / not yet shown:** the A55 ≈ 25 ms figure (estimate from the measured luma
path, hardware verification pending); the absolute saturation scale of the PNGs (the
real VTX's burst:chroma ratio is not logged); the hue on real recordings (no known-colour target was recorded); `t_a0c` colour (R = 0.411, not rendered);
field assembly from the two parities (the colour path renders snapshots, `decode_data`
still owns the 240/240 field).

## 7. What this changes for the live decoder

Three pieces of the AnalG3N v9.2.0 colour machinery are adopted here (the deep dive's M2,
`docs/latency/ECOSYSTEM-DEEPDIVE-1211.md` §7): `phase_ref_robust` (outlier rejection —
one RF blip must not drag the burst reference), `acc_gain` (Automatic Color Control —
normalise the chroma gain by the measured burst amplitude, clamped 0.85–2.40), and the
documented three-way equivalence of the subcarrier tracking (our offline fit ≡ AnalG3N's
causal per-line drift ≡ free-visor's ±12-line local mean). The FM-S8 contract match with
AnalG3N's `fm_s8_ap.h` (127 codes == π) is the basis of the cross-validation proposal
M1 — our recorded lanes and their decoder speak the same language.
