# `demod/dsp/n3_lag2` — the OpenN3Display lag-2 FM-CVBS demodulator

The last remaining piece of [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) at the
vendoring pin: the real 30.72 MSPS FM-CVBS demodulator (mode 6 of `s2_cp_hook_n3.c`) that the
`CP_OP_DEMOD_30M` ABI (#240, `demod/dsp/s2_cp_offload/s2_cp_offload.h`) arms — *"30.72 MSPS
one-antenna ring, lag-2 discriminator to 15.36 MSPS."* Same upstream, same pin, same vendoring
rules as the `s2_dcf` (#229) … `cvbs` (#242) / series-tail (#243) kernels.

## What is vendored

- `test_n3_lag2.c` is carried **unmodified** from upstream path `device/analog-sdr/sdr/`, pinned to
  commit `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026
  nitinbngowda). Verified byte-identical to the pinned commit (git blob `12a1c66c…`).
- `lut.bin` is the 4,096 bytes of the `g_lut64` discriminator table, extracted from upstream
  `device/analog-sdr/s2_cp_hook_n3.c` (same pin) exactly the way upstream
  `tests/test_batch2_rate30.py` does it (`re.findall(r"-?\d+", …split("g_lut64[4096] = {")[1]…)`
  then `bytes(v & 0xFF …)`). It is derived from GPL-3.0-or-later code; its SHA256 is recorded in
  `SHA256SUMS.txt` next to it, so the scan's no-blind-binaries rule is satisfied.

## What it is

The lag-2 kernel decimates a 30.72 MSPS I/Q ring to 15.36 MSPS FM-CVBS codes: it halves and
DC-centres each pair, runs a two-step phase discriminator (`dx`/`dy` against the previous sample),
picks the quadrant by magnitude, and indexes the 4,096-byte `g_lut64` table (64 entries per
quadrant pair) for the output code. `test_n3_lag2.c` carries the kernel's C model, which upstream
states is the real kernel bit for bit — *"the C model here is the real kernel"* — so it is the
portable reference for the ARM mode 6, not a re-implementation.

## The test

`test_n3_lag2.c` is the **upstream** test (GPL-3.0-or-later), carried unmodified: on a synthetic
30.72 MSPS FM-CVBS carrier (NTSC-like lines at VTX level — sync 22 codes, burst 20 IRE) it checks
that the C model equals the sum of the two 30.72 MSPS phase steps (the FM-domain [1,1] decimation),
that sync depth and colour burst match or beat the kernel it replaces (I/Q average + [1,1]/2
filter), and that noise and clicks behave across a carrier-to-noise sweep. It prints `PASS`. The
build artifacts (`*.exe`, `*.pdb`) are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -o build_test_n3_lag2.exe demod/dsp/n3_lag2/test_n3_lag2.c -lm
build_test_n3_lag2.exe demod/dsp/n3_lag2/lut.bin
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code into
it is a clean one-way combination under AGPLv3 §13; the vendored files are unmodified and keep
their licence. See `THIRD_PARTY.md`.