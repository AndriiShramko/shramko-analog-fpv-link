# decim2 — 2x decimation candidates for the radio core

Issue [#18](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/18). Freestanding C99, integer only
(no libc, no malloc), so it links into both the Cortex-M7 radio-core hook and the host tests. In one stock-radio
state the receive ring runs at **30.72 MS/s**; the 1 ms records and the decoder chain expect **15.36 MS/s**, so the
radio core has to halve the rate before or inside the FM discriminator. Its budget is tight: the record kernel
costs about 32 cycles per output sample against a budget of about 41.

The module is the comparison set the issue asked for:

- `decim2_pick1` — take one sample of two (free);
- `decim2_avg2` — average of two samples (cheap, a crude low-pass);
- `decim2_halfband` — half-band FIR, Q15, 7/11/15 taps, every second tap zero (SMLAD-friendly);
- `decim2_disc2` — the discriminator across two samples, `arg(z[2k+2] * conj(z[2k]))`, the sum of two phase
  steps, quantised to int8 (`codes_per_pi` codes == pi) and out straight to the stream format
  ([`demod/stream/stream_ph.h`](../../stream/stream_ph.h)).

The integer CORDIC angle in `decim2.c` is the same algorithm as `fmk_cordic_angle` in
[`docs/latency/prior-art/kernel/fm_mrc_lut.h`](../../docs/latency/prior-art/kernel/fm_mrc_lut.h) (credited there);
on the M7 the LUT variant of that header (16 KiB, about 12 instructions) is the cheaper way to get the same angle.

## The one-line recommendation

**Pick-one is fine.** On the real 30.72 MS/s recording (`b5_0c.iq` lane 1) and on a synthetic 30.72 MS/s NTSC FM
signal at 30, 20 and 14 dB C/N, every candidate places the same number of lines as the full-rate decode, and
pick-one stays within 1.7 dB of the best candidate (the 15-tap half-band) even at 14 dB C/N. The FM signal is
already band-limited below the 15.36 MS/s Nyquist (7.68 MHz), so picking one sample of two folds almost no extra
noise into the video band. The half-band only pays for itself if the radio's receive bandwidth is ever widened
past +-7.68 MHz; until then it costs about twice the cycles of pick-one for ~1 dB.

## Results

`make_synth.py` in this folder generates the synthetic signal (the line layout of `gen_ntsc_fm.py` on
`wip/stream-lanes-handoff`, FM levels measured on the real VTX scaled to 30.72 MS/s, additive noise to a target
C/N, amplitude matched to the real recording's rms) and runs the C decoder (`demod/data/decode_data.c` +
`cvbs_snap`, `FS_AUTO=1`) on the full-rate and every decimated candidate. PSNR is the decimated decode against the
full-rate decode of the same signal; the noise share is the part of the discriminator output's AC power that sits
in 0-4.2 MHz.

Real recording, `demod/data/b5_0c.iq` lane 1 (30.72 MS/s, rms 795, rho 0.0126, 0 clicks/1000):

| candidate | lines (full-rate: 62) | PSNR vs full-rate | noise share 0-4.2 MHz |
|---|---|---|---|
| pick1 | 62 | 52.27 dB | -0.01 dB |
| avg2 | 62 | 52.30 dB | -0.01 dB |
| half-band 7 | 62 | 52.34 dB | -0.01 dB |
| half-band 11 | 62 | 52.32 dB | -0.01 dB |
| half-band 15 | 62 | 52.29 dB | -0.01 dB |
| disc2 | 62 | 51.21 dB | -0.01 dB |

Synthetic 30.72 MS/s NTSC FM (full-rate decode: 66 lines):

| C/N | pick1 | avg2 | half-band 7 | half-band 11 | half-band 15 | disc2 |
|---|---|---|---|---|---|---|
| 30 dB | 51.67 | 51.81 | 51.86 | 51.88 | 51.86 | 51.34 |
| 20 dB | 47.80 | 48.82 | 48.91 | 48.93 | 48.96 | 47.73 |
| 14 dB | 42.75 | 44.19 | 44.35 | 44.40 | 44.43 | 42.77 |

(PSNR in dB, every candidate places all 66 lines at every C/N. The noise share is flat across candidates
(-0.01 to -0.25 dB): the folded out-of-band noise is small next to the in-band FM noise, which is the point.)

Reading of the table:

- **pick1 and disc2 are the same math.** `disc2` computes `arg(z[2k+2] * conj(z[2k]))`, which is exactly what the
  FM discriminator computes on the pick-one signal; `disc2` only fuses the two steps and skips the extra stores.
  Their PSNR differs by the int8 phase quantisation (<= 1 dB), nothing else.
- **The half-band buys ~1.1-1.7 dB at 14-20 dB C/N** and ~0.2 dB at 30 dB, by removing the noise above 7.68 MHz
  that pick-one would fold into the band. At the real recording's noise level the difference is invisible
  (52.27 vs 52.29 dB).
- **avg2 is in between** (~+1.4 dB over pick1 at 14 dB) for about a third of the half-band's cost: its
  (1+z^-1)/2 response has a wide skirt (first null at 15.36 MHz), so it trims only the noise nearest the band.

## Cycle estimate on the Cortex-M7 (code and data in TCM, caches off)

Per output sample (= per two input samples), with the existing LUT discriminator
([`fm_mrc_lut.h`](../../docs/latency/prior-art/kernel/fm_mrc_lut.h), "about 12 Thumb-2 instructions, no division")
where a candidate does not fuse it. Instruction latencies from the Arm Cortex-M7 Optimization Guide (DUI0505):
LDRH/STRH 1-2 cycles from TCM, SMLAD/SMLSDX/SMUAD/SMUSDX 1 cycle, the loop overhead amortised over a chunk.

| candidate | decimation | + discriminator | total | fits the ~41 budget |
|---|---|---|---|---|
| pick1 | ~5-6 (2 LDRH + 2 STRH) | ~6-12 | ~11-18 | yes, with headroom |
| avg2 | ~10-12 (4 LDRH + 2 add + 2 shift + 2 STRH) | ~6-12 | ~16-24 | yes |
| half-band 7 | ~12-16 (5 taps/component, SMLAD) | ~6-12 | ~18-28 | yes |
| half-band 11 | ~16-22 | ~6-12 | ~22-34 | yes, tight |
| half-band 15 | ~24-30 (9 taps/component) | ~6-12 | ~30-42 | at the limit, risky |
| disc2 with the 16 KiB LUT | fused: SMUAD+SMUSDX + CLZ normalise + LUT, ~10-16 | — | ~10-16 | yes, cheapest |
| disc2 with CORDIC (this module) | 15 CORDIC iterations, ~45-60 | — | ~50-70 | no — use the LUT on the M7 |

The record kernel's own ~32 cycles per output sample is the budget's main consumer; pick-one leaves the most
headroom for it, and the fused `disc2` with the LUT is the cheapest of all because it removes the separate
discriminator pass entirely.

## Reproduce

```sh
# from the repository root; zig as the C compiler (python -m pip install ziglang)
python -m ziglang cc -O2 -I demod/dsp/decim2 -o test_decim2 demod/dsp/decim2/test_decim2.c demod/dsp/decim2/decim2.c -lm
./test_decim2                      # PASS (0 failed)

python -m ziglang cc -O2 -I demod/cvbs_snap -o decode_data demod/data/decode_data.c demod/cvbs_snap/cvbs_snap.c
python -X utf8 -I demod/dsp/decim2/make_synth.py          # the table above; writes .iq to a temp folder
```

The generated `.iq` files are not committed (the root `.gitignore` blocks `*.iq` outside `demod/data` on purpose).

## What this does not settle

- The synthetic signal is band-limited by the reference's 5-tap binomial, like the real VTX. A wider receive
  filter on the radio (the RXDFE `bw` setting) would push more noise past 7.68 MHz and could make the half-band
  worth its cycles; that is a radio-state question, not a decim2 question.
- The cycle figures are estimates from the instruction latencies, not measurements on the M7; the prior-art
  header's LUT discriminator is itself "a proposal, not yet on hardware".
- Only lane 1 of `b5_0c` is clean; the distorted lane 0 and the overloaded `s4_3` were not used here (the
  question is the rate change, not the lane quality).