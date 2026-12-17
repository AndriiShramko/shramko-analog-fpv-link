# fastgain — the fast receive-gain controller

`demod/dsp/fastgain/` follows the analog receiver's gain **frame by frame** from the
I/Q peaks, in both directions, so a fast approach or a fade is tracked before the
picture breaks. It is a pure component — it takes a frame's peak and the count of
components at full scale and returns the gain steps — so it links into the radio-core
hook and runs on the host with no libc beyond `<stdint.h>`.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test
is our adaptation of tinkglass's.

## Why it lives here

It is the fast, two-directional complement to [`demod/dsp/agc`](../agc/README.md), the
slow outer gain loop. The two track different things on different timescales:

| | `agc` | `fastgain` |
|---|---|---|
| timescale | one gain index per second | frame by frame (0.26 ms) |
| direction | step-down only (raise compiled out) | both directions |
| signal | `rho` (I/Q circularity) kept in a target band | the I/Q peak vs full scale |
| input | per-lane chunk statistics | the frame's peak + components at full scale |

`agc` is the slow outer loop that keeps `rho` inside a band and never hunts; it is
step-down only because its raise rule could not tell a clean signal from a weak one.
`fastgain` is the fast inner loop: a change written straight to the radio chips is in
the samples within two frames (measured 2026-12-12 in tinkglass) and costs no picture,
so the gain need not be spared — it goes down as soon as samples come near full scale
and back up once the signal has been low for longer than a fade lasts. One gain is
followed for all four antennas: combining them and choosing the best take their noise
to be equal.

## How it works

`fastgain_frame(g, n, peak, full, looked)` is given one frame of `n` samples taken
wholly at the present gain: its `peak`, and of the `looked` components inspected `full`
at `FG_TOP` or more. It returns the number of gain steps to change by (positive: less
gain), already folded into `g->d` and clamped to `[g->min, g->max]`:

- `peak >= FG_TOP` (1536): **6 dB down at once**, or **12 dB** when a quarter of the
  components looked at are at `FG_TOP` or more (`FG_HARD`).
- `peak >= FG_HIGH` (1408) for `FG_HIGH_N` (30000) samples in a row: one step down.
- `peak < FG_LOW` (896) for `FG_WAIT_N + FG_UP_N` samples: one step **up** (the wait is
  longer than a fade of a moving quad), then one every `FG_UP_N` samples — two at a time
  when `peak < FG_VERY_LOW` (224).

`fastgain_peak(peak, over)` is the hook into antenna selection: when only the best
antennas are received, one that clips (`over`) is not chosen, so without the lift the
gain would stay where a weak one needs it and the strong one would be shut out for
good — a clipping selection reports `FG_HIGH` so the gain comes down.

## Interface

```c
#include "fastgain.h"

fastgain_t g;
fastgain_init(&g, -8, 31);            /* the gain window: steps down from the opening gain */
...
int32_t by = fastgain_frame(&g, n, peak, full, looked);   /* > 0: less gain, < 0: more */
```

## Files

| file | what |
|---|---|
| `fastgain.h` | the controller, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_fastgain.c` | the host harness: each gain rule frame by frame, the closed loop on a modelled receiver, and the `fastgain_peak` integration with antenna selection |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -I demod/dsp/fastgain -o test_fastgain demod/dsp/fastgain/test_fastgain.c -lm
./test_fastgain
```

It prints `ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass`
`mods/analog/view/fastgain.h` (AGPL-3.0-or-later; the analog mod by MacieGx, the
project pinned in [`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the same
controller is followed inside the radio hook (`mods/analog/hook/hook.c`) and run on the
host by `mods/analog/test/fastgain_test.c`; this port carries the controller unchanged
and adapts the test (its `antennas()` check uses a local copy of tinkglass's
`antenna.h` `antenna_pick` as the selector stand-in — in this tree the selector is
[`demod/dsp/antsel`](../antsel/README.md)).