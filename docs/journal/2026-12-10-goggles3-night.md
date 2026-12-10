# 2026-12-10, Goggles 3: problem -> how we solved it

Continues [the hardware day](2026-12-09-goggles3-hardware-day.md). Display study:
[DISPLAY-ROUTE.md](../latency/DISPLAY-ROUTE.md). What works, what is a dead end and what is open, on one page:
[KNOWLEDGE.md](../KNOWLEDGE.md). Credit: the mute-lock words and the 0.5 s scan cycle come from AnalG3N (MIT) and
free-visor; we reproduced them on our unit.

## Night

| Problem | How we solved it, with numbers |
|---|---|
| Record coverage stuck at 87.3 % | Writing the record in pieces: 90.4-90.8 % live (20 s rows), daemon 30 s 90.4-90.6 %, 0 resyncs, 0 bad headers. Write time per record 114k -> 56k cycles. The last 10 % is the safety sleep (5.5 %), ring waits (4.1 %) and other (0.6 %). Pieces gave +3 points, not the +8-12 estimated. |
| Radio-core reset with the ABS8 record and a short safety sleep | With pieces, ABS8 + force ran 5 s and 20 s twice with no reset. Test vectors with pieces: 0 mismatches. |
| Live rows lost half their time after the v5 bench | Bench first: tracking rejects 9.4-9.9k, sleep wait 44-47 %, coverage about 50 %. Fresh bring-up, no bench: rejects 0, sleep wait about 4 %. Rule: bench last, or bring up again after it. This also explains the earlier "1.4x overcount". |
| Arm lottery after a bring-up | Five bring-ups with alternating hook builds gave NOSTART, NOSTART, BAD 51.3 %, GOOD 90.6 %, NOSTART: the bad state is not tied to the hook build. Open question; a deterministic arm is being worked on (lane B). Health check after every bring-up: 15 s row, coverage >= 88 % and rejects about 0, else bring up again. Other triggers were ruled out (restore, fast mode, word reads, file capture). |
| Does mute-lock (5 words) work on firmware 1400? | The words read identical to the public ones, in the loader and at run time. Our first capture with the words written got NOSTART (no data), so our dump arming depended on something the stock idle scan does. A plain bring-up restores the stock words. |
| Mute-lock with our dump | With the ARM2 arming flag: power in 100 % of 6951 records, floor 0 %, no 0.5 s cycle. Without mute-lock the same metric: floor 62.2 %, power windows 0.16 s every 0.48 s. The radio listens all the time we record. Drone-tested the same morning (below). |
| "98.6 % noise" in the first analysis | Old script bug: the hook now reports 0xfffe for a lane at the amplitude floor, so "q <= 5" misreads it. We use 0xfffe or a payload metric instead. |
| Daemon listening share unknown | Live line works (30 lines / 30 s). On noise without mute-lock: listening 33.4 % (floor about 66 %), in line with the offline 61-64 %. The old rule always said 100 % and was replaced. |
| Loop test (screen flip, camera on screen) | Rehearsal on noise: 141 flips per 30 s, 1-2 probe events (expected 0-2), phase uniform. Writer write time p50 60 us (was 288-327), p99 528 us (was 575-1273); the 300 us p99 goal still fails on the tail. The flip log is now one run per file. |
| Firmware 1600? | We stay on 1400. One research agent on this was stopped by its model's safeguards; no change follows. |
| dji_glasses restart rule | Was our own precaution, not DJI's; replaced by a careful thin-layer plan, see the display study. |

## Late night: why the arm is a lottery

| Problem | How we solved it, with numbers |
|---|---|
| Telling a good bring-up from a bad one took a 15 s row | A new probe, `armdiag`, over 600 ticks (about 1 s; one stock scan cycle is about 507 ms, so a shorter probe can miss the bad phase). Bring-ups 1, 2, 3 read BAD, BAD, GOOD, and the 15 s rows agreed: 50.5 %, 51.9 %, 89.8 % (tracking rejects 7607, 7491, 0). |
| What is different in BAD | The radio's dump runs at **30.72 MS/s** instead of 15.36 exactly while the radio state word `CUR_NF` is 0x00040856, and at 15.36 while it is 0x00040a00. In GOOD the same 0x00040856 runs at 1x. The data looks like an oversampled filter output, not a second writer in the same ring. |
| Repairing BAD without a new bring-up | No: a long hold did nothing, the long arming gave 41.5-42.0 %, another antenna mask was good once and bad once. The next idea is a tracker that follows both rates. |
| Rehearsal of the drone script stopped at once | It waited for `sys.boot_completed`, which stays empty on this firmware. The dry run had an invented reply and hid it. Now we wait for the `dji_glasses` process, and dry-run replies are copied from real output. |
| Mute-lock together with a good arm | 93.3-93.5 % coverage on 15 s rows, daemon 93.69 % with listen 100 %, 0.5 s cycle gone. Without mute-lock the same rows gave about 90 % and listen about 33 %. |

## Morning

| Problem | How we solved it, with numbers |
|---|---|
| The PC had rebooted overnight and the goggles came back without adb | Service mode from Shramko Goggles Link, the SELinux step, a plain bring-up: radio answers, scratch folder intact. |
| X2 v1, the two-rate tracker, on the goggles | In a bad arm it removes the rejects (7737 -> 0) but coverage stays at 52.8 % (50.6-52.6 % without it), with 4181 gaps in 15 s instead of 214. In a good arm it costs about 1.2 points. On the real write pointer most windows are ambiguous; our PC model had a smooth pointer. **Dead end**; the next version takes the rate from `CUR_NF`. |
| The stand GoPro refused every download with 404, which we first blamed on the camera | Our preview command had left it in webcam mode, and stopping the stream does not leave it. `GET /gopro/webcam/exit`, then downloads work. We call it after every preview now. |

