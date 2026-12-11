# Shramko Analog FPV Link v0.3.1-alpha: analog FPV picture on DJI Goggles 3

> **Risk notice.** This is an unofficial experiment, not made or supported by DJI. While it runs it changes the
> memory of your goggles and their radio. Switching the goggles off and on has brought mine back every time, but I
> cannot promise that for yours. No warranty; you use it at your own risk. **Bench only, never to fly.** Read
> [SAFETY.md](SAFETY.md) and [DISCLAIMER.md](DISCLAIMER.md) before you start. A live start needs `--accept-risk`.
> **Switch the goggles off and on after a session**, before you use them with a DJI drone.

This release puts the picture of an ordinary analog 5.8 GHz FPV camera and video transmitter on the screen of DJI
Goggles 3, using only the goggles' own radio. No extra receiver, no hardware change. v0.3 removed the rolling wave.
v0.3.1 makes the flashing bars of interference much smaller, removes the black gap every 2 minutes, and asks you to
accept the risk before a live start.

**Not a programmer?** Paste [this prompt](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/AGENT_PROMPT.md) into your own AI agent: it installs
and tests this for you and asks you before every risky step.

It is an alpha for the bench. **Do not fly with it.** The latency is not measured, and it can stop at any moment.

## What changed in v0.3.1 (11 December 2026)

