# v0.8.0: licences, notices and source

This release is free software under the GNU Affero General Public License v3.0 or later (`LICENSE`).

| Files | Licence | Source |
|---|---|---|
| `analog_cli.py`, `analog_menu.ps1`, `analog_menu.sh`, `tools.json` | AGPL-3.0-or-later | the files themselves |
| adb and Python that `analog_menu.ps1` downloads | Android SDK platform-tools licence; PSF licence | not in this zip: fetched from dl.google.com and python.org, checked by SHA-256 (`tools.json`) |
| `menu/orchestrator/*.py` | AGPL-3.0-or-later | [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link), branch `feat/analog-menu-switch`, commit `fcaca3a`; then changed for v0.8.0 (Andrii Shramko, 2026-12-28): the newer tinkerglass, its USB mode, SELinux that refuses to be read, the battery, the lines that say when the goggles must stay on, and that a named adb is the only one used (2026-12-29); `usb_names.py` is new, after its `winpnp.py`, and `bundle_pin.py` is new |
| the zip in `menu/goggles-mods/dist-tinkerglass/` (named in `menu/orchestrator/bundle_pin.py`) | AGPL-3.0-or-later | <https://github.com/tinkerglass-org/tinkerglass/commit/0274146026e1a9c7ed356454fd2ff2709ceb27d8> and <https://github.com/tinkerglass-org/tinkerglass-mod-analog> tag v0.9.0 (`bae86d2436886f311a7defcb132ba024c169c86f`), the analog mod modified by Andrii Shramko on 2026-12-28 and 2026-12-29 (our add-on and seven borrowed fixes, as `tinkerglass-mod-analog-0.9.0-shramko.patch` in the same folder), built from source with `release/build_bundle_v0.8.0.py`. See `menu/goggles-mods/dist-tinkerglass/README.md` |

## Notices we keep

- tinkerglass, https://github.com/tinkerglass-org/tinkerglass: AGPL-3.0-or-later, Copyright (c) 2026 Zuim; the analog
  mod by MacieGx with yi5, LAP87 and its contributors, the network mod by dmitrii-galantsev, the screen-cast mod by rodrigoniebla-cyber. Its licence and
  notices, from the same commit, are kept whole in
  `menu/goggles-mods/dist-tinkerglass/LICENSE.tinkerglass` and `NOTICE.tinkerglass`, with a dated note on this build
  at the top.
- Fixes in the analog mod that its version 0.9.0 does not have, from tinkerglass-mod-analog, AGPL-3.0-or-later: by
  [MacieGx](https://github.com/MacieGx), commits `88b1fb8`, `b966e4a`, `74724da`, `d75c5ed` (the start after a power-off in
  analog), `ed20b4e`, `d76a018` (frame times of recordings); by TheHotseat ([MangoLambda](https://github.com/MangoLambda)),
  commit `badbb84` (bounds of radio frames). Taken as they are.
- toolya — https://toolya.dev (grom-labs; AGPL-3.0 with a section 7(b) attribution term).
- natartos, https://github.com/grom-labs/natartos: Copyright (c) 2026 grom-labs, AGPL-3.0.
- Shramko Goggles Link, https://github.com/AndriiShramko/shramko-goggles-link (AGPL-3.0-or-later): the menu module in
  `menu/orchestrator/`, and its installer turns on service mode (not included here; keep it in Downloads).

DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized
or endorsed by DJI.
