# Roadmap

Each phase has a **decision point** with a clear, evidence-based answer that decides whether the next phase is
worth doing. We do not bet the project on an unproven step. Read [FEASIBILITY.md](FEASIBILITY.md) for the why.

## Phase 1 — Read-only recon (now)

**Goal:** answer, with evidence from a real device, the make-or-break question for the software-only path:
*does Goggles 3 expose an authorized way to get the radio's raw I/Q samples to the CPU?*

- Tool: `tools/recon/goggles_recon.py` — read-only, over the temporary in-memory root from Shramko Goggles Link.
  It does not write to the device.
- Collect (read-only): SoC / model / firmware (`getprop`), `/proc/cpuinfo`, `/proc/iomem`, `dmesg`, loaded kernel
  modules, `/dev` nodes, and the listing + hashes (not contents) of the modem firmware directory.
- **Decision point 1:**
  - If an authorized raw-I/Q capture interface exists → go to Phase 2 (build the software demodulator against it).
    This would be a true no-hardware, no-signature-bypass path.
  - If not (the current evidence says there is no such channel, and USB bandwidth can't carry raw I/Q anyway) →
    the fully-on-goggles software path is walled by the modem's signed firmware, which this project does not
    bypass. We say so plainly and focus on the demodulator (useful anyway) and the documented fallback.

## Phase 2 — FM/NTSC software demodulator

**Goal:** a correct, low-latency open demodulator that turns analog-FPV I/Q into a picture, independent of where
the I/Q comes from. Testable on recorded samples, so it needs no goggles and no special hardware.

- FM demodulation (quadrature discriminator / PLL), de-emphasis, NTSC sync + line/field decode, luma (and chroma).
- Latency discipline: field-level processing, no frame-deinterlace wait, measured numbers only.
- This is the biggest piece of pure software and the best place for contributors to help immediately.

## Phase 3 — Integration

- If Phase 1 opened an authorized I/Q path: wire the demodulator output into the goggles' display path through the
  existing Shramko Goggles Link receiver (no device-firmware modification).
- Otherwise: document the fallback (external USB analog receiver → low-latency capture → Goggles Link bridge) for
  contributors who want a working result today, and keep the demodulator useful for that and for PC/other targets.

## Out of scope (permanently, in this project)

Defeating the goggles' firmware signature / secure-boot / dm-verity to load unauthorized modem firmware. See
FEASIBILITY.md and SECURITY-REVIEW.md.
