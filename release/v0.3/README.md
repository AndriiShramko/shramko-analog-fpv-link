# Shramko Analog FPV Link v0.2.0-alpha: analog FPV picture on DJI Goggles 3

This release puts the picture of an ordinary analog 5.8 GHz FPV camera and video transmitter on the screen of DJI
Goggles 3, using only the goggles' own radio. No extra receiver, no hardware change. v0.2 is the first build with a
**clean picture**: v0.1 was noisy because the goggles' receiver was overloaded. v0.2 turns the receiver gain down
(gain index 0) at start and puts DJI's value back at stop, and it uses the newer decoder r12 with its filters on.

It is an alpha for the bench. **Do not fly with it.** The latency is not proven yet, and it can stop at any moment.

## What you see

- The drone camera's picture inside the goggles, in the **right eyepiece** only (display VOP 0; on my unit it is the
  eyepiece by the edge with the green sticker). The
  v0.1 notes said "left eyepiece": that was wrong, it was the right one then too.
- At gain 0, on my stand and with the drone 3-5 m away: a clean picture. The room scene, the crosshair and the
  drone's on-screen text (DISARMED, temperature, battery) are sharp; under 1 % of the lines are noisy.
- A narrow band of white and black stripes on the right edge of the picture. It is a fixed row scale that we use
  when we film the eyepiece with a camera to measure. It is part of this build.
- DJI's own menu layer may stay on top of the picture.

![v0.1 through the eyepiece (stock gain, noisy): 12 frames from 60 s of video, drone on R1 5658 MHz, NTSC](../../docs/journal/img/2026-12-10-release-v0.1-left-eyepiece.jpg)

v0.1 for comparison (stock receiver gain): 12 frames from one minute, filmed with a GoPro through the eyepiece (the
file name says "left"; it was the right eyepiece). A v0.2 picture from the release check will be added here.

More pictures from the bench, filmed through the eyepiece with a GoPro:

- [First drone picture on the goggles (drone window 1, 9 December)](../../docs/journal/img/2026-12-09-drone-window-1-sheet.jpg):
  the drone camera's on-screen display (disarmed, 4.08 V, crosshair).
- [Our test picture through the whole chain](../../docs/journal/img/2026-12-09-chain-front-buffer-gopro.jpg).
- The full story is in the journal: [9 December](../../docs/journal/2026-12-09-goggles3-hardware-day.md),
  [night to 10 December](../../docs/journal/2026-12-10-goggles3-night.md).

## What changed in v0.2, and the numbers behind it (11 December 2026)

- **RX gain index 0 at start.** `rx_gain.py` writes the receiver gain (chip register r25) from DJI's 22 down to 0
  on both receiver chips: the gain table, the current-gain copies, the radio's own gain templates and the live
  chips. It reads the value back from both chips and shows no picture unless both read 0. At stop, on Ctrl-C and on
  any error it writes DJI's values back while our mode still runs and reads 22 on both chips. Once DJI's digital
  mode is back, DJI's own automatic gain changes the live gain by itself (it read 6, 8, 22 and 40 within seconds),
  so the final check is that DJI's gain table is stock and none of our gain values is left in the radio;
  `RESTORED` needs that. A power cycle also brings everything back. `--gain N` (0..13) or `--gain stock` (nothing written) are there for tests.
- **Decoder r12** with `fmask=1 hlp=1 vlp=1`: r11 plus a mask for a foreign window in the capture ring, and line
  and frame filters.
- Measured with the drone 3-5 m away (window 6, 24 s each): stock gain 16.7 % noisy lines, 280 horizontal re-locks,
  18 frame re-locks, noise on screen; gain 0: **0.4 % noisy lines (884 of 224208), 50 / 0 re-locks, a clean scene**.
- Measured on my standard stand (drone 30-50 cm away, camera on a laptop screen; window 7): stock gain 26.5 %
  noisy lines and no test chart found; gain 0: **0.8 % noisy (1723 of 223417), the test chart found in 7 of 7
  frames**.

These are the runs of the lead scripts with the same daemon, options and gain writes. The v0.2 package itself has
not had its own release check with the drone yet; its result will be added here.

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
  needs 25 %, so this is not a measurement yet. The v0.2 target is 30-50 ms; the project goal is 20 ms or less.
