# Shramko Analog FPV Link v0.3.1-alpha

> **Risk notice.** An unofficial experiment, not made or supported by DJI. It changes the memory of your goggles and
> their radio while it runs. No warranty; you use it at your own risk. **Bench only, never to fly.** Read
> [SAFETY.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/SAFETY.md) and
> [DISCLAIMER.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/DISCLAIMER.md) first.
> **Switch the goggles off and on after a session.**

The analog 5.8 GHz FPV picture on DJI Goggles 3 (firmware 01.00.1400), with only the goggles' own radio. This
release makes the flashing bars much smaller, removes the black gap every 2 minutes, and asks for an explicit
`--accept-risk` before a live start.

## Start

Unzip, open Git Bash in the folder, then:

```bash
bash analog_start.sh --dry           # PC check without goggles; must end with RESTORED
bash analog_start.sh --accept-risk   # live, after you have read SAFETY.md and DISCLAIMER.md
```

Ctrl-C stops and restores. Then switch the goggles off and on. Details: `README.md` in the zip.

## What changed

- **Flashing bars much smaller** (#45). With the drone's signal the radio's sample writer stalls for 1-7 ms without
  marking it, and the decoder put rows in the wrong place. Now the hook adds each stall to the sample index and marks
  it (daemon flags `336281737`), the new daemon r13gw (`e68c4304...`, v0.3's r12 plus one decoder change) finds the
  line start again after a marked hole, and the start script turns that on (`dec7=64`). Replaying the same signal on
  my goggles: lines lost 468 -> 0, fields dropped 377 -> 0, rows not placed 58036 -> 127. Live with the drone, rows
  refreshed went from about 66 % to 82.2 % on average (75-88 %).
- **No black gap every 2 minutes.** The daemon and the writer used to restart every 2 minutes, leaving 3-4 s without
  picture. Now they run for the whole session (up to 30 minutes per run); the summary line every 2 minutes, the stop
  on a writer failure and the restore on Ctrl-C stay.
  Run on my goggles on 11 December, right after switching them on: one unbroken run of 7 minutes with no restart
  and no gap in the per-second lines, then a clean restore. The drone was off in that run; the bars fix was tested
  with the drone on a test copy with the same daemon, flags and decoder option.
- **Starts right after a power cycle.** v0.2.0 and v0.3.0 refused there (`dji_glasses not running`) with the goggles
  on: they looked for DJI's process while SELinux still hid it.
- **Explicit risk acceptance.** A live start needs `--accept-risk` or `ANALOG_ACCEPT_RISK=1`; without it the script
  prints a short notice and exits 2 without doing anything. `--dry`, `--help` and `analog_stop.sh` need nothing.

## Try it

- **Not a programmer?** [Give this prompt to your own AI agent](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/AGENT_PROMPT.md).
- **Report what you saw:** [Tester reports](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57).
- **Want to improve it?** [Tasks by level](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).

## Known issues

- Fast pans split the screen into horizontal bands that lag: about 18 % of the rows are not refreshed in a field
  (#58, #47, #46).
- The whole-field writer costs about +5 ms by model; `--writer front` removes it and brings the tear back (#44).
- Black and white only (#20).
- The arm lottery: up to 6 radio bring-ups until the capture starts in its good state (#36).
- Latency is not measured (#37).
- Bench only, never to fly.

## Download

`analog-v0.3.1-alpha.zip`, SHA-256 `b3f54fe6d99ab7f2293df9c8b3fdf67b12b113417a621d14653c206d7bf0644e`. Every file in it is listed in `SHA256SUMS.txt`; the programs come with
their complete source in `source/` and `source/rebuild.sh` rebuilds them byte-equal. Licence: AGPL-3.0-or-later.
