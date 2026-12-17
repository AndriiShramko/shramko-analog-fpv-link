# Glass-to-glass latency: method and analysis tool

**What this is.** A method to measure glass-to-glass latency — from a light change in front of
the drone camera to the same change in the goggles' eyepiece — with one high-speed camera that
sees both, plus the analysis tool that reads such a clip. Issue [#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37),
task branch `task/latency-g2g`.

**What this is not.** No number for the real system is published here. Everything below has been
verified only on **synthetic clips with known delays** (see [Verification](#8-verification-synthetic-only)).
The real stand has not been filmed for this task; when it is, the clip is posted in the issue and
run through the same tool. v0.3.1-alpha glass-to-glass latency is **not measured** by this
document — the method exists so that it can be, honestly.

The market context (what commercial goggles publish, and why our 20 ms target is or is not
competitive) is already researched in PR [#42](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/42)
(`docs/reports/25-analog-receivers-latency-jonkers71.md`, issue #25). This document does not
repeat that survey; it only defines how *our own* number is produced.

---

## 1. Definition

Glass-to-glass here is the interval between

1. a light change happening **in front of the drone camera** (the stimulus), and
2. the same light change **leaving the goggles' eyepiece**,

both seen by one camera in the same frame. It includes every stage of the chain: the drone
camera's own sampling and pipeline, the air link, our receiver, the writer, the panel scan and
the eyepiece. It is the number the 20 ms goal is written against.

It is **not** the loop-test number (`rig_analyze.py loop`, which reads the decoder's own
timestamps), and it is **not** a model. The model in [`latency_model.py`](tools/latency_model.py)
and the display floors in [DISPLAY-ROUTE.md](DISPLAY-ROUTE.md) are context, not measurements.

## 2. The stand

- **Stimulus:** a laptop screen showing a fixed test chart with a bright square that flashes
  (or an LED in the drone camera's view). The square must fill a clearly bounded region so the
  analysis region is unambiguous.
- **Drone camera:** on a stand, looking at the screen from 30–50 cm, exactly as it would look
  at a real scene. Its picture appears in the goggles.
- **Recording camera:** one 120 or 240 fps camera whose field of view contains **both** the
  stimulus square in front of the drone camera **and** the goggles' eyepiece, in a single
  frame. 240 fps gives 4.17 ms per frame, which is the measurement resolution.
- **Which eyepiece:** our picture shows in the **right** eyepiece as worn. Record which
  eyepiece was filmed; a clip of the wrong eyepiece measures nothing.
- **Exposure:** short enough that a flash is not smeared over many frames, long enough for a
  clean signal. The tool integrates over each frame, so a 360°-shutter clip (motion blur across
  one frame) is handled; a very long exposure would bias every onset late and must be recorded.
- **Panel rate:** the goggles' panel switches between **59.912 and 100.079 Hz**. Record the
  active rate with every number and pass it to the tool (`--panel-hz`); it is printed next to
  the result. A number without a panel rate is not reportable.

### Fixed regions, and why

The [rolling wave on pans](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/31)
means a flash reaches different heights of the screen at different times, so a region that moves
between events would measure a different part of the image each time. Therefore:

- the stimulus and eyepiece regions are **fixed for the whole clip** and their coordinates are
  reported with every result (`x,y,w,h` plus a label);
- **both regions sit on the same image rows.** The recording camera's rolling shutter skews
  rows by up to one frame period; two regions on different rows would be offset by that much
  for no physical reason.

Region identity is part of the result, not a footnote: a reviewer must be able to see *which*
part of the image produced the number.

## 3. Stimulus schedule

Flash at **dithered** times (e.g. every 150–400 ms, drawn at random), never on a fixed period.
This is not cosmetic: the refusal test shifts the stimulus schedule in time to build its null
(§5), and a strictly periodic schedule would realign with the shift and defeat the test. At
least **8** events are required for the null; 30 or more give a stable median and a tight
confidence interval.

Both polarities (flash on→off and off→on) are used; the tool pairs events **by polarity**, so a
response of the wrong sign is not counted as a response.

## 4. Reading the clip — the tool

[`tools/g2g_video.py`](tools/g2g_video.py):

```bash
python -X utf8 -I docs/latency/tools/g2g_video.py video clip.mp4 \
    --stim 16,16,32,32 --eye 112,16,32,32 \
    --stim-name "screen flash square" --eye-name "right eyepiece as worn" \
    --panel-hz 100.079 --json result.json
```

Pipeline:

1. **Per-frame mean brightness** of each fixed ROI (ffmpeg crop → grey → mean).
2. **Transitions** in each series: a 50 % crossing of the 5–95 percentile levels, linearly
   interpolated **between** frames (sub-frame onset), with polarity. A centred 3-tap boxcar
   (zero phase) suppresses sensor and quantisation noise without moving the 50 % point; a
   minimum gap of 2 frames stops chatter across the threshold during one transition.
3. **Pairing:** the first eyepiece transition of the *same polarity* within
   `[t + floor, t + floor + search]` of each stimulus transition. The physical floor defaults
   to **4.5 ms** — a response faster than the camera and the link can produce is an artefact,
   not a measurement. The search window defaults to **250 ms** and is deliberately wide: see
   §5.
4. **Statistics** over the paired events: n, min, mean, median, p95, max, sd, and a bootstrap
   95 % CI for the median (2000 resamples).

## 5. The refusal: how a number is earned

A number is printed only if the eyepiece changes are **caused by** the stimulus. Three
independent gates must pass; any failure prints `NO RESPONSE` or `NO STIMULUS` and **no
latency line at all**.

**(a) Visibility — was the stimulus seen?**
The 5–95 percentile span of each ROI must be at least **30 grey codes**, with at least 8
transitions. This encodes the lesson from Window 7: the flash was whole-screen but the probe
compared the left half of the picture with the right, and the flash moved that difference by
only about 22 codes — below the probe's own 30-code minimum — so half the flashes were
invisible to it. A stimulus below the visibility minimum is *not seen*, and the tool refuses
rather than reporting noise. The eyepiece region has the same check; a flat eyepiece prints
`NO RESPONSE`.

**(b) Concentration — is the response a cluster, not a coincidence?**
The largest share of paired delays falling inside any 10 ms window must (i) be at least 50 %
of the pairs and (ii) **beat the same statistic for every one of 40 shifted schedules**. A
shifted schedule moves the stimulus transition times by U(0.3, 3 s), alternating sign, circular
over the run: the dithered schedule does not realign, so any causal link breaks while the event
counts stay the same. The null takes the *same* maximum over windows, so the look-elsewhere
effect is paid for. This test asks only "is it concentrated?", never "is it fast?", so a true
40–50 ms response passes.

**(c) Null median rank — is the cluster where a response would be?**
The real median must rank below the 40 shifted schedules' medians with
`p = (1 + # of null medians ≤ real median) / 41 ≤ 0.10`. The threshold is 0.10 rather than the
conventional 0.05 because it was **measured**, not assumed: across 12 null seeds a true 45–50 ms
response put 0–1 of the 40 null medians below its own (p 0.024–0.049), while the non-causal
eyepiece control put 9–16 below (p 0.24–0.39). 0.10 sits in the middle of that gap, four times
the margin away from the noise side. This is a *secondary* gate: the overall false-positive bound
is set by test (b), at most 1/41 ≈ 0.024, so loosening this one does not loosen the refusal.
**That bound is theoretical, not measured:** it holds only if the real schedule and the 40
shifted schedules are exchangeable under the null — the U(0.3, 3 s) shift fully decorrelates any
within-window relation, and the dithered schedule breaks periodic re-alignment. It is a
per-clip upper bound under that argument, not an empirically established false-positive rate.

> **The gate is "fast AND causal" — a slow true response is refused (important limitation).**
> Test (c) ranks the real median against shifted schedules whose medians sit near the middle of
> the 250 ms window (≈ 125 ms), so a genuine response must also be *faster* than that null.
> Measured on synthetic clips: 45–50 ms pass (p 0.024–0.049), **60 ms is refused** (p 0.122),
> and 100–200 ms refuse (p 0.24–0.61). So a genuinely slow link — anything slower than
> ≈ 55–60 ms — is reported `NO RESPONSE`. That is a deliberate false negative in the safe
> direction ("a wrong number costs more than no number"), but it must not be misread as "the
> eyepiece did not respond": the gate answers "clustered **and** faster than ≈ 125 ms", not
> merely "causal". The intended measurement target is 20–50 ms (owner goal ≤ 20 ms; first
> flyable release a clean 30–50 ms); inside that range the gate is comfortably sensitive. The
> fuller statistical limitations (exchangeability assumptions behind the 1/41 bound, threshold
> provenance, effective null sample, pooled rise/fall latencies) are recorded in
> [STATISTICAL-LIMITATIONS.md](STATISTICAL-LIMITATIONS.md).

> **Why the window is 250 ms wide (the known caveat).** The main-branch `rig_analyze.py` gate
> can reject a true slow response from about 37 ms: it required the real median to be below
> *every* shifted schedule's median, and the smallest of 40 null medians sits far below the
> null mean, so a genuinely slow response is not far enough below it. With a 120 ms pairing
> window the null median sits near 64 ms and a true 45 ms response fails at p ≈ 0.07 —
> reproduced and recorded during this work. Widening the window to 250 ms moves the null median
> to about 127 ms, so a 45–50 ms response clears the rank test with a wide margin, and it makes
> test (b) *stronger* because the null delays spread over the whole window. The window is never
> allowed to be the thing that decides the answer; the evidence does.

## 6. Measurement uncertainty

- **Resolution = one camera frame: 4.17 ms at 240 fps, 8.33 ms at 120 fps.** This is the honest
  bound on any single event. Sub-frame interpolation of the 50 % crossing is what makes the
  *median over many events* land between frames (the synthetic fixtures recover a known delay to
  0.00–0.18 ms), but that is a statistical refinement of the median, **not** a claim that one
  event is known to 0.1 ms.
- Report the **median with its bootstrap CI**, the sample size **n**, and the frame period
  together. A median without n and without the frame period is not a result.
- Not included in this number, and to be stated separately when reporting: the panel scan wait
  (0–10 ms, folded into the eyepiece onset), the recording camera's own exposure integration,
  and any rolling-shutter skew (removed by keeping both ROIs on the same rows).
- The **panel rate** travels with every number (§2).

## 7. Controls

| Control | Fixture | Expected |
|---|---|---|
| Known delay, fast | `known_08ms`, `known_20ms`, `known_33ms` | recovered within one frame |
| Known delay, **slow** | `known_45ms`, `known_50ms` | recovered within one frame (the caveat of §5) |
| Jitter | `jitter_25ms` (25 ± 4 ms) | median within one frame of the true mean |
| Noise | `noise_30ms` (σ = 25 codes) | recovered within one frame |
| **Negative control** | `noise_eye` — eyepiece transitions exist, none caused by the stimulus | `NO RESPONSE`, no number |
| Negative control | `noresponse` — eyepiece never changes | `NO RESPONSE`, no number |
| Refusal control | `weak_stim` — stimulus amplitude 22 codes, below the 30-code minimum | `NO STIMULUS`, no number |

The fixtures are **generated, not committed**: the repository's `.gitignore` excludes `*.mp4`
(and one noise clip is 21 MB of incompressible lossless noise). `make_g2g_videos.py` rebuilds
all ten deterministically from fixed seeds, so the clips can be regenerated and compared
byte for byte on any machine with the same generator and library versions.

## 8. Verification (synthetic only)

```bash
# 1. generate the fixtures (about 5 s) into any directory
python -X utf8 -I docs/latency/tools/make_g2g_videos.py /tmp/g2g_fix

# 2. run the full test suite against them (about 6 s)
python -X utf8 -I docs/latency/tools/test_g2g_video.py /tmp/g2g_fix

# 3. one clip by hand, as a reviewer would
python -X utf8 -I docs/latency/tools/g2g_video.py video /tmp/g2g_fix/known_45ms.mp4 \
    --stim 16,16,32,32 --eye 112,16,32,32

# 4. the contribution scanner (must report 0 BLOCK)
python -X utf8 -I security/scan_contribution.py --all
```

Without an argument, `test_g2g_video.py` generates the fixtures itself into a temporary
directory and removes that directory when the run ends, on success and on failure alike; a
directory passed as an argument is the caller's and is never removed. Set
`G2G_KEEP_FIXTURES=1` to keep a generated directory for diagnosis (the path is printed).
Both suites end with `PASS (0 failed)`; the recovered delays and the holdout results
are summarised in `STATISTICAL-LIMITATIONS.md`.

**Read the outcome as:** *the tool recovers known synthetic delays and refuses non-causal
clips.* It says nothing about the real goggles until a real clip is analysed; the actual
v0.3.1-alpha glass-to-glass latency remains **unmeasured**.

## 9. When the real clip arrives

1. Film the stand of §2 at 240 fps; note the eyepiece, the exposure and the panel rate.
2. Pick the two fixed regions, on the same rows; label them.
3. Run §4 with `--panel-hz <measured rate>`; check that the visibility lines show a healthy
   span (≥ 30 codes) in both regions before reading any number.
4. If the gate refuses, **the answer is `NO RESPONSE`** — fix the stand (framing, contrast,
   exposure) rather than loosening the gate. A wrong number costs more than no number.
5. Report median, bootstrap CI, n, frame period, panel rate, region coordinates and labels,
   and the camera model and frame rate. State first pixel / half frame / full frame if the
   onset definition is ever changed.

Safety first: anything that touches real goggles follows
[the contributor guide, part 5](../contribute/README.md#5-safety-rules-for-anything-that-touches-real-goggles)
and [SECURITY.md](../../SECURITY.md). This method itself touches no device.
