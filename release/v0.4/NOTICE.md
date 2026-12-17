# v0.4: licences, notices and source

This release is free software under the GNU Affero General Public License v3.0 or later
(`../v0.3.1/LICENSES/AGPL-3.0.txt`). Every program in it ships with its source in `source/`, with the build script
`source/build_v04.sh`.

| Files | Licence | Source |
|---|---|---|
| `analog_v04.sh`, `source/build_v04.sh`, `source/replay/` | AGPL-3.0-or-later | the files themselves |
| `bin/analog_view`, `bin/radio_hook.bin` | AGPL-3.0; tinkerglass `mods/analog` with our patches; contains OpenDJI code (MIT) | `source/tinkerglass-analog/`, `source/tinkerglass-shramko.patch` |
| `bin/libshramko_gui.so` | AGPL-3.0-or-later; adapted from tinkerglass `device/core/display/display.c` | `source/gui_hide/shramko_gui.c` |

## Notices we keep

- tinkerglass, https://github.com/tinkerglass-org/tinkerglass, commit `f5042f0e659ed44044d432cf1161fec74ce1bbb6`:
  AGPL-3.0, Copyright (c) 2026 Zuim (`source/tinkerglass-analog/LICENSE.tinkerglass`). Its notices are kept whole in
  `source/tinkerglass-analog/NOTICE.tinkerglass`.
- toolya — https://toolya.dev (grom-labs; AGPL-3.0 with a section 7(b) attribution term).
- natartos, https://github.com/grom-labs/natartos: Copyright (c) 2026 grom-labs, AGPL-3.0.
- OpenDJI, https://github.com/LAP87/OpenDJI: MIT License, Copyright (c) 2026 LAP87
  (`source/tinkerglass-analog/view/LICENSE.OpenDJI`).
- Shramko Goggles Link, https://github.com/AndriiShramko/shramko-goggles-link (AGPL-3.0-or-later): service mode and
  the SELinux procedure (not included here; install nothing, keep its installer in Downloads).

The shared start-up and restore code of this release is `release/v0.3.1` (its own `NOTICE.md`).

DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized
or endorsed by DJI.
