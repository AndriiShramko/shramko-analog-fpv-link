# Third-party projects

No third-party source tree is vendored into this repo. One piece of third-party code we carry is
[`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`](demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch), a patch
against OpenDJI's MIT `sdr/s2_sdr_daemon.c`. Its context lines are OpenDJI code (MIT); the lines it adds are ours
(AGPL-3.0-or-later). Other projects are referenced for research and (for the fallback path) as the reused base.
When any source is incorporated, it is pinned to a commit here with its licence and attribution. A release ships
device binaries only together with their complete source and a rebuild script: release v0.1.0-alpha carries the
source in [`release/v0.1/source/`](release/v0.1/source/README.md), `source/rebuild.sh` builds the programs again and
compares them with `release/v0.1/SHA256SUMS.txt`, and [`release/v0.1/NOTICE.md`](release/v0.1/NOTICE.md) gives the
licence of every file. A binary is never shipped without its source.

Pinned in release v0.1.0-alpha: OpenDJI `sdr/` at commit `65a5b2e73352068deb1c5635d61137c0a4a4eb65` (MIT, Copyright
(c) 2026 LAP87; `s2_usb3_ctl.c`, `die-usb/die_probe.c` and `sparrow2_lk_dump.py` unchanged, the hook, the daemon and
the bring-up script with our changes) and natartos `mods/eyepiece/bridge` at commit
`f51ba1de3c288e4bd931928750f281b464577c9e` (AGPL-3.0-or-later, Copyright (c) 2026 grom-labs; ported into the video
writer `sdr_plane_out.c`).

