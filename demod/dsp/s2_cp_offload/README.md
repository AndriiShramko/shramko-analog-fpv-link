# `demod/dsp/s2_cp_offload` — the lock-free ABI between the Sparrow2 AP and CP

This directory carries one vendored header from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) /
`s2_rate` (#234) / `dvr_mjpeg` (#235) / `n3_freeze` (#236) / `n3_rt_budget` (#237) /
`n3_scan_slot` (#238) / `n3_log_ring` (#239) series: the same upstream, the same
vendoring rules. This header is refreshed past the series pin to OpenN3Display dev HEAD — see below. It is the
largest of the series' remaining pieces — and the one that ties the others together.

## What is vendored

`s2_cp_offload.h` is carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (OpenN3Display dev HEAD, 2026-12-22; GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda).
The base port used the series pin `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`, then tag v0.6.3 (`9d6d3bab`); this repin moves
the ABI header to dev HEAD so the prior-art matches current upstream (the only change past v0.6.3 is two QUAD-opcode comments; the ABI values are unchanged). v0.6.3 added the opcodes and capability words the QUAD / coherent-I/Q
work runs through — `CP_OP_DEMOD_QUAD` (6), `CP_OP_MRC4_IQ_15M` (8), `CP_OP_IQ_30M_PAIR` (9),
the caps2 `QUAD` / caps3 `CIQ2` feature words, the `ODJI_CAP_BW5_V2` / `PA_PREARM` / `QUAD` /
`IQ_MRC` / `IQ_PAIR` bits, the `ODJI_TUNE_*` a1 flags and `CP_FLG_QUAD_MRC`. This is the ABI the
`n3_mrc4_iq` kernel (#273) is invoked through. The file was verified byte-identical to the dev HEAD
blob (`git hash-object` = the API blob sha `a72662c2…`).

## What it is

The lock-free shared ABI between the Sparrow2 **AP** (bank `0x00`) and the Sparrow2 **CP**
(bank `0x20`, a 624 MHz Cortex-M7 r1p2 with L1 I/D-cache and FPU). The memory layout was
verified live on Goggles 3 (e3t_zv902, fw 01.00.1600): the CP ITCM hook load at `0x0006e500`,
the CP idle redirect at `0x00004118`, the I/Q DMA ring at `0x73280000..0x733b4fff`, the CP
private BSS at `0x611fe000`, and the control block at `0x611ff000` — 4 KiB Non-Cacheable on
both the AP and the CP, so there is zero stale cache between them.

The header defines the job opcodes the AP hands the CP — `CP_OP_DEMOD_15M` (full 15.36 MSPS
[1,1]/2 IF + 360-MRC + 42.3 dB LUT + click blank), `CP_OP_DEMOD_7M_BW` (7.68 MSPS 2:1
anti-aliased B/W 360-MRC + click blank), `CP_OP_DEMOD_30M` (30.72 MSPS one-antenna ring, **lag-2
discriminator to 15.36 MSPS**) and `CP_OP_RESET_STATE` — together with the capability bits the
CP reports (`ODJI_CAP_BW5`, `ODJI_CAP_DCFIT`, `ODJI_CAP_GAIN_V2`) and the job flags
(`CP_FLG_DUAL_MRC`, `CP_FLG_DUP2`, `CP_FLG_IF_FILTER`, `CP_FLG_CLICK_BLANK`, `CP_FLG_SEED_DC`).
v0.6.3 extends the same ABI with the QUAD / coherent-I/Q work: `CP_OP_DEMOD_QUAD` (6, 4-antenna
i8x4 differential MRC), `CP_OP_MRC4_IQ_15M` (8, coherent 4-ant MRC → 15.36 MSPS int8 I/Q — the
kernel #273 vendors), `CP_OP_IQ_30M_PAIR` (9, one-antenna 30.72 MSPS pair-averaged I/Q), the
caps2 `QUAD` / caps3 `CIQ2` feature words, the `ODJI_CAP_BW5_V2` / `PA_PREARM` / `QUAD` /
`IQ_MRC` / `IQ_PAIR` bits, the `ODJI_TUNE_PA_PREARM` / `ODJI_TUNE_QUAD4R` a1 flags and
`CP_FLG_QUAD_MRC`.
The `cp_ctrl_t` control block is the shared contract: CP-owned status and live silicon telemetry
(`0x00..0x4f`), the AP-owned request block (`0x50..0x7f`), and the AP-owned DC segments
(`0x80..`, the AP fits the DC with a circle fit ported from djAI and splits the job where it
steps). The header's own `_Static_assert`s pin the block's layout.

## Why this repo carries it

It is the ABI glue for the CP offload path (#73, mapped in #230): the interface the AP hook and
the CP hook (`cp.bin`) share when the demodulation is offloaded to the Sparrow2 CP. It ties
together the kernels this series has been porting — the lag-2 discriminator (`CP_OP_DEMOD_30M`),
the `s2_dcf` chord fit (#229, `ODJI_CAP_DCFIT`), the `n3_gain_map` gain (#233,
`ODJI_CAP_GAIN_V2`) and the two-antenna coherent MRC (`CP_FLG_DUAL_MRC`). When the N3/G3
hook/daemon path is wired up to offload demod to the CP, this is the contract both sides
implement. It has no direct counterpart in this repo, so the host test below pins the contract
(constants, layout, handshake) rather than comparing against an existing implementation.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new CP-offload repos in the niche; the N3 analog
ecosystem is mapped in #230): the header is OpenN3Display's own code; its memory layout was
verified live on Goggles 3, and its DC-segment fit is credited in the header as ported from
**djAI** (the AnalG3N fork). Nothing of theirs is copied here beyond the vendored header.
Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean one-way combination under AGPLv3 §13;
the vendored file is unmodified and keeps its licence.

## The test

`test_s2_cp_offload.c` is **ours** (AGPL-3.0-or-later) — the header carries no function bodies,
so the test pins the contract the two sides agree on:

- the **ABI constants** keep the values the OpenN3Display hook and daemon were built against
  (the CP hook load / idle patch addresses and words, the control-block address, the `CPH1` /
  `CRDY` magics, the job opcodes in order — including the v0.6.3 QUAD / coherent-I/Q ops 6/8/9
  and the `QUAD` / `CIQ2` capability words, the `ODJI_CAP_*` capability bits and the `CP_FLG_*`
  job flags, `CP_FLG_QUAD_MRC` included);
- the **control-block layout** the header's `_Static_assert` already fixes at compile time is
  re-checked at run time (`offsetof` for `done_seq` 0x1c, `magic` 0x50, `n_seg` 0x80, `seg`
  0x88, and the block inside its 4 KiB page), so a future edit that moves a field fails this
  test, not only a build;
- the **AP→CP handshake** the header documents works on a control block: the AP arms a 30.72
  MSPS lag-2 job (dual-ant MRC, cold-seeded DC), the CP sees the armed block and reads the job
  it was given, a stale `req_seq` is not re-run, a second job is only seen once `req_seq` moves
  again, and the DC-segment path hands the job over (`n_seg == 0` leaves the CP's own mean-based
  DC tracker in charge).

It prints `s2_cp_offload: ABI OK` and exits 0. The build artifacts (`*.exe`, `*.pdb`) are not
committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/s2_cp_offload -o build_test_s2_cp_offload.exe demod/dsp/s2_cp_offload/test_s2_cp_offload.c
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored file keeps its GPL-3.0-or-later licence and is not modified; the test is ours
(AGPL-3.0-or-later). See `THIRD_PARTY.md`.