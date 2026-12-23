# `demod/dsp/sdr_command_reader` — the OpenN3Display command-journal reader

The tail of the OpenN3Display vendoring series (`s2_dcf` #229 / `n3_agc_step` #231 /
`n3_path_align` #232 / `n3_gain_map` #233 / `s2_rate` #234 / `dvr_mjpeg` #235 /
`n3_freeze` #236 / `n3_rt_budget` #237 / `n3_scan_slot` #238 / `n3_log_ring` #239 /
`s2_cp_offload` #240 / `sdr_shm3` #241 / `cvbs` #242): the same upstream, the same
pin, the same vendoring rules.

## What is vendored

`sdr_command_reader.h` is carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (OpenN3Display dev HEAD, 2026-12-22; repinned from the series pin `2fa8927f`, content unchanged; GPL-3.0-or-later, Copyright (c) 2026
nitinbngowda). Verified byte-identical to the pinned commit.

## What it is

The daemon's append-only command-journal reader. It returns complete lines only,
preserving a partial append for the next poll; an oversized record is discarded
through its newline (never executed as a fragment); a truncated journal restarts the
command stream. It uses the daemon's `sys_lseek` / `sys_read` wrappers and the `s64`
type, so the same code is exercised by the host regression test.

## The test

`test_sdr_command_reader.c` is **ours** (AGPL-3.0-or-later): the header ships no
upstream test, so the test provides the daemon's wrappers (around the host `_lseek` /
`_read`) and pins the contract — complete lines, partial preservation, the oversized
discard, and the truncation restart — plus the pure `sdr_cmd_has_digital` scan. The
journal file is opened `_O_BINARY` so the Windows host does not translate the command
newlines (the daemon's target has no text/binary distinction). It prints
`sdr_command_reader: ALL PASS` and exits 0. The build artifacts are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/sdr_command_reader -o build_test_sdr_command_reader.exe demod/dsp/sdr_command_reader/test_sdr_command_reader.c
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring
GPL-3.0-or-later code into it is a clean one-way combination under AGPLv3 §13; the
vendored file is unmodified and keeps its licence; the test is ours. See
`THIRD_PARTY.md`.