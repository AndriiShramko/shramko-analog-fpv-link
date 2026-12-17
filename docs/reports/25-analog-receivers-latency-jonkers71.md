# Market scan: analog receivers in modern FPV goggles and their measured latency

**Author:** [@jonkers71](https://github.com/jonkers71) · **Prepared for:** [issue #25](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/25)
**Date of scan:** 2026-12-11 · **Hardware used:** none · **New measurements made:** none

This report collects published latency figures for watching analog 5.8 GHz FPV video in commercial goggles. It covers
digital goggles with a built-in analog receiver or module bay, analog add-ons for DJI goggles, and classic analog
goggles as a reference. Priority is given to tests that state a method and publish their raw comparisons. Where a
number exists only as a manufacturer claim or an estimate, it is kept out of the measurement table and listed
separately.

## How to read the numbers

Three different quantities are commonly published, and they are not interchangeable:

- **Camera-to-eye (glass-to-glass):** a change in the real world is timed until it appears in the goggles. This is the
  figure the project's 20 ms target refers to.
- **Receiver-only:** RF input to video output of a receiver module. It excludes camera, VTX, goggles processing and
  display. No measurement of this kind with a published method was found for the products below.
- **Display-only:** input signal to photons from the panel. It excludes the receiver and the camera. No such
  measurement with a published method was found either.

Two public test methods dominate:

1. **LED + high-speed camera.** An LED is switched on in front of the FPV camera; a 240 fps camera films the LED and
   the goggles display together; the frames between the two events are counted. This is the method used by Oscar
   Liang. At 240 fps one frame is about 4.17 ms, so the result is quantised in ~4 ms steps.
2. **Slow-motion comparison with first-pixel / half-frame / full-frame points.** Nils Vo's chart explainer states only
   that his own tests use 480 fps slow-motion with at least 20 samples (40-60 for close contenders) and that community
   rows use mostly 240 fps. A secondary summary of his video describes a home method (a cursor on a monitor against
   the same cursor in the goggles), but the chart's own test chain, the camera used and whether camera latency is
   included are **not stated** in the evidence reviewed.

The second method's three points are used as the **min / mean / max** columns below. They are *not* statistical
minimum and maximum: for those rows, **min = first-pixel latency**, **mean = half-frame latency** (the author's
average to a fixed point), and **max = full-frame latency**, as defined in the chart's published explainer
([Nils Vo](https://www.patreon.com/posts/final-goggle-154593730)). This distinction matters: in this chart, first pixel to half frame is about 8 ms and first pixel to full frame
about 16 ms for most rows (one 60 Hz frame is 16.7 ms), so the three numbers describe the display scan, not three
runs.

## Measurement table

**What was measured.** Rows 4 and 19 (Oscar Liang) are end-to-end: an LED in front of the FPV camera, timed until it
appears in the goggles, so camera, transmitter, receiver and display are all included. For the Nils Vo rows the
chart states neither the camera nor whether camera latency is included, and the same author describes camera latency
as a separate extra (a slow camera can add 40 ms). They are therefore reported as **goggle latency with an unnamed
camera**, not as confirmed lens-to-eye (glass-to-glass) figures, and not as receiver-only or display-only figures.
The chart colours the middle number by smoothness: rows 6, 7 and 20 are marked "slightly choppy" (orange), rows 8, 9
and 10 "very choppy" (red), all others "smooth" (blue).

Rows marked *(community)* were submitted to Nils Vo by other testers using 240 fps cameras; he included them only
where two independent results agreed or he could verify the footage. All other Nils Vo rows are his own 480 fps
tests. Dates are publication dates, not test dates.

| # | Goggles + analog receiver / add-on | What was measured | Min (ms) | Mean (ms) | Max (ms) | Method | PAL / NTSC | Source | Date |
|---:|---|---|---:|---:|---:|---|---|---|---|
| 1 | HDZero Goggle 2 + internal analog module | Goggle latency, first pixel / half frame / full frame (see "What was measured") | 3 | 11 | 19 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 2 | HDZero Goggle 2 + SpeedyBee analog module in module bay | Goggle latency (see "What was measured") | 3 | 11 | 19 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 3 | HDZero BoxPro+ + built-in analog receiver *(community)* | Goggle latency (see "What was measured") | 4 | 12 | 20 | 240 fps slow-motion (usually), community test | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 4 | Air65 whoop (camera + VTX) + Skyzone SKY04X Pro + RapidFire module | End-to-end, LED in front of the FPV camera until the LED appears in the goggles | Not stated | ≈20 | Not stated | LED + 240 fps camera, frame counting | Not stated | [Oscar Liang](https://oscarliang.com/fpv-system-latency/) | 2026-10-17 |
| 5 | Skyzone SKY04X V2 (non-Pro) + RapidFire module | Goggle latency (see "What was measured") | 2 | 9 | 17 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 6 | Skyzone SKY04X Pro + internal diversity receiver | Goggle latency (see "What was measured") | 8 | 16 | 24 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 7 | Skyzone SKY04X Pro + internal receiver, mix mode 1 | Goggle latency (see "What was measured") | 12 | 19 | 26 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 8 | Skyzone SKY04O Pro + internal diversity receiver | Goggle latency (see "What was measured") | 14 | 26 | 38 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 9 | Skyzone SKY04O Pro + TBS Fusion module | Goggle latency (see "What was measured") | 22 | 29 | 36 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 10 | Skyzone Cobra X + built-in receiver *(community)* | Goggle latency (see "What was measured") | 22 | 29 | 36 | 240 fps slow-motion (usually), community test | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 11 | Fat Shark HDO2 + RapidFire module | Goggle latency (see "What was measured") | 1 | 8 | 16 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 12 | Fat Shark HDO2 + TBS Fusion module | Goggle latency (see "What was measured") | 2 | 9 | 17 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 13 | Fat Shark "HDO1" (chart label; read as the original HDO) + RapidFire module | Goggle latency (see "What was measured") | 2 | 10 | 18 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 14 | Fat Shark Attitude V6 + TBS Fusion module | Goggle latency (see "What was measured") | 8 | 15 | 22 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 15 | Fat Shark HDO+ + TBS Fusion module | Goggle latency (see "What was measured") | 16 | 23 | 30 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 16 | Fat Shark HD3 (receiver configuration not stated in chart) | Goggle latency (see "What was measured") | 8 | 15 | 22 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 17 | Orqa "v2" (chart label; read as FPV.One Pilot V2, unconfirmed) + RapidFire module | Goggle latency (see "What was measured") | 2 | 9 | 17 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 18 | Orqa "v2" (chart label; read as FPV.One Pilot V2, unconfirmed) + TBS Fusion module | Goggle latency (see "What was measured") | 2 | 10 | 18 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 19 | DJI Goggles 3 + Visor Analog plugin (beta), on the reviewer's 1S 3-inch analog build | End-to-end, LED in front of the FPV camera until the LED appears in the goggles | Not stated | ≈20 | Not stated | LED + 240 fps camera, frame counting | Not stated | [Oscar Liang (Visor)](https://oscarliang.com/dji-goggles-3-visor-analog-review/) | 2026-12-04 |
| 20 | DJI FPV Goggles V2 ("DJI v2" in chart) + analog mod + RapidFire module | Goggle latency (see "What was measured") | 22 | 29 | 36 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 21 | Eachine EV800D + built-in receiver *(community)* | Goggle latency (see "What was measured") | 10 | 16 | 22 | 240 fps slow-motion (usually), community test | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 22 | BetaFPV VR04 + built-in receiver | Goggle latency (see "What was measured") | 4 | 12 | 20 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |
| 23 | BetaFPV VR02 / VR03 + built-in receiver | Goggle latency (see "What was measured") | 4 | 12 | 20 | 480 fps slow-motion, ≥20 samples (test chain details not published in the chart) | Not stated | [Nils Vo](https://www.patreon.com/posts/final-goggle-154593730) | 2026-04-02 |

**Rows 1–3, 5–18 and 20–23 (21 of the 23 rows)** come from one test campaign by one author. They are separate
goggle/receiver combinations measured with one method and one (unnamed) camera set-up, not independent replications. **Rows 4 and 19** are independent of that source but use
a different metric, so they cannot be subtracted from or averaged with the Nils Vo rows. **Row 23** combines the
chart's BetaFPV VR02 and VR03 entries because they have identical published values; they are two measurements, not
one, and the merge avoids presenting them as a single result.

### What the columns mean

- **Min** (Nils Vo rows) is the first-pixel latency, the left whisker of the chart.
- **Mean** is the middle number: "half frame / average latency to a fixed point", in the author's words.
- **Max** is the full-frame latency, the right whisker.
- Oscar Liang's rows give one figure, an average of about 20 ms, quantised to about 4.17 ms (one 240 fps frame).

## Manufacturer claims and vendor estimates (not measurement rows)

These are kept separate because no method or no camera-to-eye scope is published.

| Product | Claim | Claimed scope | Source | Why it is not in the table |
|---|---|---|---|---|
| HDZero Goggle 2 | "Analog Camera glass-to-goggle glass latency: <2 ms" | Stated as analog camera to goggle glass | [HDZero product page](https://www.hd-zero.com/product-page/hdzero-goggle-2) (accessed 2026-12-11) | No method, sample size or definition. It is inconsistent with the independent 11 ms half-frame / 19 ms full-frame result. It is closest to the 3 ms first-pixel figure, so it probably describes first-pixel or module-added delay, not full-frame glass-to-glass. |
| HDZero Goggle 2 / digital HDZero | "3 ms glass-to-glass" on the product page; "as low as 14.1 ms" on the technology page | Digital HDZero camera to goggle | [HDZero product page](https://www.hd-zero.com/product-page/hdzero-goggle-2), [HDZero fixed-latency page](https://www.hd-zero.com/fixed-low-latency) (accessed 2026-12-11) | The two HDZero pages disagree. This is a digital-system claim and is out of scope, but it shows why a bare "ms" figure cannot be compared. |
| Visor Analog plugin on DJI Goggles 3 | Lows of 12 ms, "or even 8 ms in some tests" | Not stated; described as recorded by the developers | [Oscar Liang (Visor)](https://oscarliang.com/dji-goggles-3-visor-analog-review/) (2026-12-04) | Developer claim, no method. Oscar Liang's own average was about 20 ms. |
| Walksnail Goggles X + analog receiver module | "10–20 ms" extra compared with a Skyzone SKY04X Pro | Added by the Goggles X conversion path | [Oscar Liang, Walksnail extension review](https://oscarliang.com/walksnail-goggle-x-extension-module/) (2024-09-26) | An estimate, not a measurement. Added to the SKY04X Pro's 16 ms half-frame, it implies roughly 26–40 ms, but this is arithmetic on two sources and is not a row. |
| Skyzone SKY04X Pro, firmware V4.2.1 | Firmware labelled "(Latency)"; a user report says 19 ms average fell to about 12 ms | Goggle latency, method not stated in the vendor listing | [Skyzone download page](https://www.skyzonefpv.com/pages/download) (accessed 2026-12-11); user report seen in search results, not verified | Skyzone publishes no number. The 16/19 ms rows above predate or may predate this firmware; treat them as the older firmware result. |

## Analysis

In the chart, dedicated analog goggles with a good module cluster at 8-12 ms half frame (first pixel 1-4 ms, full
frame 16-20 ms), and a second group (SKY04O Pro, Cobra X, DJI FPV Goggles V2 with an analog mod) sits at 26-29 ms
half frame. The best published figure is 8 ms half frame (1 ms first pixel, 16 ms full frame) for the Fat Shark HDO2
with RapidFire, with the HDO2 with TBS Fusion, Orqa "v2" and the SKY04X V2 at 9-10 ms. These figures come from one
author's campaign (21 of 23 rows) with an unnamed camera, and the author treats camera latency as a separate extra, so
they are not confirmed lens-to-eye numbers. The only end-to-end measurements found are Oscar Liang's two, about 20 ms
for an Air65 + SKY04X Pro + RapidFire chain and about 20 ms for DJI Goggles 3 with the Visor plugin (beta), each with
about 4 ms of quantisation and neither on the chart's scale. Several chart half-frame values (8-10 ms) are below the
roughly 10.3 ms lens-to-eye floor that the project's own [display study](../latency/DISPLAY-ROUTE.md) gives for an
NTSC analog camera, so they cannot be lens-to-eye means in the project's sense. A fair comparison with the project's
20 ms mean glass-to-glass target is therefore not yet possible: 20 ms matches the only two end-to-end figures found,
but the chart's goggle-latency numbers are mostly lower and are measured on a different definition. The report does
not conclude that 20 ms is competitive or class-leading; it recommends that the project publish first pixel, half
frame and full frame with its sample size and camera, and measure a commercial analog set-up on the same rig.

## Limitations

- **No Walksnail analog measurement was found.** The only public figure located is Oscar Liang's estimate of 10–20 ms
  added by the Goggles X path; it is not a measurement and is not in the table.
- **No receiver-only or display-only measurement with a published method was found.** Only rows 4 and 19 are classified as end-to-end
  camera-to-eye measurements; the remaining rows have an unconfirmed measurement scope. The HDZero "<2 ms" claim is the only near-receiver/display figure, and its scope is
  ambiguous.
- **No source reviewed states PAL or NTSC for the measured chains.** All rows say "not stated" rather than guessing.
- **The Visor review does not restate the method in its text.** It links to Oscar Liang's method article, which
  describes the 240 fps LED test; the method is therefore taken from that link, not from the review's own wording.
- **The test camera is not identified in the chart.** A secondary summary of Nils Vo's video says camera latency is
  a separate extra (the Caddx Ratel 2 at default settings adds about 40 ms; PAL can be worse). The chart may therefore
  use a low-latency camera and may not include camera-added delay; this is a material uncertainty for any
  camera-to-eye comparison, and the summary is secondary evidence.
- **Chart rows not in the table.** Four analog community rows were left out: Skyzone 04o non-pro (4/12/20 ms), and
  Skyzone Cobra SD, M5D and 04L (22/29/36 ms each). The digital rows and "iFlight Skyvis (unconfirmed)" were also left out.
- **Patreon access.** The Patreon page returned HTTP 403 to automated clients. The chart image and explainer were read
  from the public post data and image preserved with the workpack, and were not re-fetched by the reviewer.
- **Product names are the chart's.** "Orqa v2" is read as the FPV.One Pilot V2 and "HDO1" as the original Fat Shark HDO;
  both are inferences from retailer and review naming, not stated by the chart.
- **First-pixel / half-frame / full-frame are not statistical min/mean/max.** They are three points on the display
  scan. Treating the middle number as a distribution mean is an approximation used by the source itself.
- **Community rows are weaker evidence.** They use 240 fps instead of 480 fps and were not all run by the same
  person, although the author filtered them.
- **Firmware versions matter.** The firmware of the tested SKY04X Pro units is not stated; Skyzone lists a V4.2.1 "(Latency)" build, and a reader comment on the Visor review reports about 12 ms with it, unverified. Current units may be faster. HDZero Goggle 2 firmware version is not stated.
- **Cross-checks are secondary.** The chart values were read from the published chart image (re-read at 2x in review;
  three transcription errors found and corrected). The Skyzone firmware improvement is a user report and is not verified.
- **Scope is commercial products only.** Open-source decoders (for example fpvDROID) are deliberately excluded, as
  requested; they are covered in the project's prior-art documents.

## Sources

- **Nils Vo**, "Final Goggle latency chart", Patreon, published 2026-04-02:
  <https://www.patreon.com/posts/final-goggle-154593730>. Companion video, "FPV Goggle latency test", YouTube,
  2026-04-02: <https://www.youtube.com/watch?v=mJZcBEc3q8I>. Method: 480 fps slow motion, at least 20 samples;
  community rows 240 fps. The chart explainer defines the left whisker as first pixel, the middle number as half
  frame/average and the right whisker as full frame.
- **Oscar Liang**, "FPV System Latency: Test Results and How to Measure It Yourself", 2026-10-17:
  <https://oscarliang.com/fpv-system-latency/>. Method: LED + 240 fps camera, frame counting; stated quantisation
  about ±4.17 ms.
- **Oscar Liang**, "DJI Goggles 3: The New King of Analog FPV Goggles? Visor Analog Plugin Review & Tutorial",
  2026-12-04: <https://oscarliang.com/dji-goggles-3-visor-analog-review/>.
- **Oscar Liang**, "Review: Walksnail Goggle X Extension Module for Analog FPV and Head Tracking", 2024-09-26:
  <https://oscarliang.com/walksnail-goggle-x-extension-module/>.
- **HDZero**, "HDZero Goggle 2" product page, accessed 2026-12-11:
  <https://www.hd-zero.com/product-page/hdzero-goggle-2>.
- **HDZero**, "Fixed Low Latency", accessed 2026-12-11: <https://www.hd-zero.com/fixed-low-latency>.
- **Skyzone**, "Download" page listing `Pro_APP_V4.2.1(Latency)`, accessed 2026-12-11:
  <https://www.skyzonefpv.com/pages/download>.
- **Unmanned Tech**, "FPV latency tests: which FPV goggles actually feel fast", c. 2026-04:
  <https://blog.unmanned.tech/fpv-latency-tests-which-fpv-goggles-feel-fast/>. Secondary summary used only for
  cross-checking.
- **FPV Know-It-All**, "The FPV Shopping List — Analog FPV Systems", updated 2026-11-22:
  <https://www.fpvknowitall.com/fpv-shopping-list-goggles-video-transmitters-and-cameras/>. Secondary; used only to
  corroborate the SKY04X Pro firmware point.

## AI assistance

Prepared by @jonkers71 with AI assistance from an OpenCode coding agent running DeepSeek V4.1 Flash Free. The agent
located and read the sources, extracted the published values, and drafted this report under the contributor's
direction. The chart values, method definitions and product configurations were then independently re-checked against the
preserved chart image and the cited pages, and corrected, by Claude Sonnet 5.5 (Claude Code). The contributor is
responsible for the final content.
