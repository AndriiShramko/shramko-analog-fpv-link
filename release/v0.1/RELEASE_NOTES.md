# v0.1.0-alpha: first analog FPV picture on DJI Goggles 3 (bench only)

This is the first build you can try: an ordinary analog 5.8 GHz FPV camera and transmitter, shown on the screen
of DJI Goggles 3 through the goggles' own radio. No extra receiver, no hardware change. It is the exact build that
showed a real drone camera on my goggles on 10 December 2026.

**Bench and research only. Never in flight.**

## What works

- Analog NTSC picture from a real drone camera on the goggles' screen, in one eyepiece (display VOP 0).
- Channel scan over 68 channels and tuning to the strongest one, or a fixed channel (`--channel R1`, `--freq 5658`).
- 10 December, drone on R1 at minimum power, 30 s: 9377 video lines per second on average, the radio was heard
  100 % of the time, capture coverage 92.8 %.
- A restore on every exit, Ctrl-C and error (plain radio bring-up, DJI digital mode back, video plane off), and a
  separate stop script. A power cycle of the goggles undoes everything.
- A `--dry` mode that runs the whole script without goggles, answering with real output from that session.

## Limits

- Latency is not measured yet. Model estimate: about 25-31 ms on average, p95 about 45-70 ms.
- Sparkle and torn lines: about 4 of 10 lines are lost.
- After a radio bring-up the capture is good or bad at random; the script tries up to 3 bring-ups.
- One eyepiece only. PAL is not shown with this build: set the camera to NTSC.
- DJI Goggles 3 with firmware 01.00.1400 only; one unit and one PC tested.

## You need

DJI Goggles 3 on firmware 01.00.1400, Shramko Goggles Link 1.6.6 (service mode), a Windows PC with Git Bash,
Python 3 and adb, a USB-C data cable, an analog camera and transmitter at the lowest power.

## Get started

Unzip, open Git Bash in the folder, run `bash analog_start.sh --dry`, then `bash analog_start.sh`. Ctrl-C stops
and restores. Step by step, safety and how to report your result: `README.md` in the zip
(`release/v0.1/README.md` in the repository).

Please report every try, good or bad, as an issue with your `summary.txt` and a few status lines. Your reports
decide what we fix next.

## Files

`analog-v0.1.0-alpha.zip`, SHA-256: `<filled in when the zip is attached>`. Every file inside is listed with its
SHA-256 in `SHA256SUMS.txt`; the start script refuses to run when a program differs. The complete source of every
program is in the zip (`source/`, with `source/rebuild.sh` that rebuilds them and checks the hashes); licences and
notices are in `NOTICE.md` and `LICENSES/`.

Credits: OpenDJI (MIT, Copyright (c) 2026 LAP87), natartos (AGPL-3.0, Copyright (c) 2026 grom-labs) and toolya
(AGPL-3.0, toolya — https://toolya.dev), Shramko Goggles Link. DJI is a trademark of its owner; this project is
independent and unofficial. Licence: AGPL-3.0-or-later.
