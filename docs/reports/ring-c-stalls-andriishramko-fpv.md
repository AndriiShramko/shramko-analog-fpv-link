# Issue #46 — Why ring C's capture stalls while the drone transmits: a read-only analysis

Author: **andriishramko-fpv** (analysis done with Qwen 4, local, on a Herdr PC)
Branch: `task/46-ring-c-stalls` -> `collab/analog-low-latency`
Sources read (all from `upstream/main`, `release/v0.3/source/hook_r13/`): `s2_ap_hook.c`, `stream/ap_ph_kernel.h`
(`apk_trk_update`, `apk_tm`, `apk_run`), `stream/stream_ph.h`, `stream/ap_bench.h`, `docs/KNOWLEDGE.md`. Plus issues #35
(ring C) and #36 (the bring-up lottery). Nothing was run on goggles; every check below is a plain read-only command list.

## Summary (the short version)

- The stall is **writer-side, not reader-side**. In the issue's own table `samples/wall` (82.5 %) sits right under
  `index/wall` (83 %): the reader delivers essentially everything the ring holds, so it is **not** losing laps
  (idea 3 in the issue does not survive the table). What is missing is air the DMA never put in the ring.
- The signal-dependence points at the **stock firmware's receive chain**: with a drone on, the scan slot / gain
  control is active, and #36 already shows the dump engine's rate latches to the stock scan-slot channel word and that
  the drone raises the unstable-rate share. A writer that is re-armed, rate-hopped, or bus-starved by that activity
  would lose air only while a signal is present.
- The **ring-dependence is the part the source alone does not settle.** Ring C (10.4 ms/lap) stalls, the old ring
  (16 ms/lap) does not, on the same dump engine. The two real differences are the lap time and the memory region
  (ring C sits in the clean part, the old ring spans the foreign window). The cheapest way to tell them apart is the
  time-model run the maintainers already planned (`AP_PH_FLAG_TM`), plus one read-only register probe — both below.
- The decisive next measurement is the one the issue already queues: **`AP_PH_FLAG_TM` with the drone on.** It turns
  each writer stall into a length and a ring position. Until that output exists, every ring-dependent claim is a
  hypothesis, and this report says so for each.

What is proven from the source vs what is a hypothesis is marked throughout; the "what I could not check" section at
the end lists the rest.

---

## 1. What the numbers in the issue say

The issue's table (v0.3 live run on ring C, 120 s pieces, RX gain 0):

| Piece | Drone | index/wall | samples/wall | marked gaps/s | M7 cycles p50 |
|---|---|---|---|---|---|
| 1-3 | off | 97.97-98.01 % | 93.9 % | 23.5-24.7 | 547 k |
| 4 | on | 92.11 % | 89.21 % | 17.9 | 545 k |
| 5 | on | 86.74 % | 85.08 % | 11.0 | 481 k |
| 6 | on | 84.20 % | 82.99 % | 8.4 | 425 k |
| 7 | on | 83.40 % | 82.25 % | 7.8 | 424 k |
| 8 | on | 83.62 % | 82.49 % | 7.6 | 425 k |

Three facts fall straight out of it:

1. **`index/wall` tracks `samples/wall` to within ~0.5-4 % in every piece.** The stream's logical index and the air
   that actually arrived move together. If the reader were dropping laps, `samples/wall` would fall well below
   `index/wall` (the index would jump over holes the reader never sent). It does not. **The reader is keeping up; the
   air is missing before it reaches the ring.**
2. **The loss needs ring C *and* a signal.** Ring C with no drone is 98 %; the old ring with a drone is 98 %; only
   ring C with a drone falls to 83-87 %. So neither the ring nor the signal alone is the cause — their combination is.
3. **The loss grows over the first minutes, then flatlines** (92 % -> 84 % over pieces 4-6, then ~83 %). A transient
   that settles is the signature of something converging — a gain/AGC loop, a scan lock, a rate latch — not of a
   fixed periodic pause, which would be flat from piece 4.

