# Raw receiver dumps from the drone windows of 10-11 December 2026

Eight short raw dumps straight from the radio core of my DJI Goggles 3 (firmware 01.00.1400). They were taken with the
drone off and on, at two taps of the receive chain: `post` (what our stream kernel reads) and `adc` (earlier in the
chain). They are for one question: **why do the samples collapse onto one line when the receiver overloads?** See the
task in [docs/contribute/TASKS.md](../../../docs/contribute/TASKS.md). Licence: CC BY 4.0, like the rest of
[`demod/data`](../README.md).

These are raw dumps, not cleaned runs like the five files one folder up. Read the layout notes before you trust a
number.

## Files

All were taken on R1 (5658 MHz, tuning word `0x09a8`) with the antenna mask `0x04` (one antenna). All were taken at
DJI's stock receiver gain (`r25` = 22): none at gain index 0, the setting that gives the clean picture in v0.2.

| File | Bytes | Window | Drone | Distance | Tap | Band-width word |
|---|---|---|---|---|---|---|
| `w5-near-on-post.iq` | 245 760 | 5 (10 Dec, 23:56) | on | 30-50 cm, camera on a laptop screen | post | 4 |
| `w5-off-post.iq` | 245 760 | 5 (23:27) | off | - | post | 4 |
| `w5-off-adc.iq` | 491 520 | 5 (23:28) | off | - | adc | 4 |
| `w5-off-post-bw5.iq` | 491 520 | 5 (23:28) | off | - | post | 5 |
| `w6-mid-on-adc.iq` | 491 520 | 6 (11 Dec, 00:25) | on | 3-5 m, camera on the room | adc | 4 |
| `w6-off-adc.iq` | 491 520 | 6 (00:17) | off | - | adc | 4 |
| `w7-near-on-post.iq` | 245 760 | 7 (00:41) | on | 30-50 cm, camera on a laptop screen | post | 4 |
| `w7-off-post.iq` | 245 760 | 7 (00:31) | off | - | post | 4 |

SHA-256 of each file: [SHA256SUMS.txt](SHA256SUMS.txt). The post-tap dump of window 6 (drone on, 3-5 m) was not
kept, so there is no post/adc pair taken at the same moment with the drone on.

## Layout (what we know and what we do not)

- Signed 16-bit little-endian integers, no header. Every value is within ±2047 (a 12-bit converter).
- **post tap, settled:** 8 bytes per step, `[I_a, Q_a, I_b, Q_b]`, at **15.36 MS/s**. With mask `0x04` only lane `a`
  is written. Lane `b` holds zeros plus one or more stale blocks (old samples left in the ring): ignore it. A
  245 760-byte file is 30 720 steps = 2.000 ms. How we settled the rate: the FM sync-tip level of this dump matches
  the stream recording of the same window at 15.36 MS/s, and is twice too high at 30.72. About 1.3 % of the steps
  repeat the step before them, in runs of up to 20 or more: a ring or DMA artefact.
- **adc tap, NOT settled:** the files are twice as long for the same capture command. Read as the same 8-byte layout,
  lane `a` gives the numbers below, but the rate and whether the samples are mixed to the same centre frequency are
  open questions. Settling this is part of the task.
- Our hook source that makes these dumps (the `CMD_IQ_STREAM_RAW` path) is public in the v0.1 release source:
  [`s2_ap_hook.c`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/release/v0.1-alpha/release/v0.1/source/hook_r9/s2_ap_hook.c).
  Its comment on the post tap ("RXDFE post-filter (30.72 MSPS/ant, DC-removed)", line 1768) does not hold for
  band-width word 4, which the same file maps to 15.36 MS/s (line 110).

## First numbers (lane a, read with the 8-byte layout)

Circularity is `|mean(z²)| / mean(|z|²)` after removing the mean: about 0 for a clean FM carrier or noise, 1 when all
samples lie on one line through the origin.

| File | rms | Share with I or Q at ±2047 | Circularity (whole file) | Per 1024 steps: median / p90 |
|---|---|---|---|---|
| `w5-near-on-post` | 1881 | 0.016 % | **0.778** | 0.95 / 0.96 |
| `w7-near-on-post` | 1888 | 0.062 % | **0.801** | 0.97 / 0.99 |
| `w5-off-post` | 67 | 0 | 0.021 | 0.05 / 0.10 |
| `w7-off-post` | 83 | 0 | 0.240 | 0.06 / 0.18 |
| `w5-off-post-bw5` | 68 | 0 | 0.016 | 0.05 / 0.11 |
| `w6-mid-on-adc` | 2569 | **100 %** | 0.034 | 0.08 / 0.37 |
| `w6-off-adc` | 93 | 0 | 0.231 | 0.17 / 0.39 |
| `w5-off-adc` | 94 | 0 | 0.287 | 0.15 / 0.38 |

What this shows, and what it does not:

- With the drone close, the post tap is collapsed: the samples lie along one axis (in our earlier analysis at about
  42°). A per-block I/Q correction does not bring the picture back, so it is not a plain I/Q imbalance.
- At the adc tap with the drone at 3-5 m, **every step has I or Q pinned at ±2047**: the converter sits at its limit
  the whole time, but the samples still go round (circularity 0.03). If this tap really is the converter output, the
  front end is driven into hard limiting at stock gain, and a later stage turns the limited signal into the collapse.
  This is a first look, not a finding.
- At gain index 0 the picture is clean (0.4-0.8 % noisy lines in windows 6 and 7), so the collapse comes with
  overload. We have no dumps at gain 0 yet.

Reading a file in Python:

```python
import numpy as np
v = np.fromfile("w7-near-on-post.iq", dtype="<i2").reshape(-1, 4)
z = v[:, 0] + 1j * v[:, 1]        # lane a; lane b is not written with mask 0x04
```
