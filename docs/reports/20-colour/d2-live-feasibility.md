# Live colour at the 7.68 MS/s (D2) pair-averaged rate — feasibility

Follow-up to the issue #20 colour analysis. Question: the live decoder runs the chroma
stage only at `fs >= 10 MS/s`; the live glass-to-glass rate is **7.68 MS/s** after the
2-sample average (`fmk_decim2`, "D2"), where colour is gated **off**. Can colour be
recovered at that rate?

All numbers below are reproduced offline on the synthetic NTSC colour bars
(`gen_colorbars`, the exact testbed of `tests/test_chroma.py`), bars 1..6, over three
signals: clean, a +20 ppm crystal offset, and a 0.7 rad burst-phase slip. No device.

## The loss is a fixed scalar, not the image fold

| Path | hue max | saturation |
|---|---|---|
| float @ 15.36 MS/s | 1.4° | 1.00 |
| int8 wire @ 15.36 MS/s | 1.1° | 1.00 |
| int8 + `fmk_decim2` @ 7.68 MS/s (**live D2**) | 3.2° | **0.756** |

The 2-sample average acts on the **full-rate** stream, so at the subcarrier it is a fixed
`cos(pi*fsc/FS) = 0.7438` droop (a −42° linear-phase delay) — *not* `cos(pi*fsc/(FS/2))`.
`0.756 / 0.7438 = 1.016`: the entire saturation loss is that one scalar.

The image at `fs - fsc` folds exactly onto `fsc`, but it is **non-destructive**: per-bar
`|UV|` against `0.7438 * float |UV|` straddles 1.0 (no systematic energy removal). It
contributes only a few-percent quadrature wobble, which the burst-locked phase reference
largely cancels — the reason the **hue survives** the decimation.

## What recovers it

A single scalar `1/0.7438 = 1.3445`, applied to the decoded chroma phasor, restores
saturation to **~1.0** (clean 1.016, +20 ppm 1.013, phase-slip 1.012) and is
**hue-preserving** (a pure magnitude scale). The phase of the inverse must be left to the
burst lock — applying the full complex `1/H` double-corrects the −42° and rotates every
hue by ~42°. In production the honest form is the existing per-line `acc_gain(measured_amp)`
so it tracks real burst strength rather than a hard constant.

Pinned by `tests/test_chroma.py::test_decim2_saturation_recovers_with_cos_droop_gain`.

## What does not work (rejected, with the reason)

- **Pre-decimation anti-image FIR** — impossible as a real digital filter: the image
  mirrors `fsc` about Nyquist (`fs - fsc` ↔ `fsc`), so `|H(fsc)| == |H(fs-fsc)|` for any
  real-tap filter → 0 dB image rejection. (Matches the maintainer's `CVS_D2_NOTCH`,
  "measured, not kept".) Rejecting the image needs a complex/analytic filter or analog
  anti-alias in the capture front-end, not a digital FIR in the live path.
- **FIR inverse of the pair-average on the decimated stream** — `fsc/fs_out = 0.466` sits
  just below Nyquist, so the inverse needs ~7.6× broadband gain and blows up noise/the
  folded image. It collapses, usefully, to the single magnitude scalar above.

## The honest shortfall

Saturation is fully recoverable (~1.0). **Hue is not fully clean**: the near-Nyquist bars
(clean blue ~3.2°) carry the fold quadrature, which the scalar neither causes nor cures.
Holding hue < 2° for **every** bar requires **not decimating the chroma** (keeping the
chroma band at full rate, 15.36 MS/s) — the report's "Q3" option — which costs rate budget.

## Measured on the live C decoder (not just the reference)

The numbers above are the host reference demodulator (`chroma.py`: mix + boxcar), where the only
decimation loss is the single cos droop. The **live C daemon** (`cvbs_stream.c`) does more per row —
a `±½`-subcarrier comb and a 7-tap boxcar — and at 7.68 MS/s the subcarrier sits at **0.93× Nyquist**,
so that chroma path has an **extra near-Nyquist loss the reference does not model**. Measured
end-to-end (qemu replay of 75 % bars, daemon under `qemu-aarch64 -cpu cortex-a55`, per-bar Cb,Cr off
the decoder-native UV plane; cross-checked three ways):

- **Gate-only** (lower the gate, no gain): D2 saturation = **0.565×** the 15.36 full-rate reference,
  uniform across all six hues, hue correct, no false chroma — i.e. ~44 % washed out. The
  burst-amplitude ACC (`0.15/pll_amp`) *does* fire (×1.384, unclamped) and removes the burst's own
  droop, but it **cannot see** the comb+boxcar loss on the active chroma, so gate-only alone is
  insufficient. (0.565 ≈ droop², not the reference's single droop.)
- **Gate + explicit `CVS_D2_CHROMA_GAIN = 1.77` (= 1/0.565), rate-conditional (`fs < 10 MS/s`)**:
  D2 saturation = **0.98×** the full-rate reference (per-bar 0.965–0.995), hue correct, grey/black
  clean. No double-compensation (ample Cb,Cr headroom). The full-rate path multiplies by 1.0 and is
  untouched; the default build (bit off) stays **byte-identical** (`b2e7928a`).

## Decision surface

- **Opt-in D2 colour** — implemented: `CVS_D2_COLOUR` (default off → default build byte-identical)
  lowers the `fs >= 10 MS/s` gate to `>= 7` and applies `CVS_D2_CHROMA_GAIN` only below 10 MS/s.
  Colour on the live 7.68 MS/s path at ~full saturation; the one residual is the pre-existing
  ~3° near-Nyquist hue (below). Cheap (one extra multiply, gated).
- **Full-rate chroma** (don't decimate the chroma band): clears both the saturation loss *and* the
  ~3° near-Nyquist hue, at a rate-budget cost. The two can coexist as separate bits.
