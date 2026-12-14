# Recorded test inputs

Six short I/Q recordings of a real analog FPV signal, so you can work on the decoders without goggles or a drone.
Five of them are an analog quad's camera indoors, with its OSD on screen, sent by the quad's 5.8 GHz FM video
transmitter and received by the RF chip inside DJI goggles (the receiver path described in
[`../cvbs_snap/README.md`](../cvbs_snap/README.md)). The sixth, `hx_5840`, is a 5.8 GHz channel cut from an open
HackRF sweep dataset by another author and resampled into the same format (see below). The video is NTSC: the
decoder measures one line as 63.55 µs and fills a 240-row field.

All numbers below were printed by the decoder at commit `1aa4056` of this repository. `hx_5840` is newer: its
numbers come from the decoder at the current head, which still reproduces `s8_1`.

Older notes ([`HERRINGBONE-2026-12-08.md`](../cvbs_snap/HERRINGBONE-2026-12-08.md),
[`../cvbs_snap/README.md`](../cvbs_snap/README.md), [`docs/latency/DECISIONS.md`](../../docs/latency/DECISIONS.md))
quote 63, 143 and 102 lines for `b5_0c` DIV, `t_a0c` MRC and `t_a0c` lane 1. Those come from the decoder before the
per-line field-parity fix (Q1, `1aa4056`): the decoder at `76ae499` prints exactly those numbers on these files.

## Files

| File | Bytes | Layout | Antenna | Sample rate | Samples | Duration |
|---|---|---|---|---|---|---|
| `s8_1.iq` | 671 744 | single, `[I,Q]` | mask `0x08` (`ant3`) | 15.36 MS/s | 167 936 | 10.93 ms, about 172 lines |
| `s8_6.iq` | 671 744 | single, `[I,Q]` | mask `0x08` (`ant3`) | 15.36 MS/s | 167 936 | 10.93 ms, about 172 lines |
| `s4_3.iq` | 671 744 | single, `[I,Q]` | mask `0x04` | 15.36 MS/s | 167 936 | 10.93 ms, about 172 lines |
| `t_a0c.iq` | 1 310 720 | pair, `[Ia,Qa,Ib,Qb]` | mask `0x0c` (both) | 15.36 MS/s | 163 840 | 10.67 ms, about 168 lines |
| `b5_0c.iq` | 1 343 488 | pair, `[Ia,Qa,Ib,Qb]` | mask `0x0c` (both) | **30.72 MS/s** | 167 936 | 5.47 ms, about 86 lines |
| `hx_5840.iq` | 2 097 152 | single, `[I,Q]` | HackRF One, single chain | 15.36 MS/s (from 20) | 524 288 | 34.13 ms, about 537 lines |

Total 6 766 592 bytes (6.45 MiB).

- **Format.** Raw signed 16-bit little-endian integers, no header. Complex baseband from the receiver's 12-bit ADC:
  every value is within ±2048. `single` files hold one complex sample per 4 bytes (`I`, then `Q`). `pair` files
  hold one sample of each of the two receive chains per 8 bytes: `Ia, Qa` is lane 0 and `Ib, Qb` is lane 1, taken at
  the same instant. `hx_5840` uses the same `single` layout and int16 range; its values were rescaled from the
  dataset's float32 I/Q (see below).
- **Antenna.** The mask is the receiver antenna selection the capture was taken with (`s8_` = `0x08`, `s4_` =
  `0x04`, `_0c` = both). Which physical antenna feeds lane 0 and which feeds lane 1 in the pair files is not
  verified. `hx_5840` has no mask: it is one HackRF One receive chain.
- **Sample rate.** `b5_0c` is 30.72 MS/s. Even when the decoder is given 15.36 MS/s as a hint, it rejects that rate
  for this file (lane 1, `mrc`, `div`) and measures 30.72 MS/s, with 1952.38 samples per line (63.55 µs). At 15.36 MS/s that line would be
  127 µs long, which is no video standard. The other four files measure 976.0–976.2 samples per line at 15.36 MS/s.
  `hx_5840` is stored at 15.36 MS/s, resampled from the dataset's 20 MS/s.
- **Channel.** The five goggles captures were taken on R1, 5658 MHz, the channel the receiver locked to in this
  session. The tuning was not logged separately for each file. `hx_5840` is the 5840 MHz channel of its sweep.

Reading a file in Python:

```python
import numpy as np
v = np.fromfile("s8_1.iq", dtype="<i2")
z = v[0::2] + 1j * v[1::2]               # single
# pair: v = v.reshape(-1, 4); za = v[:, 0] + 1j * v[:, 1]; zb = v[:, 2] + 1j * v[:, 3]
```

## What the decoder gets

