# antenna — the best of the four antennas, without a step in the phase

`demod/dsp/antenna/` picks the best of the four antennas every millisecond and joins the
pieces so a change leaves no step in the phase. All four receivers run at once, on the same
clock and with the same gain, so the strongest that does not clip has the least noise and
changing over moves nothing in the picture.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's.

## Why it lives here

It is the antenna decision next to `demod/dsp/antsel` (our own selector) and feeds the
per-antenna stages of the receive chain — the DC-offset module (`demod/dsp/offset`, PR #199)
keeps one state per antenna. The module is freestanding (no C library, only `<stdint.h>`), so
it links into the radio-core hook and runs on the host. The fastgain port (#195) carried a
local copy of `antenna_pick` as a stand-in for its test; this is that module proper.

## How it works

- `antenna_pick(a, x)` — the hook's decision every millisecond from the receivers' own power
  meters (`x`: the mean power of the last millisecond per antenna); returns the antenna to be
  on. Over about 2 ms another one has to be 1.5 dB better; 6 dB in this millisecond alone are
  a fade; one that clips counts less than any that does not.
- `antenna_join(j, ph, n, ant, unbroken)` — turns everything after a change so that the phase
  goes on as it did before it: the antennas see the carrier at different angles, and a step in
  the phase is a dot in the picture.

## Files

| file | what |
|---|---|
| `antenna.h` | the module, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_antenna.c` | the host harness: takes the best antenna, does not flutter between equal ones, follows a fade, ignores receivers that are off, survives full scale, and leaves no step in the phase at a change |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/antenna -o test_antenna.exe demod/dsp/antenna/test_antenna.c -lm
test_antenna.exe
```

It prints `antenna: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/antenna.h`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the module is run on the host by
`mods/analog/test/antenna_test.c`; this port carries the module unchanged and adapts the test.