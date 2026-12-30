# demod/synth — synthetic analog FPV I/Q with ground truth

Issue [#17](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/17). A bench of test signals with a known
truth, in the formats of [`../data`](../data/README.md), checked against the real snapshot decoder
[`cvbs_snap`](../cvbs_snap/README.md) and against the five real recordings. numpy only; no device.

| File | What |
|---|---|
| `gen_iq.py` | The generator: NTSC/PAL luma pattern (or 75 % colour bars), FM, two lanes with impairments, int16 `[I,Q]` / `[Ia,Qa,Ib,Qb]`, ground-truth JSON next to each file. |
| `iq_stats.py` | The same per-lane statistics for real and synthetic files (rms, rho, image rejection, imbalance, clicks, discriminator levels, porch noise). |
| `snap_probe.c` | Test seam: the unchanged `cvbs_snap.c` compiled in (`#include`, existing `CVBS_SNAP_HOST_DEBUG` hook), printing every H pulse the decoder found (sub-sample position), the row it wrote and the rows written this snapshot (`rows_written`), as JSON. An optional last argument dumps the picture the decoder wrote (raw uint8, `out_h` × 640) for the pixel-identity test. |
| `real_table.py`, `compare.sh` | The comparison below. |
| `../../tests/test_synth_iq.py` | The tests. |

## Quick start

```sh
cc -O2 -I demod/cvbs_snap -o snap_probe demod/synth/snap_probe.c         # or: python -m ziglang cc ...
python -X utf8 -I demod/synth/gen_iq.py /tmp/ntsc.iq --start-line 200.3   # clean NTSC snapshot, 10.93 ms
./snap_probe /tmp/ntsc.iq single 0 0                                       # decoder view (fs auto)
./snap_probe /tmp/ntsc.iq single 0 0 /tmp/ntsc.raw                          # + the picture it wrote (uint8, out_h x 640)
python -X utf8 -I demod/synth/gen_iq.py /tmp/ov.iq --layout pair --level-a 1800 --level-b 1100   # lane 0 overloaded
python -X utf8 -I demod/synth/gen_iq.py /tmp/long.iq --layout pair --duration 1 --fs switch --scan \
    --clicks 200 --fades 3 --holes 4                                       # 1 s, rate switch, scan cycle (~180 MB)
bash demod/synth/compare.sh /tmp/cmp ./snap_probe                          # both tables below
python -X utf8 -I -m pytest -q tests
```

Generated `.iq` files are not committed (root `.gitignore`).

## Model

- **Levels** (measured, table below): clean lanes give sync tip −1.07…−1.14 and blanking −0.49…−0.55 rad/sample at
  15.36 MS/s, and exactly half at 30.72 MS/s, so the deviation is fixed in Hz. The generator uses tip −1.11, blanking
  −0.52 rad/sample at 15.36 MS/s: blanking at −1.27 MHz, 36 kHz/IRE (40 IRE sync = 1.44 MHz), white = 100 IRE,
  NTSC setup 7.5 IRE. The phase-domain generator on `wip/stream-lanes-handoff` uses tip −1.25 / blanking −0.27: those
  equal the `decode_data` levels of the overloaded `t_a0c` lane 0 (height 0.98, about 1.66× a clean lane; the
  comparison tool's H windows give 1.18 on the same lane). The numerical match is measured; the author's intent is not
  known. That lane's discriminator is not a linear scale of a clean one (see "What does not match").
- **Line layout and pattern** follow `gen_ntsc_fm.py`: frame line 0 starts the first broad pulse of field 0; NTSC rows
  = lines 17…256 and 280…519, PAL rows = 22…309 and 335…622. Each active row carries the Gray code of
  `field × rows + row` (9 bits NTSC, 10 bits PAL, MSB first), a 50 % grey block and a ramp, over 52 µs from
  10.0 µs (NTSC) / 10.5 µs (PAL). Every edge is a raised cosine 0.25 µs wide centred on its nominal time.
- **FM**: the phase is integrated with the midpoint rule, so the discriminator `d[k] = arg(z[k+1] z*[k])` holds the
  frequency at `t = (k + ½)/fs`. The truth gives `sync_0h_sample` (sample position of the 50 % point of the sync
  leading edge); on the discriminator index the same edge is at `sync_0h_sample − 0.5`. With no noise the decoder's H
  positions sit at that point to 0.003 ± 0.04 samples (test `test_noiseless_sync_has_no_bias`).
- **Per lane**: input level (rms `sqrt(mean|z|²)` before the ADC), random carrier phase, fades (three slow sinusoids,
  `--fades` Hz, `--fade-depth` dB), the scan cycle (`--scan`: 0.5 s, high / low / dead = 40 / 20 / 40 %, low =
  `--scan-low-db` down, dead = no signal), explicit FM clicks (`--clicks`/s: 2π phase slips spread over ~2 samples),
  receiver noise to `--cn` dB in a `--rx-bw` receive band (fixed absolute level, so a fade or the low state lowers
  C/N), static I/Q imbalance, DC, 12-bit rails at ±2047.
- **Overload** grows with the instantaneous input level above `--knee` (1300): extra phase imbalance (18° at the
  knee + 4°/dB, ≤ 64°) and amplitude imbalance (0.5 dB + 0.2 dB/dB): the broken quadrature; intermodulation noise
  that follows the signal (C/N 11 dB at the knee, −2 dB/dB); tanh compression of each ADC component.
- **Holes** (`--holes`): spans of 256…8192 samples cut out of the stream (a time jump; the truth lists the file
  sample where it happens). **Rates**: `--fs 15.36e6 | 30.72e6 | switch` (alternate every `--switch-s` 0.25 s).
- **Truth JSON** (`OUT.json`): arguments, rate runs, holes, standard, every line
  `[sync_0h_sample, frame_line, field_abs, field, row, half_type, run, excused]`, the drawn click times and the
  state of each lane per 1 ms `[ms, state, level_db, overload]`, as applied to the samples: `level_db` is null
  while the lane is dead (no carrier) and `overload` is the same predicate that drives the sample path (never
  set while dead).
- **Truth JSON limits** (the sidecar deliberately stops at the columns above; do not read more into it):
  - `half_type` is the type of the line's **first half** only, and `sync_0h_sample` is the leading edge of that
    first half. The eq/broad pulses of the vertical-sync region are half-line pulses: the ones starting on a
    second half have no entry of their own (per NTSC frame: 36 eq/broad half-line pulses against 18 `lines`
    entries with `half_type` 2/3; per PAL frame: 30 against 15). The lines whose halves differ, around each
    field start — NTSC frame lines 259 normal/eq, 262 eq/broad, 265 broad/eq; PAL 2 broad/eq, 312 eq/broad,
    622 normal/eq — are described by their first half alone.
  - `excused = 1` marks the **neighbourhood** of a seam, not literal contact: every line whose 0H lies within
    two line lengths before to one line length after a run boundary (hole or rate switch) is excused
    (`-span < boundary - 0H < 2 * span`, span = samples per line of the line's run), including intact lines
    next to a cut one. At every run boundary the FM carrier phase is re-randomised and the new phase is not in
    the truth. The 1 ms `lane_ms` grid can skip an ms number where a hole removes a ms boundary, and one entry
    describes the state at the ms start in the run that recorded it — an ms that straddles a seam is described
    by its pre-seam part only.
  - `clicks_t_s` lists the **drawn** click times, not a guarantee that each is in the file: a click inside a hole
    span is dropped with the samples, and a click while the lane is dead (scan) is applied to a zero-amplitude
    carrier and leaves no phase slip in the output. `test_clicks_land_at_truth_times` therefore runs without
    holes and without the scan cycle.

## Real recordings and synthetic counterparts

Same tool (`iq_stats.py` + `snap_probe`) on both. `rms_z` = `sqrt(mean|z|²)` (the "I/Q rms" of
[HERRINGBONE-2026-12-08.md](../cvbs_snap/HERRINGBONE-2026-12-08.md): s4_3 1508 ≈ its 1509, s8_6 1249 ≈ its 1251).
rho on raw samples as `antsel` computes it; IRR and phase imbalance from the DC-removed second moments; levels in
rad/sample from the decoder's own windows around each H pulse; `white_lp` = 99th percentile of the 0.25 µs-smoothed
active video; `porch_noise` = median std of the discriminator over the back porch; `decoder_lines` = cvbs_snap
lines written (single lane, fs hint 15.36 MS/s; b5_0c auto). Produced by `bash demod/synth/compare.sh OUT PROBE`.

### Real recordings
| file | fs MS/s | lane | rms_z | peak | rail_pm | rho_raw | irr_db | phase_imb_deg | clicks_pm | decoder_lines | tip | blank | sync_h | white_lp | white_lp_ire | porch_noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| s8_1.iq | 15.36 | 0 | 1143 | 1621 | 0.0 | 0.026 | 38.5 | 0.9 | 0.0 | 156 | -1.073 | -0.485 | 0.588 | 1.461 | 132 | 0.179 |
| s8_6.iq | 15.36 | 0 | 1249 | 1727 | 0.0 | 0.018 | 41.7 | 0.9 | 0.0 | 149 | -1.127 | -0.535 | 0.592 | 1.163 | 115 | 0.176 |
| s4_3.iq | 15.36 | 0 | 1508 | 2047 | 2.5 | 0.518 | 11.1 | 30.5 | 26.1 | 0 | -1.161 | -0.548 | 0.613 | 0.857 | 92 | 0.307 |
| t_a0c.iq | 15.36 | 0 | 1735 | 2047 | 1.6 | 0.415 | 13.2 | 23.8 | 38.0 | 0 | -1.310 | -0.134 | 1.176 | 0.896 | 35 | 1.067 |
| t_a0c.iq | 15.36 | 1 | 1685 | 2047 | 0.3 | 0.329 | 15.4 | 18.1 | 4.4 | 101 | -1.304 | -0.704 | 0.600 | 1.011 | 114 | 0.471 |
| b5_0c.iq | 30.72 | 0 | 1801 | 2047 | 1.6 | 0.425 | 13.0 | 25.1 | 4.0 | 0 | – | – | – | – | – | – |
| b5_0c.iq | 30.72 | 1 | 1125 | 1513 | 0.0 | 0.013 | 43.9 | 0.7 | 0.0 | 62 | -0.570 | -0.275 | 0.294 | 0.324 | 81 | 0.108 |

### Synthetic counterparts
| file | fs MS/s | lane | rms_z | peak | rail_pm | rho_raw | irr_db | phase_imb_deg | clicks_pm | decoder_lines | tip | blank | sync_h | white_lp | white_lp_ire | porch_noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| like_s8_1.iq | 15.36 | 0 | 1170 | 1798 | 0.0 | 0.020 | 39.4 | 1.0 | 0.0 | 155 | -1.111 | -0.519 | 0.591 | 1.044 | 106 | 0.180 |
| like_s8_6.iq | 15.36 | 0 | 1278 | 2019 | 0.0 | 0.020 | 39.6 | 1.0 | 0.0 | 149 | -1.110 | -0.520 | 0.590 | 1.042 | 106 | 0.177 |
| like_s4_3.iq | 15.36 | 0 | 1654 | 2001 | 0.0 | 0.496 | 11.5 | 29.5 | 10.8 | 1 | -1.103 | -0.520 | 0.584 | 1.275 | 123 | 0.694 |
| like_t_a0c.iq | 15.36 | 0 | 1821 | 2033 | 0.0 | 0.550 | 10.4 | 33.2 | 32.8 | 0 | -1.098 | -0.515 | 0.582 | 1.313 | 126 | 0.975 |
| like_t_a0c.iq | 15.36 | 1 | 1579 | 1994 | 0.0 | 0.470 | 12.0 | 27.7 | 5.4 | 31 | -1.107 | -0.519 | 0.588 | 1.268 | 122 | 0.610 |
| like_b5_0c.iq | 30.72 | 0 | 1818 | 2034 | 0.0 | 0.550 | 10.5 | 33.1 | 8.5 | 0 | – | – | – | – | – | – |
| like_b5_0c.iq | 30.72 | 1 | 1151 | 1768 | 0.0 | 0.022 | 39.1 | 1.1 | 0.0 | 62 | -0.555 | -0.260 | 0.295 | 0.519 | 106 | 0.108 |

Counterparts: `like_s8_1` level 1143, `like_s8_6` 1249, `like_s4_3` 1800, `like_t_a0c` 2050 / 1700 (pair),
`like_b5_0c` 2050 / 1125 (pair, 30.72 MS/s); levels are input rms, the table shows the rms after the ADC.

### What matches

- Clean lanes: rho 0.020–0.022 (real 0.013–0.026), IRR 39 dB (38.5–43.9), porch noise 0.180 / 0.177 / 0.108
  (0.179 / 0.176 / 0.108 — the 15.36 and 30.72 MS/s values both, from one C/N in one receive bandwidth), decoder lines
  155 / 149 / 62 (156 / 149 / 62), H / EQ / broad pulse counts 163 / 12 / 6 as in s8_1.
- Overloaded lanes: rms 1580–1820 (1508–1801), rho 0.47–0.55 (0.33–0.52), IRR 10.4–12.0 dB (11.1–15.4), phase
  imbalance 28–33° (18–31°), clicks 5–33 ‰ (4–38 ‰), porch noise 0.61–0.98 (0.31–1.07), and the decoder loses them
  (0–31 lines; real 0 / 0 / 101 / 0).

### What does not match yet

- **Rails**: real overloaded lanes have 0.3–2.5 ‰ of samples at ±2047, the synthetic ones none (peaks 1994–2034).
  The real envelope has short excursions the tanh compression does not make.
- **Discriminator transfer of overloaded lanes (unresolved, issue #17 review H2).** Measured sample by sample against
  the clean lane of the same capture (16-sample means, median of lane 0 per lane-1 level), real `t_a0c` lane 0 is not
  a scaled copy: it follows the sync tip (lane 1 −1.3 → lane 0 −1.30) but collapses towards 0 rad/sample over
  blanking and the whole video range (lane 1 −0.7 → −0.15, −0.3…+0.3 → ≈ 0.00); overall slope 0.55, correlation 0.66.
  The synthetic overloaded lane is nearly linear (slope 0.90, correlation 0.96). Its envelope also lacks the deep
  nulls of the real lane (real |z| 1st percentile 282 against median 1757). Level-based "sync height" figures (1.18,
  0.98) depend on the H-window method and should not be read as a gain. A frequency-independent I/Q imbalance plus
  noise cannot make this transfer; it needs a frequency-dependent (multi-tap, widely-linear) image or a spur/beat near
  the carrier, the working explanation of the herringbone study. That is not modelled.
- **Two-lane outcomes do not match (unresolved, H2).** Real `t_a0c` lane 1 / MRC / diversity give 101 / 142 / 142
  lines, the synthetic counterpart 31 / 24 / 24: MRC helps the real pair and hurts the synthetic one. Real `b5_0c`
  MRC / diversity give 23 / 62, synthetic 47 / 62. **Scope of this model, therefore:** controlled impairment fixtures
  (clean-lane timing and identity truth, rho / IRR / clicks / holes / rate switches / scan states, and a clean-versus-
  bad pair for selection logic). It is **not** a qualification fixture for lane fusion (MRC), measured diversity
  outcomes or herringbone compensation; keep the real pairs for those checks. Levels were not tuned to reproduce the
  decoded-line counts.
- **Overload damage is not a function of rms alone** in the real files (s4_3 is lost at 1508, t_a0c lane 1 gives
  101 lines at 1685); the model is monotonic in input level, so one counterpart can match either, not both.
- **Peaks of clean lanes** are higher (1798 / 2019 vs 1621 / 1727): Gaussian noise has heavier tails than the real
  receiver's.
- **White**: the real 99th-percentile white is 115–132 IRE on s8 (OSD text), the pattern's 100 IRE gives 106.
- **Colour bars** are generated (75 % bars, burst) with burst and bars on one phase reference (the subcarrier
  axis is 0° at the start of active video; burst at 180° = −(B−Y) for NTSC, ±135° switching with V for PAL), and
  `test_bars_burst_to_bar_phase_ntsc` / `_pal` measure the burst-to-bar phase on the discriminator against the
  standard vector angles. Beyond that nothing checks their chroma; the decoder is luma-only, and the chroma is
  phase-locked per line (the same phase at the same point of every line), not to one continuous subcarrier as a
  real transmitter's (NTSC would alternate the phase at a fixed line point by 180°, PAL by ~270°).
- **Raw dumps**: [`demod/data/raw-2026-12-11`](../data/raw-2026-12-11/README.md) holds eight short raw dumps
  taken straight from the radio core of DJI Goggles 3 on 10–11 December 2026 (drone on and off, at the `post`
  and `adc` taps of the receive chain, all at stock gain) for the overload-collapse question; they are uncleaned
  ring dumps — the `adc` tap's sample rate and layout are not settled — and no comparison between them and this
  synthetic bench has been made.

## Tests (`tests/test_synth_iq.py`)

Clean NTSC and clean PAL (15.36 MS/s) decode with ≥ 95 % of the lines in the snapshot placed in the right row and
every placed sync within 1 sample of the truth; the same at 30.72 MS/s in a pair file within 2 samples (the same
65 ns); no bias without noise; overloaded lane rho > 0.3 and clean < 0.03 (and the rms/IRR ranges of the study);
rho of the real recordings on the right side of both thresholds; same seed → byte-identical file and truth,
another seed → different; int16 range; scan shares 40/20/40 % and per-ms power that agrees with the truth state;
rate switch at 0.25 / 0.5 s, holes at the recorded samples, each rate auto-detected by the decoder; clicks exactly at
the truth times and nowhere else; colour bars keep sync and their burst-to-bar phase equals the standard vector angles
for NTSC and PAL (the expected angles are derived in the test from the colour-difference coefficients, not read from
the generator); every picture row the decoder wrote is Gray-decoded from the decoder's own OUTPUT picture (snap_probe's
pic dump — not from the input signal, not from the decoder's row stamp) and must carry that row's own truth field/row
code, with ≥ 95 % of the fully in-file truth lines written and the expected picture row shifted by one as a negative
control that must match nothing; invalid `--fs` / `--duration` / `--switch-s` values are
rejected with a clear message. A C compiler that is found but fails to build `snap_probe` FAILS the decoder tests with
the compiler's message; they are skipped only when no C compiler exists at all.

Observation from the click test: cvbs_snap's `|d| > 2.6` click flag sees only part of the injected 2π slips (about
half on the test file): whether a slip crosses 2.6 rad/sample depends on the video level under it.