`cvbs_snap` on each whole file. For the ~11 ms goggles files a snapshot holds about 172 of the 262.5 lines of an
NTSC field (`b5_0c` about 86), so their "lines" is out of that, not out of 240. `hx_5840` is a longer 34 ms capture
(about 537 lines in its snapshot); its signal is intermittent, so the decoder writes 137 of the field's 240 rows.

| File | Lane | Lines written | Rejected | FM clicks | H / EQ / broad pulses | V-sync found |
|---|---|---|---|---|---|---|
| `s8_1` | – | **156** | 0 | 0 ‰ | 163 / 12 / 6 | yes |
| `s8_6` | – | **149** | 0 | 0 ‰ | 163 / 12 / 6 | yes |
| `s4_3` | – | **0** | 0 | 26 ‰ | 68 / 11 / 0 | no |
| `t_a0c` | 0 | 0 | 98 | 37 ‰ | 107 / 20 / 6 | yes |
| `t_a0c` | 1 | 101 | 26 | 4 ‰ | 142 / 16 / 6 | yes |
| `t_a0c` | `mrc` | **142** | 1 | 0 ‰ | 158 / 13 / 6 | yes |
| `t_a0c` | `div` | **142** (keeps MRC, lane quality 0.729 / 0.327) | 1 | 0 ‰ | 158 / 13 / 6 | yes |
| `b5_0c` | 0 | 0 (no sync pulses found) | 0 | 4 ‰ | 0 / 0 / 0 | no |
| `b5_0c` | 1 | **62** | 0 | 0 ‰ | 76 / 12 / 6 | yes |
| `b5_0c` | `mrc` | 23 | 1 | 0 ‰ | 35 / 37 / 1 | yes |
| `b5_0c` | `div` | **62** (picks lane 1, quality 0.297 / 0.0001) | 0 | 0 ‰ | 76 / 12 / 6 | yes |
| `hx_5840` | – | **137** | 0 | 0 ‰ | 159 / 6 / 6 | yes |

What each file is good for:

- `s8_1`, `s8_6`: clean single-antenna pictures. `s8_1` sits on the other field parity (fraction 0.499 of a line)
  than `s8_6` (0.000), so together they test field-parity handling.
- `s4_3`: an overloaded antenna. The ADC reaches full scale (2047), there are FM clicks and no V-sync in the
  snapshot, and the decoder writes nothing. A good file for click handling and overload work.
- `t_a0c`: two antennas where neither alone is good. Lane 0 gives nothing, lane 1 gives 101 lines, and both combined
  (MRC) give 142. The two lanes also have different discriminator scales (sync tip −1.25 vs −1.30 rad/sample, blank
  −0.27 vs −0.70), see [`../cvbs_snap/HERRINGBONE-2026-12-08.md`](../cvbs_snap/HERRINGBONE-2026-12-08.md).
- `b5_0c`: one antenna clean, the other distorted, at 30.72 MS/s. Plain MRC lets the bad lane spoil the picture
  (23 lines), diversity picks the clean lane (62 lines).
- `hx_5840`: the one recording not from the goggles — a 34 ms single-chain capture from an open HackRF dataset (see
  below). Its signal is intermittent, so the decoder writes 137 of the field's 240 rows, but with no clicks and no
  rejected lines. A good out-of-dataset input and for intermittent-signal work.

## Where the files come from

Each file was cut from a raw ring dump read over USB from the goggles on 2026-12-08 (1 998 848 bytes; `t_a0c`
1 966 080). Part of that ring, bytes `0x28000`–`0xA0000`, is written by another DMA producer of the goggles'
firmware, and its contents are not ours to publish. **No byte of that region is in these files.**

The cut uses the decoder's own `cvbs_snap_find_run()` exactly as `test_cvbs_snap.c` calls it (unroll offset 0,
excluded window `0x28000`–`0xA0000`, pair flag for the pair files). For all five dumps it returned the run from ring
byte `0xA0000` to the end of the dump, which lies wholly after the excluded window. Only those bytes were written.
For the single files the two always-zero int16 of each ring step (`[I,Q,0,0]`) were dropped.

Checks that were run:

- Every sample of every run, not just the ones `find_run` samples: no value beyond ±2048; in single files the
  second lane was zero at every step, in pair files non-zero at every step.
- Each file is byte for byte the run of its dump (single: with the zero lane removed).
- Decoding each file gives exactly the same result as `test_cvbs_snap` on the original dump: the same sample rate,
  line length, pulse counts, clicks, lines, rejected lines, lane weights, levels and field parity, in all 22 runs (each
  file and lane, with and without `FS_AUTO`).
- No time seam inside `s8_1`, `s8_6`, `t_a0c`, `b5_0c`: every interval between consecutive sync pulses sits on the
  half-line grid (180, 180, 176 and 93 intervals, worst 0.015 of a half-line). `s4_3` has one interval of 2.80
  half-lines (samples 39 991–41 358) and five more with up to 0.08 jitter. Because it is overloaded, this may be a
  mis-sliced pulse or a short gap in the samples. **Not resolved**, so do not use `s4_3` for timing work.

