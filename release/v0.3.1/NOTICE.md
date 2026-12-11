# Licences, notices and source

This release is free software under the GNU Affero General Public License v3.0 or later
(`LICENSES/AGPL-3.0.txt`). Every program in it ships with its complete source in `source/`
(see `source/README.md`), so you can read, change, rebuild and share it under the same licence.

## What each file is under

| Files | Licence | Source |
|---|---|---|
| `analog_start.sh`, `analog_stop.sh`, `analog_common.sh`, `source/rebuild.sh` | AGPL-3.0-or-later | the files themselves |
| `bin/daemon_s2_sdr_daemon_r13gw` | AGPL-3.0-or-later; contains OpenDJI code (MIT) | `source/daemon_r13gw/` |
| `rx_gain.py` | AGPL-3.0-or-later; logic re-implemented from AnalG3N code (MIT) | the file itself |
| `bin/s2_usb3_ctl_b13`, `bin/s2_usb3_ctl_b9` | AGPL-3.0-or-later; contains OpenDJI code (MIT) | `source/ctl_b13/`, `source/ctl_b9/` |
| `bin/sdr_plane_out` | AGPL-3.0-or-later; contains natartos code (AGPL-3.0-or-later) | `source/writer/` |
| `bringup/hooks/s2_ap_hook_g3_r13.bin`, `bringup/hooks/s2_ap_hook_g3_r9.bin`, `bringup/hooks/s2_ap_hook_g3_r8b.bin` | AGPL-3.0-or-later; contain OpenDJI code (MIT) | `source/hook_r13/`, `source/hook_r9/`, `source/hook_r8b/` |
| `bringup/s2_ap_bringup.py` | OpenDJI code (MIT) with our changes (AGPL-3.0-or-later) | the file itself |
| `bringup/sparrow2_lk_dump.py` | MIT (OpenDJI, unchanged) | the file itself |
| `bringup/s2_usb3_ctl`, `bin/die_probe` | MIT (OpenDJI, unchanged source) | `source/bringup_ctl/`, `source/die_probe/` |
| `dry/`, `fw/`, documents | AGPL-3.0-or-later (our text and recorded program output) | - |

## Notices we keep

- OpenDJI, https://github.com/LAP87/OpenDJI: MIT License, Copyright (c) 2026 LAP87. The full licence text with its
  copyright notice is in `LICENSES/OpenDJI-MIT.txt` (copied from upstream commit
  `65a5b2e73352068deb1c5635d61137c0a4a4eb65`).
- natartos, https://github.com/grom-labs/natartos: Copyright (c) 2026 grom-labs, AGPL-3.0. The display method of
  `sdr_plane_out` is ported from `mods/eyepiece/bridge/{dispout.c,hwdec.c,eyepiece_bridge.c}` at commit
  `f51ba1de3c288e4bd931928750f281b464577c9e`; its NOTICE is in `LICENSES/natartos-NOTICE.txt`.
- toolya — https://toolya.dev (grom-labs; AGPL-3.0 with a section 7(b) attribution term).
- AnalG3N, https://github.com/0x796935/AnalG3N: MIT License, Copyright (c) 2026 LAP87 (their LICENSE file at commit
  `0df26753032efe2e486340122372559e38262b17`; the same MIT text as `LICENSES/OpenDJI-MIT.txt`). The receiver gain
  method of `rx_gain.py` is re-implemented from their `sdr/s2_ap_hook.c` lines 317-536 (`g3_rfic_spi_write/read`,
  `g3_rfic_scan_templates_once`, `g3_rfic_save_lut_once`, `g3_set_rx_gain`) at that commit. No AnalG3N file is
  included; none of their scripts was run.
- Shramko Goggles Link, https://github.com/AndriiShramko/shramko-goggles-link (AGPL-3.0-or-later): service mode and
  the SELinux procedure this release relies on (not included here; install it from its own release).
- `THIRD_PARTY.md` lists every project this work draws on.

DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized
or endorsed by DJI.
