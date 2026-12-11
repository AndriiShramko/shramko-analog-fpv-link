# v0.2.0-alpha: a clean analog picture on DJI Goggles 3 (bench only) - DRAFT

v0.1 showed an analog FPV camera on DJI Goggles 3 through the goggles' own radio, but the picture was noise and
sparkle. The cause turned out to be simple: the goggles' receiver was overloaded. v0.2 turns the receiver gain down
at start and puts DJI's value back at stop. With that, and the newer decoder, the picture is clean on my bench.

**Bench and research only. Never in flight.**

## What changed

- **Receiver gain 0 = the clean picture.** At start the script sets the RX gain index to 0 (chip register r25 from
  DJI's 22 to 0) on both receiver chips, reads it back, and shows no picture unless both chips read 0. At stop, on
  Ctrl-C and on any error it writes DJI's values back while our mode still runs and reads 22 on both chips. Back in
  DJI's digital mode, DJI's own automatic gain moves the live gain by itself, so the final check is DJI's gain table
  and that none of our gain values is left; the run only says `RESTORED` when that holds. A power cycle of the
  goggles also undoes everything. `--gain N` (0..13) and `--gain stock` are
  there for tests and for longer range.
- **Decoder r12** with its filters on (`fmask=1 hlp=1 vlp=1`): it masks a foreign window in the capture ring and
  filters line and frame sync.
- **Right eyepiece.** The picture is in the RIGHT eyepiece (display VOP 0). The v0.1 notes said left: that was a
  mistake.

## Measured, 11 December 2026

Drone 3-5 m away, camera on the room (24 s each, same decoder):

| | stock gain (22) | gain index 0 |
|---|---|---|
| Noisy lines | 16.7 % (32443 of 194571) | **0.4 % (884 of 224208)** |
| Horizontal / frame re-locks | 280 / 18 | **50 / 0** |
| On screen | noise, the drone's text barely readable | **a clean scene**: crosshair, DISARMED, temperature, battery |

My standard stand (drone 30-50 cm away, its camera on a laptop screen with a test chart):

| | stock gain (22) | gain index 0 |
|---|---|---|
| Noisy lines | 26.5 % (36058 of 136012) | **0.8 % (1723 of 223417)** |
| Test chart found | no | **7 of 7 frames** |

These runs used the lead scripts with the same daemon, options and gain writes as this package. The release check
of this package itself with the drone is still to come; its numbers and a picture will go here.

## Known limits

- **The latency is not proven yet.** In a 120 s flash test (436 flashes) a response shows 35-55 ms after the flash,
  median about 48 ms, but the probe caught it on only 19 % of the flashes and the test needs 25 %. So: likely in
  the 30-50 ms range of the v0.2 goal, not measured. Lower latency comes after this release.
- **Range.** Gain 0 was tested up to 5 m. Far away the signal is weaker and a higher gain may be needed: try
  `--gain 3`, `--gain 6` and up (12 is DJI's value) and report what worked. An automatic gain is planned.
- **Antennas.** The script uses both receive antennas and takes the better one each second. On my stand antenna B
  was the better one (68-92 % of the lines); antenna A alone gave 4.7 % noisy lines.
- NTSC only (set the camera to NTSC); the picture blinks for about a second every 2 minutes (the live run restarts
  in pieces); the strongest channel may carry no video (the script tries the 3 strongest; or use `--channel`).
- DJI Goggles 3 with firmware 01.00.1400 only; one unit and one PC tested.

## You need

DJI Goggles 3 on firmware 01.00.1400, Shramko Goggles Link 1.6.6 (service mode), a Windows PC with Git Bash,
Python 3 and adb, a USB-C data cable, an analog camera and transmitter at the lowest power.

## Get started

Download `analog-v0.2.0-alpha.zip`, unzip, open Git Bash in the folder, run `bash analog_start.sh --dry`, then
`bash analog_start.sh`. Ctrl-C stops and restores. Step by step, safety and how to report your result:
`README.md` in the zip, also on GitHub:
[release/v0.2/README.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/release/v0.2/README.md).

Please report every try, good or bad, as an
[issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) with your `summary.txt`, a few status
lines and the `--gain` you used.

## Files

- `analog-v0.2.0-alpha.zip`, SHA-256: (filled in at publishing). Every file inside is listed with its SHA-256 in
  `SHA256SUMS.txt`; the start script refuses to run when a program, the bring-up or `rx_gain.py` differs. The
  complete source of every program is in the zip (`source/`, with `source/rebuild.sh`); licences and notices are in
  `NOTICE.md` and `LICENSES/`. The zip is reproducible: `python release/build_zip_v0.2.py <folder>` in the
  repository builds the same bytes.

Credits: OpenDJI (MIT, Copyright (c) 2026 LAP87), AnalG3N (MIT, the receiver gain method), natartos (AGPL-3.0,
Copyright (c) 2026 grom-labs) and toolya (AGPL-3.0, toolya — https://toolya.dev), Shramko Goggles Link. DJI is a
trademark of its owner; this project is independent and unofficial. Licence: AGPL-3.0-or-later.
