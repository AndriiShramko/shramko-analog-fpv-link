# iqlp — the channel low-pass before the phase

`demod/dsp/iqlp/` is a 7-tap low-pass on the combined complex stream, applied before its phase
is taken, so the noise beyond the picture's band does not go into the phase — and with it into
clicks. It is a pure component: the caller supplies the phase LUT, the filter is integer-only
(no float), so it links into the radio-core hook and runs on the host with no libc beyond
`<string.h>`.

Ported unchanged from the tinkerglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkerglass's. The AArch64 NEON path is kept (guarded by `#if defined(__aarch64__)`);
the portable scalar C path is what runs on the host.

## Why it lives here

It is the channel filter that follows the 4-antenna combiner — `demod/dsp/mrc4`, PR #193 — in
the receive chain. mrc4 combines the four antennas into one int8 I/Q stream
(`IQP_FMT_IQ8_MRC4`); iqlp takes the out-of-band noise out of that stream before the phase is
done; the phase bytes then feed the phase-based `stream_ph` wire format. The mrc4 port
deliberately left this out ("the channel filter only helps before the phase, and it does not fit
in here") — this is that separate stage.

The picture's FM fills about ±5 MHz of the 15.36 MS/s stream; the noise beyond it goes into the
phase too. The low-pass is flat in the picture to 3.6 MHz and still 0.82 at 4.2 MHz, so it costs
the picture almost nothing while the clicks it removes are worth about 1 dB on a weak link (measured
in tinkerglass on recordings of a weak link with four antennas).

## How it works

A 7-tap FIR (`x[-3 .. 3]`), a Hamming-windowed sinc at 6 MHz, in Q15. The side taps are doubled
because they take halving sums of a pair (`TAP[4] = {25541, 2*5712, 2*-2756, 2*657}`), and each
tap is a rounded doubling multiply-high (`rdmulh`, the scalar form of ARM's SQRDMULH). The phase
of each output is then a LUT lookup (`iqp_phase_byte`) of the integer atan2 of the filtered I/Q.
Because the FIR is linear phase, the output is the input's phase **3 samples late** — the caller
lines the audio/video up by that.

- `iqlp_reset(s)` — start a new stream.
- `iqlp_i(s)` / `iqlp_q(s)` — the int16 I/Q buffers the caller fills with up to `IQLP_MAX` samples.
- `iqlp_phase(s, n, lut, ph)` — filter those `n` samples and write `n` phase bytes, each that of
  the sample 3 before. The last 8 samples carry over to the next call, so frames of any size give
  the same stream.
- `iqlp_load8(s, iq, n, up)` — fill the buffers from `n` samples of `[I Q]` int8
  (`IQP_FMT_IQ8_MRC4`), scaled up to the filter's 16 bits; `up` says how many bits finer they are.
- `iqlp_bare(s, n, lut, ph)` — the phase bytes *without* the filter, so not late.

## Interface

```c
#include "iqlp.h"

iqlp_t lp;
uint8_t lut[IQP_LUT_SIZE];
iqp_build_phase_lut(lut);            /* from iq_pack_phase.h */
...
memcpy(iqlp_i(&lp), i, n * 2); memcpy(iqlp_q(&lp), q, n * 2);
uint8_t ph[n];
iqlp_phase(&lp, n, lut, ph);         /* filtered phase, 3 samples late */
```

## Files

| file | what |
|---|---|
| `iqlp.h` / `iqlp.c` | the filter, ported unchanged from tinkerglass (AGPL-3.0-or-later); the only change is the include of the phase-LUT header below |
| `iq_pack_phase.h` | the phase-LUT lookup (`iqp_phase_byte`, `iqp_build_phase_lut` and their helpers), carried from OpenDJI's `iq_pack.h` (MIT, LAP87) |
| `test_iqlp.c` | the host harness: frame-size independence, the noise the low-pass takes out of a tone's phase step, the 3-sample delay on a clean tone, and the int8 `IQP_FMT_IQ8_MRC4` load against the int16 path |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -I demod/dsp/iqlp -o test_iqlp demod/dsp/iqlp/test_iqlp.c demod/dsp/iqlp/iqlp.c -lm
./test_iqlp
```

It prints `iqlp: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkerglass analog mod, `tinkerglass-org/tinkerglass` `mods/analog/view/iqlp.c`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). The phase-LUT lookup is carried from OpenDJI's
`iq_pack.h` (MIT, Copyright (c) 2026 LAP87, https://github.com/LAP87/OpenDJI). In tinkerglass the
filter is run on the host by `mods/analog/test/iqlp_test.c`; this port carries the filter
unchanged and adapts the test — its first check (the I/Q `mrc4_iq` gives carry `mrc4_phase`'s
phase bytes) needs tinkerglass's `view/mrc4.h`, which this tree does not carry, so it is left to
`demod/dsp/mrc4`'s own harness.