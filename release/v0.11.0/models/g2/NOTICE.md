# Shramko Analog FPV Link v0.11.0 — Goggles 2 (Try) module: licences, notices and source

This module shows an analog 5.8 GHz camera on a **DJI Goggles 2** (`e3t_zv900`, Pigeon radio die, `2ca3:5002`)
through the goggles' own radio. It is **Try only**. **We have no Goggles 2 and have not run it**; the owners verify it
(issue [#75](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75)).

Free software under the GNU Affero General Public License v3.0 or later (repository `LICENSE`), except the vendored
upstream source under `source/opendji/`, which keeps its own MIT licence.

## What we vendored, and from whom

| Files | Licence | Source |
|---|---|---|
| `analog_cli_g2.py`, `build.sh`, `g2_pipeline.sh` | AGPL-3.0-or-later | the files themselves (our orchestration; `g2_pipeline.sh` mirrors the **non-flash** deploy/status/stop steps of OpenDJI's `sdr/g2_analog_start.sh`) |
| `source/opendji/**` (the CVBS decoder, the E3T host daemon, the on-die streamer, the host↔die ADB bridge and the UI mods) | **MIT**, Copyright (c) 2026 LAP87 — kept whole in `source/opendji/LICENSE.OpenDJI` | [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI), commit `804ef697a6eadf9945c5aa1c72784eb4aa00ed6d` (2026-12-29), except `mods/loader/marker.h`, which is from `f9c889b84ccae71b6c5e5f67df78c19d3c1a7d20` (the manifest says why); per-file SHA-256 in `source/opendji/UPSTREAM-MANIFEST.txt`. Byte-exact to the upstream git blobs. |

We vendor only the **receive/display** sources. We deliberately do **not** vendor or ship the radio-die bring-up
(OpenDJI's `pigeon_bringup.py`, the `pigeon_*` image tools, the RTA7 die hook or `g2_analog_start.sh`): those write
the Pigeon die's `modem-*` staging partitions, which we have not verified on a Goggles 2, and the project's own
contribution scanner blocks shipping that kind of die write in code. The bring-up stays the owner's own OpenDJI
bench step.

## Thanks

The whole Goggles 2 analog path — the volatile Pigeon bring-up that writes nothing permanent, the Cortex-A7 RTA7
IQ-ring hook, the on-die FM-S8 streamer, the host CVBS decoder, the `VIDEO0`/`sdr-view` display mods, and the
offline `IM*H` image tools — is the work of **[LAP87](https://github.com/LAP87)** on **OpenDJI**, committed there
under the name **Corradon** (the same GitHub account, `LAP87`), in pull requests
[#68](https://github.com/LAP87/OpenDJI/pull/68) (2026-12-14) and [#69](https://github.com/LAP87/OpenDJI/pull/69)
(2026-12-16). Pull request [#137](https://github.com/LAP87/OpenDJI/pull/137) (2026-12) mended a leak of picture memory in
`g2_video0.c`. OpenDJI reports that the receiver showed live colour NTSC on its maintainer's own Goggles 2, and that the
goggles went back to stock, on 2026-12-13/14. We build the receive/display part of their source and wrap it in our Try verbs; the die bring-up is
run by the owner from OpenDJI, and we did not reproduce their hardware test.

## What this module adds

- `analog_cli_g2.py`: our `status` / `try` / `end` verbs over `g2_pipeline.sh`, with the Shramko Goggles Link
  contract envelope (`docs/goggles-link-contract.md`, protocol `menu-cli/1`). It refuses the permanent verbs
  (`install`, `remove`, `boot-off/on`, `usb-off/on`, `pause`, `resume`) for Goggles 2.
- `g2_pipeline.sh`: our no-flash deploy/status/stop, mirroring the corresponding steps of OpenDJI's launcher.
- `build.sh`: reproduces the receive/display binaries from `source/opendji/` with the same flags OpenDJI uses.

## The way in is the owner's own root ADB

This module never roots the goggles and never downgrades firmware. It uses the owner's **own** root ADB, set up
with [unRealityWorks/OpenG2](https://github.com/unRealityWorks/OpenG2) (MIT). Without that root ADB, `status` and
`try` write nothing and say what is needed. We do not touch OpenG2's `/data` marker.

## No flashing, no permanent writes

This module never flashes the die. It only pushes our built binaries to `/data/local/tmp`, starts a decoder and an
on-die streamer, and restarts `dji_glasses` with a display mod; `end` undoes exactly that. It never writes
`/system`, `/vendor`, the bootloader, OTP, efuse or the radio public key. The volatile die bring-up is the owner's
OpenDJI step; a power-off and on (or OpenDJI's `--restore`) returns the die to stock. If the goggles ever fail to
boot, the recovery path is a normal DJI firmware re-install through DJI Assistant 2.
