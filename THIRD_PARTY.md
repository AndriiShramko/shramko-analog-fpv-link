# Third-party projects

Until v0.6.0 no third-party source tree was vendored into this repo; v0.6.0 vendors the DJI Goggles N3 analog
sources under `release/v0.6.0/models/n3/source/` (pinned below). One piece of third-party code we carry is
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
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | The tail of the vendoring series, `demod/dsp/sdr_gain/`, `demod/dsp/sdr_command_reader/`, `demod/dsp/analg3n_version/`, `demod/dsp/n3_fast_gain/`: the remaining small kernels carried unmodified -- the gain-string parser, the append-only command-journal reader, the AnalG3N release-version header, and the bench-only fast gain (with its upstream test); each with a README (`demod/dsp/<kernel>/README.md`). | GPL-3.0-or-later (pinned `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` = OpenN3Display dev HEAD; repinned from the series pin `2fa8927f`, these kernels unchanged between the two) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_mrc4_iq/`: the coherent 4-antenna MRC I/Q combiner (`n3_mrc4_iq.h`) + its IQ-demod companion (`n3_iq_demod.h`) + the host test (`test_n3_iq_pipeline.c`) + the host-only NEON-emulation test helper (`test_neon_emul.h`), all pinned to OpenN3Display dev HEAD `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (2026-12-22), ported under AGPLv3 §13. Introduced at v0.6.3 (`9d6d3bab`); repinned to dev HEAD, which compacted the IQ8X4 ring slot to 8 B/sample (v0.6.3 used 16 B) and merged the step-5 fast path `n3_iq_lut_hold` (first on branch `feat/analog-latency-cpu-opt@83bb3714`) — combiner output byte-identical, host digest `bf25f7a9` re-verified. | GPL-3.0-or-later (keep SPDX headers) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/s2_cp_offload/`: `s2_cp_offload.h` vendored unmodified -- the lock-free shared ABI between the Sparrow2 AP and CP (Cortex-M7): the CP offload job opcodes (incl. the 30.72 MSPS lag-2 demod), the capability bits for the `s2_dcf` chord fit (#229) and the `n3_gain_map` gain (#233), the job flags (dual-ant MRC, click blank, DC seed) and the `cp_ctrl_t` control block (`demod/dsp/s2_cp_offload/README.md`). | GPL-3.0-or-later (pinned `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` = OpenN3Display dev HEAD; repinned from `v0.6.3` `9d6d3bab`, base port `2fa8927f`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/sdr_shm3/`: `sdr_shm3.h` vendored unmodified -- the SHM v3 ABI for the native-resolution analog video shared between `s2_sdr_daemon` (writer) and `mod_sdr_view` (reader): three rotating slots, a per-slot seqlock, the frame-row mapping helpers (`demod/dsp/sdr_shm3/README.md`). | GPL-3.0-or-later (pinned `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` = OpenN3Display dev HEAD; repinned from `2fa8927f`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/s2_rate/`: `s2_rate.h` + `test_s2_rate.c` and `demod/dsp/s2_ring_snap.h` vendored unmodified -- the RXDFE ring byte-rate meter (the 8 B vs 16 B ring-format detector, the pair of #232) and the short-ring snap (the reader/writer lap detection on the 20 MHz ring), `demod/dsp/s2_rate/README.md`. | GPL-3.0-or-later (pinned `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` = OpenN3Display dev HEAD; repinned from `2fa8927f`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_mem_guard/`: the N3 radio-address guard the daemon's debug commands must never touch (L1C ITCM, the hook's TX ranges, the dump-base pointer word, the CP control page) vendored unmodified with its upstream host test (`demod/dsp/n3_mem_guard/README.md`). | GPL-3.0-or-later (pinned `v0.6.3` = `9d6d3bab559fba1118f607877ee56fcafb686256`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_parfor_plan/`: `n3_parfor_plan.h` vendored unmodified -- the parfor decode-thread scheduling plan (how `s2_sdr_daemon` splits one CVBS parfor across the decode thread and up to two SCHED_FIFO helpers: the helper count from the decode CPU mask, the 24-row min-rows threshold, the contiguous slice split) + our host test `test_n3_parfor_plan.c`, ported under AGPLv3 §13 (`demod/dsp/n3_parfor_plan/README.md`). | GPL-3.0-or-later (pinned `83bb371436c2c11da7c07a311bc706e5b3804529`, branch `feat/analog-latency-cpu-opt`, 2026-12-22) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_lag2/`: the lag-2 FM-CVBS demodulator -- `test_n3_lag2.c` vendored unmodified (the real 30.72 MSPS kernel, mode 6 of `s2_cp_hook_n3.c`, that the `CP_OP_DEMOD_30M` ABI (#240) arms) plus the 4,096-byte `g_lut64` table `lut.bin` extracted from the hook and its upstream test; `demod/dsp/n3_lag2/README.md`. | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/cvbs/`: the whole analog CVBS decoder vendored unmodified -- NTSC/PAL composite video decoded from the daemon's int8 FM-baseband ring, field-by-field and strip-by-strip, with its upstream test suite (`demod/dsp/cvbs/README.md`); plus `demod/dsp/video_lock.h` (its test dependency). Repinned to v0.7.0: the Low Latency Mode (NTSC in six strips with a shorter end, the last strip scaled while decoded, rows out early), colours at 20 MHz as strong as at 10 MHz, and the decode-thread real-time / deinterlacer / sync-depth / comb fixes. | GPL-3.0-or-later (cvbs pinned `v0.7.0` = `b5589e73089f2b954ca37b533dcc6fd0d6b8018e`; repinned from `v0.6.3` `9d6d3bab`, base port `2fa8927f`; `video_lock.h` byte-identical since `2fa8927`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_log_ring/`: `n3_log_ring.h` + `test_n3_log_ring.c` vendored unmodified -- log lines handed from a real-time thread to the background one so the video/USB thread never waits on a `/data` disk write (the writer copies the line and never waits; a full ring drops and counts), `demod/dsp/n3_log_ring/README.md`. | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_scan_slot/`: `n3_scan_slot.h` + `test_n3_scan_slot.c` vendored unmodified -- which of L1C's two scan slots a 20 MHz tune must land on (N3 01.00.0900; slot 0 parked on a neighbour channel so "CUR_NF reached nf" is deterministic), `demod/dsp/n3_scan_slot/README.md`. | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_rt_budget/`: `n3_rt_budget.h` + `test_n3_rt_budget.c` vendored unmodified -- the real-time CPU budget for the N3 decoder thread (a leaky bucket with no window edges, so a burst across a 1 s boundary is still bounded; the N3 kernel monitor kills a thread over ~950 ms/s in the real-time class), `demod/dsp/n3_rt_budget/README.md`. | GPL-3.0-or-later (pinned `v0.6.3` = `9d6d3bab559fba1118f607877ee56fcafb686256`; base port was the series pin `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_freeze/`: `n3_freeze.h` + `test_n3_freeze.c` vendored unmodified -- the visible-pause (freeze) counter that names the slow part (picture file / stream / decode step), told apart from a lost signal and stream restarts (`demod/dsp/n3_freeze/README.md`). | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/dvr_mjpeg/`: `dvr_mjpeg.h` + `test_dvr_mjpeg.c` vendored unmodified -- the freestanding zero-libc MJPEG-in-AVI DVR encoder (640x360 ARGB8888 -> standard .avi, integer AAN 8x8 FDCT, Annex K JPEG tables, RIFF AVI 1.0 with idx1 seek table; "original code for AnalG3N, based on OpenDJI"), the software DVR baseline for the N3 hook/daemon path (`demod/dsp/dvr_mjpeg/README.md`). | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_gain_map/`: `n3_gain_map.h` + `test_n3_gain_map.c` vendored unmodified -- the N3 receive gain map (index -> RFIC r25/r2d codes, the corrected step table) and the L1C template rewrite that makes a gain stick (the idea from analog-n3, TamairNV), the other half of the #231 gain-loop pair (`demod/dsp/n3_gain_map/README.md`). | GPL-3.0-or-later (pinned `v0.6.3` = `9d6d3bab559fba1118f607877ee56fcafb686256`; base port was the series pin `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/path_align/`: `n3_path_align.h` + `test_n3_path_align.c` vendored unmodified -- the N3 dual-antenna ring-format aligner (a mode-3 antenna moved to mode 2, taps `(0 a b c+d)`, response preserved under 0.1 dB / 1 deg), the enabler for our 8-byte combiner path on N3 dumps (`demod/dsp/path_align/README.md`). | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/n3_agc/`: `n3_agc_step.h` + `test_n3_agc_step.c` vendored unmodified -- a lock-aware per-epoch RFIC gain-loop decision on the radio's reported level, compared on the host against our `agc.c` + `fastgain.h` (`demod/dsp/n3_agc/README.md`). | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | `demod/dsp/dcf/`: `s2_dcf.h` + `test_s2_dcf.c` vendored unmodified -- a complex DC tracker by chord fit on the raw I/Q, compared on the host against our phase-domain `offset.c` (`demod/dsp/dcf/README.md`). | GPL-3.0-or-later (pinned `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`) |
| [AndriiShramko/shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link) | Base: temporary root, USB transport, on-goggles receiver (reused for recon and the fallback bridge). | AGPL-3.0-or-later |
| [Ammaar-Alam/goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge) | Reference: DJI USB video-input protocol research. | see repo |
| [ggurov/dji-goggles3-display-unit](https://github.com/ggurov/dji-goggles3-display-unit) | Reference: Goggles 3 internals, `dji_sdrs_agent`, display pipeline. | no licence file: facts only (PRIOR-ART §7) |
| [grom-labs/toolya](https://toolya.dev) | Reference: session root on retail Goggles 3, framebuffer output. | AGPL-3.0 with a section 7(b) attribution term ("toolya — https://toolya.dev") |
| fpv-viewer-rs / orecchiette-fpv-drone-analog-rs (community) | Reference: open analog-FPV FM/NTSC demodulation approaches. | see repos |

## The folder `addon/` (our add-on to the TinkerGlass analog receiver)

No file of theirs is in this folder: `addon/port.py` fetches them at the pinned commit and checks their git tree hash.

| Project | Use here | License |
|---|---|---|
| [tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog) v0.11.0, commit `aa861f961c38309f946aae69f21e63e66662eec0` | the receiver our add-on is put on top of; `addon/seams.json` holds single lines of it as anchors | AGPL-3.0-or-later; parts MIT (OpenDJI, (c) 2026 LAP87) and GPL-3.0-or-later (OpenN3Display, analog-n3), see its `THIRD-PARTY-NOTICES` |
| [tinkerglass](https://github.com/tinkerglass-org/tinkerglass), commit `0274146026e1a9c7ed356454fd2ff2709ceb27d8` | the headers of its SDK 1.6.0, for a build without the platform | AGPL-3.0-or-later |

The bundle of `release/v0.11.0/` is built from it ([`dist-tinkerglass`](release/v0.11.0/menu/goggles-mods/dist-tinkerglass/README.md)), with
the platform tinkerglass at `0274146026e1a9c7ed356454fd2ff2709ceb27d8` (AGPL-3.0-or-later).

The Goggles 2 module in `release/v0.11.0/models/g2/` is built from [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) at
`804ef697a6eadf9945c5aa1c72784eb4aa00ed6d` (MIT, (c) 2026 LAP87), one file from `f9c889b84ccae71b6c5e5f67df78c19d3c1a7d20`; each
file with its SHA-256 is in [`UPSTREAM-MANIFEST.txt`](release/v0.11.0/models/g2/source/opendji/UPSTREAM-MANIFEST.txt).

Until 2026-12-31 the pin was v0.9.0 with seven of their later changes as patches, by MacieGx and TheHotseat (MangoLambda); v0.11.0 has them all.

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

## v0.6.0 DJI Goggles N3 module (Try (RAM) + pause/resume; permanent not shipped)

The N3 analog payload is ported from published open source and vendored as **text sources only** under
`release/v0.6.0/models/n3/source/` (no third-party prebuilt binary, no DJI binary, no media or root-exploit
tooling is shipped). The module ships a **volatile Try (RAM)** path plus `pause`/`resume`; it writes nothing to
`/vendor` or `/system`, and a power-cycle restores stock DJI. **Permanent (reboot-surviving) Analog is NOT shipped
for the N3**: no independent N3 owner has confirmed a boot install works on firmware 01.00.0900 (public reports on
0900 show the permanent/boot path failing), so `install`/`remove`/`boot-off`/`boot-on` refuse and change nothing;
permanent N3 is a task for owners in issue #73, and the mechanism to study lives upstream at analog-n3 (`n3boot/`) -
no file of it is vendored here. `source/build.sh` reproduces the binaries from this source; nothing is verified on
N3 hardware by us (issue #73). Full attribution and the kept licence texts are in
[`release/v0.6.0/models/n3/NOTICE.md`](release/v0.6.0/models/n3/NOTICE.md).

| Project | Use here | License | Pinned commit |
|---|---|---|---|
| [TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) | Base of the N3 analog path: the FM-CVBS SDR daemon, the CVBS decoder, the Sparrow2 AP/CP hooks, `s2_usb3_ctl`, `die_probe`, the `s2_rf_switch.sh` volatile RF switch and the native "Analog FPV" UI mods (the N3 port of AnalG3N). Its permanent `/vendor` boot mechanism (`n3boot/`) is **not** vendored or used. | GPL-3.0-or-later | `9c30240c25d56816880b861e708bebcf296d3dd3` (branch `n3-port`) |
| [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) | Sparrow2 SDR groundwork the N3 path builds on (the N3 shares the Sparrow2 radio with the Goggles 3); files taken unmodified from OpenDJI keep MIT. | MIT, (c) 2026 LAP87 | `f9c889b84ccae71b6c5e5f67df78c19d3c1a7d20` |
| [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) | **Studied only** (no code or binary shipped): N3-specific analog display/radio research, and the state of the permanent/boot path on 01.00.0900. GPL-3.0 current `main` only, **not** its PolyForm Strict v0.4.0/v0.4.1 tags. | GPL-3.0-or-later (own code; OpenDJI/djAI parts stay MIT) | `38f6c0dcd09d975707f760bfec55e35827adbafa` (branch `main`) |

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

## The folder `ar-gates/` (virtual gates, a separate program)

It has its own [LICENSE](ar-gates/LICENSE), [NOTICE](ar-gates/NOTICE) and list of sources, [ar-gates/CREDITS.md](ar-gates/CREDITS.md): that list is the full one. No package of the analog program takes anything from it.

| Source | What is in `ar-gates/` | Licence |
|---|---|---|
| [Quintin-Online/tinkerglass-mod-whoopgates](https://github.com/Quintin-Online/tinkerglass-mod-whoopgates), commit `d9fd41c` | `goggles/layer/tube.c` and `plane.c` are made from its files; other files follow it | AGPL-3.0-or-later, with the section 7(b) attribution term ("toolya — https://toolya.dev") |
| [Saqoosha/ghostline](https://github.com/Saqoosha/ghostline), commit `c682597` | `tracker/ghostline/`, changed; our changes are marked `AR:` | MIT, its text beside the files; our changes AGPL-3.0-or-later |
| [juliensnz/tinkerglass-mod-overlap](https://github.com/juliensnz/tinkerglass-mod-overlap) | through WhoopGates: `goggles/layer/plane.c` | AGPL-3.0-or-later |
| [bkleiner/tinkerglass-mod-fpvos](https://github.com/bkleiner/tinkerglass-mod-fpvos), commit `3b70b1e` | the calls of the 2D engine in `goggles/c2d/engine.c` follow it | AGPL-3.0-or-later |
