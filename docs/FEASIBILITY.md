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

**Route A — raw I/Q, demodulated in software.** Take the modem's raw complex samples and run an FM + NTSC decoder
on them.
- Blocking facts from the research: a usable analog FM demod needs roughly **≥20–25 MSPS**, i.e. **~40–100 MB/s
  of raw I/Q** — far more than the Goggles 3 USB 2.0 link can carry, so it can't go to an external PC; and
  internally **no known driver or DMA path exposes raw wideband I/Q to Linux userspace** (only already-demodulated
  digital packets). So there is no demonstrated *authorized* way to get I/Q at all.
- Scope of the bandwidth argument: it rules out streaming raw I/Q **to a host**, not decoding **inside the goggles**,
  where samples never leave the SoC. Route A should be read as "demodulate on-device"; a host-side raw capture is an
  analysis aid, not the product.
- **This is exactly what Phase 1 tests, read-only.** If — against the current evidence — such a channel exists on
  your firmware, Route A becomes buildable with no signature bypass, and we build the whole demodulator.

**Route B — use the modem's DSP/RF (what Visor did).** Get analog frames out of Sparrow2 rather than out of a
generic I/Q pipe.
- This is the only route that has been *demonstrated*. The closed, paid **Visor Analog** plugin is **released** for
  Goggles 3 (firmware v01.00.1600), uses the goggles' own radio and antennas with **no extra hardware**, and is
  reviewed at **~20 ms average glass-to-glass with 8–12 ms lows** — see
  [sources/2026-12-06-community-research-internal-vs-external.md](sources/2026-12-06-community-research-internal-vs-external.md).
  Third-party numbers, not measured by us.
- The research is explicit that, on open tools, this route **"is blocked until the ap.img and cp images are
  disassembled, the DSP core's instruction set is determined, and the firmware-signature check in the brload /
  LK bootloader is bypassed."**
- Important nuance from the Visor evidence: its published method is root + reverse-engineering the **existing,
  already-signed** SDR firmware and decoding in software. That suggests the practical wall is **private knowledge of
  the command contract**, not the signature check itself. Defeating the signature would only be required to load our
  *own* unsigned modem firmware — which remains out of scope below.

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
path, then a no-hardware, no-signature-bypass "analog in the goggles" is not reachable *by us* through this
project.** What the released Visor plugin proves is that the internal radio is capable of analog reception today,
which makes this a knowledge problem (the private command contract) before it is a signing problem. The remaining
options if our read-only dig does not close that knowledge gap are the closed Visor product, or the hardware
fallback below — not a bypass by us.

## What we build

- **Phase 1 — read-only recon (`tools/recon/`).** Using the existing temporary root, read SoC/transceiver/bus,
  kernel drivers, `/dev`, and the presence/metadata of modem firmware, and determine whether any authorized
  raw-I/Q or unsigned-microcode path exists. No writes. This answers the make-or-break question with evidence
  instead of hope. See [ROADMAP.md](ROADMAP.md).
- **Phase 2 — FM/NTSC software demodulator (`demod/`).** The signal→picture core (FM discriminator / PLL, NTSC
  sync + line decode, luma/chroma). Pure software, testable on recorded I/Q, useful regardless of the source. If
  Phase 1 finds an authorized I/Q channel, this slots straight in.
- **Fallback (documented, for whoever wants it).** Feed analog into the existing Goggles Link bridge via a small
  external USB analog receiver + low-latency capture (no device modification). A working open implementation exists:
  analog quad → RTL8822B USB WiFi dongle → `kp_live` SDR RX → H.264 ultrafast/zerolatency → tinkerglass "PC Display"
  bridge → goggles as a USB monitor, measured **46.6 ms median glass-to-glass**. The owner has set this aside as a
  "software-only" goal — and it is roughly 2× the latency of the internal route — so it lives here as a path for
  contributors (and as our test harness), not the main line.

## Latency notes

The latency yardstick we use is recorded in
[sources/2026-12-06-community-research-internal-vs-external.md](sources/2026-12-06-community-research-internal-vs-external.md):
Goggles 3 + Visor Analog ≈ 20 ms average (8–12 ms lows); Goggles 3 + O4 Pro Race ≈ 19 ms; analog goggles class
16–30 ms (SkyZone 04X Pro ≈ 16 ms); the external USB-bridge fallback ≈ 46.6 ms. All are **third-party numbers using
the half-frame method and are not verified by us**; camera latency inflates absolute values (the Ratel 2 camera adds
~40 ms of the total in some chains). Consequence for planning: the internal (software) route is the only one that
lands inside the analog-goggles latency class, which is why it is the main line. Any latency claim in this repo must
come with how it was measured.

## Sources

- [sources/2026-12-06-analog-architecture-comparison.md](sources/2026-12-06-analog-architecture-comparison.md) —
  the layer map (host SoC, Sparrow2 radio, DUML control surface) and route comparison this document builds on.
- [sources/2026-12-06-gemini-research-digest.md](sources/2026-12-06-gemini-research-digest.md) — research digest.
- [sources/2026-12-06-community-research-internal-vs-external.md](sources/2026-12-06-community-research-internal-vs-external.md) —
  public research of 2026-12-06: the released Visor Analog plugin, the latency comparison table, device-access
  evidence from real goggles, the working external-dongle route, and corrections to earlier claims in this file.
- Community research and demos referenced above (Visor discussion; `goggles-bridge`, `dji-goggles3-display-unit`,
  `toolya`, `shramko-goggles-link`) and the FCC filing for `SS3-TKGS323`. Where a claim is an inference, it says so.
