# pace — the refresh that stays right behind the picture

`demod/dsp/pace/` paces the panel's refresh against the incoming picture: from any phase the
refresh ends up right behind the rows and stays there for a flight, and the panel is not
touched more than it must. It tracks the panel's clock against the radio's (the skew, to 1 ppm
once measured), follows a camera that warms up, and re-sets once when the quad was switched off
and on.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's.

## Why it lives here

The picture arrives as fields whose rows come at the radio's clock; the panel refreshes at its
own. Without pacing the refresh drifts against the rows and the tear wanders across the
picture. This is the pacing stage of the display side of the receive chain — the same problem
the rolling-wave work (#31, #44) attacked from the writer side, solved here by following the
camera's clock with the panel's own vsync. It is header-only and pure C (no libc beyond
`<math.h>`/`<string.h>`), so it links into the display path and runs on the host.

## How it works

- `pace_init(p, skew)` / `pace_new(p)` / `pace_window(p, y0, rows)` — start, and the window of
  the panel the picture is shown in.
- `pace_vsync(p, t)` / `pace_period(p)` — the panel's clock, and its period as tracked.
- `pace_rows(p, row, t)` / `pace_row(p)` / `pace_begin(p)` / `pace_end(p)` — the rows as they
  arrive, and when the refresh should be set (`p.due`, `p.at`) and what it is set to (`p.h`,
  `p.v` via `pace_set`).
- `skew_init` / `skew_frame` / `skew_now` / `skew_gap` — the panel-vs-radio skew from the
  frames' arrival: a guess is soon corrected, what is known stays, a gap does no harm.
- `rate_pair` / `rate_now` — the camera's field rate as it warms up, and how much is left to go.
- `pace_again` / `pace_same` / `pace_missed` / `PACE_SETS` — a panel that never starts where it
  should must not blink for ever: which starts are done again, which were fast, how far one
  missed.

## Files

| file | what |
|---|---|
| `pace.h` | the module, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_pace.c` | the host harness: against a simulated panel, camera and radio, each with its own clock — from any phase the refresh ends up right behind the rows and stays there for a flight, NTSC and PAL, switched between, a camera that warms up, a quad switched off and on, a panel that never starts where it should |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/pace -o test_pace.exe demod/dsp/pace/test_pace.c -lm
test_pace.exe
```

It prints `pace: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/pace.h`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the module is run on the host by
`mods/analog/test/pace_test.c`; this port carries the module unchanged and adapts the test.