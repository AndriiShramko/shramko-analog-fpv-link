# demod/xval — cross-validation of our demodulators against AnalG3N's (M1)

The ecosystem deep-dive ([`ECOSYSTEM-DEEPDIVE-1211.md`](../../docs/latency/ECOSYSTEM-DEEPDIVE-1211.md),
proposal M1) noted that AnalG3N's FM/CVBS demodulator and ours share the same FM-S8 contract: the
baseband is a phase increment quantised so that **127 codes == pi radians** (their `fm_s8_ap.h`;
our [`stream_ph.h`](../stream/stream_ph.h) `PH_CODES_PER_PI`). Two independent implementations of
the same contract are a cross-check: run both over the same recorded input and a regression in
either one shows up as a picture difference.

This folder is the harness for that. Today it runs **their** decoder over **our** recordings:

- [`xval_fm_cvbs.c`](xval_fm_cvbs.c) — feeds a recorded single-antenna capture
  ([`../data/s8_1.iq`](../data/README.md), `s8_6.iq`: interleaved int16 `[I,Q]`, 15.36 MS/s) into
  the vendored AnalG3N decoder (`fm_cvbs_process_i16`), writes the decoded frame as a PPM and
  prints the decoder's sync/colour counters plus the frame's luma spread. Exit 0 means the decoder
  locked **and** drew a real picture; non-zero otherwise, so a test can assert on it.
- [`vendor/analg3n/`](vendor/analg3n/ATTRIBUTION.md) — AnalG3N's `fm_cvbs_demod.{c,h}`, vendored
  unmodified (GPL-3.0-or-later; this repo is AGPL-3.0-or-later, a clean one-way combination). It is
  self-contained C99 with the NEON paths guarded, so it builds for the host with scalar fallbacks.

## Why the capture is fed more than once

AnalG3N's sync separator and colour-burst PLL need at least one whole NTSC field (262.5 lines) to
lock. Our published snapshots are ~172 lines — under one field — so fed exactly once they stay
unlocked and the frame comes out black (9 hsync events, no colour). The adapter therefore repeats
the capture until the decoder has locked two fields. The decoder's state (previous sample, DC
estimate, AGC, flywheel) carries across calls, so this is one continuous stream; the discontinuity
at each wrap rides through the free-run holdover. A capture already two fields long locks on the
first pass and the loop runs once.

## Build and run

From the repository root; zig as the C compiler (`python -m pip install ziglang`):

```sh
python -m ziglang cc -O2 -I demod/xval/vendor/analg3n -o xval_fm_cvbs \
    demod/xval/xval_fm_cvbs.c demod/xval/vendor/analg3n/fm_cvbs_demod.c

./xval_fm_cvbs demod/data/s8_1.iq xval_s8_1.ppm
./xval_fm_cvbs demod/data/s8_6.iq xval_s8_6.ppm
```

Verified 2026-12-12 with zig 0.17.1 (exit 0 for both):

| Input  | fields | hsync | vsync | colour | luma mean | luma var |
|--------|--------|-------|-------|--------|-----------|----------|
| `s8_1` | 2      | 339   | 2     | locked | 93.4      | 5073     |
| `s8_6` | 2      | 777   | 3     | locked | 46.1      | 1831     |

A black frame measures var ≈ 0; the pass threshold is var > 25. The PPM files are the frames for
side-by-side inspection against `decode_data`'s PGM output.

## What is still open

The deep-dive's M1 test also asks for the **reverse** direction — their int8 output into our
demodulator — and a hue-error (< 2°) plus luma-PSNR number between the two decoders on the same
burst window. That needs our decoder to produce chroma: `cvbs_snap` is luma-only today (the colour
machinery from the deep-dive's M2 is the prerequisite), and the two decoders' field alignment has
to be established first. This PR lands the harness and the one-directional proof; the two-way
number follows once our chroma exists.