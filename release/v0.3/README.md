# Shramko Analog FPV Link v0.3.0-alpha: analog FPV picture on DJI Goggles 3

This release puts the picture of an ordinary analog 5.8 GHz FPV camera and video transmitter on the screen of DJI
Goggles 3, using only the goggles' own radio. No extra receiver, no hardware change. v0.2 gave a **clean picture**
(receiver gain 0). But on a pan the v0.2 picture showed a wave of lines climbing from the bottom to the top, so it
was not flyable. v0.3 removes that wave. It reads the radio's samples from a second place ("ring C") that no other part
of the radio writes into, and it shows each video field whole instead of drawing lines into the picture on screen.

On 11 December I ran it live on my stand with the drone, twice, and found the picture flyable. Bars of interference
still flash now and then.

It is an alpha for the bench. **Do not fly with it yet.** The latency is not proven, and it can stop at any moment.

## What you see

- The drone camera's picture inside the goggles, in the **right eyepiece** only (display VOP 0; on my unit it is the
  eyepiece by the edge with the green sticker). The
  v0.1 notes said "left eyepiece": that was wrong, it was the right one then too.
- At gain 0, on my stand and with the drone 3-5 m away: a clean picture. The room scene, the crosshair and the
  drone's on-screen text (DISARMED, temperature, battery) are sharp; under 1 % of the lines are noisy.
- A narrow band of white and black stripes on the right edge of the picture. It is a fixed row scale that we use
  when we film the eyepiece with a camera to measure. It is part of this build.
- Now and then fat or thin bars flash at different places on the screen (see the limits below).
- DJI's own menu layer may stay on top of the picture.

