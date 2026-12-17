# video — is there video on the channel?

`demod/dsp/video/` decides once a second for `analog.status`: "No video signal" stands on the
screen while `video_next()` says no. It is an FM squelch over the phase-byte stream: how many of
the steps from sample to sample are longer than the video's deviation allows, and the share of
lines with their sync on time. The line syncs alone can't tell — the decoder finds about 200 a
field in plain noise — so the two measures together decide, and the notice does not flicker at
the edge of range.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's.

## Why it lives here

It is the status layer of the receive chain: the phase bytes the demodulator
(`demod/dsp/fm_cvbs_demod`, #194) works on are what this measures, and what it decides is what
the status shows while the picture is coming or not. It is header-only and freestanding (no C
library beyond `<stdint.h>`), so it links into the status path and runs on the host.

## How it works

- `noise_steps(ph, n)` — the FM squelch: how many of the steps from sample to sample are longer
  than the video's deviation allows (3.8 MHz).
- `video_next(v, s, locking)` — what a second was like (`video_second_t`: fields, clear fields,
  noise %, syncs a field, % of lines on time) into whether there is video; the notice does not
  flicker: two seconds of lines, as for none.
- `video_link(s, locking)` — the same for one second alone, for who asks whether a picture is on
  air now.

## Files

| file | what |
|---|---|
| `video.h` | the module, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_video.c` | the host harness: the noise measure orders the phase streams (a smooth ramp, a slow fade, white noise), the edge-of-range hysteresis (good and bad seconds alternate — what is on the screen stays), and the first second (its lines alone decide nothing, its clear fields do). The original also drives the real decoder on signals made from a transmitter model; that part lives in the decoder's own port (#194) and is covered by its harness |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/video -o test_video.exe demod/dsp/video/test_video.c -lm
test_video.exe
```

It prints `video: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/video.h`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the module is run on the host by
`mods/analog/test/video_test.c`; this port carries the module unchanged and adapts the test.