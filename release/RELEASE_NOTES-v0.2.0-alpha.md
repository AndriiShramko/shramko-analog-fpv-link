# v0.2.0-alpha: a clean analog picture on DJI Goggles 3 (bench only)

v0.1 showed an analog FPV camera on DJI Goggles 3 through the goggles' own radio, but the picture was noise and
sparkle. The cause turned out to be simple: the goggles' receiver was overloaded. v0.2 turns the receiver gain down
at start and puts DJI's value back at stop. With that, and the newer decoder, the picture is clean on my bench.

**What I see in the goggles with this build:** the picture is clean, but **black-and-white**, and when the drone
pans, **a wave of lines rolls from bottom to top** as the rows refresh in turn. It is not flyable yet.

**Bench and research only. Never in flight.** The latency is not proven yet.

![A drone camera looking at a test chart, received by DJI Goggles 3: a clean black-and-white picture with the drone readouts](https://github.com/AndriiShramko/shramko-analog-fpv-link/raw/main/docs/journal/img/2026-12-11-gain0-clean-frame.png)

*A still frame from the decoder's screen buffer (not photographed through the eyepiece): the drone camera looking
at a test chart on a laptop screen.*

> **Known issue (found 11 December 2026):** this version refuses to start right after the goggles were switched off
> and on (`REFUSED: dji_glasses not running 3 min after adb came up`), although they are fine. Use
> [v0.3.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha).

## What changed

- **Receiver gain 0 = the clean picture.** At start the script sets the RX gain index to 0 (chip register r25 from
  DJI's 22 to 0) on both receiver chips, reads it back, and shows no picture unless both chips read 0. At stop, on
  Ctrl-C and on any error it writes DJI's values back while our mode still runs and reads 22 on both chips. Back in
  DJI's digital mode, DJI's own automatic gain moves the live gain by itself, so the final check is DJI's gain table
  and that none of our gain values is left; the run only says `RESTORED` when that holds. A power cycle of the
  goggles also undoes everything. `--gain N` (0..13) and `--gain stock` are
  there for tests and for longer range.
- **Decoder r12** with three options on (`fmask=1 hlp=1 vlp=1`): `fmask` skips the part of the capture ring that
  the radio's own DMA writes into; `hlp` and `vlp` smooth the picture lightly along and across the lines.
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

These runs used my test scripts with the same daemon, options and gain writes as this package. The package itself
was started and stopped on the goggles without the drone on 11 December: gain set to 0 and read back, DJI's 22
restored, `RESTORED`. Then I ran the package with the drone: it started, the gain read back as set, 8700-9400 lines
per second reached the screen, I watched it through the goggles, and the stop ended with `RESTORED`.

Before and after, side by side: [the journal of that night](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/journal/2026-12-11-goggles3-clean-picture.md).

## How it works

Everything runs on the goggles; the PC only starts and stops it.

1. **Radio-core hook.** A small program loaded into the RAM of the goggles' own radio chip (Sparrow2, a Cortex-M7
   core). It keeps the radio tuned to your camera's channel and listening all the time, takes the raw samples of
   both antennas, turns them into the FM phase and sends it over the USB link inside the goggles to their Linux side.
2. **Daemon and decoder.** A program on the goggles' application processor. It reads those records, picks the
   better antenna, finds the NTSC line and field sync and builds the picture row by row.
3. **Writer.** It writes each row straight into the buffer the screen is showing, on the goggles' video layer
   (display VOP 0, plane 4), without DJI's interface or compositor in between. That is the right eyepiece.
4. **Receiver gain.** New in v0.2: a PC script sets the gain of the radio's two receiver chips before the picture
   starts and puts DJI's value back at the end.

## How the picture became clean

| Step (10-11 December) | What I saw | What it told me |
|---|---|---|
| v0.1 and window 4 | Noise, torn lines, lines missing for 25-60 ms about 10 times a second | The cause was not known |
| Replay of a recorded drone signal | Skipping the part of the capture ring the radio's DMA writes into cut noisy lines by 71 % (`fmask`) | One real cause, but not the main one |
| Window 5: raw I/Q samples with the drone close | Instead of running around a circle, the samples lay on a line | The phase, which carries FM video, was being destroyed in the receiver |
| Window 5: gain 9 | Noisy lines 27 % -> 18 %; the signal level did not drop | The right direction, not enough |
| Window 6: gain index 0, drone 3-5 m | Noisy lines 16.7 % -> **0.4 %**, frame re-locks 18 -> **0** | **The receiver was overloaded at DJI's gain** |
| Window 7: gain 0 on the close stand | Noisy lines **0.8 %**, test chart in 7 of 7 frames | It holds close up too |

![Raw I/Q samples: drone off, drone on and squashed onto a line, and how an FM signal should look](https://github.com/AndriiShramko/shramko-analog-fpv-link/raw/main/docs/journal/img/2026-12-11-iq-scatter-overload.png)

One thing I checked: at gain 0 the second antenna carried most of the lines, so part of the gain could have come from
the antenna. With antenna A alone at gain 0 there were 4.7 % noisy lines against 26.5 % with antenna A at stock gain,
so the gain is the main cause and the second antenna adds to it.

The gain method comes from [AnalG3N](https://github.com/0x796935/AnalG3N) (MIT-era code, commit `0df2675`). Thank you.

## Known limits

- **A rolling wave on movement.** When the camera moves you see a wave of lines going from bottom to top. The cause
  is found (mainly a hole in the captured signal that climbs the screen, plus a tear from writing into the frame on
  screen) and a fix is shown on the goggles with a replayed signal. **This release does not have the fix**, and the
  live check with a drone is still to come: [the journal](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/journal/2026-12-11-goggles3-clean-picture.md#the-rolling-wave-two-causes-found-the-same-night).
- **Black-and-white only.** Colour is not decoded yet.
- **Not every line arrives:** about 9300 video lines per second reach the screen, of the 15734 that NTSC sends.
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

The script looks for `ShramkoGogglesLink-Setup-1.6.6.exe` in your Downloads folder. With a newer installer, point
it there: `ANALOG_GGL_SETUP="<full path to the .exe>" bash analog_start.sh` (I tested with 1.6.6 only).

## Try it and test it

Download `analog-v0.2.0-alpha.zip` below, unzip it, open Git Bash in that folder:

```bash
bash analog_start.sh --dry
```

No goggles needed: it prints what it would do and must end with `RESTORED`. Then connect the goggles, switch your
camera on at the lowest power (NTSC) and run:

```bash
bash analog_start.sh
```

Look with your **right eye**. **Ctrl-C** stops and restores; wait for `RESTORED` before you unplug. Everything it
changes on the running goggles is volatile: switching them off and on undoes it. **Firmware 01.00.1400 only** (the
script refuses anything else; do not change your firmware for this). Full steps and safety:
[release/v0.2/README.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/release/v0.2/README.md).

**Report every try, good or bad,** with the
[v0.2 result form](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new?template=v0.2_result.md):
firmware, channel, distance, `--gain`, which eyepiece, photos, and the `summary.txt` from the run folder.

## What comes next, and how to help with your AI agent

First a steady picture (the wave on movement), then colour and a picture at any distance (an automatic gain, fewer
lost lines), then the latency: measure it, then bring it to **20 ms or less** from the camera lens to the eye. Many of these tasks need no goggles, only a PC and
recorded signals, and come with a ready prompt for Claude Code, Codex, Cursor or another agent:
[contributor guide](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/contribute/README.md), [task branches](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/contribute/TASKS.md),
[the plan](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/PLAN.md).

## Files

- `analog-v0.2.0-alpha.zip`, SHA-256 `730d6c1825954152ce41d3c55d84dfbf35f20b48efd64ff5004fdd1ae6c7b4a8`. Every file inside is listed with its SHA-256 in
  `SHA256SUMS.txt`; the start script refuses to run when a program, the bring-up or `rx_gain.py` differs. The
  complete source of every program is in the zip (`source/`, with `source/rebuild.sh`); licences and notices are in
  `NOTICE.md` and `LICENSES/`. The zip is reproducible: `python release/build_zip_v0.2.py <folder>` in the
  repository builds the same bytes at the tag `v0.2.0-alpha`.

Credits: OpenDJI (MIT, Copyright (c) 2026 LAP87), AnalG3N (MIT, the receiver gain method), natartos (AGPL-3.0,
Copyright (c) 2026 grom-labs) and toolya (AGPL-3.0, toolya — https://toolya.dev), Shramko Goggles Link. DJI is a
trademark of its owner; this project is independent and unofficial. Licence: AGPL-3.0-or-later.
