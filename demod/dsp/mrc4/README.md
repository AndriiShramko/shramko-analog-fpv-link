# mrc4 — integer weighted 4-antenna maximal-ratio combining

`demod/dsp/mrc4/` combines the four receive antennas of the analog streaming path
(8-bit I/Q each) into one stream with **maximal-ratio combining**, integer only —
no float, no libm, no libc — so it links into both the Cortex-M7 radio-core hook
and the host.

Ported for [issue #189](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/189)
from the tinkglass analog mod (see *Prior art* below).

## Why weighted, not equal-gain

An equal-gain sum lets a weak or phase-rotated antenna drag the sum down. This
module gives every antenna its own complex weight — the conjugate of its running
correlation with the strongest ("reference") antenna — so each antenna is pulled
onto the reference in phase and scaled by how well it correlates. The host test
shows the difference on a synthetic four-antenna stream spread over 0/90/180/270°:
the equal-gain sum cancels the signal (−42 dB), the weighted combiner keeps it
(+30 dB).

The weights are recomputed every `MRC4_W_BLOCK` (4096) samples from every
`MRC4_W_STEP` (64)th sample, because the antennas move: tinkglass measured that
one static weight set for four frames loses 2–6 dB against per-block weights
(simulated). The normalisation into int8 (`sum |W| <= MRC4_W_SUM`, `max |W| <= 127`)
is 32-bit integer only.

## Interface

```c
#include "mrc4.h"

mrc4_t m;
mrc4_reset(&m);
uint32_t peak = mrc4_run(&m, src4ant_iq8, n_samples, /*stride*/ 2,
                         /*dc*/ 0, /*up*/ 0, /*fg_top4*/ 100,
                         dst_iq8, NULL, NULL);
```

`src4ant_iq8` is 4-antenna 8-bit I/Q, two uint32 words per sample at stride 2:
`word0 = [I0,Q0,I1,Q1]`, `word1 = [I2,Q2,I3,Q3]`, each byte an int8. `dst_iq8`
receives `2*n` bytes of combined `[I Q]`. `mrc4_run` returns the sparse peak scan
(`max |I|,|Q| << 4`). `mrc4_weights` / `mrc4_block` are the two halves, exposed for
the hook and the test.

## Build and test

The host test is synthetic — no hardware, no data files:

```
python -m ziglang cc -O2 -I demod/dsp/mrc4 -o test_mrc4 demod/dsp/mrc4/test_mrc4.c -lm
test_mrc4        (or test_mrc4.exe on Windows)
```

It checks the reference selection, the correlation-following weights, the integer
weight budget, the weighted-vs-equal-gain margin, and that degenerate inputs
(pure noise, one sample, all-clipped full scale) do not crash.

## What is ported, and what is not

This is a faithful port of the tinkglass `cp_mrc4.h` **algorithm** — the weight
maths, the reference selection, the IIR smoothing and the integer normalisation are
unchanged. Two deliberate differences:

- The **Cortex-M7 zero-spill Thumb-2 DSP assembly** inner loop (`cp_mrc4_asm`, the
  30.1 cycles/sample path tinkglass measured) is **not** ported; only the portable
  C path is kept here. It is a later optimisation for the radio core and does not
  change the algorithm, the weights or the output. The cycle figures therefore do
  not transfer one-to-one — measure on the target before quoting them.
- Renamed to the `mrc4_` / `MRC4_` namespace to match this repo's `demod/dsp`
  modules, and the original's `../view/iq_pack.h` include is dropped (nothing from
  it is used).

## Open: the hardware pass (gates integration, not the code)

Issue #189 gates integration on a hardware pass that this PC-only port defers
(repo rule: land the maximum runnable code, defer only the run that needs the
goggles):

1. **Antenna count on Goggles 3 / N3.** This module combines four antennas; confirm
   the target hardware actually exposes four receive paths before wiring it into the
   streaming path (today's path is two lanes — see `demod/dsp/antsel`).
2. **Glass-to-glass benchmark** of the weighted combiner against the current
   equal-gain / antsel path on real recordings.

Until then the module stands alone, tested on synthetic streams, ready to wire in.

## Prior art

- **tinkglass** — `tinkglass-org/tinkglass`, `mods/analog/hook/cp_mrc4.h`,
  **AGPL-3.0-or-later** (verified 16.12.2026 via the GitHub API; the standalone
  `tinkglass-org/tinkglass-mod-analog` is the same mod). This is a convergent
  solution to what this repo does: analog 5.8 GHz video on DJI Goggles 3 through
  the goggles' own Sparrow2 radio. Their `cp_mrc4.h` is shared by the CP Cortex-M7
  hook (`cp_hook.c`) and a host unit test; the goggles filter the combined result
  and take its phase (`view/iqlp.c`). Licence is compatible (this repo is also
  AGPL-3.0-or-later); SPDX header preserved, our changes marked in `mrc4.h`.
  Credit to the tinkglass analog authors (their PR #178 "credit everyone who built
  the mod"). **Authors to invite:** the tinkglass analog-mod authors (the maintainer
  invites; this contributor does not write to them).
- The comparison that led here (CP-core MRC offload vs ours, and the decision to
  port only the weighted-combining algorithm) is
  `docs/latency/prior-art/tinkglass-cp-mrc-vs-ours-2026-12-16.md` (PR #190).