Pinned in releases v0.5.0-alpha to v0.5.4-alpha: [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) at
commit `f5042f0e659ed44044d432cf1161fec74ce1bbb6` (AGPL-3.0-or-later, Copyright (c) 2026 Zuim; the analog mod by
MacieGx; based on toolya — https://toolya.dev — and natartos by grom-labs), shipped as a built bundle with its
licence and notices. v0.5.0 to v0.5.3 carry it unmodified (`tinkerglass-0.3.0-dev-f5042f0.zip`, SHA-256 `d1f2f30648288a326166c221151be9229c0285ba0a90d32162fd8094b274b454`).
**Modified by Andrii Shramko on 2026-12-14** for v0.5.4: a patch of `mods/analog/channels.c` lets the channel list
be moved through while a search runs (its context lines are tinkerglass code, AGPL-3.0-or-later; the lines it adds
are ours, same licence). The patch, how it was built and the one changed file (`mods/analog/bin/channels`) are in
[`release/v0.5.4/menu/goggles-mods/dist-tinkerglass/`](release/v0.5.4/menu/goggles-mods/dist-tinkerglass/README.md).

| Project | Use here | License (verify at source) |
|---|---|---|
| [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) | Base of the radio path: the Sparrow2 RAM hook, `s2_sdr_daemon` (our patch base, SHA-256 `eb331505298422e3244312c62229b6f8fa8d51c0070a510ab99747c4ce1249b5`) and the UI mods, including `mod_sdr_view`. | MIT (keep its copyright notice) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/s2_cp_offload/`: `s2_cp_offload.h` vendored unmodified -- the lock-free shared ABI between the Sparrow2 AP and CP (Cortex-M7): the CP offload job opcodes (incl. the 30.72 MSPS lag-2 demod), the capability bits for the `s2_dcf` chord fit (#229) and the `n3_gain_map` gain (#233), the job flags (dual-ant MRC, click blank, DC seed) and the `cp_ctrl_t` control block (`demod/dsp/s2_cp_offload/README.md`). | GPL-3.0-or-later (pinned `v0.6.3` = `9d6d3bab559fba1118f607877ee56fcafb686256`; base port was the series pin `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [AndriiShramko/shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link) | Base: temporary root, USB transport, on-goggles receiver (reused for recon and the fallback bridge). | AGPL-3.0-or-later |
| [Ammaar-Alam/goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge) | Reference: DJI USB video-input protocol research. | see repo |
| [ggurov/dji-goggles3-display-unit](https://github.com/ggurov/dji-goggles3-display-unit) | Reference: Goggles 3 internals, `dji_sdrs_agent`, display pipeline. | no licence file: facts only (PRIOR-ART §7) |
| [grom-labs/toolya](https://toolya.dev) | Reference: session root on retail Goggles 3, framebuffer output. | AGPL-3.0 with a section 7(b) attribution term ("toolya — https://toolya.dev") |
| fpv-viewer-rs / orecchiette-fpv-drone-analog-rs (community) | Reference: open analog-FPV FM/NTSC demodulation approaches. | see repos |

## AnalG3N: the receiver gain method (release v0.2)

[AnalG3N](https://github.com/0x796935/AnalG3N) (MIT, Copyright (c) 2026 LAP87, commit `0df2675`): `rx_gain.py` in
release v0.2 re-implements their receiver gain logic from `sdr/s2_ap_hook.c` lines 317-536 (gain table, current-gain
copies, SPI sequencer gain templates, live SPI writes to both receiver chips) on top of our control program's
`r32` / `w32` verbs. Gain index 0 is what turned our noisy picture into a clean one on 11 December 2026. We used
their code as a reference only: no AnalG3N file is shipped and none of their scripts was run.

Since v9.1 AnalG3N is GPL-3.0-or-later (yi5; files taken unmodified from OpenDJI stay MIT, Copyright (c) 2026 LAP87).
`demod/dsp/chroma/chroma.py` (`phase_ref_robust`, `acc_gain`) and `demod/cvbs_snap/tools/despiker_trial.py`
re-implement ideas from AnalG3N v9.1 (commit `2365b05`, the copy we read) and v9.2.0 `sdr/fm_cvbs_demod.c`, with
credit in the files. No AnalG3N file is copied; GPL-3.0 code may be combined with ours under AGPL-3.0 section 13.

## Prior art studied for the latency work (2026-12-08)

The full survey and its licence table are in [docs/latency/PRIOR-ART.md](docs/latency/PRIOR-ART.md) §7. In short:

| Class | Projects | What we may do |
|---|---|---|
| Port, same licence | natartos Eyepiece (AGPL-3.0-or-later), tinkerglass `pcdisplay_bridge`, eyepiece-pc, E420Z | Copy or adapt; keep SPDX headers; credit the authors; pin commits here when we do |
| Port, GPLv3 family (compatible through AGPLv3 §13) | SDRangel ATV demod (GPL-3.0-or-later), sigutils `tvproc.c` (LGPL-3.0-only), SDR++ `atv_decoder` (GPL-3.0), ld-decode / vhs-decode (GPL-3.0), RGBtoHDMI, OSSC, GNU Radio | Copy or adapt; keep notices and file headers |
| Port, permissive | OpenDJI (MIT), HDZero firmware (MIT), liquid-dsp (MIT), G2GDelay (BSD-3), CMSIS-DSP (Apache-2.0) | Keep copyright and licence text |
| Ideas only | kepyur, fpvDROID, PlayRX (GPL-2.0-only); RubyFPV (custom licence) | Reimplement from a description; never paste code |
| Facts only | DJI binaries (`libOmxLiveDispSink`, `libduml_hal`, `test_disp`); ggurov and wdunn001 repos (no licence) | Function names and observed behaviour for interoperability; no code, no string or DT dumps |

A full text dump of DJI's `dji_sdrs_agent` binary used to be in `docs/recon/`. It has been removed: it is kept
locally and not published, because it is DJI text. The facts other docs draw from it stay in those docs.

Our clean-room kernel [`fm_mrc_lut.h`](docs/latency/prior-art/kernel/fm_mrc_lut.h) is AGPL-3.0-or-later and lists the
papers and projects its ideas come from. One finding is fixed: the polynomial coefficients of `f_atan2` matched
kepyur's GPL-2.0-only `atan2_bf`. They were replaced with our own minimax fit
([`demod/cvbs_snap/tools/atan_fit.py`](demod/cvbs_snap/tools/atan_fit.py); max error 8.1e-5 rad against 2.0e-4
before) in `demod/cvbs_snap/cvbs_snap.c` by commit `1aa4056`, and later in `docs/latency/tools/sline.c`, before this
branch reached `main`. The earlier commits that still contain the old coefficients (`e837ec5`, `3469d10`) stay in
the history on purpose: we keep every agent's commits visible.

Patent note: US9813659B1 (active, estimated to 2036-05-22) claims signal-strength-weighted mixing of synchronised
receivers. Today's snapshot decoder still combines both antennas by power-weighted MRC in its default mode:
`CVBS_SNAP_LANE_DIV` uses one antenna alone only when the other is more than 3× noisier. The streaming path is
designed for selection: one antenna per chunk (`PH_FLAG_SELECT` in
[`demod/stream/stream_ph.h`](demod/stream/stream_ph.h)); its MRC flag is an experiment and off by default. Two items
are still open: making selection the default, and a legal check before any release. Not legal advice.

DJI is a trademark of its owner. This project is independent and unofficial. Do not submit DJI firmware, SDK
code, or leaked keys.
