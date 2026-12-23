Analog 5.8 GHz FPV on DJI goggles through the goggles' own radio. This release adds DJI Goggles N3 and DJI Goggles 2 next to Goggles 3.

## What is new

- **One package for three goggles.** `analog_cli.py` reads the model from the goggles themselves (`ro.product.device`) and hands the command to the right part: Goggles 3 as before, `models/n3/` for N3, `models/g2/` for Goggles 2.
- **DJI Goggles 3 (firmware 01.00.1600):** the same as v0.5.4: the same tinkerglass bundle and the same commands, Temporary and Permanent. A Permanent install that v0.5.4 made counts as this package's own, so you do not need to reinstall.
- **DJI Goggles N3 (firmware 01.00.0900): experimental, Try only.** `try` (gone after power-off), `end`, `pause`, `resume`. We have no Permanent for N3 yet: nobody has reported a boot path working on 0900.
- **DJI Goggles 2: experimental, Try only.** `try` and `end`, after you bring the radio chip up with OpenDJI's own bench step (needs your own root ADB from OpenG2). Nothing starts analog at power-on on Goggles 2 yet.
- A command that a model cannot do is refused before anything on the goggles changes.
- The N3 and Goggles 2 modules ship their goggles-side programs built from the sources in this release (Android NDK r26d, Arm GNU Toolchain 15.2.rel1), built twice with the same bytes and pinned by SHA-256. A changed file is refused.
- An independent review stopped the first N3 version: a menu item from the code it was ported from could delete DJI's internal logs, flight-controller logs included. That code is gone, and a test makes sure it stays gone.

## Checked on real goggles

- Goggles 3, 18.12.2026, a fresh power-on: the Permanent analog came up by itself. `status`, `pause` and `resume` through v0.6.0 worked. ANALOG on R1 5658 MHz showed a colour picture with the OSD, a 29 s recording was saved (H.264, 1920x1080), and the switch back to O4 worked. DJI's goggles program kept the same process the whole time.
- **N3 and Goggles 2: not run by us.** We have neither. The code comes from projects whose owners run it on their goggles: N3 from analog-n3 (GPL-3.0), Goggles 2 from OpenDJI (MIT). If you have them, tell us how it went: #73 (N3), #75 (Goggles 2).

## Credits

- N3: [analog-n3](https://github.com/TamairNV/analog-n3) by [TamairNV](https://github.com/TamairNV) (GPL-3.0), the N3 port of AnalG3N; parts from [OpenDJI](https://github.com/LAP87/OpenDJI) and HaloG3N. Details in `models/n3/NOTICE.md`.
- Goggles 2: [OpenDJI](https://github.com/LAP87/OpenDJI) by [LAP87](https://github.com/LAP87) (MIT); root for Goggles 2 by [OpenG2](https://github.com/unRealityWorks/OpenG2). Details in `models/g2/NOTICE.md`.
- Goggles 3: [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) by Zuim with its analog mod by MacieGx (AGPL-3.0-or-later).

## Download

`analog-v0.6.0-alpha.zip`, 2904371 bytes, SHA-256 `150bd6149c9e8837bd8c4bf6edb8fb0a22a814d7dd7feecf3d20058ba6ec9c6a`. Shramko Goggles Link offers it through its signed channel (serial 6).

security: items 1–9 OK (pinned zip with SHA-256 in the signed channel, no network listeners, binaries built from the sources in this release with licences next to them, CI read-only and SHA-pinned, main protected, no secrets, logs masked, every write on the goggles listed with an undo).
