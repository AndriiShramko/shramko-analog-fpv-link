# What works, what does not, what we tried: analog FPV on DJI Goggles 3

Read this before you start work on this project, whether you are a person or a coding agent. It is the short list of
what is proven, what turned out to be a dead end and what is still open, so that nobody walks the same road twice.
The numbers come from our own goggles (firmware 01.00.1400) and our own PC tests. The story behind them is in the
journals: [9 December](journal/2026-12-09-goggles3-hardware-day.md),
[10 December](journal/2026-12-10-goggles3-night.md). Last updated: 10 December 2026, afternoon.

**Status words.** **WORKS**: proven, use it. **DEAD END**: tried and measured; do not repeat it as it was.
**OPEN**: not solved. **OPEN (PC only)**: built and tested on the PC, never run on the goggles.

## The priority right now

A **clean, flyable picture first**, even at 30-50 ms of latency, steady with either antenna and at any distance
from the drone. Then cut the latency with each release. The long-term goal stays: at most 20 ms from lens to eye,
under 10 ms if we can. A change that buys picture quality with latency states its cost in milliseconds.

## Where it stands

[v0.1.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.1.0-alpha) (bench only,
[release README](../release/v0.1/README.md)), checked with a drone on 10 December: the analog picture shows in one
eyepiece (the right one as worn, per our recordings; if you see nothing, look with the other eye), noisy (coloured sparkle, torn lines), the drone's on-screen text readable. 3 minutes on R1: 6956 video
lines per second on average (NTSC sends about 15734), the radio heard 100 % of every second, coverage 93.5 %, clean
restore. **Latency is not measured.**

## Radio core (the hook on the Sparrow2 Cortex-M7)

| Problem | What we did | Result | Status |
|---|---|---|---|
| The stock radio's idle scan (cycle about 0.5 s) runs under our tune: about 62 % of records on noise are empty | **Mute-lock**: the 5 words published by AnalG3N (MIT) and free-visor (identical on our firmware), armed with our ARM2 flag; a plain bring-up restores them | Power in 100 % of 6951 records, no 0.5 s cycle. Daemon listen share 100 % (33.4 % without, on noise); 100 % with the drone | **WORKS** |
| Mute-lock with the old arming | Words written, then a normal capture | NOSTART, 0 records: our arming depended on something the stock idle scan does | **DEAD END** (use ARM2) |
| What mute-lock gains with a strong signal | 30 s with the drone on and the words stock | Listen 99.2 %, coverage 90.7 %, close to the run with the words. The check that saw no 0.5 s cycle there cannot see it reliably | **OPEN** |
| **Arm lottery**: after a bring-up the capture is GOOD (about 90-93 %), BAD (about 50 %) or NOSTART | Alternated two hook builds over 5 bring-ups; ruled out restore, fast mode, word reads and file capture as triggers | NOSTART, NOSTART, BAD 51.3 %, GOOD 90.6 %, NOSTART: not tied to the hook build | **OPEN** (workaround below) |
| Telling GOOD from BAD quickly | `armdiag` probe over 600 ticks (one stock scan cycle is about 507 ms; 200 ticks can miss the bad phase) | About 1 s; it agreed with the 15 s health row on all 5 bring-ups compared. It needs a hook newer than the one in v0.1.0-alpha, whose start script uses the 15 s row (coverage at least 88 %, rejects under 100). Either way: bring up again, at most 3 times | **WORKS** |
| Why BAD is bad | Classified the dump write pointer every 1 ms against the radio's `CUR_NF` state word | In BAD the dump runs at **30.72 MS/s** exactly while `CUR_NF` = 0x00040856, at 15.36 while it is 0x00040a00. In GOOD the same 0x00040856 runs at 1x. The data looks like an oversampled filter output, not a second writer | **OPEN** (cause found, no fix yet) |
| Fixing BAD without a new bring-up | Longer hold, long arming, other antenna mask | Hold: no. Long arming: 41.5-42.0 %. Antenna mask 0x03: good once, bad once | **DEAD END** |
| X2 v1: a tracker that guesses the rate from the write pointer and decimates 2x data | Built, passed the PC model, ran on the goggles | In BAD: rejects 7737 -> 0, but coverage 52.8 % (50.6-52.6 % without) and 4181 gaps in 15 s instead of 214. In GOOD it costs about 1.2 points. The PC model's pointer was smooth; the real one is not | **DEAD END** |
| X2 v2: `CUR_NF` as the rate key | Built; the review's failure cases misread 0 samples on the PC | Expect about 77 % in BAD, below the 88 % target: a 2x record costs 1.46x the CPU time | **OPEN (PC only)** |
| Coverage (share of air time that reaches Linux) | Safety sleep instead of a forced tick; records written in pieces; mute-lock | 65 % -> 86.7-90.5 % -> 90.4-90.8 % -> 92.8-93.7 %. About 29 gaps per second remain; target 99 % | **WORKS**, more wanted |
| Coverage counted as records / (records + gaps) | Counted again in time | The "88 %" was 68.8 %. Coverage is payload time over wall time | **DEAD END** |
| ABS8 records with the no-yield scheduler | Tried on the goggles | The M7 reset after 9.7 s: 747k cycles of work per 624k-cycle record | **DEAD END** (no-yield only with ABS8-D2) |
| Speed bench before live rows | Tried | Tracking stays broken (about 50 % coverage) until a new bring-up | **DEAD END** (bench last) |
| Old noise test "q <= 5" on newer hooks | The hook now reports 0xfffe for a lane at the amplitude floor | The old script printed "98.6 % noise" | **DEAD END** (read 0xfffe or the payload) |
| Memory that looks free | Read-only probe against write-readback and a watch under a live stream | 0x200c0000 is not memory at all; zero-filled DTCM is written by the stock firmware under load | **DEAD END** (never trust zeros) |

