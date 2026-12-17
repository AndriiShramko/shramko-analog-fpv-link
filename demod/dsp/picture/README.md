# picture — the decoded field to the NV12 picture the panel shows

`demod/dsp/picture/` is the scaler: the display has no plane scaler, so a decoded field becomes
the NV12 picture the video plane shows here — 4:3 on the 1920x1080 panel, 16:9 from a camera
that squeezes it into the same signal, or Native 2x (exact 2x, centred). It also hides the
Wi-Fi-burst torn lines with the frame before, mixes less grain where the picture stands still,
and places the flight controller's OSD text by the chip's rule so it does not shake.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's.

## Why it lives here

It is the last stage of the receive chain: the phase bytes are demodulated
(`demod/dsp/fm_cvbs_demod`, #194), the DC offset taken out (`demod/dsp/offset`, #199), the
panel paced against the picture (`demod/dsp/pace`, #202) — and *that* is what turns a field
into the picture. The NEON paths are kept (guarded by `#ifdef __ARM_NEON`); the portable scalar
C path is what runs on the host and on anything without NEON.

## How it works

- `picture_init(width, height)` — the picture's size for this run, before anything else.
- `field_lines_from_argb(f, argb, line0, line1)` — lines of the decoder's picture.
- `picture_begin` / `picture_across` / `picture_ready` / `picture_down` — first across for the
  field's lines, then down for the picture's rows; both can follow a field still coming in, and
  no row waits for a line more than its filter needs.
- `field_calm(m, f, line0, line1)` — less grain where the picture stands still; torn lines by a
  short burst are replaced by those of one frame ago, as long as the picture around them is
  clean and not `HOLD_MAX` times in a row.
- `parity_next(p, vsync_line_fraction)` — which field is it: the pattern over the last fields
  decides, one noisy measurement must not make the picture jump by a line.

## Files

| file | what |
|---|---|
| `picture.h` / `picture.c` | the scaler, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_picture.c` | the host harness: flat colours within 1 step, a field that grows gives the same picture as the whole one with no row waiting, a slope lands on the same rows in both fields (no bobbing), the OSD text rule, the burst hold, field order, and checksums to compare the C path with the NEON one |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/picture -o test_picture.exe demod/dsp/picture/test_picture.c -lm
test_picture.exe
```

It prints `ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/picture.c`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the module is run on the host by
`mods/analog/test/picture_test.c`; this port carries the module unchanged and adapts the test.