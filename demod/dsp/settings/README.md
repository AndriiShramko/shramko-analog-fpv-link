# settings — the picture's settings from the key=value file

`demod/dsp/settings/` reads the analog mod's settings from the file the console and
`tg config analog` write (key=value, only the keys someone set): the picture's shape, the
bandwidth, how the antennas are combined, the click filter's choice, the demodulator's switches
(steady black, flywheel, hold lost lines, temporal filter), the channel filter, the CP offload,
and the reception HUD's placement. The viewer reads it at start and again every second.

Ported unchanged from the tinkglass analog mod (see *Prior art* below); the host test is our
adaptation of tinkglass's.

## Why it lives here

It is the settings layer of the receive chain: every stage ported here reads its switches from
what this module parses — the click filter and the demodulator's switches go to
`demod/dsp/fm_cvbs_demod` (#194), the temporal filter and hold-lost to
`demod/dsp/picture` (#203), the channel filter to `demod/dsp/iqlp` (#196). It is pure C (no
libc beyond `<stdio.h>`/`<string.h>`), so it links into the control path and runs on the host.

## How it works

- `settings_read(path, s)` — the file's keys into `analog_settings_t`; what the file does not
  say, or when there is no file, keeps the defaults.
- `settings_apply(s, despike, steady, calm, lowpass, flywheel, hold)` — the settings as the
  demodulator's and the scaler's switches (the last four are stored atomically, so a running
  stream sees a change mid-flight).

## Files

| file | what |
|---|---|
| `settings.h` / `settings.c` | the module, ported unchanged from tinkglass (AGPL-3.0-or-later) |
| `test_settings.c` | the host harness: the file's keys and their defaults, the click filter's three choices (and the old 0/1 no longer among them), the switches on unless set off, what `settings_apply` hands down, and the HUD's placement. The original also exercises settings against picture.c's `field_calm` and fm_cvbs_demod's `despike_q13`; those live in their own ports (#203, #194) and are covered by their own harnesses |
| `README.md` | this note |

Run the harness from a checkout (zig as the C compiler):

```
python -m ziglang cc -O2 -Wall -Wextra -I demod/dsp/settings -o test_settings.exe demod/dsp/settings/test_settings.c demod/dsp/settings/settings.c -lm
test_settings.exe
```

It prints `settings: ok` and exits 0 when every check passes.

## Prior art

Ported from the tinkglass analog mod, `tinkglass-org/tinkglass` `mods/analog/view/settings.c`
(AGPL-3.0-or-later; the analog mod by MacieGx, the project pinned in
[`THIRD_PARTY.md`](../../THIRD_PARTY.md)). In tinkglass the module is run on the host by
`mods/analog/test/settings_test.c`; this port carries the module unchanged and adapts the test.