![A bench frame through the right eyepiece at receiver gain 0: the drone camera's picture with its on-screen text](../../docs/journal/img/2026-12-11-gain0-clean-frame.png)

A bench frame at receiver gain 0, filmed with a GoPro through the eyepiece (11 December, black and white).

More pictures from the bench, filmed through the eyepiece with a GoPro:

- [First drone picture on the goggles (drone window 1, 9 December)](../../docs/journal/img/2026-12-09-drone-window-1-sheet.jpg):
  the drone camera's on-screen display (disarmed, 4.08 V, crosshair).
- [Our test picture through the whole chain](../../docs/journal/img/2026-12-09-chain-front-buffer-gopro.jpg).
- The full story is in the journal: [9 December](../../docs/journal/2026-12-09-goggles3-hardware-day.md),
  [night to 10 December](../../docs/journal/2026-12-10-goggles3-night.md).

## What changed in v0.3: no rolling wave (11 December 2026)

What I saw with v0.2: on a pan of the drone, a wave made of lines that refresh in turn climbed from the bottom of
the picture to the top. There were two causes:

1. **The sample ring.** v0.2 read the radio's 16 ms capture ring. Another part of the radio writes into 4 ms of that ring,
   so the decoder had to skip it (`fmask=1`): a 4 ms hole every 16 ms. A video field lasts 16.68 ms, so the hole
   lands about 10.7 lines higher in each field. The lines in the hole are not refreshed for about 6 fields (up to
   about 110 ms old). On a pan that is a slab of older picture that climbs the screen. That was the wave.
2. **The writer.** v0.2 drew each line into the buffer the screen was showing. The goggles' panel refreshes at
   100.08 Hz and NTSC fields come at 59.94 Hz, so in about 3 of 10 refreshes the screen showed the new field above
   and the old one below: a tear that crawls up.

What v0.3 does instead:

- **Ring C** (radio hook r13, `3e8b6c1b`): the hook copies the samples from the part of the capture area that no
  other part of the radio writes (10.4 ms, flag `RING_C`, daemon flags `336281729`). On the goggles (10 December,
  no drone): coverage 93.4 %, foreign records 0 of 14200. The decoder r12 runs with `fmask=0 hlp=1 vlp=1`: there is
  no foreign window to skip on ring C. Gain 0 works as in v0.2.
- **Whole-field writer** (`sdr_plane_out --fsync`): each field is drawn into a buffer that the screen is not showing.
  The buffer goes to the screen once row 109 of 240 is written; the rest of the field arrives before the panel scans
  that far. It costs about **+5 ms**: in the PC model the mean age of a line when it first shows goes from 4.96 ms to 9.75 ms.
- **Less latency instead of no tear:** `--writer front` removes those ~5 ms. Ring C stays, so the big wave does not
  come back, but the tear does (29.7 % of refreshes in the model below). Getting both is an open task: [#44](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/44).
- `--ring old` together with `--writer front` gives the whole v0.2 path back, for comparison.

PC self-test (research/wave-2026-12-11 in the development repository: a synthetic NTSC pan through the real decoder
and the writer's own code, against a model of the 100.08 Hz panel, 600 refreshes):

| Ring / writer | Lines published | Lines 2+ fields old | Refreshes with a tear | Bar break p95 | Mean line age at first show |
|---|---|---|---|---|---|
| old ring / front (v0.2) | 74.7 % | 22.8 % | 98.3 % | 1186 px | 4.96 ms |
| ring C / front | 99.8 % | 0.0 % | 29.7 % | 18 px | 4.96 ms |
| **ring C / fsync (v0.3)** | **99.8 %** | **0.3 %** | **0.0 %** | **1 px** | **9.75 ms** |

Goggles self-test (11 December, no drone: the same synthetic pan, replayed in real time on the goggles by the
daemon r12 into the real writer `366476f0` on the right eyepiece, filmed with a GoPro):

| Variant | Daemon lines | Writer | Eyepiece |
|---|---|---|---|
| old ring + front (v0.2) | 183362 | front | the bar is broken, a shifted slab in every frame |
| ring C + fsync (v0.3) | 239780 | 893 fields, 891 pushed at row 109 or later, 0 errors | the bar is straight, small notches only |

The v0.3 package ran on the goggles without the drone on 11 December (`--channel R1 --minutes 1`). Ring C showed
foreign 0.0 % and coverage about 94 %. The gain read back 0/0, LIVE said "ring c, writer fsync", and the run ended
`RESTORED`. The arm needed 3 bring-ups, which is why v0.3 now allows 6.

Live with the drone (11 December, channel R1), first run of 15 minutes: ready after 4 bring-ups (188 s), 7.7 minutes
of drone signal at about 8970 video lines per second, capture coverage about 83 % while the drone was on, foreign
records 0.0 % in every second, `RESTORED` at the end. A second run of 20 minutes armed after 3 bring-ups.

## What changed in v0.2 (11 December 2026, still in v0.3)

- **RX gain index 0 at start.** `rx_gain.py` writes the receiver gain (chip register r25) from DJI's 22 down to 0
  on both receiver chips: the gain table, the current-gain copies, the radio's own gain templates and the live
  chips. It reads the value back from both chips and shows no picture unless both read 0. At stop, on Ctrl-C and on
  any error it writes DJI's values back while our mode still runs and reads 22 on both chips. Once DJI's digital
  mode is back, DJI's own automatic gain changes the live gain by itself (it read 6, 8, 22 and 40 within seconds),
  so the final check is that DJI's gain table is stock and none of our gain values is left in the radio;
  `RESTORED` needs that. A power cycle also brings everything back. `--gain N` (0..13) or `--gain stock` (nothing written) are there for tests.
- **Decoder r12**: r11 plus line and frame filters (`hlp=1 vlp=1`) and a mask for the foreign window of the old
  ring (`fmask=1` with `--ring old`; on ring C it is off).
- Measured with the drone 3-5 m away (window 6, 24 s each): stock gain 16.7 % noisy lines, 280 horizontal re-locks,
  18 frame re-locks, noise on screen; gain 0: **0.4 % noisy lines (884 of 224208), 50 / 0 re-locks, a clean scene**.
- Measured on my standard stand (drone 30-50 cm away, camera on a laptop screen; window 7): stock gain 26.5 %
  noisy lines and no test chart found; gain 0: **0.8 % noisy (1723 of 223417), the test chart found in 7 of 7
  frames**.

These are the runs of the lead scripts with the same daemon, options and gain writes. The v0.2 package then ran
live with the drone on 11 December: the gain was set to 0 and read back 0/0, the run showed 8700-9400 lines per
second, and the restore was clean. That run showed the rolling wave that v0.3 fixes.

## v0.1 release check, 10 December 2026 (for comparison)

I ran the v0.1 package, unchanged, with `bash analog_start.sh --minutes 3` on my goggles (12:11-12:17), drone camera
NTSC, transmitter at minimum power:

- Firmware check passed (the 8 radio firmware images match 01.00.1400). Mute-lock applied 5 of 5 words.
- The first radio bring-up armed GOOD (capture coverage 93.6 %), so no second bring-up was needed.
- Scan of 68 channels: the strongest was O7 5582 MHz at -37 dBm, but it carried **no video** (0 lines in 3 s). The
  script went on to the next one, R1 5658 MHz at -38 dBm: 22436 video lines in 3 s, and tuned there. The strongest
  channel is not always your camera, so the script tries up to the 3 strongest and takes the first that has video.
- Live for 3 minutes on R1, 178 status lines: 6956 video lines per second on average (lowest second 4176,
  highest 9994; NTSC sends about 15734), the radio was heard 100 % of every second, capture coverage 93.5 % on
  average (92.8-94.1 % for 9 of 10 seconds; it dips at the start of a 2-minute piece).
- The picture was in the right eyepiece (the v0.1 notes said left by mistake) and the GoPro there filmed it (the
  picture above): noisy, but there.
- Restore was clean: receiver words back to STOCK, our video plane off, DJI's `dji_glasses` process the same one
  as before, no new crash dumps. It printed `RESTORED`.

The earlier drone run on 10 December (the build this release copies, 30 seconds on R1) measured 9377 video lines
per second on average, listen 100 % and coverage 92.8 %. The `--dry` run prints those numbers, because its replies
are copied from that session.

## Current limits (honest list)

- **The latency is not proven yet.** On 11 December (window 7, 436 screen flashes in 120 s) a response shows
  35-55 ms after the flash (median about 48 ms), but the probe caught it on only 19 % of the flashes and our test
  needs 25 %, so this is not a measurement yet. That was the v0.2 path. The whole-field writer of v0.3 adds about 5 ms
  (PC model), and the v0.3 path has not been measured. The target now is 30-50 ms; the project goal is 20 ms or less.
- **Fat and thin bars flash now and then**, at different places. In them I seem to see a mirrored piece of the
  picture from another part of the frame. Help wanted: [the open tasks (#28)](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).
- **Part of the radio's samples is not captured:** ring C coverage was about 93 % without the drone and about 83 %
  while its signal was on.
- **Range: gain 0 is tuned for a drone within a few metres.** Far away the signal is weaker and gain 0 may be too
  low. If the picture gets noisy or drops at a distance, try a higher index (`--gain 3`, `--gain 6`, ... up to 13;
  12 is DJI's own value) and tell me what worked. An automatic gain is planned.
- **Antennas:** the script uses both receive antennas and takes the better one each second. On my stand the second
  one (antenna B) carried 68-92 % of the lines and was the better one; forcing A alone gave 4.7 % noisy lines.
- **The strongest channel may carry no video.** Another transmitter or signal nearby can be stronger than
  your camera. The script checks up to the 3 strongest channels for video lines and takes the first
  that has them; if none does, it stops with `NO VIDEO`. Then use `--channel` or `--freq` with your camera's
  channel.
- **The arm lottery.** After each radio bring-up the capture lands in a good or a bad state at random. The start
  script checks this after every bring-up (good: coverage 88 % or more and fewer than 1000 tracker rejects), prints
  one line per bad try with the time so far, and tries up to 6 bring-ups (about 45 s each; it usually arms within
  4). If all 6 are bad, it stops and restores: start again (power the goggles off and on if it repeats). Starting
  with the drone already powered may make the worst state more likely (seen 2 times of 2, not proven): start analog
  first, then power the drone.
  [#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)
- **Right eyepiece only** (display VOP 0), see above.
- **NTSC works; PAL is not shown with this build.** On 9 December the decoder locked a PAL camera as NTSC. Set your
  camera to NTSC for now.
- **The picture blinks once every 2 minutes** for about a second: the live run restarts in 2-minute pieces, the
  length I have tested (`--chunk` changes it).
- One goggles unit, one firmware, one PC have been tested: the list below is what I know works, nothing more.

## Requirements

- **DJI Goggles 3 with firmware 01.00.1400 only.** The script refuses anything else: Shramko Goggles Link reports
  the firmware when it turns service mode on, and the script compares the goggles' radio firmware images with the
  ones of 01.00.1400 (`fw/sparrow2_01.00.1400.sha256`). Do not update to a newer firmware if you want to try this.
- [Shramko Goggles Link 1.6.6](https://github.com/AndriiShramko/shramko-goggles-link) for Windows
  (`ShramkoGogglesLink-Setup-1.6.6.exe`, in your Downloads folder or set `ANALOG_GGL_SETUP`). It turns on the
  goggles' service mode (USB debugging) until power-off.
- A Windows 10/11 PC with [Git for Windows](https://git-scm.com/download/win) (Git Bash), Python 3.8 or newer on
  PATH (`python --version`), and Android platform-tools (`adb`; on PATH or set `ANALOG_ADB` to `adb.exe`).
- A USB-C cable between the goggles and the PC (a data cable).
- An analog 5.8 GHz camera and video transmitter on one of the 68 channels in `analog_start.sh` (A, B, E, F, R and
  more), set to the **lowest power**.

## Safety

- Everything the start script changes on the running goggles is in memory: the radio hook lives in the radio
  chip's RAM, SELinux is switched to permissive by one byte in kernel memory, the video plane is released when our
  program ends. **Nothing is written to /system, /vendor, the bootloader or the radio's calibration.** A power
  cycle of the goggles returns everything to stock.
- The script copies its programs to `/data/local/tmp/odji/` and `/data/local/tmp/die_probe` on the goggles. These
  files stay there after a power cycle, do nothing on their own, and you can delete them:
  `adb shell rm -rf /data/local/tmp/odji /data/local/tmp/die_probe /data/local/tmp/s2_ap_hook.bin /data/local/tmp/s2_usb3_ctl`
- On Ctrl-C, on any error and at the end, the script always restores: it stops our programs, does a plain radio
  bring-up (the receiver words go back to STOCK), gives the radio back to DJI's digital mode, and checks that the
  video plane is off. It prints `RESTORED` when all of that read back right. Service mode and permissive SELinux
  stay until you switch the goggles off.
- **Bench and research only. Never in flight**, never as your only view of a drone. The picture can freeze, tear
  or drop without warning.
- This is an independent, unofficial project, not made or supported by DJI. Using any goggles modification can
  affect your warranty. The risk is yours. If something goes wrong, power the goggles off and on; that has
  restored them every time so far.

## Start, step by step

1. Unzip the release into a folder (for example `C:\analog-v0.3`). Open Git Bash in that folder.
2. Check the PC side without goggles: `bash analog_start.sh --dry`. It prints every command it would send and
   answers with real goggles output from 10 and 11 December; it must end with `RESTORED`.
3. Switch the goggles on and wait until DJI's screen is up (about a minute). Connect them to the PC by USB.
4. Have the camera and video transmitter ready, lowest power, set to NTSC, still switched off. With `--channel` power
   them when the script says `== LIVE`; without it, when it says `radio ready` (the scan needs the signal).
5. Run `bash analog_start.sh` (or `bash analog_start.sh --channel R1` to skip the scan, or `--freq 5658`).
   - If the goggles are not in service mode yet, Shramko Goggles Link turns it on; follow its window if it asks.
   - Then about 2-7 minutes: SELinux step, firmware check, up to 6 radio bring-ups (about 45 s each), the channel
     scan (about 35 s), tuning, then the RX gain (a few seconds; it must print `read-back CH0 0 CH1 0 OK`).
6. When it prints `== LIVE`, put the goggles on and look with the right eye. One status line per second:
   `12:00:01 live R1 5658 MHz | std NTSC | lines/s 13245 | rows 92.1 % | listen 100.0 % | coverage 93.4 % | foreign 0.0 % | antenna B`
   On ring C, `foreign` must stay 0.0 %. If it is above 0, the script prints a `!!!` line: the old ring is being
   read and the wave will be back. Stop, and report it.
7. Press **Ctrl-C** to stop. Wait for `RESTORED` (about a minute). Do not unplug before it.

`bash analog_start.sh --minutes 3` stops by itself after 3 minutes. `bash analog_start.sh --gain 3` starts with a
higher receiver gain (0..13, default 0; `--gain stock` writes nothing). `--ring old` and `--writer front` bring
back the v0.2 path for a comparison. `bash analog_start.sh --help` lists the options. At the end the summary must say `RX gain stock (DJI mode: LUT stock, our gain templates 0; ...)` and `RESTORED`;
the live gain numbers in that line belong to DJI's automatic gain and change from run to run.

## Stop and restore by hand

If the window was closed, the PC slept or the cable was pulled while the picture ran: reconnect and run
`bash analog_stop.sh`. It does the same restore as the end of the start script. Or switch the goggles off and on.

## Report your result

Open an issue at <https://github.com/AndriiShramko/shramko-analog-fpv-link/issues> titled
`v0.3 result: <camera> <NTSC/PAL> <channel> <gain>` with:

- the file `summary.txt` from the output folder (the script prints its path at the end; default
  `~/shramko-analog-runs/<date-time>/`),
- about 10 of the status lines,
- which eyepiece showed the picture (on mine it is the right one), the camera and transmitter model and power,
  the distance, and the `--gain` you used (if you tried several: which one looked best at which distance),
- a photo or a short video through the eyepiece if you can.

The summary has no serial numbers. Check anything else you attach for serials and personal data before you post
it (see [SECURITY.md](../../SECURITY.md)).

Want to help beyond a report? The [contributor guide](../../docs/contribute/README.md) has tasks for every level.

## What is in this folder

| Path | What |
|---|---|
| `analog_start.sh`, `analog_stop.sh`, `analog_common.sh` | the start and stop scripts (Git Bash) |
| `rx_gain.py` | sets and restores the receiver gain through the control program (Python, runs on the PC) |
| `bin/` | the goggles programs: receiver daemon r12, control programs `b13` (with hook r13) and `b9` (with hook r9), video writer, die_probe |
| `bringup/` | the radio bring-up (Python, runs on the PC) and its hooks: `r13` (ring C) for the start, `r9` for the restore and `--ring old`, `r8b` only to recover a lost radio |
| `fw/sparrow2_01.00.1400.sha256` | radio firmware images of 01.00.1400, the firmware check |
| `dry/` | real goggles replies from 10 and 11 December for `--dry` |
| `source/` | the complete source of every program in `bin/` and `bringup/`, and `rebuild.sh` to build them again |
| `NOTICE.md`, `LICENSES/`, `THIRD_PARTY.md` | which licence each file is under, the licence texts and the notices we keep |
| `SHA256SUMS.txt` | the hash of every file; the start script refuses to run when a program or the bring-up differs |

The programs in `bin/` and `bringup/` are copies of the exact files that ran on the goggles. The daemon r12,
the control program b9 and the hook r9 ran with the drone (10 and 11 December). The hook r13, the control program b13
and the writer `366476f0` ran live with the drone on 11 December.
Their SHA-256: daemon r12 `3fb90f6d...`, control program b13 `79c23d38...`, control program b9 `411790f7...`, writer
`366476f0...`, hook r13 `3e8b6c1b...`, hook r9 `de231250...`, hook r8b `a7bf7ef1...`, bring-up script `45ab2e88...`
(full values in `SHA256SUMS.txt`). Their source is in `source/`: `bash source/rebuild.sh` (zig 0.17.1) builds the
daemon, both control programs, the writer and the three hooks from it and compares them with `SHA256SUMS.txt`; on my
build PC all seven came out byte-equal. `bringup/s2_usb3_ctl` and
`die_probe` are OpenDJI programs built from unchanged OpenDJI source, which is in `source/` too.

## Credits

- [OpenDJI](https://github.com/LAP87/OpenDJI) (MIT): the base of the radio path. The Sparrow2 radio hook, the
  receiver daemon, the control program, `die_probe` and the bring-up scripts grew out of its `sdr/` stack.
  Copyright (c) 2026 LAP87; MIT licence, full text in `LICENSES/OpenDJI-MIT.txt`.
- natartos and grom-labs, toolya (AGPL-3.0): the display method of the video writer (`sdr_plane_out`) is ported
  from their eyepiece bridge (natartos, Copyright (c) 2026 grom-labs, `LICENSES/natartos-NOTICE.txt`).
  Attribution: toolya — https://toolya.dev
- [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) (AGPL-3.0-or-later): service mode
  and the SELinux procedure.
- [AnalG3N](https://github.com/0x796935/AnalG3N) (MIT, Copyright (c) 2026 LAP87, at their commit `0df2675`): the
  receiver gain method in `rx_gain.py` (gain table, current-gain
  copies, gain templates of the radio's SPI sequencer, live SPI writes) is re-implemented from their
  `sdr/s2_ap_hook.c`. Thanks to the AnalG3N authors; their code builds on OpenDJI too.
- The full list of projects we learned from is in `THIRD_PARTY.md` (a copy of the repository's
  [THIRD_PARTY.md](../../THIRD_PARTY.md)); the licence of every file in this release is in `NOTICE.md`.

DJI is a trademark of its owner. This project is independent and unofficial. Licence: AGPL-3.0-or-later.

Andrii Shramko
