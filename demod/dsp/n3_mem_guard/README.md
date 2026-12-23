# `demod/dsp/n3_mem_guard` — the OpenN3Display N3 radio-address guard

This directory carries one more kernel of the OpenN3Display vendoring series
(`s2_dcf` #229 / `n3_agc_step` #231 / `n3_path_align` #232 / `n3_gain_map` #233 /
`s2_rate` #234 / `dvr_mjpeg` #235 / `n3_freeze` #236 / `n3_rt_budget` #237 /
`n3_scan_slot` #238 / `n3_log_ring` #239 / `s2_cp_offload` #240 / `sdr_shm3` #241 /
`cvbs` #242 / sdr-tail #243): the same upstream, the same vendoring rules. It is new in
OpenN3Display **v0.6.3** — the guard the N3 daemon's debug commands gained once the QUAD
path-alignment and CP-offload work started writing radio words from more places.

## What is vendored

`n3_mem_guard.h` and its host test `test_n3_mem_guard.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to tag **`v0.6.3`**, commit
`9d6d3bab559fba1118f607877ee56fcafb686256` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda).
Both files were verified byte-identical to the v0.6.3 blobs (`git hash-object` = the API blob
sha, on the working copy and on the staged index).

## What it is

The radio address ranges the daemon's debug commands must never touch, as one self-contained
header (only `<stdint.h>`):

- **L1C ITCM** (`0x71000000..0x711fffff`) — unreachable by the M7 CPU or the USB DMA while L1C
  runs; a load or a store there faults the radio. The hook's own write filter
  (`is_write_forbidden` in `s2_ap_hook.c`) covers only the TX registers, so the daemon checks
  ITCM itself, for reads (`readmem`) and writes (`w32`) alike.
- **the hook's TX ranges** (TXDFE/TXSRP/TXBRP and the CP/TX core release registers) — mirrored
  here so a refused `w32` never reaches the radio.
- **the L1C dump-engine base pointer word** (`0x71201ddc`) — a written base would turn the next
  capture DMA into writes to TXDFE that the hook's own filter never sees.
- **the AP<->CP control page** (`0x611ff000`) — the CP hook stores at a job's `dst` unchecked, so
  no word of the page may be written.

`n3_w32_forbidden(addr)` is the single refusal the daemon's `w32 <addr> <val>` command calls;
`n3_l1c_itcm_overlaps(addr, len)` covers the `readmem` ranges (64-bit sum, no wrap-around).

## Why this repo carries it

It is the guard for the N3/G3 daemon debug-command path (#73, mapped in #230) — the same
daemon-ring family as `s2_cp_offload` (#240) and `sdr_shm3` (#241), and it protects exactly the
kernels those PRs vendor (the CP control page is `s2_cp_offload.h`'s `CP_CTRL_ADDR`). It has no
direct counterpart in this repo, so the upstream test below is the contract, carried unmodified.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.
The upstream consumer is the daemon's command handler (`s2_sdr_daemon_n3.c`), which this repo does
not carry yet.

## Prior art

Eco-scan 2026-12-22 (the v0.6.3 evaluation recorded in #251 and PR #242): the kernel is
OpenN3Display's own code, new in v0.6.3, with no counterpart in this repo or in the ecosystem
scan of 2026-12-20. Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean one-way combination
under AGPLv3 §13; the vendored files are unmodified and keep their licence.

## The test

The upstream test is carried **unmodified** and is the contract:

- `test_n3_mem_guard.c` — the L1C ITCM range the daemon's `readmem` and `w32` debug commands
  refuses: boundary overlaps, zero length, the 32-bit wrap-around case, a brute-force comparison
  against a byte-wise reference on a coarse grid, and every `w32` refusal (ITCM, the hook's TX
  ranges, the dump-base pointer word, the CP control page) against the words the bench uses.
  Prints `n3_mem_guard: all tests passed`.

It was built with zig cc on x86 and passes with exit 0. The build artifacts (`*.exe`, `*.pdb`)
are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/n3_mem_guard -o build_test_memguard.exe demod/dsp/n3_mem_guard/test_n3_mem_guard.c
build_test_memguard.exe        # prints "n3_mem_guard: all tests passed"
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code into
it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the vendored files
keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.