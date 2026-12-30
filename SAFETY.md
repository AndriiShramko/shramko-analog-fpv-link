# Safety: why this should not be able to brick your goggles

**This page is about the start and stop scripts for firmware 01.00.1400** (`analog_start.sh`). The packages for firmware
01.00.1600 (v0.5.0 and later) work differently: their `install` is permanent and writes to `/vendor`. What they write
and how `remove` takes it off is in the [v0.6.0 README](release/v0.6.0/README.md) and in the
[FAQ](docs/pilots/FAQ.md).

I built these scripts so that nothing on the goggles is changed for good. This page says what they touch,
so you can check it yourself in `analog_start.sh`, `analog_common.sh` and `bringup/`. It is not a guarantee: read
[What I cannot promise](#what-i-cannot-promise) and the [disclaimer](DISCLAIMER.md).

## What is never written

`/system`, `/vendor`, `/cali` (the radio's calibration), the bootloader, the radio's firmware files, and no one-time
programmable memory. Firmware images and calibration files are only read.

## What changes while it runs, all of it temporary

| What changes | Where | Undone by |
|---|---|---|
| A small hook and a few patched words | The radio chip's memory (RAM) | The restore at the end; switching the goggles off |
| The receiver gain | Radio chip registers | Restored at the end and read back; switching off |
| SELinux set to permissive (one byte) | Kernel memory | Switching off |
| Service mode (USB debugging), through Shramko Goggles Link | The running system | Switching off |
| DJI's radio service, stopped and started while the radio is reloaded | The running system | The restore; switching off |
| The video layer the picture is drawn on | Display memory | Released when my writer program ends |
| My programs | `/data/local/tmp/` | They stay as files and do nothing; delete them if you like |

To run, the start script reloads the radio chip with the same stock images that are on your goggles and adds the hook.
The radio loader's command is called `flash`; it loads into the chip's memory. On my goggles, switching them off and on
has brought the radio back to stock every time.

Delete the files:

```bash
adb shell rm -rf /data/local/tmp/odji /data/local/tmp/die_probe /data/local/tmp/s2_ap_hook.bin /data/local/tmp/s2_usb3_ctl
```

## Checks before it changes anything

- A live start needs your explicit `--accept-risk`.
- Exactly one device on adb, and it must be a DJI Goggles 3 (`e3t_zv902`).
- Firmware 01.00.1400 only: the radio firmware images on the goggles are compared by SHA-256, and the start refuses
  anything else before it loads anything into the radio.
- The SELinux byte is written only when the read-only report of Shramko Goggles Link finds exactly the expected address
  and the value there is the expected one.
- Every program and hook in the package, and every helper script that talks to the goggles (`bringup/`, `rx_gain.py`),
  must match `SHA256SUMS.txt`, and the copies on the goggles are checked by SHA-256 too.

## What happens when it ends

On Ctrl-C, on an error and at the end of a timed run, the script restores by itself: it stops my programs, puts the
receiver gain back and reads it, reloads the radio without my patches, releases the video layer and checks the result.
It prints `RESTORED`, or `NOT FULLY RESTORED: power the goggles off and on`. Do not unplug while it restores.

If the window was closed hard, the PC slept or crashed, or the cable came out: reconnect and run
`bash analog_stop.sh`, or just switch the goggles off and on.

A real example: on 11 December I switched the goggles off in the middle of a live run. The script reported `NOT FULLY RESTORED: power the goggles off and on`, and after power-on the goggles came back in stock DJI mode.

**After every session, switch the goggles off and on before you use them with a DJI drone.**

## Rules for you

- Use only what the scripts do. Never flash anything, and never change your firmware to make this run.
- On any doubt: Ctrl-C, wait for the restore, then switch the goggles off and on.
- You are the pilot: fly where the drone rules of your country allow, as with any analog FPV setup.

## What I cannot promise

- I have tested it on one pair of goggles, one firmware and one PC.
- I have not measured what it does to temperature, battery life or long-term wear.
- Switching off has brought my goggles back to stock every time so far. I cannot promise that for yours.
- A bug, a damaged download, a different hardware revision or a power cut at a bad moment could behave in a way I have
  not seen.
