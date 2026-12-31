# `demod/dsp/cvbs` — the OpenN3Display analog CVBS decoder

This directory carries the last big kernel of the OpenN3Display vendoring series
(`s2_dcf` #229 / `n3_agc_step` #231 / `n3_path_align` #232 / `n3_gain_map` #233 /
`s2_rate` #234 / `dvr_mjpeg` #235 / `n3_freeze` #236 / `n3_rt_budget` #237 /
`n3_scan_slot` #238 / `n3_log_ring` #239 / `s2_cp_offload` #240 / `sdr_shm3` #241):
the same upstream, the same vendoring rules. cvbs is the one kernel of the series that is
**refreshed past the series pin** — see below (Refs #251).

## What is vendored

The whole `cvbs/` directory is carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/cvbs/`, pinned to tag **`v0.7.0`**, commit
`b5589e73089f2b954ca37b533dcc6fd0d6b8018e` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda).
The base port (#242) used the series pin `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`, then v0.6.1,
then v0.6.3 (`9d6d3bab`); this refresh moves cvbs to v0.7.0 while #229–#241 stay at `2fa8927`,
because v0.7.0 adds genuinely new decoder work — the **Low Latency Mode** (NTSC decoded in six
strips with a shorter end, the last strip scaled while it is decoded, its rows out early: less
latency — commits `5e96b62`/`f2b9729`/`75215d1`/`f2bad63`/`aac3f80`/`52d8e86`/`27d8a1d`), colours
at 20 MHz as strong as at 10 MHz (`6e9c563`), and the decode-thread real-time / deinterlacer /
sync-depth / comb fixes (`6cd76d2`/`4e923bf`/`bd4a43f`/`19e5729`) — the "lower latency" and "Quad
at 20 MHz" the pilots notice. Every file was verified byte-identical to the v0.7.0 blobs
(`git hash-object` = the API blob sha). The files that are byte-identical between v0.6.3 and v0.7.0
(`channel.h`, `cvbs_field.c`, `cvbs_math.h`, `cvbs_std.h`, `test_cvbs_weak.c`) and `video_lock.h`
(identical since `2fa8927`) are unchanged.

The picture with the default settings changes with this version: upstream's own test has new expected
values for all 11 cases, and all 11 differ from the decoder that lay here before. With
`old_way = CVBS_OLD_ALL` upstream's test finds no case that differs from their decoder before
23 December; six NTSC cases still differ from the one that lay here, because a field is now cut
into other strips.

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
- `test_cvbs_quality.c` (new in v0.6.1) — the upstream picture-quality bench for the opt-in
  `weak_adapt` / `chroma_smooth` filters, plus the byte-identity check that keeps those opt-in
  experiments out of the default output. Prints `cvbs quality: ALL PASS`. Its static golden hashes
  were made with gcc -O3 x86-64 baseline and the test's own header says they hold on any compiler
  that does not contract FMA (the generator uses the decoder's libm-free `cvbs_math.h`), so on a
  host it is built with the matching baseline target (`-target x86_64-windows-gnu` on Windows,
  `x86_64-linux-gnu` on Linux — zig cc's native target enables FMA on AVX2 hosts, which would move
  the noisy cases): all 11 golden hashes then match, which shows on each platform that the
  build here gives the picture of upstream's v0.7.0, not that this picture is the one of an earlier version. Elsewhere (macOS, aarch64) it is built with
  `-DN3_NO_GOLDEN`: the in-binary opt-in invariance and the quality bench still run.

All three were built with zig cc on x86 (the scalar fallback) and pass with exit 0. The build
artifacts (`*.exe`, `*.pdb`) are not committed.

They also run under the repo's pytest runner via `tests/test_cvbs_dsp.py` (the module fixture
builds and runs the three concurrently): `pytest tests/test_cvbs_dsp.py` = 3 passed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/cvbs -o build_test_cvbs.exe demod/dsp/cvbs/test_cvbs.c demod/dsp/cvbs/cvbs.c demod/dsp/cvbs/cvbs_sync.c demod/dsp/cvbs/cvbs_line.c demod/dsp/cvbs/cvbs_field.c demod/dsp/cvbs/cvbs_yuv.c -lm
build_test_cvbs.exe            # prints "cvbs: ALL PASS"

python -m ziglang cc -O3 -I demod/dsp/cvbs -o build_test_cvbs_weak.exe demod/dsp/cvbs/test_cvbs_weak.c demod/dsp/cvbs/cvbs.c demod/dsp/cvbs/cvbs_line.c demod/dsp/cvbs/cvbs_field.c demod/dsp/cvbs/cvbs_yuv.c -lm
build_test_cvbs_weak.exe       # prints "cvbs weak: ALL PASS"

python -m ziglang cc -O3 -target x86_64-windows-gnu -I demod/dsp/cvbs -o build_test_cvbs_quality.exe demod/dsp/cvbs/test_cvbs_quality.c demod/dsp/cvbs/cvbs.c demod/dsp/cvbs/cvbs_sync.c demod/dsp/cvbs/cvbs_line.c demod/dsp/cvbs/cvbs_field.c demod/dsp/cvbs/cvbs_yuv.c -lm
build_test_cvbs_quality.exe    # prints "cvbs quality: ALL PASS" (golden hashes included; on Linux use -target x86_64-linux-gnu, elsewhere -DN3_NO_GOLDEN)

pytest tests/test_cvbs_dsp.py -q   # builds and runs all three concurrently; 3 passed
```

(`test_cvbs_weak.c` includes `cvbs_sync.c` itself for the static `acq_smooth()`, so `cvbs_sync.c`
is not passed to the linker for that target.)

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code into
it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the vendored files
keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.