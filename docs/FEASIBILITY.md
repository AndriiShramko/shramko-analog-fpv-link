# Feasibility: analog FPV on DJI Goggles 3

This is the honest engineering picture, synthesized from public community research (the Visor demos and
discussion, `Ammaar-Alam/goggles-bridge`, `ggurov/dji-goggles3-display-unit`, `grom-labs/toolya`, the
`shramko-goggles-link` work) and FCC filings. It describes **what is possible, what is unproven, and where the
hard wall is**, so contributors spend effort where it can pay off — and don't brick a €/$500 device chasing a
dead end. It intentionally does **not** contain any step toward defeating a firmware signature.

## The goal

Turn on an analog drone (e.g. a BetaFPV Air65 II: analog 5.8 GHz FM video, NTSC camera) and see its picture in
**DJI Goggles 3**, with the lowest latency we can reach. The owner's priority is a **software-only** path with
no extra hardware.

## The hardware reality

- Goggles 3 internal platform: **Unisoc (AArch64)** host SoC + a separate **Sparrow2** radio/modem subsystem
  (DSP + RF transceiver). Device codename `e3t_zv902`; FCC ID `SS3-TKGS323`.
- The 5.8 GHz path is certified around **5727.5–5847.2 MHz** (centre 5775 MHz). The analog Raceband grid spans
  wider (5658–5917 MHz), so the edge channels may be attenuated by the goggles' input filters.
- The goggles have **no analog video input and no analog receiver reachable from software**. Their radio is
  built for DJI's digital protocol, not analog FM video.
- `shramko-goggles-link` already provides a **temporary, in-memory root** on Goggles 3 over USB (a single DUML
  frame; no flash write), which is enough to *inspect* the system — this is the launch pad for Phase 1 below.

## The two software-only routes (and why the direct one is walled)

For the goggles to show analog "by software only", the RF has to become pixels somewhere on the device. There
are only two places that can happen:

**Route A — raw I/Q to the host CPU, demodulate in software.** Stream the modem's raw complex samples to the
Unisoc CPU and run an FM + NTSC decoder there.
- Blocking facts from the research: a usable analog FM demod needs roughly **≥20–25 MSPS**, i.e. **~40–100 MB/s
  of raw I/Q** — far more than the Goggles 3 USB 2.0 link can carry, so it can't go to an external PC; and
  internally **no known driver or DMA path exposes raw wideband I/Q to Linux userspace** (only already-demodulated
  digital packets). So there is no demonstrated *authorized* way to get I/Q at all.
- **This is exactly what Phase 1 tests, read-only.** If — against the current evidence — such a channel exists on
  your firmware, Route A becomes buildable with no signature bypass, and we build the whole demodulator.

**Route B — reprogram the modem's DSP/RF (what Visor did).** Run the demodulation inside Sparrow2.
- This is the only route that has been *demonstrated* (the closed, paid Visor project, Goggles 3 only, claimed
  ~8 ms first pixel / 20–30 ms full frame, analog plugin unreleased as of late 2026).
- The research is explicit that, on open tools, this route **"is blocked until the ap.img and cp images are
  disassembled, the DSP core's instruction set is determined, and the firmware-signature check in the brload /
  LK bootloader is bypassed."** That last step — defeating the modem's cryptographic signature / secure-boot — is
  the wall.

## Where this project stops

**We do not develop, accept, or orchestrate a bypass of the modem's firmware-signature / secure-boot check**, and
we do not reverse-engineer the signed firmware *in order to* load unauthorized firmware past that check. Reasons:

1. **Safety.** Writing the modem/bootloader of a retail device with no A/B rollback can brick it with no known
   recovery; poking Sparrow2 power/RF registers risks burning the power amplifier without an antenna. The sibling
   project already treats `/system` and the bootloader as never-touch for the same reason.
2. **Scope.** Defeating a device's code-signing is circumvention of a protection measure. Understanding your own
   device (reading logs, drivers, enumerating interfaces) is fine and welcome; breaking the signature to run
   unauthorized firmware is out of scope here.

The practical consequence, stated plainly: **if Phase 1 confirms there is no authorized raw-I/Q (or unsigned-load)
path, then a no-hardware, no-signature-bypass "analog in the goggles" is not reachable through this project.** The
remaining options are then the closed Visor product, or the hardware fallback below — not a bypass.

## What we build

- **Phase 1 — read-only recon (`tools/recon/`).** Using the existing temporary root, read SoC/transceiver/bus,
  kernel drivers, `/dev`, and the presence/metadata of modem firmware, and determine whether any authorized
  raw-I/Q or unsigned-microcode path exists. No writes. This answers the make-or-break question with evidence
  instead of hope. See [ROADMAP.md](ROADMAP.md).
- **Phase 2 — FM/NTSC software demodulator (`demod/`).** The signal→picture core (FM discriminator / PLL, NTSC
  sync + line decode, luma/chroma). Pure software, testable on recorded I/Q, useful regardless of the source. If
  Phase 1 finds an authorized I/Q channel, this slots straight in.
- **Fallback (documented, for whoever wants it).** Feed analog into the existing Goggles Link bridge via a small
  external USB analog receiver + low-latency capture (no device modification). The owner has set this aside as a
  "software-only" goal, so it lives here as a path for contributors, not the main line.

## Latency notes

Numbers quoted in third-party discussion (Visor's informal ~8/20–30 ms; ~20–50 ms for external-receiver bridges
on other headsets) are **unverified** and method-dependent. The one measured reference we control
(`shramko-goggles-link`) shows the dominant cost is the PC-side encode/queue pipeline, not the goggles. Any
latency claim in this repo must come with how it was measured.

## Sources

Community research and demos referenced above (Visor discussion; `goggles-bridge`, `dji-goggles3-display-unit`,
`toolya`, `shramko-goggles-link`) and the FCC filing for `SS3-TKGS323`. Where a claim is an inference, it says so.