The issue's PC replay puts the holes at 1-7 ms, ~30-35 per second (an alternate fit: fixed 5.5 ms stalls at 24/s).
The baseline 98 % with no drone matches the time model's own comment that the daemon's 28 ms "age" is ~1.85 % of wall
time lost in stalls — so ~98 % is the *healthy* floor, and the drone is taking another ~15 % off it.

## 2. How the "index" is measured, and why it indicts the writer

`ph_hdr_t.sample_index` is documented in `stream/stream_ph.h` as the "ring-step index of payload[0], counted from
stream start at the RXDFE rate", and `PH_HF_GAP` means "sample_index jumped: data before this chunk was lost". In
`apk_run` (`ap_ph_kernel.h`) the value the header carries is `vout`, which without the X2 tracker is
`pos.rd_idx - start_idx` — the reader's own advance through the ring — plus any latest-wins skip jumps and any
stall steps the time model banks.

The reader's `rd_idx` is pinned to the writer: `io->track()` calls `ph_track()`, which reads the dump engine's live
write pointer from the register `dump_base + 0x5c` and folds it into the tracker's cumulative `wr_idx`
(`apk_trk_update`). The reader can never plan past `wr_idx`, and the latest-wins skip only ever jumps `rd_idx`
*forward* toward `wr_idx - guard - keep`. So `sample_index` is a faithful proxy for **how far the DMA write pointer
has actually gotten**, not for how fast the reader is.

That is the whole ballgame for idea 3: a reader that was losing laps would show `samples/wall` well under
`index/wall`. The table shows them together. **The writer is the one stalling.** Everything below is about *why the
DMA write pointer loses ~15 % of its air on ring C only when a signal is present.*

---

## 3. The ideas, tied to the numbers they explain — and the ones they do not

### Idea 1 — the stock firmware touches the dump engine when it sees a signal

**What it is.** The RXDFE dump is the stock engine; the hook only re-arms it and reads its write pointer. When a
drone is on the air, the stock receive chain is fully live: the scan slot sweeps, the gain control (AGC) settles, and
#36 already proved the dump engine's *rate* latches to the stock scan-slot channel word (`0x0856` -> 2x, `0x0a00` ->
1x) and that **the drone raises the unstable-rate share** (2x in 2 of 2 bring-ups with the drone on vs 5 of 25
without, p = 0.04). If, with a signal present, the stock firmware re-arms the engine, hops its rate, or holds it off
during a scan slot, the write pointer loses air exactly when the drone is on.

**Numbers it explains.** The signal-dependence (fact 2) directly. The grow-then-flat shape (fact 3) fits an AGC /
scan-lock converging over the first minutes. The falling marked-gaps and falling M7 cycles per record (the issue's
"longer stalls nobody sees swallow the short ones the hook does mark") fit stalls that get *longer and rarer* as the
receive chain settles into a locked state.

