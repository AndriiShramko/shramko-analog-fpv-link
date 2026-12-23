# `demod/dsp/dcf` — the I/Q-domain DC tracker, and how it compares to `offset.c`

This directory carries a second DC-offset tracker next to the one this repo already ships, so the
two can be compared on the same host.

| | `s2_dcf` (here) | `offset.c` (`release/v0.4/.../view/`) |
|---|---|---|
| Domain | the raw **I/Q** | the **phase** bytes (atan2 of I/Q) |
| Method | chord fit: two samples on the carrier circle give `(z1-z2)·c = (|z1|²-|z2|²)/2`, linear in the DC point `c`, solved as a 2x2 normal equation with a noise-weighted prior | third difference of the phase, least squares over `h = Im(d·g)` |
| Stage | the radio hook (M7 / CP offload), where the radio's own DC is removed | the view stage, after the radio's own correction, on what is left |
| Follows | the radio's DC, which jumps twice per 1 ms subframe | a slowly varying residual |
| Licence | GPL-3.0-or-later (vendored) | AGPL-3.0-or-later (ours) |

They are **complementary, not interchangeable**: `s2_dcf` follows the fast I/Q DC at the hook,
`offset.c` removes the slow residual from the phase at the view stage.

## What is vendored

`s2_dcf.h` and `test_s2_dcf.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda).
OpenN3Display's analog radio and decoder code descends from AnalG3N; `s2_dcf.h` credits
SkinyShark/djAI for the circle-centre-from-chords idea.

**Why vendored:** it is the most complete open I/Q-domain DC tracker found in the 2026-12-19
eco-scan of the N3/Goggles 3 analog ecosystem (OpenN3Display, analog-n3, AnalG3N, OpenDJI). It is
a candidate for our radio hook's DC path, and `test_dcf_vs_offset.c` here measures it against the
phase-domain `offset.c` we already ship, so a maintainer can weigh the two on one host.

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code into
it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the vendored files
keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.

## The tests

`test_s2_dcf.c` (vendored) is OpenN3Display's own host test: it drives `s2_dcf` over a synthetic FM
carrier with the radio's two DC steps per ms and the circle shrinking at sync level, and checks the
DC tracking error, the two-antenna path, and overflow behaviour.

`test_dcf_vs_offset.c` (ours) runs both trackers over synthetic signals and prints the comparison:

- scenario A — a carrier whose DC centre steps twice per ms: `s2_dcf` tracks it (median error well
  under 1% of the carrier radius) while a naive mean over the same I/Q is an order of magnitude
  worse, which is the point of the chord fit;
- scenario B — a constant DC offset: `offset.c` recovers it from the phase bytes.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -Wno-unknown-attributes -I demod/dsp/dcf -o build_test_s2_dcf.exe demod/dsp/dcf/test_s2_dcf.c -lm
build_test_s2_dcf.exe

python -m ziglang cc -O2 -Wno-unknown-attributes -I demod/dsp/dcf -I release/v0.4/source/tinkerglass-analog/view -o build_dcf_vs_offset.exe demod/dsp/dcf/test_dcf_vs_offset.c release/v0.4/source/tinkglass-analog/view/offset.c -lm
build_dcf_vs_offset.exe
```

Both print `all checks passed` and exit 0. The `optimize("O2")` attribute warnings from `s2_dcf.h`
are GCC hints that clang/zig ignore; `-Wno-unknown-attributes` silences them. The build artifacts
(`*.exe`) are not committed.