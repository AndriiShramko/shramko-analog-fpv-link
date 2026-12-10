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

## Afternoon: AnalG3N on our goggles, and the slot lock

[AnalG3N](https://github.com/0x796935/AnalG3N) is a fork of [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) with
the same base as ours. We already knew it: the mute-lock words we use since 9 December come from it and free-visor.
This afternoon I read its code in full and ran it on our unit, volatile only.

| Problem | How we solved it, with numbers |
|---|---|
| What does AnalG3N ship? | A persistent installer: root over DUML, SELinux permissive, a patched system library so it starts at boot, and `dji_glasses` restarted with its mods. On paper: FM discriminator on the radio core, int8 output (colour at 10.24 MS/s with a 3:2 FM output, black and white at 7.68), two antennas combined every 250 us, an async USB ring, shared memory, the picture drawn by a mod inside `dji_glasses`, strips raced against the scan, OLED genlock. We found no published glass-to-glass number. |
| Can we trust the binaries? | All 16 payload binaries rebuild from source (the hook byte-identical). No telemetry: the only network use is a local mirror on 127.0.0.1:5900. |
| Licence | MIT up to commit `0df2675`, GPL-3.0-or-later from `2365b05`. We may take MIT-era code into our AGPL files with its notice and credit. |
| Do we install it? | Not persistently: this is my only headset, and our rule is volatile changes only. |
| Does it run on our firmware 01.00.1400? | Yes, loads and runs, volatile, no drone: their hook loads and answers our ping. Their daemon on noise for 30 s: 1104 frames, 47 fps (it counts held fields), decode 2.1 ms, render 2.9 ms, A55 CPU 38 %. After we ended their daemon with SIGTERM, without their stop command, the radio core did not answer our ping until our plain bring-up, which restored everything (with their stop command sent first, our kit came back after one bring-up): receiver words stock, `dji_glasses` the same process, no files left. Their own picture in the eyepiece was not tried: it needs `dji_glasses` restarted with their mods. |
| What it confirms | Their ring starts after the stock receiver buffer, as our second ring location does. |
| What we take, with credit | The both-slot tune, a channel bounce and a sixth mute-lock word (HOLD), tested below. Decoder ideas, not yet benched: a sync slice per line from the back porch, a flywheel that coasts at most 2 strips, a despiker; colour from the 3:2 FM output. |
| Does locking every scan slot to our channel cure the arm lottery? | The lock works and is reversible: all scan slots on one channel, transitions from Linux blocked, restore STOCK in 12 of 12 rows, `dji_glasses` the same process. But it does not cure the lottery: 15 s coverage with the lock 10.0 / 95.1 / 95.3 / 95.1 / 9.4 / 95.1 %, without it 10.5 / 52.6 / 93.9 / 93.8 / 93.9 / 93.7 %, good 4 of 6 either way. With the lock the state is binary: 95.1-95.3 % (our best, 0 rejects) or about 10 % (about 15200 rejects). **Dead end** as a cure. |

## Evening: window 3 aborted and what we changed

### Drone window 3 (19:14-19:17)

| Problem | How we solved it, with numbers |
|---|---|
| The scan found no video | Drone on R1 5658 MHz at -38 dBm, as in window 2. Every 3 s probe got 0 lines, and the script stopped with "NO VTX in 90 s". Exit clean: plain bring-up, restore, words STOCK, `dji_glasses` the same process. I switched the drone off at once; the battery was spent without a result. |
| Why | **Not the signal.** The probes ran in a bad arm state: ring coverage 10.1 / 8.8 / 9.4 / 8.3 / 11.6 %, then 85.6 % on the sixth probe (5200 MHz). In window 2 the same check read 93.8 % and 18802 lines. The pre-check had ended GOOD (92.95 %) 14 minutes earlier, but its last capture already read 63.97 %, and nothing gated on it. There was no arm check right before the drone step. |
| The build | Window 3 ran the daemon build r8; window 2 and the release run r11. With the drone on, r8 needed 3 arm attempts on 5 of 5 stream starts; the start on 5200 MHz without a signal took 1. In window 2, r11 took 1 attempt on 10 of 10 starts. Our reading, not proven yet: r8 fails the arm with a real signal. Every r8 rehearsal before had been over noise. |
| The check that would have caught it | A probe at low ring coverage must say "arm BAD", not "no video". |

### Rehearsal bugs found on the way (17:2x)

| Problem | How we solved it, with numbers |
|---|---|
| Every bring-up returned rc=1 and the words read "MIXED" | The goggles had been moved to another PC: a new `dji_glasses` process and SELinux back to Enforcing. The reads failed, and a failed read looked like "MIXED". Fix: check SELinux first, with a permissive step. |
| A binary with mode 644 passed the hash check | The gate now checks the SHA-256 **and** sets mode 755 and tests `[ -x ]`. |
| Timeouts gave odd exit codes | toybox `timeout` returns 127 plus the signal number. We use `timeout -s KILL` and accept 142 and 143. |

### Without the drone, after window 3

| Problem | How we solved it, with numbers |
|---|---|
| Can a re-tune, a scan, idle time or the writer flip the arm state? | 3 runs over noise with r8: 16 of 16 probes good after 16 re-tunes (coverage 83-91 %); 6 full scans and 600 s idle, 15 of 15 good; a writer test pattern, then arm and probes, 5 of 5 good. In all, **37 of 37** r8 stream starts (probes and arm starts) on noise armed on the first attempt. None of these suspects flipped the state. A 20 s ABS8 capture (run 3 skipped it for lack of space on `/data`, run 4 made it) read 64.7 % by itself and did not flip the state either. |
| An arm check right after bring-up read 52.6 % | The next daemon start read 90.5 %: the first stream start cures it. The quick arm check and the daemon's ring coverage can disagree. |
| Is the arm state fixed at bring-up? | No. It changes after scans and stream starts without a new bring-up: 52 -> 93 % after a scan, and 10 -> 86 % on the sixth probe of window 3. |
| Replay of a real drone signal through the whole chain | The window-2 air capture played on the goggles in real time -> decoder -> writer -> right eyepiece -> stand camera, for every build: r11 194 frames / 14247 lines, r8 196 / 14275, r8 in clean mode 205 / 16910. The picture is streaky in all three (the capture has one antenna). A higher line count is not a cleaner picture by itself. **From now on every new decoder build passes this replay before any drone window.** |
| What the 10 % state is | Under the slot lock, 15 s: plain reader 9.995 % with 15267 rejects. A reader built for a constant 2x rate: 43.45 %, 0 rejects, but 5835 gaps (389 per second). The two-rate tracker v2: 43.43 %, 0 rejects. In the good state the same tracker gives 94.97 % (plain 95.16 %). The 2x ring repeats every sample, so reading one of each pair loses nothing; the gaps are the limit. **Dead end** as a cure. |
| Which register differs | 17 candidate words differ between the good and the 2x state. One reads 0x00040a00 in the good state and 0x00050856 in the 2x state: bandwidth 5 on 0x0856 (5200 MHz), the same as a stock scan slot. Our reading: the dump engine is set up for that stock slot. Window 3's only good probe was on 5200 MHz. Being tied down now. |

### Fixes before the next window

- **A coverage gate on every probe and run:** below 75 % the probe reads "arm BAD", re-arms (at most 2 times) and
  probes the same channel again; otherwise it stops with "ARM STUCK BAD". Charts with a median coverage under 75 %
  are marked void. Tested on the PC: 80 checks pass, and the test fails on the old script. Not yet run on the
  goggles, and whether a re-arm clears the 10 % state there is not proven.
- **An arm check right before the drone step**, not 14 minutes earlier.
- **Replay first:** each decoder build is tested by replaying a recorded drone signal on the goggles, through the
  writer to the eyepiece, before any drone window. The drone only confirms and measures latency.

### Decision: how the analog mode starts

My words, translated: think it through and build everything with protection and rollback; for now we start from the
PC only; design the code for the rest now, so that we do not write workarounds later.

So the code is built around one controller on the goggles (`odji_ctl`: `start`, `stop`, `status`, `scan`,
`selftest`, and one `restore_all`). Today the PC calls it. Later a goggles menu item (through the natartos menu mod,
which runs a shell command per entry) and a power-on start can call the same controller. The power-on start is
designed with a crash-loop guard, a persistent "touched" flag, recovery on start and a full rollback. It is **not
installed**, and will not be until I decide so.

### Next

1. A full rehearsal without the drone, with the new gates, and the replay test for each new build.
2. Drone window 4, short: r11 as the base (chart and flash), then one row that decides between r11, r8 and r8 with
   a 5200 MHz pre-tune (about 25 s).
3. Then the clean picture (v0.2), the arm fix, and the first real glass-to-glass number.

The plan on one page: [PLAN.md](../PLAN.md). Tasks you can take, on their own branches:
[contribute/TASKS.md](../contribute/TASKS.md).
