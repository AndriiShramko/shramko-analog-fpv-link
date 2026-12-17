# offset — the DC-offset taken out of the phase bytes

`demod/dsp/offset/` measures the receiver's DC offset from the phase-byte stream itself and
removes it. Left in, the offset beats with the picture — fine ripples whose width follows the
brightness. The radio's own correction (`radio.c`) leaves the slow part on; what stays of the
offset after that is measured here and taken out of the phases, per antenna.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's (it links against `offset.c` as a separate object rather than
including it).

## Why it lives here

It is the stage that follows the channel low-pass — `demod/dsp/iqlp`, PR #196 — in the receive
chain: mrc4 combines the four antennas, iqlp takes the out-of-band noise out before the phase,
the phase bytes are formed, and *that* stream is what `offset_remove` corrects. The phase-based
FM demodulator (`demod/dsp/fm_cvbs_demod`, PR #194) then demodulates the corrected bytes. The
module is self-contained — no radio, no hardware — so it links into any consumer of the phase
bytes and runs on the host.

## How it works

With an offset `d` (signal = 1) the phase `p` reads `p + Im(d e^-jp)`, nearly. Its third
difference `h` is small for the video itself away from edges, and the rest follows `g`, the third
difference of `e^-jp`: least squares over `h = Im(d g)` estimates the offset. The estimate is
smoothed per antenna (it settles in 8 ms once known, and each antenna has its own state), turned
into a 256-byte correction map, and applied to the phase bytes.

- `offset_remove(ph, n, ant, measure, d)` — corrects `n` phase bytes in place, and follows the
  offset on the way; `d` receives the offset (I, Q) as a part of the signal's amplitude. With
  `measure` 0 (no picture, so noise) it only corrects by what it knows.
- `offset_forget(ant)` — drop one antenna's offset.
- `offset_regain()` — the gain changed: the offset, as a part of the signal, is another one;
  each antenna learns it again quickly.

## Files

| file | what |
|---|---|
| `offset.h` / `offset.c` | the module, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_offset.c` | the host harness: after a change of gain the offset jumps, and `offset_regain` lets it be learnt again within a few blocks, where the slow tracking alone would still take most of the old one out |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/offset -o test_offset.exe demod/dsp/offset/test_offset.c demod/dsp/offset/offset.c -lm
test_offset.exe
```

It prints `offset: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/offset.c`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the module is run on the host by
`mods/analog/test/offset_test.c`; this port carries the module unchanged and adapts the test.