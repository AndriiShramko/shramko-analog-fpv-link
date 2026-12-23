# Prior art — `n3_parfor_plan`: the parfor decode-thread scheduling plan (2026-12-22 eco-scan find)

The remaining portable piece of the **2026-12-22** eco-scan find (goal 969288d5) after the
dependency-free step-5 fast path `n3_iq_lut_hold` landed in PR #273. Landed here as its own PR on
branch `task/n3-parfor-plan`, because — unlike `n3_iq_lut_hold`, which lives inside the very file
#273 vendored (`n3_iq_demod.h`) and so had to extend that PR — `n3_parfor_plan.h` is a standalone
new header with no dependency on anything #273 carries, so it ports cleanly on its own from the
fork base.

## The find

`n3_parfor_plan.h` — OpenN3Display commit `83bb371436c2c11da7c07a311bc706e5b3804529` on branch
`feat/analog-latency-cpu-opt` (2026-12-22, **1 commit ahead of `main`/v0.6.3 `9d6d3bab`; not yet
merged upstream**). It is the pure-integer plan for how `s2_sdr_daemon` splits one CVBS parfor
(`cvbs_cfg_t.parfor`) across its decode threads: the decode thread itself (slice 0) and up to two
helpers (slices 1 and 2), all SCHED_FIFO 30 on the cores of the decode CPU mask. Three inline
functions — `n3_parfor_cores`, `n3_parfor_helpers`, `n3_parfor_slice` — decide the helper count and
the row split before any thread is woken, so the whole schedule is host-checkable.

## Why it matters

It is the scheduling half of the same latency work as `n3_iq_lut_hold` (#273): keeping the parfor
decode off the critical path on the N3's in-order A55 (Andrei's priority: analog FPV on the N3 +
Goggles 2).

- **Thread count follows the cores** — three FIFO threads on two cores run as two slices and then
  one, slower than splitting in two (ANALOG_RESEARCH §11.5: `dec_us` 7.5 → 45.5 ms on mask `6u`),
  so the helper count is derived from the decode CPU mask, never a fixed pool.
- **The 24-row min-rows threshold** — below `N3_PARFOR_MIN_ROWS` the caller runs alone (the futex
  wake costs more than it saves); from 24 rows every core of the mask gets a slice ≥ 8 rows, so the
  30-row strips of an 8-strip NTSC field and the 36-row PAL strips use all three threads (§40.2;
  until v0.6.3 two helpers needed ≥ 45 rows and those strips ran on two threads).
- **No pixel changes** — the decoder gives the same bytes for any split
  (`sdr/cvbs/test_cvbs_quality.c`, `parfor_reversed` / `parfor_tiny`); this is purely a scheduling
  decision.

## Prior-art comparison

| Source | What it is | Status here |
|---|---|---|
| OpenN3Display v0.6.3 (`9d6d3bab`) | the parfor split was inline in the daemon (≥ 45-row threshold) | not vendored here (the daemon itself is not vendored) |
| OpenN3Display `83bb3714` `n3_parfor_plan.h` | the pure-integer scheduling plan (helper count + 24-row threshold + slice split) | **landed in this PR** (post-v0.6.3) |

The same upstream commit as `n3_iq_lut_hold` (#273); `83bb3714` adds both the IQ-demod fast path and
this scheduling header. `n3_parfor_plan.h` is independent of `n3_iq_demod.h` / `n3_mrc4_iq.h`, so it
ports as its own PR rather than extending #273.

## What is ours

The vendored `n3_parfor_plan.h` is **unmodified** (SPDX header kept, verified byte-identical to the
pinned commit — `git hash-object` = the API blob sha `d14c344222cbebd6c2611508e820de71cbddbf14`).
The host test `test_n3_parfor_plan.c` is ours: a C mirror of OpenN3Display's
`tests/test_parfor_plan.py` (`test_plan_helpers_and_slices`), which upstream runs by generating C
from Python — there is no standalone upstream C test to vendor. Combined under AGPL-3.0 section 13
(GPL-3.0-or-later code with ours). The `THIRD_PARTY.md` pin is added accordingly.

## Tests run (no goggles)

- Host test `demod/dsp/n3_parfor_plan/test_n3_parfor_plan.c` (zig cc, x64): **ALL PASS** — 3 checks
  over the documented reference: `n3_parfor_cores` (Core 3 never counts), `n3_parfor_helpers` (the
  24-row threshold + the per-mask helper plan over the probe rows), and `n3_parfor_slice`
  (contiguous full coverage, ≥ 8-row slices on three threads, the v0.6.3 cut points) over every row
  count 0..600 and every mask.

## Upstream status / re-sync note

`83bb3714` sits on the unmerged upstream feature branch `feat/analog-latency-cpu-opt`. If it changes
before it lands in OpenN3Display `main`, re-sync the vendored `n3_parfor_plan.h` to the merged
commit and re-run the host test.

## Authors to invite

- **nitinbngowda** (OpenN3Display) — author of the parfor scheduling plan.