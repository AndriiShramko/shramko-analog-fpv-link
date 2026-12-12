# Licences and notices of colour-live

This folder is free software under the GNU Affero General Public License v3.0 or later (`LICENSES/AGPL-3.0.txt`).
It contains code under GPL-3.0-or-later (AnalG3N), combined with ours under AGPL-3.0 section 13.

| Files | Licence | Notes |
|---|---|---|
| `source/daemon_c1/stream/cvbs_stream.c` (the colour stage, marked blocks) | GPL-3.0-or-later (AnalG3N) inside AGPL-3.0-or-later | ported from AnalG3N v9.1 `sdr/fm_cvbs_demod.c`, commit `2365b05` |
| `source/daemon_c1/` (rest) | AGPL-3.0-or-later; contains OpenDJI code (MIT) | as `release/v0.3.1/source/daemon_r13gw/` |
| `source/writer/` | AGPL-3.0-or-later; contains natartos code (AGPL-3.0-or-later) | as `release/v0.3.1/source/writer/` |
| `tools/`, `README.md`, the picture | AGPL-3.0-or-later | our code, text and recordings |

## Notices we keep

- AnalG3N, https://codeberg.org/yi5/AnalG3N: GPL-3.0-or-later (yi5; files taken unmodified from OpenDJI stay MIT,
  Copyright (c) 2026 LAP87). The NTSC colour stage of `source/daemon_c1/stream/cvbs_stream.c` (burst PLL with crystal
  drift tracking, colour killer, ACC, chroma demodulation, BT.601) is ported from `sdr/fm_cvbs_demod.c` at v9.1, commit
  `2365b05`; every ported block carries the line `Ported from AnalG3N v9.1 sdr/fm_cvbs_demod.c (c) AnalG3N contributors
  (yi5), GPL-3.0-or-later`. Licence text: `LICENSES/AnalG3N-GPL-3.0.txt` (their `LICENSE`).
- OpenDJI, https://github.com/LAP87/OpenDJI: MIT License, Copyright (c) 2026 LAP87 (`LICENSES/OpenDJI-MIT.txt`).
- natartos, https://github.com/grom-labs/natartos: Copyright (c) 2026 grom-labs, AGPL-3.0 (`LICENSES/natartos-NOTICE.txt`).
