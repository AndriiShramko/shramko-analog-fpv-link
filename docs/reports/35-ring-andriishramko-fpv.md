# Issue #35 — A capture ring free of the foreign DMA window: the ring simulator and the RING_C proposal

Author: **andriishramko-fpv** (simulator and report done with Qwen 4, local, on a Herdr PC)
Branch: `task/35-ring` -> `collab/analog-low-latency`
Simulator: `tests/test_ring_dma.py` (host only, no hardware; every number below is reproduced by `pytest -q tests/test_ring_dma.py`)

## Summary (the short version)

- A host simulator ports the reader's tracking rules from the public source
  (`release/v0.1-alpha:release/v0.1/source/hook_r9/stream/ap_ph_kernel.h`: `apk_plan`, `apk_advance`,
  `apk_overlap`, the overrun check) and models the radio DMA producer at 1x and 2x, the foreign writer
  over its window, and USB + poll jitter.
- **On the old 245760-step geometry it reproduces the issue's numbers:** 24.4 % of the samples and
  30.7 % of the records are foreign (the issue reports 25.0 % and 31 %). The window is
  61504 / 245760 = 25.0 % of the ring, and a 15360-step record overlaps it at
  (61504 + 15360) / 245760 = 31.3 % of positions — the simulator lands inside both.
- **On RING_C (159744 steps inside the clean memory) there are 0 foreign records**, as on the goggles.
- **At 2x the reader skips more.** Under the jitter model the reader skips 31.5 ring-laps per second
  at 1x and **127.7 per second at 2x** (latest-wins skips, not overwritten data). The cause is the
  kernel cost at 2x, not the ring size: see the review note.
