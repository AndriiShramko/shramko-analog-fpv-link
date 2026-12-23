# `demod/dsp/s2_rate` — the RXDFE ring byte-rate meter and the short-ring snap

This directory carries two vendored kernels from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) series:
the same upstream and the same vendoring rules (repinned to OpenN3Display dev HEAD; see below). `s2_rate` is the pair of #232: it is
what *detects* the 16-byte ring format that `n3_path_align` then fixes.

## What is vendored

- `demod/dsp/s2_rate/s2_rate.h` + `test_s2_rate.c` — from OpenN3Display
  [`device/analog-sdr/sdr/`](https://github.com/nitinbngowda/OpenN3Display/tree/9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167/device/analog-sdr/sdr),
- `demod/dsp/s2_ring_snap.h` — from the parent directory
  [`device/analog-sdr/`](https://github.com/nitinbngowda/OpenN3Display/tree/9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167/device/analog-sdr),

pinned to commit `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (OpenN3Display dev HEAD, 2026-12-22; GPL-3.0-or-later, Copyright (c)
2026 nitinbngowda) — repinned from the series pin `2fa8927f` (that of #229/#231/#232/#233) to dev HEAD so the prior-art matches current upstream; the only upstream change to `s2_rate.h` since that pin is an expanded comment on class-2 ring ambiguity (behaviour identical). All three files are carried
**unmodified**, verified byte-identical to the pinned commit (`git hash-object` = the API blob
sha `23260e24…` / `25e544af…` / `1ef9fe2c…`). The layout mirrors upstream: the test includes
`../s2_ring_snap.h`, so the snap header sits one directory above the test, exactly as in
`device/analog-sdr/`.

## The problem `s2_rate` solves

Rates are ring bytes per 2^20 DWT cycles of the 624 MHz M7 clock ("q20"). One 15.36 MSPS chain
writes 8 B per sample → 206,488; a 30.72 MSPS chain writes twice that → 412,977. The old rate
meter accepted only `meas < 2 × 206,488 = 412,976`: a true 30.72 MSPS stream sat exactly on
that limit, so it was either dropped or averaged in as a bad 15.36 MSPS rate, and the diagnostic
word never showed it. The kernel is freestanding 32-bit integer math only (no libgcc 64-bit
division on the M7): `rate_meas_q20` measures, `rate_in_band` classifies within ±25 % (the 1x
and 2x windows provably do not overlap), `rate_class` returns 1 = 8 B per 15.36 MSPS sample,
2 = twice that (30.72 MSPS, or a duplicated two-antenna ring), 0 = neither, and `rate_ema`
keeps a 1/8 moving average per class that ignores a measurement of another class.

## The problem `s2_ring_snap` solves

The reader/writer race on the 20 MHz ring with a worst-case poll gap — one full chunk of work
plus one 1 ms tick: the writer must never lap the reader unnoticed. The kernel picks a snap
point that leaves the ring granule aligned, keeps one chunk plus a 1 ms margin, and computes
how many samples to skip so the fill matches; `rate_ring_lapped` says whether a gap of that
many bytes could have lapped the reader (and a huge gap never wraps around to a false "no").

## Why this repo carries it

It is the detector half of the N3 ring-format story (#73, mapped in #230): on DJI Goggles N3
(fw 01.00.0900) the dump engine writes **16 bytes a sample** when ANT2/ANT3 end up with
different path modes — and #232's `n3_path_align` is what moves the odd antenna back to a
shared mode. `path_align_arm` is armed "after the 16-byte format was actually seen";
`rate_class(meas) == 2` is exactly how that is seen, and it is told apart from a true 30.72
MSPS single chain (which is class 2 as well, but at a different ring rate the hook knows). The
short-ring snap addresses the same class of problem as this repo's ring-capture work — #35 (the
capture ring free of the foreign DMA window) and #46 (ring C capture stalls while the drone
transmits): a reader that can be lapped by the writer without noticing. This kernel has no
direct counterpart in this repo, so the vendored host test is itself the validation, as in
#232/#233.

**Integration is the follow-up, not this PR** (like #229/#231/#232/#233): nothing is wired in.
When the N3 hook/daemon path exists, the rate meter feeds the diagnostic word and the
`rate_class == 2` detection arms `n3_path_align`.

## Prior art

Eco-scan 2026-12-19 (gh search repos `RXDFE ring` / `sparrow2 analog` — no new repos; the
N3 analog ecosystem is mapped in #230): the kernels are OpenN3Display's own code. The active
neighbour in the same niche is [TamairNV/analog-n3](https://github.com/TamairNV/analog-n3)
(GPL-3.0-or-later, pushed 2026-12-18; credited in #233 for the gain-template idea) — it has no
ring-rate meter of its own in `sdr/`. Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean
one-way combination under AGPLv3 §13; the vendored files are unmodified and keep their licence.

## The test

`test_s2_rate.c` (vendored) checks two halves:

- **the meter** — over epoch lengths the hook sees (8 ms to 430 ms) at 15.36 and 30.72 MSPS the
  q20 measurement stays within 1e-4 relative of the true rate and `rate_class` returns the right
  class; a short flow is never reported; the 3 ms probe window works; the regression is pinned:
  the old limit sat exactly on the true 30.72 MSPS rate (412,977 ≥ 2 × nominal, and a 12 ppm
  lower reading also passes now); the EMA keeps classes apart, restarts from a stored value of
  another class, and converges; for every rate below 900 000 the 1x and 2x bands do not overlap;
- **the short ring** — on the 20 MHz ring the granule is aligned, the ring leaves the window
  proven clean at 10 MHz and overlaps the bw=5 stock buffers; the snap point leaves room for one
  chunk plus 1 ms (which would lap otherwise); skip and fill stay consistent for 16 B samples
  across the whole ring; warm resume: `rate_bytes` is exact enough that a 1 ms gap resumes and a
  2.1 ms gap restarts at live; a 40 s sweep finds no missed lap; a huge gap never wraps around.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/s2_rate -o build_test_s2_rate.exe demod/dsp/s2_rate/test_s2_rate.c -lm
build_test_s2_rate.exe
```

It prints `test_s2_rate: OK` and exits 0. The `../s2_ring_snap.h` include resolves on its own
(the snap header sits one directory above the test, as upstream). The build artifacts (`*.exe`,
`*.pdb`) are not committed.

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.