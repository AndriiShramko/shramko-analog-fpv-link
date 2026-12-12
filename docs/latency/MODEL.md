# The glass-to-glass latency model (issue #21)

`docs/latency/tools/g2g_model.py` is the one public, tested glass-to-glass (G2G) model the latency work was
missing. It is a Monte-Carlo, per screen row, of the whole chain — a scene change is captured by an analog camera,
goes out over RF, is received by the goggles' radio, decoded on the A55, published to the display plane and scanned
out to the OLED. Every stage is one row of a table with its value and where the number comes from. It reproduces
DISPLAY-ROUTE.md sections 1 and 3; where a number does not land within 0.3 ms, the difference is spelled out below.

Run it:

```
python -X utf8 -I docs/latency/tools/g2g_model.py            # the tables below, regenerated
python -X utf8 -I -m pytest -q tests/test_g2g_model.py       # the model's own checks
```

## The stage table

The two stages that dominate and are genuinely periodic — the camera's once-per-field sampling wait and the panel's
free-running scan-out wait — are modelled exactly, per row. The rest are drawn from the distributions the documents
give. "Source" says where each number comes from.

| # | Stage | Mean (PAL) | Source |
|---|---|---|---|
| 1 | Camera field sampling | 10.0 | physics — a point is read once per field, wait is uniform over the field, mean field/2 (NTSC 8.3) |
| 2 | Camera pipeline and exposure | 1.4 | estimate — the camera is not measured; see the calibration note below |
| 3 | CVBS line, VTX, RF, DDC | 0.1 | estimate |
| 4 | Wait for the 1 ms record to close | 0.5 | estimate — uniform over the 1 ms record |
| 5 | Radio-core kernel and USB write | 0.9 | measured cycles, assumed lag |
| 6 | Record holes | 0 at full coverage | input — `coverage` 0..1 |
| 7 | Listening share | 0 at full listening | input — `listening` 0..1 |
| 8 | USB and reap | 0.2 | estimate |
| 9 | Decode on the A55 (replay age) | 0.80 | measured — p50 0.75, p99 1.04 |
| 10 | Row publish to the plane | 0.055 | measured — p50 0.035 |
| 11 | Scan-out wait (front buffer, free-running 100 Hz) | 5.0 | measured pop period 9.99 ms — uniform over the panel period, mean panel/2 |
| 12 | Display chain after the plane, panel | 0.1 | assumption — a frame store would add ~10; unknown |

Stages 6 and 7 enter as the share of rows that miss, `miss = 1 − coverage·listening`; each missed row is one field
old, so the model adds the mean staleness `miss × field` (see the constant-shift note below). With full listening
and no holes that term is zero.

The camera part (stages 1–4) is the **floor** — the latency with an ideal receiver: **12.0 ms PAL, 10.3 ms NTSC**.
The receiver-plus-display part (stages 5, 8–12) is **7.1 ms**, "line out of the decoder to light". Together they are
the 19.1 ms mean of section 1.

## What reproduces, and what does not

Every number below is the model's own output (`--n 200000`); the document numbers are from DISPLAY-ROUTE.md.

| Quantity | Document | Model | Δ |
|---|---|---|---|
| §1 PAL mean / p95, full listening, no holes | 19.1 / 29.6 | 19.04 / 29.57 | 0.06 / 0.03 |
| §3 PAL mean / p95, coverage+listening near 100 % | 19.9 / 30.4 | 19.84 / 30.36 | 0.06 / 0.04 |
| §3 NTSC mean / p95, near 100 % | 18.2 / 27.5 | 18.06 / 27.36 | 0.14 / 0.14 |
| §3 PAL floor (ideal receiver) | ~12 | 12.0 | — |
| §3 NTSC floor (ideal receiver) | ~10.3 | 10.3 | — |
| §1 receiver-plus-display part, mean | 7.1 | 7.05 | 0.05 |
| §3 share of events ≤ 10 ms, "7 % now" | 7 % | 6.7 % (PAL near 100 %) | 0.3 |

All of the above land within 0.14 ms — inside the 0.3 ms bar. Two numbers do not, and both are explained:

**The camera pipeline is 1.4, not "about 2".** The stage table in DISPLAY-ROUTE.md section 1 says "camera pipeline
and exposure: about 2". Summed at its midpoints the whole table gives ~19.6 ms, half a millisecond above the 19.1
the same section states. The document's own three anchors — the 12.0 ms PAL floor, the 7.1 ms receiver-plus-display
part, and the 19.1 ms total — are only mutually consistent with a camera pipeline of ~1.4 ms (12.0 = 10.0 + 1.4 +
0.1 + 0.5, and 12.0 + 7.1 = 19.1). So the model uses 1.4 and flags the "about 2" as the upper end of
pipeline+exposure rather than the value the rest of the document is built on. This is a small internal inconsistency
in the document, not a modelling choice we invented.

