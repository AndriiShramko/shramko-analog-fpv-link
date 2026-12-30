# Roadmap

Each phase has a **decision point** with a clear, evidence-based answer that decides whether the next phase is
worth doing. We do not bet the project on an unproven step. Read [FEASIBILITY.md](FEASIBILITY.md) for the why.

> **11 December 2026:** [v0.2.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.2.0-alpha)
> (bench only) shows a clean picture: the noise was an overloaded receiver. Still black-and-white, with a rolling wave
> on movement, and latency is not proven.
>
> **Where we were (2026-12-10, evening):** Decision point 1 was answered on 8 December by OpenDJI's RAM-only radio
> hook. The streaming path of Phase 2 and the display writer of Phase 3 run on our goggles: the first prerelease
> [v0.1.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.1.0-alpha) (bench only)
> shows live analog video from a drone in one eyepiece, noisy, with latency not measured yet. Drone window 3 on
> 10 December was aborted at the scan: the probes ran in a bad arm state at about 10 % coverage, not on a weak
> signal. Since then every probe and run is gated on coverage, the arm is checked again right before the drone step,
> and every decoder build is first tested by replaying a recorded drone signal on the goggles. Launch: from the PC
> only for now, built around one controller on the goggles so that a menu item and a power-on start can follow
> without rewrites; the power-on start is designed and not installed. Genlock and a measured glass-to-glass number
> are still ahead. Plan on one page: [PLAN.md](PLAN.md). Dated progress: [STATUS.md](STATUS.md).

## Phase 1 — Recon (done 2026-12-08: answered by OpenDJI's RAM-only radio hook)

**Goal:** answer, with evidence from a real device, the make-or-break question for the software-only path:
*can we get analog video out of the Goggles 3 radio without writing signed firmware?* Two sub-questions:
(a) does the device expose an authorized way to get the radio's raw I/Q samples to the CPU, and
(b) is there a reachable command path into Sparrow2 that puts it in an analog/wideband RX state — the stock radio
ignores an analog VTX entirely, so analog reception has to be *commanded*.

- Tool: `tools/recon/goggles_recon.py` — read-only, over the temporary in-memory root from Shramko Goggles Link.
  It does not write to the device.
- Collect (read-only): SoC / model / firmware (`getprop`), `/proc/cpuinfo`, `/proc/iomem`, `dmesg`, loaded kernel
  modules, `/dev` nodes, and the listing + hashes (not contents) of the modem firmware directory.
- Log-level observation (already productive, read-only): `/blackbox/flightNNNN/sdrs/SDUART-*.log` shows the CP
  command flow — a periodic `[LOCAL_CMD][capture][RX] local cmd: 0x8018`, `0x8001` at connect, and
  `cmd 0x091a set to cp ret 0` — i.e. RX-capture grabs are commanded by CP firmware, and CP commands fire on state
  transitions, not while idle.
- **Decision point 1:**
  - If an authorized raw-I/Q capture interface exists → go to Phase 2 (build the software demodulator against it).
    This would be a true no-hardware, no-signature-bypass path. Note that raw I/Q cannot be streamed to a PC over
    USB 2.0 (~40–100 MB/s needed), so the demodulator has to run **inside** the goggles.
  - If no raw I/Q, but a command path into the existing SDR is reachable → target the on-device variant of Route B:
    command the existing firmware to deliver analog frames, rather than decoding I/Q ourselves.
  - If neither is reachable with read-only tools → the software-only path is blocked for us by **private knowledge of
    the modem's command contract**, not (necessarily) by the signature check — the released Visor Analog plugin runs
    on stock, already-signed firmware, uses the goggles' own radio with no extra hardware, and reviews at ~20 ms
    average, versus ~47 ms for the external-dongle fallback. We say so plainly, keep the recon tooling and the
    demodulator (useful anyway), and offer the documented fallback rather than attempting a bypass.

## Phase 2 — FM/NTSC software demodulator (now)

**Goal:** a correct, low-latency open demodulator that turns analog-FPV I/Q into a picture, independent of where
the I/Q comes from. Testable on recorded samples ([`demod/data`](../demod/data/README.md)), so it needs no goggles
and no special hardware.

- FM demodulation (quadrature discriminator / PLL), de-emphasis, NTSC sync + line/field decode, luma (and chroma).
- Latency discipline: line-level processing (each line goes out as soon as its last sample arrives, no field or
  frame wait), measured numbers only.
- This is the biggest piece of pure software and the best place for contributors to help immediately.

## Phase 3 — Integration

- Our own writer for the goggles' VIDEO0 display plane (the natartos / tinkerglass method), fed line by line by the
  streaming decoder through shared memory ([`demod/stream`](../demod/stream/README.md)).
- Writes into the buffer the panel is scanning, then genlock of the 100 Hz panel to the camera's 59.94 Hz fields
  ([PRIOR-ART.md](latency/PRIOR-ART.md), [LATENCY-HUNT.md](latency/LATENCY-HUNT.md)).
- One glass-to-glass measurement session at the end.
- The fallback (external USB analog receiver → low-latency capture → Goggles Link bridge) stays documented for
  people who want it.

## The one hard rule

The goggles must stay bootable. Writing to the device and bypassing a firmware signature / secure-boot /
dm-verity, when the goal needs them, are for the maintainer's own test goggles only
([whose goggles are these?](../AGENTS.md#whose-goggles-are-these)), and only with an offline copy of the original,
its SHA-256, and a written restore command taken first. See FEASIBILITY.md and SECURITY-REVIEW.md.
