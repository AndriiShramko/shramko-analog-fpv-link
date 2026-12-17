# What works, what does not, what we tried: analog FPV on DJI Goggles 3

Read this before you start work on this project, whether you are a person or a coding agent. It is the short list of
what is proven, what turned out to be a dead end and what is still open, so that nobody walks the same road twice.
The numbers come from our own goggles (firmware 01.00.1400) and our own PC tests. The story behind them is in the
journals: [9 December](journal/2026-12-09-goggles3-hardware-day.md),
[10 December](journal/2026-12-10-goggles3-night.md),
[10-11 December, the clean picture](journal/2026-12-11-goggles3-clean-picture.md). Last updated: 11 December 2026.
The plan on one page: [PLAN.md](PLAN.md).

**Status words.** **WORKS**: proven, use it. **DEAD END**: tried and measured; do not repeat it as it was.
**OPEN**: not solved. **OPEN (PC only)**: built and tested on the PC, never run on the goggles.

## The priority right now

A **clean, flyable picture first**, even at 30-50 ms of latency, steady with either antenna and at any distance
from the drone. Then cut the latency with each release. The long-term goal stays: at most 20 ms from lens to eye,
under 10 ms if we can. A change that buys picture quality with latency states its cost in milliseconds.

## Where it stands

**13 December: [v0.4.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.4.1-alpha)**
([release README](../release/v0.4/README.md)) shows a **colour** picture, started from a PC on 01.00.1400: tinkerglass's
engine (AGPL-3.0). One drone test: sync 100 %, noise 0 %. This is the temporary mode on 01.00.1400; since 13-14 December ANALOG is also in the goggles' own menu on 01.00.1600 (v0.5.2 to v0.5.4, tinkerglass's install).
The paragraph and the tables below are about our own v0.1 to v0.3.1 path.

[v0.3.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha) (alpha, bench, [release README](../release/v0.3.1/README.md)): a picture in one eyepiece
(the right one as worn), without the rolling wave of v0.2. RX gain index 0 instead of DJI's value. Live with a drone:
about 11800 of NTSC's 15734 lines per second reach the screen. **Seen by eye:** fine when the camera moves
calmly, bands that lag on fast turns, black-and-white. **Latency is not proven.** Not yet done: anything beyond
5 m, a second unit. My own development is paused; the open rows below are free to take.

## Radio core (the hook on the Sparrow2 Cortex-M7)

