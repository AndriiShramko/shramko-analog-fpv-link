# v0.3.0-alpha: the rolling wave is gone, analog picture on DJI Goggles 3

![A bench frame through the right eyepiece at receiver gain 0: the drone camera's picture with its on-screen text, black and white](https://raw.githubusercontent.com/AndriiShramko/shramko-analog-fpv-link/main/docs/journal/img/2026-12-11-gain0-clean-frame.png)

*A bench frame at receiver gain 0, filmed through the eyepiece (11 December, black and white).*

v0.2 gave a clean analog picture on DJI Goggles 3 through the goggles' own radio. But on a pan a wave of lines climbed
the screen. v0.3 removes the two causes of that wave. On 11 December I ran it live on my stand with the drone, twice,
and found the picture flyable. Bars of interference still flash now and then.

**Alpha, for the bench. Do not fly with it yet:** the latency of this build is not measured, and the picture can drop
without warning.

> **Known issue (found 11 December 2026):** this version refuses to start right after the goggles were switched off
> and on (`REFUSED: dji_glasses not running 3 min after adb came up`), although they are fine. Use
> [v0.3.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha).

## What changed

- **Ring C instead of the old sample ring.** The old 16 ms capture ring has a 4 ms part that another part of the radio
  also writes. v0.2 skipped it, which left a 4 ms hole every 16 ms. A video field lasts 16.68 ms, so the hole climbed
  about 10.7 lines per field and carried a slab of older picture up the screen. The new radio hook r13 (`3e8b6c1b`)
  reads ring C, the 10.4 ms part that nothing else writes (daemon flags `336281729`, `fmask=0`).
- **Whole-field writer** (`sdr_plane_out --fsync`). Each field is drawn into a buffer the screen is not showing, and
  that buffer goes to the screen once row 109 of 240 is written. Before, the writer drew into the picture being shown,
  and the 100.08 Hz panel tore across the 59.94 Hz fields. The cost is about +5 ms of latency (PC model).
- **You can take those 5 ms back.** `bash analog_start.sh --writer front` removes them, with a somewhat worse
  picture: ring C stays, so the big wave does not come back, but the tear does (in the model, about 3 of 10 screen
  refreshes). No tear without the extra time is an open task: [#44](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/44).
- **A stricter start check.** The start tries up to 6 radio bring-ups and accepts one only when the capture coverage is
  88 % or more and the tracker rejects fewer than 1000 records (good states had at most 341, bad ones 7459 or more).
- `--ring old` together with `--writer front` brings back the whole v0.2 path for a comparison. The receiver gain (index 0 at start,
  DJI's values back at stop) and the restore are the same as in v0.2.

## Measured, 11 December 2026

**Live with the drone** (channel R1, gain 0, ring C, whole-field writer), first run of 15 minutes:

- the radio was ready after 4 bring-ups (188 s);
- 7.7 minutes of drone signal, about 8970 video lines per second (NTSC sends about 15734);
- capture coverage about 83 % while the drone was on;
- foreign records 0.0 % in every second;
- it ended `RESTORED`.

A second run of 20 minutes the same morning armed after 3 bring-ups.

**PC model** (a synthetic NTSC pan through the real decoder and the writer's own code, 600 panel refreshes):

| Ring / writer | Lines 2+ fields old | Refreshes with a tear | Bar break p95 | Mean line age at first show |
|---|---|---|---|---|
| old ring / front (v0.2) | 22.8 % | 98.3 % | 1186 px | 4.96 ms |
| ring C / fsync (v0.3) | 0.3 % | 0.0 % | 1 px | 9.75 ms |

**Replay on the goggles** (the same synthetic pan, filmed with a GoPro at the right eyepiece): with the v0.2 path the
bar was broken and a shifted slab showed in every frame; with v0.3 the bar was straight, with small notches only. The
writer pushed 891 of 893 fields at row 109 or later, with 0 errors.

## Known issues (help wanted)

- **Fat and thin bars flash now and then**, at different places on the screen. In them I seem to see a mirrored piece
  of the picture from another part of the frame. Help wanted: [#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).
- **The arm lottery.** After a radio bring-up the capture lands in a good or a bad state at random. It usually arms
  within 1 to 4 tries of about 45 s. If it ends with STOP, start again. Starting with the drone already powered may
  make the worst state more likely (seen 2 times of 2, not proven): start analog first, then power the drone.
  [#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)
- **The latency is not measured on v0.3.** The v0.2 path showed responses 35-55 ms after a screen flash, from too few
  flashes to count as a measurement, and the model says v0.3 adds about 5 ms. The target is 30-50 ms; the project goal
  is 20 ms or less. [#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37)
- **Black and white only.** [#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20)
- NTSC only (set the camera to NTSC). Right eyepiece only. Gain 0 is tuned for a drone within a few metres; try
  `--gain 3` and higher at a distance ([#33](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/33)).
  The picture blinks once every 2 minutes. One goggles unit, one firmware and one PC have been tested.

I am pausing my own development here for a while. The open problems are written up as tasks by level in
[#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28): pick one, work on it with your own AI agents
if you like, and send a pull request.

## You need

DJI Goggles 3 on firmware 01.00.1400, Shramko Goggles Link 1.6.6 (service mode), a Windows PC with Git Bash,
Python 3 and adb, a USB-C data cable, an analog camera and transmitter at the lowest power.

## Get started

Download `analog-v0.3.0-alpha.zip`, unzip, open Git Bash in the folder, run `bash analog_start.sh --dry`, then
`bash analog_start.sh --channel R1` with your camera's channel, and power the drone when it says `== LIVE`. Ctrl-C
stops and restores. Step by step, safety and how to report your result: `README.md` in the zip, also on GitHub:
[release/v0.3/README.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/release/v0.3/README.md).

Please report every try, good or bad, as an
[issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) with your `summary.txt`, a few status
lines (with the `foreign` value) and the `--gain` you used.

## Files

- `analog-v0.3.0-alpha.zip`, SHA-256: `91fee25466d150ded14feca527ebea45e1b276a98346976ab0f983782e6a8909`. Every file inside is listed with its SHA-256 in `SHA256SUMS.txt`.
  The start script refuses to run when a program, a hook, the bring-up or `rx_gain.py` differs. The complete source of
  every program is in the zip (`source/`, with `source/rebuild.sh`). Licences and notices are in `NOTICE.md` and
  `LICENSES/`. The zip is reproducible: `python release/build_zip_v0.3.py <folder>` at the tag `v0.3.0-alpha` builds
  the same bytes.

Credits: OpenDJI (MIT, Copyright (c) 2026 LAP87), AnalG3N (MIT, the receiver gain method), natartos (AGPL-3.0,
Copyright (c) 2026 grom-labs) and toolya (AGPL-3.0, toolya — https://toolya.dev), Shramko Goggles Link. DJI is a
trademark of its owner; this project is independent and unofficial. Licence: AGPL-3.0-or-later.
