# n3_parfor_plan — the parfor decode-thread scheduling plan (OpenN3Display, post-v0.6.3)

Vendor port of the OpenN3Display parfor scheduling plan for the analog low-latency work:
the pure-integer decision of how `s2_sdr_daemon` splits one CVBS parfor (`cvbs_cfg_t.parfor`)
across its decode threads — the decode thread itself (slice 0) and up to two helpers (slices 1
and 2), all SCHED_FIFO 30 on the cores of the decode CPU mask. It is the remaining portable
piece of the 2026-12-22 eco-scan find after the IQ-demod fast path landed in #273.

The header is carried **unmodified** from [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display),
upstream path `device/analog-sdr/sdr/`, pinned to commit
`83bb371436c2c11da7c07a311bc706e5b3804529` (branch `feat/analog-latency-cpu-opt`, 2026-12-22,
GPL-3.0-or-later) and ported here under AGPL-3.0 section 13 (the SPDX header is kept). It was
verified byte-identical to the pinned commit (`git hash-object` = the API blob sha
`d14c344222cbebd6c2611508e820de71cbddbf14`). See [`THIRD_PARTY.md`](../../../THIRD_PARTY.md).

## Why this port — the latency finding

The plan is what keeps the parfor decode off the critical path on the N3's in-order A55:

- **Thread count follows the cores.** Three FIFO threads on two cores run as two slices and
  then one (the third waits for a whole slice), which is slower than splitting in two
  (ANALOG_RESEARCH §11.5: `dec_us` 7.5 → 45.5 ms with three threads on mask `6u`). So the
  helper count is derived from the decode CPU mask, never from a fixed thread pool.
- **Rows: the 24-row min-rows threshold.** Below `N3_PARFOR_MIN_ROWS` the caller runs alone
  (the futex wake costs more than it saves); from there on every core of the mask gets a
  slice, ≥ 8 rows each. Until v0.6.3 two helpers needed ≥ 45 rows, so the 30-row strips of an
  8-strip NTSC field ran on two threads (ANALOG_RESEARCH §40.2); from 24 rows the 30- and
  36-row strips of an 8-strip field use all three.
- **No pixel changes.** The decoder gives the same bytes for any split
  (`sdr/cvbs/test_cvbs_quality.c`, `parfor_reversed` / `parfor_tiny`), so none of this changes
  a pixel — it is purely a scheduling decision.

## Files

| file | what |
|---|---|
| `n3_parfor_plan.h` | the plan, vendored unmodified: `n3_parfor_cores` (decode cores 0-2 of the mask), `n3_parfor_helpers` (helper count + the 24-row threshold), `n3_parfor_slice` (the contiguous row split); includes only `<stdint.h>` |
| `test_n3_parfor_plan.c` | host unit test (3 checks) — runs on x64 with no goggles, no threads |

## Run the host test (no goggles)

Plain C11; the plan is pure integer, so the whole schedule is checkable on the host:

```
python -m ziglang cc -O2 -I demod/dsp/n3_parfor_plan -o test_n3_parfor_plan.exe demod/dsp/n3_parfor_plan/test_n3_parfor_plan.c
test_n3_parfor_plan.exe   # prints the three checks, ends with ALL PASS
```

## What the test checks

The test mirrors OpenN3Display's `tests/test_parfor_plan.py` (`test_plan_helpers_and_slices`)
against the documented reference:

1. `n3_parfor_cores` counts only the decode cores 0-2 of the mask — Core 3 (the renderer,
   `n3_analog_disp`) is never counted into the decode-thread plan (`0x7u` → 3, `0xeu` → 2).
2. `n3_parfor_helpers` — the min-rows threshold and the per-mask helper plan: on the default
   decode mask `0x7u` the caller runs alone below 24 rows and two helpers run from 24 on (the
   probe rows 8/23 → 0, 24/30/36/40/44/45/60/72/288 → 2); on two cores (`0x6u`) it is never
   more than one helper (§11.5); on one core (`0x1u`) always alone.
3. `n3_parfor_slice` — the slices are contiguous, cover `[0, rows)` exactly, are ≥ 8 rows each
   on three threads, and use the v0.6.3 cut points (caller first half with one helper, first
   third with two), over every row count 0..600 and every mask.

## Scope

- Vendor port of OpenN3Display `83bb3714` (`feat/analog-latency-cpu-opt`, 2026-12-22 eco-scan
  find); the header is unmodified, the test is our host mirror of the upstream Python test.
  Prior art: [`docs/prior-art/n3-parfor-plan-2026-12-22.md`](../../../docs/prior-art/n3-parfor-plan-2026-12-22.md).
- Nothing here is wired into the live pipeline yet — it lands in `demod/dsp/` ahead of the N3
  bring-up that consumes it, the same state as the other vendored kernels and #273.