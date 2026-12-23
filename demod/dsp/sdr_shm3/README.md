# `demod/dsp/sdr_shm3` — the SHM v3 ABI for native-resolution analog video

This directory carries one vendored header from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) /
`s2_rate` (#234) / `dvr_mjpeg` (#235) / `n3_freeze` (#236) / `n3_rt_budget` (#237) /
`n3_scan_slot` (#238) / `n3_log_ring` (#239) / `s2_cp_offload` (#240) series: the same
upstream, the same pin, the same vendoring rules.

## What is vendored

`sdr_shm3.h` is carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (OpenN3Display dev HEAD, 2026-12-22; GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— repinned from the series pin `2fa8927f` to dev HEAD so the prior-art matches current upstream (the only upstream change since is a documentation comment on the `ts_us` latency semantics; the ABI layout is unchanged). The file was verified
byte-identical to the pinned commit (`git hash-object` = the API blob sha `e4bc5226…`).

## What it is

SHM v3: the native-resolution analog video shared between **s2_sdr_daemon** (writer) and
**mod_sdr_view** (reader) at `/tmp/odji-sdr-shm.bin`. Types only, plain C base types: it is
included by the freestanding daemon (`sdr/s2_sdr_daemon.c`), by the Android mod and by the host
tests. The daemon publishes the deinterlaced frame at its native size (640x480 NTSC, 640x576
PAL) or a single field tagged `FIELD|parity` (BOB/RAW), and the presenter scales it **once**,
filtered, straight into the 1920x1080 OLED surface; non-video screens (scan card, legacy UI)
stay 640x360 tagged `UI` and use the exact 3x path.

Three slots rotate. The build slot is always the one committed two commits ago, so a presenter
still reading the previous commit is never overwritten. The per-slot **seqlock**: the writer
stores `slot.gen` (the new field id) **before** touching its pixels, then raises `rows_ready` as
rows become final; a reader samples `gen`, reads the rows below `rows_ready`, issues an acquire
fence and re-checks `gen` — a change means the slot was recycled under it, and that read is
dropped. The header's own `_Static_assert`s pin the block's layout (`sdr_shm3_slot_t` is 64 B,
`slot` at 0x80, `ovl` at 0x200, `pixels` at 0xa200), and it carries two small inline helpers:
`sdr_shm3_next_slot` (the build-slot rotation) and `sdr_shm3_frame_rows_ready` (which stored rows
map to renderable frame rows, for progressive and `FIELD` frames with either parity).

## Why this repo carries it

It is the SHM v3 ABI for the analog video path (#73, mapped in #230): the interface
**s2_sdr_daemon** (the writer — this repo's OpenDJI patch base) and **mod_sdr_view** (the reader
— the OpenDJI UI mod) share when the daemon publishes the analog picture to the viewer. Both
sides are in this repo's OpenDJI orbit. Note that OpenDJI carries its own, different
`canvas_shm.h`; `sdr_shm3.h` is OpenN3Display's SHM v3, so there is no duplication. When the
N3/G3 hook/daemon path is wired up to publish the analog picture, this is the contract both sides
implement. It has no direct counterpart in this repo, so the host test below pins the contract
(constants, layout, slot rotation, frame-row mapping, seqlock) rather than comparing against an
existing implementation.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new SHM-ABI repos in the niche; the N3 analog
ecosystem is mapped in #230): the header is OpenN3Display's own code. OpenDJI (LAP87, MIT)
carries a different shared-memory ABI (`canvas_shm.h`); nothing of theirs is copied here.
Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean one-way combination under AGPLv3 §13;
the vendored file is unmodified and keeps its licence.

## The test

`test_sdr_shm3.c` is **ours** (AGPL-3.0-or-later) — the header carries no function bodies beyond
two small inline helpers, so the test pins the contract the two sides agree on:

- the **ABI constants** keep the values the daemon and the viewer were built against (the `3MHS`
  magic, the version, the 640x576 geometry, the three slots, the overlay / UI canvas, the
  `SHM3_FMT_*` format flags and the `SHM3_PRESENT_*` / `SHM3_SCALER_*` menu modes);
- the **layout** the header's `_Static_assert` already fixes at compile time is re-checked at run
  time (`sdr_shm3_slot_t` is 64 B, `slot` 0x80, `ovl` 0x200, `pixels` 0xa200, the futex word at
  0x20), so a future edit that moves a field fails this test, not only a build;
- **`sdr_shm3_next_slot`** really rotates the three build slots (0→1→2→0, and three steps come
  home) — the one committed two commits ago;
- **`sdr_shm3_frame_rows_ready`** maps stored rows to renderable frame rows the way the comment
  describes: a progressive frame returns every stored row (clamped to h); a full `FIELD` returns
  2*h; a `FIELD` with fewer than two stored rows returns 0; and for a partial `FIELD` it returns
  2*(rows_ready-1) for even parity and 2*(rows_ready-1)+1 for odd parity;
- the **per-slot seqlock** the header documents works: the writer stores `gen` before the pixels
  and raises `rows_ready`; a reader whose `gen` did not change keeps its read, and a slot
  recycled under it (a new `gen`) is detected and dropped.

It prints `sdr_shm3: ABI OK` and exits 0. The build artifacts (`*.exe`, `*.pdb`) are not
committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/sdr_shm3 -o build_test_sdr_shm3.exe demod/dsp/sdr_shm3/test_sdr_shm3.c
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored file keeps its GPL-3.0-or-later licence and is not modified; the test is ours
(AGPL-3.0-or-later). See `THIRD_PARTY.md`.