- **Range: gain 0 is tuned for a drone within a few metres.** Far away the signal is weaker and gain 0 may be too
  low. If the picture gets noisy or drops at a distance, try a higher index (`--gain 3`, `--gain 6`, ... up to 13;
  12 is DJI's own value) and tell me what worked. An automatic gain is planned.
- **Antennas:** the script uses both receive antennas and takes the better one each second. On my stand the second
  one (antenna B) carried 68-92 % of the lines and was the better one; forcing A alone gave 4.7 % noisy lines.
- **The strongest channel may carry no video.** Another transmitter or signal nearby can be stronger than
  your camera. The script checks up to the 3 strongest channels for video lines and takes the first
  that has them; if none does, it stops with `NO VIDEO`. Then use `--channel` or `--freq` with your camera's
  channel.
- **The arm lottery.** After each radio bring-up the capture lands in a good or a bad state at random. On 10
  December it was bad, bad, good. The start script checks this and tries up to 3 bring-ups. When all 3 are bad it
  still starts, with a warning, and the picture loses many more lines: stop and start again.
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

1. Unzip the release into a folder (for example `C:\analog-v0.2`). Open Git Bash in that folder.
2. Check the PC side without goggles: `bash analog_start.sh --dry`. It prints every command it would send and
   answers with real output from 10 December; it must end with `RESTORED`.
3. Switch the goggles on and wait until DJI's screen is up (about a minute). Connect them to the PC by USB.
4. Switch the camera and video transmitter on, lowest power, set to NTSC.
5. Run `bash analog_start.sh` (or `bash analog_start.sh --channel R1` to skip the scan, or `--freq 5658`).
   - If the goggles are not in service mode yet, Shramko Goggles Link turns it on; follow its window if it asks.
   - Then about 2-5 minutes: SELinux step, firmware check, up to 3 radio bring-ups (about 40 s each), the channel
     scan (about 35 s), tuning, then the RX gain (a few seconds; it must print `read-back CH0 0 CH1 0 OK`).
6. When it prints `== LIVE`, put the goggles on and look with the right eye. One status line per second:
   `12:00:01 live R1 5658 MHz | std NTSC | lines/s 9324 | listen 100.0 % | coverage 92.4 % | antenna B`
7. Press **Ctrl-C** to stop. Wait for `RESTORED` (about a minute). Do not unplug before it.

`bash analog_start.sh --minutes 3` stops by itself after 3 minutes. `bash analog_start.sh --gain 3` starts with a
higher receiver gain (0..13, default 0; `--gain stock` writes nothing). `bash analog_start.sh --help` lists the
options. At the end the summary must say `RX gain stock (DJI mode: LUT stock, our gain templates 0; ...)` and `RESTORED`;
the live gain numbers in that line belong to DJI's automatic gain and change from run to run.

## Stop and restore by hand

If the window was closed, the PC slept or the cable was pulled while the picture ran: reconnect and run
`bash analog_stop.sh`. It does the same restore as the end of the start script. Or switch the goggles off and on.

## Report your result

Open an issue at <https://github.com/AndriiShramko/shramko-analog-fpv-link/issues> titled
`v0.2 result: <camera> <NTSC/PAL> <channel> <gain>` with:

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
| `bin/` | the goggles programs of the 10 December build: receiver daemon, control program, video writer, die_probe |
| `bringup/` | the radio bring-up (Python, runs on the PC) and its two hooks: `r9` for every bring-up, `r8b` only to recover a lost radio |
| `fw/sparrow2_01.00.1400.sha256` | radio firmware images of 01.00.1400, the firmware check |
| `dry/` | real replies from 10 December for `--dry` |
| `source/` | the complete source of every program in `bin/` and `bringup/`, and `rebuild.sh` to build them again |
| `NOTICE.md`, `LICENSES/`, `THIRD_PARTY.md` | which licence each file is under, the licence texts and the notices we keep |
| `SHA256SUMS.txt` | the hash of every file; the start script refuses to run when a program or the bring-up differs |

The programs in `bin/` and `bringup/` are copies of the exact files that ran with the drone (the daemon r12 on 10
and 11 December, the rest on 10 December). Their SHA-256: daemon r12 `3fb90f6d...`, control program `411790f7...`, writer `850f3490...`, hook r9 `de231250...`, hook r8b
`a7bf7ef1...`, bring-up script `45ab2e88...` (full values in `SHA256SUMS.txt`). Their source is in `source/`:
`bash source/rebuild.sh` (zig 0.17.1) builds the daemon, the control program, the writer and both hooks from it and
compares them with `SHA256SUMS.txt`; on my build PC all five came out byte-equal. `bringup/s2_usb3_ctl` and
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
