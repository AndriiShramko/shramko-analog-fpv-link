Analog 5.8 GHz FPV on DJI goggles through the goggles' own radio. This release adds **Screen Cast / LiveView to a PC** on DJI Goggles 3 and moves the Goggles 3 engine to a reproducible, built-from-source tinkerglass bundle.

## What is new (DJI Goggles 3)

- **Screen Cast / LiveView.** The tinkerglass bundle now carries the `network` and `screencast` mods next to `analog`, so the goggles' own Screen Cast (and tinkerglass' LiveView) can send the goggles' screen to a PC. It is **off until you turn it on** in the goggles' menu; nothing auto-starts. With it on, the goggles switch to tinkerglass' USB mode at the next power-on. **Analog alone does not change the USB mode** — analog-only users see no change.
- **New tinkerglass base, built from source.** The bundle is built from upstream commit `90f9dfc`, which restores the RNDIS USB mode and the SD card (upstream [#190](https://github.com/tinkerglass-org/tinkerglass/pull/190)) that Screen Cast needs. Earlier releases swapped one file into an upstream-built, analog-only bundle; v0.6.1 is a full build from source, with our only change (the analog menu's search navigation) applied as a patch.
- **Byte-reproducible.** Two independent builds produced the identical zip. The build fixes every timestamp (`SOURCE_DATE_EPOCH`), so anyone can rebuild it and get the same SHA-256. Toolchain: Node 24.24.0, pnpm 12.23.0, Android NDK r27b (the version upstream pins). See `menu/goggles-mods/dist-tinkerglass/README.md`.
- **Upgrading from v0.5.4–v0.6.0:** a Permanent install those versions made is an earlier version of this package (`older_ours`). `remove` it, then `install` v0.6.1.

## DJI Goggles N3 and DJI Goggles 2

Unchanged from v0.6.0 (experimental, Try only). The dispatcher reports this package's version (v0.6.1) for them. Goggles 2 now carries a machine-readable one-button readiness object and one-button docs ([`docs/one-button.md`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/one-button.md)). See `models/n3/` and `models/g2/`.

## The tinkerglass bundle

`menu/goggles-mods/dist-tinkerglass/tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip`, SHA-256 `2835bee65aaefd9d156c448282d31ef7e1736f65df821dd9070e2970eca6e784`, 652874 bytes. Modules: core (display, hub, link, menu, settings), analog 0.3.2, network 0.3.0, screencast 0.4.0. `menu/orchestrator/analog_menu.py` refuses any other zip (SHA-256 in the code), checks every file inside against `bundle.json`, and installs analog + network + screencast.

## Checked on real goggles

Live run on a DJI Goggles 3 of this machine (2026-12-18), engine pin `0.5.0-dev-90f9dfc`:

- **Install, rollback and re-install — byte-for-byte.** The prior install (`0.3.0-dev-f5042f0`) was backed up with SHA-256 on the PC and on the goggles (identical file sets). Installing the v0.6.1 three-mod pin left `status` showing the USB layout waiting for the restart #190 brings (`usb enabled, active off`), the session healthy, no reboot and no crash. Rolling back to the prior pin reproduced the backup byte-for-byte; re-installing v0.6.1 reproduced the first install byte-for-byte.
- **Screen Cast USB (RNDIS), after a power-on.** With Screen Cast turned on and the goggles power-cycled, `status` reported `usb active`, and the PC saw a "Remote NDIS based Internet Sharing Device" network adapter — the #190 RNDIS mode. The ADB path survived the switch.
- **Analog picture, live drone.** On R1 (5658 MHz, NTSC): synced 100 %, 59.9-60.0 fields/s, decoder and ring loss 0.00 %, zero pauses, zero bring-up restarts, signal -16 to -22 dB, noise 0.1 %, four-antenna diversity. A clean, legible picture — the drone's flight-controller OSD readable over the feed.
- **Owner confirmed by eye.** The goggles' owner watched the live video in the goggles and confirmed both links looked good — the analog link and the DJI digital link.
- Afterwards `usb off` was set (the goggles return to the normal USB mode at the next power-on) and the goggles were left working.

## Credits

- Goggles 3: [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) by [Zuim](https://github.com/zuim), based on [toolya](https://toolya.dev) and natartos by [grom-labs](https://github.com/grom-labs) (AGPL-3.0-or-later). The analog mod by [MacieGx](https://github.com/MacieGx), the network mod by [dmitrii-galantsev](https://github.com/dmitrii-galantsev), the screen-cast mod by [rodrigoniebla-cyber](https://github.com/rodrigoniebla-cyber). The RNDIS/SD-card restore is upstream [#190](https://github.com/tinkerglass-org/tinkerglass/pull/190). Full credits: [CREDITS.md](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/CREDITS.md).
- N3 and Goggles 2 credits: unchanged, see `models/n3/NOTICE.md` and `models/g2/NOTICE.md`.

## Download

`analog-v0.6.1-alpha.zip`, 1952973 bytes, SHA-256 `f2b990231b06e44fd4bffd544de46b0702dce33cf515e05f6b02d23f41b367fd` (built reproducibly by `release/build_zip_v0.6.1.py` from this commit; two builds gave the same bytes). Shramko Goggles Link offers it through its signed channel.

security: items 1–9 OK (pinned, reproducible, built-from-source zip with SHA-256 in the code and the signed channel; no network listeners; built from the sources in this release with licences next to them; CI read-only and SHA-pinned; main protected; no secrets; logs masked; every write on the goggles listed with an undo; the extra mods are off until the user turns on Screen Cast, and analog alone does not change the USB mode).