**Numbers it does not explain.** The ring-dependence. The dump engine is the *same* engine for ring C and the old
ring, so a firmware action on the engine should stall both equally. The old ring holds 98 % with the same drone on the
same stand. Idea 1 needs an extra ingredient to be ring-specific — either the engine action interacts with the ring
geometry (idea 1b below), or the old ring's 98 % was measured under a better bring-up state than ring C's 83 % (the
two are not proven to be coin-toss-comparable; #36 shows the state is a lottery).

**Idea 1b — the rate hop is the stall.** Sharper version: it is not that the engine pauses, it is that the engine's
*rate* changes under the hook. At 2x the write pointer runs at 30.72 MS/s while the stream is counted at 15.36 MS/s;
`apk_trk_update` then refuses readings "further ahead than the clock allows" (the `rejects` counter — the same one
that classifies #36's states). A run that keeps flipping between 1x and 2x as the scan slot moves would lose the
air counted at the wrong rate and mark fewer, longer gaps. This is testable read-only *today* (check 1 below) and it
is the cheapest kill, because #36 already gives the reject signature.

### Idea 2 — bus or memory contention with the stock receive chain

**What it is.** The dump buffer is SHARERAM (`0x731d8000`), shared between the AP and the radio's L1C. The RXDFE
dump DMA writes it continuously. With a drone on, the stock receive chain and any other DMA write SHARERAM more, and
the dump DMA loses bus time — the write pointer advances in bursts, netting ~83 % of wall.

**Numbers it explains.** The signal-dependence (more SHARERAM traffic with a signal). It is ring-agnostic on its
face, which is its weakness.

**Numbers it does not explain.** The ring-dependence, unless ring C and the old ring sit in different SHARERAM
regions with different contention. Ring C is deliberately in the *clean* part (no foreign writer over it); the old
ring spans the foreign window `[107200, 168704)` steps = `[0xD1E00, 0x149000)` bytes. If the stock receive chain's
extra traffic with a signal lands on the region ring C occupies, ring C stalls and the old ring (whose busy region is
the foreign window) does not. That is a memory-map question the source does not answer — it needs the SHARERAM map
and which master writes which region (check 2 below).

**A contention tell-tale that argues against pure bus starvation:** bus contention would slow the write pointer
*smoothly and proportionally*, not produce 1-7 ms holes at 30-35/s. The PC replay's hole structure (discrete ms-scale
holes) looks more like discrete stalls (idea 1) than a smooth bandwidth tax (idea 2). This does not kill idea 2, but
it lowers its prior.

### Idea 3 — the loss is in our reader (laps lost on the shorter ring) — *ruled out by the table*

**What it is.** Ring C laps in 10.4 ms vs the old ring's 16 ms; if the reader's lag ever exceeded a lap, the ring
would overwrite unread samples and the reader would lose air the writer did deliver.

**Why the table kills it.** `samples/wall` (82.5 %) sits right under `index/wall` (83 %). A reader losing laps sends
*less* air than the index claims (the index jumps the holes); here they move together, so the reader delivers ~all
the air the ring holds. The reader's latest-wins skip also caps its own lag at ~3 chunks (~3 ms), well inside even
the 10.4 ms lap. **The reader is not the loser here.** (It is worth keeping idea 3 on the list for the *2x* case —
#35 showed ring C laps in 5.2 ms at 2x and the reader can lose a lap there — but the no-2x numbers in this table do
not show it.)

### Idea 4 (added) — the tracker under-counts, so the "loss" is partly a measurement

**What it is.** `index/wall` comes from `wr_idx`, which `apk_trk_update` builds from pointer readings and *refuses*
readings further ahead than the clock allows. If ring C's shorter lap makes legitimate readings look "too far ahead"
more often, `wr_idx` (and the sample index) under-counts real air, and part of the 15 % is the tracker, not the DMA.

**Numbers it would explain.** A loss that is specific to the shorter ring (ring C laps ~1.5x more often than the old
ring, so more readings sit near a lap boundary where the clock check is tightest).

**How to tell it from a real stall.** The time model (`apk_tm`) is fed from the *same* accepted readings, so a
rejected reading is invisible to both. But the `rejects` counter is exposed: if the ring C + drone run shows a high
`rejects` rate *and* the time model still reports the index at 83 %, the loss is real (the writer truly moved less);
if `rejects` is high and the time model's banked stalls are small, the index is under-counting. Check 1 below reads
`rejects` directly.

---

## 4. The cheapest read-only check for each idea (plain command lists)

All of these run on the maintainers' goggles under their usual rules (read-only, no writes outside the volatile, no
`/system`/OTP/bootloader/`/vendor/modem_firmware`, no power cycle in a script). Each is designed to *kill* one idea.

