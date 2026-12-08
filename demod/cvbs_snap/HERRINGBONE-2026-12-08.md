# Herringbone rows at 0 clicks: what it is not, and what we changed

Live finding of 2026-12-08 ([LIVE-2026-12-08.md](LIVE-2026-12-08.md)): with both antennas combined (MRC), the
picture had no FM clicks but many rows showed a fine zigzag ("herringbone") texture with chevrons about 7–10 px
wide. A single antenna in the same session looked clean. Three hypotheses were analysed independently by agents,
and each analysis was checked by two adversarial verifiers. The analysis worked offline on the live canvases and on
the recorded ring dumps; nothing was run on the goggles.

## Three hypotheses, all refuted as the main cause

| Hypothesis | Verdict | Key evidence |
|---|---|---|
| A. Stale rows: old rows never rewritten (no row ageing) | **Refuted** | In MRC mode almost every field row is rewritten every second (228–232 of 232 proven by exact blit inversion). Textured rows are the fresh ones: 21 % of rewritten rows against ≤ 5 % of rows that might be unchanged. Stale rows explain ≤ 1 %. |
| B. RF overload: ADC clipping and intermodulation at −38 dBm | **Refuted for digital clipping** | 96.7 % of textured lines show per-line I/Q improperness `rho = \|Σz²\| / Σ\|z\|² > 0.1` (20 % of clean lines do). Clipping a clean capture 60× harder adds no texture. One verifier kept open that a strong signal may switch the RF chip into a gain state with broken quadrature: the textured captures sit 2–6 dB higher digitally. |
| C. Decoder artifact (render, H jitter, chroma) | **Refuted as the main cause** | H jitter alone explains ≈ 1 % of textured rows, any decoder-type error ≈ 7 %, chroma ≈ 0 %. A 0.55–1.14 MHz pattern inside the rows (17–61 % of their energy) is already in the discriminator input. |

What the verifiers added:

- The texture is not limited to pair mode: an old single-antenna `0x04` canvas showed it as well.
- In pair captures the two antennas see the same signal (column correlation 0.94 between `Ia` and `Ib`), and inside
  each antenna `I` and `Q` are uncorrelated over the whole snapshot. So the column layout `[Ia,Qa,Ib,Qb]` is right
  (checked again with all three possible pairings: only this one gives proper signals).
- **The two RX chains do not give the same discriminator scale.** On `t_a0c`, lane 0 has tip −1.25 and porch −0.27,
  lane 1 has tip −1.29 and porch −0.70: sync heights of 0.98 and 0.60 rad/sample for the same transmitter.
  This is a property of the radio input (DC/image distortion compresses the phase steps), not of the decoder.
- When one antenna is clean and the other distorted (capture `b5_0c`), plain power-weighted MRC is what puts the
  texture on screen: it broke sync detection (23 lines) while the clean antenna alone gives 63 lines.

Working explanation for the remaining texture: a beat between the FM carrier and an image or spur near it (the
pattern frequency follows the luma), which is consistent with the per-line improperness. It is radio-side. Remaining
options are a multi-tap widely-linear (I/Q imbalance) compensator, low-IF reception with an image-rejecting complex
filter (needs the 30.72 MSPS mode), or finding the RF chip state that causes it.

## What changed in the decoder (all measured offline on the recorded ring dumps)

| Change | Why | Result |
|---|---|---|
| **Diversity mode `CVBS_SNAP_LANE_DIV`**: MRC unless one antenna is > 3× noisier, then that snapshot comes from the better antenna alone | Plain MRC lets a distorted antenna spoil the picture | `b5_0c`: MRC 23 lines, 34.8 % textured → **63 lines, 3.3 %** (same as the clean antenna). `t_a0c` (both similar, ratio 2.2): stays MRC, 143 lines. |
| **Median level clamp**: porch level and sync height from the median of ±4 neighbouring good lines | One noisy porch shifted a whole row darker or brighter | Row-to-row brightness jump on `t_a0c` MRC: 9.1 → **1.8** grey levels; single antenna 3.7 → 1.2. |
| **Field-parity rounding**: the common fractional line number (0 or ≈ 0.5) is measured and removed before rounding | On `t_a0c` it was 0.502, so lines rounded randomly into two rows (jagged edges) | Lines now land in one row each. |

Tried and dropped: **per-line** diversity (inverse-variance weights or selection for every line, also with each
antenna first normalised to the common level scale). Because the two chains distort differently and nonlinearly,
switching per line made rows jump in brightness (median jump 11.2 grey levels) and gave fewer lines. Per snapshot is
better until the radio-side distortion is fixed.

Scripts and data (local to the laptop tester): `ggl-herring/stale-rows/`, `hypB/`, `hypC/`, `verify-*`,
`layout/layout_check.py`, `wmrc*/`, `div*/`; texture metric `wmrc/score.py` (share of row AC power at 5–16 px
periods, threshold = p99 of a clean single-antenna field).

Not yet confirmed live: the new decoder ran on the goggles' A55 against the recordings (same output as the host),
but has not yet been run with the drone powered.
