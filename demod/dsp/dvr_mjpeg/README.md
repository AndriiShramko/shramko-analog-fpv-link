# `demod/dsp/dvr_mjpeg` — the freestanding MJPEG-in-AVI DVR encoder

This directory carries one vendored kernel from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) /
`s2_rate` (#234) series: the same upstream, the same pin, the same vendoring rules. It is the
largest kernel of the series so far — a complete DVR encoder, not a single DSP step.

## What is vendored

`dvr_mjpeg.h` and `test_dvr_mjpeg.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— the same pin as #229/#231/#232/#233/#234. Both files were verified byte-identical to the
pinned commit (`git hash-object` = the API blob sha `2836b75f…` / `8f68e56a…`). The header
credits its own lineage: *"Original code for AnalG3N (based on OpenDJI)"* — OpenDJI is MIT, and
the file is GPL-3.0-or-later, so the combination below stays clean.

## What it is

A freestanding, zero-libc baseline **MJPEG-in-AVI DVR encoder** for analog FPV: 640x360
ARGB8888 frames → a standard `.avi` on the SD card. It is designed to compile both in the
freestanding ARM64 `s2_sdr_daemon` (`-nostdlib -nostdinc`) and in a standard host C unit test.
The hot loop is integer-only — an AAN 8x8 forward DCT with zero float — over the standard Annex
K JPEG quantization and Huffman tables (YCbCr 4:2:0, quality ~80, crisp FPV OSD text), and the
container is RIFF AVI 1.0 with periodic header checkpoints and a full `idx1` seek table written
on close. The NEON path (bit-identical, the same integer math as the scalar code) sits behind an
`__aarch64__` guard; on any other host the scalar fallback is used (`DVR_NEON 0`), which is what
the host test exercises.

## Why this repo carries it

It is the DVR recording half of the analog story (#73, mapped in #230): the neighbour in the
same niche, [TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0-or-later,
pushed 2026-12-18), ships a *hardware* H.264 DVR for the N3; this is the software baseline that
needs no hardware encoder and runs inside the same freestanding daemon. This repo's video writer
(`sdr_plane_out.c`, ported from the natartos eyepiece bridge) writes video frames out, but there
is no on-goggles recording encoder here yet — this kernel is that missing piece, vendored so the
N3 hook/daemon path can use it when it is wired up. It has no direct counterpart in this repo,
so the vendored host test is itself the validation, as in #232/#233/#234.

**Integration is the follow-up, not this PR** (like #229/#231/#232/#233/#234): nothing is wired
in. When the N3 hook/daemon path exists, the DVR feed (640x360 ARGB8888) goes through
`dvr_encode_jpeg_argb` + `dvr_build_avi_header` into a clip on the SD card.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new DVR repos in the niche; the N3 analog ecosystem is
mapped in #230): the kernel is OpenN3Display's own code, *"based on OpenDJI"* (MIT) per its
header. The active neighbour is [TamairNV/analog-n3](https://github.com/TamairNV/analog-n3)
(GPL-3.0-or-later, pushed 2026-12-18) with a hardware H.264 DVR — a different approach (HW
encoder vs this software baseline); nothing of theirs is copied here. Licence: GPL-3.0-or-later →
AGPL-3.0-or-later is a clean one-way combination under AGPLv3 §13; the vendored files are
unmodified and keep their licence.

## The test

`test_dvr_mjpeg.c` (vendored) builds a 640x360 ARGB8888 framebuffer (colour bars over a greyscale
gradient), then checks two things:

- **the JPEG encoder** — `dvr_encode_jpeg_argb` returns a size inside the cap and the stream
  starts with the SOI marker (`FF D8`) and ends with the EOI marker (`FF D9`);
- **the AVI container** — `dvr_build_avi_header` produces the exact RIFF 1.0 layout: `RIFF`/`AVI `
  at the head, `avih`, `strh` with the `MJPG` fourcc, `strf`, a `JUNK` pad and the `LIST`/`movi`
  container, and a strict walk of the RIFF chunks confirms the exact container offsets
  (`20 + hdrl_sz == 212`, `96 + strl_sz == 212`, `220 + junk_sz == 228`).

It prints `test_dvr_mjpeg: OK (NEON=0 640x360 JPEG=… bytes)` and exits 0 — `NEON=0` confirms the
scalar fallback is what ran on the x86 host.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/dvr_mjpeg -o build_test_dvr_mjpeg.exe demod/dsp/dvr_mjpeg/test_dvr_mjpeg.c -lm
build_test_dvr_mjpeg.exe
```

On an x86 host the `__aarch64__` guard selects the scalar path, so no ARM headers are needed. The
build artifacts (`*.exe`, `*.pdb`) are not committed.

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.