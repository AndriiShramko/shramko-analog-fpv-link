# `demod/dsp/n3_agc` — the N3 gain-loop kernel, and how it compares to our two AGC components

This directory carries a third receive-gain controller next to the two this repo already
ships, so the three can be compared on one host. It is the next kernel in the `s2_dcf`
series (#229): the same upstream, the same pin, the same vendoring rules.

| | `n3_agc_step` (here) | `agc.c` (`demod/dsp/agc/`) | `fastgain.h` (`release/v0.4/.../view/`) |
|---|---|---|---|
| Statistic | the radio's per-epoch mean \|IQ\| (`pk`) | the per-1 ms-chunk circularity `rho` (antsel) | the per-frame peak |
| Cadence | one decision per epoch (4 fields: ~68 ms NTSC / ~82 ms PAL) | one decision per second (anti-hunt dwell) | one decision per frame (0.26 ms) |
| Lock-aware | **yes** — fast step-down while unlocked (an overloaded front end is what keeps sync from being found), the shipped conservative rule once the picture locks | no | no |
| Direction | both, with hysteresis (2.5 s cooldown, streak thresholds, stale-epoch handling) | step-down only (raise is a documented hypothesis, compiled out: `AGC_RAISE_ENABLED 0`) | both (2 dB steps, `FG_HARD` 6 at once near full scale) |
| Gain space | DJI index 0..13, 12 = stock | DJI index 0..13, 12 = stock | 44 steps of 2 dB, window opens at stock |
| Licence | GPL-3.0-or-later (vendored) | AGPL-3.0-or-later (ours) | AGPL-3.0-or-later (ours) |

They are **complementary, not interchangeable**: `n3_agc_step` adapts its aggressiveness to
the picture-lock state, `agc.c` is the conservative 1 Hz outer loop around `antsel` (nothing
calls it yet — it is at the hypothesis stage), `fastgain.h` runs inside the radio hook and is
the fastest but coarsest.

## What is vendored

`n3_agc_step.h` and `test_n3_agc_step.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— the same pin as the `s2_dcf` vendoring (#229). Both files were verified byte-identical to
the pinned commit (`git hash-object` = the API blob sha `fd09571…` / `aa16d21…`).

`n3_agc_step.h` is one decision of the RFIC gain loop per stream epoch: it takes the mean
|IQ| the radio reports (`pk`), the gain index in force (0..13, 12 = stock) and whether the
picture is locked, and returns the index to use. Locked, it moves one notch at a time, no
more often than every 2.5 s and only after 4 high or 5..8 low epochs. Unlocked, an
overloaded front end is what keeps the sync from being found, so stepping down skips the
cooldown and needs 2 high epochs; a level measured one epoch behind a step is not counted
(the `stale` handling). OpenN3Display runs it in the N3 radio hook (`s2_ap_hook.c`) and the
daemon; the header credits no prior art of its own — the idea is the authors'.

**Why vendored:** the 2026-12-19 eco-scan of the N3/Goggles 3 analog ecosystem found it the
most complete open lock-aware gain-loop kernel, and it is the natural next kernel after
`s2_dcf` (#229) from the same upstream. It is a candidate for our N3 radio hook's gain path
and for the raise side our `agc.c` deliberately leaves compiled out; `test_agc_step_vs_ours.c`
here measures it against the two controllers we already ship, so a maintainer can weigh the
three on one host.

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.

## The tests

`test_n3_agc_step.c` (vendored) is OpenN3Display's own host test: acquisition speed while
unlocked, the locked behaviour proved epoch-by-epoch equal to the rule shipped before the
header existed (random walks over every index and level region), stale-epoch handling,
lock transitions, the live 2026-12-15 "lock while overloaded" starts, and no-hunting checks.

`test_agc_step_vs_ours.c` (ours, AGPL-3.0-or-later) runs all three controllers **closed loop**
over the same synthetic scenario — a 5.8 GHz analog VTX close (overloaded at stock gain),
picture locked, then the drone departing — where each controller only ever sees the statistics
its own gain choice produces. The synthetic I/Q model is documented in the file header: an FM
carrier on a reduced-rate model, a fixed noise floor, per-component hard clip at ±1800 (the
ADC limit of OpenN3Display's own level model) and the post-tap quadrature collapse measured in
`demod/data/raw-2026-12-11/` (#32) — overdriven samples blended toward the ~42° axis, which is
what lifts `rho` into the documented overloaded range. The calibration is printed by the test:
`rho_q16` 57151 (0.872) overloaded — inside the documented 0.33–0.90 — and 51 (0.001) clean,
under `agc.c`'s 0.10 step-down threshold.

## The comparison, recorded (19.12.2026, zig cc, both tests exit 0)

| controller | first step | index/d at 2 s | at 5 s | at 8 s | down/up events, reversals |
|---|---|---|---|---|---|
| `n3_agc_step` (vendored) | **0.13 s** | 6 | 6 | 7 | 3 / 1, 1 |
| `agc.c` (ours, 1 Hz) | 1.00 s | 10 | 9 | 9 | 3 / 0, 0 |
| `fastgain.h` (ours, frame) | **0.00 s** | 8 | 8 | 0 | 2 / 9, 1 |

(index controllers: DJI gain index 0..13, 12 = stock; fastgain: steps down from stock, 2 dB
each. Lower index / higher d = less gain.)

What the run shows:

- **Overload escape.** From stock on a constant close-range VTX, `fastgain.h` reacts inside
  the first frame (`FG_HARD`, 6 steps at once) and settles in its peak dead band; the vendored
  `n3_agc_step` lands in its level dead band (index 6, level ≈ 573) within ~0.2 s using three
  two-notch events; our `agc.c` — one notch per second by design — is at index 9–10 after
  2–5 s. All three escape; they are tuned for different costs.
- **Lock-awareness.** Only `n3_agc_step` changes its rules with the picture state: quick while
  unlocked, the shipped 2.5 s-cooldown rule once locked (the vendored test proves the locked
  path is epoch-for-epoch equal to the pre-header rule). `agc.c` and `fastgain.h` have no lock
  input at all.
- **Weak signal.** The drone departing: `n3_agc_step` climbs (one notch per 2.5 s cooldown —
  slow by design, "a gain raised on noise would overload as soon as the VTX is switched on");
  `fastgain.h` climbs back to its window-open gain within ~0.1 s; `agc.c` holds, because its
  raise side is compiled out pending a real weak-signal input (the documented hypothesis).
- **Hunting.** None of the three hunts in the run: at most the one scenario-driven reversal
  each (the drone departing), zero for `agc.c`.

**For our architecture:** `n3_agc_step` is a candidate for the N3 radio hook's gain loop (it
is what OpenN3Display runs there) and, with its lock input wired to the decoder's field sync,
for the raise side `agc.c` leaves open. Nothing here is wired in yet — like `s2_dcf` (#229),
this PR lands the kernel, its own test and the comparison; integration is the follow-up.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/n3_agc -o build_test_n3_agc_step.exe demod/dsp/n3_agc/test_n3_agc_step.c
build_test_n3_agc_step.exe

python -m ziglang cc -O2 -I demod/dsp/n3_agc -I demod/dsp/agc -I release/v0.4/source/tinkerglass-analog/view -o build_agc_cmp.exe demod/dsp/n3_agc/test_agc_step_vs_ours.c demod/dsp/agc/agc.c -lm
build_agc_cmp.exe
```

Both print `all AGC tests passed` / `agc_cmp: all checks passed` and exit 0. The build
artifacts (`*.exe`, `*.pdb`) are not committed.