## Decoder and daemon

| Problem | What we did | Result | Status |
|---|---|---|---|
| "The receiver adds 28 ms" (daemon stage ages 28.0 / 28.8 ms) | Traced the daemon's time model | **An artefact, withdrawn.** The offset is a minimum over 1-2 s, while the stream index loses about 1.85 % of wall time in dump-writer stalls, so the "age" is a sawtooth with a median near 28 ms | **DEAD END** |
| A time model that can be trusted | Radio core counts stalled steps into the sample index; 100 ms offset window; clock drift log | Index error on the PC model -1.2 .. -6.9 % -> under 0.5 %. Until it runs on the goggles, no daemon "age" is a latency | **OPEN (PC only)** |
| Many lines are lost: replaying the real window-2 recordings (which hold only about 58-64 % of the air time) publishes 34-49 % of all lines, and on the best-studied one 29 % of all lines arrive clean | Re-take the sync level faster ("relevel") | Loses 13 % of the clean rows on real video | **DEAD END** as written |
| same | Coast through missing syncs (two versions) | Version 1's gain was noisy rows (synthetic truth 0.987 -> 0.889). Version 2 is safe but gives fewer clean rows | **DEAD END** |
| same | Require a longer pattern before the vertical rhythm may jump | Vertical re-locks 5.7 -> 0.8 per second, clean rows unchanged | **OPEN (PC only)**, keep it |
| Judging a decoder change by the line count | Counted clean rows and synthetic truth next to it | A higher line count was pure noise. Judge by clean rows and truth on synthetic fades | **DEAD END** |
| PAL camera shown as NTSC | Re-classify while running | Wrong rows 35.4 % -> 0 % on a synthetic PAL stream. v0.1 shows NTSC only | **OPEN** |
| Antenna choice | A dead lane looks "clean" (near-zero samples), so we added a quality floor. Herringbone comes from an **overloaded** lane, not a spur: rho 0.008-0.024 clean, 0.33-0.90 overloaded | A contributed selector for [#19](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/19) is on the working branch, not yet tried on our goggles | **OPEN** |

## Picture and display

| Problem | What we did | Result | Status |
|---|---|---|---|
| Getting lines to the screen fast | Our front-buffer writer on the VIDEO0 plane | Decoder to screen memory p99 under 0.5 ms. Write time p50 61 us, p99 533 us (goal 300) | **WORKS** |
| Which eyepiece is display VOP 0? | Camera recordings from drone window 2 and the release check | The **right** one as worn (window-2 recording, 100-142 s). We first wrote "left", most likely from looking at the goggles from outside. Whether the other eyepiece shows a mirror copy is not proven | **OPEN** for the other eyepiece (10 s check) |
| The strongest channel carried no video | Scan of 68 channels with the drone on | O7 5582 MHz at -37 dBm: 0 lines in 3 s. R1 5658 MHz at -38 dBm: 22436 lines. The start script tries up to the 3 strongest and takes the first with video lines | **WORKS** |
| **Noisy live picture**: coloured sparkle, torn lines | Release check; the first drone frames (older record format) looked cleaner | 6956 lines/s against 9377 in a 30 s run of the same build. Cause not established: record holes, FM clicks, overload or the other signal on 5582, line placement, or the display path. Our decoder writes grey, so the colour is not explained either | **OPEN**, top task |
| The panel rate is not fixed | Read `/proc/display/timing` | DJI switches between 59.912 and 100.079 Hz. Record the active line with every timing number | **WORKS** |
| A "tear" seen in a dump of our plane | Frame codes top and bottom differed by the number of buffers | The dump read a buffer being redrawn. Test tearing on the composed writeback | **DEAD END** |

## Latency

| Problem | What we did | Result | Status |
|---|---|---|---|
| First glass-to-glass number: the writer flips a band, the drone camera looks at the eyepiece, a probe finds the flip | Drone window 2 | Median 47.5 / mean 56.6 / p95 134.9 ms. **Withdrawn**: 40 time-shifted flip schedules give 44.4 +- 2.7 / 54.3 +- 1.9 / 134.9 +- 3.5, so the probe never saw the flips. Why is not settled (hand-held framing, the other eyepiece, or lost rows) | **DEAD END** |
| A way to refuse such numbers | Causality gate in [`rig_analyze.py`](latency/tools/rig_analyze.py): shifted-schedule null, excess after a flip above all 40 shifts, polarity test, 0.6-1.6 events per flip, 4.5 ms physical floor. It prints `NO RESPONSE` instead of a median | Window-2 logs: `NO RESPONSE`. A synthetic response is found. Caveat: the version on `main` can also reject a true slow response (from about 37 ms); the fix is not on `main` yet | **WORKS** on the PC |
| Timed "go" prompts to a person during a drone session | A reply came 4 s after the timeout | Two of the three loop series were skipped. No timed markers, or waits of at least 10 minutes | **DEAD END** |

### Latency budget (a model, not a measurement)

NTSC drone camera, strong signal, the v0.1 build:

| Stage | Mean, ms | Note |
|---|---|---|
| Camera (field sampling and its own pipeline) | about 10.3 | floor with this camera |
| Air (FM) | about 0 | |
| Our receiver, up to the row in shared memory | about 6 (4-9) | needs a time stamp on the radio core to measure |
| Writer and the 100 Hz panel | about 6.4 | waiting for the scan, 0-10 ms |
| Lost rows and fields | about 6-12 | the first term to attack |
| **Total** | **about 25-31** (p95 about 45-70) | 6-11 ms away from a 20 ms mean |

Floors that no receiver can remove are in the [display study](latency/DISPLAY-ROUTE.md).

## Running it and publishing it

| Problem | What we did | Result | Status |
|---|---|---|---|
| A script waited for `sys.boot_completed` | The dry run's invented reply hid it | The property is empty on firmware 01.00.1400: wait for the `dji_glasses` process. Copy dry-run replies from real output only | **WORKS** |
| The goggles come back without adb after any restart (the last time overnight, together with the PC) | Shramko Goggles Link service mode, SELinux step, plain bring-up | Back to work; our scratch folder survives | **WORKS** |
| The stand camera (GoPro HERO13 over USB) answered 404 to every file download, so we recorded only its preview | It was our own state: `/gopro/camera/stream/start` leaves the camera in webcam mode (`/gopro/webcam/status` = 1) and `stream/stop` does not leave it | `GET /gopro/webcam/exit` returns it to 0 and downloads work, so high-frame-rate clips can be taken from the card. Call it after every preview and before any card action. When something "worked before", check our own state before blaming the hardware | **WORKS** |
| Publishing device binaries | A review stopped the first package: AGPL and MIT binaries without source and licence texts | Full source, licence texts, notices and a byte-equal rebuild script ship in the release | **WORKS** |
| Some released binaries carry build paths in debug strings | Noticed at review | Build with `-ffile-prefix-map` next time | **OPEN** |

## What to try next

For the clean picture (v0.2), each to be judged on the window-2 recordings with its latency cost: suppress FM clicks,
hold the previous field's line where the record has a hole or the line is damaged, place lines by a flywheel PLL so
they never tear, swap whole fields on the display (tear-free, one field slower), choose the antenna per record, and
more coverage from the radio core. Under consideration for measuring both quality and latency: a laptop screen with a
known test chart and flashes, the drone camera on a stand looking at it, and a second camera that sees both the screen
and the eyepiece.

Tasks you can take without any goggles are in the [contributor guide](contribute/README.md).

## Credit

Mute-lock and the 0.5 s scan cycle: AnalG3N (MIT) and free-visor. The radio path:
[LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) (MIT). The display method: natartos / grom-labs and toolya.
Full list: [THIRD_PARTY.md](../THIRD_PARTY.md).
