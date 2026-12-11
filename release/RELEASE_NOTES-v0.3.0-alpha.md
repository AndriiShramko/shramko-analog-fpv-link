# v0.3.0-alpha: no rolling wave, analog picture on DJI Goggles 3 (bench only) - DRAFT

v0.2 gave a clean analog picture on DJI Goggles 3. But on a pan of the drone I saw a wave of lines climbing from
the bottom of the picture to the top, so it was not flyable. v0.3 removes the two causes of that wave: it reads the
radio's samples from a ring that no other part of the radio writes into, and it shows each video field whole.

**Bench and research only. Never in flight.**

## What changed

- **Ring C instead of the old sample ring.** The old 16 ms capture ring has a 4 ms part that another part of the
  radio also writes. v0.2 skipped it, which left a 4 ms hole every 16 ms. A video field is 16.68 ms long, so the hole
  climbed about 10.7 lines per field and left a slab of older picture (up to about 110 ms) moving up the screen.
  That was the wave. The new radio hook r13 (`3e8b6c1b`) reads ring C, the 10.4 ms part that nothing else writes
  (daemon flags `336281729`). The decoder r12 runs with `fmask=0`: there is nothing to skip on ring C.
- **Whole-field writer.** The video writer (`sdr_plane_out --fsync`) draws each field into a buffer that the screen
  is not showing. It hands that buffer to the screen once row 109 of 240 is written. Before, it drew into the
  picture being shown, and the 100.08 Hz panel tore across the 59.94 Hz fields in about 3 of 10 refreshes. The cost
  is about +5 ms of latency (PC model: mean line age at first show 4.96 ms -> 9.75 ms).
- `--ring old` and `--writer front` bring back the v0.2 path for comparison. The receiver gain (index 0 at start,
  DJI's values back at stop) and the restore are the same as in v0.2.

## Measured, 11 December 2026 (self-tests without the drone)

PC model (a synthetic NTSC pan through the real decoder and the writer's own code, 600 panel refreshes):

| Ring / writer | Lines 2+ fields old | Refreshes with a tear | Bar break p95 | Mean line age at first show |
|---|---|---|---|---|
| old ring / front (v0.2) | 22.8 % | 98.3 % | 1186 px | 4.96 ms |
| ring C / fsync (v0.3) | 0.3 % | 0.0 % | 1 px | 9.75 ms |

On the goggles, the same synthetic pan was replayed in real time and filmed with a GoPro at the right eyepiece. With the
v0.2 path the bar was broken and a shifted slab showed in every frame. With ring C and the whole-field writer the bar was
straight, with small notches only. The writer handled 893 fields and pushed 891 of them at row 109 or later, with 0 errors.
Ring C itself was checked on the goggles on 10 December without the drone: coverage 93.4 % and 0 foreign records of 14200.

## Known limits

- **v0.3 has not run with the drone yet.** Without the drone (11 December, 60 s live) the package showed foreign
  0.0 % in all 60 status lines, coverage 93.9 % on average, gain 0/0 and `RESTORED`. The first live check with the
  drone is next; its numbers will be added here.
- **The latency is not proven.** The v0.2 path showed responses 35-55 ms after a screen flash, from too few
  flashes to count as a measurement. v0.3 adds about 5 ms, and the v0.3 path has not been measured. The target is
  30-50 ms; the project goal is 20 ms or less.
- About 7 % of the radio's samples are not captured (coverage 93 %, as on the old ring).
- Black and white only. NTSC only (set the camera to NTSC). Right eyepiece only. Gain 0 is tuned for a drone within
  a few metres; try `--gain 3` and higher at a distance. The arm lottery: the start now tries up to 6 radio bring-ups (the check without the drone needed 3) and stops and
  restores if all 6 are bad; then start again.

## You need

DJI Goggles 3 on firmware 01.00.1400, Shramko Goggles Link 1.6.6 (service mode), a Windows PC with Git Bash,
Python 3 and adb, a USB-C data cable, an analog camera and transmitter at the lowest power.

## Get started

Download `analog-v0.3.0-alpha.zip`, unzip, open Git Bash in the folder, run `bash analog_start.sh --dry`, then
`bash analog_start.sh`. Ctrl-C stops and restores. Step by step, safety and how to report your result:
`README.md` in the zip, also on GitHub:
[release/v0.3/README.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/release/v0.3/README.md).

Please report every try, good or bad, as an
[issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) with your `summary.txt`, a few status
lines (with the `foreign` value) and the `--gain` you used.

## Files

- `analog-v0.3.0-alpha.zip`, SHA-256: (filled in at publishing). Every file inside is listed with its SHA-256 in
  `SHA256SUMS.txt`. The start script refuses to run when a program, a hook, the bring-up or `rx_gain.py` differs. The
  complete source of every program is in the zip (`source/`, with `source/rebuild.sh`; the hook r13 and its control
  program come from the same source tree as v0.2's, at a later commit). Licences and notices are in `NOTICE.md` and
  `LICENSES/`. The zip is reproducible: `python release/build_zip_v0.3.py <folder>` in the repository builds the
  same bytes.

Credits: OpenDJI (MIT, Copyright (c) 2026 LAP87), AnalG3N (MIT, the receiver gain method), natartos (AGPL-3.0,
Copyright (c) 2026 grom-labs) and toolya (AGPL-3.0, toolya — https://toolya.dev), Shramko Goggles Link. DJI is a
trademark of its owner; this project is independent and unofficial. Licence: AGPL-3.0-or-later.