| Problem | What we did | Result | Status |
|---|---|---|---|
| The stock radio's idle scan (cycle about 0.5 s) runs under our tune: about 62 % of records on noise are empty | **Mute-lock**: the 5 words published by AnalG3N (MIT) and free-visor (identical on our firmware), armed with our ARM2 flag; a plain bring-up restores them | Power in 100 % of 6951 records, no 0.5 s cycle. Daemon listen share 100 % (33.4 % without, on noise); 100 % with the drone | **WORKS** |
| Mute-lock with the old arming | Words written, then a normal capture | NOSTART, 0 records: our arming depended on something the stock idle scan does | **DEAD END** (use ARM2) |
| What mute-lock gains with a strong signal | 30 s with the drone on and the words stock | Listen 99.2 %, coverage 90.7 %, close to the run with the words. The check that saw no 0.5 s cycle there cannot see it reliably | **OPEN** |
| **Arm lottery**: after a bring-up the capture is GOOD (about 90-93 %), BAD (about 50 %) or NOSTART | Alternated two hook builds over 5 bring-ups; ruled out restore, fast mode, word reads and file capture as triggers | NOSTART, NOSTART, BAD 51.3 %, GOOD 90.6 %, NOSTART: not tied to the hook build | **OPEN** (workaround below) |
| Arm states on **ring C** (hook r13) | Every bring-up probed before the stream; start accepted only at coverage 88 % or more and fewer than 1000 tracker rejects (up to 6 bring-ups) | Good checks had at most 341 rejects, bad ones 7459 or more; bad states read about 52 % or 9 % coverage. Live starts on 11 December armed on try 4 and try 3. With the drone already on at start the 9 % state came up 2 times of 2 (not proven) | **WORKS** as a gate; the cause is **OPEN** ([#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)) |
| Telling GOOD from BAD quickly | `armdiag` probe over 600 ticks (one stock scan cycle is about 507 ms; 200 ticks can miss the bad phase) | About 1 s; it agreed with the 15 s health row on all 5 bring-ups compared. It needs a hook newer than the one in v0.1.0-alpha, whose start script uses the 15 s row (coverage at least 88 %, rejects under 100). Either way: bring up again, at most 3 times | **WORKS** |
| Why BAD is bad | Classified the dump write pointer every 1 ms against the radio's `CUR_NF` state word | In BAD the dump runs at **30.72 MS/s** exactly while `CUR_NF` = 0x00040856, at 15.36 while it is 0x00040a00. In GOOD the same 0x00040856 runs at 1x. The data looks like an oversampled filter output, not a second writer | **OPEN** (cause found, no fix yet) |
| Fixing BAD without a new bring-up | Longer hold, long arming, other antenna mask | Hold: no. Long arming: 41.5-42.0 %. Antenna mask 0x03: good once, bad once | **DEAD END** |
| X2 v1: a tracker that guesses the rate from the write pointer and decimates 2x data | Built, passed the PC model, ran on the goggles | In BAD: rejects 7737 -> 0, but coverage 52.8 % (50.6-52.6 % without) and 4181 gaps in 15 s instead of 214. In GOOD it costs about 1.2 points. The PC model's pointer was smooth; the real one is not | **DEAD END** |
| X2 v2: `CUR_NF` as the rate key | Built; the review's failure cases misread 0 samples on the PC. Then ran on the goggles under the slot lock (below), 15 s rows | In the pure 2x state 43.43 %, 0 rejects (the PC estimate was about 77 %). In the good state 94.97 % (plain reader 95.16 %) | **DEAD END** for the 10 % state; the about 50 % state not tried |
| A third arm state: about **10 %** coverage | Seen without and with the slot lock, and in drone window 3 | Plain reader 9.995 % with 15267 rejects in 15 s. The ring repeats every sample (parity 0 holds 100 % of pairs within 1), so reading one of each pair loses nothing | **OPEN** |
| Reading the 10 % state with a constant-2x reader | Built a reader for a steady 2x pointer | 43.45 %, 0 rejects, but 5835 gaps in 15 s (389 per second) | **DEAD END** as a cure |
| Which register sets the 2x rate | Compared register dumps of the good and the 2x state | 17 candidate words. One reads 0x00040a00 in the good state and 0x00050856 in the 2x state: bandwidth 5 on 0x0856 (5200 MHz), like a stock scan slot. Our reading: the dump engine is set up for that slot | **OPEN** (being tied down) |
| **Slot lock** as the lottery cure (AnalG3N's both-slot tune, a channel bounce and a sixth mute-lock word, HOLD) | All scan slots on one channel, transitions from Linux blocked; volatile, restore STOCK in 12 of 12 rows | 15 s coverage with the lock 10.0 / 95.1 / 95.3 / 95.1 / 9.4 / 95.1 %, without 10.5 / 52.6 / 93.9 / 93.8 / 93.9 / 93.7 %: good 4 of 6 either way. With the lock the state is binary (95.1-95.3 % or about 10 %) | **DEAD END** as a cure |
| "The arm is fixed at bring-up" | Read coverage across scans and stream starts without a new bring-up | It changes: 52 -> 93 % after a scan, 10 -> 86 % on the sixth probe of window 3 | **DEAD END** (re-check before every step) |
| Re-tunes, scans, idle time or the writer as triggers of the bad state | 3 runs over noise with the daemon build r8 | 37 of 37 r8 stream starts (probes and arm starts) armed on the first attempt, coverage 83-91 %. None flipped the state | **DEAD END** |
| A quick arm check right after bring-up read 52.6 % | Started the daemon next | The daemon read 90.5 %: the first stream start cures it. The quick check and the daemon's ring coverage can disagree | **OPEN** (is it systematic?) |
| Daemon build r8 with a real signal | Drone window 3 against window 2 | r8 with the drone on: 3 arm attempts on 5 of 5 starts. r11 (the release) in window 2: 1 attempt on 10 of 10. Without a signal r8 took 1. Our reading: r8 fails the arm with a real signal; a 5200 MHz pre-tune is built | **OPEN** |
| A probe at low ring coverage reported "no video" (window 3) | Coverage gate on every probe and run: under 75 % it reads "arm BAD", re-arms at most 2 times, then "ARM STUCK BAD"; an arm check right before the drone step | 80 PC checks pass and fail on the old script. Whether a re-arm clears the 10 % state on the goggles is not proven | **OPEN (PC only)** |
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
| Testing a decoder build without the drone | Replayed the window-2 air capture on the goggles in real time: decoder, writer, right eyepiece, filmed by the stand camera | A picture in the eyepiece for every build: r11 194 frames / 14247 lines, r8 196 / 14275, r8 in clean mode 205 / 16910. Streaky in all three (the capture has one antenna); more lines is not a cleaner picture by itself | **WORKS**; every new build passes it before a drone window |
| Which eyepiece is display VOP 0? | Camera recordings from drone window 2 and the release check | The **right** one as worn (window-2 recording, 100-142 s). We first wrote "left", most likely from looking at the goggles from outside. Whether the other eyepiece shows a mirror copy is not proven | **OPEN** for the other eyepiece (10 s check) |
| The strongest channel carried no video | Scan of 68 channels with the drone on | O7 5582 MHz at -37 dBm: 0 lines in 3 s. R1 5658 MHz at -38 dBm: 22436 lines. The start script tries up to the 3 strongest and takes the first with video lines | **WORKS** |
| **Noisy live picture** of v0.1: sparkle, torn lines | Raw I/Q with the drone close, then the RX gain turned down (AnalG3N's method, MIT-era code) | **Receiver overload.** At DJI's gain the samples lie on a line instead of a circle. Gain index 0: noisy lines 16.7 % -> 0.4 % (3-5 m), 26.5 % -> 0.8 % (close stand, chart 7 of 7). With antenna A alone: 4.7 % against 26.5 %, so gain is the main cause, not the antenna | **WORKS** (v0.2) |
| RX gain index 9 | The same method, a smaller step | Noisy lines 27 % -> 18 %, and the signal level did not drop | **DEAD END** (use 0 close up) |
| **A rolling wave when the camera moves** (seen by eye, v0.2) | PC model (synthetic pan, our decoder and writer code, a 100.08 Hz panel), then the same pan replayed on the goggles, GoPro at the right eyepiece | Two causes. (1) The wave: `fmask` leaves a 4 ms hole every 16 ms in the old capture ring, it climbs about 10.7 lines per field (23 % of shown rows 2+ fields old). (2) A tear: `--front` draws into the scanned buffer (29.7 % of refreshes). A ring without the window plus `--fsync`: 0.3 % old rows, no tear, +4.8 ms. On the goggles: old ring + `--front` breaks the bar in every frame; new ring + `--fsync` keeps it straight with small notches (891 of 893 fields pushed at row 109 or later, 0 errors) | **WORKS**: in a replay on the goggles and live with a drone (v0.3, 11 December) |
| **Fat and thin bars flash now and then** (v0.3.0) | With the drone on, whole bands sat at the wrong height or could not be read | The ring C dump writer stalls 1-7 ms while there is a signal and did not mark it; the decoder spliced across the holes. Fix: the hook marks stalls (TM), daemon r13gw, `dec7=64` | **MOSTLY FIXED** in v0.3.1 ([#45](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/45)): replay on the goggles lost H 468 to 0, unplaced lines 58036 to 127; live rows 82 % (66 % before). |
| **Bands lag on fast turns** (v0.3.1) | Seen by eye: the screen splits into horizontal bands on fast pans | About 18 % of rows are not refreshed in a field: the capture still loses air ([#46](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/46)) and the writer keeps the old rows ([#47](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/47)) | **OPEN** [#58](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/58). |
| Colour | v0.4.1-alpha runs tinkerglass's colour decoder; our own decoder has none | Colour with v0.4, black-and-white with v0.3.1 | **WORKS** in v0.4 (one drone test) |
| Which gain far from the drone | Index 0 tested up to 5 m only | `--gain N` for tests; an automatic gain is the plan | **OPEN** |
| Checking DJI's gain after the stop | Read r25 30 s after our exit, in DJI's digital mode | DJI's own automatic gain moves the live value (6, 8, 22, 40 within seconds, no writes of ours). Check the gain table and that no value of ours is left | **WORKS** |
| Lines damaged in one part of every capture ring | Mapped noisy rows to ring position on a recording | 66 % of them fell where the radio's own DMA writes (about a quarter of the ring). Decoder r12 `fmask` skips it: noisy lines -71 % | **WORKS**; recovering those rows is **OPEN** |
| A fine beat texture over the picture | Spectrum with the drone off | A receiver spur about 1.1 MHz from the tuning frequency. Light filters (`hlp`, `vlp`) only soften it | **OPEN** |
| "The compact record format wraps the samples" | Counted clipped samples with the drone on | I and Q clip at the limit, but only 0.01 % of them | **DEAD END** as the cause |
| The panel rate is not fixed | Read `/proc/display/timing` | DJI switches between 59.912 and 100.079 Hz. Record the active line with every timing number | **WORKS** |
| A "tear" seen in a dump of our plane | Frame codes top and bottom differed by the number of buffers | The dump read a buffer being redrawn. Test tearing on the composed writeback | **DEAD END** |

## Latency

| Problem | What we did | Result | Status |
|---|---|---|---|
| First glass-to-glass number: the writer flips a band, the drone camera looks at the eyepiece, a probe finds the flip | Drone window 2 | Median 47.5 / mean 56.6 / p95 134.9 ms. **Withdrawn**: 40 time-shifted flip schedules give 44.4 +- 2.7 / 54.3 +- 1.9 / 134.9 +- 3.5, so the probe never saw the flips. Why is not settled (hand-held framing, the other eyepiece, or lost rows) | **DEAD END** |
| A way to refuse such numbers | Causality gate in [`rig_analyze.py`](latency/tools/rig_analyze.py): shifted-schedule null, excess after a flip above all 40 shifts, polarity test, 0.6-1.6 events per flip, 4.5 ms physical floor. It prints `NO RESPONSE` instead of a median | Window-2 logs: `NO RESPONSE`. A synthetic response is found. Caveat: the version on `main` can also reject a true slow response (from about 37 ms); the fix is not on `main` yet | **WORKS** on the PC |
| Flash test on the clean picture | 436 flashes, 120 s (window 7) | A response 35-55 ms after the flash (median about 48 ms), above all 40 shifted schedules, but on 19 % of the flashes; the gate needs 25 %. The probe misses about half of them | **OPEN** (probe being fixed) |
| One stage: from the radio to the Linux side (A55) | Measured on the goggles without a drone, 1x tracking | p50 3.15 ms above the run's minimum (p90 4.7, p99 5.6, max 12.1 ms); the absolute delay of this stage is not known. One stage only; glass-to-glass is still not measured | **OPEN** |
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
| Every bring-up returned rc=1 and the words read "MIXED" | The goggles had been moved to another PC: a new `dji_glasses` process and SELinux back to Enforcing | The reads failed, and a failed read looked like "MIXED". Check SELinux first, with a permissive step | **WORKS** |
| A binary with mode 644 passed the hash check | Gate on SHA-256 **and** mode 755 with `[ -x ]` | A hash alone does not prove the file can run | **WORKS** |
| Odd exit codes from `timeout` on the goggles | toybox `timeout` returns 127 plus the signal number | Measured on 01.00.1400: 142 = the child died of SIGTERM while under `timeout` (the TERM timer or our own `pkill`), 136 = the `-s KILL` timer fired, 143 = SIGTERM without `timeout` (shell 128 + 15). So: `timeout -s KILL`, 136 means it outlived its budget, 142/143 mean it stopped on our SIGTERM | **WORKS** |
| A rehearsal over noise passed, the drone window failed | r8 passed 37 of 37 starts on noise and failed the arm on 5 of 5 starts with a real signal | Rehearse with a real recorded signal (replay on the goggles) before any drone window | **WORKS** as a rule |
| A negative-control run on Windows called a bare `bash` from Python | Noticed in review | It picked WSL's bash and gave a false "NEG OK". Call the bash you mean by its path | **WORKS** |
| AnalG3N on our firmware 01.00.1400, volatile, no drone | Ran their hook and daemon, then our plain bring-up | Their hook loads and answers our ping; their daemon on noise for 30 s: 47 fps (it counts held fields), decode 2.1 ms, render 2.9 ms, A55 CPU 38 %. After we ended their daemon with SIGTERM, without their stop command, the radio core did not answer our ping until our plain bring-up, which restored everything (words STOCK, `dji_glasses` the same process, no files left); with their stop command sent first, our kit came back after one bring-up. Their own picture in the eyepiece was not tried. We do not install it persistently | **OPEN** (loads and runs, volatile; picture not tried) |
| The goggles come back without adb after any restart (the last time overnight, together with the PC) | Shramko Goggles Link service mode, SELinux step, plain bring-up | Back to work; our scratch folder survives | **WORKS** |
| The stand camera (GoPro HERO13 over USB) answered 404 to every file download, so we recorded only its preview | It was our own state: `/gopro/camera/stream/start` leaves the camera in webcam mode (`/gopro/webcam/status` = 1) and `stream/stop` does not leave it | `GET /gopro/webcam/exit` returns it to 0 and downloads work, so high-frame-rate clips can be taken from the card. Call it after every preview and before any card action. When something "worked before", check our own state before blaming the hardware | **WORKS** |
| Publishing device binaries | A review stopped the first package: AGPL and MIT binaries without source and licence texts | Full source, licence texts, notices and a byte-equal rebuild script ship in the release | **WORKS** |
| Some released binaries carry build paths in debug strings | Noticed at review | Build with `-ffile-prefix-map` next time | **OPEN** |

## What to try next

Fresh rows on fast turns; an automatic receiver gain from the signal level or the share of noisy lines; recovering the rows of the DMA window
(a clean ring read); removing the receiver spur at the radio; fewer lost lines; why the raw ADC samples look circular
while the samples after the radio's processing collapse; a probe that sees every flash.

Decoder ideas taken from AnalG3N's MIT-era code, not yet benched: a sync slice per line from the back porch, a
flywheel that coasts at most 2 strips, a despiker; colour from a 3:2 FM output. Every idea is judged first on
recorded captures, then by replay on the goggles, and only then with the drone.

Tasks you can take without any goggles are in the [contributor guide](contribute/README.md); task branches with a
full description each are in [contribute/TASKS.md](contribute/TASKS.md).

## Credit

Mute-lock and the 0.5 s scan cycle: AnalG3N (MIT) and free-visor. The slot lock, the sixth mute-lock word and the
decoder ideas above: [AnalG3N](https://github.com/0x796935/AnalG3N) (MIT up to commit `0df2675`, GPL-3.0-or-later
from `2365b05`; we take only MIT-era code, with its notice and credit). The radio path:
[LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) (MIT). The display method: natartos / grom-labs and toolya.
Full list: [THIRD_PARTY.md](../THIRD_PARTY.md).
