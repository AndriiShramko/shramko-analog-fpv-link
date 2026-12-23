# v0.6.1: licences, notices and source

This release is free software under the GNU Affero General Public License v3.0 or later (`LICENSE`).

| Files | Licence | Source |
|---|---|---|
| `analog_cli.py`, `analog_menu.ps1`, `analog_menu.sh`, `tools.json` | AGPL-3.0-or-later | the files themselves |
| adb and Python that `analog_menu.ps1` downloads | Android SDK platform-tools licence; PSF licence | not in this zip: fetched from dl.google.com and python.org, checked by SHA-256 (`tools.json`) |
| `menu/orchestrator/*.py` | AGPL-3.0-or-later | [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link), branch `feat/analog-menu-switch`, commit `fcaca3a`; copied unchanged except one serial number masked in two docstrings |
| `menu/goggles-mods/dist-tinkerglass/tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip`, `tinkerglass-90f9dfc-shramko1-menu-search-nav.patch` | AGPL-3.0-or-later | <https://github.com/tinkerglass-org/tinkerglass/commit/90f9dfc94f486417ef50e165d5603a19f1b03ce4> (contains upstream #190, RNDIS/SD-card restore) built from source with that patch applied, `--only=analog,network,screencast`. **Modified by Andrii Shramko on 2026-12-14:** the analog mod's channel list can be moved through while a search runs. Byte-reproducible; see `menu/goggles-mods/dist-tinkerglass/README.md` |

## Notices we keep

- tinkerglass, https://github.com/tinkerglass-org/tinkerglass: AGPL-3.0-or-later, Copyright (c) 2026 Zuim; the analog
  mod by MacieGx, the network mod by dmitrii-galantsev, the screen-cast mod by rodrigoniebla-cyber. Its licence and
  notices, from the same commit, are kept whole in
  `menu/goggles-mods/dist-tinkerglass/LICENSE.tinkerglass` and `NOTICE.tinkerglass`; the bundle here is modified
  (`channels.c` of the analog mod), and the dated notice of that change is at the top of `NOTICE.tinkerglass`.
- toolya — https://toolya.dev (grom-labs; AGPL-3.0 with a section 7(b) attribution term).
- natartos, https://github.com/grom-labs/natartos: Copyright (c) 2026 grom-labs, AGPL-3.0.
- Shramko Goggles Link, https://github.com/AndriiShramko/shramko-goggles-link (AGPL-3.0-or-later): the menu module in
  `menu/orchestrator/`, and its installer turns on service mode (not included here; keep it in Downloads).

DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized
or endorsed by DJI.