**`hx_5840`** is the one recording not from the goggles. It is a cut of the open dataset **FPV Analogue Video IQ
Dataset** by Yelyzaveta Mashchenko (Zenodo, 2026), licensed
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): record <https://zenodo.org/records/19870020>, DOI
[10.5281/zenodo.19870020](https://doi.org/10.5281/zenodo.19870020). That dataset sweeps 100–5980 MHz in 20 MHz
steps with a HackRF One at 20 MS/s, taking ten 262 144-sample captures per frequency. `hx_5840.iq` is a 34 ms cut
of the 5840 MHz channel of the sweep `sweep_20260407_184542` — the dataset's id 6, a quad transmitting at 25 mW
1.5 m away indoors with the "drone on all the time". It was resampled 20 → 15.36 MS/s
(`scipy.signal.resample_poly`, ratio 96/125) and rescaled from the dataset's float32 I/Q into the same ±2048 int16
range as the goggles captures, so the decoder reads it like the others; those two steps are the only changes made to
the data. Every value is within ±2047 by construction, and decoding it with `decode_data.c` at the current head
gives the `lines=137, rej=0, clicks=0/1000, L=976.17` reported above.

Why these `.iq` files are in git at all: the root `.gitignore` blocks every `*.iq` file, because device captures
and dumps must not be committed. [`.gitignore`](.gitignore) in this folder is the one reviewed exception. It
re-allows `*.iq` in this folder only, for the files listed above — the five clean I/Q runs of the goggles dumps and
the `hx_5840` cut from the open dataset — checked as described above.

## Running the decoder on them

`test_cvbs_snap` reads raw ring dumps: it unrolls the ring, searches the clean run and skips ring bytes
`0x28000`–`0xA0000`. These files are already the clean run, so that window would cut out their middle. Use
[`decode_data.c`](decode_data.c) instead. It feeds each file straight to `cvbs_snap_decode_i16` with the right
stride, takes the same `LANE` and `FS_AUTO` settings and prints the same fields as `test_cvbs_snap`.

```sh
# from the repository root; zig as the C compiler: python -m pip install ziglang
python -m ziglang cc -O2 -I demod/cvbs_snap -o decode_data demod/data/decode_data.c demod/cvbs_snap/cvbs_snap.c

./decode_data s8.pgm demod/data/s8_1.iq single demod/data/s8_6.iq single   # two snapshots into one field
LANE=mrc ./decode_data t.pgm demod/data/t_a0c.iq pair                      # LANE=0|1|mrc|div for pair files
LANE=div FS_AUTO=1 ./decode_data b.pgm demod/data/b5_0c.iq pair            # FS_AUTO=1: detect the sample rate
./decode_data hx.pgm demod/data/hx_5840.iq single                          # the HackRF dataset cut
```

Expected line for the first file: `fs=15360000 L=976.17 H=163 EQ=12 BR=6 vref=1 clicks=0/1000 lines=156`.
`s8_1` and `s8_6` together end with `field rows filled 240/240`. The output is a 640 × 240 grey PGM of the field.

Check the files after download:

```sh
cd demod/data && sha256sum -c SHA256SUMS.txt
```

| File | SHA-256 |
|---|---|
| `s8_1.iq` | `82f9c2816b8940e61bd66d0e1a69fd787372401de78c3bb3a4083ef8dd67294a` |
| `s8_6.iq` | `59a3524be2cfd7107796c601502f20543097109a6001db1fc39d680174938173` |
| `s4_3.iq` | `9ade6407cb44911323b3f8e75b2f1b326bcfca8aea21ea73afded2d0f3ba6f40` |
| `t_a0c.iq` | `3ba93ead623bcf0b6cef839375b82c912bc6171369d8f3becaeaca03dfa46e9d` |
| `b5_0c.iq` | `8d7856440cec2960630006f1d4cf610a90dfc80fda542e32dcd46b86c7d08221` |
| `hx_5840.iq` | `9073978b47e5d5ed993b802ce82435b94a5fb60a4a96f34d9c44128073fb82f1` |

## Licence

The recordings (`*.iq`) are licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
The five goggles captures (`s8_1`, `s8_6`, `s4_3`, `t_a0c`, `b5_0c`) are attributed to
**"Shramko Analog FPV Link"**, with a link to <https://github.com/AndriiShramko/shramko-analog-fpv-link>.
`hx_5840` is derived from **Yelyzaveta Mashchenko, "FPV Analogue Video IQ Dataset", Zenodo, 2026, DOI
[10.5281/zenodo.19870020](https://doi.org/10.5281/zenodo.19870020)** (CC BY 4.0); the resampling and rescaling
described above are the only changes made to it. `decode_data.c` is code and is under the repository's licence
([`LICENSE`](../../LICENSE), AGPL-3.0-or-later).