# pair — two antennas into one phase stream

`demod/dsp/pair/` combines the two antennas' phase bytes (IQP_FMT_PH8X2 frames) into one phase
stream: b is turned onto a by their mean phase difference, and each is weighed by its phase
noise (the variance of its second difference — the picture moves the phase smoothly, noise does
not). Simulated, this does as well as maximal ratio combining on full I/Q.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's.

## Why it lives here

It is the two-antenna stage of the receive chain, next to the four-antenna combiner
(`demod/dsp/mrc4`, #193) and the antenna pick (`demod/dsp/antenna`, #201): when only two
receivers run, their phase bytes are combined here before the DC offset is taken out
(`demod/dsp/offset`, #199) and the phase bytes feed the demodulator (`demod/dsp/fm_cvbs_demod`,
#194). The module is pure C (no libc beyond `<math.h>`/`<string.h>`), so it links into the
receive path and runs on the host.

## How it works

- `pair_reset(p)` — start a new stream.
- `pair_phase(p, pl, n, lo, lut, ph)` — the frame's payload (prelude, then n samples of
  [phase a, phase b]) into n phase bytes of the combined stream. One antenna (no
  `IQP_PH8X2_PAIR`): its phase as it is. Two: b is turned onto a by the smoothed mean phase
  difference, each is weighed by 1/(its second-difference variance + 0.5), and the combined
  vector's phase goes through the PHASE8 table (`iqp_phase_byte`).

## Files

| file | what |
|---|---|
| `pair.h` / `pair.c` | the module, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `iq_pack.h` | the PHASE8 phase-table lookup, the per-frame shift picker and the PH8X2 prelude constants, carried from OpenDJI's `iq_pack.h` (MIT, LAP87) — the subset this module and its test need |
| `test_pair.c` | the host harness: an FM signal at 15.36 MSPS on two receivers with their own phase, level, DC and noise — two equal antennas must gain at least 2.5 dB up to 18 dB CNR (2 dB above), a weak or missing second antenna must cost no more than 0.5 dB |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/pair -o test_pair.exe demod/dsp/pair/test_pair.c demod/dsp/pair/pair.c -lm
test_pair.exe
```

It prints `pair: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/pair.c`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). The phase-table lookup is carried from OpenDJI's
`iq_pack.h` (MIT, Copyright (c) 2026 LAP87, https://github.com/LAP87/OpenDJI). In tinkglass
the module is run on the host by `mods/analog/test/pair_test.c`; this port carries the module
unchanged and adapts the test.