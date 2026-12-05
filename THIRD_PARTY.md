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

DJI is a trademark of its owner. This project is independent and unofficial. Do not submit DJI firmware, SDK
code, or leaked keys.
