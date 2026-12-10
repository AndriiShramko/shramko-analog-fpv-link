# v0.1.0-alpha: analog video on DJI Goggles 3 with its own radio (bench only)

This is the first build you can try: an ordinary analog 5.8 GHz FPV camera and transmitter, shown on the screen
of DJI Goggles 3 through the goggles' own radio. No extra receiver, no hardware change. The goggles get the
video and you see it. The picture shows in one eyepiece: the right one as worn, per our recordings; if you see
nothing, look with the other eye. The picture is noisy and the latency is not measured yet: this is what
works today, published so that you can try it.

**Bench and research only. Never in flight.**

![The eyepiece during the release check: 12 frames from 60 s of video, drone on R1 5658 MHz, NTSC](https://github.com/AndriiShramko/shramko-analog-fpv-link/raw/main/docs/journal/img/2026-12-10-release-v0.1-left-eyepiece.jpg)

The release check through the eyepiece, filmed with a GoPro (12 frames from one minute; the video is attached
below as `release_eyepiece_60s_small.mp4`).

## Release check, 10 December 2026

I ran this package, unchanged, with `bash analog_start.sh --minutes 3` on my goggles, drone camera NTSC,
transmitter at minimum power:

- Firmware check passed (01.00.1400), mute-lock applied 5 of 5 words, the first radio bring-up armed GOOD
  (coverage 93.6 %).
- Scan of 68 channels: the strongest, O7 5582 MHz at -37 dBm, carried no video (0 lines in 3 s). The script went
  on to R1 5658 MHz at -38 dBm (22436 video lines in 3 s) and tuned there.
- Live 3 minutes on R1, 178 status lines: 6956 video lines per second on average (lowest second 4176, highest
  9994; NTSC sends about 15734), the radio heard 100 % of every second, capture coverage 93.5 % on average.
- Picture in the right eyepiece as worn (display VOP 0): heavy coloured sparkle and torn lines, the
  drone's on-screen text (DISARMED) readable.
- Restore clean: receiver words back to STOCK, our video plane off, DJI's `dji_glasses` the same process, no new
  crash dumps, `RESTORED`.

## What works

- Analog NTSC picture from a real drone camera on the goggles' screen, in one eyepiece.
- Channel scan over 68 channels; the script tries up to the 3 strongest and takes the first that carries video,
  or a fixed channel (`--channel R1`, `--freq 5658`).
- A restore on every exit, Ctrl-C and error (plain radio bring-up, DJI digital mode back, video plane off), and a
  separate stop script. A power cycle of the goggles undoes everything.
- A `--dry` mode that runs the whole script without goggles, answering with real output from a drone session.

## Limits

- **Latency is not measured yet.** My model estimate is about 25-31 ms on average with a p95 of about 45-70 ms.
  That is an estimate, not a measurement. The goal of the project is 20 ms or less.
- **Noisy picture:** about half of the lines are lost before they reach the screen, so you see sparkle, torn and
  doubled lines.
- The strongest channel may carry no video; if none of the 3 strongest has video the script stops with
  `NO VIDEO`: use `--channel` or `--freq`.
- After a radio bring-up the capture is good or bad at random; the script tries up to 3 bring-ups.
- One eyepiece: the right one as worn, per our recordings; if you see nothing, look with the other eye. PAL is not shown with this build: set the camera to NTSC.
- DJI Goggles 3 with firmware 01.00.1400 only; one unit and one PC tested.

## You need

DJI Goggles 3 on firmware 01.00.1400, Shramko Goggles Link 1.6.6 (service mode), a Windows PC with Git Bash,
Python 3 and adb, a USB-C data cable, an analog camera and transmitter at the lowest power.

## Get started

Download `analog-v0.1.0-alpha.zip`, unzip, open Git Bash in the folder, run `bash analog_start.sh --dry`, then
`bash analog_start.sh`. Ctrl-C stops and restores. Step by step, safety and how to report your result:
`README.md` in the zip, also on GitHub:
[release/v0.1/README.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/release/v0.1/README.md).

Please report every try, good or bad, as an
[issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) with your `summary.txt` and a few status
lines. Your reports decide what we fix next. Want to do more? The
[contributor guide](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/contribute/README.md)
has tasks for every level.

## Files

- `analog-v0.1.0-alpha.zip`, SHA-256:
  `a42728d115e4d6c1af9dc5255cf19ac42cd11c92bc3423b15834bbd88a46ef92`.
  Every file inside is listed with its SHA-256 in `SHA256SUMS.txt`; the start script refuses to run when a
  program differs. The complete source of every program is in the zip (`source/`, with `source/rebuild.sh` that
  rebuilds them and checks the hashes); licences and notices are in `NOTICE.md` and `LICENSES/`. The zip is
  reproducible: `python release/build_zip_v0.1.py <folder>` in the repository builds the same bytes.
- `release_eyepiece_60s_small.mp4`: one minute through the eyepiece during the release check.
- `release_sheet.jpg`: 12 frames from that minute.

Credits: OpenDJI (MIT, Copyright (c) 2026 LAP87), natartos (AGPL-3.0, Copyright (c) 2026 grom-labs) and toolya
(AGPL-3.0, toolya — https://toolya.dev), Shramko Goggles Link. DJI is a trademark of its owner; this project is
independent and unofficial. Licence: AGPL-3.0-or-later.
