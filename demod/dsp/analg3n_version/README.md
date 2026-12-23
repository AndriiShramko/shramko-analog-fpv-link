# `demod/dsp/analg3n_version` — the AnalG3N release-version header

The tail of the OpenN3Display vendoring series (`s2_dcf` #229 / `n3_agc_step` #231 /
`n3_path_align` #232 / `n3_gain_map` #233 / `s2_rate` #234 / `dvr_mjpeg` #235 /
`n3_freeze` #236 / `n3_rt_budget` #237 / `n3_scan_slot` #238 / `n3_log_ring` #239 /
`s2_cp_offload` #240 / `sdr_shm3` #241 / `cvbs` #242): the same upstream, the same
pin, the same vendoring rules.

## What is vendored

`analg3n_version.h` is carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (OpenN3Display dev HEAD, 2026-12-22; repinned from the series pin `2fa8927f`, content unchanged; GPL-3.0-or-later, Copyright (c) 2026
nitinbngowda; adapted from HaloG3N by tchomes). Verified byte-identical to the pinned
commit.

## What it is

The single source of truth for the AnalG3N release version (`ANALG3N_VERSION`). It is
consumed by the analog menu (top pill, SYSTEM badge, VERSION row), the sdr-view and
display-hook mods (init log, module version), the daemon (`--version`, startup log,
`analog.status`) and the installer (payload / `/vendor/odji/VERSION`).

## The test

`test_analg3n_version.c` is **ours** (AGPL-3.0-or-later): the header is a single
define, so the test pins that the vendored copy carries the version it was pinned at —
a future edit that changes it fails this test, not only a build. It prints
`analg3n_version: ALL PASS` and exits 0. The build artifacts are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/analg3n_version -o build_test_analg3n_version.exe demod/dsp/analg3n_version/test_analg3n_version.c
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring
GPL-3.0-or-later code into it is a clean one-way combination under AGPLv3 §13; the
vendored file is unmodified and keeps its licence; the test is ours. See
`THIRD_PARTY.md`.