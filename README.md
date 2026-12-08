# Shramko Analog FPV Link

**Open research and software toward viewing an analog 5.8 GHz FPV video signal on DJI Goggles 3 — software-first, with an honest map of what is and isn't possible.**

Analog FPV (the plain 5.8 GHz FM video that cheap whoops and freestyle quads broadcast) and modern DJI
digital goggles live in two different worlds. This project is an open, community-driven attempt to bridge
them for **DJI Goggles 3**: to take the signal from an analog drone and get it in front of your eyes in the
goggles, with the lowest latency we can reach. It is a sibling of **[Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)**
(which already mirrors a PC/simulator into Goggles 3 over USB) and of the **[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV)**
FPV simulator. It is an independent, unofficial project — not made, endorsed or supported by DJI.

> **Status: early research.** There is no one-click "analog in your goggles" build yet, and we do not promise
> one. Read [docs/FEASIBILITY.md](docs/FEASIBILITY.md) for the honest engineering picture before you start — it
> will save you time and may save your goggles.

## The short, honest version

- **Can DJI Goggles 3 show analog FPV purely in software, no extra hardware?** It has been demonstrated once,
  by a closed paid project (Visor), by reprogramming the goggles' own radio/SDR firmware. **Update 2026-12-08:**
  the open route is no longer a mystery — [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) (MIT) demonstrates a
  volatile ITCM hook on the Sparrow2 radio AP + raw I/Q over a new USB interface + an on-device FM/NTSC
  demodulator, live-verified on Goggles 3 build 32055 with a real 5805 MHz analog VTX. **Our reproduction on our
  own goggles now verifies the hard part end-to-end** (GGL-P15/P16 PASS): the bringup hook installs, the radio
  retunes to 5.8 GHz, the receiver answers (`PING→PONG`), and a live RF spectrum renders on the goggles screen —
  see [docs/recon/opendji-internal-sdr.md](docs/recon/opendji-internal-sdr.md). Decoded live video is the last
  step, pending an active VTX (our 47-channel scan's strongest signal is **5865 MHz / Band A1**, not 5805). The
  stock DUML command surface stays blind to analog (verified: GGL-P14), so the hook is the access key.
- **The one hard line: the goggles must stay working.** Writing to the device and bypassing a firmware
  signature are both allowed when the goal needs them; a change with no planned undo is not. Every write carries
  an offline copy of the original, its SHA-256, and a restore command (see
  [docs/FEASIBILITY.md](docs/FEASIBILITY.md#where-this-project-stops)).
- **What we build instead:** (1) a **read-only diagnostic** that uses the temporary root Shramko Goggles Link
  already provides to answer the make-or-break question — *does the hardware expose an authorized raw-I/Q or
  unsigned-load path at all?*; (2) an **open FM/NTSC software demodulator** (the "turn RF samples into a
  picture" core), useful on any I/Q source; (3) a documented **fallback** for people who want it — feeding
  analog into the existing Goggles Link bridge via a small USB receiver.

If you came here hoping to crack your goggles, this is not that project. If you came here to build good,
honest, open FPV software and to find out together exactly where the real wall is, welcome.

## Why this is hard (one paragraph)

DJI Goggles 3 have no analog video input and no analog receiver you can reach from software. Their 5.8 GHz
radio is built for DJI's digital protocol, not for analog FM video. To receive analog "in the goggles" you
either (a) get the raw radio samples out of the modem and demodulate them in software — for which no open,
authorized channel is known, and the data rate is too high for the USB link anyway — or (b) reprogram the
modem's own signal processor, which the modem's signed-firmware check stands in front of. The full reasoning,
with sources, is in [docs/FEASIBILITY.md](docs/FEASIBILITY.md).

## Repository map

| Path | What |
|---|---|
| [`docs/FEASIBILITY.md`](docs/FEASIBILITY.md) | The honest feasibility analysis: hardware, the two routes, the signature wall, what we will and won't do. Read first. |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases, decision points, what "done" means for each. |
| [`tools/recon/`](tools/recon/) | **Read-only** goggles diagnostic (Phase 1, the first decision point). No writes to the device. |
| [`demod/`](demod/) | Open FM/NTSC software demodulator — the signal→picture core. |
| [`security/`](security/) | The quarantine scanner that runs on every pull request. |
| [`SECURITY-REVIEW.md`](SECURITY-REVIEW.md) | How a contribution is reviewed before it reaches `main` (the safety gate). |
| [`AGENTS.md`](AGENTS.md) | Notes and hard rules for AI coding agents working in this repo. |

## Contribute (with or without an AI agent)

This project grows by having many people — and their AI agents — push it forward. You do not need to be a
programmer. See [CONTRIBUTING.md](CONTRIBUTING.md). The one thing we ask of everyone: safety first. Every pull
request goes through an automated quarantine scan and a two-stage review (a security agent, then a separate
code-review agent) before the owner merges — see [SECURITY-REVIEW.md](SECURITY-REVIEW.md).

**Good first contributions right now:** test reports from your own Goggles 3 (firmware, what the read-only
recon tool prints), the FM/NTSC demodulator and its tests (pure software, no hardware needed, testable on
recorded samples), documentation and translations, and reproducing the feasibility findings with sources.

## Related projects

- **[Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)** — mirror a PC screen / FPV
  simulator into DJI Goggles 3 over USB (the base this project reuses).
- **[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV)** — the FPV simulator you can fly in the goggles.
- **[LAP87/OpenDJI](https://github.com/LAP87/OpenDJI)** (MIT) — open research/modding for DJI Goggles N3/G3:
  ADB root, partition backups, firmware RE, and the internal Sparrow2 SDR stack (raw I/Q + analog FM/NTSC RX)
  whose method we adopted — see [docs/recon/opendji-internal-sdr.md](docs/recon/opendji-internal-sdr.md).

## Safety and your goggles

Nothing in this repo writes to the goggles' `/system`, bootloader or modem. The recon tool is read-only.
Follow the rules in [AGENTS.md](AGENTS.md) and [SECURITY.md](SECURITY.md). Using any goggles modification can
affect your DJI warranty or account; the risk is yours.

## License

GNU AGPL-3.0-or-later. See [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md). Contributions are inbound =
outbound under the same license, with DCO sign-off (`git commit -s`).

## Author

Andrii Shramko — FPV, 3D Gaussian Splatting and volumetric video. Security contact: **zmei116@gmail.com**
(put `SECURITY` in the subject).

---

<sub>Keywords: analog FPV on DJI Goggles 3, receive 5.8 GHz analog video on DJI digital goggles, DJI Goggles 3
analog input, FPV analog to DJI goggles, low-latency analog FPV software, open-source DJI Goggles 3 research.</sub>
