# The wave and the +5 ms, on one set of numbers (issue #44)

Issue [#44](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/44) asks for the
rolling tear to be removed *without* paying the ~+5 ms the whole-field writer (`--fsync`) costs.
This is a PC model of that trade-off — [`tools/wave_model.py`](tools/wave_model.py) — so the
route can be argued before any goggles time is spent. Nothing here was run on the goggles.

## The timing the model is built on

All measured on the goggles, 2026-12-08
([`prior-art/display-genlock-beamracing.md`](prior-art/display-genlock-beamracing.md);
`release/v0.3/source/writer/stream/plane/plane_core.h` + `sdr_plane_out.c` on `main`):

| | |
|---|---|
| panel latch | 100.08 Hz, period `P = 9992 us` |
| panel active scan | `SCAN_US = P*1083//1100 = 9837 us` (latch → end of the last active row) |
| NTSC field | 59.94 Hz, `FIELD_US = 16683 us`, 240 active rows `ROW_US = 63.556 us` apart |

The panel (100.08 Hz) is *faster* than the field rate (59.94 Hz): it re-scans every field about
1.67 times, and the two rates beat. **That beat is the whole story.**

## What the model shows

`python docs/latency/tools/wave_model.py` (the model's own numbers; the maintainer's harness,
not in the repo yet, may differ by the fraction of a millisecond real decode/wake jitter adds):

| mode | tear share | mean line age at first show |
|---|---|---|
| `--front` (single buffer, in place, free-run) | 32.3 % | 5.00 ms |
| `--fsync` (whole-field push at row 109) | 0 % | 9.23 ms |
| **genlock** (Qsync push-triggered / 60 Hz panel) | **0 %** | **1.50 ms** |

These land on the issue's own figures — `--front` "29.7 % of refreshes … a bar breaks by 18 px
at p95", "4.96 ms before, 9.75 ms with" `--fsync` — which is the check that the model is wired
to the right physics. The model reproduces `pc_fsync_need() = 109`, the issue's "row 109 of 240".

## Why each mode lands where it does

- **`--front`.** One buffer, written in place, panel free-runs. The write front and the scan
  drift, so on ~a third of refreshes the scan crosses a row being rewritten to the new field:
  the top shows the new field, the bottom the old one — a tear. A line is shown as soon as it is
  written and scanned, so the mean age is low, ≈ `P/2 = 5 ms` (the model's 5.00 ms).
- **`--fsync`.** Field `n` is filled into a buffer the panel is *not* scanning and pushed once
  the rest of the field is guaranteed to arrive ahead of the scan (`pc_fsync_need`, row 109).
  Every refresh then shows exactly one field — no tear — but a line now waits for the push, which
  costs ≈ +4.2 ms in the model (the issue's +5 ms).
- **genlock.** Lock the panel's refresh to the field — DJI Qsync push-triggered refresh, or a
  60 Hz panel config (prior-art options 4/5). The scan can no longer overtake the write, so the
  tear vanishes *by construction*; and because the writer stays a front buffer, a line is shown
  one writer-margin after it is produced. The model's 1.50 ms is the writer allowance
  (`JIT_US`); prior-art puts the real figure at ≈ 1–4 ms depending on the route.

## The answer to #44

The tear is not a property of the front buffer — it is the 100.08 Hz / 59.94 Hz beat. Lock the
panel to the field and the beat disappears: **no tear, and no +5 ms.** The `--fsync` whole-field
push is only needed *because* the panel free-runs faster than the field; genlock removes the need
for it. This is the prior-art's option 4/5, confirmed on a PC model.

What the model does **not** settle (needs the goggles, the owner's step): whether the panel's Qsync
VFP stretch (stock 16 lines) is wide enough for the ~6.7 ms the 59.94 Hz genlock wants, or whether
the 60 Hz / 50 Hz Iris config (`iris_cfg_seeya_fhd_{50,60}fps_video`) is the cleaner lock. Both are
listed in the prior-art with the measurements that would decide them.

## Caveats

- The model is the writer/panel timing only. It does not model the FM decoder, the USB transport,
  the display queue or the Iris — those are budgeted in [`notes-claude.md`](notes-claude.md).
- The genlock row is a closed form (lock the panel to the field → no tear, age = the writer
  margin), not a discrete-event simulation; the tear and the ages for `--front`/`--fsync` are.
- The maintainer's own harness is not in the repo yet. If it is published, the model's numbers can
  be cross-checked against it line for line.

## How to run / test

```
python docs/latency/tools/wave_model.py     # prints the table above
python -m pytest tests/test_wave_model.py   # 7 tests pin the timing and the trade-off
```

Worked with Qwen 4 (local) on a Herdr PC.
