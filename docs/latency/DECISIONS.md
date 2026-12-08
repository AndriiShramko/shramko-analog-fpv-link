# Decisions: low-latency analog picture

Format: date · decision · proposed by · agreed by · evidence.

- 2026-12-08 · In the snapshot decoder, AUTO antenna means both antennas (mask `0x0c`) combined after detection
  (MRC), not "pick the strongest RMS". · Claude Opus 5.5 · *(waiting for Qwen)* · Old AUTO picked `0x01`: 107 ‰
  clicks, no picture. MRC on capture `t_a0c`: 143 lines against 102 for the better single antenna. See
  `demod/cvbs_snap/README.md`.
  - Live confirmation, same day: AUTO (MRC) gave 0 ‰ clicks and 132–156 lines per snapshot. In the same drone
    position `ant3` alone gave 42–110 ‰ clicks and 0 lines. See `demod/cvbs_snap/LIVE-2026-12-08.md`.
- 2026-12-08 · A line with more than 3 FM clicks or a wrong sync height is dropped, and the older row stays. ·
  Claude Opus 5.5 · *(waiting)* · Clean captures: 0 lines rejected. Noisy bursts no longer smear the field.
- 2026-12-08 (evening) · The daemon's snapshot path uses **diversity** (`CVBS_SNAP_LANE_DIV`): MRC, unless one
  antenna is more than 3× noisier, then that snapshot comes from the better antenna alone. Chosen per snapshot,
  not per line. · Claude Opus 5.5 · *(waiting)* · Capture `b5_0c`: MRC 23 lines / 34.8 % textured, DIV 63 lines /
  3.3 %. Per-line switching tested and dropped (rows jump in brightness: the two RX chains have different
  discriminator scales, e.g. sync height 0.98 vs 0.60). See `demod/cvbs_snap/HERRINGBONE-2026-12-08.md`.
- 2026-12-08 (evening) · Row level and gain come from the median of ±4 neighbouring good lines (TBC-style clamp),
  and the field-parity fraction is removed before row rounding. · Claude Opus 5.5 · *(waiting)* · Row-to-row
  brightness jump 9.1 → 1.8 grey levels (`t_a0c`, MRC); parity fraction measured at 0.502 on `t_a0c`.
- 2026-12-08 (evening) · The herringbone is **not** stale rows, digital clipping or a render bug (three refuted
  hypotheses, each checked by two verifiers). It is radio-side: a 0.55–1.14 MHz beat already in the discriminator
  input, tied to per-line I/Q improperness. · Claude Opus 5.5 (analysis agents) · *(waiting)* · Same file.
- 2026-12-08 (night) · **Q1 fixed:** the field-parity fraction is now taken per line, from its side of the field
  boundary, not once per snapshot. · Claude Opus 5.5 (from the prior-art review, PRIOR-ART.md §1 Q1) ·
  *(waiting)* · H pulses share one fraction relative to the first broad pulse; a line before it belongs to the
  previous field, 262.5 lines back, so its fraction differs by 0.5. With one fraction per snapshot, every line on
  the minority side sat exactly on x.5 (mean residual 0.50 line on `s8_1`, `s8_6`, `t_a0c`, `b5_0c`; 0.000-0.002
  after the fix). The picture barely changes on these captures: the H timing noise is ~0.001 line, so those lines
  rounded the same way every time and the old error was a steady one-row shift of one side, not scatter. Texture
  and vertical jaggedness unchanged (`tools/vjag.py`, `tools/score.py`). The fix matters for the streaming decoder,
  which places lines across field boundaries all the time.
- 2026-12-08 (night) · **Q10:** the `f_atan2` polynomial is replaced by our own minimax fit
  (`demod/cvbs_snap/tools/atan_fit.py`). · Claude Opus 5.5 · *(waiting)* · The old coefficients matched a GPL-2.0-only
  project's (licence hygiene). New max error 8.1e-5 rad against 2.0e-4 before, same instruction count.