**Check 1 — kills or confirms idea 1b / idea 4 (the rate hop and the tracker under-count). Cheapest, run first.**
Bring up ring C with the drone on, exactly the run that produced the table, and read the tracker's counters at the end
of the live stream (they are already in the hook's end-of-stream stats / `AP_PH_FLAG_TM` output):
```
# live run on ring C, drone on, then dump the tracker counters the hook already keeps:
#   rejects      (apk_trk_t.rejects)  — readings refused as "ahead of the clock"
#   lap_est      (apk_trk_t.lap_est)  — laps the tracker added from the clock
#   CUR_NF       (REG32(L1C_RF_CUR_NF)) sampled once a second across the run
```
- If `rejects` is in the thousands and `CUR_NF` keeps changing during the run -> **idea 1b confirmed** (the rate is
  hopping under the scan slot); the "loss" is largely the rate/count mismatch, not dead air.
- If `rejects` is low (< ~200, the "good" band of #36) and the index is still 83 % -> the tracker is not under-counting;
  the air is genuinely not arriving (ideas 1/2). This single check separates the two families.

**Check 2 — kills or confirms idea 2 (bus/memory contention). Needs the SHARERAM map.**
With the drone on and ring C live, read the dump engine's write pointer `dump_base + 0x5c` at a fixed high rate for a
few seconds and timestamp each reading (the hook's `ph_ring_measure` already does exactly this spin-and-time). Then
repeat with the drone off.
```
# read-only: sample REG32(dump_base + 0x5c) in a tight loop, record (timestamp, pointer) for 5 s,
# once with the drone on, once with it off. Diff the two inter-arrival histograms.
```
- If the drone-on histogram shows the pointer *pausing in discrete 1-7 ms bursts* -> discrete stalls (idea 1), not a
  smooth bandwidth tax.
- If the drone-on histogram shows the pointer slowing *smoothly* (shorter bursts, higher frequency) -> bus contention
  (idea 2). Pair with a read of which SHARERAM region the stock receive chain writes when a signal is present (the
  region map is the missing piece; if it overlaps ring C's region, idea 2 is confirmed).

**Check 3 — the decisive one the issue already queued: `AP_PH_FLAG_TM` with the drone on.**
Run ring C live with `AP_PH_FLAG_TM` on and the drone on. The time model banks every decided stall (>= 1920 steps =
0.125 ms) with its length and its ring position (`tm_qi`), and reports `tm_n` (stall count) and `tm_sum` (stall steps).
```
# live run, ring C, drone on, AP_PH_FLAG_TM set; report tm_n, tm_sum, and the tm_qi ring positions.
```
- If `tm_sum` accounts for ~15 % of wall and the stalls cluster at particular ring positions -> the stall is tied to
  *where* in the ring it happens (points at the memory region / a specific ring offset, idea 2 or a ring-geometry
  effect).
- If the stalls are spread evenly and `tm_sum` is ~15 % -> a uniform writer slowdown (idea 2) or a rate/count issue
  (idea 1b, cross-checked against check 1's `rejects`).
- If `tm_sum` is small but the index is still 83 % -> the loss is in the tracker, not the writer (idea 4).

**Check 4 — isolates the ring-dependence directly (the cleanest A/B).**
Run the *same* bring-up, *same* drone, *same* stand twice back to back: once on ring C, once on the old ring, both
with `AP_PH_FLAG_TM` on.
```
# A/B: identical live run, ring C vs old ring, both with AP_PH_FLAG_TM, drone on. Compare tm_sum/tm_n.
```
- If the old ring's `tm_sum` is ~2 % (the healthy floor) and ring C's is ~17 %, the stall is genuinely ring-C-specific
  and the time model has localised it. If *both* stall equally with `AP_PH_FLAG_TM` on, the earlier "old ring = 98 %"
  was a bring-up-state artifact (#36's lottery), not a ring effect — which would collapse the ring-dependence
  entirely and leave ideas 1/2 as the whole story.

---

## 5. A volatile fix to test, with its written restore

The root cause is not settled until check 1 / check 3 run, so this is offered as the fix for the **leading**
hypothesis (idea 1 / 1b — the stock firmware's scan-slot activity perturbs the dump engine), not as a proven cure.

**Candidate fix — hold the dump engine's rate stable for the whole live run.** #36 showed the dump rate latches to the
stock scan-slot channel word and that the state moves with channel scans during a run. The volatile change is to keep
the receive chain on one channel for the duration of the live stream, so the scan slot is not hopping the rate under
the hook:

- Use the #36 slot-lock mechanism (every scan slot on the flight channel, transitions from Linux blocked) for the
  length of the live run, **or** the #36 re-tune repair (band-width 4 + a tune to the stock slot's channel) as the
  pre-run step, then fly the live stream without further channel changes.

**Why it is volatile and safe.** It changes only runtime receive-chain state (which channel the scan slots sit on);
it writes nothing to `/system`, OTP, the bootloader or `/vendor/modem_firmware`, and no power cycle is involved. The
stock bring-up state is restored by the normal teardown.

**Written restore.** Release the slot lock / re-tune back to the stock scan configuration exactly as the v0.2 start
script's teardown does (the same sequence the bring-up lottery already restores from). Concretely: re-issue the stock
scan-slot configuration and the flight-channel tune that the pre-run step replaced; the hook's existing stop path
(`ph_dma_stop`) already returns the dump engine to the stock state.

**Expected result if the hypothesis is right.** `index/wall` on ring C with the drone on rises from ~83 % toward the
~98 % healthy floor, and `rejects` (check 1) stays in the "good" band. **If it does not cure the stall,** the rate hop
is ruled out and the next candidate is the re-arm-on-stall path below.

**Fallback candidate (if the slot lock does not cure it).** The hook already detects a write pointer that has not moved
for `APK_STALL_TICKS` (`apk_run` ends the stream with `AP_PH_END_STALL`). The volatile change is to *re-arm the dump
engine* (`ph_dma_arm` back to the ring C configuration) and reset the tracker on that stall, and continue the stream,
instead of ending it — recovering a DMA the stock firmware has paused. Written restore: the normal stream-end re-arm to
the original ring C configuration. This is the weaker candidate (it assumes discrete pauses, and re-arming 30-35 times
a second adds overhead), which is why it is the fallback, not the first choice.

---

## 6. What I could not check (no hardware, and the source does not say)

- **The root cause is not proven.** The ring-dependence (why ring C and not the old ring) is the one thing the public
  source does not settle; it needs check 1 / check 3 / check 4 on the goggles. This report narrows it (the stall is
  writer-side, signal-dependent) but does not close it.
- **The SHARERAM region map** — which region the stock receive chain writes when a signal is present, and whether it
  overlaps ring C's region — is not in the source. It is the missing piece for idea 2 (check 2).
- **The identity of the foreign writer** over `[107200, 168704)` is assumed to be stock-firmware DMA; the source does
  not name it. If it is the stock receive chain, idea 1 and idea 2 merge.
- **Whether the old ring's 98 % and ring C's 83 % are coin-toss-comparable.** #36 shows the bring-up state is a
  lottery; the two rings' numbers may not be from equal states. Check 4 (the A/B with `AP_PH_FLAG_TM`) is what makes
  them comparable.
- **The M7 cycles-per-record fall (547k -> 425k)** is reported by the issue but not explained here; it is consistent
  with the stalls getting longer and rarer as the receive chain settles, but the source does not say what the counter
  measures precisely (it is read from the bench / time-model output, which I did not run).

## Reproduction

This report is analysis only — there is no code to run. The numbers it quotes are the issue's table and the constants
in the public source (`release/v0.3/source/hook_r13/`): the ring geometries (old ring 245760 steps = 0x1E0000 B =
16 ms; ring C 159744 steps = 0x138000 B = 10.4 ms; foreign window `[107200, 168704)` steps = `[0xD1E00, 0x149000)` B),
the time-model threshold `APK_TM_MIN` = 1920 steps, and the tracker's write-pointer register `dump_base + 0x5c`. The
four checks in §4 are plain read-only command lists for the maintainers' goggles.
`python -X utf8 -I security/scan_contribution.py --all` reports 0 BLOCK for this report.