# 2026-12-10, Goggles 3 night: problem -> how we solved it

Continues [the hardware day](2026-12-09-goggles3-hardware-day.md). Display study:
[DISPLAY-ROUTE.md](../latency/DISPLAY-ROUTE.md). Credit: the mute-lock words and the 0.5 s scan cycle come from
AnalG3N (MIT) and free-visor; we reproduced them on our unit.

| Problem | How we solved it, with numbers |
|---|---|
| Record coverage stuck at 87.3 % | Writing the record in pieces: 90.4-90.8 % live (20 s rows), daemon 30 s 90.4-90.6 %, 0 resyncs, 0 bad headers. Write time per record 114k -> 56k cycles. The last 10 % is the safety sleep (5.5 %), ring waits (4.1 %) and other (0.6 %). Pieces gave +3 points, not the +8-12 estimated. |
| Radio-core reset with the ABS8 record and a short safety sleep | With pieces, ABS8 + force ran 5 s and 20 s twice with no reset. Test vectors with pieces: 0 mismatches. |
| Live rows lost half their time after the v5 bench | Bench first: tracking rejects 9.4-9.9k, sleep wait 44-47 %, coverage about 50 %. Fresh bring-up, no bench: rejects 0, sleep wait about 4 %. Rule: bench last, or bring up again after it. This also explains the earlier "1.4x overcount". |
| Arm lottery after a bring-up | Five bring-ups with alternating hook builds gave NOSTART, NOSTART, BAD 51.3 %, GOOD 90.6 %, NOSTART: the bad state is not tied to the hook build. Open question; a deterministic arm is being worked on (lane B). Health check after every bring-up: 15 s row, coverage >= 88 % and rejects about 0, else bring up again. Other triggers were ruled out (restore, fast mode, word reads, file capture). |
| Does mute-lock (5 words) work on firmware 1400? | The words read identical to the public ones, in the loader and at run time. Our first capture with the words written got NOSTART (no data), so our dump arming depended on something the stock idle scan does. A plain bring-up restores the stock words. |
| Mute-lock with our dump | With the ARM2 arming flag: power in 100 % of 6951 records, floor 0 %, no 0.5 s cycle. Without mute-lock the same metric: floor 62.2 %, power windows 0.16 s every 0.48 s. The radio listens all the time we record. Not yet drone-tested. |
| "98.6 % noise" in the first analysis | Old script bug: the hook now reports 0xfffe for a lane at the amplitude floor, so "q <= 5" misreads it. We use 0xfffe or a payload metric instead. |
| Daemon listening share unknown | Live line works (30 lines / 30 s). On noise without mute-lock: listening 33.4 % (floor about 66 %), in line with the offline 61-64 %. The old rule always said 100 % and was replaced. |
| Loop test (screen flip, camera on screen) | Rehearsal on noise: 141 flips per 30 s, 1-2 probe events (expected 0-2), phase uniform. Writer write time p50 60 us (was 288-327), p99 528 us (was 575-1273); the 300 us p99 goal still fails on the tail. The flip log is now one run per file. |
| Firmware 1600? | We stay on 1400. One research agent on this was stopped by its model's safeguards; no change follows. |
| dji_glasses restart rule | Was our own precaution, not DJI's; replaced by a careful thin-layer plan, see the display study. |

## First release v0.1.0-alpha (10 December, midday)

What works today is now a release anyone with DJI Goggles 3 on firmware 01.00.1400 can try:
[v0.1.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.1.0-alpha) (prerelease,
bench only). One start script for Git Bash on Windows, a stop script, the exact binaries of the drone window 2
build with their complete source, and a `--dry` mode. Read [the release README](../../release/v0.1/README.md) first.

Before publishing I ran the release package itself with the drone (12:11-12:17, `--minutes 3`, NTSC camera,
transmitter at minimum power):

| Problem | How we solved it, with numbers |
|---|---|
| Which eyepiece is display VOP 0? | The left one: the GoPro at the left eyepiece filmed the picture. The README now says "left eyepiece". |
| The strongest channel had no video | Scan of 68 channels: O7 5582 MHz at -37 dBm gave 0 video lines in 3 s. The script tries up to the 3 strongest and took R1 5658 MHz (-38 dBm, 22436 lines in 3 s). |
| Arm lottery | Firmware check OK, mute-lock 5/5, the first bring-up armed GOOD (coverage 93.6 %). |
| Live picture | 3 minutes on R1, 178 status lines: 6956 video lines per second on average (4176-9994; NTSC sends about 15734), listen 100 % every second, coverage 93.5 % on average. The picture is noisy (heavy coloured sparkle, torn lines); the drone's DISARMED text can be read. |
| Restore | Receiver words STOCK, video plane off, `dji_glasses` the same process, no new crash dumps, `RESTORED`. |
| Latency | Not measured yet. Model estimate: mean about 25-31 ms, p95 about 45-70 ms. Said plainly in the release. |

![The left eyepiece during the release check: 12 frames from 60 s of video](img/2026-12-10-release-v0.1-left-eyepiece.jpg)