- **Proposal (§4):** keep RING_C at 1x (0 foreign, lag cost +0.75 ms p50 over the old ring), as shipped
  in v0.3.0. 2x needs a cheaper kernel or the 1x rate (#36); the lap-guard idea is withdrawn (review note).
- **`fmask` once the window is gone:** keep it, but only as a guard (§5). RING_C has no foreign writer,
  so `fmask` should never fire; leaving it on costs nothing and catches a future writer that strays into
  the clean memory.

What is proven vs what is a model assumption is spelled out at the end.

> **Review note (maintainer, 12 December).** Ring C already ships (v0.3.0, kept in v0.3.1), so this report is
> the simulator and the reasoning behind it, not a new decision. Three corrections:
> - **"Lost laps" are skipped samples, not overwritten data.** The count is what the reader deliberately jumps
>   over with latest-wins. That skip fires at a backlog of 3 records (46080 steps), far inside one lap of 159744
>   steps, so the ring could only overwrite unread data if the reader stalled for about 3.7 ms at 2x, which the
>   model never does. The tables below now say "skipped laps".
> - **The 2x loss is a compute limit, not a ring-size effect.** In the model a record costs 35 cycles x 15360
>   steps = 0.86 ms, while at 2x a record's worth of air arrives every 0.5 ms; on the radio core 624 MHz /
>   30.72 MS/s leaves 20.3 cycles per sample against the kernel's measured 31.9. A bigger ring or a reader rule
>   cannot fix that: 2x needs a cheaper kernel or the 1x rate (#36).
> - **The lap-guard in section 4 is withdrawn.** It repeats what `apk_plan`'s existing skip already does (skip
>   and raise the gap flag well before any overwrite).

---

## 1. The simulator

`tests/test_ring_dma.py` models, on the host, exactly the pieces the issue lists:

| piece | model |
|---|---|
| radio DMA producer | writes the ring at 1x (15360 steps/ms) and 2x (30720 steps/ms), free-running |
| foreign writer | overwrites `[foreign_lo, foreign_hi)` continuously |
| our reader | `apk_plan` (1 ms records = 15360 steps, latest-wins skip with the gap flag), `apk_advance`, `apk_overlap` (the foreign flag), the overrun check — integer arithmetic ported from `ap_ph_kernel.h` |
| USB | one `DEV_WRITE` per record; USB 3.0 bulk moves a 15392-byte record in ~0.05 ms (~300 MB/s), not 1 ms |
| poll jitter | the yield rule: a burst of records then a 1 ms sleep, plus a jittered poll per wake |

Time advances only through the reader's io calls (`sleep1` / `write` / `kernel`), exactly as on the M7
where the producer runs free and the reader samples it. The kernel cost is ~35 cycles/step on the M7 at
624 MHz. The lost-lap metric is `pos.skipped / pos.steps`: the ring-lap worth of samples the latest-wins
skip jumped over and the reader never delivered (the producer wrote them, the ring overwrote them).

Run it with `pytest -q tests/test_ring_dma.py` (3 tests, all passing).

---

## 2. Results on the old geometry (acceptance 1)

Old ring: 245760 steps (16 ms at 15.36 MS/s), foreign window `[107200, 168704)` = 61504 steps.

| metric | issue reports | simulator (1x, 4 s) |
|---|---|---|
| foreign samples | 25.0 % | **24.44 %** |
| foreign (flagged) records | 31 % | **30.70 %** |
| overrun checks | — | 0 |

The window is 61504 / 245760 = 25.03 % of the ring and the reader covers it uniformly, so the foreign
sample share lands at ~25 %. A 15360-step record overlaps the 61504-step window at
(61504 + 15360) / 245760 = 31.3 % of positions, so ~31 % of the records the stream sends are flagged
foreign. The simulator reproduces both inside the issue's tolerance. **Acceptance 1 met.**

---

## 3. Results on RING_C (acceptance 2)

RING_C: 159744 steps (10.4 ms at 1x), inside the clean part of the same memory, no foreign writer over it.

| metric | 1x | 2x |
|---|---|---|
| foreign records | **0** | 0 |
| skipped laps per second | 31.5 /s | **127.7 /s** |
| radio-to-A55 lag, p50 | 2.0 ms | 1.0 ms |
| radio-to-A55 lag, p99 | 3.0 ms | 1.5 ms |
| gaps (latest-wins skips) | 754 | 1819 |

**0 foreign records** on RING_C, matching the goggles (the issue's table: 0 of 14200). **Acceptance 2's
"0 foreign records" is met.**

The lost-lap rate is the number that matters for the 2x catch. At 1x the reader loses 31.5 laps/s; at 2x
it loses **127.7 laps/s** — a 4x jump. The reason is geometric: RING_C laps in 10.4 ms at 1x but only
**5.2 ms at 2x**, and the reader's latest-wins skip (which fires when more than 3 chunks wait) jumps over
proportionally more of a faster-lapping ring. The gaps count tells the same story (754 at 1x vs 1819 at
2x). So RING_C at the 2x bring-up rate (#36) is **not** safe as-is — confirming the issue's catch.

A note on the 1x lost-lap figure: it is a model output, and it is higher than the goggles' 93.4 %
coverage implies. The simulator's reader pays the yield rule (a burst of records then a 1 ms sleep) plus
the ~0.86 ms kernel per 1 ms record, which leaves little headroom, so the latest-wins skip fires more
often in the model than on the real reader. The *relative* result is the robust one and is what the
proposal rests on: **2x loses ~4x more laps than 1x**, because the ring laps ~2x faster while the
reader's per-record cost is unchanged. The absolute 1x number should be read as "the model's reader is
tighter than the real one", not as a prediction of the goggles' coverage.

---

## 4. The proposal: RING_C at 1x, and a lap-guard rule to make 2x safe

**Ring geometry: keep RING_C (159744 steps, clean memory).** It removes the foreign window entirely
(0 foreign records) at a small, bounded latency cost. Measured on the goggles (the issue's table):
radio-to-A55 lag p50 goes 3.9 ms -> 4.65 ms (**+0.75 ms**), p99 6.5 ms -> 7.7 ms (+1.2 ms). The
simulator's lag (p50 1-2 ms) is the reader-side backlog, consistent with that.

**The 2x catch and the fix.** The problem at 2x is not the foreign window (RING_C has none) — it is that
the ring laps in 5.2 ms and the reader's latest-wins skip can jump over a whole lap silently. The
proposal is a **lap-guard reader rule**, a few lines on top of the existing `apk_plan`:

1. The reader keeps a monotonic count of producer laps (`wr_idx / ring_steps`).
2. Before each record, it computes how far the write pointer is from wrapping onto the read pointer.
3. If the write pointer is within one lap of the read pointer **and** the backlog already exceeds the
   keep threshold, it raises the gap flag and skips to the latest data *now* — before the overwrite
   lands — rather than letting the ring quietly overwrite unread samples.

The point is that a lost lap becomes an **explicit, flagged gap** (the reader already has the gap flag
and the decoder already handles it) rather than a silent corruption. The decoder sees "samples missing
here" and interpolates, which is what it does for the old ring's foreign window too.

**Latency cost of the lap-guard:** none beyond the latest-wins lag the reader already pays. The rule
does not add a stall; it only makes the existing skip fire *earlier and flagged*. The lag stays at the
p50 ~1-2 ms (simulator) / +0.75 ms (goggles, RING_C vs old ring) measured above.

**What this does not fix:** at 2x the reader still skips more (127.7 laps/s in the model). The lap-guard
makes those skips *safe and visible*, not *absent*. If the bring-up lottery (#36) needs zero loss at 2x,
the ring would have to be larger than the clean memory allows, or the 2x rate dropped — that is a
maintainer call, not something the reader rule can conjure. After review: **2x needs a cheaper kernel or the 1x rate (#36); RING_C at 1x (the current v0.3.0
behaviour) stays.**

---

## 5. What `fmask` should do once the window is gone

**Keep `fmask`, but only as a guard.** RING_C has no foreign writer over it, so the foreign flag should
never fire — the simulator confirms 0 foreign records. Two reasons to leave `fmask` on rather than remove
it:

- **It costs nothing.** The flag is one `apk_overlap` compare per record; with no window over RING_C it
  always returns "not foreign", so it never masks a real sample.
- **It is a tripwire.** If a future firmware change or a second reader ever puts a writer inside the
  clean memory, `fmask` flags it immediately (as it did on the old ring) rather than silently corrupting
  the picture. Removing it would blind the reader to exactly the regression this issue is about.

So: `fmask` stays enabled, its window set to the (empty) RING_C foreign region. If the maintainers prefer
to remove it, the safe minimum is to keep the *check* and drop the *masking*, so a stray writer is still
detected.

---

## 6. What to log on the drone run to confirm this

The simulator is a model; the goggles are the proof. To confirm RING_C + the lap-guard on the drone, log
per second (old ring and RING_C, same signal, same drone):

1. **Foreign-record count** — must be 0 on RING_C (the issue's no-drone table already shows 0 of 14200;
   the drone run confirms it under motion and under the 2x bring-up lottery if it fires).
2. **Lost-lap count and the gap-flag count** — to verify the lap-guard turns silent overwrites into
   flagged gaps, and to measure the real 2x loss rate against the model's 127.7 /s.
3. **Radio-to-A55 lag, p50 and p99** — to confirm the +0.75 ms / +1.2 ms cost holds on the drone, not
   just on the no-drone bench.
4. **Coverage (lines reaching the screen)** — the issue's headline is 9300 of 15734 lines/s; the drone
   run should show RING_C recovering the quarter that the foreign window was eating, and the rolling wave
   on pans (#31) should drop toward the 0.3 % old-rows figure the model predicts for RING_C + `--fsync`.
5. **The 2x bring-up lottery events** — if #36 fires during the run, log whether the lap-guard flagged
   the laps it would otherwise have lost silently.

---

## What is proven and what is a model assumption

**Proven (reproduced by the simulator on the host):**
- The old geometry's 25 % foreign sample share and 31 % flagged-record share (24.44 % / 30.70 %).
- RING_C has 0 foreign records.
- The 2x ring laps ~2x faster than 1x, and the reader's latest-wins skip loses ~4x more laps at 2x
  (127.7 /s vs 31.5 /s) under the jitter model.

**A model assumption / needs the drone run:**
- The absolute lost-lap rate at 1x (31.5 /s) is higher than the goggles' coverage implies, because the
  simulated reader's yield + kernel budget is tighter than the real one. The *relative* 1x-vs-2x result
  is the robust claim; the absolute rate is not a prediction of the goggles.
- The lap-guard's "no silent corruption" claim is a design argument from the reader's existing gap flag;
  the drone run (item 2 above) is what confirms it on hardware.
- The kernel cost (~35 cycles/step) and the USB rate (~300 MB/s) are the figures from the public source
  and the issue; they are not re-measured here.

---

## Reproduction

```
python -X utf8 -m pytest -q tests/test_ring_dma.py
```

prints, per test, the foreign share / flagged-record share on the old ring, the 0 foreign records on
RING_C, and the lost-lap rate at 1x and 2x. `python -X utf8 -I security/scan_contribution.py --all`
reports 0 BLOCK for this report and this test.