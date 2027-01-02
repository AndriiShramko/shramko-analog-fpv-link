# v0.11.0: licences, notices and source

This release is free software under the GNU Affero General Public License v3.0 or later (`LICENSE`).

| Files | Licence | Source |
|---|---|---|
| `analog_cli.py`, `analog_menu.ps1`, `analog_menu.sh`, `tools.json` | AGPL-3.0-or-later | the files themselves |
| adb and Python that `analog_menu.ps1` downloads | Android SDK platform-tools licence; PSF licence | not in this zip: fetched from dl.google.com and python.org, checked by SHA-256 (`tools.json`) |
| `menu/orchestrator/*.py` | AGPL-3.0-or-later | [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link), branch `feat/analog-menu-switch`, commit `fcaca3a`; then changed for v0.11.0 (Andrii Shramko, 2026-12-28 to 2026-12-31): the newer tinkerglass, its USB mode, SELinux that refuses to be read, the lines that say when the goggles must stay on, a named adb is the only one used, and `end` and `remove` look whether DJI's services run again; `usb_names.py` is new, after its `winpnp.py`, and `bundle_pin.py` is new |
| the zip in `menu/goggles-mods/dist-tinkerglass/` (named in `menu/orchestrator/bundle_pin.py`) | AGPL-3.0-or-later | <https://github.com/tinkerglass-org/tinkerglass/commit/0274146026e1a9c7ed356454fd2ff2709ceb27d8> and <https://github.com/tinkerglass-org/tinkerglass-mod-analog> tag v0.11.0 (`aa861f961c38309f946aae69f21e63e66662eec0`), the analog mod modified by Andrii Shramko between 2026-12-28 and 2026-12-31 (our add-on, as `tinkerglass-mod-analog-0.11.0-shramko.patch` in the same folder), built from source with `release/build_bundle_v0.11.0.py`. See `menu/goggles-mods/dist-tinkerglass/README.md` |

## Notices we keep

- tinkerglass, https://github.com/tinkerglass-org/tinkerglass: AGPL-3.0-or-later, Copyright (c) 2026 Zuim; the analog
  mod by MacieGx with yi5, LAP87 and its contributors, the network mod by dmitrii-galantsev, the screen-cast mod by rodrigoniebla-cyber. Its licence and
  notices, from the same commit, are kept whole in
  `menu/goggles-mods/dist-tinkerglass/LICENSE.tinkerglass` and `NOTICE.tinkerglass`, with a dated note on this build
  at the top.
- What tinkerglass and its analog mod carry from others (packages and fonts; OpenDJI, MIT, Copyright (c) 2026 LAP87;
  OpenN3Display, GPL-3.0-or-later, Copyright (C) 2026 nitinbngowda; Raven, AGPL-3.0-or-later): their two `THIRD-PARTY-NOTICES`, whole
  and from the same commits, are `menu/goggles-mods/dist-tinkerglass/THIRD-PARTY-NOTICES.tinkerglass` and `THIRD-PARTY-NOTICES.analog`.
  The GPL text that the second one names is `LICENSE.analog-n3` beside it.
- What is new in the analog mod in its versions 0.10.0 and 0.11.0 is, by their release notes, from
  [MacieGx](https://github.com/MacieGx),
  [dmitrii-galantsev](https://github.com/dmitrii-galantsev),
  [LeoArs06](https://github.com/LeoArs06), TheHotseat ([MangoLambda](https://github.com/MangoLambda)),
  [juliensnz](https://github.com/juliensnz), [Tangzlol-FPV](https://github.com/Tangzlol-FPV), [zuim](https://github.com/zuim), [LAP87](https://github.com/LAP87), [alexmchughdev](https://github.com/alexmchughdev), [stv0g](https://github.com/stv0g), [mishanw](https://github.com/mishanw), [wrexik](https://github.com/wrexik), [Auburn](https://github.com/Auburn) (fpvDROID). Live Spectrum in it is by
  [kalabayevaltair](https://github.com/kalabayevaltair), and recording by pushing Back twice by [FLORIANSV35](https://github.com/FLORIANSV35).
  The mod's own README names more of those who worked on it.
- The Goggles N3 module is built on [analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0-or-later), and the Goggles 2 module on
  [OpenDJI](https://github.com/LAP87/OpenDJI) (MIT). Their licences and sources are in `models/n3/` and `models/g2/`.
- toolya — https://toolya.dev (grom-labs; AGPL-3.0 with a section 7(b) attribution term).
- natartos, https://github.com/grom-labs/natartos: Copyright (c) 2026 grom-labs, AGPL-3.0.
- Shramko Goggles Link, https://github.com/AndriiShramko/shramko-goggles-link (AGPL-3.0-or-later): the menu module in
  `menu/orchestrator/`, and its installer turns on service mode (not included here; keep it in Downloads).

DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized
or endorsed by DJI.
