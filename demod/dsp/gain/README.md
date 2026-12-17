# gain — the receive gain, decided by what it would have damaged

`demod/dsp/gain/` decides the receiver's gain. FM carries nothing in its amplitude, so the gain
only has to keep the signal between the receiver's noise and clipping — but a change costs the
picture, and a quad that moves changes the level by 40 dB within a tenth of a second. So the
module keeps the levels of the last second and asks how much of them each gain would have
damaged, and changes only when another one would have saved more than a change costs.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's.

## Why it lives here

It is the counterpart of the two gain modules already in the tree, `demod/dsp/agc` (the slow
outer loop, step-down only) and the fastgain port (PR #195, per-frame peak tracking): gain.h is
the decision layer between them — a damage model (PSNR against the level less the noise, plus
clipping) over the kept levels, which turns the gain only when the damage it saves is worth the
change, and turns it down at once when the signal clips. It is header-only and pure C, so it
links into any consumer of the receive signal and runs on the host.

## How it works

- `gain_init(g)` / `gain_init_step(g, step)` — start; `step` is the samples' quantization in
  16-bit steps (1, or 16 for the dump engine's 8-bit I/Q of four antennas, whose rounding then
  outweighs the ADC's).
- `gain_frame(g, n, peak, gain)` — a frame of `n` samples whose peak is `peak`, received with
  `gain`; returns the gain to have from now on. Decisions come every 25 ms over the levels kept
  for a second; clipping turns the gain down at once and holds the turn-up for a moment.
- `gain_damage(g, gain)` — ms of what is kept that a gain would have damaged.

## Files

| file | what |
|---|---|
| `gain.h` | the module, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_gain.c` | the host harness: gain.h against signals as a quad makes them (waved about, steady, switched on next to the goggles, coming close, back in the room, flying away, in and out from behind a wall), against the old every-25 ms-by-itself gain as the baseline |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/gain -o test_gain.exe demod/dsp/gain/test_gain.c -lm
test_gain.exe
```

It prints `gain: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/gain.h`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the module is run on the host by
`mods/analog/test/gain_test.c`; this port carries the module unchanged and adapts the test.