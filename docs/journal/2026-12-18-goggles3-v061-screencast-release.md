# 18 December 2026: v0.6.1-alpha - Screen Cast on Goggles 3, and a live check

v0.6.1-alpha adds the goggles' own Screen Cast / LiveView (the goggles' screen sent to a PC) on DJI Goggles 3, and
moves the Goggles 3 engine to a reproducible, built-from-source tinkerglass bundle at upstream commit `90f9dfc`
(which restores the RNDIS USB mode and the SD card, upstream #190). This page is what we ran on a real Goggles 3
before the release. All numbers are from the goggles (firmware 01.00.1600), a drone with an NTSC camera on
R1 5658 MHz, and the goggles' own `status`, `analog.status` and radio log.

## What we checked and how it went

| Check | What we did | Result |
|---|---|---|
| Install the three-mod bundle | Backed up the prior pin (`0.3.0-dev-f5042f0`) with SHA-256 on the PC and on the goggles, then installed the v0.6.1 pin (analog + network + screencast) | `status` showed the new USB layout waiting for the restart #190 brings (`usb enabled, active off`), the session healthy, no reboot, no crash |
| Rollback and re-install are deterministic | Rolled back to the prior pin, then re-installed v0.6.1 | The rollback reproduced the backup byte-for-byte; the re-install reproduced the first install byte-for-byte |
| Screen Cast USB (RNDIS) after a power-on | Turned Screen Cast on, power-cycled the goggles, read `status` and the PC's network adapters | `usb active`; the PC listed a "Remote NDIS based Internet Sharing Device" adapter - the #190 RNDIS mode. adb survived the switch (the layout keeps the ADB interface) |
| Live analog picture | A drone on R1 5658 MHz NTSC; read `analog.status` and the radio log over ~90 s | synced 100 %, 59.9-60.0 fields/s, 0.00 % decoder and ring loss, 0 pauses, 0 bring-up restarts, signal -16 to -22 dB, noise 0.1 %, four-antenna diversity. A clean, legible picture; the drone's flight-controller OSD readable over the feed |
| Owner's eyes | The owner watched the live video in the goggles | Confirmed both links looked good - the analog link and the DJI digital link |
| Leave the goggles as before | Set `usb off` | The goggles return to the normal USB mode at the next power-on; left working |

## The release

- `analog-v0.6.1-alpha.zip`: 176 files, 1952973 bytes, sha256
  `f2b990231b06e44fd4bffd544de46b0702dce33cf515e05f6b02d23f41b367fd`, built twice from `main` with the same bytes by
  `release/build_zip_v0.6.1.py`. The published asset was re-downloaded and its sha matched.
- The tinkerglass bundle `tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip` (652874 bytes) is built from source at
  `90f9dfc` with Android NDK r27b, Node 24.24.0 and pnpm 12.23.0, byte-reproducible.
- Signed channel at serial 7: Goggles Link offers v0.6.1-alpha on 01.00.1600 (v0.6.0-alpha now `old`); DJI Goggles N3
  01.00.0900 moved to v0.6.1-alpha `test`.

## Open problems

- N3 and Goggles 2 are still Try-only and not run on those models by us; reports go to issues #73 (N3) and #75
  (Goggles 2).
- Latency on the analog path is not the focus of this release; the glass-to-glass target (<= 20 ms) is tracked
  separately.

## Next steps

- Watch for Screen Cast / LiveView reports from Goggles 3 users on the new USB mode.
- Keep cutting latency in later releases.