## Drone window 2 (09:40-09:51)

Drone on R1 5658 MHz at -38 dBm, NTSC camera. What it measured:

| Problem | How we solved it, with numbers |
|---|---|
| Does the mute-lock hold with a real drone? | 30 s live: **listen 100 %, coverage 92.8 %**, 9377 video lines per second on average (lowest 7936), no antenna switches. |
| What it gains with a strong signal | Without the words, the same 30 s gave listen 99.2 % and coverage 90.7 % (9453 lines/s). The check used there cannot see the 0.5 s cycle reliably, so this stays open. |
| One antenna at a time | 10 s recordings cover 64.4 % (antenna mask 0x4) and 57.9 % (0x8) of the time; both have power in 100 % of records. |
| First glass-to-glass number | The writer flipped a band, the drone camera looked into the eyepiece, a probe looked for the flip. It printed median 47.5, mean 56.6, p95 134.9 ms. **Withdrawn.** 40 time-shifted flip schedules give 44.4 +- 2.7, 54.3 +- 1.9 and 134.9 +- 3.5: the probe never saw the flips. Why is not settled: hand-held framing, the other eyepiece, or lines lost by our decoder (about 30 % of rows did not arrive). |
| "Our receiver adds 28 ms" | **Withdrawn too.** The daemon's offset is a minimum over 1-2 s while the stream index loses about 1.85 % of wall time in stalls, so the "age" is a sawtooth, not a delay. |
| Two loop series were skipped | A "go" reply came 4 s after the timeout. No timed prompts any more, or waits of at least 10 minutes. |

So glass-to-glass is **still not measured**. A model, not a measurement, gives a mean of about 25-31 ms and a p95 of
about 45-70 ms: camera about 10.3, our receiver about 6 (4-9), writer and the 100 Hz panel about 6.4, lost rows and
fields about 6-12.

### After the window: built and tested on the PC, not yet run on the goggles

- **Loop analysis** now has a causality gate (shifted-schedule null, excess after a flip, polarity, events per flip,
  a 4.5 ms floor) and prints `NO RESPONSE` for the window-2 logs. Review then showed it could also reject a true slow
  response; that fix is not on `main` yet.
- **Radio core:** a second two-rate tracker keyed on `CUR_NF` (expected about 77 % coverage in a bad arm, because a
  2x record costs 1.46x the CPU time), stalls counted into the sample index, a shorter backlog.
- **Decoder:** stricter vertical re-lock (5.7 -> 0.8 per second on a real recording, clean rows unchanged). Faster
  level re-take and coasting through missing syncs did not pay: they added noisy rows or lost clean ones.
- **Probe and writer:** an aim phase that checks the camera sees the flips before the loop starts.

## First release v0.1.0-alpha (10 December, midday)

What works today is now a release anyone with DJI Goggles 3 on firmware 01.00.1400 can try:
[v0.1.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.1.0-alpha) (prerelease,
bench only). One start script for Git Bash on Windows, a stop script, the exact binaries of the drone window 2
build with their complete source, and a `--dry` mode. Read [the release README](../../release/v0.1/README.md) first.

Before publishing I ran the release package itself with the drone (12:11-12:17, `--minutes 3`, NTSC camera,
transmitter at minimum power):

| Problem | How we solved it, with numbers |
|---|---|
| Which eyepiece is display VOP 0? | The picture shows in one eyepiece: the right one as worn, per our recordings (window-2 camera video, 100-142 s); if you see nothing, look with the other eye. I first wrote "left", most likely from looking at the goggles from outside. |
| The strongest channel had no video | Scan of 68 channels: O7 5582 MHz at -37 dBm gave 0 video lines in 3 s. The script tries up to the 3 strongest and took R1 5658 MHz (-38 dBm, 22436 lines in 3 s). |
| Arm lottery | Firmware check OK, mute-lock 5/5, the first bring-up armed GOOD (coverage 93.6 %). |
| Live picture | 3 minutes on R1, 178 status lines: 6956 video lines per second on average (4176-9994; NTSC sends about 15734), listen 100 % every second, coverage 93.5 % on average. The picture is noisy (heavy coloured sparkle, torn lines); the drone's DISARMED text can be read. |
| Restore | Receiver words STOCK, video plane off, `dji_glasses` the same process, no new crash dumps, `RESTORED`. |
| Latency | Not measured yet. Model estimate: mean about 25-31 ms, p95 about 45-70 ms. Said plainly in the release. |

![The eyepiece during the release check: 12 frames from 60 s of video](img/2026-12-10-release-v0.1-left-eyepiece.jpg)

Open after the release: why the live run gave 6956 lines/s while the 30 s run of the same build gave 9377, and why
the picture is noisier than the first drone frames of 9 December. Whether the other eyepiece shows a mirror copy of
the picture is not proven; a 10 s check is planned for the next drone window. The image above keeps its old file name.

## New priority (10 December, afternoon)

A **clean, flyable picture first**, even at 30-50 ms of latency, steady with either antenna and at any distance.
Then less latency with every release; the goal of 20 ms or less stays. Next:

1. Find out what damages the picture, share by share: holes in the stream, FM clicks (noise or overload), the 8-bit
   record format, lines placed wrongly, or the display path; and where the colour comes from, since our decoder
   writes grey.
2. A clean mode for v0.2: click suppression, hold the previous line where data is missing, lines placed by a
   flywheel, whole-field swaps, antenna choice per record. Each with its cost in milliseconds.
3. A third drone window: first prove the camera sees the stimulus, then measure.