- **Flashing bars, much smaller** (issue [#45](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/45)).
  With the drone's signal, the radio's sample writer stalls for 1-7 ms now and then without marking it. The decoder
  joined the samples across those holes and put rows in the wrong place: the flashing bars. The fix has three parts:
  - the hook now adds each stall to the sample index and marks that record (daemon flags `336281737` instead of
    `336281729`);
  - a new receiver daemon, **r13gw** (`e68c4304...`), which is v0.3's daemon r12 plus one decoder change: after a
    marked hole it searches the next line start in a wider window;
  - the start script turns that change on (`dec7=64`).

  On my goggles, replaying the same recorded signal without a drone:

  | | lines lost (H) | fields dropped (V) | rows not placed |
  |---|---|---|---|
  | v0.3 | 468 | 377 | 58036 |
  | v0.3.1 | 0 | 0 | 127 (the clean reference has 417) |

  Live with the drone, the share of picture rows refreshed went from about 66 % (v0.3) to 82.2 % on average (75-88 %),
  about 11800 lines per second, foreign records 0 %. The bars are much smaller. They are not gone: see the known
  issues.
- **No black gap every 2 minutes.** Up to v0.3 the live picture ran in 2-minute pieces, and the receiver daemon and
  the video writer restarted between them. That left 3-4 s without picture every 2 minutes. Now one daemon and one
  writer run for the whole session (up to 30 minutes per run; `--minutes N` sets the run to N minutes). You still get
  one summary line per 2 minutes of picture, a writer failure still stops the run at once, and Ctrl-C still restores.
  After 30 minutes the run restarts once, with one short gap.
  Run on my goggles on 11 December, right after switching them on: one unbroken run of 7 minutes with no restart
  and no gap in the per-second lines, then a clean restore. The drone was off in that run; the bars fix was tested
  with the drone on a test copy with the same daemon, flags and decoder option.
- **Starts right after a power cycle.** v0.2.0 and v0.3.0 refused there after 3 minutes (`dji_glasses not running`),
  because they looked for DJI's process while SELinux still hid it. The script now asks Android's init for the
  service state.
- **Explicit risk acceptance.** A live start needs `--accept-risk` (or `ANALOG_ACCEPT_RISK=1`). Without it the script
  prints a short risk notice and exits with code 2; it does nothing else. `--dry` and `--help` need no acceptance,
  and `analog_stop.sh` never does.

## Known issues

- **Fast pans split the screen into horizontal bands that lag.** About 18 % of the rows are not refreshed in a field,
  so they show an older field, which you see on fast motion. The task:
  [#58](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/58)
  ([#47](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/47): fill in the rows that were never
  captured; [#46](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/46): why the sample writer stalls
  with the signal).
- **The whole-field writer costs about +5 ms** (by model, not measured). `--writer front` removes it and brings the
  tear back ([#44](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/44)).
- **Black and white only** ([#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20)). Set the camera
  to NTSC.
- **The arm lottery.** After a radio bring-up the capture starts in a good or a bad state at random. The script tries
  up to 6 bring-ups (about 45 s each) until it gets a good one
  ([#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)).
- **Latency is not measured** ([#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37)).
- One goggles unit, one firmware and one PC have been tested.

## Requirements

- **DJI Goggles 3 with firmware 01.00.1400 only.** The script refuses anything else: Shramko Goggles Link reports
  the firmware when it turns service mode on, and the script compares the goggles' radio firmware images with the
  ones of 01.00.1400 (`fw/sparrow2_01.00.1400.sha256`). Do not update to a newer firmware if you want to try this.
- [Shramko Goggles Link 1.6.6](https://github.com/AndriiShramko/shramko-goggles-link) for Windows
  (`ShramkoGogglesLink-Setup-1.6.6.exe`, in your Downloads folder or set `ANALOG_GGL_SETUP`). It turns on the
  goggles' service mode (USB debugging) until power-off.
- A Windows 10/11 PC with [Git for Windows](https://git-scm.com/download/win) (Git Bash), Python 3.8 or newer on
  PATH (`python --version`), and Android platform-tools (`adb`; on PATH or set `ANALOG_ADB` to `adb.exe`).
- A USB-C data cable between the goggles and the PC.
- An analog 5.8 GHz camera and video transmitter on one of the 68 channels in `analog_start.sh` (A, B, E, F, R and
  more), set to the **lowest power**.

## Start, step by step

1. Unzip the release into a folder (for example `C:\analog-v0.3.1`). Open Git Bash in that folder.
2. Read [SAFETY.md](SAFETY.md) and [DISCLAIMER.md](DISCLAIMER.md).
3. Check the PC side without goggles: `bash analog_start.sh --dry`. It prints every command it would send and
   answers with real goggles output from 10 and 11 December; it must end with `RESTORED`.
4. Switch the goggles on and wait until DJI's screen is up (about a minute). Connect them to the PC by USB.
5. Have the camera and video transmitter ready, lowest power, set to NTSC, still switched off. With `--channel` power
   them when the script says `== LIVE`; without it, when it says `radio ready` (the scan needs the signal).
6. Run:

   ```bash
   bash analog_start.sh --accept-risk
   ```

   (or `bash analog_start.sh --accept-risk --channel R1` to skip the scan, or `--freq 5658`).
   - If the goggles are not in service mode yet, Shramko Goggles Link turns it on; follow its window if it asks.
   - Then about 2-7 minutes: SELinux step, firmware check, up to 6 radio bring-ups, the channel scan (about 35 s),
     tuning, then the receiver gain (it must print `read-back CH0 0 CH1 0 OK`).
7. When it prints `== LIVE`, put the goggles on and look with the right eye. One status line per second:
   `12:00:01 live R1 5658 MHz | std NTSC | lines/s 13245 | rows 92.1 % | listen 100.0 % | coverage 93.4 % | foreign 0.0 % | antenna B`
   `foreign` must stay 0.0 %. If it goes above 0, the script prints a `!!!` line; stop and report it.
8. Press **Ctrl-C** to stop. Wait for `RESTORED` (about a minute). Do not unplug before it.
9. **Switch the goggles off and on** before you use them with a DJI drone.

`--minutes 3` stops by itself after 3 minutes. `--gain 3` starts with a higher receiver gain (0..13, default 0;
`--gain stock` writes nothing). `--ring old` and `--writer front` bring back the v0.2 path for a comparison.
`--chunk 60` prints the summary line every 60 s of picture instead of 120. `bash analog_start.sh --help` lists the
options. At the end the summary must say `RX gain stock (DJI mode: ...)` and `RESTORED`.

## If it refuses to start

- **`dji_glasses not running 3 min after adb came up`**: wait until the goggles show DJI's screen, then start again.
- **v0.2.0 and v0.3.0 stopped with this right after a power cycle**, with the goggles on: they looked for DJI's
  process while the goggles' security (SELinux) still hid it. Fixed in v0.3.1.

## Stop and restore by hand

If the window was closed, the PC slept or the cable was pulled while the picture ran: reconnect and run
`bash analog_stop.sh`. It does the same restore as the end of the start script. Or switch the goggles off and on.

## Report your result

Add a comment to [Tester reports](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57) with:

- the file `summary.txt` from the output folder (the script prints its path at the end; default
  `~/shramko-analog-runs/<date-time>/`),
- about 10 of the status lines,
- the camera and transmitter model and power, the distance and the `--gain` you used,
- a photo or a short video through the eyepiece if you can.

The summary has no serial numbers. Check anything else you attach for serials and personal data before you post it
(see [SECURITY.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/SECURITY.md)). Want to help
beyond a report? The [contributor guide](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/contribute/README.md)
has tasks for every level.

## What is in this folder

| Path | What |
|---|---|
| `SAFETY.md`, `DISCLAIMER.md` | what the scripts touch and how it is undone; your risk and responsibility |
| `analog_start.sh`, `analog_stop.sh`, `analog_common.sh` | the start and stop scripts (Git Bash) |
| `rx_gain.py` | sets and restores the receiver gain through the control program (Python, runs on the PC) |
| `bin/` | the goggles programs: receiver daemon r13gw, control programs `b13` (with hook r13) and `b9` (with hook r9), video writer, die_probe |
| `bringup/` | the radio bring-up (Python, runs on the PC) and its hooks: `r13` (ring C) for the start, `r9` for the restore and `--ring old`, `r8b` only to recover a lost radio |
| `fw/sparrow2_01.00.1400.sha256` | radio firmware images of 01.00.1400, the firmware check |
| `dry/` | real goggles replies from 10 and 11 December for `--dry` |
| `source/` | the complete source of every program in `bin/` and `bringup/`, and `rebuild.sh` to build them again |
| `NOTICE.md`, `LICENSES/`, `THIRD_PARTY.md` | which licence each file is under, the licence texts and the notices I keep |
| `SHA256SUMS.txt` | the hash of every file; the start script refuses to run when a program or the bring-up differs |

SHA-256 of the programs: daemon r13gw `e68c4304...`, control program b13 `79c23d38...`, control program b9
`411790f7...`, writer `366476f0...`, hook r13 `3e8b6c1b...`, hook r9 `de231250...`, hook r8b `a7bf7ef1...` (full
values in `SHA256SUMS.txt`). `bash source/rebuild.sh` (zig 0.17.1) builds the daemon, both control programs, the
writer and the three hooks from `source/` and compares them with `SHA256SUMS.txt`; on my build PC all seven came out
byte-equal. `bringup/s2_usb3_ctl` and `die_probe` are OpenDJI programs built from unchanged OpenDJI source, which is
in `source/` too.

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
  receiver gain method in `rx_gain.py` is re-implemented from their `sdr/s2_ap_hook.c`.
- The full list of projects I learned from is in `THIRD_PARTY.md`; the licence of every file in this release is in
  `NOTICE.md`.

DJI is a trademark of its owner. This project is independent and unofficial. Licence: AGPL-3.0-or-later.

Andrii Shramko