**The 59.912 Hz camera-locked mode is not reproduced.** Section 3's best case — NTSC with the panel locked to the
camera at 59.912 Hz, 13.6 / 21.1 — needs the panel scan phase-locked to the camera so the beam races the data with
almost no scan-out wait. This model treats every panel mode as free-running, so its 59.912 mode is a panel scanning
at the field rate without that lock, and it lands at 21.4 / 32.8 — worse than the 100 Hz mode, because a longer
panel period means a longer average scan-out wait. The phase-locked treatment exists in `floor_model.py`
(its `genlock` / `genlock100` modes); folding it in is the obvious next step, and the document itself warns this
case "rests on unchecked assumptions (row-arrival jitter, a mode slightly faster than the camera)", so it is the
weakest number in the document and the least worth chasing before the drone measurement.

**A note on the constant shift.** The document's p95-minus-mean is the same in section 1 (29.6 − 19.1 = 10.5) and
section 3 (30.4 − 19.9 = 10.5): the near-100 % coverage/listening case shifts the whole distribution right by
~0.8 ms without widening it. The model therefore adds the mean staleness `miss × field` to the distribution rather
than drawing a per-event field-long tail. A per-event tail (a missed row is exactly one field old, drawn per event)
would give the same mean but push p95 about 1 ms higher (31.5 against the document's 30.4); the document's constant
p95−mean says it is reporting the whole-picture average, where the per-row staleness variance is averaged out. Both
readings are in the model's reach; the constant shift is the one that matches the document.

## Sensitivity (the tornado)

Each unchecked assumption moved over its plausible range, everything else at the calibrated values (PAL, full
listening / no holes, baseline mean 19.04 / p95 29.56):

| Assumption | Range | Mean low..high | p95 low..high |
|---|---|---|---|
| Frame store after the display plane | 0..10 ms | 19.04 .. 29.04 | 29.56 .. 39.56 |
| Camera pipeline | 0..5 ms | 17.65 .. 22.65 | 28.19 .. 33.20 |
| Record holes (coverage) | 0..13 % | 19.04 .. 21.64 | 29.56 .. 32.16 |
| Row-arrival jitter | 0..2 ms | 19.04 .. 20.07 | 29.56 .. 30.63 |
| USB and reap | 0..1 ms | 18.84 .. 19.85 | 29.35 .. 30.41 |

The unknown frame store after the display plane is by far the biggest lever: if the compositor keeps a frame there,
the mean goes from 19.0 to 29.0 and the 20 ms target is gone. The camera pipeline is second. Both are exactly the
things the loop test can settle, and neither is visible in the current documents.

## The measurement plan

The loop test (`rig_analyze.py loop`) measures real G2G events. How many of them are needed for the upper 95 %
bound of the mean to sit below 20 ms, if the true mean is 18, 19 or 19.5 ms? The bound of the mean of N events is
`true_mean + 1.645·sd/√N`; with the model's own spread (sd 6.46 ms at near-100 % coverage/listening):

| True mean | Loop events N needed |
|---|---|
| 18.0 ms | 29 |
| 19.0 ms | 114 |
| 19.5 ms | 453 |

The loop distribution is right-skewed, so for the smallest N this is a little optimistic — treat the numbers as a
floor. The maintainer's "at least 300 dithered loop events" (ECOSYSTEM-VERDICT.md) corresponds to a true mean of
about 19.3 ms: it is the event count that keeps the upper bound under 20 ms even when the true mean is close to the
bar. If the true mean is 19.5 or higher, 300 is not enough and the count has to grow.

**Which loop-log observation would refute which assumption.** The loop logs (`sdr_plane_out --flip` / `--probe`)
carry the row-arrival timing, so they can settle the assumptions the tornado flags:

- *Frame store after the plane.* If the compositor keeps a frame, the measured G2G would sit a near-constant ~10 ms
  above the model's free-running prediction, with the same spread. The loop test's absolute offset against this
  model separates the two: a ~10 ms constant lift means a frame store is present.
- *Row-arrival jitter.* The model assumes the rows arrive smoothly within a field. If the probe log shows the rows
  arriving in bursts (the ring's holes and the radio's bring-up lottery), the jitter assumption is wrong and the
  p95 is understated; the burst pattern would show up directly in the probe timestamps.
- *Camera pipeline (1.4 vs 2).* This one the loop test can not settle on its own — it needs the stimulus-light rig
  (`rig_analyze.py wav`/`video`) against a known camera, because the camera pipeline is upstream of everything the
  loop logs see.
- *Coverage / listening.* The probe log counts the rows that actually arrive; its coverage against the expected
  rate is the real coverage, and it would confirm or replace the 87–90 % estimate.

## What is proven and what is a guess

**Proven by the model (it reproduces them):** the section 1 and section 3 mean/p95 numbers for the free-running
100 Hz panel, the PAL and NTSC floors, the receiver-plus-display part, and the ≤10 ms share — all within 0.14 ms.

**A guess / needs the rig or the drone:** the camera pipeline (1.4 is calibrated to the document's anchors, not
measured); the decode replay-age and row-publish distributions (the document gives p50/p99, the model fits a smooth
right-skewed draw through them); the constant-shift reading of the near-100 % case; and the 59.912 Hz locked mode,
which this model does not phase-lock and therefore does not reproduce.