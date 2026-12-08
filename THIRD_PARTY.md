# Third-party projects

Nothing from these is vendored into this repo yet. They are referenced for research and (for the fallback path)
as the reused base. If/when any source is incorporated, it will be pinned to a commit here and its license and
attribution kept, and device binaries will be built from source with hashes in a `SHA256SUMS.txt` — never shipped
as prebuilt blobs.

| Project | Use here | License (verify at source) |
|---|---|---|
| [AndriiShramko/shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link) | Base: temporary root, USB transport, on-goggles receiver (reused for recon and the fallback bridge). | AGPL-3.0-or-later |
| [Ammaar-Alam/goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge) | Reference: DJI USB video-input protocol research. | see repo |
| [ggurov/dji-goggles3-display-unit](https://github.com/ggurov/dji-goggles3-display-unit) | Reference: Goggles 3 internals, `dji_sdrs_agent`, display pipeline. | see repo |
| [grom-labs/toolya](https://toolya.dev) | Reference: session root on retail Goggles 3, framebuffer output. | see repo |
| fpv-viewer-rs / orecchiette-fpv-drone-analog-rs (community) | Reference: open analog-FPV FM/NTSC demodulation approaches. | see repos |

## Prior art studied for the latency work (2026-12-08)

The full survey and its licence table are in [docs/latency/PRIOR-ART.md](docs/latency/PRIOR-ART.md) §7. In short:

| Class | Projects | What we may do |
|---|---|---|
| Port, same licence | natartos Eyepiece (AGPL-3.0-or-later), tinkerglass `pcdisplay_bridge`, eyepiece-pc, E420Z | Copy or adapt; keep SPDX headers; credit the authors; pin commits here when we do |
| Port, GPLv3 family (compatible through AGPLv3 §13) | SDRangel ATV demod (GPL-3.0-or-later), sigutils `tvproc.c` (LGPL-3.0-only), SDR++ `atv_decoder` (GPL-3.0), ld-decode / vhs-decode (GPL-3.0), RGBtoHDMI, OSSC, GNU Radio | Copy or adapt; keep notices and file headers |
| Port, permissive | OpenDJI (MIT), HDZero firmware (MIT), liquid-dsp (MIT), G2GDelay (BSD-3), CMSIS-DSP (Apache-2.0) | Keep copyright and licence text |
| Ideas only | kepyur, fpvDROID, PlayRX (GPL-2.0-only); RubyFPV (custom licence) | Reimplement from a description; never paste code |
| Facts only | DJI binaries (`libOmxLiveDispSink`, `libduml_hal`, `mod_sdr_view`) | Function names and observed behaviour for interoperability; no code, no string or DT dumps |

Our clean-room kernel [`fm_mrc_lut.h`](docs/latency/prior-art/kernel/fm_mrc_lut.h) is AGPL-3.0-or-later and lists the
papers and projects its ideas come from. One finding to fix: the polynomial coefficients of `f_atan2` in
`demod/cvbs_snap/cvbs_snap.c` match kepyur's GPL-2.0-only `atan2_bf`, so they are being replaced with our own fit.

Patent note: US9813659B1 (active) claims signal-strength-weighted mixing of synchronised receivers. Our default
diversity mode is therefore **selection** (`CVBS_SNAP_LANE_DIV`), not power-weighted MRC. Not legal advice.

DJI is a trademark of its owner. This project is independent and unofficial. Do not submit DJI firmware, SDK
code, or leaked keys.
