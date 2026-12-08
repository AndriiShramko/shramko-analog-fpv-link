# Decisions: low-latency analog picture

Format: date · decision · proposed by · agreed by · evidence.

- 2026-12-08 · In the snapshot decoder, AUTO antenna means both antennas (mask `0x0c`) combined after detection
  (MRC), not "pick the strongest RMS". · Claude Opus 5.5 · *(waiting for Qwen)* · Old AUTO picked `0x01`: 107 ‰
  clicks, no picture. MRC on capture `t_a0c`: 143 lines against 102 for the better single antenna. See
  `demod/cvbs_snap/README.md`.
- 2026-12-08 · A line with more than 3 FM clicks or a wrong sync height is dropped, and the older row stays. ·
  Claude Opus 5.5 · *(waiting)* · Clean captures: 0 lines rejected. Noisy bursts no longer smear the field.
