# `demod/dsp/n3_rt_budget` — the real-time CPU budget for the decoder thread

This directory carries one vendored kernel from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) /
`s2_rate` (#234) / `dvr_mjpeg` (#235) / `n3_freeze` (#236) series: the same upstream, the same
vendoring rules. This kernel is refreshed past the series pin to v0.6.3 — see below.

## What is vendored

`n3_rt_budget.h` and `test_n3_rt_budget.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to tag **`v0.6.3`**, commit
`9d6d3bab559fba1118f607877ee56fcafb686256` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda).
The base port used the series pin `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`; this refresh moves
the kernel to v0.6.3, which adds the dedicated I/Q-thread bucket (`N3_RT_IQ_DRAIN_PCT` 75 /
`N3_RT_IQ_FULL_US` 120000 — the FM_FLG_IQ_OUT thread runs the IF filter and FM detector for QUAD
10 MHz at 30.72 MB/s and can sit above 65 % for over a second) and the per-instance `full` /
`drain_pct` fields the test now exercises. Both files were verified byte-identical to the v0.6.3
blobs (`git hash-object` = the API blob sha `24fd0452…` / `3da2bd0e…`).

## What it is

How much **real-time CPU one decoder thread may use**. The N3 kernel monitor kills a thread that
uses about 950 ms of CPU per second in the real-time class, and a thread that never sleeps there
keeps DJI's services off its core. [analog-n3](https://github.com/TamairNV/analog-n3) (commit
`d6a7d30`, cited in the header) found this and limits its threads per a fixed 1 s window; this is
a separate design **without window edges**: every microsecond of CPU fills a bucket that drains
at 65 % of real time. A full bucket means normal scheduling until it is empty. The most real-time
CPU in any one second is 650 + 200 + one check interval — under 900 ms. A normal decode uses
about 400 ms/s and never gets near it. v0.6.3 gives the I/Q thread (FM_FLG_IQ_OUT — the IF filter
and FM detector for QUAD 10 MHz at 30.72 MB/s) its own smaller bucket: it drains at 75 % with a
120 ms full size, because its startup load can sit above 65 % for over a second (750 + 120 + one
check interval is still under 900 ms).

## Why this repo carries it

It is the scheduling guard for the N3 decoder thread (#73, mapped in #230): the decoder runs in
the real-time class to keep its latency low, and without a budget the kernel monitor kills it —
or it starves DJI's own services off the core. The leaky-bucket design (no window edges, so a
burst that straddles a 1 s boundary is still bounded) is what lets the thread keep real-time
scheduling for a normal decode while a stuck or runaway load is pushed back to normal scheduling
until the bucket drains. It sits next to the decode/video path this repo carries; when the N3
hook/daemon flow is wired up, the decoder thread calls `n3_rt_budget_tick` between its work. It
has no direct counterpart in this repo, so the vendored host test is itself the validation, as in
#232/#233/#234/#235/#236.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new RT-budget repos in the niche; the N3 analog
ecosystem is mapped in #230): the kernel is OpenN3Display's own code; it cites
[TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0-or-later, pushed 2026-12-18)
commit `d6a7d30` for the fixed-window real-time limit this design replaces. Nothing of theirs is
copied here. Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean one-way combination under
AGPLv3 §13; the vendored files are unmodified and keep their licence.

## The test

`test_n3_rt_budget.c` (vendored) simulates a decoder thread one minute at 2 ms steps under
different load profiles and checks the budget holds:

- a **normal** decode (40 % CPU) never leaves the real-time class (0 drops);
- a **heavy** load with a 100 % catch-up burst every 5 s also never leaves it (0 drops);
- a **stuck** thread (100 % CPU) peaks at ≤ 900 ms/s in the real-time class, goes back to normal
  scheduling (1 drop) and does not return while the load stays stuck;
- a **late hog** (idle, then flat out across a 1 s window edge) still peaks at ≤ 900 ms/s — the
  no-window-edge design bounds it;
- a **stuck I/Q thread** (the v0.6.3 75 % / 120 ms bucket) peaks at ≤ 900 ms/s in the real-time
  class and gives up real-time scheduling once (1 drop);
- a **recovering** load (100 % for 20 s, then normal) returns to the real-time class once the
  bucket drains;
- being **asleep for a minute** is not counted as use, and clocks that step backwards are ignored.

It prints `rt budget: ALL PASS` and exits 0. The build artifacts (`*.exe`, `*.pdb`) are not
committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/n3_rt_budget -o build_test_n3_rt_budget.exe demod/dsp/n3_rt_budget/test_n3_rt_budget.c -lm
build_test_n3_rt_budget.exe
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.