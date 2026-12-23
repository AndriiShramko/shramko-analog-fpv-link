# `demod/dsp/sdr_gain` — the OpenN3Display gain-string parser

The tail of the OpenN3Display vendoring series (`s2_dcf` #229 / `n3_agc_step` #231 /
`n3_path_align` #232 / `n3_gain_map` #233 / `s2_rate` #234 / `dvr_mjpeg` #235 /
`n3_freeze` #236 / `n3_rt_budget` #237 / `n3_scan_slot` #238 / `n3_log_ring` #239 /
`s2_cp_offload` #240 / `sdr_shm3` #241 / `cvbs` #242): the same upstream, the same
pin, the same vendoring rules.

## What is vendored

`sdr_gain.h` is carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (OpenN3Display dev HEAD, 2026-12-22; repinned from the series pin `2fa8927f`, content unchanged; GPL-3.0-or-later, Copyright (c) 2026
nitinbngowda). Verified byte-identical to the pinned commit.

## What it is

The gain-string parser shared by the daemon's command channel and the persisted GUI
gain — one scale for both. `0` = AUTO, `1..10` = fixed, and the named levels
(`auto` / `low` / `med` / `high` / `max` / `boost`) plus the explicit raw RFIC index
(`index N`) all map onto the same 0..13 hardware scale. The helpers are static in the
header.

## The test

`test_sdr_gain.c` is **ours** (AGPL-3.0-or-later): the header ships no upstream test,
so the test pins the mapping the two callers rely on — the named levels, the explicit
index, the numeric scale, and the rejection of garbage. It prints `sdr_gain: ALL PASS`
and exits 0. The build artifacts (`*.exe`, `*.pdb`) are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/sdr_gain -o build_test_sdr_gain.exe demod/dsp/sdr_gain/test_sdr_gain.c
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring
GPL-3.0-or-later code into it is a clean one-way combination under AGPLv3 §13; the
vendored file is unmodified and keeps its licence; the test is ours. See
`THIRD_PARTY.md`.