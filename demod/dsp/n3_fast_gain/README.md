# `demod/dsp/n3_fast_gain` — the OpenN3Display bench-only fast gain

The tail of the OpenN3Display vendoring series (`s2_dcf` #229 / `n3_agc_step` #231 /
`n3_path_align` #232 / `n3_gain_map` #233 / `s2_rate` #234 / `dvr_mjpeg` #235 /
`n3_freeze` #236 / `n3_rt_budget` #237 / `n3_scan_slot` #238 / `n3_log_ring` #239 /
`s2_cp_offload` #240 / `sdr_shm3` #241 / `cvbs` #242): the same upstream, the same
pin, the same vendoring rules.

## What is vendored

`n3_fast_gain.h` and its upstream test `test_n3_fast_gain.c` are carried **unmodified**
from [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (OpenN3Display dev HEAD, 2026-12-22; repinned from the series pin `2fa8927f`, content unchanged; GPL-3.0-or-later, Copyright (c) 2026
nitinbngowda). Both verified byte-identical to the pinned commit.

## What it is

A bench-only fast gain loop: both peers must explicitly opt in, and the production AP
and daemon retain the original 16-bit mean and userspace AGC protocol. It steps the RFIC
gain index on a quiet-sample dwell (attack by about 3 LUT steps, release one step after
16 ms continuously quiet and every 2 ms thereafter) and packs the reply word. The actual
dB per index needs bench data.

## The test

`test_n3_fast_gain.c` is the **upstream** test (GPL-3.0-or-later), carried unmodified:
it drives `n3_gain_target` / `n3_gain_reply` on a synthetic scale (no RF hardware) and
asserts the attack / release / failed-state behaviour. It exits 0. The build artifacts
(`*.exe`, `*.pdb`) are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/n3_fast_gain -o build_test_n3_fast_gain.exe demod/dsp/n3_fast_gain/test_n3_fast_gain.c
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring
GPL-3.0-or-later code into it is a clean one-way combination under AGPLv3 §13; the
vendored files are unmodified and keep their licence. See `THIRD_PARTY.md`.