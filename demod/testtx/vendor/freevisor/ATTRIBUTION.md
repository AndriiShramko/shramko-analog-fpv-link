# Vendored: free-visor ESP32-S3 colour-bar test transmitter (generator core)

These files are vendored **unmodified** from
[free-visor](https://github.com/mojavemesa-lgtm/fuck-visor) (`mojavemesa-lgtm/fuck-visor`),
path `transmitter/`, as of the shallow clone taken on 2026-12-12:

- `app/src/bars_gen.c`, `app/src/bars_gen.h` — the FM colour-bar baseband generator. Pure C, no
  Zephyr: the same file compiles for the ESP32-S3 firmware and for the host.
- `host/bars_frame.c` — host driver that assembles one whole 525-line NTSC frame (2 fields) from
  the same blocks the firmware plays and writes int16 I/Q pairs at 80 MS/s.
- `LICENSE` — the upstream transmitter licence (GPL-3.0-or-later), copied verbatim.

The upstream directory layout (`app/src/` + `host/`) is preserved so `bars_frame.c`'s
`#include "../app/src/bars_gen.h"` resolves without edits.

- **Upstream licence:** GPL-3.0-or-later (the transmitter README: "Licence: GPL-3.0-or-later; the
  code uses the GPL-3.0 esp-sdr-zephyr API"). free-visor is an independent project built on
  OpenDJI/AnalG3N ideas; credit goes to the free-visor authors.
- **Why vendored:** the M8 proposal in `docs/latency/ECOSYSTEM-DEEPDIVE-1211.md` (§7) — adopt
  free-visor's ESP32-S3 colour-bar test transmitter as our reproducible stimulus: a known NTSC
  signal (6 MHz peak-to-peak deviation, 40 IRE burst, `bars offset 0`) that gives issue #20 and
  the loop test something to decode without a drone in the air, and without any hardware at all
  (the generator is host-buildable C).
- **Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
  into an AGPL-3.0-or-later project is a clean one-way combination (the combined work stays under
  AGPL-3.0-or-later); the vendored files keep their GPL-3.0-or-later licence and are not modified.

Do not edit these files in place. To update them, re-copy from upstream and note the new commit
here.