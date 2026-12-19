# `demod/dsp/cvbs` — the OpenN3Display analog CVBS decoder

This directory carries the last big kernel of the OpenN3Display vendoring series
(`s2_dcf` #229 / `n3_agc_step` #231 / `n3_path_align` #232 / `n3_gain_map` #233 /
`s2_rate` #234 / `dvr_mjpeg` #235 / `n3_freeze` #236 / `n3_rt_budget` #237 /
`n3_scan_slot` #238 / `n3_log_ring` #239 / `s2_cp_offload` #240 / `sdr_shm3` #241):
the same upstream, the same pin, the same vendoring rules.

## What is vendored

The whole `cvbs/` directory is carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/cvbs/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— the same pin as #229/#231/#232/#233/#234/#235/#236/#237/#238/#239/#240/#241. Every file was
verified byte-identical to the pinned commit (`git hash-object` = the API blob sha, on the working
copy and on the staged index).

`demod/dsp/video_lock.h` is carried with it (same upstream, same pin): the upstream test
`test_cvbs.c` includes it as `../video_lock.h`, so the decoder and its test dependency ship
together. It is also one of the series' remaining small kernels (video-lock detection).

## What it is

A complete analog FPV composite-video (CVBS) decoder for the **int8 FM-baseband stream**: one
signed byte per sample, the FM discriminator output (127 codes = pi rad/sample) at 15.36, 10.24 or
7.68 MSPS, read in place from the daemon's ring through a `cvbs_view_t` (absolute sample positions;
gap-fill holes left by the radio DMA are blank-filled and listed in the view). It acquires the H/V
grid, recovers the colour subcarrier and burst, deinterlaces (BOB / ELA / weave / adaptive), and
finishes a field strip by strip (4 per field by default), concealing missing rows per strip so
staged rows are final. The output is one field at a time — 640x240 NTSC / 640x288 PAL, ARGB8888
(QUALITY preset) or YUV rows (HYBRID preset) — with picture tuning (despike, mono comb, contrast /
brightness / gamma / sharpness) behind an `ext_magic` gate. The NEON fast paths are all under
`#if defined(__aarch64__)`; on x86 the scalar fallback is used, so the decoder and its tests build
and run unchanged on a host.

## Why this repo carries it

It is the live CVBS decoder for the N3/G3 daemon-ring path (#73, mapped in #230): the piece that
turns the Sparrow2 FM-baseband ring into presentable analog video fields. It complements, and does
not replace, this repo's own `demod/cvbs_snap` (the snapshot decoder) and `demod/stream` (the
streaming path); it is the reference implementation the hook/daemon flow can adopt when the analog
picture is wired up. It has no direct counterpart in this repo, so the upstream test suite below is
the contract, carried unmodified.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new full-CVBS-decoder repos in the niche; the N3 analog
ecosystem is mapped in #230): the decoder is OpenN3Display's own code. This repo's `demod/cvbs_snap`
and `demod/stream` are independent (ours, AGPL-3.0-or-later); nothing of theirs is copied here and
nothing of ours is copied in. Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean one-way
combination under AGPLv3 §13; the vendored files are unmodified and keep their licence.

## The test

The upstream test suite is carried **unmodified** and is the contract:

- `test_cvbs.c` — the generator + decoder contract: NTSC/PAL clean, holes, CNR 20 dB, motion, VBI
  burst origin/parity, stream gaps, level drift, the deinterlacer kernels, the despiker, the mono
  comb, contrast/brightness/gamma and sharpness, and the strip counts. Prints `cvbs: ALL PASS`.
- `test_cvbs_weak.c` — lock on weak signals (down to 6 dB) and colour fade-out, no lock on noise;
  reuses the generator of `test_cvbs.c`. Prints `cvbs weak: ALL PASS`.

Both were built with zig cc on x86 (the scalar fallback) and pass with exit 0. The build artifacts
(`*.exe`, `*.pdb`) are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/cvbs -o build_test_cvbs.exe demod/dsp/cvbs/test_cvbs.c demod/dsp/cvbs/cvbs.c demod/dsp/cvbs/cvbs_sync.c demod/dsp/cvbs/cvbs_line.c demod/dsp/cvbs/cvbs_field.c demod/dsp/cvbs/cvbs_yuv.c -lm
build_test_cvbs.exe            # prints "cvbs: ALL PASS"

python -m ziglang cc -O3 -I demod/dsp/cvbs -o build_test_cvbs_weak.exe demod/dsp/cvbs/test_cvbs_weak.c demod/dsp/cvbs/cvbs.c demod/dsp/cvbs/cvbs_line.c demod/dsp/cvbs/cvbs_field.c demod/dsp/cvbs/cvbs_yuv.c -lm
build_test_cvbs_weak.exe       # prints "cvbs weak: ALL PASS"
```

(`test_cvbs_weak.c` includes `cvbs_sync.c` itself for the static `acq_smooth()`, so `cvbs_sync.c`
is not passed to the linker for that target.)

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code into
it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the vendored files
keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.